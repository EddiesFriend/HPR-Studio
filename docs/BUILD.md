# HPR Studio 1.3.3 构建与分发

本说明供 Windows x64 维护者使用。只使用软件时，完整解压 `HPR-Studio-v1.3.3-Windows-x64.zip`，从可写目录启动 `HPR Studio.exe`。详见 [中文说明](../USER_GUIDE.md)、[英文说明](../USER_GUIDE_EN.md) 和 [版本说明](../RELEASE_NOTES.md)。

## 源码和依赖

从克隆的仓库根目录或 `HPR-Studio-v1.3.3-Source.zip` 的 `HPR Studio Source` 根目录执行下列 PowerShell 命令。选一个较短的全新工作路径，避免工具链路径长度限制。源码包保留开发宿主、生产代码、自动测试、测试使用的自有分析辅助代码、索引数据和第三方声明。该包不含编译器、开发环境、游戏文件、实拍、用户资料或 RAD Video Tools。

| 部分 | 所需输入 |
|---|---|
| `native/` | Windows 10 或 11 x64，.NET Framework 4.8，系统 x64 `csc.exe`。从 [Microsoft.Web.WebView2 1.0.4258.31](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4258.31) 获取并解包 SDK 到 `tools/wv2`，使 `Microsoft.Web.WebView2.nuspec`、`LICENSE.txt`、`NOTICE.txt`、`lib/net462` 和 `runtimes/win-x64/native` 直接位于其下。正式运行另需 WebView2 Runtime。 |
| `web/` | 锁文件对应的 Vite 要求 Node.js `^20.19.0` 或 `>=22.12.0`。使用 npm 和仓库内的 `package-lock.json`。运行 TypeScript 测试请用 Node 24 LTS（使用 registerHooks）。 |
| `hpr/`、`scripts/engine_entry.py` | CPython 3.12.16 x64，含开发头文件、导入库、pip 及 venv。核对 `requirements-lock.txt`。自检另需 Media Foundation 和可用的 H.264 编码器，以及兼容 Microsoft Visual C++ v14 x64 运行库。 |
| 数值和媒体组件 | [NumPy 重建配方](../tools/media-runtime/numeric/README.md) 和 [媒体重建配方](../licenses/media-runtime/source/BUILD.md)。需要 x64 Visual Studio C++ 工具链和 Windows SDK。媒体组件从源码另行重建时还需 Git 和支持 zstd 的 bsdtar。 |

`scripts/distribute.py` 只用 Python 标准库，离线工作。它不安装工具，不运行待打包的宿主或引擎。依赖安装和下述单独的组件重建步骤可能需要联网。首次解压源码时先恢复许可装配使用的基础清单与四份许可输入。恢复会对照固定摘要，只填补缺失项，已有同名文件有差异时终止。

```powershell
py -3.12 -I -B scripts\distribute.py --prepare-build
py -3.12 -m venv runtime-env
$python = (Resolve-Path -LiteralPath .\runtime-env\Scripts\python.exe).Path
& $python -m pip install -r requirements-lock.txt
Push-Location web
npm ci
npm run build
npm test
Pop-Location
```

开发环境可以安装普通 NumPy 和 PyAV 以运行测试。冻结时 `scripts/HprEngine.spec` 单独取用以下两套经过审查的依赖。

