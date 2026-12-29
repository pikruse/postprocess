# packaging/shaperbox_check.py
"""Add presets to a made-up ShaperBox library, undo it, and save them as .fxp. Touches nothing of yours.

    python packaging/shaperbox_check.py
"""
import json
import sqlite3
import struct
import sys
import tempfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import shaperbox as sb


def number(n):
    size = (n.bit_length() + 7) // 8
    return bytes([size]) + n.to_bytes(size, "little")


def tree(kind, props, kids=()):
    out = kind.encode() + b"\0" + number(len(props))
    for k, v in props.items():
        raw = b"\2" if v is True else b"\3" if v is False else b"\5" + v.encode() + b"\0"
        out += k.encode() + b"\0" + number(len(raw)) + raw
    return out + number(len(kids)) + b"".join(kids)


def fst(shown=("time", "dynamics"), version="59", mark="", product="ShaperBox3"):
    value = lambda i, v: tree("bool", {"id": i, "value": v})
    state = tree("PluginState", {"version": version, "ProgramName": mark}, [
        tree("PluginStateMetaData", {"id": "metaData"}, [value("productName", product), value("productVersion", "3.2.1")]),
        *(tree(m.title() + "State", {"id": m}, [value("VISIBLE", m in shown), value("on", True)]) for m in ("time", "dynamics", "volume"))])
    return b"FLhd" + b"\0" * 20 + sb.MAGIC + zlib.compress(state) + b"what FL adds after it"


def refused(f, *args, **kw):
    try:
        f(*args, **kw)
    except ValueError as e:
        return str(e)
    raise AssertionError("it should have been refused")


def rows(sql="SELECT name, version, custom FROM presets WHERE author = '' ORDER BY name"):
    con = sqlite3.connect(sb.LIBRARY / "presets.db")
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def library():
    """An empty made-up library, like ShaperBox makes on its first start."""
    sb.LIBRARY.mkdir()
    con = sqlite3.connect(sb.LIBRARY / "presets.db")
    for table, columns in sb.COLUMNS.items():
        con.execute(f'CREATE TABLE {table} ({", ".join(f"[{c}]" for c in columns)})')
    con.execute("INSERT INTO presets VALUES ('f00', 'Factory', 'Cableguys', '0', 60, 'time')")
    con.commit(); con.close()


def add(folder, title, should_stop=lambda: False):
    return sb.add(sb.collect(folder)[0], title, lambda f: None, should_stop)


