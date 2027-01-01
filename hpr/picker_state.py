"""Per-owner picker status. One shared page is not one logical edit."""
from __future__ import annotations

import hashlib
from collections import defaultdict
from . import catalog, category_icon
from .vault import Conflict, require


def attach(install, assets, files, cache):
    """Group 906 owners by CAT. Only read a page once per distinct content hash.

    This describes the indexed snapshot. Changes re-resolves the actual page
    and owner before any write. UI metadata is never trusted at commit time.
    """
    owners=defaultdict(list)
    for asset in assets.values():
        if asset["kind"]!="decal":
            continue
        name=asset.get("meta",{}).get("cat_file")
        item=asset["files"].get("file")
        icon=item and item["info"].get("resource_ids",{}).get("I")
        if name and type(icon) is int:
            owners["DECALLIBRARY/"+name].append((item,icon))

    keep=set()
    for rel,linked in owners.items():
        page=files.get(rel)
        def hashes(source,sha,ids):
            token=(rel,sha,tuple(ids))
            keep.add(token)
            if token not in cache:
                data=source().read_bytes()
                require(hashlib.sha256(data).hexdigest()==sha,"分类页已改变，请重新扫描")
                cache[token]=category_icon.slot_hashes(data,ids)
            return cache[token]

        try:
            require(page and not page["error"] and page["info"].get("kind")=="CAT","分类页不可用")
            ids=page["info"]["resource_ids"]
            current=hashes(lambda:catalog.mapped_path(install.game,rel),page["sha256"],ids)
            old=None
            if install.base and page["baseline"]:
                old=hashes(lambda:install.base.verified_file(rel),page["baseline"],ids)
            for target,icon in linked:
                target["categoryFingerprint"]=current.get(icon)
                target["categoryModified"]=bool(old and current.get(icon)!=old.get(icon))
                if icon not in current:
                    target["categoryIssue"]="选择页图标编号与图案不匹配"
        except (OSError,ValueError,RuntimeError,KeyError,TypeError,Conflict) as exc:
            for target,_ in linked:
                target["categoryIssue"]=str(exc) or "分类页读取失败"
    for token in set(cache)-keep:
        cache.pop(token,None)