1. 用 `& $python -I -B tools\media-runtime\numeric\rebuild.py tmp\numeric-build` 编译 NumPy。按 [输入清单](../tools/media-runtime/numeric/inputs.json) 核对来源。检查 `tmp/numeric-build/compile.log`，确认采用内部 LAPACK。把 `wheels/numpy-2.3.5-cp312-cp312-win_amd64.whl` 与该次生成的 `build-info.json` 配套放到 `tools/media-runtime/numeric/`。若本次 wheel 字节有变化，先保留源码附带的参考 `build-info.json`，复核选项与许可后在新工作副本中使用本次构建记录。
2. 要复现此版媒体输入，可从**校验通过的同版本便携版**中只复制 `engine/_internal/av` 和 `engine/_internal/av-19.1.0.dist-info` 两个目录到 `tools/media-runtime/runtime/`。目标应直接含 `av/__init__.py`。打包规范会逐项验证 [媒体清单](../tools/media-runtime/source/runtime-audit.json)。不需要运行便携版。也可按 [媒体重建配方](../licenses/media-runtime/source/BUILD.md) 自行重建，检查生成的 `tools/media-runtime/runtime` 与该次的媒体审计报告。不同构建路径和工具链可改变 DLL 的散列。更换媒体输入后应重新审核构建配置、来源和许可，更新对应清单与审核锚点，不能将新产物直接标记为既有版本。

## 构建与核对

车牌字形随前端编译，无需安装字体或下载参考图。保留根目录的 `PLATE_GLYPHS_OFL.txt`，其中列有日文字形子集的来源和许可，分发脚本会把该声明写入两个 ZIP。

每条命令成功后再继续。使用全新源码目录，`native/build.ps1` 不传 `-Dev`。引擎构建会执行冻结版自检，并在 `tmp/engine_package/run-…` 下保留 `self-test.json` 和 `payload.json`。记下本次输出的 `Report` 路径。

```powershell
.\native\build.ps1 -OutDir . -Icon branding\HprStudio.ico
.\scripts\build_engine.ps1 -OutDir . -Python $python
& $python -I -B scripts\assemble_notices.py --output tmp\licensed-release\licenses
& $python -I -B scripts\assemble_notices.py --check tmp\licensed-release\licenses
& $python -B -m pytest -q -rs -p no:cacheprovider tests
```

完整测试中有单独的本地研究用例。可通过 `HPR_GAME` 指向只读游戏副本，`HPR_CATEGORY_FIXTURE` 指向含 `DECALLIBRARY` 的副本，`HPR_DEPOTCACHE` 指向本机对应 Steam 清单目录，`HPR_VIDEO_SNAPSHOT` 指向通过验证的本地副本。部分实拍、特定接管数据和 RAD 环境仅在原测试机具备。用 `-rs` 检查每个跳过原因。源码包不附这些材料。只核对打包逻辑时，指定 `tests/test_distribute.py`。

### 仪表盘专项核对

`HPR_DASHBOARD_GAME` 指向含 15 份已核实仪表盘文件的本地 PC 资源副本根目录，目录下应有 `UI/GROUPS` 和 `UI/LAYOUTS`。请使用各场景共用组件一致的样本。集成测试从此处只读复制，在 `tmp/qa_studio` 生成隔离安装、测试备份和工作区。未提供副本时，仍可运行路径限制、设计参数及合成容器测试。

```powershell
$env:HPR_DASHBOARD_GAME = $env:HPR_GAME
$env:HPR_FONT_GAME = $env:HPR_GAME
& $python -B -m pytest -q -rs -p no:cacheprovider tests/test_dashboard_bundle.py tests/test_dashboard_integration.py tests/test_dashboard_layers.py tests/test_dashboard_style.py tests/test_dashboard_font.py tests/test_auto_quality.py
```

[容器读写](../hpr/dashboard_bundle.py)校验压缩流和分段边界，[组件处理](../hpr/dashboard.py)限制像素区域，[设计器接口](../hpr/dashboard_api.py)按场景生成待用版本。调整遮罩或场景关联后，先检查未选区域、场景草稿、局部恢复、原有方案、写入冲突和崩溃回退。热替换策略测试仅在隔离副本模拟进程状态和安装版本。程序测试通过后还需在实际驾驶画面检查动态效果，并核对实验后的逐文件校验值。

## 备份与升级回归