def main():
    sb.open_hosts()                                      # the real one: it only has to run here
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sb.LIBRARY, sb.KEPT = tmp / "ShaperBox3", tmp / "kept"
        open_now = []
        sb.open_hosts = lambda: open_now
        pack = tmp / "pack é"
        for path, blob in {"a/One.fst": fst(), "b/One.fst": fst(), "b/Two é.fst": fst(("volume",), "22"),
                           "c/One.fst": fst(mark="another one"), "bad.fst": b"FLhd nothing", "cut.fst": fst()[:90], "other.fst": fst(product="HalfTime")}.items():
            (pack / path).parent.mkdir(parents=True, exist_ok=True)
            (pack / path).write_bytes(blob)

        assert "no library" in refused(add, pack, "Pack")
        library()
        open_now.append("Ableton Live")
        assert "Close Ableton Live" in refused(add, pack, "Pack")
        open_now.clear()
        assert not rows() and sb.last_added() is None and not list(sb.LIBRARY.rglob("*.dat"))

        found, repeats, bad = sb.collect(pack)
        assert (len(found), repeats, [name for name, _ in bad]) == (3, 1, ["bad.fst", "cut.fst", "other.fst"])
        assert not any(sb.has(p["name"], p["chunk"], *sb.there())[0] for p in found) and add(pack, "Pack") == (3, 0)
        assert [sb.has(p["name"], p["chunk"], *sb.there())[:2] for p in found] == [(True, "One"), (True, "Two é"), (True, "One 2")]
        assert rows() == [("One", 59, "time,compressor"), ("One 2", 59, "time,compressor"), ("Two é", 22, "volume")], rows()
        assert len(rows("SELECT * FROM queue")) == 3 * 7
        for (key,) in rows("SELECT hash FROM presets WHERE author = ''"):
            assert sb._file(key).read_bytes().startswith(sb.MAGIC) and b"FL adds" not in sb._file(key).read_bytes()
        assert len(list(sb.KEPT.glob("*.db"))) == 1

        assert add(pack, "Again") == (0, 3) and sb.last_added()["title"] == "Pack"

        (tmp / "more").mkdir(); (tmp / "more/Late.fst").write_bytes(fst(mark="late"))
        (tmp / "two").mkdir(); (tmp / "two/One.fst").write_bytes(fst(mark="first")); (tmp / "two/Two.fst").write_bytes(fst(mark="second"))
        calls = iter([False])                                  # stops in the middle
        try:
            add(tmp / "two", "Stopped", lambda: next(calls, True))
            raise AssertionError("it should have stopped")
        except sb.Cancelled:
            assert len(rows()) == 3 and len(list(sb.LIBRARY.rglob("*.dat"))) == 3
        assert add(tmp / "more", "More") == (1, 0) and sb.last_added()["title"] == "More"
        assert sb.undo() == 1 and sb.undo() == 3 and not rows() and not rows("SELECT * FROM queue")
        assert not list(sb.LIBRARY.rglob("*.dat")) and rows("SELECT name FROM presets") == [("Factory",)]
        assert "nothing to undo" in refused(sb.undo)

        r = sb.run(pack, "Pack", kind="fxp", save_to=tmp / "out")
        files = sorted(Path(r["output"]).rglob("*.fxp"))
        assert len(files) == 3 and Path(r["output"]).name == "Pack FXP"
        for f in files:
            b = f.read_bytes()
            assert b[:4] == b"CcnK" and struct.unpack(">I", b[4:8])[0] == len(b) - 8 and b[16:20] == b"CGL3"
            assert struct.unpack(">I", b[56:60])[0] == len(b) - 60 and zlib.decompress(b[60 + len(sb.MAGIC):]).startswith(b"PluginState")
        assert Path(sb.run(pack, "Pack", kind="fxp", save_to=tmp / "out")["output"]).name == "Pack FXP 2"

        # Every kind of file gives the same presets back, and one pack can mix them
        want = [(p["name"], p["chunk"]) for p in sb.collect(pack)[0]]
        v = Path(sb.run(pack, "Pack", kind="vstpreset", save_to=tmp / "out")["output"])
        for folder, kind in ((Path(r["output"]), "fxp"), (v, "vstpreset")):
            found, _, bad = sb.collect(folder)
            assert not bad and [(p["name"], p["chunk"]) for p in found] == want and len(list(folder.rglob(f"*.{kind}"))) == 3
        mix = tmp / "mix"
        mix.mkdir()
        (mix / "One.fst").write_bytes(fst()); (mix / "One.fxp").write_bytes(sb.fxp({"name": "One", **sb.read(fst(mark="not the same"))}))
        (mix / "One.vstpreset").write_bytes(sb.vst3(sb.read(fst())))
        m = sb.run(mix, "Mix", kind="fxp", save_to=tmp / "out")
        assert m["added"] == 2 and m["repeats"] == 1 and len(list(Path(m["output"]).iterdir())) == 2, m
        assert add(mix, "Mix") == (2, 0) and sb.undo() == 2

        con = sqlite3.connect(sb.LIBRARY / "presets.db")
        con.execute("ALTER TABLE presets ADD COLUMN surprise"); con.commit(); con.close()
        assert "doesn't know" in refused(add, pack, "Pack") and not rows()
    print(json.dumps({"shaperbox": "fine"}))


if __name__ == "__main__":
    main()
