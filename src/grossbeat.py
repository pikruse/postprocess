# src/grossbeat.py
"""Gross Beat presets (.fst): into FL Studio's own list, or as banks (.fxb) for the separate plugin in other programs.

FL lists every .fst in a plugin's folder of the user data folder, and shows a folder in there as a section. A preset goes
there as it is. A mixer preset is for a whole mixer track, so its Gross Beat is copied into a preset of its own.

FL and the plugin store the same thing, the state that Gross Beat writes: its settings, then 36 time and 36 volume
slots with their names and curves. A bank is a standard VST2 file around Image-Line's own small header around that state.
So the state is copied as it is, after a check that it's complete. The plugin has one program, so every preset is a bank.

Nobody documents the header. It's written the way the Windows VST's own code reads it.
"""
import contextlib
import shutil
import struct
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from src import system
from src.daw.common import Cancelled, clean, free_path, unpack
from src.daw.flp import Events, events

KINDS = {".fst"}
PLUGIN, VST2_ID = "Gross Beat", b"IGBe"
MARKS = PLUGIN.encode(), PLUGIN.encode("utf-16-le")
NEWEST = 0x80003                            # the last state version there is. The plugin refuses anything above
SLOTS = 2 * 36
NAME, STATE = 201, 213                      # FL's events: which plugin, and its state. A slot in the mixer starts and ends with them
SAVED_BY = {199, 159, 28, 37}               # which FL wrote the file. It decides how FL reads the rest
PLUGIN_PRESET = 0x30                        # the kind of .fst, in its header. A mixer track's is 0x40


class Problem(ValueError):
    """Something the user can read and act on."""


# ── Reading .fst ─────────────────────────────────────────────

def presets(blob):
    """Every Gross Beat in an .fst, as (state, an .fst with only that). A mixer preset can hold several, next to other plugins."""
    found, saved_by, slot, plugin = [], [], [], ""
    try:
        kind, = struct.unpack_from("<H", blob, 8)
        for event, value in events(blob):
            if event == NAME:               # UTF-16 since FL 12
                plugin, slot = value.decode("utf-16-le" if value[1:2] == b"\0" else "latin-1", "replace").rstrip("\0"), []
            slot.append((event, value))
            if event in SAVED_BY and not plugin:
                saved_by.append((event, value))
            elif event == STATE and plugin == PLUGIN:
                found.append((value, blob if kind == PLUGIN_PRESET else _preset(blob, saved_by + slot)))
    except (IndexError, struct.error):
        raise ValueError("the file is cut off") from None
    return found


def _preset(blob, parts):
    """An .fst with these events, for a plugin. The rest of its header is the same in every kind."""
    e = Events()
    for event, value in parts:
        (e.num if isinstance(value, int) else e.data)(event, value)
    return blob[:8] + struct.pack("<H", PLUGIN_PRESET) + blob[10:18] + struct.pack("<I", len(e.buf)) + bytes(e.buf)


def inside(blob):
    try:
        return any(mark in blob for mark in MARKS) and bool(presets(blob))
    except ValueError:
        return False


def check(state):
    """Walk through a state the way the plugin does. ValueError if it doesn't end where it should."""
    try:
        version, = struct.unpack_from("<I", state)
        if version > NEWEST:
            raise ValueError("it's from a newer Gross Beat than PostProcess knows")
        version = version >> 16 or version                  # 8, 4 ... in older files, 0x80003 in new ones
        at = 4 + (36 if version >= 2 else 32) + 9 - (version < 3) - (version < 5)
        for _ in range(SLOTS):
            size, at = state[at], at + 1                    # the slot's name
            if size == 255:
                (size,), at = struct.unpack_from("<I", state, at), at + 4
            at += size + 15
            _, curve, points = struct.unpack_from("<III", state, at)
            if curve not in (2, 3):
                raise ValueError("the preset inside is damaged")
            at += 12 + 24 * points + 20
    except (IndexError, struct.error):
        raise ValueError("the preset inside is cut off") from None
    if at != len(state):
        raise ValueError("the preset inside is damaged")


def collect(folder, should_stop=lambda: False):
    """Every Gross Beat preset in a folder: ([{name, path in the folder, state, fst}], how many repeats, how many files for
    other plugins, [(file, why)] that can't be read)."""
    found, seen, repeats, other, bad = [], set(), 0, 0, []
    for f in sorted(p for p in folder.rglob("*") if p.suffix.lower() in KINDS and p.is_file()):
        if should_stop():
            raise Cancelled()
        blob = f.read_bytes()
        try:
            mine = presets(blob) if any(mark in blob for mark in MARKS) else []
            for state, _ in mine:
                check(state)
        except ValueError as e:
            bad.append((f.name, str(e)))
            continue
        other += not mine
        for state, fst in mine:
            if (f.stem, state) in seen:                     # packs often hold each other's presets
                repeats += 1
                continue
            seen.add((f.stem, state))
            found.append({"name": f.stem, "path": f.relative_to(folder), "state": state, "fst": fst})
    return found, repeats, other, bad


# ── Writing .fxb ─────────────────────────────────────────────

