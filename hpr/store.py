"""SQLite library. A scan replaces the physical index as a unit and never erases user data."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import json
import hashlib
from pathlib import Path
import sqlite3
import threading

from .snapshot import now
from .vault import HASH, require

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    section TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL, updated TEXT NOT NULL,
    PRIMARY KEY(section, id)
);
CREATE TABLE IF NOT EXISTS assets (
    key TEXT PRIMARY KEY, kind TEXT NOT NULL, ref TEXT NOT NULL, category TEXT NOT NULL,
    sort_key INTEGER, info TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS files (
    rel TEXT PRIMARY KEY, key TEXT REFERENCES assets(key) ON DELETE CASCADE, variant TEXT NOT NULL,
    size INTEGER, mtime TEXT, identity TEXT, sha256 TEXT, baseline TEXT, info TEXT, error TEXT
);
CREATE INDEX IF NOT EXISTS files_key ON files(key);
CREATE TABLE IF NOT EXISTS events (
    key TEXT PRIMARY KEY, scene TEXT, faction TEXT, mode TEXT, region TEXT, name TEXT, info TEXT
);
CREATE TABLE IF NOT EXISTS event_links (
    asset TEXT REFERENCES assets(key) ON DELETE CASCADE,
    event TEXT REFERENCES events(key) ON DELETE CASCADE,
    PRIMARY KEY(asset,event)
);
CREATE INDEX IF NOT EXISTS events_reverse ON event_links(event);
CREATE TABLE IF NOT EXISTS supporting (
    group_name TEXT, id TEXT, info TEXT, PRIMARY KEY(group_name,id)
);
PRAGMA user_version=1;
"""


