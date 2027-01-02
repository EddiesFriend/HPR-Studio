"""Read-only advisory for paired PC assets under update/. No load order is inferred."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat

from .vault import DASHBOARD_KEYS, PLATE_KEYS


# Event metadata used by event_check, plus the two event-selection screens.
_EVENT = frozenset("""
    GAMELOGIC/CHALLENGEINSTANCES.BNDL GAMELOGIC/CHALLENGEDEFINITIONS.BNDL
    GAMELOGIC/GAMEPLAY.BNDL GAMELOGIC/ROADDATA.BNDL TRIGGERS.BNDL
    UI/ROADMAP.BNDL UI/LANGUAGE/0001.BNDL UI/LANGUAGE/0012.BNDL
    UI/LAYOUTS/1244670.BNDL UI/LAYOUTS/1254268.BNDL
    UI/SCREENS/EVENT_MAP.BNDL UI/SCREENS/EVENT_SELECT.BNDL
""".split())
# Sources of the visual references. Two of these also carry event metadata.
_LAYOUTS = frozenset(f"UI/LAYOUTS/{layout}.BNDL" for layout in (
    590970, 649238, 745170, 1102047, 1102083, 1244670, 1254268, 1268374))
# Only screens whose background references are recorded in the video index.
_SCREENS = frozenset("UI/SCREENS/" + name + ".BNDL" for name in """
    AL_RECOMMENDS CROSSPLAY_PROMPT DRIVER_DETAILS EVENT_MAP EVENT_SELECT
    EXTRAS EXTRAS_EQUIPCOPS EXTRAS_EQUIPMENT EXTRAS_SHOWCASE EXTRAS_TIER
    EXTRAS_TIERCOPS EXTRAS_TRAINING FRIENDS INVITE_FRIENDS LOBBY MAIN_MENU
    NFSW_SCREEN ONLINE ONLINE_PASS OPT_ACCESS OPT_ACCESS_IG OPT_ACCT
    OPT_ADVGRAPHICS OPT_AUDIO OPT_CONT OPT_GAMEPLAY OPT_GAMEPLAY_IG OPT_GRAPHICS
    OPT_PRIVACY OPT_PROFPIC SETTINGS THANKYOU WALL
""".split())
_RESOURCE = re.compile(
    r"DECALLIBRARY/(?:TEX_[0-9]+_[0-9]+_DL|(?:CAT|ICO)_[A-Z0-9_]+)\.BIN"
    r"|UI/LOADING/[0-9]+\.BNDL|UI/MOVIES(?:_4K)?/[0-9]+\.BIK|UI/MOVIES/[0-9]+\.SPS"
)
_BRANCHES = {"DECALLIBRARY", "VEHICLES", "GAMELOGIC", "UI", "UI/LANGUAGE", "UI/LAYOUTS",
             "UI/LOADING", "UI/MOVIES", "UI/MOVIES_4K", "UI/SCREENS", "UI/GROUPS"}


def _physical(path: Path, directory: bool) -> None:
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if directory else (
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    if not valid or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("Not a physical game path")


def inspect(root: Path) -> dict:
    """Report uppercase relative paths with both files present. Never read payloads.

    An incomplete scan is distinct from finding no pairs. These observations
    are for UI warnings only and grant no permission to read or write a file.
    """
    root = Path(root).absolute()
    pairs: list[str] = []
    uncertain = False

    def members(folder: Path, prefix: str) -> dict[str, Path]:
        nonlocal uncertain
        found = {}
        try:
            _physical(folder, True)
            with os.scandir(folder) as children:
                for child in children:
                    if not child.name.isascii():
                        continue
                    name = child.name.upper()
                    rel = prefix + name
                    if not (rel in _BRANCHES or rel in _EVENT or rel in _LAYOUTS or rel in _SCREENS
                            or rel in PLATE_KEYS or rel == "UI/UICONFIG.BNDL" or rel in DASHBOARD_KEYS or _RESOURCE.fullmatch(rel) or (folder == root and name == "UPDATE")):
                        continue
                    if name in found:
                        # A case-sensitive volume can have two names for one Windows key.
                        uncertain = True
                        found[name] = None
                    else:
                        found[name] = folder / child.name
        except OSError:
            uncertain = True
        return {name: path for name, path in found.items() if path is not None}

    def walk(update: Path, base: dict[str, Path], prefix: str) -> None:
        nonlocal uncertain
        for name, candidate in members(update, prefix).items():
            rel = prefix + name
            try:
                if rel in _BRANCHES:
                    _physical(candidate, True)
                    if name in base:
                        walk(candidate, members(base[name], rel + "/"), rel + "/")
                elif name in base:
                    _physical(candidate, False)
                    _physical(base[name], False)
                    pairs.append(rel)
            except OSError:
                uncertain = True

    try:
        # Checking each parent first avoids crossing a junction above the game.
        for parent in reversed(root.parents):
            _physical(parent, True)
        base = members(root, "")
        if "UPDATE" in base:
            walk(base["UPDATE"], base, "")
    except OSError:
        uncertain = True

    pairs.sort()
    warnings = []
    if pairs:
        example = "、".join(pairs[:2]) + (" 等" if len(pairs) > 2 else "")
        warnings.append(f"update 下有 {len(pairs)} 个与基础目录同名的文件（{example}）。游戏读取顺序未核实。")
    layouts = bool(_LAYOUTS.intersection(pairs))
    if layouts:
        warnings.append("检测到同名加载布局，预览中的遮挡区域以接管时的布局为参考。")
    if uncertain:
        warnings.append("部分路径存在链接、重名或无法读取，未能完整核对 update 目录。")
    return dict(warnings=warnings, files=pairs, event_map=bool(_EVENT.intersection(pairs)),
                layouts=layouts, uncertain=uncertain)
