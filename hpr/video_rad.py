"""Local RAD Video Tools adapter. Only validated 64-bit command line tools.

The 2026.12 tools added MP4 export and long-form arguments. Older RAD versions
(e.g. a 2024.05 installation) do not implement this interface. No SDK, game
DLL, memory access, simulated input, file associations or installation.
"""
from __future__ import annotations

import ctypes
from contextlib import contextmanager
from ctypes import wintypes
from concurrent.futures import CancelledError
from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Callable


Progress = Callable[[float, str], None]
Cancel = Callable[[], bool]
RAD_URL = "https://www.radgametools.com/bnkdown.htm"
VERIFIED_RAD = "4ff8d776859e0a48d7f0978a96cfabf4e8171d049b7fbe986dc0d8b785efb628"
PACKAGE_URL = "https://www.radgametools.com/down/Bink/RADTools.exe"
# Pinned to the official Epic Games Inc. signed 2026.12 build tested locally.
PACKAGE_SHA256 = "30631e5cbd0e1bb4fb1193bd830de397bba3e2e9f1ca21ec963ae46f5013b6aa"
PACKAGE_SIZE = 1_320_664
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]


class VideoError(ValueError):
    """Actionable validation, conversion or local tool failure."""


class VideoCancelled(CancelledError):
    """The caller explicitly cancelled an operation before it was committed."""


def checkpoint(cancelled: Cancel | None):
    if cancelled is not None and cancelled():
        raise VideoCancelled("视频任务已取消")


def report(progress: Progress | None, value: float, message: str):
    if progress is not None:
        progress(min(1.0, max(0.0, value)), message)


def span(progress: Progress | None, low: float, high: float):
    if progress is None:
        return None
    return lambda fraction, text: report(progress, low + fraction*(high-low), text)