运行 `tests/test_on_demand.py` 时另将 `HPR_DECAL_GAME` 指向含 `DECALLIBRARY` 的测试副本。核对首次启用前生成的仪表盘待用版本、共享选择页、退出队列、外部变动、封存中断、备份缺失及复用。没有提供实物样本时，相关测试会跳过。旧完整备份保留原格式。新按需备份使用第二版清单，校验范围分为安装版本和资料、按批接管的游戏素材，二者通过清单摘要关联。

## 生成便携版和源码版

下面的 `run-0123456789ab` 为格式示例，必须替换为**本次** `Report` 路径。发布前检查 [运行时声明说明](RUNTIME_NOTICES.md) 和本次 `licenses/`，确保建包期间没有继续编辑源码。对同一版本重复试打可改用 `--output tmp/packaging-lab/新目录名`。

```powershell
$manifest = 'tmp\engine_package\run-0123456789ab\payload.json'
& $python -I -B scripts\distribute.py --engine-manifest $manifest --licenses tmp\licensed-release\licenses --output release\v1.3.3
& $python -I -B scripts\distribute.py --verify release\v1.3.3
```

| 结果 | 核对范围 |
|---|---|
| `release/v1.3.3/HPR Studio/` | 便携版逐文件展开，便于离线检查。正式试运行使用另一个新目录，避免在核对树中产生工作区。 |
| `HPR-Studio-v1.3.3-Windows-x64.zip` | 包含正式宿主、两份 SDK DLL、冻结引擎、Vite 构建、十份 `RESOURCE_MAP`、使用和版本说明、完整发布许可。 |
| `HPR-Studio-v1.3.3-Source.zip` | 包含 `README.md` 和前述开发材料。`packaging/base-licenses/` 只保留四份装配前后不同的文件，其余基础内容从已核验的 `licenses/` 还原。 |
| `FILES-SHA256.txt`、`SOURCE-SHA256.txt` | 分别记录两个 ZIP 每个成员的 SHA-256，路径含顶层目录。 |
| `SHA256SUMS.txt` | 记录两个 ZIP、两份逐文件清单、外层说明和 MIT 许可。后续单独附加的验收报告和截图不属于软件包，不进入此清单。 |

只发布到未存在的目标目录。脚本先在同级 `.hpr-partial-…` 目录写入和回读核验，全部成功后再改名。若中断，先检查遗留的半成品和错误提示，换新目录重试。不要直接压缩开发目录。校验清单用于发现差异，真实性仍需通过可信渠道核对摘要。

## 更新维护和边界

- 打包脚本检查版本、生产源码更新时间、前端实际引用、引擎清单和自检结果、WebView2 哈希、媒体清单及许可文件。拒绝开发宿主特征、非预期文件、路径重定向和文件别名。增加模块、测试、资源表或修改构建依赖时，同步审查 `scripts/distribute.py` 的文件白名单。生产源码时间检查仅用于提示漏构建，发版仍需重新构建各部分、运行解压后的引擎自检和正式宿主。
- 同一 CPython 和 zlib 环境、相同输入字节下固定 ZIP 顺序、成员日期和属性。编译器、工具链和重新编译的产物可能产生不同字节。变更 Python 依赖时重新审核 `ENGINE_NAMES_SHA` 和锁文件，变更许可材料时重新审核 `BASE_SHA256`、`BASE_SHA` 与 `NOTICE_SHA`，不能只替换摘要。
- [运行时声明说明](RUNTIME_NOTICES.md) 记录原仓库的审核依据。源码包直接提供发布许可、基础差异和重建输入，缺省不包含原仓库的研究下载、实拍目录或用于采购原始声明的环境。许可与编译输入的完整性约束仅在发布时执行。允许用户按 [媒体运行说明](../licenses/media-runtime/README.md) 替换兼容共享库。
- 正式应用要求目录可写，首次启动时会建立本地用户数据。验收使用完整 ZIP 解压到独立、含中文及空格的路径，核对 `engine\HprEngine.exe --self-test` 和 `HPR Studio.exe`。手动检查个人信息与许可，核实缺少可选 RAD 时的提示、首启、映射与预览。自检不能替代真机验证。
