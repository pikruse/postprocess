# src/presets.py
"""Presets for any plugin: what's in a folder or zip, where each one goes on this computer, and putting it there.

A preset goes into the plugin's own library if it's one of the plugin's own files or can become one, because every program shows it then.
Any other .fst goes into FL Studio's lists. Both are folders with files in them, except for ShaperBox (see shaperbox.py).

An .fst has the plugin's state in it, as the plugin wrote it. For these plugins that's their own file, wrapped differently:

    Serum       .fxp is the usual VST2 header in front of the state
    u-he's      .h2p is the state without its first line
    Spire       .spf2 has the same values as the state, but with names. The state is a list of them, in the order of daw/spire.txt
    Nexus       only Nexus itself can tell, so it's asked when the preset is added (see nexus.py)

Nobody documents this. It comes from comparing states with the plugins' own files. States of other plugins (ZENOLOGY, Looperator, Serum 2)
look different from their files, so those stay .fst.
"""
import base64
import contextlib
import hashlib
import json
import math
import os
import re
import struct
import time
import zipfile
import zlib
from collections import Counter
from pathlib import Path, PurePosixPath

from src import fst, grossbeat, nexus, shaperbox, system
from src.app import DATA, write_private
from src.daw.common import MAX_UNPACKED, Cancelled, clean, free_path

KINDS = {".fst", ".fxp", ".fxb", ".vstpreset", ".serumpreset", ".h2p", ".spf2", ".sbl", ".sbe2", ".impreset", ".bin"}
# Presets that only their own program or plugin can import. They're counted, so nobody wonders where they went
OTHER = {".prt_omn": "Omnisphere", ".svz": "ZENOLOGY (.svz)", ".sbf": "Spire before 1.5", ".spf": "Spire before 1.5", ".vital": "Vital",
         ".phaseplant": "Phase Plant", ".adg": "Ableton Live racks", ".adv": "Ableton Live devices", ".aupreset": "Audio Units", ".nksf": "Komplete Kontrol"}
BANK_SOUND = 23168                          # the size of a sound in ZENOLOGY's newest banks
TOO_LARGE = 64 << 20                        # the largest real ones are a few MB
ADDED = DATA / "presets.json"               # what was added, for undo
BATCHES = 50
VST2_NAMES = {"XfsX": "Serum", "NEXU": "Nexus", "CGL3": "ShaperBox 3", "T2DI": "ElectraX"}
# Plugins that people save a mixer track for. They're also taken out of it, unlike the EQ and compressor next to them
WORTH_TAKING = re.compile(r"gross beat|shaperbox|looperator|effectrix|autochroma|serum|hive|spire|nexus|zenology", re.I)
ROAMING = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") if system.WINDOWS else system.APP_DATA


class Problem(ValueError):
    """Something the user can read and act on."""


# ── The plugins' own libraries ───────────────────────────────

