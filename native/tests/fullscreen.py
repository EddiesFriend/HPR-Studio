"""Desktop-free WebView2 fullscreen and export location checks. Never opens Explorer."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil

from run import EVIDENCE, NATIVE, Probe, run, write_json


def steps(export: Path):
    path = json.dumps(str(export), ensure_ascii=False)
    result = [
        {"wait":"events.some(x=>x.action==='state' && x.fullscreen===false)"},
        {"js":"chrome.webview.postMessage({action:'reveal',id:'ok',path:" + path + "});"},
        {"wait":"events.some(x=>x.id==='ok')",
         "js":"""const valid = events.find(x=>x.id==='ok');
                 if(!valid.error.includes('离屏验收')||valid.path||valid.cancelled) throw Error(JSON.stringify(valid));
                 chrome.webview.postMessage({action:'reveal',id:'blocked',path:'invalid.exe'});
                 return valid.error;"""},
        {"wait":"events.some(x=>x.id==='blocked')",
         "js":"""const denied = events.find(x=>x.id==='blocked');
                 if(!denied.error.includes('仅能定位')||denied.path||denied.cancelled) throw Error(JSON.stringify(denied));
                 return denied.error;"""},
    ]
    for dpi, action in ((100, "js"),(125, "escape"),(150, "js")):
        result.extend([
            {"scale":dpi, "gesture":True, "js":"const before=[document.hasFocus(),navigator.userActivation.isActive,document.fullscreenEnabled]; try{await document.documentElement.requestFullscreen();}catch(e){throw Error(before+' '+e)}"},
            {"wait":"document.fullscreenElement && events.filter(e=>e.action==='state').at(-1).fullscreen",
             "js":"return document.fullscreenElement.tagName;", "shot":"fullscreen-"+str(dpi)},
            {"escape":True} if action == "escape" else {"js":"await document.exitFullscreen();"},
            {"wait":"!document.fullscreenElement && !events.filter(e=>e.action==='state').at(-1).fullscreen",
             "js":"return events.filter(e=>e.action==='state').at(-1);"},
        ])
    return result


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    check = Probe()
    # Use a private redirect to another test directory. No elevated symlink right needed.
    diverted = check.folder / "diverted"
    diverted.mkdir()
    (check.folder / "junction/workspace").mkdir(parents=True)
    filename = "HPR-映射-20270101-021422-ab12.json"
    data = dict(schema="hpr-studio.map/1", notes={}, inventory=[], events=[])
    write_json(diverted / filename, data)
    run(shutil.which("pwsh") or "powershell.exe", "-NoProfile", "-Command",
        "New-Item -ItemType Junction -Path '.\\junction\\workspace\\exports' -Target (Resolve-Path -LiteralPath '.\\diverted').Path -ErrorAction Stop",
        cwd=check.folder)
    assert (check.folder / "junction/workspace/exports" / filename).is_file()
    check.setup()
    assert check.results["contract_assertions"] >= 136
    output = check.app / "workspace" / "exports"
    output.mkdir(exist_ok=True, parents=True)
    write_json(output / filename, data)
    report = check.test("fullscreen", steps(output / filename))
    detail = report["steps"]
    check.results["runtime"] = report["version"]
    check.results["shell"] = {"desktop_requested":False,"valid":detail[2]["value"],"invalid":detail[3]["value"]}
    samples = []
    for begin in (4,8,12):
        entered, restored = detail[begin+1], detail[begin+3]
        assert not restored["fullscreen"] and entered["fullscreen"] and entered["value"] == "HTML"
        assert entered["actual"] == restored["actual"]
        assert restored["value"]["dpi"] == round(entered["scale"] * 96 / 100)
        samples.append(dict(dpr=entered["actual"]["dpr"], before_exit=entered["fullscreen"],
                         after_exit=restored["fullscreen"], size=entered["png"],
                         exit="host Escape handler" if detail[begin+2]["escape"] else "document.exitFullscreen"))
    check.results["samples"] = samples
    check.results["source_sha256"] = {
        name: sha256((NATIVE/name).read_bytes()).hexdigest()
        for name in ("Browser.cs", "StudioWindow.cs", "ExportLocator.cs", "Dialogs.cs", "Audit.cs", "tests/Contracts.cs")
    }
    check.results["passed"] = True
    check.results["finished"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_json(EVIDENCE/"fullscreen.json",check.results)
    print("OK")


if __name__ == "__main__":
    main()
