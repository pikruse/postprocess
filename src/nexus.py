# src/nexus.py
"""Nexus presets that were saved in FL Studio, as presets in Nexus itself.

Only Nexus can read what it writes, so Nexus does the work: this starts the one on this computer, without a window, gives it the state from
the .fst and asks for the preset. It also plays a few notes. A preset for an expansion that isn't installed makes no sound, so it's left out.

A plugin can crash or hang, so this happens in a process of its own (serve). Presets hands it one preset after the other.

Nexus lists the files in its "User presets" folder, but no folders in there. Its own way to make folders is bookmarks: a line for each preset
in bookmarks.csv, with the name of the folder in front. So a pack is a folder of bookmarks. Nexus reads that file when it starts.

Only on a Mac, and only with the VST2 version of Nexus installed: that's the one that can be asked for a preset.
"""
import contextlib
import ctypes as c
import json
import os
import re
import select
import signal
import struct
import subprocess
import sys
import time
from pathlib import Path

from src import system
from src.app import DATA, write_private

SETTINGS = Path("/Users/Shared/reFX/nexus/settings.json")       # where Nexus says which folders it uses
PLUGINS = [Path("/Library/Audio/Plug-Ins/VST/Nexus.vst"), Path.home() / "Library/Audio/Plug-Ins/VST/Nexus.vst"]
KNOWN = DATA / "nexus.json"                 # which states were added as which file, and which ones made no sound
USER = "User presets"
PROCESS = [sys.executable, "--nexus"] if getattr(sys, "frozen", False) else [sys.executable, "-m", "src.nexus"]     # see packaging/run.py
START, EACH = 90, 45                        # how many seconds Nexus may take to start, and for one preset
NOTES = 60, 36, 48, 72, 84                  # some presets only have sound in a part of the keyboard
QUIET = 0.001                               # -60 dB
RATE, BLOCK, BLOCKS = 48000, 512, 150       # 1.6 seconds for each note


class Problem(ValueError):
    """Nexus can't be used right now. Something the user can read and act on."""


class Silent(ValueError):
    """This preset makes no sound with what's installed."""


# ── What's on this computer ──────────────────────────────────

def _setting(name, otherwise):
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        return Path(json.loads(SETTINGS.read_text(encoding="utf-8"))[name])
    return otherwise


def home():
    """The folder that Nexus keeps the user's things in."""
    return _setting("user_folder", SETTINGS.parent)


def plugin():
    """The Nexus that can turn a state into a preset, or None."""
    return next((p for p in PLUGINS if (p / "Contents/MacOS/Nexus").is_file()), None) if system.MAC else None


def state(saved):
    """Nexus' own part of what a program saved for it, or None. The VST3 version puts something of its own behind it."""
    start = saved.find(b"NEXUS")
    if start < 0:
        return None
    end = saved.find(b"JUCEPrivateData")
    return saved[start:end - 8 if end - 8 > start else None]


# ── What was added before ────────────────────────────────────
# A preset doesn't look like the state it came from, so this has to be written down

def _known():
    with contextlib.suppress(OSError, ValueError):
        return json.loads(KNOWN.read_text(encoding="utf-8"))
    return {"added": {}, "silent": {}}


def _installed():
    """Changes when an expansion or its sounds are installed, because each one is a folder in there. Then the silent presets are worth
    another try."""
    library, when = _setting("library_folder", Path("/Library/Audio/Presets/reFX/NEXUS library")), []
    for folder in ("Presets", "Samples"):
        with contextlib.suppress(OSError):
            when.append((library / folder).stat().st_mtime)
    return when


def added():
    """The states whose presets are still there."""
    return {key for key, file in _known()["added"].items() if os.path.exists(file)}


def silent():
    """The states that made no sound with what's installed now."""
    now = _installed()
    return {key for key, then in _known()["silent"].items() if then == now}


