# src/grossbeat.py
"""Gross Beat presets from FL Studio (.fst) as banks (.fxb) for the Gross Beat plugin in other programs.

FL and the plugin store the same thing, the state that Gross Beat writes: its settings, then 36 time and 36 volume
slots with their names and curves. A bank is a standard VST2 file around Image-Line's own small header around that state.
So the state is copied as it is, after a check that it's complete. The plugin has one program, so every preset is a bank.

Nobody documents the header. It's written the way the Windows VST's own code reads it.
"""
import shutil
import struct
import tempfile
from pathlib import Path

from src.daw.common import Cancelled, clean, free_path, unpack
from src.daw.flp import events

KINDS = {".fst"}
PLUGIN, VST2_ID = "Gross Beat", b"IGBe"
MARKS = PLUGIN.encode(), PLUGIN.encode("utf-16-le")
NEWEST = 0x80003                            # the last state version there is. The plugin refuses anything above
SLOTS = 2 * 36
NAME, STATE = 201, 213                      # FL's events: which plugin, and its state


class Problem(ValueError):
    """Something the user can read and act on."""


# ── Reading .fst ─────────────────────────────────────────────

def states(blob):
    """The state of every Gross Beat in an .fst. A mixer preset can hold several, next to other plugins."""
    plugin, found = "", []
    try:
        for event, value in events(blob):
            if event == NAME:               # UTF-16 since FL 12
                plugin = value.decode("utf-16-le" if value[1:2] == b"\0" else "latin-1", "replace").rstrip("\0")
            elif event == STATE and plugin == PLUGIN:
                found.append(value)
    except (IndexError, struct.error):
        raise ValueError("the file is cut off") from None
    return found


def inside(blob):
    try:
        return any(mark in blob for mark in MARKS) and bool(states(blob))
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
    """Every Gross Beat preset in a folder: ([{name, path in the folder, state}], how many repeats, how many files for other
    plugins, [(file, why)] that can't be read)."""
    found, seen, repeats, other, bad = [], set(), 0, 0, []
    for f in sorted(p for p in folder.rglob("*") if p.suffix.lower() in KINDS and p.is_file()):
        if should_stop():
            raise Cancelled()
        blob = f.read_bytes()
        try:
            mine = states(blob) if any(mark in blob for mark in MARKS) else []
            for state in mine:
                check(state)
        except ValueError as e:
            bad.append((f.name, str(e)))
            continue
        other += not mine
        for state in mine:
            if (f.stem, state) in seen:                     # packs often hold each other's presets
                repeats += 1
                continue
            seen.add((f.stem, state))
            found.append({"name": f.stem, "path": f.relative_to(folder), "state": state})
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


def run(source, title, save_to=None, log=print, progress=lambda f: None, should_stop=lambda: False):
    """Gross Beat presets from a folder or zip into save_to, as one bank each, in the same folders."""
    with tempfile.TemporaryDirectory(prefix="postprocess-") as tmp:
        folder = Path(source)
        if folder.is_file():
            unpack(folder, tmp, KINDS)
            folder = Path(tmp)
        presets, repeats, other, bad = collect(folder, should_stop)
        for name, why in bad:
            log(f"  {name}: {why}")
        if not presets:
            raise Problem("The Gross Beat presets in it are damaged" if bad else "None of these files has a Gross Beat preset in it. For ShaperBox, "
                          "choose something else under Presets go" if other else "There are no .fst files in it")
        out = free_path(save_to, f"{clean(title)} Gross Beat")
        out.mkdir(parents=True)
        try:
            for n, p in enumerate(presets):
                if should_stop():
                    raise Cancelled()
                into = out / p["path"].parent
                into.mkdir(parents=True, exist_ok=True)
                free_path(into, p["name"], ".fxb").write_bytes(fxb(p["name"], p["state"]))
                progress((n + 1) / len(presets))
        except BaseException:
            shutil.rmtree(out, ignore_errors=True)
            raise
    log(f"  {title}: {len(presets)} saved as .fxb in {out}, {repeats} repeats, {other} for other plugins, {len(bad)} damaged")
    return {"to": "fxb", "added": len(presets), "had": 0, "repeats": repeats, "other": other, "bad": [name for name, _ in bad], "output": str(out)}
