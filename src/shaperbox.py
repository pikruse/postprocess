# src/shaperbox.py
"""Presets for Cableguys ShaperBox 3 (.fst, .fxp and .vstpreset): into its own library, or from one kind of file to another.

All three hold the plugin's state as ShaperBox wrote it, with a different wrapper around it: "#zip#", a zero, and a zlib stream with a JUCE
ValueTree inside. ShaperBox keeps its library in the same form, one file per preset, listed in presets.db.
So the state is copied as it is, with the version it has. ShaperBox brings older ones up to date when it loads them.

Based on shaperbox-importer by Phillip Amend (MIT, see licenses/shaperbox-importer.txt), which found out how
the library works. Cableguys doesn't document it, so everything here checks before it writes, and backs up first.
"""
import csv
import functools
import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
import zlib
from contextlib import closing
from pathlib import Path

from src import grossbeat, system
from src.app import DATA, write_private
from src.daw import vstpreset
from src.daw.common import Cancelled, clean, free_path, unpack

LIBRARY = (Path.home() / "Library/Cableguys/ShaperBox3" if system.MAC
           else Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "Cableguys/ShaperBox3")
KEPT = DATA / "shaperbox"                   # backups of presets.db, and what was added, for undo
BACKUPS = 10
KINDS = {".fst", ".fxp", ".vstpreset"}

MAGIC = b"#zip#\0"
MAX_STATE = 64 << 20                        # a preset unpacks to about 50 kB
VST2_ID, VST3_ID = b"CGL3", "ABCDEF019182FAEB4361626C43474C33"       # ShaperBox 3; the first is at the end of the second
MODULES = "time,drive,noise,filter,liquid,crush,volume,pan,width,reverb,compressor"      # for presets that don't say
COLUMNS = {"presets": ["hash", "name", "author", "liked", "version", "custom"],
           "queue": ["command", "table_name", "row_key", "row_subkey", "column", "value", "state"]}

# Programs that can have ShaperBox open, by the name of their process (on a Mac: of their .app)
HOSTS = {"Ableton Live": r"ableton live", "FL Studio": r"fl(64)?\.exe$|fl studio", "Logic Pro": r"logic pro",
         "Bitwig Studio": r"bitwig", "Reaper": r"reaper", "Cubase": r"cubase", "Studio One": r"studio (one|pro)",
         "Cakewalk": r"cakewalk", "GarageBand": r"garageband", "Pro Tools": r"pro ?tools", "ShaperBox": r"shaperbox"}

FOR_GROSS_BEAT = "it's a preset for Gross Beat"
_busy = threading.Lock()                    # one change to the library at a time


class Problem(ValueError):
    """Something the user can read and act on."""


class OnlyGrossBeat(Problem):
    """There's no ShaperBox preset in it, but there are some for Gross Beat."""


# ── Reading a preset ─────────────────────────────────────────

def _tree(b):
    """A JUCE ValueTree as (type, properties, children)."""
    p = 0

    def number():
        nonlocal p
        size = b[p] & 127
        p += 1 + size
        return int.from_bytes(b[p - size:p], "little")

    def text():
        nonlocal p
        end = b.index(0, p)
        out, p = b[p:end].decode("utf-8", "replace"), end + 1
        return out

    def value(raw):
        kind = raw[0] if raw else 0
        return {2: True, 3: False, 5: raw[1:].rstrip(b"\0").decode("utf-8", "replace")}.get(kind)

    def node():
        nonlocal p
        kind, props = text(), {}
        for _ in range(number()):
            key, size = text(), number()
            props[key] = value(b[p:p + size])
            p += size
        return kind, props, [node() for _ in range(number())]

    return node()


def read(blob):
    """{chunk, version, plugin: (3, 2, 1), modules} of one preset file. ValueError if there's no ShaperBox preset in it."""
    at = blob.find(MAGIC)
    if at < 0:
        raise ValueError("no ShaperBox preset inside")
    packed, z = blob[at + len(MAGIC):], zlib.decompressobj()
    try:
        state = z.decompress(packed, MAX_STATE)
        if not z.eof:
            raise ValueError("the file is cut off")
        kind, props, parts = _tree(state)
        version = int(props["version"])
    except (zlib.error, IndexError, KeyError, TypeError, RecursionError):
        raise ValueError("the preset inside is damaged") from None
    if kind != "PluginState":
        raise ValueError("it's a preset for another plugin")
    modules, plugin = [], (3, 0, 0)
    for name, own, kids in parts:
        values = {k[1].get("id"): k[1].get("value") for k in kids}
        if name == "PluginStateMetaData" and not (values.get("productName") or "ShaperBox").startswith("ShaperBox"):
            raise ValueError(f"it's a preset for {values['productName']}")
        if name == "PluginStateMetaData" and re.fullmatch(r"\d+\.\d+\.\d+", values.get("productVersion") or ""):
            plugin = tuple(int(n) & 255 for n in values["productVersion"].split("."))
        if values.get("VISIBLE") is True and own.get("id"):
            modules.append({"dynamics": "compressor"}.get(own["id"], own["id"]))
    return {"chunk": MAGIC + packed[:len(packed) - len(z.unused_data)], "version": version, "plugin": plugin,
            "modules": ",".join(modules) or MODULES}


