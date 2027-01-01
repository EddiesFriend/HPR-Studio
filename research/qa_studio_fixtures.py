"""Miniature installations confined to tmp/qa_studio. Never consult live game/OS profiles."""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import time
import uuid

import pytest

from hpr import changes, discovery, installation, library, loading, snapshot, vault, video
from hpr.tasks import Task

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "tmp" / "qa_studio"
A, B = "UI/LOADING/1259204.BNDL", "UI/LOADING/1259205.BNDL"
KA, KB = "l1259204", "l1259205"
EXE = snapshot.GAME_EXE


def local():
    if QA.resolve() != QA or QA.parent.resolve() != ROOT / "tmp":
        raise ValueError("Refusing redirected fixture workspace")
    QA.mkdir(exist_ok=True, parents=True)
    return QA


@contextmanager
def isolated():
    with TemporaryDirectory(prefix="qa-",dir=local()) as tmp:
        folder = Path(tmp)
        assert folder.resolve(strict=True) == folder and folder.parent == QA
        yield folder


def put(path, data):
    assert path.resolve().is_relative_to(QA) and path.resolve() == path
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(data)
    return path


def tiny(rel, value=0xF800):
    """Single 16 × 16 BC1 control bundle, never distributed as real game content."""
    raw = bytearray(384)
    name = Path(rel).stem
    rid = int(name)
    struct.pack_into("<4s11I",raw,0,b"bnd2",3,1,384,1,48,128,256,384,384,8,0)
    struct.pack_into("<20I",raw,48,rid,0,0,0,96,128,0,0,96,128,0,0,0,0,0,0,0,1,0,0)
    raw[128+12] = 7
    struct.pack_into("<I",raw,128+0x2c,71)
    struct.pack_into("<4H",raw,128+0x34,16,16,1,1)
    raw[128+0x3d] = 1
    raw[256:] = struct.pack("<HHI",value,0,0)*16
    raw += (f'<ResourceStringTable>\n<Resource id="{rid:016x}" type="RwRaster" '
            f'name="{name}"/>\n</ResourceStringTable>\n').encode("ascii")
    return bytes(raw)


def installation_tree(game):
    put(game / EXE, b"QA only, non-executable fake version 1")
    put(game/A, tiny(A))
    put(game/B, tiny(B))
    for folder in ("UI/MOVIES","UI/MOVIES_4K","DECALLIBRARY","empty"):
        (game/folder).mkdir(parents=True)
    return game


def definitions(root):
    # Only real metadata is used for loading names. A stripped test game
    # intentionally lacks gameplay data, so the public index is marked historical.
    folder = root / "RESOURCE_MAP"
    data = json.loads((ROOT/"RESOURCE_MAP/events.json").read_text(encoding="utf8"))
    data["events"] = [e for e in data["events"] if set(e["loading_ids"]) & {"1259204","1259205"}]
    data["map"] = {}
    files = {"events":data, "videos":{"videos":{},"screens":{},"sps":{}},
             "verification":{"observations":{},"families":{}}, "decals":{}}
    for name, doc in files.items():
        put(folder/(name+".json"),json.dumps(doc,ensure_ascii=False).encode())


def wait(job, deadline=12):
    end = time.monotonic()+deadline
    while not job.finished:
        assert time.monotonic() < end, (job.title,job.detail)
        time.sleep(.01)
    return job.public(True)


class Lab:
    running = False

    def __init__(self, home, monkeypatch):
        self.home = home
        self.root = home/"工作室 A"
        self.game = installation_tree(home/"安装 A")
        self.profile = home/"资料 A"
        put(self.profile/"options.ini",b"window=1")
        put(self.profile/"save"/"player.bin",b"previous valid player data")
        self.sources = {"game":self.game, "profile":self.profile}
        definitions(self.root)
        for module in (changes,vault,installation,library):
            monkeypatch.setattr(module,"running",lambda: self.running)
        monkeypatch.setattr(discovery,"sources_for",lambda game: {**self.sources,"game":game})
        monkeypatch.setattr(discovery,"discover",lambda:[self.game])
        monkeypatch.setattr(video,"find_rad",lambda *a,**kw: None)
        self.studio = None

    def start(self, monitor=False):
        assert not self.studio
        self.studio = library.Studio(self.root)
        if monitor:
            self.studio.start(self.game)
            loaded = wait(self.studio.jobs.get(self.studio.initial))
            assert loaded["status"] == "done", loaded
        else:
            self.studio.open(self.game,Task("识别","open"))
        return self.studio

    def close(self):
        if self.studio is not None:
            self.studio.close()
            self.studio = None

    def run(self, action, expected="done", **data):
        job = self.studio.action(action,data)
        state = wait(self.studio.jobs.get(job["job"]))
        assert state["status"] == expected, (action,state)
        return state["result"] if expected=="done" else state

    def input(self, rel=A, color=0x07e0, payload=None):
        path = put(self.home/"导入"/(uuid.uuid4().hex+".BNDL"),tiny(rel,color) if payload is None else payload)
        opened = self.run("import",path=str(path),kind="loading")
        return dict(key="l"+Path(rel).stem,source=opened["id"],params={"passthrough":True})

    def stage(self, *rels, color=0x07e0):
        return self.run("stage",items=[self.input(rel,color) for rel in (rels or (A,))])

    def review(self, *keys, **options):
        return self.run("review",items=[dict(key=key,**options) for key in (keys or (KA,))])


@pytest.fixture
def lab(monkeypatch):
    with isolated() as home:
        fixture = Lab(home,monkeypatch)
        try:
            yield fixture
        finally:
            fixture.close()


@pytest.fixture
def mini(lab):
    base = lab.home/"test-baseline"
    snapshot.make_snapshot(base, lab.sources)
    return vault.Vault(snapshot.Snapshot(base),lab.game,lab.root/"vault")


def change(v, rel=A, color=0x07e0):
    p=put(v.root/"candidates"/(uuid.uuid4().hex+".BNDL"),tiny(rel,color))
    return vault.Change(rel,p,snapshot.digest(v.game/rel),snapshot.digest(p))


def validate(rel, path, original):
    assert rel in (A,B)
    return loading.validate(path,original)


def commit(v,*items,**kwargs):
    return v.commit(list(items) or [change(v)],"QA",validate,**kwargs)


def mark_pending(v, completed):
    state = {**completed,"state":"committing"}
    vault.save_json(v.journal(completed["id"]),state)
    return state


def same_stamp(path, payload):
    assert path.resolve().is_relative_to(QA)
    old = path.stat()
    path.write_bytes(payload)
    os.utime(path,ns=(old.st_atime_ns,old.st_mtime_ns))
    new = path.stat()
    assert (old.st_size,old.st_mtime_ns,old.st_ino) == (new.st_size,new.st_mtime_ns,new.st_ino)


def hashes(game, *rels):
    return {rel:sha256((game/rel).read_bytes()).hexdigest() for rel in (rels or (A,B))}