def dump(d):
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def stamped(plan):
    """Bind a deferred action to its exact reviewed fields and lifecycle state."""
    raw = {k: v for k, v in plan.items() if k != "checksum"}
    encoded = json.dumps(raw, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf8")
    return {**raw, "checksum":hashlib.sha256(encoded).hexdigest()}


def draft_revision(entry):
    """An icon choice or expected target can change even with identical TEX bytes."""
    return stamped(entry)["checksum"] if entry else None


def check_draft(request, entry):
    if "draftRev" in request:
        require(request["draftRev"] == draft_revision(entry),
                "待用素材或图标设置已变化，请刷新后重新选择")


def load_entry(section, key, value):
    if section == "system" and key == "queue_paused":
        # A broken pause flag must never silently resume queued work.
        return value != "false"
    if section not in ("queue", "finishing"):
        return json.loads(value)
    # This fallback is for display only. Never overwrite the broken row with it.
    queued = section == "queue"
    try:
        plan = json.loads(value)
        if (isinstance(plan, dict) and plan.get("id") == key
                and all(isinstance(plan.get(k),str) and plan[k] for k in ("label","when","authorized"))
                and HASH.fullmatch(plan["seal"])
                and plan["state"] in (("waiting","applying","blocked") if queued else ("waiting",))
                and plan["mode"] in (("after",) if queued else ("now","live"))
                and isinstance(plan["items"],list) and plan["items"]
                and all(isinstance(item,dict)
                        and all(isinstance(item.get(k),str) for k in ("key","variant","rel","from","name"))
                        and HASH.fullmatch(item["before"]) and HASH.fullmatch(item["after"])
                        for item in plan["items"])
                and isinstance(plan.get("dependencies",{}),dict)
                and isinstance(plan.get("draftRevisions",{}),dict)
                and stamped(plan) == plan):
            return plan
    except (TypeError, ValueError, KeyError, RecursionError):
        pass
    if not queued:
        return dict(id=key, state="blocked", items=[],
                    error="上次写入的对账记录不完整。已保留记录和草稿，请核对当前素材与修改历史。")
    return dict(id=key, label="队列记录不完整", when="", state="blocked", items=[],
                error="队列校验失败，已停止自动应用。请取消这条记录并从待应用素材重新核对。")


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        path.parent.mkdir(exist_ok=True, parents=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        if self.conn.execute("PRAGMA user_version").fetchone()[0] > 1:
            self.close()
            raise ValueError("索引由更新版本创建，请使用对应版本打开")
        self.conn.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        with self.lock, self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            yield self.conn

    def close(self):
        with self.lock:
            self.conn.close()

    def rows(self, sql, params=()):
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def entries(self, section):
        return {r["id"]: load_entry(section,r["id"],r["data"]) for r in self.rows(
            "SELECT id,data FROM kv WHERE section=? ORDER BY updated DESC,rowid DESC", (section,)
        )}

    def get(self, section, key, default=None):
        rows = self.rows("SELECT data FROM kv WHERE section=? AND id=?", (section, key))
        return load_entry(section,key,rows[0][0]) if rows else default

    def damaged_pause(self):
        rows = self.rows("SELECT data FROM kv WHERE section='system' AND id='queue_paused'")
        return bool(rows and rows[0][0] not in ("true","false"))

    @staticmethod
    def put_in(c, section, key, value):
        c.execute("""INSERT INTO kv VALUES (?,?,?,?)
                     ON CONFLICT(section,id) DO UPDATE SET data=excluded.data, updated=excluded.updated""",
                  (section, key, dump(value), now()))

    def put(self, section, key, value):
        with self.transaction() as c:
            self.put_in(c, section, key, value)

    def remove(self, section, key):
        with self.transaction() as c:
            c.execute("DELETE FROM kv WHERE section=? AND id=?", (section, key))

    def replace_catalog(self, assets, physical, events, supporting, report, map_data):
        with self.transaction() as c:
            c.execute("DELETE FROM assets")
            c.execute("DELETE FROM events")
            c.execute("DELETE FROM supporting")
            c.executemany("INSERT INTO assets VALUES(?,?,?,?,?,?)", (
                (key, a["kind"], a["ref"], a["category"], n, dump(a)) for n, (key,a) in enumerate(assets.items())
            ))
            self.put_files(c, physical)
            c.executemany("INSERT INTO events VALUES(?,?,?,?,?,?,?)", (
                (e["key"], e["scene"], e["faction"], e["mode"], e["region"], e["name_en"], dump(e))
                for e in events
            ))
            c.executemany("INSERT OR IGNORE INTO event_links VALUES(?,?)", (
                (key, e) for key, a in assets.items() for e in a.get("events", [])
            ))
            c.executemany("INSERT INTO supporting VALUES(?,?,?)", (
                (group, key, dump(record)) for group, records in supporting.items() for key, record in records.items()
            ))
            self.put_in(c, "system", "scan", report)
            self.put_in(c, "system", "roads", map_data)

    @staticmethod
    def put_files(c, physical):
        c.executemany("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?,?,?,?)", (
            (f["rel"], f["key"], f["variant"], f["size"], str(f["mtime"]), str(f["identity"]),
             f["sha256"], f["baseline"], dump(f["info"]), f["error"]) for f in physical
        ))

    @staticmethod
    def expand(f):
        data = dict(f)
        data["info"] = json.loads(f["info"])
        return data

    def file(self, key, variant):
        rows = self.rows("SELECT * FROM files WHERE key=? AND variant=?", (key,variant))
        require(len(rows)==1, "请选择已收录的素材和版本")
        return self.expand(rows[0])

    def physical(self):
        return {r["rel"]:self.expand(r) for r in self.rows("SELECT * FROM files")}

    def assets(self):
        return {r["key"]:json.loads(r["info"]) for r in self.rows("SELECT * FROM assets ORDER BY sort_key")}

    def events(self):
        return [json.loads(r["info"]) for r in self.rows("SELECT info FROM events ORDER BY rowid")]

    def support(self, group):
        return {r["id"]:json.loads(r["info"]) for r in self.rows("SELECT id,info FROM supporting WHERE group_name=?", (group,))}

