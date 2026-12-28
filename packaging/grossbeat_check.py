# packaging/grossbeat_check.py
"""Put made-up Gross Beat presets into a made-up FL Studio, and turn them into banks. Touches nothing of yours.

    python packaging/grossbeat_check.py
"""
import io
import json
import shutil
import struct
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gui
from src import grossbeat as gb
from src import shaperbox, system
from src.daw.flp import events


def state(mark="", version=0x80003, curve=3):
    """Gross Beat's settings and its 72 slots, the first one named mark."""
    v = version >> 16 or version
    out = struct.pack("<I", version) + bytes(36 if v >= 2 else 32) + bytes(9 - (v < 3) - (v < 5))
    for n in range(72):
        name = (mark if n == 0 else f"Slot {n}").encode()
        size = bytes([len(name)]) if len(name) < 255 else b"\xff" + struct.pack("<I", len(name))
        out += size + name + bytes(15) + struct.pack("<III", 3, curve, n % 5) + bytes(range(24)) * (n % 5) + b"\xff" * 20
    return out


def fst(*plugins, wide=True):
    """An FL preset with these plugins: [(name, state)]. With more than one it's a mixer track's."""
    def event(eid, data):
        n, size = len(data), b""
        while True:
            n, low = n >> 7, n & 127
            size += bytes([low | 128 if n else low])
            if not n:
                return bytes([eid]) + size + data
    mixer = len(plugins) > 1
    body = event(199, b"24.1.2\0") + b"\x9f\1\2\3\4" + b"\x1c\3" + event(236, b"a mixer track") * mixer
    for name, data in plugins:
        body += event(201, name.encode("utf-16-le") + b"\0\0" if wide else name.encode() + b"\0") + event(212, bytes(52)) + b"\x9b\0\0\0\0"
        body += event(213, data) + b"\x62\1\0" * mixer
    return b"FLhd" + struct.pack("<IHHH", 6, 0x40 if mixer else 0x30, 1, 96) + b"FLdt" + struct.pack("<I", len(body)) + body


def load(bank):
    """(name, state) of a bank, read in the plugin's order."""
    f = io.BytesIO(bank)
    big = lambda: struct.unpack(">I", f.read(4))[0]
    little = lambda: struct.unpack("<I", f.read(4))[0]
    assert f.read(4) == b"CcnK" and big() == len(bank) - 8 and f.read(4) == b"FBCh" and big() == 1
    assert f.read(4) == b"IGBe" and (big(), big()) == (1, 1) and f.read(128) == bytes(128) and big() == len(bank) - 0xa0 and f.tell() == 0xa0
    assert little() == 0x7FFFFFFA and f.read(1) == b"\0" and little() == 1
    f.seek(little(), 1)
    assert little() == 1
    name = f.read(24)
    assert name[-1] == 0 and little() == 1
    f.seek(struct.unpack("<Q", f.read(8))[0], 1)
    assert little() == 0
    data = f.read(little())
    assert f.read() == b""
    return name.rstrip(b"\0").decode("latin-1"), data


def into_fl(tmp, pack, one, two, old):
    """Everything about adding them to FL Studio's own list."""
    # Where that is: FL's settings say so
    real = Path.home, system.WINDOWS
    home, music = tmp / "home", tmp / "Music é"
    try:
        Path.home, system.WINDOWS = staticmethod(lambda: home), False
        assert gb.fl_folder() is None
        assert "Open it once" in refused(gb.add, pack, "Pack")
        settings = home / "Library/Preferences/Image-Line/reg.xml"
        settings.parent.mkdir(parents=True)
        xml = '<?xml version="1.0" encoding="utf-8"?>\n<XMLReg><Key Name="Key1"><Key Name="HKEY_CURRENT_USER"><Key Name="Software"><Key Name="Image-Line">' \
              '<Key Name="Shared"><Key Name="Paths">%s</Key></Key></Key></Key></Key></Key></XMLReg>'
        settings.write_text(xml % "", encoding="utf-8")
        inside = "FL Studio/Presets/Plugin presets/Effects/Gross Beat"
        assert gb.fl_folder() == home / "Documents/Image-Line" / inside
        settings.write_text(xml % f'<Value Name="Shared data" Type="2">{music}/</Value>', encoding="utf-8")
        assert gb.fl_folder() == music / inside
    finally:
        Path.home, system.WINDOWS = real
    gb.fl_folder()                                             # the real one: it only has to run here
    fl = music / inside
    gb.fl_folder = lambda: fl
    assert "Open it once" in refused(gb.add, pack, "Pack") and not music.exists()
    (music / "FL Studio").mkdir(parents=True)

    def listed():
        """{path: state} of what FL would find there. Each has to be a preset for one plugin."""
        out = {}
        for f in fl.rglob("*.fst"):
            blob = f.read_bytes()
            (data, _), = gb.presets(blob)
            assert blob[8:10] == b"\x30\0" and [i for i, _ in events(blob)] == [199, 159, 28, 201, 212, 155, 213], f
            out[f.relative_to(fl).as_posix()] = data
        return out

    section = {"Pack/One.fst": one, "Pack/Mixer é.fst": two, "Pack/Mixer é 2.fst": one, "Pack/Old.fst": old,
               "Pack/A name that is longer than the plugin has room for.fst": old}
    calls = iter([False] * 14)                                 # stops in the middle
    try:
        gb.add(pack, "Pack", should_stop=lambda: next(calls, True))
        raise AssertionError("it should have stopped")
    except gb.Cancelled:
        assert not listed() and not (fl / "Pack").exists()
    r = gb.add(pack, "Pack")
    assert (r["to"], r["added"], r["had"], r["repeats"], r["other"], r["section"]) == ("fl", 5, 0, 1, 3, "Pack"), r
    assert sorted(r["bad"]) == ["cut.fst", "long.fst", "new.fst", "short.fst"] and Path(r["output"]) == fl / "Pack"
    assert listed() == section, list(listed())
    assert (fl / "Pack/One.fst").read_bytes() == (pack / "a/One.fst").read_bytes()
    r = gb.add(pack, "Pack again")
    assert (r["added"], r["had"]) == (0, 5) and listed() == section

    # One preset goes into the list itself, next to another with that name
    alone = tmp / "alone"
    alone.mkdir()
    for n, slots in enumerate((state("three"), state("four"))):
        (alone / "One.fst").write_bytes(fst(("Gross Beat", slots)))
        r = gb.add(alone, "One")
        assert (r["added"], r["section"], Path(r["output"])) == (1, "", fl / ("One 2.fst" if n else "One.fst")), r
        assert gb.presets((alone / "One.fst").read_bytes())[0][0] == slots

    # The app sorts them: with nothing chosen they go to FL, also next to ShaperBox presets
    shutil.rmtree(fl)
    quiet = {"save_to": tmp, "log": lambda *_: None}
    r = gui._presets({"to": None, "source": pack, "title": "Pack"}, **quiet)
    assert r["to"] == "fl" and listed() == section
    from shaperbox_check import fst as shaper
    (pack / "Shaper.fst").write_bytes(shaper())
    shutil.rmtree(fl)
    shaperbox._add = lambda found, *_: (len(found), 0)
    r = gui._presets({"to": None, "source": pack, "title": "Pack"}, **quiet)
    assert (r["to"], r["added"], r["gross"], r["fl"]["added"], r["fl"]["other"]) == ("library", 1, 0, 5, 0) and listed() == section, r
    assert sorted(r["bad"]) == ["Named.fst", "Reverb.fst", "empty.fst"] and Path(r["output"]) == fl / "Pack", r["bad"]
    gb.fl_folder = lambda: None
    r = gui._presets({"to": None, "source": pack, "title": "Pack"}, **quiet)
    assert r["gross"] == 8 and "fl" not in r, r


