# HPR Studio Windows 宿主

`native/build.ps1` 使用 Windows 自带 .NET Framework 4.x 的 x64 C# 编译器，目标为装有 .NET Framework 4.8 和 Edge WebView2 的 64 位 Windows 10 / 11。直接在 WinForms HWND 上托管 CoreWebView2Controller，使用 net462 程序集与 x64 WebView2Loader。SDK 默认为 `tools/wv2`，可用 `-Sdk` 指定解包后的 SDK 目录。本机核查版本为 1.0.4258.31。

启动时引擎只在 127.0.0.1 绑定 49152–65535 中的临时端口，冲突或遇系统保留时最多尝试 32 次。本机 Windows 动态端口范围从 1024 起，直接让系统分配有可能落入 [Fetch 限制端口](https://fetch.spec.whatwg.org/#port-blocking)。在本地离屏对照中，6667 未收到请求且 WebView2 报 Unknown，同一测试页在 55167 正常。宿主仅用允许的首个顶层导航 ID 判断就绪。页面加载失败时日志只记录端口、状态和与预期来源是否相符，不记录会话地址。

以下命令在项目根目录的 PowerShell 7（`pwsh`）中执行。本机 Windows PowerShell 5 的执行策略限制了本地脚本，构建时使用现有 pwsh，无需调整系统策略。运行已构建的软件无需 PowerShell。

```powershell
# 从项目根目录生成开发宿主
.\native\build.ps1 -Dev

# 构建发布目录，-Icon 为可选项
.\native\build.ps1 -OutDir '.\dist\HPR Studio'

# 开发宿主加载本地工作区，执行离屏测试
.\native\audit.ps1 -Plan '.\native\example.audit.json'
```

`-OutDir` 默认为项目根。发布目录需要 `HPR Studio.exe`、`Microsoft.Web.WebView2.Core.dll`、`WebView2Loader.dll`、`licenses/WebView2` 和引擎及其余应用数据。脚本只构建宿主并放置 SDK 依赖和许可。默认不嵌入自定义图标，可传入含多尺寸的 ICO。开发构建名为 `HPR Studio Dev.exe`，不要放入发布包。两种版本在同一交互会话内互斥。再次双击会通知已运行的应用还原窗口。

## 启动和退出

- 从应用根启动 `engine/HprEngine.exe`。正式版缺少引擎时请完整解压便携包。仅开发宿主可在找不到冻结引擎时使用 `runtime-env/Scripts/python.exe -m hpr.server`。工作目录固定在应用根。重定向全部标准流并并行读取，首行必须是 `http://127.0.0.1:端口/令牌/`，令牌至少 32 个字符，仅接受英文字母、数字、连字符和下划线。服务日志发到 stderr。启动总限时为 120 秒。
- 仅加载同一会话前缀的页面、子框架和本地资源，保留内存图片和同源 Blob。阻止新窗口、外部协议、常规下载和页面权限弹窗，禁用开发者工具。引擎也应校验令牌、请求来源和文件类型。
- 关闭时宿主关闭子进程 stdin，服务应在 EOF 后停止接受新请求，等待在途事务结束后自行退出。宿主持续等到引擎退出，不对进行中的资源操作设置强制终止时间。启动的其他独立程序请显式关闭其与引擎标准流的继承。仅在引擎退出之后，管道尾部读取最多等待 500ms。
- 浏览器配置位于 `workspace/webview2`，错误记录在 `workspace/logs/native.log`，自动隐去本地会话 URL 中的令牌。两者均是本机数据，不能随安装包分发。保存历史与资源完整性由引擎负责。

## 网页通信

使用 `app-region: drag` 标记标题空白，按钮和输入区用 `app-region: no-drag`。系统负责双击切换最大化、右键显示窗口菜单和贴靠。手工拖动消息仅在鼠标左键按住时生效，避免与原生 CSS 拖动叠加。普通窗口有约 4 个逻辑像素的缩放边缘，最大化使用显示器工作区。应用声明 PerMonitorV2，窗口随 DPI 消息调整，网页自动跟随显示器。

```js
const w = window.chrome?.webview;
w?.addEventListener("message", ({data}) => {
  if (data.action === "state") {
    // data.maximized 是布尔值，data.dpi 通常为 96、120 或 144。
    return;
  }
  // 以 action、id 匹配请求。成功时 path 是首项，paths 是完整路径数组。
  // 用户取消时 cancelled 为 true。出错时 error 非空。
});
w?.postMessage({action:"state"}); // 另支持 drag、maximize、minimize、close
w?.postMessage({action:"pick", id:"p1", title:"选择素材",
  filter:"图像|*.png;*.jpg;*.webp|所有文件|*.*", multiple:true});
w?.postMessage({action:"save", id:"s1", filename:"export.png", filter:"PNG 图像|*.png"});
w?.postMessage({action:"folder", id:"f1", title:"选择文件夹", directory:"D:\\Media"});

function onDrop(event) {
  event.preventDefault();
  const files = Array.from(event.dataTransfer.files);
  if (w?.postMessageWithAdditionalObjects && files.length) {
    w.postMessageWithAdditionalObjects({
      action:"drop", id:"d1", x:event.clientX, y:event.clientY
    }, files);
  }
}
```

导航完成和窗口状态变化时自动回传 `state`。拖放返回 `action: "drop"`、路径及原始坐标。文件选择、另存为和文件夹对话框只返回路径，不读写选中的素材。关闭页内默认文件拖放导航。网页在无宿主环境可使用引擎的上传接口。

## 界面语言

宿主调用 `GetUserDefaultUILanguage`，中文主语言使用简体中文，其他主语言使用英文。可在设置中覆盖，`workspace/language.txt` 只接受 `auto`、`zh` 或 `en`。使用受工作区检查保护的临时文件和原子替换写入。工作区中已有的游戏路径、素材标注和语言选择互相独立。

首次导航的 URL 片段传递两个枚举值，如 `#ui=zh&choice=auto`。片段不会发送给本地引擎。设置页通过 WebView 消息 `{action:"language",id,title:"en"}` 请求修改，获确认后立即更新。正式宿主仍排除脚本注入、调试端口、离屏测试和替代引擎入口。

## 预览全屏

页面在用户单击处理程序里直接调用目标元素的 `requestFullscreen()`，使用 `document.exitFullscreen()` 退出。建议在 `:fullscreen` 内禁用 CSS 标题栏拖动。WebView2 的 `ContainsFullScreenElementChanged` 驱动宿主进入或退出。页面收到的 state 增加布尔值 `fullscreen`。切换时不改显示设置，窗口始终使用当前显示器的物理边界。普通最大化继续使用工作区。

网页全屏期间移除原生边缘、标题栏和圆角，禁止拖动、缩放以及重复最大化。Escape 会异步请求退出网页全屏，避免在按键回调内重入浏览器。退出时先恢复原缩放再应用先前的普通窗口位置，若原先为最大化则再次最大化。最小化期间推迟切换至用户还原窗口。若原显示器已断开，优先恢复到可见的工作区。

离屏模式仅使用计划指定的虚拟像素尺寸。首次尝试直接运行 `requestFullscreen` 时收到 WebView2 的 `TypeError: not granted`。有显式 `gesture: true` 的开发计划步骤先把浏览器内部焦点移到自己的 HWND_MESSAGE 视图，再运行 JS，不注入系统键盘输入。下面的步骤在普通部分与全屏部分均可采集真实渲染结果。

~~~json
[
  {"gesture":true,"js":"await document.documentElement.requestFullscreen()"},
  {"wait":"!!document.fullscreenElement","delay":150,"shot":"preview-full"},
  {"escape":true},
  {"wait":"!document.fullscreenElement","delay":150,"shot":"preview-restored"}
]
~~~

## 在文件资源管理器中定位导出

~~~js
window.chrome.webview.postMessage({action:"reveal", id:"export-1", path:result.output})
~~~

直接传导出任务返回的绝对路径。成功时按原 id 返回 `path` 和 `paths`，失败时 `error` 非空。仅接受本机固定盘或可移动盘中 `workspace/exports` 和 `workspace/installs/<24位小写十六进制标识>/exports` 直接导出的 `HPR-映射-年月日-时分秒-四位码.json` 及 `赛事加载图-年月日-时分秒-四位码.png`。当前上限为 259 个路径字符。改名文件、单图目录、任意工作区目录和链接均不支持。

- 只处理本次本机应用会话来源的消息。先核对产品名称与目录，再逐级检查实际文件句柄、最终路径、属性、硬链接数与只读的格式首尾标识。验证期间固定路径组件，目标文件同时阻止写入。UNC、网络盘、设备路径、备用数据流、跳转点和目录遍历均被拒绝。
- 定位交由独立 STA 线程，使用 [SHParseDisplayName](https://learn.microsoft.com/en-us/windows/win32/api/shlobj_core/nf-shlobj_core-shparsedisplayname) 解析目标，再由 [SHOpenFolderAndSelectItems](https://learn.microsoft.com/en-us/windows/win32/api/shlobj_core/nf-shlobj_core-shopenfolderandselectitems) 选中一个文件。无命令行拼接、ShellExecute、文件打开动词或目录启动接口。系统可以按照用户的资源管理器设置显示缩略图或预览。
- 文件夹、名称和首尾特征能排除误选与明显伪装，不能证明一个外部程序没有仿制内容。该接口只定位，不能据此提升映射可信度、授权导入或授权写入。调用返回后，文件仍可能被其他程序改动。
- 离屏验收即使路径有效也只回传“离屏验收已核对文件，不会打开文件资源管理器。”，避免测试打开桌面窗口。

运行 `.\runtime-env\Scripts\python.exe -X utf8 -B native\tests\fullscreen.py` 可复验。全屏及导出检查（本地 `evidence/native/fullscreen.json`） 包含 136 项隐藏窗体和路径断言，独立测试包含本地目录重定向、硬链接、同名目录、非法扩展、异常格式及只读锁。三个 DPR 均实际进入和退出页面全屏。125% 触发宿主的 Escape 处理函数，其余调用页面退出。未在前台按真实键盘、枚举用户窗口或打开资源管理器。隐藏窗体的尺寸和样式测试独立于浏览器离屏渲染，不能替代可见场景的最终检查。

## 离屏验收

`-Dev` 才会编入 `Audit.cs` 和 `AuditPicker.cs`。只有显式传入 `--audit 计划.json` 才运行测试，默认不打开调试端口。只执行自己审阅的计划，脚本在真实应用页面内运行，调用写入操作会实际修改应用数据。自动化期间使用 HWND_MESSAGE，既不创建可见主窗口也不获得键鼠焦点。文件对话框默认返回取消，只有下一节的计划可预设一次选择。输出目录相对计划所在目录，也可指定绝对路径。使用同一输出目录会覆盖同名报告和截图。

- 参考 `example.audit.json`。顶层和单步均支持 `width`、`height`（物理像素）、`scale`（百分比）和 `timeout`（毫秒，默认每步 30000）。单步顺序为调整大小、等待 `wait` 表达式、执行 `js` 异步函数体、延迟 `delay` 毫秒、写入 `shot` 同名 PNG。JS 可使用 await，通过 return 提交可序列化结果。
- `report.json` 中 `actual` 记录 CSS 视口、devicePixelRatio 与滚动尺寸，`png` 记录实际图片尺寸。WebView2 按 CSS 像素对齐，150% 下 1280 和 2560 宽的截图实测可能多一个物理像素。保留 CapturePreviewAsync 原始结果，不裁剪或缩放。页面报错、未处理的 Promise 拒绝、console.error、步骤超时和脚本异常都会使测试失败。
- 若指定 `splash` 为 loading、closing、error，使用原生 Welcome 绘制器渲染状态核查图，区别于 WebView2 原始页面截图。宿主测试证据中的这三张核查图使用未传 -Icon 的构建。
- 发布版拒绝任何命令行参数（退出码 64）。离屏测试占用时另一个离屏进程退出 73。测试异常返回 1。沙盒拒绝创建 WebView2 渲染进程时，错误日志会出现 GPU 0xC0000022 与 RenderProcessExited LaunchFailed 49。本次在常规用户环境复测成功，未禁用浏览器安全沙盒。

### 一次性选择测试素材

审核步骤的 `pick` 可以是一个字符串或 1 至 16 个不重复路径组成的数组。先准备选择，再执行本步的等待条件和脚本。同一会话中第一个 `action:"pick"` 消耗这项选择。可以在下一步再点击页面按钮。未消费的预设、重复设置、真实请求的扩展名筛选不匹配，或在单选请求中提供多项，都会使审核失败。没有预设时，`pick` 与 `save`、`folder` 一样返回取消。页面传入的路径不会设置测试选择。

~~~json
{
  "output": "result",
  "width": 1203, "height": 648, "scale": 150,
  "steps": [
    {"pick":"tmp/ui-inputs/参考图.jpg",
     "js":"const w=chrome.webview; window.reply=null; w.addEventListener('message',e=>{if(e.data.id==='once')window.reply=e.data}); w.postMessage({action:'pick',id:'once',filter:'图片|*.jpg;*.png'})"},
    {"wait":"window.reply!==null","js":"if(!reply.path || reply.error) throw Error(reply.error || 'cancelled'); return reply.paths.length"}
  ]
}
~~~

这个示例只确认回传。检查实际导入时，用待测页面的导入按钮代替示例里的消息发送，再等待预览或后端任务结果。`report.json` 的 `picks` 记录预设和消费步号及文件名。测试脚本自己返回的数据仍会写入报告。

- 图片和视频由编译器记录的项目源码根定位，统一放在 `tmp/ui-inputs` 内，允许嵌套文件夹。格式与应用的图片和视频扩展名列表一致，单张图片最多 256 MiB，视频 2 GiB。Bink 仅接受 BIKi 和 KB2j。BIN / BNDL 限于不超过 32 MiB 的 PC bnd2 纹理包，分别要求 3 和 1 个资源条目。不同扩展名有各自的文件头或首尾特征检查，实际解码、规格和可用性由引擎核验。
- 映射 JSON 仅允许当前宿主自己的 `workspace/exports/HPR-映射-年月日-时分秒-四位码.json`，最多 32 MiB，读取后核对工作室映射格式。文件名和结构检查不能证明来源，导入仍需引擎复核。
- 两种相对路径都接受正斜杠或反斜杠，也可传对应的规范绝对路径。拒绝非本地目录、目录遍历、ADS、设备路径、软链接、硬链接、跳转点和超过 259 字符的绝对路径。一次计划最多 64 个不同输入，共 4 GiB。预设时逐级固定目录和文件，审核结束前拒绝改写和改名。测试中请勿将输入文件同时用作输出目标。

### 独立安装副本

在已有的隔离 QA 应用目录上构建开发宿主。以下命令只替换该副本中的宿主及其 WebView2 依赖。项目根已有的可执行文件保持不动。

~~~powershell
$qa = Join-Path (Get-Location) 'tmp\qa-app'
.\native\build.ps1 -Dev -OutDir $qa
.\native\audit.ps1 -AppDir $qa -Plan '.\tmp\qa-app\plan.json'
~~~

构建脚本不提供引擎、前端、素材库、测试游戏或存档。运行前核实该副本使用独立引擎和配置，限定到隔离安装，关闭真实游戏的自动发现。不要链接正式工作区、游戏或备份。开发宿主与普通窗口沿用单实例互斥，已有会话时退出 73。

运行 `.\runtime-env\Scripts\python.exe -X utf8 -B native\tests\pick_check.py` 可独立核查。台架把宿主源码复制到 `tmp/native-check`，只更换测试副本的进程互斥名称，创建单独的本地 HTTP 探针和输入目录。结果写入每次运行独立的 `summary.json`。可追加 `--contracts` 只跑无浏览器的隐藏窗体与路径检查。

常规窗口最小外框按 810 × 440 逻辑像素计算，再受实际屏幕工作区限制。缩放边缘每侧占约 4 逻辑像素。页面审核要填写去掉边缘后的物理尺寸。

| 缩放 | 最小外框 | 对应页面视口 |
| --- | --- | --- |
| 100% | 810 × 440 | 802 × 432 |
| 125% | 1012 × 550 | 1002 × 540 |
| 150% | 1215 × 660 | 1203 × 648 |

## 独立回归

```powershell
.\runtime-env\Scripts\python.exe -X utf8 .\native\tests\run.py --long
```

测试在 `tmp/native` 下构建独立服务、引擎路径探针和隐藏窗体，并检查发布版无审计代码。去掉 `--long` 可跳过实等 120 秒的启动超时。结果在 完整检查（本地 `evidence/native/checks.json`） 和 快速检查（本地 `evidence/native/quick.json`）。首轮 56 项断言覆盖 URL、客户区、边缘和工作区，另有 10 个独立用例及 9 组物理尺寸与 DPR。它们未启动真实游戏和主应用引擎。真实页面、前台窗口、文件选择和资源拖放需在应用集成验收中另行记录。

## 1.0.0 正式窗口核查

首次独立解压核查发现 .NET Framework 的 Icon.ToBitmap 在读取包含 PNG 的多尺寸图标时会抛出 ArgumentOutOfRangeException。现在 Win32 图标仍由 -Icon 指定，Welcome.cs 直接绘制与界面相同的 H 标志。Contracts.cs 在三档 DPI 下分别绘制打开、错误和退出状态，检查标志像素与图形变换。分发检查逐帧核对可执行文件中的九种图标。宿主测试之外还须以无参数方式打开刚解压的正式窗口，检查工作区、首屏、错误日志和正常退出。
