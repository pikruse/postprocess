# src/fst.py
"""FL Studio's preset files (.fst), and the folders that FL lists them from.

An .fst is a header and a list of events, like a project (see daw/flp.py). There are three kinds: for one plugin, for a channel, and for
a whole mixer track with everything on it. FL lists each kind from a folder of its own in the user data folder, and shows the folders in
there as sections. Plugins that aren't Image-Line's are in there as "Fruity Wrapper - Serum".
"""
import re
import struct
from pathlib import Path
from xml.etree import ElementTree

from src import system
from src.daw.flp import Events, events
from src.daw.wrapper import guid_to_id, split

CHANNEL, PLUGIN, MIXER = 0x20, 0x30, 0x40   # the kind, in the header
WRAPPER = "Fruity Wrapper"                  # what FL calls every plugin that isn't Image-Line's
NAME, PLACE, STATE = 201, 212, 213          # which plugin, where it sits, and its state. In this order for every plugin
SAVED_BY = {199, 159, 28, 37}               # which FL wrote the file. It decides how FL reads the rest
SETTINGS = "Software", "Image-Line", "Shared"       # where FL keeps its own settings
GENERATOR = 0x10                            # a flag in PLACE. Without it, it's an effect


# ── Reading ──────────────────────────────────────────────────

class Plugin:
    """One plugin in an .fst: its name, its state, and an .fst with only that."""

    def __init__(self, blob, kind, saved_by, slot):
        value = dict(slot)
        name = value[NAME]                                      # UTF-16 since FL 12
        self.name = name.decode("utf-16-le" if name[1:2] == b"\0" else "latin-1", "replace").rstrip("\0")
        self.state, place = value[STATE], value.get(PLACE, b"")
        self.generator = len(place) >= 20 and bool(struct.unpack_from("<I", place, 16)[0] & GENERATOR)
        self.vst2 = self.vst3 = ""                              # its ids, as text
        self.chunk = None                                       # what the plugin itself wrote, if that can be told
        self._from = blob, kind, saved_by, slot
        self.wrapped = self.name == WRAPPER
        if self.wrapped:
            self._unwrap()

    def _unwrap(self):
        try:
            fields = dict(split(self.state, 4))
        except (ValueError, struct.error):
            raise ValueError("the preset inside is damaged") from None
        self.name = fields.get(54, b"").decode("utf-8", "replace").strip("\0 ") or "Unknown plugin"
        self.vst2 = fields.get(51, b"")[3::-1].decode("latin-1").strip("\0")      # a number, so it's backwards
        self.vst3 = guid_to_id(fields[52]) if len(fields.get(52, b"")) == 16 else ""
        self.state = fields.get(53, b"")
        self.chunk = _chunk(self.state)

    @property
    def fst(self):
        blob, kind, saved_by, slot = self._from
        if kind == PLUGIN:
            return blob
        e = Events()
        for event, value in saved_by + slot:
            (e.num if isinstance(value, int) else e.data)(event, value)
        return blob[:8] + struct.pack("<H", PLUGIN) + blob[10:18] + struct.pack("<I", len(e.buf)) + bytes(e.buf)


def _chunk(state):
    """FL's record of a VST: its own small header around the plugin's chunk. VST3 has two kinds, one is a list."""
    try:
        if state[:4] == b"\xf7\xff\xff\xff" and state[4] & 1:
            at = 9 if state[5:9] == b"\xfe\xff\xff\xff" else 5
            size, = struct.unpack_from("<I", state, at)
            return state[at + 12:at + 12 + size] if at + 12 + size <= len(state) else None
        return dict(split(state, 4)).get(3) if state[:4] == b"\1\0\0\0" else None
    except (IndexError, ValueError, struct.error):
        return None