def collect(folder, should_stop=lambda: False):
    """Every preset in a folder: ([{name, path in the folder, ...read()}], how many repeats, [(file, why)] that can't be read)."""
    found, seen, repeats, bad = [], set(), 0, []
    for f in sorted(p for p in folder.rglob("*") if p.suffix.lower() in KINDS and p.is_file()):
        if should_stop():
            raise Cancelled()
        blob = f.read_bytes()
        try:
            preset = read(blob)
        except ValueError as e:
            bad.append((f.name, FOR_GROSS_BEAT if grossbeat.inside(blob) else str(e)))
            continue
        if (f.stem, preset["chunk"]) in seen:           # packs often hold each other's presets
            repeats += 1
            continue
        seen.add((f.stem, preset["chunk"]))
        found.append({"name": f.stem, "path": f.relative_to(folder), **preset})
    return found, repeats, bad


# ── Preset files ─────────────────────────────────────────────

def fxp(preset):
    """The preset as a VST2 .fxp, for ShaperBox's own Load FXP."""
    major, minor, patch = preset["plugin"]
    name = preset["name"].encode("latin-1", "replace")[:27].ljust(28, b"\0")
    body = (b"FPCh" + struct.pack(">I", 1) + VST2_ID + struct.pack(">II", major << 16 | minor << 8 | patch, 1) + name
            + struct.pack(">I", len(preset["chunk"])) + preset["chunk"])
    return b"CcnK" + struct.pack(">I", len(body)) + body


def vst3(preset):
    """The preset as a .vstpreset, for the preset menu of a VST3 host."""
    return vstpreset.build(VST3_ID, preset["chunk"])


WRITE = {"fxp": fxp, "vstpreset": vst3}


def _save(presets, kind, save_to, title, progress, should_stop):
    out = free_path(save_to, f"{clean(title)} {kind.upper()}")
    out.mkdir(parents=True)
    try:
        for n, p in enumerate(presets):
            if should_stop():
                raise Cancelled()
            folder = out / p["path"].parent
            folder.mkdir(parents=True, exist_ok=True)
            free_path(folder, p["name"], f".{kind}").write_bytes(WRITE[kind](p))       # a pack can have One.fst and One.fxp
            progress((n + 1) / len(presets))
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)
        raise
    return out


# ── ShaperBox's library ──────────────────────────────────────

def open_hosts():
    """The music programs that are open now. ShaperBox reads its library when it loads and may write to it any time."""
    if system.WINDOWS:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace", check=True, **system.QUIET).stdout
        names = {row[0] for row in csv.reader(out.splitlines()) if row}
    else:
        out = subprocess.run(["ps", "ax", "-o", "comm="], capture_output=True, text=True, errors="replace", check=True).stdout
        names = {app[1] for app in re.finditer(r"([^/\n]+)\.app/Contents/MacOS/", out)}
    return [host for host, pattern in HOSTS.items() if any(re.match(pattern, n, re.I) for n in names)]


def _file(key):
    return LIBRARY / key[0] / key[1] / f"{key}.dat"


def _connect():
    """The library's database, if it's one we know how to write to."""
    db = LIBRARY / "presets.db"
    if not db.is_file():
        raise Problem("ShaperBox 3 has no library on this computer yet. Open ShaperBox once, then try again")
    con = sqlite3.connect(db, timeout=3, isolation_level=None)
    try:
        if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise Problem("ShaperBox's library is damaged, so nothing was changed")
        for table, columns in COLUMNS.items():
            if [r[1] for r in con.execute(f"PRAGMA table_info({table})")] != columns:
                raise Problem("This version of ShaperBox keeps its library in a way PostProcess doesn't know, so nothing was changed. "
                              "Save the presets as .fxp instead")
    except BaseException:
        con.close()
        raise
    return con


def _back_up(con):
    KEPT.mkdir(parents=True, exist_ok=True)
    dest = free_path(KEPT, time.strftime("presets %Y-%m-%d %H.%M.%S"), ".db")
    with closing(sqlite3.connect(dest)) as copy:
        con.backup(copy)
    for old in sorted(KEPT.glob("presets *.db"), key=lambda p: p.stat().st_mtime)[:-BACKUPS]:
        old.unlink(missing_ok=True)