def remember(files, quiet):
    """files: {state: the file it became}. quiet: the states that made no sound."""
    if files or quiet:
        known, now = _known(), _installed()
        write_private(KNOWN, json.dumps({"added": {k: f for k, f in known["added"].items() if os.path.exists(f)} | files,
                                         "silent": {k: t for k, t in known["silent"].items() if t == now} | dict.fromkeys(quiet, now)}))


# ── Folders in Nexus ─────────────────────────────────────────

def _lines():
    try:
        return (home() / "bookmarks.csv").read_bytes().decode("utf-8").splitlines(keepends=True)
    except FileNotFoundError:
        return []


def _write(lines):
    f = home() / "bookmarks.csv"
    if not lines:
        f.unlink(missing_ok=True)
        return
    new = f.with_name("bookmarks.csv.new")
    new.write_text("".join(lines), encoding="utf-8", newline="")
    os.replace(new, f)


def bookmark(presets):
    """Put presets into folders in Nexus. presets: [(folder, file)]. Returns the lines it added, for unbookmark(). If it can't, Nexus still
    lists the presets, only not in a folder."""
    lines = dict.fromkeys(f'"{folder}/{USER}/{Path(f).stem}"\n' for folder, f in presets if folder)
    if lines:
        with contextlib.suppress(OSError, ValueError):
            there = _lines()
            if there and not there[-1].endswith("\n"):
                there[-1] += "\n"
            new = [line for line in lines if line not in there]
            _write(there + new)
            return new
    return []


def unbookmark(lines):
    if lines:
        with contextlib.suppress(OSError, ValueError):
            _write([line for line in _lines() if line not in lines])


# ── Asking Nexus ─────────────────────────────────────────────