def refused(f, *args, **kw):
    try:
        f(*args, **kw)
    except ValueError as e:
        return str(e)
    raise AssertionError("it should have been refused")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        pack, out = tmp / "pack é", tmp / "out"
        other = ("Fruity Reeverb 2", b"\1\2\3")
        one, two, old = state("one"), state("x" * 300), state("old", version=4, curve=2)
        for path, blob in {"a/One.fst": fst(("Gross Beat", one)), "b/One.fst": fst(("Gross Beat", one)), "b/One.txt": b"Gross Beat",
                           "b/Mixer é.fst": fst(other, ("Gross Beat", two), other, ("Gross Beat", one)), "Old.fst": fst(("Gross Beat", old), wide=False),
                           "Reverb.fst": fst(other), "Named.fst": fst(("Reverb for Gross Beat", b"")), "empty.fst": b"", "cut.fst": fst(("Gross Beat", one))[:900],
                           "short.fst": fst(("Gross Beat", one[:-7])), "long.fst": fst(("Gross Beat", one + b"\0")),
                           "new.fst": fst(("Gross Beat", state(version=0x90003))), "A name that is longer than the plugin has room for.fst": fst(("Gross Beat", old))}.items():
            (pack / path).parent.mkdir(parents=True, exist_ok=True)
            (pack / path).write_bytes(blob)

        def check(r, title):
            assert (r["to"], r["added"], r["repeats"], r["other"], sorted(r["bad"])) == ("fxb", 5, 1, 3, ["cut.fst", "long.fst", "new.fst", "short.fst"]), r
            files = {p.relative_to(r["output"]).as_posix(): load(p.read_bytes()) for p in Path(r["output"]).rglob("*") if p.is_file()}
            assert files == {"a/One.fxb": ("One", one), "b/Mixer é.fxb": ("Mixer é", two), "b/Mixer é 2.fxb": ("Mixer é", one), "Old.fxb": ("Old", old),
                             "A name that is longer than the plugin has room for.fxb": ("A name that is longer t", old)}, list(files)
            assert Path(r["output"]).name == title

        check(gb.run(pack, "Pack", save_to=out), "Pack Gross Beat")
        zipped = tmp / "pack.zip"
        with zipfile.ZipFile(zipped, "w") as z:
            for f in pack.rglob("*.fst"):
                z.write(f, f.relative_to(pack))
        check(gb.run(zipped, "Pack", save_to=out), "Pack Gross Beat 2")

        calls = iter([False] * 14)                             # stops in the middle
        try:
            gb.run(pack, "Stopped", save_to=out, should_stop=lambda: next(calls, True))
            raise AssertionError("it should have stopped")
        except gb.Cancelled:
            assert not (out / "Stopped Gross Beat").exists()

        # Dropped as ShaperBox presets: the app is told what they are
        try:
            shaperbox.run(pack, "Pack")
            raise AssertionError("there's nothing for ShaperBox in it")
        except shaperbox.OnlyGrossBeat:
            pass
        for name, blob, why in (("other", fst(other), "Presets go"), ("cut", fst(("Gross Beat", one[:-7])), "damaged")):
            (tmp / name).mkdir(); (tmp / name / "a.fst").write_bytes(blob)
            assert why in refused(gb.run, tmp / name, name, save_to=out)
        (tmp / "none").mkdir()
        assert "no .fst" in refused(gb.run, tmp / "none", "None", save_to=out)
        into_fl(tmp, pack, one, two, old)
    print(json.dumps({"grossbeat": "fine"}))


if __name__ == "__main__":
    main()
