# packaging/presets_check.py
"""Put made-up presets of every kind into made-up plugin libraries and a made-up FL Studio, and take them out again. Touches nothing of yours.

    python packaging/presets_check.py
"""
import base64
import contextlib
import json
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gui
import shaperbox_check
from grossbeat_check import refused, state as gross_state
from src import fst, nexus, presets, shaperbox, system
from src.daw.flp import Events, events
from src.daw.wrapper import id_to_guid, join

# Runs in the place of the process that Nexus runs in. It does what a preset's state says
NEXUS_STAND_IN = """import os, sys
sys.path.insert(0, %r)
from src import nexus

class Program:
    def __init__(self, path):
        assert "broken" not in path

    def load(self, chunk, kind):
        return Loaded(chunk)

class Loaded:
    version = 7

    def __init__(self, chunk):
        self.now, self.name = chunk, "LD Saw Init" if b"can't read" in chunk else "LD Inside"
        if b"stop loading" in chunk:
            os.abort()

    def preset(self):
        return b"NEXUS5 Preset\\0\\0\\0" + (b"can't read" if b"odd" in self.now else self.now[16:])

    def plays(self):
        print("Nexus prints this")
        if b"stop playing" in self.now:
            os.abort()
        return b"silent" not in self.now

    def close(self):
        pass

nexus._Program = Program
nexus.serve(sys.argv[1])
"""
HIVE, SERUM, NEXUS = "D39D5B69D6AF42FA1234567868495645", "56535458667358736572756D00000000", "ABCDEF019182FAEB726546584E455855"


def wrapped(name, chunk, vst2="", vst3="", form=0):
    """What FL saves for a VST. form: how it wraps the plugin's part."""
    head = b"\xf7\xff\xff\xff\x0d" + b"\xfe\xff\xff\xff" * (form == 0) + struct.pack("<I", len(chunk)) + bytes(8)
    data = struct.pack("<I", 1) + join([(1, bytes(64)), (3, chunk)]) if form == 2 else head + chunk + b"\1\2"
    fields = [(50, bytes(16)), (51, vst2.encode()[::-1])] if vst2 else [(50, bytes(16)), (52, id_to_guid(vst3))]
    return fst.WRAPPER, struct.pack("<I", 11) + join(fields + [(53, data), (54, name.encode()), (55, b"C:\\somewhere.dll")])


def save(*plugins, kind=fst.PLUGIN, synth=True):
    """An .fst like FL makes: [(name, state)]."""
    e = Events()
    e.data(199, b"24.1.2\0"); e.num(159, 5); e.num(28, 3)
    for name, state in plugins:
        e.text(201, name); e.data(212, struct.pack("<13I", 0, 0, 2, 0, 0x151 if synth else 0x141, *[0] * 8)); e.num(155, 0); e.data(213, state)
        if kind == fst.MIXER:
            e.num(98, 1)
    return b"FLhd" + struct.pack("<IHHH", 6, kind, 1, 96) + b"FLdt" + struct.pack("<I", len(e.buf)) + bytes(e.buf)


def serum(mark):
    return zlib.compress(b"serum " + mark.encode() * 50, 1)


def hive(mark, name="Hive"):
    return f"/*@Meta\n\nAuthor:\n'{mark}'\n\n*/\n\n#AM={name}\n#Vers=200\n#cm=main\nCcOp=100\n// DON'T TOUCH THIS\nabc\n".encode() + b"\0\0"


def spire(mark, count=725):
    values = [n / 1000 for n in range(count)]
    state = {"preset": {"params": values, "current": 0}, "preset_meta": {"name": mark, "author": "é", "vendor": "", "bank": f"Bank {mark}", "notes": "", "icon": "", "tags": ["Bass"]}}
    z = zlib.compressobj(wbits=-15)
    return base64.b64encode(z.compress(json.dumps(state).encode()) + z.flush()) + b"\0"


def old_spire(count):
    """From before 1.5.1: a bank, with the sound in use in front."""
    return b"sbf" + struct.pack(f"<I{count}fI", count, *[n / 1000 for n in range(count)], 0) + bytes(277 + 4 * count) + b"\0"