def _history():
    try:
        return json.loads((KEPT / "added.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _one_at_a_time(f):
    @functools.wraps(f)
    def alone(*args):
        with _busy:
            return f(*args)
    return alone


def _change(work):
    """Run work(con) in one transaction, with the hosts closed and a backup made."""
    try:
        hosts = open_hosts()
        if hosts:
            raise Problem(f"Close {' and '.join(hosts)} first, then try again. ShaperBox's library can't be changed while it may be open")
        with closing(_connect()) as con:
            _back_up(con)
            con.execute("BEGIN IMMEDIATE")
            try:
                done = work(con)
                con.execute("COMMIT")
                return done
            except BaseException:
                if con.in_transaction:
                    con.execute("ROLLBACK")
                raise
    except sqlite3.OperationalError as e:
        raise Problem(f"ShaperBox's library is in use. Close your music programs and try again ({e})") from e
    except (OSError, sqlite3.Error, subprocess.SubprocessError) as e:
        raise Problem(f"Couldn't change ShaperBox's library: {e}") from e


@_one_at_a_time
def add(presets, title, progress, should_stop):
    """Add presets under MY PRESETS. Returns (how many, how many it already had)."""
    before, new = _history(), []

    def work(con):
        keys, names = _there(con)
        had = 0
        for n, p in enumerate(presets):
            if should_stop():
                raise Cancelled()
            here, name, key = has(p["name"], p["chunk"], keys, names)
            if here:
                had += 1
                continue
            keys.add(key); names.add(name); new.append(key)
            _file(key).parent.mkdir(parents=True, exist_ok=True)
            _file(key).write_bytes(p["chunk"])
            con.execute("INSERT INTO presets VALUES (?, ?, '', '0', ?, ?)", (key, name, p["version"], p["modules"]))
            # What ShaperBox notes down for its cloud when you save a preset yourself
            parts = {"author": "", "custom": p["modules"], "liked": "0", "name": name, "version": str(p["version"])}
            for command, column, value in [("new__begin", "", ""), *(("new__part", c, v) for c, v in parts.items()), ("new__end", "", "")]:
                con.execute("INSERT INTO queue VALUES (?, 'presets', ?, '', ?, ?, 0)", (command, key, column, value))
            progress((n + 1) / len(presets))
        if new:                     # before the commit: an undo that finds less than it expects is fine, the reverse isn't
            write_private(KEPT / "added.json", json.dumps([*before, {"title": title, "when": time.time(), "keys": new}]))
        return len(new), had

    try:
        return _change(work)
    except BaseException:
        for key in new:
            _file(key).unlink(missing_ok=True)
        if new and KEPT.is_dir():
            write_private(KEPT / "added.json", json.dumps(before))
        raise


def there():
    """What the library has now, for has(): the presets and the names in MY PRESETS."""
    with closing(sqlite3.connect(f"{(LIBRARY / 'presets.db').as_uri()}?mode=ro", uri=True, timeout=3)) as con:
        return _there(con)


def _there(con):
    return {r[0] for r in con.execute("SELECT hash FROM presets")}, {r[0] for r in con.execute("SELECT name FROM presets WHERE author = ''")}


def has(name, chunk, keys, names):
    """(is this preset in the library, the name it has or would get, its key). Another preset with this name? Then this one is "name 2"."""
    own, k = name, 1
    while True:
        key = hashlib.md5(chunk + own.encode("utf-8", "replace")).hexdigest()
        if key in keys or own not in names:
            return key in keys, own, key
        k += 1
        own = f"{name} {k}"


def last_added():
    """{title, when, count} of what undo() would take out, or None."""
    past = _history()
    return {"title": past[-1]["title"], "when": past[-1]["when"], "count": len(past[-1]["keys"])} if past else None


@_one_at_a_time
def undo():
    """Take the last batch out of the library again. Returns how many presets that were."""
    past = _history()
    if not past:
        raise Problem("There's nothing to undo")
    keys = past[-1]["keys"]

    def work(con):
        gone = [k for k in keys if con.execute("DELETE FROM presets WHERE hash = ? AND author = ''", (k,)).rowcount]
        for k in gone:
            con.execute("DELETE FROM queue WHERE table_name = 'presets' AND row_key = ?", (k,))
        return gone

    gone = _change(work)
    for key in gone:
        _file(key).unlink(missing_ok=True)
    write_private(KEPT / "added.json", json.dumps(past[:-1]))
    return len(gone)


# ── The whole job ────────────────────────────────────────────

def run(source, title, kind, save_to, log=print, progress=lambda f: None, should_stop=lambda: False):
    """ShaperBox presets from a folder or zip, as files of a kind ("fxp", "vstpreset") into save_to."""
    with tempfile.TemporaryDirectory(prefix="postprocess-") as tmp:
        folder = Path(source)
        if folder.is_file():
            unpack(folder, tmp, KINDS)
            folder = Path(tmp)
        presets, repeats, bad = collect(folder, should_stop)
        for name, why in bad:
            log(f"  {name}: {why}")
        gross = sum(why == FOR_GROSS_BEAT for _, why in bad)
        if not presets and gross:
            raise OnlyGrossBeat("These are presets for Gross Beat, not for ShaperBox")
        if not presets:
            raise Problem("None of these files has a ShaperBox preset in it" if bad else "There are no .fst, .fxp or .vstpreset files in it")
        out = _save(presets, kind, save_to, title, progress, should_stop)
    log(f"  {title}: {len(presets)} saved as .{kind} in {out}, {repeats} repeats, {len(bad)} without a preset")
    return {"to": kind, "added": len(presets), "had": 0, "repeats": repeats, "gross": gross, "bad": [name for name, why in bad if why != FOR_GROSS_BEAT],
            "output": str(out)}
