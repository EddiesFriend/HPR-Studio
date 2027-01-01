"""Build an independent dev/release pair in tmp/native-check and exercise only a local probe.

This harness never invokes hpr.server, the real Studio workspace, the game, or Explorer.
It compiles from a private source copy. Only the single-instance name changes in that copy.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

from run import COMPILER, HERE, NATIVE, ROOT, hidden, read_json, run, write_json

IMAGE = "tmp/ui-inputs/公路 图.jpg"
PNG = "tmp/ui-inputs/目录/样例.png"
MOVIE = "tmp/ui-inputs/intro.bik"
MAP = "workspace/exports/HPR-映射-20270101-042241-abcd.json"
PWSH = shutil.which("pwsh") or "powershell.exe"


def sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def local_copy(src: Path, dst: Path):
    if src.resolve(strict=True) != src or not src.is_relative_to(ROOT):
        raise ValueError("Source is outside the project")
    dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.resolve() != dst or not dst.is_relative_to(ROOT/"tmp"/"native-check") or dst.exists():
        raise ValueError("Unsafe fixture destination")
    shutil.copyfile(src,dst)


class Check:
    def __init__(self):
        home = ROOT/"tmp"/"native-check"
        if home.resolve()!=home:
            raise ValueError("Redirected test folder")
        home.mkdir(parents=True,exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix="check-",dir=home))
        self.src = self.root/"native"
        self.app = self.root/"app"
        self.dev = self.app/"HPR Studio Dev.exe"
        self.release = self.app/"HPR Studio.exe"
        self.out = self.root/"summary.json"
        self.results = dict(started=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            source={},cases=[],scope="Private Windows host and independent loopback probe")
        print(self.root,flush=True)
        # Restrict compiler and child-process temporary data to this run.
        os.environ.update(TEMP=str(self.root),TMP=str(self.root),TMPDIR=str(self.root),
                          PYTHONDONTWRITEBYTECODE="1", POWERSHELL_TELEMETRY_OPTOUT="1")

    def setup(self):
        for source in [*sorted(NATIVE.glob("*.cs")),NATIVE/"app.manifest",NATIVE/"build.ps1"]:
            self.results["source"][source.name] = sha(source)
            local_copy(source,self.src/source.name)
        entry=self.src/"Program.cs"
        raw=entry.read_text("utf-8")
        old="HPRStudio.Desktop.67d7ed1a"
        assert raw.count(old)==1
        entry.write_text(raw.replace(old,"HPRStudio.PrivateProbe."+uuid.uuid4().hex),encoding="utf-8")
        for flag in (["-Dev"], []):
            run(PWSH,"-NoProfile","-File",self.src/"build.ps1","-Sdk",ROOT/"tools"/"wv2",
                "-OutDir",self.app,*flag,cwd=self.root)
        release=self.release.read_bytes()
        for forbidden in (b"AuditPicker", b"CapturePreviewAsync", b"ExecuteScriptWithResultAsync",
                          b"AddScriptToExecuteOnDocumentCreatedAsync", "--audit".encode("utf-16le"),
                          "ui-inputs".encode("utf-16le"), str(self.root).encode("utf-16le")):
            assert forbidden not in release, forbidden
        assert b"AuditPicker" in self.dev.read_bytes()
        assert hidden([self.release,"--audit",self.root/"missing.json"],cwd=self.app).wait(timeout=15)==64
        self.results["release_no_audit"]=True
        engine=self.app/"engine"/"HprEngine.exe"
        engine.parent.mkdir()
        run(COMPILER,"/nologo","/noconfig","/utf8output","/langversion:5","/codepage:65001",
            "/target:exe","/platform:x64","/reference:System.dll","/reference:System.Core.dll",
            "/out:"+str(engine),HERE/"PackagedProbe.cs",cwd=self.root)
        local_copy(ROOT/"evidence/reference/roadsters.jpg",self.root/IMAGE)
        local_copy(ROOT/"evidence/native/splash-loading.png",self.root/PNG)
        local_copy(ROOT/"tmp/accepted-video/1254881-4k.bik",self.root/MOVIE)
        folder=self.root/IMAGE
        folder=folder.parent
        (folder/"dir.jpg").mkdir()
        for filename in ("not-real.jpg","invalid.png","invalid.mp4","raw.bndl","fake.json"):
            (folder/filename).write_bytes(b"an unrelated file"*10)
        (folder/"hard-a.jpg").write_bytes((self.root/IMAGE).read_bytes())
        (folder/"hardlink.jpg").hardlink_to(folder/"hard-a.jpg")
        local_copy(ROOT/"evidence/reference/roadsters.jpg",self.root/"redirect/file.jpg")
        run(PWSH,"-NoProfile","-Command",
            "New-Item -ItemType Junction -Path '.\\tmp\\ui-inputs\\Junction' "
            "-Target (Resolve-Path -LiteralPath '.\\redirect').Path -ErrorAction Stop",cwd=self.root)
        assert (folder/"Junction/file.jpg").is_file()
        export=self.app/MAP
        export.parent.mkdir(parents=True)
        # Mirror the empty export schema in a private workspace. No real DB is opened.
        payload=dict(schema="hpr-studio.map/1",created="2027-01-01T04:22:41+08:00",
                     notes={},inventory=[],events=[])
        write_json(export,payload)
        write_json(Path(str(export).replace("-abcd.","-eeee.")),{"schema":"unrelated"})
        Path(str(export).replace("-abcd.","-bbbb.")).write_text('{"schema":"hpr-studio.map/1",',encoding="utf-8")
        with Path(str(export).replace("-abcd.","-1111.")).open("xb") as file:
            file.truncate(32*1024*1024+1)
        contract=self.app/"PickContracts.exe"
        run(COMPILER,"/nologo","/noconfig","/utf8output","/langversion:5","/codepage:65001",
            "/target:exe","/platform:x64","/warnaserror+","/define:AUDIT",
            *("/reference:"+lib+".dll" for lib in ["System","System.Core","System.Drawing",
                                                    "System.Windows.Forms","System.Web.Extensions"]),
            "/out:"+str(contract),"/win32manifest:"+str(self.src/"app.manifest"),HERE/"PickContracts.cs",
            *(self.src/name for name in ["AuditPicker.cs","Language.cs","Engine.cs","StudioWindow.cs","Dialogs.cs","Welcome.cs"]),cwd=self.root)
        self.results["contracts"]=json.loads(run(contract,cwd=self.app))
        print("Contracts",self.results["contracts"],flush=True)
        write_json(self.out,self.results)

    def case(self,label,steps,*,expect=0,reason=None):
        plan=self.root/(label+".json")
        write_json(plan,dict(output=label,steps=steps,width=1280,height=720,scale=100,timeout=6000))
        process=hidden([self.dev,"--audit",plan],cwd=self.app)
        code=process.wait(timeout=45)
        report=self.root/label/"report.json"
        if not report.is_file():
            raise RuntimeError(f"Missing {report} ({code}); see {self.app/'workspace/logs/native.log'}")
        state=read_json(report)
        self.results["runtime"]=state["version"]
        self.results["cases"].append(dict(label=label,expected=expect,code=code,ok=state["ok"],
                                          step=state["index"],errors=state["errors"],report=sha(report)))
        print(label,code,state["index"],flush=True)
        write_json(self.out,self.results)
        if code!=expect or state["ok"]!=(code==0):
            raise RuntimeError(f"Unexpected result {label} {code}: {state['failure']} {state['errors']}")
        if reason and reason not in ((state["failure"] or "")+str(state["errors"])):
            raise RuntimeError(f"Missing diagnostic {reason} in {state['failure']}")
        return state

    def exercise(self):
        # A page message cannot request an arbitrary path by setting 'path'. Only
        # the pre-authorized one-shot picker response can contain a nonempty path.
        hooks="""window.events=[];
        chrome.webview.addEventListener('message',e=>events.push(e.data));
        window.ask=(id,action='pick',filter='',multiple=false)=>new Promise(r=>{
          function receive(e){if(e.data.id!==id)return;
            chrome.webview.removeEventListener('message',receive); r(e.data)}
          chrome.webview.addEventListener('message',receive);
          chrome.webview.postMessage({action,id,filter,multiple,path:'not-a-source.exe'});
        });
        window.frame=document.body.appendChild(document.createElement('figure'));
        frame.style='background:#121416;color:white;margin:0';frame.textContent='Preview';
        chrome.webview.postMessage({action:'state'});"""
        steps=[
            {"js":hooks},
            {"pick":IMAGE,"js":"return await ask('jpg','pick','图片|*.jpg;*.png')"},
            {"js":"return await ask('empty')"},
            {"pick":[str(self.root/PNG),MOVIE]},
            {"js":"return await ask('ignored','folder')"},
            {"js":"return await ask('ignored2','save')"},
            {"js":"return await ask('pair','pick','两项|*.png;*.bik',true)"},
            {"pick":MAP,"js":"return await ask('map','pick','映射|*.json')"},
        ]
        for n,dims in enumerate(self.results["contracts"]["sizes"]):
            steps.extend([
                {"width":dims["viewWidth"],"height":dims["viewHeight"],"scale":round(dims["dpi"]*100/96),
                 "shot":"minimum-"+str(n)},
                {"gesture":True,"js":"await frame.requestFullscreen()"},
                {"wait":"document.fullscreenElement===frame && events.filter(e=>e.action==='state').at(-1).fullscreen",
                 "shot":"fullscreen-"+str(n)},
                {"escape":True} if n==1 else {"js":"await document.exitFullscreen()"},
                {"wait":"!document.fullscreenElement && !events.filter(e=>e.action==='state').at(-1).fullscreen",
                 "shot":"restored-"+str(n)},
            ])
        result=self.case("selection",steps)
        checks=result["steps"]
        assert [r["consumedAt"] for r in result["picks"]]==[2,7,8]
        assert checks[1]["value"]["path"]==str(self.root/IMAGE)
        assert all(checks[i]["value"]["cancelled"] for i in (2,4,5))
        assert checks[6]["value"]["paths"]==[str(self.root/PNG),str(self.root/MOVIE)]
        assert checks[7]["value"]["path"]==str(self.app/MAP)
        for idx in (8,13,18):
            before,full,after=[checks[k] for k in (idx,idx+2,idx+4)]
            assert full["fullscreen"] and not before["fullscreen"] and not after["fullscreen"]
            for field in ("width","height","dpr"):
                assert before["actual"][field]==after["actual"][field]==full["actual"][field]
            assert before["png"]==full["png"]==after["png"]
        self.results["minimum_viewports"]=[checks[i]["actual"] for i in (8,13,18)]
        self.case("not-used",[{"pick":IMAGE}],expect=1,reason="no pick request")
        self.case("wrong-filter",[{"js":hooks},{"pick":IMAGE,"js":"await ask('bad','pick','视频|*.mp4')"}],
                  expect=1,reason="dialog filter")
        self.case("out-of-scope",[{"pick":"workspace/private.json","js":"throw Error('should not run')"}],
                  expect=1,reason="outside")
        self.case("throw",[{"js":"await Promise.reject(Error('test-eval-throw'))"}],
                  expect=1,reason="test-eval-throw")
        self.case("timeout",[{"wait":"false","timeout":175}],expect=1,reason="175 ms")
        self.case("cyclic",[{"js":"const v={};v.self=v;return v"}],expect=1,reason="circular")
        errors=self.case("events",[{"js":"""console.error('test-console');
            setTimeout(()=>{ throw Error('test-page') },1);
            setTimeout(()=>{ Promise.reject(Error('test-unhandled')) },2);""","delay":250}],
            expect=1)
        for signal in ("test-console","test-page","test-unhandled"):
            assert any(signal in error for error in errors["errors"]), errors
        self.results["finished"]=datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.results["passed"]=True
        write_json(self.out,self.results)
        print("OK",self.out,flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    check=Check()
    check.setup()
    if sys.argv[1:]!=["--contracts"]:
        check.exercise()