def bank(names, size=presets.BANK_SOUND, stars=0):
    """A ZENOLOGY bank. An older one has another size, and other values for the same sounds."""
    sounds = b"".join((bytes([1, 0, 0, 0, stars]) + bytes(11) + name.encode().ljust(16)).ljust(size, bytes([size % 251])) for name in names)
    return b"SVZa" + bytes(92) + zlib.compress(struct.pack("<4sIIIIIII", b"SVDx", 32, size, len(names), 2, 0, 0, 0) + sounds)


def settings(home, music):
    """FL's own registry, where a Mac has it."""
    key = lambda name, inside: f'<Key Name="{name}">{inside}</Key>'
    value = lambda name, text: f'<Value Name="{name}" Type="2">{text}</Value>'
    plugins = key("VST", key("Serum", value("Name", "Serum")) + key("Spire-1.5", value("Name", "Spire-1.5"))) + key("VST3", "".join(
        key("{%s-%s-%s-%s-%s}" % (i[:8], i[8:12], i[12:16], i[16:20], i[20:]), value("Name", name)) for i, name in ((HIVE, "Hive"), (SERUM, "Serum"), (NEXUS, "Nexus"))))
    text = key("Software", key("Image-Line", key("Shared", key("Paths", value("Shared data", f"{music}/")) + key("Plugins", key("Fruity wrapper", key("Plugins", plugins))))))
    f = home / "Library/Preferences/Image-Line/reg.xml"
    f.parent.mkdir(parents=True)
    f.write_text(f'<?xml version="1.0" encoding="utf-8"?>\n<XMLReg><Key Name="Key1">{key("HKEY_CURRENT_USER", text)}</Key></XMLReg>', encoding="utf-8")


def windows_registry(tmp):
    """The same as settings(), in a key of its own in the real registry."""
    import winreg
    real, fst.SETTINGS = fst.SETTINGS, ("Software", "PostProcess check")
    made = {"Paths": ("Shared data", str(tmp / "FL é")), r"Plugins\Fruity wrapper\Plugins\VST\Serum": ("Name", "Serum"),
            r"Plugins\Fruity wrapper\Plugins\VST3\{%s-%s-%s-%s-%s}" % (HIVE[:8], HIVE[8:12], HIVE[12:16], HIVE[16:20], HIVE[20:]): ("Name", "Hive")}
    try:
        for key, (name, value) in made.items():
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "\\".join((*fst.SETTINGS, key))) as k:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        assert fst.folder() is None
        (tmp / "FL é/FL Studio").mkdir(parents=True)
        assert fst.folder() == tmp / "FL é/FL Studio/Presets"
        assert fst.Plugins().vst3 == {HIVE: "Hive"} and fst.Plugins().first[True] == ["Serum", "Hive"]
    finally:
        def delete(path):
            with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                inside = [winreg.EnumKey(k, n) for n in range(winreg.QueryInfoKey(k)[0])]
                for name in inside:
                    delete(f"{path}\\{name}")
            with contextlib.suppress(OSError):
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        delete("\\".join(fst.SETTINGS))
        fst.SETTINGS = real


def where_fl_is(tmp):
    """FL's settings say where its folder is and which plugins it knows. Leaves fst pointing at the made-up ones."""
    real, home, music = (Path.home, system.WINDOWS), tmp / "home", tmp / "Music é"
    fst.folder(); fst.Plugins()                                 # the real ones: they only have to run here
    if system.WINDOWS:
        windows_registry(tmp)
    try:
        Path.home, system.WINDOWS = staticmethod(lambda: home), False
        assert fst.folder() is None and not fst.Plugins().vst3
        settings(home, music)
        assert fst.folder() == music / "FL Studio/Presets"
        known = fst.Plugins()
    finally:
        Path.home, system.WINDOWS = real
    assert known.vst3 == {HIVE: "Hive", SERUM: "Serum", NEXUS: "Nexus"} and known.by_id("NEXU") == "Nexus" and known.by_id("XfsX") == "Serum"
    fst.folder, fst.Plugins = lambda: music / "FL Studio/Presets", lambda: known
    return music / "FL Studio"