def _spire_folder():
    """Spire asks for a workspace folder, and keeps the answer in its settings."""
    try:
        return Path(json.loads((ROAMING / "RevealSound/spire_config.json").read_text(encoding="utf-8"))["workspace_dir"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _u_he_folder(plugin):
    if system.WINDOWS:
        data = system.DOCUMENTS / f"u-he/{plugin}.data"
        return data / f"UserPresets/{plugin}" if data.is_dir() else None
    mine = Path.home() / "Library/Audio/Presets/u-he" / plugin
    return mine if mine.is_dir() or (Path("/Library/Audio/Presets/u-he") / plugin).is_dir() else None


def _folder(name):
    """Where a plugin keeps presets on this computer, if it's here at all."""
    if system.WINDOWS:
        serum, shared = system.DOCUMENTS / "Xfer", Path(os.environ.get("PUBLIC") or r"C:\Users\Public")
    else:
        serum, shared = Path("/Library/Audio/Presets/Xfer Records"), Path("/Users/Shared")
    spots = {"Serum": serum / "Serum Presets/Presets", "Serum 2": serum / "Serum 2 Presets/Presets", "Spire": _spire_folder(),
             "Looperator": system.DOCUMENTS / "Sugar Bytes/Looperator/Presets", "Effectrix 2": system.DOCUMENTS / "Sugar Bytes/Effectrix2/Presets",
             "Nexus": (shared / "reFX/nexus" if system.WINDOWS else nexus.home()) / nexus.USER, "ZENOLOGY": ROAMING / "Roland Cloud/ZENOLOGY",
             "autochroma": ROAMING / "imagiro/autochroma/Presets"}
    return spots[name] if name in spots else _u_he_folder(name)


class Place:
    """One of the lists that presets go into: a plugin's own library, or one of FL's."""

    def __init__(self, title, folder, own=True, here=True):
        self.title, self.folder = title, folder
        self.own = own                      # the plugin's library, and not one of FL's lists
        self.here = here                    # False: FL hasn't found this plugin on this computer
        self.id = title if own else str(folder)

    @property
    def alone(self):
        """The folder for a preset that isn't part of a pack."""
        return "User" if self.own and self.title in ("Serum", "Serum 2", "Looperator", "Effectrix 2") else ""

    def keys(self, sizes):
        """What's in it already. FL's presets are compared by the state in them. Of the others it only reads those with a size in sizes."""
        found = nexus.added() if self.own and self.title == "Nexus" else set()
        for f in self.folder.rglob("*"):
            kind = f.suffix.lower()
            if kind not in KINDS or not f.is_file():
                continue
            with contextlib.suppress(OSError, ValueError):
                if kind == ".fst" and self.title not in ("Mixer presets", "Channel presets"):
                    found.update(_key(p.state) for p in fst.read(f.read_bytes())[1])
                elif kind == ".bin" or f.stat().st_size in sizes:       # ZENOLOGY rewrites its banks
                    found |= _keys(kind, f.read_bytes())
        return found

    def write(self, name, kind, data, pack):
        """Save one preset. Returns the files and the folder it made."""
        flat = self.own and self.title in ("ZENOLOGY", "Nexus")                 # they don't show folders in there
        folder = self.folder / ("" if flat else pack)
        made = [f for f in (folder, *folder.parents) if not f.is_dir()]
        folder.mkdir(parents=True, exist_ok=True)
        f = free_path(folder, name, {".sbl": ".sbL", ".serumpreset": ".SerumPreset"}.get(kind, kind))
        files = [(f, data)]
        if kind == ".bin":                  # ZENOLOGY keeps the stars you give in a file next to each bank
            files.append((f.with_suffix(".fzi"), b"KoaFziFile00001 PG-ZNLGY" + bytes(8 * len(_sounds(data)))))
        for path, blob in files:
            path.write_bytes(blob)
        return [path for path, _ in files], made


class Places:
    """The places on this computer, each looked up once."""

    def __init__(self):
        self.fl, self.plugins, self._known, self.closed = fst.folder(), fst.Plugins(), {}, set()
        self.nexus, self.silent = nexus.plugin(), nexus.silent()        # the Nexus that can make presets of states, and which it can't play

    def _open(self, folder):
        try:
            next(folder.iterdir(), None)
            return True
        except PermissionError:
            self.closed.add(str(folder))    # macOS asks once, and remembers a no
        except OSError:
            pass
        return False

    def _get(self, key, make):
        if key not in self._known:
            self._known[key] = make()
        return self._known[key]

    def library(self, name):
        if name == "ShaperBox":
            return self._get(name, lambda: Place(name, shaperbox.LIBRARY) if (shaperbox.LIBRARY / "presets.db").is_file() else None)

        def look():
            if name == "Serum" and self.library("Serum 2"):         # it plays Serum 1's presets, and has its own folder for them
                return self.library("Serum 2")
            folder = _folder(name)
            here = folder and ("u-he" in folder.parts or self._open(folder))       # u-he's own presets are elsewhere, so this one may be new
            return Place(name, folder) if here else None
        return self._get(name, look)

    def fl_list(self, title, *path, here=True):
        return self._get(path, lambda: Place(title, self.fl.joinpath(*path), own=False, here=here)
                         if self.fl and self._get("fl", lambda: self._open(self.fl.parent)) else None)

    def fl_plugin(self, plugin):
        """FL's list for one plugin."""
        kind = "Generators" if plugin.generator else "Effects"
        if not plugin.wrapped:
            return self.fl_list(plugin.name, "Plugin presets", kind, _safe(plugin.name))
        name = self.plugins.find(plugin)
        return self.fl_list(name or plugin.name, "Plugin presets", kind, _safe(f"{fst.WRAPPER} - {name or plugin.name}"), here=bool(name))


def _safe(name):
    """A file name with nothing in it that macOS or Windows can't have."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name).strip(" .") or "untitled"


# ── Reading a preset ─────────────────────────────────────────

def _fxp(name, vst2, chunk):
    """The usual VST2 file for one preset, with the sizes like Serum writes them."""
    title = name.encode("latin-1", "replace")[:27].ljust(28, b"\0")
    body = b"FPCh" + struct.pack(">I", 1) + vst2 + struct.pack(">II", 1, 1) + title + struct.pack(">I", len(chunk)) + chunk
    return b"CcnK" + struct.pack(">I", len(body) + 8) + body


SPIRE_COUNTS = {714, 722, 725}              # how many values a sound has in Spire 1.0, 1.1 and 1.5
SPIRE_CENTER = {"pitch_shift", "pitch_fine"}        # what 1.0 doesn't have is 0, except for these. They're in the middle


def _spire(plugin):
    """The sound in a Spire state: its values, and what Spire knows about it. There are two kinds of state, and FL's record of the VST3
    has another list around it."""
    chunk = plugin.chunk or b""
    if chunk[:3] == b"sbf":                 # a whole bank, with the sound that's in use in front of it
        count, = struct.unpack_from("<I", chunk, 3)
        if count not in SPIRE_COUNTS:
            raise ValueError("a version of Spire that nobody has seen")
        return [float(f"{v:.6g}") for v in struct.unpack_from(f"<{count}f", chunk, 7)], {}
    packed = re.search(rb"[A-Za-z0-9+/]{200,}=*", plugin.state)
    state = json.loads(zlib.decompressobj(-15).decompress(base64.b64decode(packed[0]), TOO_LARGE))
    return state["preset"]["params"], state["preset_meta"]


def _spf2(plugin):
    """Spire 1.5's own file from a state of any version, written like Spire does. None if there's no sound in it that can be read."""
    try:
        values, about = _spire(plugin)
        names = Path(__file__).with_name("daw").joinpath("spire.txt").read_text(encoding="utf-8").split()
        if len(values) not in SPIRE_COUNTS or not all(math.isfinite(v) for v in values):
            return None
        values = [*values, *(0.5 if name in SPIRE_CENTER else 0 for name in names[len(values):])]
        settings = {name: int(v) if v == int(v) else v for name, v in zip(names, values) if name != "-"}
        tags = [str(t) for t in about.get("tags", [])][:5]
        out = {**{k: str(about.get(k, "")) for k in ("author", "vendor", "bank", "notes", "icon")}, "favorite": "no", "tags": tags + [""] * (5 - len(tags)),
               "parameters": settings}
        return (json.dumps(out, indent=2, ensure_ascii=False) + "\n").encode()
    except (ValueError, KeyError, TypeError, AttributeError, struct.error, zlib.error):
        return None


def _own_file(name, plugin):
    """The plugin's own file from a preset FL saved: (library, kind, contents), or None if it can't become one. For Nexus it's still the
    state: add() lets Nexus make the file."""
    chunk = plugin.chunk or b""
    if chunk[:1] == b"\x78" and (plugin.vst2 == "XfsX" or plugin.vst3.startswith("565354" + b"XfsX".hex().upper())):
        with contextlib.suppress(zlib.error):
            z = zlib.decompressobj()
            z.decompress(chunk, TOO_LARGE)
            if z.eof:
                return "Serum", ".fxp", _fxp(name, b"XfsX", chunk)
    start = chunk.find(b"#pgm=", 0, 16)
    if start >= 0 and _u_he(chunk):
        return _u_he(chunk), ".h2p", chunk[chunk.index(b"\n", start) + 1:]
    if plugin.name.lower().startswith("spire"):
        made = _spf2(plugin)
        if made:
            return "Spire", ".spf2", made
    if plugin.vst2 == "NEXU" or "nexus" in plugin.name.lower():
        state = nexus.state(chunk or plugin.state)
        if state:
            return "Nexus", ".fxp", state
    if plugin.name.startswith("ShaperBox"):
        with contextlib.suppress(ValueError):
            return "ShaperBox", ".fst", shaperbox.read(plugin.state)["chunk"]
    return None


def _u_he(text):
    """Which u-he plugin a preset is for. It's a line in it."""
    found = re.search(rb"^#AM=([\w .+-]{1,40}?)\r?$", text[:20000], re.M)
    return found and clean(found[1].decode()) if found else None


def _sounds(bank):
    """The sounds in a ZENOLOGY bank."""
    try:
        data = zlib.decompressobj().decompress(bank[96:], TOO_LARGE)
        start, size, count = struct.unpack_from("<III", data, 4)
    except (zlib.error, struct.error):
        raise ValueError("the file is damaged") from None
    if size < 32 or not count or len(data) < start + size * count:
        raise ValueError("the file is damaged")
    return [data[at:at + size] for at in range(start, start + size * count, size)]


def _body(kind, blob):
    """The part of a file that makes it the same preset. The header of an .fxp has the name in it. In a ZENOLOGY bank it's the sounds without
    the stars you gave them, and of an older bank only their names: ZENOLOGY turns those into its newest kind, where all the rest is different."""
    if kind == ".bin":
        sounds = _sounds(blob)
        return b"".join(s[:4] + s[5:] for s in sounds) if len(sounds[0]) == BANK_SOUND else _names(sounds)
    return blob[60:] if kind == ".fxp" and blob[8:12] == b"FPCh" else blob


def _names(sounds):
    return b"".join(s[16:32] for s in sounds)


def _keys(kind, blob):
    """Everything this file could have been before the plugin rewrote it."""
    return {_key(_body(kind, blob))} | ({_key(_names(_sounds(blob)))} if kind == ".bin" else set())


def _key(data):
    return hashlib.sha1(data).hexdigest()


class Option:
    """A place a preset could go, and what the file there would be."""

    def __init__(self, place, kind, data, key=None):
        self.place, self.kind, self.data, self.key = place, kind, data, key or _key(_body(kind, data))


def _read_fst(name, blob, places):
    kind, plugins = fst.read(blob)
    one = kind == fst.PLUGIN
    if one and not plugins:
        raise ValueError("there's no plugin in it")
    taken = [p for p in plugins if one or WORTH_TAKING.search(p.name)]
    for p in taken:
        if p.name == grossbeat.PLUGIN and not p.wrapped:
            grossbeat.check(p.state)
        options, own = [], _own_file(name, p)
        if own and (own[0] != "Nexus" or places.nexus):
            options.append(Option(places.library(own[0]), *own[1:]))
        options.append(Option(places.fl_plugin(p), ".fst", p.fst, _key(p.state)))
        yield p.name, options, False
    if not one:
        title = "Mixer presets" if kind == fst.MIXER else "Channel presets"
        yield title, [Option(places.fl_list(title, title), ".fst", blob)], bool(taken)


def _read_vst2(kind, blob, places):
    """An .fxp or .fxb. FL lists those too, whatever they're for."""
    at = {b"FPCh": 56, b"FBCh": 156}.get(blob[8:12], 0)         # where the size of the plugin's part is
    if blob[:4] != b"CcnK" or len(blob) < max(28, at + 4) or at and at + 4 + struct.unpack_from(">I", blob, at)[0] > len(blob):
        raise ValueError("the file is damaged")
    vst2, one, options = blob[16:20].decode("latin-1"), blob[8:12] in (b"FPCh", b"FxCk"), []
    name = VST2_NAMES.get(vst2) or places.plugins.by_id(vst2) or f"Plugin {vst2}"
    if shaperbox.MAGIC in blob:
        options.append(Option(places.library("ShaperBox"), ".fst", shaperbox.read(blob)["chunk"]))
    elif vst2 in ("XfsX", "NEXU") and one:
        options.append(Option(places.library(name), ".fxp", blob))
    options.append(Option(places.fl_list(name, "Plugin presets", "VST", _safe(name), here=places.plugins.has(name)), kind, blob))
    return name, options


def read(name, kind, blob, places):
    """Every preset in one file: (plugin, its Options with the best first, is it a whole track whose plugins are here as well).
    ValueError if it's damaged."""
    if kind == ".fst":
        yield from _read_fst(name, blob, places)
        return
    if kind in (".fxp", ".fxb"):
        yield *_read_vst2(kind, blob, places), False
        return
    if kind == ".vstpreset":
        if shaperbox.MAGIC in blob:
            yield "ShaperBox", [Option(places.library("ShaperBox"), ".fst", shaperbox.read(blob)["chunk"])], False
        elif blob[:4] == b"VST3":
            yield places.plugins.vst3.get(blob[8:40].decode("latin-1").upper(), "VST3 plugins") + " (.vstpreset)", [], False
        else:
            raise ValueError("the file is damaged")
        return
    if kind == ".bin" and blob[:4] != b"SVZa":          # not everything called .bin is a bank
        return
    words = len(blob) // 4
    library, fine = {
        ".serumpreset": ("Serum 2", blob[:9] == b"XferJson\0"),
        ".h2p": (_u_he(blob) or "u-he", b"#AM=" in blob),
        ".spf2": ("Spire", b'"parameters"' in blob),
        ".sbl": ("Looperator", words > 2 and struct.unpack_from("<I", blob)[0] == words),
        ".sbe2": ("Effectrix 2", bool(blob)),
        ".impreset": ("autochroma", b"<preset" in blob),
        ".bin": ("ZENOLOGY", kind == ".bin" and bool(_sounds(blob)))}[kind]
    if not fine:
        raise ValueError("the file is damaged" if blob else "the file is empty")
    yield library, [Option(places.library(library), kind, blob)], False


# ── What's in a folder ───────────────────────────────────────

class File:
    """A file that may hold presets, on disk or in a zip."""

    def __init__(self, disk, path, size, member=None):
        self.disk, self.path, self.size, self.member = disk, PurePosixPath(path), size, member

    def read(self):
        if self.size > TOO_LARGE:
            raise ValueError("it's too large for a preset")
        if self.member is None:
            return self.disk.read_bytes()
        try:
            with zipfile.ZipFile(self.disk) as z:
                return z.read(self.member)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, KeyError, zlib.error, EOFError):
            raise ValueError("the zip is damaged or has a password") from None


def _in_zip(zipped, path):
    try:
        with zipfile.ZipFile(zipped) as z:
            files = [i for i in z.infolist() if not i.is_dir()]
    except (OSError, zipfile.BadZipFile, NotImplementedError):
        return
    if sum(i.file_size for i in files if PurePosixPath(i.filename).suffix.lower() in KINDS) > MAX_UNPACKED:
        return
    for i in files:
        yield File(zipped, f"{path}/{i.filename}", i.file_size, i.filename)


def files(source, should_stop=lambda: False):
    """Everything in a folder or zip that may hold presets, also in the zips in it. macOS and Windows leave hidden files around."""
    source, found = Path(source), []
    if source.is_file():
        found += _in_zip(source, "") if source.suffix.lower() == ".zip" else [File(source, source.name, source.stat().st_size)]
    else:
        next(source.iterdir(), None)        # says so if it can't be opened. walk() leaves such folders out
        for folder, inside, names in os.walk(source):
            if should_stop():
                raise Cancelled()
            inside.sort()
            for name in sorted(names):
                f, kind = Path(folder, name), Path(name).suffix.lower()
                if kind != ".zip" and kind not in KINDS and kind not in OTHER:
                    continue
                path = f.relative_to(source).as_posix()
                with contextlib.suppress(OSError):
                    found += _in_zip(f, path) if kind == ".zip" else [File(f, path, f.stat().st_size)]
    found = [f for f in found if not f.path.name.startswith("._") and "__MACOSX" not in f.path.parts and f.path.suffix.lower() in KINDS | OTHER.keys()]
    return sorted(found, key=lambda f: f.member is not None)    # of a kit that's there twice, the unpacked one counts


class Preset:
    """One preset that was found, and where it goes. Its contents are read again when it's added: a scan can find thousands."""

    def __init__(self, file, plugin, option, pack, twice):
        self.file, self.plugin, self.place, self.kind, self.key, self.size = file, plugin, option.place, option.kind, option.key, len(option.data)
        self.name, self.pack, self.twice, self.had = _safe(file.path.stem), pack, twice, False

    def load(self, places):
        blob = self.file.read()
        for _, options, _ in read(self.name, self.file.path.suffix.lower(), blob, places):
            for o in options:
                if o.place is self.place and o.key == self.key:
                    return o.data
        raise ValueError("it has changed since")


# Folders in a kit that say what's in them, and not whose kit it is
PLAIN_WORDS = set("presets preset bank banks patches patch sounds sound fst fxp fxb vst vsts plugin plugins synth synths mixer mixers track tracks fx effect "
                  "effects fl studio and the for my misc other gross beat grossbeat serum hive spire nexus zenology looperator effectrix shaperbox "
                  "shaper box autochroma omnisphere electra electrax purity xpand portal kontakt sytrus harmor".split())


def _pack(path, title):
    """Which pack a file is from: the first folder it's in, unless that one only says what's in it."""
    top = re.sub(r"\.zip$", "", path.parts[0], flags=re.I) if len(path.parts) > 1 else ""
    return clean(top if set(re.findall(r"[^\W\d_]+", top.lower())) - PLAIN_WORDS else title)


class Found:
    """What a scan found."""

    def __init__(self, places):
        self.places, self.presets, self.repeats, self.other, self.bad = places, [], 0, Counter(), []
        self.silent = 0                     # Nexus presets that are known to make no sound on this computer

    def listing(self):
        """For the page: the presets this computer doesn't have yet. Each is [its number, name, place, pack, file]."""
        new = [(n, p) for n, p in enumerate(self.presets) if not p.had]
        places, packs = list(dict.fromkeys(p.place for _, p in new)), sorted({p.pack for _, p in new}, key=str.lower)
        where, which = {p: n for n, p in enumerate(places)}, {p: n for n, p in enumerate(packs)}
        return {"presets": [[n, p.name, where[p.place], which[p.pack], str(p.file.path)] for n, p in new], "places": [_about(p) for p in places], "packs": packs,
                "had": len(self.presets) - len(new), "repeats": self.repeats, "silent": self.silent, "other": dict(self.other), "bad": [name for name, _ in self.bad],
                "closed": sorted(self.places.closed)}


def scan(source, title, packs=False, progress=lambda f: None, should_stop=lambda: False):
    """Every preset in a folder or zip, and whether this computer has it already. packs: the folders in it are packs of their own."""
    places = Places()
    found, seen, all_files = Found(places), set(), files(source, should_stop)
    for n, f in enumerate(all_files):
        if should_stop():
            raise Cancelled()
        kind = f.path.suffix.lower()
        if kind in OTHER:
            found.other[OTHER[kind]] += 1
            continue
        try:
            inside = list(read(_safe(f.path.stem), kind, f.read(), places))
        except (OSError, ValueError) as e:
            found.bad.append((f.path.name, str(e)))
            continue
        for plugin, options, twice in inside:
            option = next((o for o in options if o.place), None)
            if not option:
                found.other[plugin] += 1
            elif (option.place.id, option.key) in seen:             # packs often hold each other's presets
                found.repeats += 1
            elif option.place.own and option.place.title == "Nexus" and option.key in places.silent:
                seen.add((option.place.id, option.key))
                found.silent += 1
            else:
                seen.add((option.place.id, option.key))
                found.presets.append(Preset(f, plugin, option, _pack(f.path, title) if packs else clean(title), twice))
        progress(0.9 * (n + 1) / len(all_files))
    mark(found, found.presets)
    return found


def mark(found, some):
    """Look up which of these presets are there already."""
    by_place = {}
    for p in some:
        by_place.setdefault(p.place, []).append(p)
    for place, presets in by_place.items():
        if place.title == "ShaperBox" and place.own:
            try:
                there = shaperbox.there()
            except shaperbox.sqlite3.Error:         # it's looked at again before anything is added
                there = set(), set()
            for p in presets:
                with contextlib.suppress(OSError, ValueError):
                    p.had = shaperbox.has(p.name, p.load(found.places), *there)[0]
        else:
            had = place.keys({p.size for p in presets})
            for p in presets:
                p.had = p.key in had


# ── Adding ───────────────────────────────────────────────────

def add(found, chosen, title, log=print, progress=lambda f: None, should_stop=lambda: False):
    """Put these presets where they go. Either all of it works or nothing stays, except that ShaperBox and Nexus can say no on their own."""
    written, made, boxes, bad, counts, refused = [], [], [], [], Counter(), {}
    asked, played, silent, marks, lines = nexus.Nexus(), {}, {}, [], []
    slow = lambda p: p.place.own and p.place.title == "Nexus" and bool(found.places.nexus)
    done, whole = 0, sum(200 if slow(p) else 1 for p in chosen)         # Nexus needs a second or two for each
    try:
        for p in chosen:
            if should_stop():
                raise Cancelled()
            done += 200 if slow(p) else 1
            name = p.name
            try:
                data = p.load(found.places)
                if slow(p):
                    if "Nexus" in refused:
                        continue
                    name, data = asked.preset(name, _body(p.kind, data))
            except nexus.Silent:
                silent[p.key] = name
                continue
            except nexus.Problem as e:
                refused["Nexus"] = str(e)
                continue
            except (OSError, ValueError) as e:
                bad.append((name, str(e)))
                continue
            if p.place.own and p.place.title == "ShaperBox":
                boxes.append({"name": name, **shaperbox.read(data)})
            else:
                pack = p.pack if len(chosen) > 1 else p.place.alone
                new, folders = p.place.write(name, p.kind, data, pack)
                written += new
                made += folders
                if p.place.own and p.place.title == "Nexus":
                    played[p.key] = str(new[0])
                    marks.append((pack, new[0]))
            counts[p.place] += 1
            progress(done / whole * (0.9 if boxes else 1))
        lines = nexus.bookmark(marks)
        if boxes:
            place = next(p for p in counts if p.own and p.title == "ShaperBox")
            try:
                counts[place], _ = shaperbox.add(boxes, title, lambda f: progress(0.9 + 0.1 * f), should_stop)
            except shaperbox.Problem as e:
                refused["ShaperBox"], counts[place] = str(e), 0
        if refused and not written and not counts.total():
            raise Problem(" ".join(refused.values()))
    except BaseException:
        _remove(written, made)
        nexus.unbookmark(lines)
        nexus.remember({}, silent)
        raise
    finally:
        asked.close()
    nexus.remember(played, silent)
    batch = {"title": title, "when": time.time(), "files": [[str(f), _key(_body(f.suffix, f.read_bytes()))] for f in written], "made": [str(f) for f in made],
             "shaperbox": bool(boxes) and "ShaperBox" not in refused, "bookmarks": lines}
    if written or batch["shaperbox"]:
        write_private(ADDED, json.dumps([*_history(), batch][-BATCHES:]))
    for name, why in bad + [(name, "it makes no sound with what Nexus has here") for name in silent.values()]:
        log(f"  {name}: {why}")
    log(f"  {title}: " + (", ".join(f"{n} to {p.title}{'' if p.own else ' in FL Studio'}" for p, n in counts.items()) or "nothing to add"))
    return {"to": "library", "added": sum(counts.values()), "places": [_about(p, added=n) for p, n in counts.items()], "bad": [name for name, _ in bad],
            "silent": len(silent), "refused": refused, "output": str(written[0].parent) if written else None}


def add_chosen(found, numbers, title, log=print, progress=lambda f: None, should_stop=lambda: False):
    """Add these presets of a scan, by their numbers in it. The scan may be a while ago, so it looks again whether they're there."""
    chosen = [found.presets[n] for n in sorted(set(numbers)) if 0 <= n < len(found.presets)]
    mark(found, chosen)
    new, packs = [p for p in chosen if not p.had], {p.pack for p in chosen}
    return {**add(found, new, packs.pop() if len(packs) == 1 else title, log, progress, should_stop), "had": len(chosen) - len(new)}


def _about(place, **more):
    return {"title": place.title, "own": place.own, "here": place.here, "folder": str(place.folder), **more}


def run(source, title, log=print, progress=lambda f: None, should_stop=lambda: False):
    """All presets in a folder or zip, to where they go."""
    found = scan(source, title, progress=lambda f: progress(f / 2), should_stop=should_stop)
    for name, why in found.bad:
        log(f"  {name}: {why}")
    mine = [p for p in found.presets if not p.twice]            # a mixer preset stays out if what matters in it goes in by itself
    if not mine:
        closed = " and ".join(sorted(found.places.closed))
        raise Problem(f"macOS doesn't let PostProcess into {closed}. Allow it in System Settings, Privacy & Security, Files and Folders" if closed else
                      f"There's nowhere to put these on this computer: {', '.join(found.other)}. Open the plugin or FL Studio once, then try again"
                      if found.other else "The presets in it are damaged" if found.bad else
                      "They make no sound with the expansions that Nexus has on this computer" if found.silent else "There are no presets in it")
    new = [p for p in mine if not p.had]
    result = add(found, new, title, log, lambda f: progress(0.5 + f / 2), should_stop)
    had = Counter(p.place for p in mine if p.had)
    there = {(p["title"], p["folder"]): p for p in result["places"]}
    for place, n in had.items():
        there.setdefault((place.title, str(place.folder)), _about(place, added=0))["had"] = n
    return {**result, "places": sorted(there.values(), key=lambda p: -p["added"]), "had": sum(had.values()), "repeats": found.repeats, "silent": found.silent + result["silent"],
            "other": dict(found.other), "bad": [name for name, _ in found.bad] + result["bad"], "closed": sorted(found.places.closed)}


# ── Undo ─────────────────────────────────────────────────────

def _history():
    try:
        return json.loads(ADDED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _remove(written, made):
    for f in written:
        with contextlib.suppress(OSError):
            Path(f).unlink()
    for folder in sorted(made, key=lambda f: -len(str(f))):
        with contextlib.suppress(OSError):              # only if it's empty
            Path(folder).rmdir()


def last_added():
    """{title, when, count} of what undo() would take out, or None."""
    mine, box = (_history() or [None])[-1], shaperbox.last_added()
    if box and (not mine or box["when"] > mine["when"]):        # from a version that only knew ShaperBox
        return box
    return mine and {"title": mine["title"], "when": mine["when"], "count": len([f for f, _ in mine["files"] if not f.endswith(".fzi")])
                     + (box["count"] if box and mine["shaperbox"] else 0)}


def undo():
    """Take the last batch out again, except files that have changed since. Returns (how many presets, how many it left)."""
    past, last = _history(), last_added()
    if not last:
        raise Problem("There's nothing to undo")
    if not past or last["when"] > past[-1]["when"]:
        return shaperbox.undo(), 0
    batch = past[-1]
    count = shaperbox.undo() if batch["shaperbox"] else 0       # the only part that can be refused, so it goes first
    same, kept = [], 0
    for f, key in batch["files"]:
        try:
            kind, blob = Path(f).suffix.lower(), Path(f).read_bytes()
            if key in _keys(kind, blob) | {_key(blob)} or kind == ".fzi" and str(Path(f).with_suffix(".bin")) in same:
                same.append(f)
            else:
                kept += 1
        except FileNotFoundError:
            pass
        except ValueError:
            kept += 1
    _remove(same, batch["made"])
    nexus.unbookmark(batch.get("bookmarks", []))
    write_private(ADDED, json.dumps(past[:-1]))
    return count + len([f for f in same if not f.endswith(".fzi")]), kept