def fxb(name, state):
    """One preset as a VST2 bank. The outside is big-endian like every .fxb, Image-Line's part little-endian."""
    title = name.encode("latin-1", "replace")[:23].ljust(24, b"\0")
    chunk = (struct.pack("<IBI", 0x7FFFFFFA, 0, 1)          # 0: not claiming that a registered plugin saved it
             + struct.pack("<I", 0)                         # no settings for the plugin as a whole
             + struct.pack("<I", 1) + title                 # one program, and its name
             + struct.pack("<IQ", 1, 0) + struct.pack("<I", 0)              # no controller links, no flags
             + struct.pack("<I", len(state)) + state)
    body = b"FBCh" + struct.pack(">I", 1) + VST2_ID + struct.pack(">II", 1, 1) + bytes(128) + struct.pack(">I", len(chunk)) + chunk
    return b"CcnK" + struct.pack(">I", len(body)) + body


@contextlib.contextmanager
def _unpacked(source, log, should_stop):
    """What collect() finds in a folder or zip."""
    with tempfile.TemporaryDirectory(prefix="postprocess-") as tmp:
        folder = Path(source)
        if folder.is_file():
            unpack(folder, tmp, KINDS)
            folder = Path(tmp)
        found, repeats, other, bad = collect(folder, should_stop)
        for name, why in bad:
            log(f"  {name}: {why}")
        if not found:
            raise Problem("The Gross Beat presets in it are damaged" if bad else "None of these files has a Gross Beat preset in it. For ShaperBox, "
                          "choose something else under Presets go" if other else "There are no .fst files in it")
        yield found, repeats, other, [name for name, _ in bad]


def run(source, title, save_to=None, log=print, progress=lambda f: None, should_stop=lambda: False):
    """Gross Beat presets from a folder or zip into save_to, as one bank each, in the same folders."""
    with _unpacked(source, log, should_stop) as (found, repeats, other, bad):
        out = free_path(save_to, f"{clean(title)} Gross Beat")
        out.mkdir(parents=True)
        try:
            for n, p in enumerate(found):
                if should_stop():
                    raise Cancelled()
                into = out / p["path"].parent
                into.mkdir(parents=True, exist_ok=True)
                free_path(into, p["name"], ".fxb").write_bytes(fxb(p["name"], p["state"]))
                progress((n + 1) / len(found))
        except BaseException:
            shutil.rmtree(out, ignore_errors=True)
            raise
    log(f"  {title}: {len(found)} saved as .fxb in {out}, {repeats} repeats, {other} for other plugins, {len(bad)} damaged")
    return {"to": "fxb", "added": len(found), "had": 0, "repeats": repeats, "other": other, "bad": bad, "output": str(out)}


# ── Into FL Studio ───────────────────────────────────────────

def fl_folder():
    """Where FL lists the user's own Gross Beat presets, or None if FL was never opened here. Only reads FL's settings:
    macOS asks for permission as soon as a program looks in Documents."""
    data = None
    if system.WINDOWS:
        import winreg
        with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Image-Line\Shared\Paths") as key:
            data = winreg.QueryValueEx(key, "Shared data")[0]
    else:                                                       # on a Mac, FL keeps a registry of its own
        try:
            tree = ElementTree.parse(Path.home() / "Library/Preferences/Image-Line/reg.xml")
        except (OSError, ElementTree.ParseError):
            return None
        keys = "/".join(f"Key[@Name='{k}']" for k in ("HKEY_CURRENT_USER", "Software", "Image-Line", "Shared", "Paths"))
        data = tree.findtext(f"./Key/{keys}/Value[@Name='Shared data']")
    fl = Path(str(data or "").strip() or Path.home() / "Documents/Image-Line") / "FL Studio"
    return None if system.WINDOWS and not fl.is_dir() else fl / "Presets/Plugin presets/Effects/Gross Beat"


def add(source, title, log=print, progress=lambda f: None, should_stop=lambda: False):
    """Gross Beat presets from a folder or zip into FL Studio's list. Several get a section with this title."""
    folder = fl_folder()
    with _unpacked(source, log, should_stop) as (found, repeats, other, bad):
        try:
            if not folder:
                raise FileNotFoundError
            next(folder.parents[3].iterdir(), None)             # FL's own folder: it made that, or it isn't here
        except (FileNotFoundError, NotADirectoryError):
            raise Problem("FL Studio has no folder for presets on this computer. Open it once and try again. For the separate Gross Beat "
                          "plugin, choose .fxb banks under Presets go") from None
        have = set()
        for f in folder.rglob("*"):
            if f.suffix.lower() in KINDS and f.is_file():
                with contextlib.suppress(ValueError):
                    have.update(state for state, _ in presets(f.read_bytes()))
        section = clean(title) if len(found) > 1 else ""
        into, new = folder / section, []
        try:
            for n, p in enumerate(found):
                if should_stop():
                    raise Cancelled()
                if p["state"] not in have:
                    into.mkdir(parents=True, exist_ok=True)
                    new.append(free_path(into, p["name"], ".fst"))
                    new[-1].write_bytes(p["fst"])
                progress((n + 1) / len(found))
        except BaseException:
            for f in new:
                f.unlink(missing_ok=True)
            if section and new:
                with contextlib.suppress(OSError):              # it had presets before
                    into.rmdir()
            raise
    had = len(found) - len(new)
    log(f"  {title}: {len(new)} added to Gross Beat in {into}, {had} already there, {repeats} repeats, {other} for other plugins, {len(bad)} damaged")
    return {"to": "fl", "added": len(new), "had": had, "repeats": repeats, "other": other, "bad": bad, "section": section,
            "output": str(new[0] if new and not section else into if into.exists() else folder)}
