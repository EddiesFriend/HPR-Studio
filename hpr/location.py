"""Read-only placement checks shared by direct and packaged Studio startup."""
from pathlib import Path
import stat

from .snapshot import GAME_EXE


def _directory(path: Path, *, optional=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return
        raise
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
        raise ValueError("工作室及工作区需使用独立目录，请勿通过链接或重定向打开。")
    if ((path / GAME_EXE).is_file()
            or ((path / "manifest.json").is_file()
                and ((path / "verified.json").is_file() or (path / "game" / GAME_EXE).is_file()))):
        raise ValueError("请将完整的 HPR Studio 文件夹移到游戏安装目录和接管备份以外，再打开工作室。")


def application_root(root: Path) -> Path:
    """Reject misplaced portable builds before even creating a workspace."""
    app = Path(root).absolute()
    for folder in (*reversed(app.parents), app):
        _directory(folder)
    workspace = app / "workspace"
    for folder in (workspace, workspace / "webview2", workspace / "logs"):
        _directory(folder, optional=True)
    return app.resolve(strict=True)