def through_the_app(kits, serum2):
    """Look through a folder, pick, add, clear and undo, the way the page does."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), gui.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(path, body=None, post=True):
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}", data=(body or "").encode() if post else None)
        try:
            with urllib.request.urlopen(request, timeout=20) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())

    def look():
        scan = ask("/api/preset/scan?" + urlencode({"folder": str(kits)}))["id"]
        while (r := ask("/api/preset/scan", post=False))["status"].startswith("looking"):
            time.sleep(0.02)
        assert r["status"] == "done" and r["id"] == scan and Path(r["folder"]).name == kits.name, r
        return scan, r["found"]

    def add(scan, numbers):
        job = ask(f"/api/preset/add?scan={scan}", json.dumps(numbers))["id"]
        assert gui._project_queue.get(timeout=5) == job
        gui._do_presets(job, gui._take(job))
        return gui._jobs[job]

    try:
        before = {f: f.read_bytes() for f in kits.rglob("*") if f.is_file()}
        assert "no folder" in ask("/api/preset/scan?folder=/not/here")["error"] and "type the folder" in ask("/api/preset/scan?pick=1")["error"]
        assert "scan the folder again" in ask("/api/preset/add?scan=99", "[1]")["error"]
        scan, found = look()
        mine = [p for p in found["presets"] if found["places"][p[2]]["title"] == "Serum 2" and found["places"][p[2]]["own"] and found["packs"][p[3]] == "Kit A"]
        assert len(mine) == 4 and found["had"] == 0 and found["other"] == {"Omnisphere": 1} and "no presets" in ask(f"/api/preset/add?scan={scan}", "[]")["error"]
        assert "isn't a list" in ask(f"/api/preset/add?scan={scan}", "{'a'")["error"]
        job = add(scan, [p[0] for p in mine[:2]] + [mine[0][0], 9999, -1])
        assert job["status"] == "done" and job["result"]["added"] == 2 and len(list((serum2 / "Kit A").iterdir())) == 2, job
        assert presets.last_added()["title"] == "Kit A"         # all of them are from one pack
        assert add(scan, [p[0] for p in mine])["result"]["added"] == 2          # an old scan doesn't add what's there by now
        now = look()[1]
        assert now["had"] == 4 and len(now["presets"]) == len(found["presets"]) - 4
        ask("/api/clear")
        assert not gui._jobs and {f: f.read_bytes() for f in kits.rglob("*") if f.is_file()} == before
        assert ask("/api/preset/undo")["count"] == 2 and ask("/api/preset/undo") == {"count": 2, "kept": 0, "last": None}
        gui._scans.clear()
        gui._scans[scan] = None
        assert add(scan, [1])["status"] == "error: that scan is too long ago. Scan the folder again"
    finally:
        server.shutdown()


def nexus_check(tmp, quiet):
    """Nexus makes its own presets of states, in a process that may stop at any time."""
    there, kit, stand_in = tmp / "nexus/User presets", tmp / "Nexus kit", tmp / "stand_in.py"
    nexus.SETTINGS, nexus.plugin = tmp / "nexus/settings.json", lambda: tmp / "Nexus.vst"
    nexus.PROCESS = [sys.executable, str(stand_in)]
    presets._folder = lambda name: there if name == "Nexus" else None
    for folder in (there, kit, tmp / "sounds/Presets"):
        folder.mkdir(parents=True)
    stand_in.write_text(NEXUS_STAND_IN % str(Path(__file__).resolve().parent.parent), encoding="utf-8")
    nexus.SETTINGS.write_text(json.dumps({"user_folder": str(tmp / "nexus"), "library_folder": str(tmp / "sounds")}), encoding="utf-8")
    own = tmp / "nexus/bookmarks.csv"
    own.write_bytes(b'"Mine/Factory/LD One"\r\n"Mine/Factory/LD Two"')
    state = lambda text, version=b"NEXUS2 Bank": version.ljust(16, b"\0") + text
    for name, chunk, how in (("One", state(b"one"), {}), ("LD Two", state(b"two", b"NEXUS3 Bank") + bytes(8) + b"JUCEPrivateData\0Bypass" + bytes(8) + b"JUCEPrivateData", {"vst3": NEXUS, "form": 1}),
                             ("Odd", state(b"odd"), {}), ("Odd new", state(b"odd", b"NEXUS4.5 Bank"), {}), ("No sound", state(b"silent"), {}),
                             ("Stops", state(b"stop loading"), {}), ("Stops later", state(b"stop playing"), {})):
        (kit / f"{name}.fst").write_bytes(save(wrapped("Nexus", chunk, **{"vst2": "NEXU", **how} if not how else how)))
    (kit / "File.fxp").write_bytes(presets._fxp("f", b"NEXU", state(b"file", b"NEXUS3 Preset")))
    (kit / "Same.fxp").write_bytes(presets._fxp("s", b"NEXU", state(b"one")))
    r = presets.run(kit, "Pack é", **quiet)
    assert (r["added"], r["silent"], r["repeats"], sorted(r["bad"]), r["refused"]) == (4, 2, 1, ["Odd new", "Stops"], {}), r
    assert {f.name for f in there.iterdir()} == {"LD One.fxp", "LD Two.fxp", "LD Odd.fxp", "LD File.fxp"}, list(there.iterdir())
    made = (there / "LD Two.fxp").read_bytes()
    assert made[60:] == state(b"two", b"NEXUS5 Preset") and struct.unpack(">I", made[4:8])[0] == len(made) - 8 and made[8:28] == b"FPCh\0\0\0\1NEXU\0\0\0\7" + bytes(4)
    assert (there / "LD Odd.fxp").read_bytes()[60:] == state(b"odd", b"NEXUS2 Preset")
    mine = b'"Mine/Factory/LD One"\r\n"Mine/Factory/LD Two"\n'
    assert own.read_bytes() == mine + "".join(f'"Pack é/User presets/LD {n}"\n' for n in ("File", "Two", "Odd", "One")).encode(), own.read_bytes()

    # Again: it knows which ones it added, and which ones make no sound until there are more sounds
    found = presets.scan(kit, "Pack é")
    assert found.silent == 2 and {p.name for p in found.presets if not p.had} == {"Odd new", "Stops"}, (found.silent, [p.name for p in found.presets if not p.had])
    (tmp / "sounds/Samples").mkdir()
    assert presets.scan(kit, "Pack é").silent == 0
    assert presets.undo() == (4, 0) and not list(there.iterdir()) and own.read_bytes() == mine, own.read_bytes()
    assert not any(p.had for p in presets.scan(kit, "Pack é").presets)

    # A Nexus that doesn't start keeps only its own presets out
    nexus.plugin = lambda: tmp / "broken.vst"
    assert "Nexus didn't start" in refused(presets.run, kit, "Pack é", **quiet) and not list(there.iterdir())
    (kit / "Sytrus.fst").write_bytes(save(("Sytrus", b"sytrus")))
    r = presets.run(kit, "Pack é", **quiet)
    assert r["added"] == 1 and "didn't start" in r["refused"]["Nexus"] and presets.undo() == (1, 0) and own.read_bytes() == mine, r


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        for name in ("Serum", "Serum 2", "Spire", "Looperator", "Effectrix 2", "Nexus", "ZENOLOGY", "autochroma", "Hive"):
            presets._folder(name)                               # the real ones: they only have to run here
        libraries = tmp / "libraries"
        presets._folder = lambda name: libraries / name if name not in ("Hive", "Diva") else libraries / "u-he" / name
        presets.ADDED, nexus.KNOWN = tmp / "kept/presets.json", tmp / "kept/nexus.json"
        nexus.plugin(); nexus.home()
        nexus.plugin, nexus.SETTINGS = lambda: None, tmp / "no Nexus/settings.json"        # as on Windows
        shaperbox.LIBRARY, shaperbox.KEPT, shaperbox.open_hosts = tmp / "box", tmp / "kept/shaperbox", lambda: open_now
        open_now = []
        fl = where_fl_is(tmp)
        quiet = {"log": lambda *_: None}

        kits, one = tmp / "kits é", tmp / "one"
        track = [("Fruity Reeverb 2", b"reverb"), ("Gross Beat", gross_state("in a track")), wrapped("Looperator", b"loop", "sbl1"), wrapped("FabFilter Pro-Q 3", b"eq", "FQ3p")]
        sbl = struct.pack("<4I", 4, 15, 1, 2)
        native = presets._fxp("as .fxp", b"XfsX", serum("native"))
        for path, blob in {
                "Kit A/Serum/One.fst": save(wrapped("Serum", serum("one"), "XfsX")), "Kit A/Serum/VST3.fst": save(wrapped("Serum", serum("vst3"), vst3=SERUM, form=1)),
                "Kit A/Serum/Same.fxp": presets._fxp("another name", b"XfsX", serum("one")), "Kit A/Serum/Native.FXP": native, "Kit A/Serum/New.SerumPreset": b"XferJson\0{}",
                "Kit A/Serum/Two inside.fst": save(wrapped("Serum", b"XferJson\0 a Serum 2 state", "XfsX")),
                "Kit A/Hive.fst": save(wrapped("Hive", b"#pgm=init\n" + hive("one"), vst3=HIVE, form=2)), "Kit A/Same hive.h2p": hive("one"), "Kit A/Diva.h2p": hive("x", "Diva"),
                "Kit A/Spire.fst": save(wrapped("Spire_x64_v1.5.11", spire("a"), "Spr2")), "Kit A/Odd Spire.fst": save(wrapped("Spire_x64_v1.0.16", b"sbf old", "Spir")),
                "Kit A/Spire 1.0.fst": save(wrapped("Spire_x64_v1.0.16", old_spire(714), "Spir")), "Kit A/Spire 1.1.fst": save(wrapped("Spire-1.1", old_spire(722), "Spr2")),
                "Kit A/Spire VST3.fst": save((fst.WRAPPER, struct.pack("<I", 11) + join([(54, b"Spire"), (53, struct.pack("<I", 1) + join([(2, spire("b")), (3, bytes(2904))]))]))),
                "Kit A/Native.spf2": b'{"parameters": {}}', "Kit A/Loop.sbL": sbl, "Kit A/Effectrix.sbe2": b"effectrix", "Kit A/Chroma.impreset": b"<?xml?><preset name='x'/>",
                "Kit A/Bank.bin": bank("abc"), "Kit A/Old bank.bin": bank("de", 24096), "Kit A/firmware.bin": b"not a bank", "Kit A/Nexus.fst": save(wrapped("reFX Nexus", b"NEXUS2 Bank", "NEXU")),
                "Kit A/Nexus.fxp": presets._fxp("n", b"NEXU", b"nexus"), "Kit A/Sylenth.fxp": presets._fxp("s", b"Syl1", b"sylenth"),
                "Presets/Sytrus.fst": save(("Sytrus", b"sytrus")), "Presets/Reverb.fst": save(("Fruity Reeverb 2", b"reverb"), synth=False),
                "Presets/Purity.fst": save(wrapped("Purity", b"purity", "Puri")), "Presets/Trick.fst": save(wrapped("../../../Trick", b"trick", "Trck")),
                "Kit B/Track.fst": save(*track, kind=fst.MIXER, synth=False), "Kit B/Reverb only.fst": save(track[0], kind=fst.MIXER, synth=False),
                "Kit B/Channel.fst": save(wrapped("Purity", b"channel", "Puri"), kind=fst.CHANNEL), "Kit B/Shaper.fst": save(wrapped("ShaperBox 3", shaperbox_check.fst()[24:], "CGL3"), synth=False),
                "Kit B/Beat.fst": save(("Gross Beat", gross_state("beat")), synth=False),
                "Kit B/cut.fst": save(("Sytrus", b"sytrus" * 90))[:300], "Kit B/empty.fst": b"", "Kit B/cut beat.fst": save(("Gross Beat", gross_state("beat")[:-5])),
                "Kit B/cut.fxp": native[:-9], "Kit B/cut.sbL": sbl[:-4], "Kit B/cut.bin": b"SVZa" + bytes(200), "Kit B/._One.fst": b"junk", "Kit B/patch.prt_omn": b"omnisphere"}.items():
            (kits / path).parent.mkdir(parents=True, exist_ok=True)
            (kits / path).write_bytes(blob)
        with zipfile.ZipFile(kits / "Zipped kit.zip", "w") as z:
            z.writestr("Inside/Zipped.fst", save(wrapped("Serum", serum("zipped"), "XfsX")))
            z.writestr("Inside/Again.fst", save(wrapped("Serum", serum("one"), "XfsX")))
            z.writestr("../../Out.fst", save(("Sytrus", b"out")))
            z.writestr("__MACOSX/Inside/._Zipped.fst", b"junk")
        (kits / "broken.zip").write_bytes(b"PK nothing")
        broken = ["cut beat.fst", "cut.bin", "cut.fst", "cut.fxp", "cut.sbL", "empty.fst"]

        # With no plugin and no FL Studio there's nowhere to go
        assert "nowhere to put these" in refused(presets.run, kits / "Kit A/Serum", "Kit", **quiet)

        # With both, Serum's presets go to Serum 2, and it says so
        for name in ("Serum", "Serum 2"):
            (libraries / name).mkdir(parents=True)
            place = presets.Places().library("Serum")
            assert (place.title, place.folder, place.alone) == (name, libraries / name, "User")
        (libraries / "Serum").rmdir()

        for name in ("Spire", "Looperator", "Effectrix 2", "ZENOLOGY", "autochroma"):
            (libraries / name).mkdir(parents=True)
        fl.mkdir(parents=True)
        shaperbox_check.library()
        gui.system.notify, gui.REEL_STATE_DIR = lambda *_: None, str(tmp / "kept")      # clearing the list also saves the reels
        (tmp / "kept").mkdir()
        through_the_app(kits, libraries / "Serum 2")
        before = {f for f in tmp.rglob("*")}
        serum2, lists = libraries / "Serum 2", "Presets/Plugin presets"
        want = {
            serum2: {"Kit A/Native.fxp", "Kit A/New.SerumPreset", "Kit A/One.fxp", "Kit A/VST3.fxp", "Zipped kit/Zipped.fxp"},
            libraries / "u-he/Hive": {"Kit A/Hive.h2p"}, libraries / "u-he/Diva": {"Kit A/Diva.h2p"}, libraries / "Spire": {f"Kit A/{name}.spf2" for name in ("Native", "Spire", "Spire VST3", "Spire 1.0", "Spire 1.1")},
            libraries / "Looperator": {"Kit A/Loop.sbL"}, libraries / "Effectrix 2": {"Kit A/Effectrix.sbe2"}, libraries / "autochroma": {"Kit A/Chroma.impreset"},
            libraries / "ZENOLOGY": {"Bank.bin", "Bank.fzi", "Old bank.bin", "Old bank.fzi"},
            fl: {f"{lists}/Generators/Fruity Wrapper - Serum/Kit A/Two inside.fst", f"{lists}/Generators/Fruity Wrapper - Spire-1.5/Kit A/Odd Spire.fst",
                 f"{lists}/Generators/Fruity Wrapper - Nexus/Kit A/Nexus.fst", f"{lists}/VST/Nexus/Kit A/Nexus.fxp", f"{lists}/VST/Plugin Syl1/Kit A/Sylenth.fxp",
                 f"{lists}/Generators/Sytrus/kits é/Sytrus.fst", f"{lists}/Generators/Sytrus/Zipped kit/Out.fst", f"{lists}/Effects/Fruity Reeverb 2/kits é/Reverb.fst",
                 f"{lists}/Generators/Fruity Wrapper - Purity/kits é/Purity.fst", f"{lists}/Generators/Fruity Wrapper - .. .. .. Trick/kits é/Trick.fst",
                 f"{lists}/Effects/Gross Beat/Kit B/Beat.fst", f"{lists}/Effects/Gross Beat/Kit B/Track.fst", f"{lists}/Effects/Fruity Wrapper - Looperator/Kit B/Track.fst",
                 "Presets/Mixer presets/Kit B/Track.fst", "Presets/Mixer presets/Kit B/Reverb only.fst", "Presets/Channel presets/Kit B/Channel.fst"}}

        def there():
            return {place: {f.relative_to(place).as_posix() for f in place.rglob("*") if f.is_file()} for place in want}

        # A folder with several packs: each gets a section with its name
        found = presets.scan(kits, "kits é", packs=True)
        assert sorted(name for name, _ in found.bad) == broken and dict(found.other) == {"Omnisphere": 1}, (found.bad, found.other)
        assert found.repeats == 3 and not any(p.had for p in found.presets) and not found.places.closed
        assert {p.plugin for p in found.presets if not p.place.here} == {"Purity", "../../../Trick", "Looperator", "Plugin Syl1"}, [p.plugin for p in found.presets if not p.place.here]
        calls = iter([False] * 20)                              # stops in the middle
        try:
            presets.add(found, found.presets, "Kits", should_stop=lambda: next(calls, True), **quiet)
            raise AssertionError("it should have stopped")
        except presets.Cancelled:
            assert {f for f in tmp.rglob("*")} == before
        r = presets.add(found, found.presets, "Kits", **quiet)
        assert there() == want, {k: (v ^ there()[k]) for k, v in want.items() if v != there()[k]}
        assert r["added"] == len(found.presets) == 34 and not r["bad"] and not r["refused"] and shaperbox_check.rows() == [("Shaper", 59, "time,compressor")], r

        # The files are what the plugins write themselves
        a = serum2 / "Kit A"
        assert (a / "Native.fxp").read_bytes() == native and (a / "New.SerumPreset").read_bytes() == b"XferJson\0{}"
        made = (a / "One.fxp").read_bytes()
        assert made[60:] == serum("one") and struct.unpack(">I", made[56:60])[0] == len(made) - 60 and made[28:56] == b"One".ljust(28, b"\0")
        assert (libraries / "u-he/Hive/Kit A/Hive.h2p").read_bytes() == hive("one")
        patch = json.loads((libraries / "Spire/Kit A/Spire.spf2").read_text(encoding="utf-8"))
        assert list(patch) == ["author", "vendor", "bank", "notes", "icon", "favorite", "tags", "parameters"] and patch["tags"] == ["Bass", "", "", "", ""]
        p = patch["parameters"]
        assert len(p) == 722 and (p["mode"], p["poly"], p["pitch_fine"], p["mod_wheel"], p["anticlick"]) == (0, 0.001, 0.719, 0.721, 0.722) and patch["author"] == "é"
        old = json.loads((libraries / "Spire/Kit A/Spire 1.0.spf2").read_text(encoding="utf-8"))["parameters"]
        assert list(old) == list(p) and [old[k] for k in ("poly", "boost", "macro1", "macro4", "pitch_shift", "pitch_fine", "mod_wheel", "anticlick")] == [0.001, 0.712, 0, 0, 0.5, 0.5, 0, 0]
        assert (libraries / "ZENOLOGY/Bank.fzi").read_bytes() == b"KoaFziFile00001 PG-ZNLGY" + bytes(24)
        for f in (fl / lists).rglob("*.fst"):
            blob = f.read_bytes()
            assert blob[8] == fst.PLUGIN and [i for i, _ in events(blob)] == [199, 159, 28, 201, 212, 155, 213] and len(fst.read(blob)[1]) == 1, f

        # Again: it has them all, also under other names and when only a header is different. ZENOLOGY rewrites its banks, with your stars in them
        for name, now in (("Bank", bank("abc", stars=3)), ("Old bank", bank("de"))):
            (libraries / f"ZENOLOGY/{name}.bin").write_bytes(now)
            (libraries / f"ZENOLOGY/{name}.fzi").write_bytes(b"KoaFziFile00001 PG-ZNLGY\3")
        found = presets.scan(kits, "kits é", packs=True)
        assert all(p.had for p in found.presets), [p.name for p in found.presets if not p.had]
        (one / "Renamed").mkdir(parents=True)
        (one / "Renamed/Another name.fst").write_bytes((kits / "Kit A/Serum/One.fst").read_bytes())
        r = presets.run(one, "One", **quiet)
        assert (r["added"], r["had"], r["places"][0]["title"], r["output"]) == (0, 1, "Serum 2", None) and presets.last_added()["title"] == "Kits", r

        # Undo takes out what it put in, unless it has changed since
        assert presets.last_added()["count"] == 34
        (a / "One.fxp").write_bytes(b"worked on"); (a / "Mine.fxp").write_bytes(b"mine")
        open_now.append("FL Studio")
        assert "Close FL Studio" in refused(presets.undo) and (a / "Native.fxp").exists()
        open_now.clear()
        assert presets.undo() == (33, 1) and presets.last_added() is None and "nothing to undo" in refused(presets.undo)
        left = {f for f in tmp.rglob("*") if f.is_file()} - before
        assert {f for f in left if "kept" not in f.parts} == {a / "One.fxp", a / "Mine.fxp", one / "Renamed/Another name.fst"}, left
        (a / "One.fxp").unlink()

        # One preset by itself, next to another with that name. Nothing is overwritten
        r = presets.run(one, "Another name", **quiet)
        assert Path(r["output"]) == serum2 / "User" and (serum2 / "User/Another name.fxp").exists()
        (one / "Renamed/Another name.fst").write_bytes(save(wrapped("Serum", serum("different"), "XfsX")))
        assert presets.run(one, "Another name", **quiet)["added"] == 1 and (serum2 / "User/Another name 2.fxp").read_bytes()[60:] == serum("different")
        assert presets.undo() == (1, 0) == presets.undo() and (a / "Mine.fxp").exists() and not (serum2 / "User").exists()

        # A dropped pack keeps its name. What was taken out of a mixer track isn't added a second time with the track
        r = presets.run(kits / "Kit B", "My pack", **quiet)
        assert {p.relative_to(fl / "Presets").as_posix() for p in fl.rglob("*.fst")} == {
            "Mixer presets/My pack/Reverb only.fst", "Plugin presets/Effects/Gross Beat/My pack/Beat.fst", "Plugin presets/Effects/Gross Beat/My pack/Track.fst",
            "Plugin presets/Effects/Fruity Wrapper - Looperator/My pack/Track.fst", "Channel presets/My pack/Channel.fst"} and r["added"] == 6, r
        presets.undo()
        assert not list(fl.rglob("*.fst")) and not shaperbox_check.rows()

        # ShaperBox can say no without keeping the rest out
        open_now.append("FL Studio")
        r = presets.run(kits / "Kit B", "My pack", **quiet)
        assert r["added"] == 5 and "Close FL Studio" in r["refused"]["ShaperBox"] and not shaperbox_check.rows() and presets.undo() == (5, 0), r
        (one / "Renamed/Another name.fst").write_bytes((kits / "Kit B/Shaper.fst").read_bytes())
        assert "Close FL Studio" in refused(presets.run, one, "One", **quiet)
        open_now.clear()

        # A preset that changes between looking and adding, and a folder with nothing in it
        found = presets.scan(kits / "Kit A/Serum", "Serum")
        (kits / "Kit A/Serum/One.fst").write_bytes(b"gone")
        r = presets.add(found, found.presets, "Serum", **quiet)
        assert r["bad"] == ["One"] and r["added"] == len(found.presets) - 1, r
        (tmp / "nothing").mkdir()
        assert "no presets" in refused(presets.run, tmp / "nothing", "Nothing", **quiet)
        assert "damaged" in refused(presets.run, kits / "Kit B/cut.fxp", "Cut", **quiet)
        if not system.WINDOWS:
            nexus_check(tmp, quiet)
    print(json.dumps({"presets": "fine"}))


if __name__ == "__main__":
    main()
