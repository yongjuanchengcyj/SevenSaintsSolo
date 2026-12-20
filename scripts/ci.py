"""Run portable checks on Python 3.13 without the game or private data."""
import hashlib
import marshal
import re
import struct
import sys
import tempfile
import types
import zipfile
import zlib
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
import build_live18 as builder

ASSETS = ["aura-cryo", "aura-pyro", "frozen-live", "face-agent", "face-barbara",
          "face-bennett", "face-kaeya", "face-mona", "face-mona2"]
ASSETS += ["summon-"+name for name in ("0","1","2","3","shield","eye","cat","ring","mirror","field")]
FILES = ["README.md", "LICENSE", ".github/workflows/ci.yml", ".gitattributes","src/tactics.py",
         ".gitignore", "scripts/ci.py", "src/build_live18.py", "src/test_live18.py",
         "src/live18.py"] + ["src/assets/" + n + ".png" for n in ASSETS]


FILES += ["src/collection_scan.py","scripts/index_faces.py","src/offline_ui.py","src/planner.py","src/deck_import.py","lab/share.mjs","scripts/check_decks.py"] + ["lab/"+name for name in
          ("db.mjs","bot.mjs","sim.mjs","cli.mjs","test.mjs","sample.json","package.json","package-lock.json")]


def check_files():
    for name in FILES:
        path = ROOT / name
        assert path.is_file() and not path.is_symlink(), name
        data = path.read_bytes()
        if name.endswith(".png"):
            assert data.startswith(b"\x89PNG\r\n\x1a\n"), name
            width, height = struct.unpack_from(">II", data, 16)
            assert 0 < width <= 128 and 0 < height <= 128, name
            offset = 8
            kinds = []
            while offset < len(data):
                size, kind = struct.unpack_from(">I4s", data, offset)
                end = offset + 8 + size
                assert kind in (b"IHDR", b"IDAT", b"IEND"), name
                assert zlib.crc32(data[offset+4:end]) == struct.unpack_from(">I", data, end)[0], name
                kinds.append(kind)
                offset = end + 4
            assert offset == len(data) and kinds[0] == b"IHDR" and kinds[-1] == b"IEND"
            assert b"IDAT" in kinds
        else:
            text = data.decode("utf-8")
            if name.endswith(".py"):
                compile(text, name, "exec")
            if name != "LICENSE":
                assert not re.search(r"(?i)[a-z]:[\\/]users[\\/]|/hom[e]/[^/]+/|[\w.+-]+@[\w.-]+\.[a-z]{2,}|对局-\d{8}|gh[pousr]_\w{25,}|github_pat_\w{25,}", text), name
    assert set(p.stem for p in (SRC / "assets").glob("*.png")) == set(ASSETS)


def check_builder():
    # Synthetic one-entry PyInstaller archive. Never execute the output.
    raw = marshal.dumps(compile("VERSION='live12'", "app.py", "exec"))
    payload = zlib.compress(raw)
    toc = builder.HEADER.pack(32, 0, len(payload), len(raw), 1, b"s")
    toc += b"app".ljust(32-len(toc), b"\x00")
    size = len(payload) + len(toc) + builder.COOKIE.size
    cookie = builder.COOKIE.pack(b"TESTONLY", size, len(payload), len(toc), 313, b"python313.dll")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp)/"fixture.bin", Path(tmp)/"out.bin"
        src.write_bytes(payload + toc + cookie)
        expected = builder.EXPECTED
        try:
            builder.build(src, dst)
        except ValueError:
            assert not dst.exists()
        else:
            raise AssertionError("Unexpected base accepted")
        try:
            builder.EXPECTED = hashlib.sha256(src.read_bytes()).hexdigest()
            builder.build(src, dst)
            data = dst.read_bytes()
            magic, size, start, length, *_ = builder.COOKIE.unpack(data[-builder.COOKIE.size:])
            assert magic == b"TESTONLY" and len(data) == size
            items = {}
            offset = start
            while offset < start + length:
                n, pos, packed, raw, compressed, kind = builder.HEADER.unpack_from(data, offset)
                assert n >= builder.HEADER.size and n % 16 == 0
                entry = data[offset+builder.HEADER.size:offset+n].rstrip(b"\x00").decode()
                entry_data = zlib.decompress(data[pos:pos+packed])
                assert compressed and len(entry_data) == raw
                items[entry] = entry_data
                offset += n
            assert offset == start + length and len(items) == len(ASSETS) + 1
            assert isinstance(marshal.loads(items["app"]), types.CodeType)
            for label in ASSETS:
                assert items["assets\\" + label + ".png"] == (SRC/"assets"/(label+".png")).read_bytes()
        finally:
            builder.EXPECTED = expected


