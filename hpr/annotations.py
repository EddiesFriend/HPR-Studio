"""Independent personal annotations.

In a sparse/1 document, an absent field leaves the recipient's value alone.
Present fields replace that field, including lists. An empty events list is an
explicit empty personal mapping. A null events value returns to file links.
The inventory describes game references and is never imported as evidence.
"""
from __future__ import annotations

import json
import uuid

from .snapshot import now
from .store import Database
from .vault import require

NOTE_MODE = "sparse/1"


def string(value, count):
    if not isinstance(value, str) or len(value.strip()) > count or "\0" in value:
        raise ValueError(f"请输入 {count} 字以内的文本")
    return value.strip()


def text_list(value, count, length):
    if not isinstance(value,list) or len(value) > count:
        raise ValueError("列表内容无效或条目过多")
    return list(dict.fromkeys(s for v in value if (s := string(v, length))))


def normalize(value, kind, events):
    if not isinstance(value, dict):
        raise ValueError("标注格式错误")
    out = {}
    for field, limit in (("name",80),("name_en",120),("note",1200)):
        if field in value:
            out[field]=string(value[field],limit)
    for field in ("favorite","confirmed"):
        if field in value:
            if type(value[field]) is not bool:
                raise ValueError("确认与收藏字段应为布尔值")
            out[field]=value[field]
    for field in ("tags","scenes"):
        if field in value:
            out[field]=text_list(value[field],64,64)
    if "events" in value and value["events"] is not None:
        refs=text_list(value["events"],2500,80)
        if kind!="loading" or any(key not in events for key in refs):
            raise ValueError("映射含未收录的赛事或资源类型不符")
        out["events"]=refs
    return out


def _sparse(note, defaults, *, legacy=False):
    """Keep deliberate empty associations, but not untouched form fields."""
    out={k:v for k,v in note.items() if v and k not in ("events", "scenes")}
    if note.get("events") is not None:
        out["events"]=note["events"]
    scenes=note.get("scenes")
    if scenes is not None and scenes!=defaults and (scenes or not legacy):
        out["scenes"]=scenes
    return out


def _save(db,c,key,note):
    if note:
        db.put_in(c,"note",key,note)
    else:
        c.execute("DELETE FROM kv WHERE section='note' AND id=?", (key,))
    return note


def edit(db: Database, key, patch):
    require(isinstance(patch,dict), "标注格式错误")
    with db.transaction() as c:
        row=c.execute("SELECT kind,info FROM assets WHERE key=?", (key,)).fetchone()
        require(row, "资源已移出索引")
        old=db.get("note",key,{})
        events=({r[0] for r in c.execute("SELECT key FROM events")} if "events" in patch
                else set(old.get("events") or []))
        out=normalize({**old, **patch}, row[0], events)
        return _save(db,c,key,_sparse(out,json.loads(row[1]).get("scenes",[])))


def _version(asset,variant,rel):
    # A reference applies to a specific game entry or directory, never to
    # arbitrary user files that happen to occupy the same slot.
    obs=asset.get("observation") or {}
    status=asset["basis"]
    if status=="game" and asset["kind"]=="video" and variant not in obs.get("verifiedVariants",[]):
        status="unchecked"
    result=dict(path=rel,status=status,scope=None)
    if status=="game":
        result["scope"]=obs.get("scope")
        if not result["scope"] and asset.get("meta",{}).get("slot_confidence")=="placed":
            result["scope"]="placement"
        result["evidence"]=obs.get("evidence",asset.get("evidence",[]))
        if asset["kind"]=="loading":
            result["confirmedEvents"]=[e for e in obs.get("confirmedEvents",[]) if e in asset.get("events",[])]
    return result


def export_map(db):
    with db.lock:
        assets, entries = db.assets(), db.entries("note")
        events=db.events()
        versions={k:{} for k in assets}
        for key,variant,rel in db.rows("SELECT key,variant,rel FROM files ORDER BY key,variant"):
            versions[key][variant]=_version(assets[key],variant,rel)
    notes={k:n for k,value in entries.items()
           if (n:=_sparse(value,assets.get(k,{}).get("scenes",[])))}
    return dict(schema="hpr-studio.map/1", noteMode=NOTE_MODE, created=now(), notes=notes,
                inventory=[dict(key=k, ref=a["ref"], name=a["name"], name_en=a["name_en"],
                                category=a["category"], scenes=a["scenes"], status=a["basis"],
                                variants=versions[k],
                                effectiveEvents=notes.get(k,{}).get("events",a.get("events",[])))
                           for k, a in assets.items()],
                events=events)


def parse_map(db, data):
    require(isinstance(data,dict) and data.get("schema")=="hpr-studio.map/1", "请选择 HPR Studio 导出的映射文件")
    legacy="noteMode" not in data
    require(legacy or data["noteMode"]==NOTE_MODE, "无法识别标注合并方式，请检查导出版本")
    assets=db.assets()
    events={r[0] for r in db.rows("SELECT key FROM events")}
    notes=data.get("notes")
    require(isinstance(notes,dict) and len(notes)<=10000, "映射记录异常")
    values={}
    # Old forms serialized every blank field and the original scene list.
    # Do not let those defaults erase a different installation's annotations.
    inventory=data.get("inventory")
    defaults={a["key"]:a["scenes"] for a in inventory
              if isinstance(a,dict) and isinstance(a.get("key"),str) and isinstance(a.get("scenes"),list)
              } if legacy and isinstance(inventory,list) else {}
    for key, value in notes.items():
        require(key in assets, f"本机未找到资源 {str(key)[:26]}，未导入")
        patch=normalize(value,assets[key]["kind"],events)
        if legacy:
            patch=_sparse(patch,defaults.get(key,assets[key]["scenes"]),legacy=True)
        elif "events" in value and value["events"] is None:
            patch["events"]=None
        if patch:
            values[key]=patch
    return values


def import_map(db, data):
    with db.transaction() as c:
        values=parse_map(db,data)
        if values:
            db.put_in(c,"import_backup",uuid.uuid4().hex,
                      dict(when=now(), notes=db.entries("note")))
        for key, value in values.items():
            row=c.execute("SELECT info FROM assets WHERE key=?", (key,)).fetchone()
            merged={**db.get("note",key,{}),**value}
            _save(db,c,key,_sparse(merged,json.loads(row[0]).get("scenes",[])))
    return len(values)