def read(blob):
    """(kind, every Plugin in it). ValueError if the file can't be read."""
    if blob[:4] != b"FLhd":
        raise ValueError("it isn't an FL Studio file" if blob else "the file is empty")
    found, saved_by, slot = [], [], None                        # slot: the events of one plugin. What comes before the first is about the file
    try:
        kind, = struct.unpack_from("<H", blob, 8)
        for event, value in events(blob):
            if event == NAME:
                slot = []
            if slot is None:
                saved_by += [(event, value)] if event in SAVED_BY else []
                continue
            slot.append((event, value))
            if event == STATE and slot[0][0] == NAME:
                found.append(Plugin(blob, kind, saved_by, slot))
                slot = []
    except (IndexError, KeyError, TypeError, struct.error):
        raise ValueError("the file is cut off") from None
    return kind, found


# ── FL Studio on this computer ───────────────────────────────

def _settings(*path):
    """A key of FL's settings: ({value: text}, {key in it: the same again}). None if FL was never opened here."""
    path = (*SETTINGS, *path)
    if system.WINDOWS:
        import winreg

        def read_key(key):
            keys, values, _ = winreg.QueryInfoKey(key)
            inside = {}
            for name in [winreg.EnumKey(key, n) for n in range(keys)]:
                with winreg.OpenKey(key, name) as one:
                    inside[name] = read_key(one)
            return {name: str(value) for name, value, _ in (winreg.EnumValue(key, n) for n in range(values))}, inside
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "\\".join(path)) as key:
                return read_key(key)
        except OSError:
            return {}, {}

    def read_node(node):
        return ({v.get("Name"): v.text or "" for v in node.findall("Value")}, {k.get("Name"): read_node(k) for k in node.findall("Key")})
    try:                                                        # on a Mac, FL keeps a registry of its own
        node = ElementTree.parse(Path.home() / "Library/Preferences/Image-Line/reg.xml").find("Key")
    except (OSError, ElementTree.ParseError):
        return None
    for name in ("HKEY_CURRENT_USER", *path):
        node = next((k for k in node.findall("Key") if k.get("Name") == name), None) if node is not None else None
    return ({}, {}) if node is None else read_node(node)


def folder():
    """The folder with everything FL lists as the user's own presets, or None if FL was never opened here. Only reads FL's
    settings: macOS asks for permission as soon as a program looks in Documents."""
    paths = _settings("Paths")
    if paths is None:
        return None
    fl = Path(paths[0].get("Shared data", "").strip() or system.DOCUMENTS / "Image-Line") / "FL Studio"
    return None if system.WINDOWS and not fl.is_dir() else fl / "Presets"


def _plain(name):
    """The same for "Spire_x64_v1.5.11" and "Spire-1.5"."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"[ _(-]*(x64|x86|64 ?bit|vst[23]?|v?\d+(\.\d+)+)(?![a-z0-9])", "", name.lower()))


class Plugins:
    """The plugins that FL found on this computer. Their names decide which folder FL looks in."""

    def __init__(self):
        kinds = (_settings("Plugins", "Fruity wrapper", "Plugins") or ({}, {}))[1]
        named = lambda kind: {key: values.get("Name") or key for key, (values, _) in kinds.get(kind, ({}, {}))[1].items()}
        self.vst3 = {re.sub(r"\W", "", key).upper(): name for key, name in named("VST3").items()}
        vst2, au = list(named("VST").values()), list(named("AU").values())
        self.first = {True: [*vst2, *self.vst3.values(), *au], False: [*self.vst3.values(), *vst2, *au]}

    def find(self, plugin):
        """What this computer's FL calls it, or None if FL hasn't found it here."""
        names, plain = self.first[bool(plugin.vst2)], _plain(plugin.name)
        return (self.vst3.get(plugin.vst3) or next((n for n in names if n == plugin.name), None)
                or next((n for n in names if _plain(n) == plain), None) or self.by_id(plugin.vst2))

    def has(self, name):
        """Is there a plugin with this name?"""
        return any(_plain(n) == _plain(name) for n in self.first[True])

    def by_id(self, vst2):
        """The VST3 of a VST2 plugin. Its class id has the old id in it, in one of two places."""
        code = vst2.encode("latin-1", "replace").hex().upper()
        return next((n for i, n in self.vst3.items() if len(code) == 8 and (i.startswith("565354" + code) or i.startswith("ABCDEF019182FAEB") and i.endswith(code))),
                    None)
