# HPR Studio · Windows x64 发布材料核对

## 1.3.3 分发范围

车牌内的日文轮廓子集 Plate JP Symbols 取自 Noto Sans CJK JP Regular 2.004，经过抽取及路径坐标归一化，单独遵循 SIL Open Font License 1.1。见 [来源、版权与完整许可](../PLATE_GLYPHS_OFL.txt)。源码中的 `web/src/plateGlyph.ts` 提供这些轮廓，编译后在网页资源中使用。两个 ZIP 根目录均随附该声明。中文省份、地区号码和美国图案为项目绘制。自由输入可调用本机字体，发布包不复制系统字体或参考图。

本次沿用 1.3.0 的运行时组件。仪表盘字形预览只在本地读取已安装的游戏文件。画质推荐、块编码和仪表样式由本项目自行实现，使用已有的 NumPy 和 Pillow，不分发研究用压缩器。仪表盘的图形预设由程序生成，游戏纹理由用户的本机安装读取。六种装备符号和 44 款车牌模板使用原创绘图参数。车牌文字使用矢量字形与本地字体。发布版不含仪表盘 BNDL、字体图集、参考截图或游戏实拍。

- MIT 许可仅适用于 HPR Studio 自有代码。随包保留项目许可和各第三方组件的原始条款、署名、对应源码及必要的重建材料。项目许可不授予对第三方商标、游戏或用户素材的权利。
- 开源仓库、源码 ZIP 和 Windows ZIP 均排除 RAD 安装包与工具、Bink SDK、游戏文件及补丁、用户素材、备份和工作区等私人数据。**内测只转发原始 Windows 发行 ZIP。** 运行后的目录可能已经包含预览、路径、备份或单独取得的 RAD 程序，禁止直接转发或重新打包。
- RAD Video Tools 2026.12 的内置 EULA 限制工具再分发，任何商业用途均须事先另获许可。用户应从 [RAD 官网](https://www.radgametools.com/bnkdown.htm) 单独获取。[Bink FAQ](https://www.radgametools.com/binkfaq.htm) 对播放器的说明不能作为工具或压缩器的再分发许可。

### RAD 配置与来源核验

读取 Bink 2 和生成 BIK 依赖本机 RAD Video Tools。程序先检测兼容工具。若未检测到，首次选定视频进入转换时提示一次，单项、拖入和批量导入共用该提示。选择「暂不启用」后不再自动提示，仍可从设置或播放器手动配置。

1. 在线获取使用 Windows WinINet 和系统代理配置，验证 HTTPS 证书，禁止自动重定向和 Cookie。仅请求指定的 RAD 官方地址。自动获取和离线选择 `RADTools.exe` 使用同一校验流程。仅接受与 `hpr/video_rad.py` 固定大小和 SHA-256 一致的官方安装包，再核对 `radvideo64.exe` 的 SHA-256。只向本机 `tools/rad/` 提取已核验的组件，不执行安装器，不将它放入分发包。
2. 手动选择已安装的 `radvideo64.exe` 时，已验证构建按摘要核对，其他构建需通过来源和命令行参数检查。官方换版后应重新核实签名、参数和转换结果，再更新固定值。不要放宽校验来接受未知安装包。
3. 发布验证应覆盖已安装工具、缺少工具、跳过及重新启用、在线与离线配置、安装包不匹配。测试后继续使用原始 ZIP 分发。

## 历史构建核对记录

2027-01-01（UTC+8）复核了 `tmp/engine_package/run-307e52afd1ec` 的构建清单与自检记录、根目录引擎和 WebView2 库、前端与 Python 锁文件、许可补件和装配脚本。下文的 `licenses/` 指成品内目录。本文供维护者核对，随包保留第三方声明与许可原文。具体分发方式仍需单独审查。

**当前引擎清单一致。** 成品需要单独装配许可，随后对最终解压目录执行 `--check`。不要直接压缩整个开发目录，里面含个人数据、游戏资源和开发用依赖。下文将本次核对与此前装配记录分开。

## 发布内容

| 成品路径 | 内容和检查方法 |
|---|---|
| `HPR Studio.exe`、`Microsoft.Web.WebView2.Core.dll`、`WebView2Loader.dll` | 从仓库根执行 `native/build.ps1`，显式指定同一成品根目录 `-OutDir`、`-Icon branding/HprStudio.ico`，省略 `-Dev`。SDK 取 net462 Core 与 win-x64 Loader。随带 `licenses/WebView2/LICENSE.txt` 及 `NOTICE.txt`，保留 Microsoft 三条款和附属项目署名。[WebView2 SDK 1.0.4258.31](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4258.31) |
| `engine/HprEngine.exe`、`engine/_internal/` | 为 `scripts/build_engine.ps1` 显式传入同一成品根目录 `-OutDir`。复制该次 `scripts/HprEngine.spec` 的完整产物，逐文件比对该次 `payload.json`。保留 Python 标准库归档、扩展、所需包元数据和运行时 DLL。PyInstaller 引导程序适用其许可和打包例外，保留 `licenses/Python/pyinstaller/COPYING.txt`。[PyInstaller 许可说明](https://pyinstaller.org/en/stable/license.html) |
| `web/dist/` | 取同一次生产构建的 `index.html` 和实际引用的 `assets/`。保留 `licenses/Web/` 下 Vue 3.5.48 和 4 个 @vue 运行模块、Lucide Vue Next 0.544.0 的 ISC 与 Feather MIT、Vite 7.3.8 许可。以 `web/package-lock.json` 及实际构建物为准。[Vue](https://github.com/vuejs/core/blob/v3.5.48/LICENSE) · [Lucide](https://lucide.dev/license) · [Vite](https://github.com/vitejs/vite/blob/v7.3.8/packages/vite/LICENSE.md) |
| `RESOURCE_MAP/` | 当前 10 份文件为 `decals.json`、`events.json`、`framing.json`、`guides.json`、`loading.json`、`startup.json`、`stock.json`、`variant_names.json`、`verification.json`、`videos.json`。`hpr/framing.py` 使用取景实测值，`hpr/catalog.py` 使用分版本名称。保留相对证据名与版本指纹，不按索引中的证据路径复制截图或素材。 |
| `licenses/` 与用户说明 | 放入对应构建的完整发布声明树、下面的补件、`THIRD-PARTY-NOTICES.md`、`components.json` 和 `SHA256SUMS.txt`。保留 `media-runtime/` 的源码、补丁、重建说明及脚本。使用说明写明系统运行时、RAD 单独获取和 DLL 替换入口。 |

宿主、后台、前端、映射和声明各自有独立来源。`scripts/build_engine.ps1` 只构建后台，`native/build.ps1` 只构建宿主并复制两份 SDK 声明。`research/video/isolated/release_notices.py` 提供基础声明树，`scripts/assemble_notices.py` 负责复核、补件、装配和成品比对。

## 可重复装配

从仓库根目录执行。示例使用全新的 `release/HPRStudio`。**先生成声明，再构建宿主。** `--output` 要求目标 `licenses` 不存在，宿主脚本会自行创建其中的 `WebView2/`，同名文件一致时跳过。若宿主已生成，改用新的暂存目录装配，核实两份 SDK 声明与宿主目录中的同名文件一致后再合并。

```powershell
$out = 'release\HPRStudio'
if (Test-Path -LiteralPath $out) { throw '请另选全新的成品根目录' }
.\runtime-env\Scripts\python.exe -I -B scripts\assemble_notices.py --output "$out\licenses"
if ($LASTEXITCODE -ne 0) { throw '许可装配失败' }
.\native\build.ps1 -OutDir $out -Icon .\branding\HprStudio.ico
.\scripts\build_engine.ps1 -OutDir $out
.\runtime-env\Scripts\python.exe -I -B scripts\assemble_notices.py --check "$out\licenses"
if ($LASTEXITCODE -ne 0) { throw '许可复核失败' }
```

若复用已核对的后台，可将 `engine/` 整树复制到成品根目录，跳过 `build_engine.ps1`。如重新构建，保留该命令返回的 `Report` 目录中的 `payload.json` 和 `self-test.json` 供比对。前端从仓库根执行 `npm.cmd --prefix .\web run build`，再将 `web/dist/`、上表列出的映射和用户说明按相对路径加入成品。上述脚本只处理各自的部分。

默认输入为 `tmp/engine_package/release-licenses/`。省略 `--output` 和 `--check` 会尝试新建 `tmp/licensed-release/licenses/`。两项参数互斥。自定义装配目标须为仓库内 `tmp`、`build`、`dist`、`release` 或 `releases` 下的新 `licenses` 子目录，祖先路径不能含 `backup`、`workspace`、`engine`、`licenses` 或以 `release-licenses` 开头的目录。不要向脚本传入链接、联接点或仓库外路径。

最终解压至项目内另一处新目录，再将下面的检查路径换成解压后的实际目录。`--check` 只读比对声明文件，不能代替引擎和其他文件的核验。第二条命令用于维护者复测装配逻辑。

```powershell
.\runtime-env\Scripts\python.exe -I -B scripts\assemble_notices.py --check tmp\unpacked\HPRStudio\licenses
.\runtime-env\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests\test_assemble_notices.py
```

装配和复核仅使用 Python 标准库及仓库内现有文件，全程离线。它们依赖基础声明树、四份研究补件、`web/package.json` 及锁文件、`requirements-lock.txt`、`tools/wv2` 中的 SDK 信息及两份原始库文件。复核会从这些输入重新计算结果，与目标文件逐项比对，不依赖目标自己提供的校验值。用户只需取得成品和完整的 `licenses/`，不需要装配环境。

若基础声明树缺失，在保留完整开发资料的仓库中运行 `.\runtime-env\Scripts\python.exe -I -B research\video\isolated\release_notices.py release-licenses-NEW`，装配和复核时均加上 `--base tmp/engine_package/release-licenses-NEW`。工具会校验基础清单的 SHA-256，当前为 `54d21b3e17e390db544f969776a9cb41f6f375b3c3c27e6654093c3ad8c01e72`。基础清单覆盖源码、补丁和重建脚本。若内容变动，请先核对组件版本和实际源码、编译选项，重新审查许可内容，再更新 `BASE_SHA256` 或对应补件摘要。

## 现有声明以外的四份补件

以下源路径从仓库 `research/external/` 起算。保存的内容限于许可和署名文字及其溯源信息。目标路径已写入成品声明和组件索引。

| 仓库中的许可文本 | 成品内路径 | SHA-256 |
|---|---|---|
| `python/cpython/INCORPORATED-3.12.16.txt` | `licenses/CPython/INCORPORATED-3.12.16.txt` | `d4f3b2147ce2d4b6a4671b208523669923778b9a3f609aab753c41d34540698a` |
| `python-pillow/Pillow/RAQM-13.0.0.txt` | `licenses/Python/pillow/RAQM-13.0.0.txt` | `f6baa5c872ed0c35cde377735f930d97a23e08065d87cf34d766b3aad5beed1e` |
| `unicode-org/Unicode/UNICODE-LICENSE-V3.txt` | `licenses/CPython/UNICODE-LICENSE-V3.txt` | `e7a93b009565cfce55919a381437ac4db883e9da2126fa28b91d12732bc53d96` |
| `FFmpeg/FFmpeg/ADDITIONAL-NOTICES-9.1.txt` | `licenses/media-runtime/licenses/FFmpeg/ADDITIONAL-NOTICES-9.1.txt` | `161c58de667abf74f4672b61210c8c5f7a665955c94f86c0c61b67519d20716f` |

1. **CPython 3.12.16**　现有 `CPython/LICENSE.txt` 有 PSF 等主体协议和部分 Windows 声明。补件从同版本 `Doc/license.rst` 的第三方软件章节标题起保留到文件末尾，覆盖 Mersenne Twister、WIDE、dtoa、SipHash24 等。整章列出的可选模块并非全部随本版交付。原文件 Git blob 为 `320c47ec706e64f623bdf48c5a02760bb83f7db8`。[对应版本许可源文件](https://github.com/python/cpython/blob/v3.12.16/Doc/license.rst#L298) · [Python 官方许可附录](https://docs.python.org/3.12/license.html#licenses-and-acknowledgements-for-incorporated-software)
2. **Raqm**　成品中的 `_imagingft.cp312-win_amd64.pyd` 含 `raqm_create` 和 `raqm_set_text` 相关信息。Pillow Windows wheel 内置修改过的 Raqm，主许可汇编缺这份 MIT 声明。补入该版自带的完整 `COPYING`，其 Git blob 为 `994684796377e3a2ed4624a05694d01e8d6a0f01`。当前无 FriBiDi DLL，若日后附带要单独核对。[Pillow 的 Windows 说明](https://pillow.readthedocs.io/en/stable/installation/building-from-source.html) · [随 Pillow 13.0.0 的 Raqm 许可](https://github.com/python-pillow/Pillow/blob/13.0.0/src/thirdparty/raqm/COPYING)
3. **Unicode 数据**　`unicodedata.pyd` 中可见 15.0.0，Pillow 自带的 Raqm 也使用生成的 Unicode 字表。补入 2026-12-31 UTC 保存的 Unicode License v3。它补充数据来源说明，各项目自带的其他条款仍保留。[Unicode 官方许可](https://www.unicode.org/license.txt) · [使用条款](https://www.unicode.org/copyright.html) · [CPython 字表生成器](https://github.com/python/cpython/blob/v3.12.16/Tools/unicode/makeunicodedata.py) · [Raqm 字表来源](https://github.com/python-pillow/Pillow/blob/13.0.0/src/thirdparty/raqm/grapheme-data.h)
4. **FFmpeg 9.1 内部组件**　原声明已带 LGPL、IJG 及完整源包。补件将可从本次编译对象、头文件或模板追溯的 18 处 BSD、MIT 等许可注释整理为 16 段去重原文，逐项列文件和行号，便于二进制接收者阅读。头文件和模板按保守范围收录，未断言每个函数都进入二进制。对应源包 SHA-256 为 `1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433`。[官方源码包](https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz) · [Ogg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/oggdec.c) · [VVC](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/vvc/itx_1d.c) · [定点运算](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavutil/fixed_dsp.c)

## 图像、压缩和媒体组件

- `hpr/loading.py`、`hpr/decals.py` 通过 Pillow 进行 DDS、BC1 和 BC3 操作，封装与块处理使用项目代码及 zlib。保留 Pillow 13.0.0 许可汇编以及现有 IJG、FreeType 署名。当前发布清单未发现额外独立的商用贴图压缩器。Pillow 的 BCn 编码和解码来源可分别核对。[BcnEncode.c](https://github.com/python-pillow/Pillow/blob/13.0.0/src/libImaging/BcnEncode.c) · [BcnDecode.c](https://github.com/python-pillow/Pillow/blob/13.0.0/src/libImaging/BcnDecode.c) · [Pillow 许可](https://github.com/python-pillow/Pillow/blob/13.0.0/LICENSE)
- 保留 `licenses/Native/` 内 OpenSSL、libffi、Expat、zlib、SQLite、bzip2、liblzma 和 mpdecimal 的声明，以及 psutil 7.2.2 的许可。libffi 和 CPython 支持库使用声明来源的版本号，本轮未完成与上游全量发行物逐字节比对。[CPython 支持库来源](https://github.com/astral-sh/python-build-standalone/releases/tag/20261208) · [OpenSSL](https://github.com/openssl/openssl/blob/openssl-3.5.10/LICENSE.txt) · [psutil](https://github.com/giampaolo/psutil/blob/release-7.2.2/LICENSE)
- NumPy 2.3.5 采用本次构建的内置 LAPACK 方案，保留 `media-runtime/licenses/NumPy/` 全树，含 `LICENSES_bundled.txt`、lapack-lite、Dragon4、PocketFFT、随机数等各自的条款。若改用普通 wheel，须重新盘点实际携带的 BLAS 和编译器运行库。[NumPy 2.3.5](https://pypi.org/project/numpy/2.3.5/)
- PyAV 19.1.0 调用可独立替换的 FFmpeg 9.1 共享库。`engine/_internal/av/` 内应有 `avcodec-63.dll`、`avdevice-63.dll`、`avfilter-12.dll`、`avformat-63.dll`、`avutil-61.dll`、`swresample-7.dll`、`swscale-10.dll`，以及独立的 `dav1d.dll`。FFmpeg 内静态链接 zlib 1.4。保留 PyAV 作者表及 BSD-3-Clause、dav1d BSD-2-Clause 和 zlib 许可。[PyAV](https://github.com/PyAV-Org/PyAV/tree/v19.1.0) · [dav1d](https://code.videolan.org/videolan/dav1d/-/tree/1.5.5) · [zlib](https://github.com/madler/zlib/releases/tag/v1.4)
- 本次 FFmpeg 构建禁用 GPL、version3、nonfree 和自动探测，采用 LGPL 2.1 或更高版本。保留 `media-runtime/licenses/FFmpeg/` 全树、`source/` 中四份源码包及本次变更与配方、`rebuild/` 和 `README.md`。应允许用户自用修改和为调试修改而进行的逆向工程，允许兼容共享库替换。完整性校验用于发布核对，不应在正常运行时锁死原始 DLL 散列。公开提供下载时，建议在下载页及应用内均说明 FFmpeg 的使用、许可和对应源码位置。[FFmpeg 分发指引](https://ffmpeg.org/legal.html) · [随版本许可全文第 4、6 条](https://github.com/FFmpeg/FFmpeg/blob/n9.1/COPYING.LGPLv2.1) · [许可组合说明](https://github.com/FFmpeg/FFmpeg/blob/n9.1/LICENSE.md)
- `source/dav1d-conda/` 含配方附带的 GPL 构建脚本及其许可。保持这些材料完整。审核媒体库许可时应结合实际编译选项和已加载 DLL。只在来源档案里找到 GPL 文件，无法据此判断成品的七个 FFmpeg 库采用了 GPL 构建。

## 单独获取的组件和禁止混入的材料

- 系统前提为 .NET Framework 4.8、WebView2 Runtime、兼容的 Visual C++ v14 x64 运行库。H.264 编码依赖 Media Foundation。当前方案使用本机组件，缺失时引导从官方安装。不要从系统目录手工复制 DLL。[WebView2 分发说明](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) · [VC++ 官方运行库](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170) · [H.264 编码器](https://learn.microsoft.com/en-us/windows/win32/medfound/h-264-video-encoder)
- KB2j 解码和 BIK 编码使用本机单独取得的 RAD Video Tools。工具下载、安装或调用前告知使用者许可边界。成品不带 RAD 安装程序、已解包工具、Bink SDK、游戏播放器或游戏 DLL。
- 排除开发用 Python 环境、`hpr/` 源码目录、`node_modules/`、源映射、`tools/`、`tmp/`、测试和审核计划、`HPR Studio Dev.exe`、第三方研究副本。项目源码单独交付。`native/Engine.cs` 的 Python 回退仅在定义 `AUDIT` 时编译，正式宿主必须带 `engine/HprEngine.exe`。仓库根 `licenses/` 还记录开发期依赖，禁止整目录覆盖正式声明。
- 排除开发环境的 `av.libs`、`numpy.libs`、外部 FFmpeg、ffprobe、x264、x265、OpenH264、无关的 OpenBLAS 和其他额外编解码器。不要删掉成品许可目录内对应源码、构建配方和许可文字。
- 排除 `workspace/`、`backup/`、游戏和自定义素材、存档、用户配置、浏览器资料、SQLite 数据库、日志、测试证据、截图及生成的预览。用户另行收到的本机研究资料与证据须和公开包分开。应用与源码元数据均不赋予第三方商标、游戏内容或导入素材额外分发权。

## 本次结果和发布前复核

1. 复核时仓库根目录 `engine/` 共 126 个文件，大小及 SHA-256 均与 `run-307e52afd1ec/payload.json` 一致，无多余文件。该清单的 SHA-256 为 `17756a77f06c38cc2c1cfa666d0fbe550f7bd0c291460562b8933d39c749b0ed`。其中 84 项与 `tools/media-runtime/source/runtime-audit.json` 一致。与旧构建 `run-2f2caee966e0` 相比，`HprEngine.exe` 和 `_internal/base_library.zip` 摘要已改变，禁止跨构建混装。两份宿主 DLL 与 `tools/wv2/` 对应文件一致，四份补件源文件的 SHA-256 与装配脚本一致。已有 `self-test.json` 记录 `ok=true`、`alpha16=true`、`previewFrames=30`、`encoder=h264_mf` 和七个 FFmpeg 库的 LGPL 信息。
2. 此前装配记录显示基础声明树 85 个文件、84 条散列。加入四份补件后，`tmp/licensed-release/licenses/` 共 89 个文件、88 条散列、22 条主组件记录。Unicode 声明由 CPython 和 Pillow 共用。当时两次独立装配所得 `SHA256SUMS.txt` 的 SHA-256 均为 `bc1fe439770e75622ca5191cb78501eb9b200db22d4cf098736bbdb1f67756e1`。本轮只复核输入与命令，未重新装配或检查该输出。最终发布以当前成品解压后的 `--check` 为准。
3. 编译产物中发现四个 FFmpeg DLL 保留绝对构建路径片段，另有上游构建机路径信息。这些字符串只说明编译位置，不代表软件运行时访问那些目录。对外发布如需彻底去除路径，可使用中性构建目录重建，再重做清单和替换验证。不要直接改写二进制。
4. 仅将最终压缩包解压到新的空目录，再核对文件、来源、许可链接、未带出项及包的 SHA-256。隔离运行 `.\engine\HprEngine.exe --self-test`，检查七库许可、图像编解码和 H.264 回读。再用正式宿主检查首次启动、映射、预览、许可说明和缺少 RAD 时的提示。`media-runtime/rebuild/smoke.py` 用于含完整 Python 包的媒体目录，冻结版以引擎自检为准。最终压缩包和全新系统环境仍需由发布流程复验。

## 1.0.0 正式构建补记

以上 run-307e52afd1ec 为收尾前核对记录。候选构建 run-18636475c415 后修正了本地服务启动时的端口选择。最终使用 run-e9a3e93e40bf，payload.json 的 SHA-256 为 `e1489523697c26c39dbb7eaf708fafc409488554c6577173bdf8f52f7764a238`。重新创建 126 项引擎，检查 84 个媒体文件及全部 7 个 FFmpeg 共享库。引擎自检通过 16 位透明度和 30 帧 H.264 回读。宿主有九份 16–256 像素 Win32 图标帧，启动画面使用向量绘制。发行版排除审核接口。

本轮在 tmp/delivery-notices/licenses 重新装配和复核 89 个文件，SHA256SUMS.txt 的 SHA-256 仍为 `bc1fe439770e75622ca5191cb78501eb9b200db22d4cf098736bbdb1f67756e1`。压缩包按白名单装配，含运行包 233 项与独立源码包 292 项（新增本地服务测试）。以同次输出的 FILES-SHA256.txt、SOURCE-SHA256.txt 和 SHA256SUMS.txt 为准。完整命令见 [构建与分发](BUILD.md)。对项目根目录以外的副本，使用随包的逐项摘要文件验证，装配脚本的路径检查限于项目目录内。未在全新安装的 Windows 环境核验。
