"""Import a group of local files. Guesses are shown to the user, never applied here."""
from concurrent.futures import CancelledError
from pathlib import Path
import re

from .media import INPUTS
from .tasks import explain
from .vault import require

PREFIX = {"decal":"d", "loading":"l", "video":"v"}
# A labelling convention, not a game resource ID range. Conflicting filename
# evidence stays unanswered. The library's real index supplies the allowed keys.
SUFFIX = re.compile(r"^([^_. -]+)(?:[ _.-]+(.*))?$")
LAYER = re.compile(r"(?:^|[ _.-])(?:D|M|I|CAT|RAW|ALPHA|MASK)$", re.I)
EDITION = re.compile(r"(?:^|[ _.-])(4K|STD|STANDARD|普通)$", re.I)


def identify(name, kind, names, keys):
    """Recognize a resource's complete file stem or a leading local ID."""
    stem = Path(name).stem.casefold().strip()
    if kind != "video" and LAYER.search(stem):
        return "", ""
    if stem in names:
        return names[stem], ""
    edition = ""
    if kind == "video":
        m = EDITION.search(stem)
        if m:
            edition = "4k" if m[1] == "4k" else "std"
            stem = stem[:m.start()].rstrip()
    match = SUFFIX.fullmatch(stem)
    if not match:
        return "", edition
    prefix = PREFIX[kind]
    ref = match[1].removeprefix(prefix)
    key = prefix + ref
    if not ref.isascii() or not ref.isdigit() or key not in keys:
        return "", edition
    ids = re.findall(r"[0-9]+", match[2] or "")
    if any(prefix + other in keys and other != ref for other in ids):
        return "", edition
    return key, edition


class _Progress:
    def __init__(self, parent, index, count):
        self.check = parent.check
        self.cancelled = parent.cancelled
        self.update = parent.portion(index / count, (index+1) / count, f"{index+1} / {count} · ")


def inspect(install, media, data, task):
    kind, paths = data.get("kind"), data.get("paths")
    require(isinstance(kind, str) and kind in PREFIX, "请选择贴图、加载图或背景视频")
    require(isinstance(paths, list) and 0 < len(paths) <= 128
            and all(isinstance(path, str) and 0 < len(path) <= 32000 for path in paths),
            "一次请选择 1 至 128 份本地素材")
    names, keys = {}, set()
    for f in install.db.physical().values():
        if not f["key"].startswith(PREFIX[kind]):
            continue
        keys.add(f["key"])
        names[Path(f["rel"]).stem.casefold()] = f["key"]
    results = []
    for n, path in enumerate(paths):
        task.check()
        item = Path(path)
        source_kind = "picture" if kind != "video" and item.suffix.lower() in INPUTS["picture"] else kind
        try:
            part = _Progress(task, n, len(paths))
            source = media.accept(path, source_kind, part)
            key, variant = identify(source["name"], kind, names, keys)
            results.append({"source":source, "key":key, "variant":variant, "name":source["name"]})
        except (CancelledError, InterruptedError):
            raise
        except Exception as exc:
            task.check()
            results.append({"name":item.name, "error":explain(exc), "key":"", "variant":""})
    task.check()
    return results