@lru_cache(maxsize=8)
def _is_tool(path: Path, mtime_ns: int, size: int, ctime_ns: int) -> bool:
    """Approve the tested official build, or a newer Epic-signed equivalent."""
    if size > 64 * 1024 * 1024 or size < 100_000:
        return False
    with path.open("rb") as source:
        binary = source.read()
    if sha256(binary).hexdigest() == VERIFIED_RAD:
        return True
    # Check the tool's own bundled command help before trying alternate builds.
    if not all(arg in binary for arg in (b"/AutoClose", b"/Bink1Old", b"/Include(", b"/NoAudio")):
        return False
    if os.name != "nt":
        return False
    # No user-supplied path interpolation into executable source or shell.
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = (
        "$s=Get-AuthenticodeSignature -LiteralPath $env:HPR_RAD_EXE; "
        "if ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -match '^CN=Epic Games Inc\\.,') {exit 0}; exit 1"
    )
    try:
        result = subprocess.run(
            [str(ps), "-NoProfile", "-NonInteractive", "-Command", command],
            env={**os.environ, "HPR_RAD_EXE": str(path), "PSModulePath": str(ps.parent/"Modules")},
            timeout=12,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def find_rad(rad: str | Path | None = None) -> Path | None:
    """Return an approved tool path. Never run an exe found via the CWD or PATH."""
    if rad:
        choices = [Path(rad)]
    else:
        choices = [
            APP_DIR / "tools/rad", APP_DIR.parent / "tools/rad",
            Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "RADVideo",
            Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "RADVideo",
        ]
    for item in choices:
        try:
            p = (item / "radvideo64.exe" if item.is_dir() else item).resolve(strict=True)
            if not p.is_file() or p.name.lower() != "radvideo64.exe":
                continue
            st = p.stat()
            if _is_tool(p, st.st_mtime_ns, st.st_size, st.st_ctime_ns):
                return p
        except (OSError, RuntimeError):
            continue
    return None


def require_rad(rad: str | Path | None) -> Path:
    tool = find_rad(rad)
    if tool is None:
        raise VideoError("请在设置中选择官方 RAD Video Tools 2026.12 或更新版的 radvideo64.exe。旧版不支持所需参数。")
    return tool


@contextmanager
def _official_download():
    """One synchronous HTTPS stream using Windows trust and system proxy settings.

    Use only the fixed RAD download URL. Do not send cookies or credentials,
    follow redirects, relax certificate checks or save the installer to cache.
    """
    api = ctypes.WinDLL("wininet.dll", use_last_error=True, winmode=0x800)  # system32
    handle, string, number, pointer = wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p

    def bind(name, result, *args):
        fn = getattr(api, name)
        fn.restype, fn.argtypes = result, args
        return fn

    def checked(value):
        if not value:
            raise ctypes.WinError(ctypes.get_last_error())
        return value

    start = bind("InternetOpenW", handle, string, number, string, string, number)
    option = bind("InternetSetOptionW", wintypes.BOOL, handle, number, pointer, number)
    open_url = bind("InternetOpenUrlW", handle, handle, string, string, number, number, ctypes.c_size_t)
    query = bind("HttpQueryInfoW", wintypes.BOOL, handle, number, pointer, pointer, pointer)
    read = bind("InternetReadFile", wintypes.BOOL, handle, pointer, number, pointer)
    close = bind("InternetCloseHandle", wintypes.BOOL, handle)
    session = checked(start("HPR Studio", 0, None, None, 0))  # PRECONFIG
    try:
        timeout = number(15000)
        for opt in (2, 5, 6):  # connect, send, receive
            checked(option(session, opt, ctypes.byref(timeout), ctypes.sizeof(timeout)))
        # RELOAD, NO_CACHE_WRITE, SECURE, NO_AUTO_REDIRECT, NO_COOKIES, NO_AUTH, NO_UI
        flags = 0x80000000 | 0x04000000 | 0x00800000 | 0x00200000 | 0x80000 | 0x40000 | 0x200
        response = checked(open_url(session, PACKAGE_URL, None, 0, flags, 0))
        try:
            status, size = number(), number(ctypes.sizeof(number))
            checked(query(response, 0x20000000 | 19, ctypes.byref(status), ctypes.byref(size), None))
            if status.value != 200:
                raise OSError(f"RAD HTTP {status.value}")

            def receive(n):
                buf, used = ctypes.create_string_buffer(n), number()
                checked(read(response, buf, n, ctypes.byref(used)))
                return buf.raw[:used.value]

            yield receive
        finally:
            close(response)
    finally:
        close(session)


def verified_rad_bytes(
    package: str | Path | None, progress: Progress | None, cancelled: Cancel | None,
) -> bytes:
    """Return the exact signed executable from the known official archive.

    The caller explicitly opts into download. No installer execution, shell
    extraction, global changes or redistribution. Never unpack an unknown build.
    """
    import lzma
    import struct

    checkpoint(cancelled)
    action = "读取本地 RAD 安装包" if package is not None else "从 RAD 官网下载视频工具"
    report(progress, 0, action)
    data = bytearray()
    try:
        stream = Path(package).open("rb") if package is not None else _official_download()
        with stream as source:
            receive = source.read if package is not None else source
            while len(data) <= PACKAGE_SIZE:
                checkpoint(cancelled)
                chunk = receive(min(64*1024, PACKAGE_SIZE+1-len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                report(progress, .8*min(len(data)/PACKAGE_SIZE, 1), action)
    except OSError as exc:
        raise VideoError("无法获取 RAD 视频工具。请检查连接或在设置中选择本机的 radvideo64.exe。") from exc
    if len(data) != PACKAGE_SIZE or sha256(data).hexdigest() != PACKAGE_SHA256:
        raise VideoError("RAD 安装包与已验证的版本不同。请从官网获取工具，在设置中选择 radvideo64.exe。")
    checkpoint(cancelled)
    report(progress, .85, "核对官方程序与文件摘要")
    # This exact NSIS archive consists of one raw LZMA stream containing
    # length-prefixed records. Only the record with the tested digest is used.
    start = data.index(bytes.fromhex("ef be ad de") + b"NullsoftInst") - 4
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[
        dict(id=lzma.FILTER_LZMA1, dict_size=8*1024**2, lc=3, lp=0, pb=2)
    ])
    records = decoder.decompress(data[start+28+5:], max_length=8*1024**2)
    cursor = 0
    while decoder.eof and cursor+4 <= len(records):
        checkpoint(cancelled)
        length = struct.unpack_from("<I", records, cursor)[0]
        cursor += 4
        if cursor+length > len(records):
            break
        record = records[cursor:cursor+length]
        if sha256(record).hexdigest() == VERIFIED_RAD:
            return record
        cursor += length
    raise VideoError("未能从已验证的安装包中提取 RAD 视频工具")


def _rad_status(pid: int) -> tuple[int | None, str]:
    """Sample only the title of our own RAD child windows, never the foreground window."""
    user = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    pct, error = None, ""

    @callback_type
    def read_hwnd(hwnd, _):
        nonlocal pct, error
        process_id = wintypes.DWORD()
        user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(process_id))
        if process_id.value != pid:
            return True
        kind = ctypes.create_unicode_buffer(128)
        title = ctypes.create_unicode_buffer(512)
        user.GetClassNameW(wintypes.HWND(hwnd), kind, len(kind))
        if kind.value in ("RADClass", "#32770"):
            user.GetWindowTextW(wintypes.HWND(hwnd), title, len(title))
            match = re.match(r"\s*(\d{1,3})%", title.value)
            if match:
                pct = min(100, int(match[1]))
            elif kind.value == "#32770" or "error" in title.value.lower():
                error = title.value or "RAD Video Tools"
        return True

    user.EnumWindows(read_hwnd, 0)
    return pct, error


def run_rad(
    tool: Path,
    command: str,
    source: str | Path,
    output_name: str,
    switches: list[str],
    *,
    job: Path,
    progress: Progress | None,
    cancelled: Cancel | None,
    timeout: float,
) -> Path:
    """Run one conversion under a dedicated scratch directory, never the game."""
    checkpoint(cancelled)
    if command not in ("binkc", "binkconv") or Path(output_name).name != output_name:
        raise VideoError("无效的视频转换任务")
    target = job / output_name
    if target.exists():
        raise VideoError("转换工作目录中已存在同名文件")
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    call = [str(tool), command, str(source), output_name, *switches, "/AutoClose"]
    label = "编码 Bink 1" if command == "binkc" else "读取 Bink 视频"
    report(progress, 0, label)
    env = {**os.environ, "TEMP": str(job), "TMP": str(job)}
    start = time.monotonic()
    with subprocess.Popen(
        call, cwd=str(job), env=env, startupinfo=info,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) as task:
        try:
            last = -1
            while task.poll() is None:
                checkpoint(cancelled)
                if time.monotonic() - start > timeout:
                    raise VideoError("RAD 转换超时。请检查输入编码、磁盘空间和工具版本。")
                pct, dialog = _rad_status(task.pid)
                if dialog:
                    raise VideoError(f"RAD 拒绝处理此素材（{dialog}）。请检查格式、分辨率和磁盘空间。")
                if pct is not None and pct > last:
                    report(progress, pct / 100, f"{label}  {pct}%")
                    last = pct
                try:
                    task.wait(timeout=0.12)
                except subprocess.TimeoutExpired:
                    pass
            if task.returncode or not target.is_file() or target.stat().st_size == 0:
                raise VideoError(f"RAD 未生成有效文件（退出码 {task.returncode}），请检查源视频和工具版本。")
        finally:
            if task.poll() is None:
                task.terminate()
                task.wait(timeout=10)
    checkpoint(cancelled)
    report(progress, 1, label)
    return target