class Nexus:
    """Nexus in a process of its own, started when it's first needed."""

    def __init__(self):
        self.process = None

    def preset(self, name, chunk):
        """The state as a preset: (a name, the contents of the .fxp). ValueError if Nexus can't use it, Silent if it makes no sound."""
        loaded = False
        if not self.process:
            self._start()
        try:
            self.process.stdin.write(struct.pack("<I", len(chunk)) + chunk)
            self.process.stdin.flush()
            about, loaded = json.loads(self._answer(EACH)), True
            plays, made = self._answer(EACH), self._answer(EACH)
        except (OSError, EOFError, TimeoutError):
            self.close()
            if not loaded:
                raise ValueError("Nexus can't open it") from None
            plays = b""                     # with a sound missing, some presets make Nexus crash as soon as you play them
        if not plays:
            raise Silent("it makes no sound with the expansions you have")
        if not made:
            raise ValueError("Nexus can't open it")
        body = b"FPCh" + struct.pack(">I", 1) + b"NEXU" + struct.pack(">I", about["version"]) + bytes(32) + struct.pack(">I", len(made)) + made
        return _named(name, about["name"]), b"CcnK" + struct.pack(">I", len(body)) + body

    def _start(self):
        try:
            self.process = subprocess.Popen([*PROCESS, str(plugin())], cwd=Path(__file__).resolve().parent.parent, stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self._answer(START)
        except (OSError, EOFError, TimeoutError):
            self.close()
            raise Problem("Nexus didn't start. Open it once in your music program, then try again") from None

    def _answer(self, seconds):
        until = time.monotonic() + seconds
        size, = struct.unpack("<I", self._read(4, until))
        return self._read(size, until)

    def _read(self, size, until):
        out, pipe = b"", self.process.stdout.fileno()
        while len(out) < size:
            if not select.select([pipe], [], [], max(0, until - time.monotonic()))[0]:
                raise TimeoutError
            part = os.read(pipe, size - len(out))
            if not part:
                raise EOFError
            out += part
        return out

    def close(self):
        if self.process:
            self.process.kill()             # it has nothing to save, and a plugin that's asked to quit can still hang
            self.process.wait()
            for pipe in (self.process.stdin, self.process.stdout):
                with contextlib.suppress(OSError):
                    pipe.close()
            self.process = None


def _named(name, inside):
    """Nexus tells the type of a preset from the start of its name: "LD " is a lead. Most people leave that out in FL Studio."""
    kind = re.match(r"[A-Z]{2} ", inside)
    return name if not kind or name.startswith(kind[0]) else kind[0] + name


# ── The process that Nexus runs in ───────────────────────────
# A small VST2 host. The names and numbers are from the VST2 interface

_pointer, _int, _long, _float = c.c_void_p, c.c_int32, c.c_ssize_t, c.c_float
_dispatch = c.CFUNCTYPE(_long, _pointer, _int, _int, _long, _pointer, _float)
_process = c.CFUNCTYPE(None, _pointer, _pointer, _pointer, _int)
OPEN, NAME, SET_RATE, SET_BLOCK, SWITCH, GET_CHUNK, SET_CHUNK, EVENTS = 0, 5, 10, 11, 12, 23, 24, 25
BANK, PRESET = 0, 1                         # what a chunk is. FL saves banks


class _Effect(c.Structure):
    _fields_ = [("magic", _int), ("dispatch", _dispatch), ("old_process", _pointer), ("set_value", _pointer), ("get_value", _pointer), ("programs", _int),
                ("values", _int), ("inputs", _int), ("outputs", _int), ("flags", _int), ("host1", _long), ("host2", _long), ("delay", _int),
                ("quality1", _int), ("quality2", _int), ("ratio", _float), ("object", _pointer), ("user", _pointer), ("id", _int), ("version", _int),
                ("process", _process), ("process_double", _pointer), ("future", c.c_char * 56)]


class _Note(c.Structure):
    _fields_ = [("type", _int), ("size", _int), ("offset", _int), ("flags", _int), ("length", _int), ("start", _int), ("midi", c.c_ubyte * 4),
                ("rest", c.c_byte * 4)]


class _Events(c.Structure):
    _fields_ = [("count", _int), ("reserved", _long), ("events", c.POINTER(_Note) * 2)]


@_dispatch
def _host(effect, what, index, value, pointer, number):
    """What a plugin asks its host."""
    return {1: 2400, 16: RATE, 17: BLOCK}.get(what, 0)          # the VST version, the sample rate and the block size


class _Plugin:
    def __init__(self, path):
        c.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
        objc, send = c.CDLL("/usr/lib/libobjc.A.dylib"), c.CFUNCTYPE(_pointer, _pointer, _pointer, _long)
        objc.objc_getClass.restype = objc.sel_registerName.restype = _pointer
        send = send(("objc_msgSend", objc))
        app = send(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"), 0)
        send(app, objc.sel_registerName(b"setActivationPolicy:"), 2)        # not in the Dock, and never in front
        self.loop = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        self.loop.CFRunLoopRunInMode.argtypes = [_pointer, c.c_double, c.c_bool]
        self.mode = _pointer.in_dll(self.loop, "kCFRunLoopDefaultMode")
        main = c.CDLL(f"{path}/Contents/MacOS/Nexus").VSTPluginMain
        main.restype, main.argtypes = c.POINTER(_Effect), [_dispatch]
        self.address = main(_host)
        self.effect = self.address.contents
        self.tell(OPEN)
        self.tell(SET_RATE, number=RATE)
        self.tell(SET_BLOCK, value=BLOCK)
        self.tell(SWITCH, value=1)
        self.wait(0.5)
        self.empty = self.get()
        self.buffers = [(c.c_float * BLOCK)() for _ in range(self.effect.inputs + self.effect.outputs)]
        spots = [c.addressof(b) for b in self.buffers]
        self.inputs = (_pointer * max(1, self.effect.inputs))(*spots[:self.effect.inputs])
        self.outputs = (_pointer * self.effect.outputs)(*spots[self.effect.inputs:])

    def tell(self, what, index=0, value=0, pointer=None, number=0.0):
        return self.effect.dispatch(c.cast(self.address, _pointer), what, index, value, pointer, number)

    def wait(self, seconds):
        """Nexus loads in the background, and needs a running program for it."""
        self.loop.CFRunLoopRunInMode(self.mode, seconds, False)

    def get(self):
        spot = _pointer()
        size = self.tell(GET_CHUNK, PRESET, 0, c.cast(c.byref(spot), _pointer))
        return c.string_at(spot, size) if size > 0 and spot.value else b""

    def set(self, chunk, kind, seconds=0.2):
        data = c.create_string_buffer(chunk, len(chunk))
        self.tell(SET_CHUNK, kind, len(chunk), c.cast(data, _pointer))
        self.wait(seconds)

    @property
    def name(self):
        text = c.create_string_buffer(256)
        self.tell(NAME, pointer=c.cast(text, _pointer))
        return text.value.decode("utf-8", "replace")

    def key(self, note, down):
        midi = _Note(type=1, size=c.sizeof(_Note), midi=(0x90 if down else 0x80, note, 100, 0))
        events = _Events(count=1)
        events.events[0] = c.pointer(midi)
        self.tell(EVENTS, pointer=c.cast(c.byref(events), _pointer))

    def loud(self):
        """Is there a sound in the next block?"""
        self.effect.process(c.cast(self.address, _pointer), c.cast(self.inputs, _pointer), c.cast(self.outputs, _pointer), BLOCK)
        return max(max(map(abs, b)) for b in self.buffers[self.effect.inputs:][:2]) > QUIET

    def plays(self):
        """Does what's loaded make a sound? It stops at the first one, and leaves an empty and quiet Nexus."""
        heard = any(self.hears(note) for note in NOTES)
        self.hush()
        return heard

    def hears(self, note):
        self.key(note, True)
        for n in range(BLOCKS):
            if n == BLOCKS * 2 // 3:
                self.key(note, False)
            if self.loud():
                self.key(note, False)
                return True
            if n % 20 == 0:
                self.wait(0.005)
        return False

    def hush(self):
        """Otherwise a note that still sounds would go on with the next preset."""
        self.tell(SWITCH, value=0)
        self.tell(SWITCH, value=1)
        self.set(self.empty, PRESET, 0.05)
        quiet = 0
        for _ in range(10 * BLOCKS):
            quiet = 0 if self.loud() else quiet + 1
            if quiet == 10:
                break

    def convert(self, chunk):
        """First what it is, as soon as it's loaded: playing it may be the end. Then whether it plays, and the preset. The preset is loaded
        again and played to be sure, and it's empty if that doesn't work."""
        self.set(chunk, BANK if b" Bank" in chunk[:16] else PRESET)
        tries = [self.get()]
        yield json.dumps({"name": self.name, "version": self.effect.version}).encode()
        plays = self.plays()
        yield b"yes" if plays else b""
        if chunk.startswith(b"NEXUS2 Bank"):        # now and then Nexus can't read what it made of these, but can read them as they are
            tries.append(b"NEXUS2 Preset\0\0\0" + chunk[16:])
        for made in tries if plays else []:
            self.set(made, PRESET)
            if made != self.empty and self.plays():
                yield made
                return
        yield b""


def serve(path):
    """Reads states and answers with presets, until there's nobody left to answer."""
    states, answers = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    nothing = os.open(os.devnull, os.O_RDWR)
    for n in range(3):                      # what Nexus prints mustn't end up in the answers
        os.dup2(nothing, n)

    def answer(data):
        answers.write(struct.pack("<I", len(data)) + data)
        answers.flush()

    nexus = _Plugin(path)
    system_calls = c.CDLL(None)
    for problem in (signal.SIGSEGV, signal.SIGBUS, signal.SIGILL, signal.SIGFPE, signal.SIGABRT):       # end without macOS' message about a crash
        system_calls.signal(c.c_int(problem), system_calls._exit)
    answer(b"ready")
    while len(head := states.read(4)) == 4:
        for part in nexus.convert(states.read(*struct.unpack("<I", head))):
            answer(part)
    os._exit(0)                             # without the plugin's own goodbye, which can hang


if __name__ == "__main__":
    serve(sys.argv[1])
