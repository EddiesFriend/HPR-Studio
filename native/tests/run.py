"""Rebuild and test the host in tmp/native. Never visits the game, user profile or desktop."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent
ROOT = NATIVE.parent
EVIDENCE = ROOT / "evidence" / "native" / "v111"
COMPILER = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"


def hidden(argv: list, **kw) -> sp.Popen:
    config = sp.STARTUPINFO()
    config.dwFlags |= sp.STARTF_USESHOWWINDOW
    config.wShowWindow = sp.SW_HIDE
    return sp.Popen([str(a) for a in argv], startupinfo=config, creationflags=sp.CREATE_NO_WINDOW, **kw)


def run(*args, **kw) -> str:
    p = hidden(list(args), stdout=sp.PIPE, stderr=sp.STDOUT, **kw)
    stdout = p.communicate()[0].decode("utf-8", "replace").strip()
    if p.returncode:
        raise RuntimeError(f"Process failed: {p.returncode}\n{stdout}")
    return stdout


def compile_tool(target: Path, *sources: str):
    target.parent.mkdir(exist_ok=True)
    run(COMPILER, "/nologo", "/noconfig", "/codepage:65001", "/utf8output", "/langversion:5",
        "/target:exe", "/platform:x64", "/reference:System.dll", "/reference:System.Core.dll",
        "/reference:System.Drawing.dll", "/reference:System.Windows.Forms.dll",
        "/win32manifest:" + str(NATIVE / "app.manifest"), "/out:" + str(target),
        *(NATIVE / src for src in sources))


def read_json(path):
    return json.loads(path.read_text("utf-8"))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def matrix() -> list[dict]:
    steps = [
        {"wait": "window.events?.some(e=> e.action==='state' && e.dpi===96)"},
        {"js": """
          if (!CSS.supports('app-region','drag')) throw Error('missing CSS drag');
          const inside = await fetch('./nested');
          const outside = await fetch('/untrusted');
          if (!inside.ok || outside.status!==403) throw Error('wrong policy '+outside.status);
          const w = window.chrome.webview;
          for(const action of ['save','pick','folder','drop']) w.postMessage({action,id:action+'-test'});
          window.open('/untrusted-new-window');
          location.href='/outside';
          return {allowed:inside.status, blocked:outside.status};
        """},
        {"wait": "events.some(e=>e.action==='drop')",
         "js": """
           if (events.filter(e=>e.cancelled).length !== 3) throw Error('headless picker');
           if (!events.find(e=>e.id==='drop-test')?.error) throw Error('invalid drop path');
           return {title:document.title,cancelled:3};
         """},
    ]
    steps.extend(
        {"width":w, "height":h, "scale":s, "shot":f"probe-{w}-{s}",
         "js": f"return events.filter(e=>e.action==='state').at(-1).dpi;"}
        for w, h in [(1280, 720), (1920,1080), (2560,1440)] for s in (100,125,150))
    steps.extend([{"splash":status, "shot":"splash-" + status, "width":1280, "height":720, "scale":100}
                  for status in ["loading","error","closing"]])
    return steps


class Probe:
    def __init__(self):
        base = ROOT / "tmp" / "native"
        base.mkdir(exist_ok=True, parents=True)
        EVIDENCE.mkdir(exist_ok=True, parents=True)
        self.folder = Path(tempfile.mkdtemp(prefix="test ", dir=base))
        self.app = self.folder / "app"
        self.dev = self.app / "HPR Studio Dev.exe"
        self.release = self.app / "HPR Studio.exe"
        self.results = {"scope":"Hidden test form and independent loopback fixture. No HPR game, UI or backup.",
                        "started":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),"cases":[]}
        print(self.folder, flush=True)

    def setup(self):
        for options in [[], ["-Dev"]]:
            run(shutil.which("pwsh") or "powershell.exe", "-NoProfile", "-File", NATIVE / "build.ps1",
                "-OutDir", self.app, *options)
        run(sys.executable, "-m", "venv", "--without-pip", self.app / "runtime-env")
        (self.app / "hpr").mkdir(exist_ok=True)
        (self.app / "hpr" / "__init__.py").touch()
        shutil.copyfile(HERE / "probe.py", self.app / "hpr" / "server.py")
        contract = self.folder / "contracts.exe"
        compile_tool(contract, "tests/Contracts.cs", "Language.cs", "Engine.cs", "Welcome.cs", "StudioWindow.cs", "ExportLocator.cs")
        self.results["contract_assertions"] = int(run(contract))
        binary = self.release.read_bytes()
        for key in [b"CallDevToolsProtocolMethodAsync", b"CapturePreviewAsync", b"ExecuteScriptWithResultAsync", b"AddScriptToExecuteOnDocumentCreatedAsync",
                    "--audit".encode("utf-16-le"), b"__auditError"]:
            assert key not in binary, key
        p = hidden([self.release, "--audit", self.folder / "missing.json"])
        assert p.wait(timeout=15)==64
        self.results["release_rejects_debug"] = True

    def test(self, case: str, steps=None, *, expect=0, duplicate=False) -> dict:
        print("Testing",case,flush=True)
        (self.app / "case.txt").write_text(case, encoding="utf-8")
        script = self.folder / (case + ".json")
        data = {"output":case, "width":1280,"height":720,"scale":100, "timeout":9000,
                "steps":steps or [{"js":"return document.title;"}]}
        write_json(script,data)
        start = time.monotonic()
        cmd = [self.dev, "--audit", script]
        p = hidden(cmd, cwd=self.folder)
        if duplicate:
            while not (self.app / "ready.json").exists() and time.monotonic() < start + 5:
                time.sleep(.025)
            q = hidden(cmd, cwd=self.folder)
            assert q.wait(timeout=10)==73
            self.results["second_instance_rejected"] = True
        code = p.wait(timeout=150)
        elapsed = round((time.monotonic() - start) * 1000)
        result = read_json(self.folder / case / "report.json")
        assert code == expect and result["ok"] == (expect==0), (case, code, result)
        record = dict(name=case, expected_exit=expect, actual_exit=code, millis=elapsed)
        if case not in ("early-exit", "packaged"):
            ready = read_json(self.app / "ready.json")
            closed = read_json(self.app / "closed.json")
            assert ready["pid"] == closed["pid"] and ready["mode"] == closed["mode"] == case
            assert "outside" not in closed["requests"]
            record.update(eof_drained=True, local_requests=len(closed["requests"]))
        self.results["cases"].append(record)
        return result

    def exercise(self, long: bool):
        report = self.test("noise", matrix(), duplicate=True)
        self.results["runtime"] = report["version"]
        self.results["network"] = report["steps"][1]["value"]
        self.results["matrix"] = []
        for step in report["steps"]:
            if not step["shot"]: continue
            shot = self.folder / "noise" / (step["shot"]+".png")
            w, h = struct.unpack(">II", shot.read_bytes()[16:24])
            assert w == step["png"]["width"] and h == step["png"]["height"]
            if step["splash"]:
                shutil.copyfile(shot, EVIDENCE / shot.name)
                continue
            assert step["scale"] == step["actual"]["dpr"] * 100
            assert step["value"] == round(step["scale"] * 96 / 100)
            self.results["matrix"].append({k:step[k] for k in ["width","height","scale","actual","png"]})
        assert len(self.results["matrix"]) == 9
        bad = self.test("bad", expect=1)["failure"]
        assert "有效的本地地址" in bad or "Invalid local service address" in bad
        early = self.test("early-exit", expect=1)["failure"]
        assert "就绪前退出" in early or "exited before startup" in early
        assert "HTTP 500" in self.test("http-error", expect=1)["failure"]
        self.test("stderr", expect=1)
        assert 's'*37 not in (self.app / "workspace" / "logs" / "native.log").read_text("utf-8")
        js = """console.error('one'); Promise.reject(Error('two')); setTimeout(()=>{throw Error('three')},15)"""
        errors = self.test("script-error", [{"js":js, "delay":350}], expect=1)["errors"]
        assert all(any(key in e for e in errors) for key in ("one","two","three"))
        self.results["page_errors_detected"] = len(errors)
        assert "rejected" in self.test("promise", [{"js":"throw Error('rejected')"}], expect=1)["failure"]
        assert "TimeoutException" in self.test("wait", [{"wait":"false","timeout":200}], expect=1)["failure"]
        if long:
            timeout = self.test("timeout", expect=1)["failure"]
            assert "120 秒" in timeout or "120 seconds" in timeout
            assert self.results["cases"][-1]["millis"] >= 120000
        compile_tool(self.app / "engine" / "HprEngine.exe", "tests/PackagedProbe.cs")
        assert self.test("packaged")["steps"][0]["value"] == "Packaged probe"
        assert (self.app / "packaged-eof.txt").read_text("ascii") == "drained"
        self.results["packaged_eof_drained"] = True
        self.results["passed"] = True
        self.results["finished"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        write_json(EVIDENCE / ("checks.json" if long else "quick.json"), self.results)


if __name__ == "__main__":
    if not __debug__: raise RuntimeError("This test suite requires assertions.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--long", action="store_true", help="Also perform the real 120-second startup timeout.")
    args = parser.parse_args()
    check = Probe()
    check.setup()
    check.exercise(args.long)
    print("OK", flush=True)