def check_strategy():
    # Only replace live12 interfaces. All tested branches run src/live18.py.
    from types import SimpleNamespace as NS
    @dataclass(frozen=True)
    class Member:
        hp: int
        alive: bool = True
        burst: bool = False
        frozen: bool = False

    @dataclass
    class Board:
        active: int
        party: tuple
        dice: dict
        opponent_hp: int = 10
        opponent_aura: str = None

    @dataclass
    class Context:
        round: int = 1
        discount: bool = False
        fast: bool = False
        switched: bool = False
        katheryne: bool = False
        supports: int = 0
        attempted: set = field(default_factory=set)

    def spend(dice, element, exact, any_count):
        assert set(dice) <= {"omni"}
        left = dice.get("omni", 0) - exact - any_count
        return {"omni":left} if left >= 0 else None

    def choice(kind, score, index=0, card=None, lethal=False):
        return NS(kind=kind, score=score, index=index, card=card, lethal=lethal)

    cards = {name:NS(kind=kind, cost=cost, support=kind=="katheryne", matching=True)
             for name, kind, cost in [("cake","food_heal",1), ("swap","discount",0),
                                       ("quick","fast",0), ("support","katheryne",1)]}
    def unexpected(*args):
        raise AssertionError("Test left the isolated policy branch")
    sys.modules.update(policy=NS(Member=Member, Board=Board, spend=spend, Choice=choice,
        CARDS=cards, PARTY_ELEMENTS=("electro","electro","dendro"), ELEMENTS=("electro","omni"),
        NAMES=("雷电将军","刻晴","柯莱"), skills=lambda *args:[], choose=unexpected,
        tuning_choice=lambda b,c,h,s:h), vision=NS(Vision=object), duel=NS(Duel=object),
        cv2=NS(), numpy=NS(), windows_game=NS(GameUnavailable=RuntimeError))
    import live18 as m
    m.lab.CACHE={"titles":{"新牌":"新牌"}}
    probe=NS(read_text=lambda frame,*a,**kw:[frame])
    assert m.Vision.card_name(probe,(" 新牌！",.9))=="新牌"
    assert m.Vision.card_name(probe,("新牌",.6)) is None
    assert m.Vision.card_name(probe,("cake",.8))=="cake"
    m.lab.CACHE=None
    def decide(board, names, **kwargs):
        hand = [NS(name=n,point=(i,0)) for i,n in enumerate(names)]
        return m.select(board,Context(**kwargs),hand)[0]
    wounded, dead, healthy = m.Member(2), m.Member(0,False), m.Member(9)
    solo = m.Board(1,(dead,wounded,dead),{"omni":1})
    heal = decide(solo,["cake"])
    assert heal.kind == "card" and heal.index == 1 and heal.card.name == "cake"
    frozen = m.Board(0,(m.Member(4,frozen=True),healthy,dead),{})
    assert decide(frozen,[]).kind == "end"
    assert decide(frozen,["swap"]).card.name == "swap"
    assert decide(frozen,[],discount=True).index == 1
    ready = replace(frozen,dice={"omni":5})
    assert decide(ready,["quick","support"]).card.name == "quick"
    assert decide(ready,["support"],round=4).card.name == "support"
    assert decide(ready,["support"],supports=4).kind == "switch"
    assert decide(ready,["quick"],fast=True).kind == "switch"
    assert m.reaction("electro",("pyro",)) == 2
    assert m.reaction("dendro",("cryo",)) == 0
    wet = replace(healthy,auras=("hydro",))
    assert m.reserve(wet,[m.Enemy(1,True,(),False,"cryo")]) < m.reserve(wet,[])
    hand = [NS(name="cake",point=(1,0)),NS(name="quick",point=(2,0))]
    assert not m.protected_tune(solo,Context(),hand,0)
    t=m.t
    eye,cat,mirror=t.Summon("eye",3),t.Summon("cat",2),t.Summon("mirror",0)
    assert t.damage((eye,cat),())==4
    assert t.damage((mirror,),("pyro",))==3 and not t.shield((mirror,))
    assert t.shield((t.Summon("mirror",1),))==1
    assert t.forecast((eye,),(t.Summon("ring",1),),())==(2,1)
    threat=m.Board(0,(m.Member(4),healthy,dead),{"omni":1},opposing=(eye,cat))
    assert decide(threat,[]).kind=="switch"
    for names,lead in t.PRESETS.values():
        m.configure(names,lead)
        assert m.p.PARTY_ELEMENTS[lead]==t.HEROES[names[lead]].element
    m.configure(*t.PRESETS["新手融化"])
    assert m.reroll_elements(1,[healthy]*3,["cryo","omni","geo"])=={"geo"}
    melt=m.Board(0,(healthy,dead,dead),{"omni":3},5,"cryo")
    assert decide(melt,[]).lethal
    assert not any(s.lethal for s in m.skills(replace(melt,opposing=(t.Summon("mirror",1),)),
                                           Context(),0,{"omni":3}))
    m.configure(t.DEFAULT,0)
    with tempfile.TemporaryDirectory() as tmp:
        t = datetime(2000,1,1)
        assert m.session_dir(Path(tmp),t) != m.session_dir(Path(tmp),t)


if __name__ == "__main__":
    if sys.version_info[:2] != (3,13) or not __debug__:
        raise SystemExit("Use Python 3.13 without -O")
    check_files()
    check_builder()
    check_strategy()
    out = ROOT/"dist"/"SevenSaintsSolo-source.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in FILES:
            item = zipfile.ZipInfo(name)
            bundle.writestr(item, (ROOT/name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    print("PASS: source, PNG checksums, builder and offline strategy tests")
