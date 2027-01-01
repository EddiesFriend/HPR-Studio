# 从对应源码重建媒体运行时

## 已验证的构建环境

Windows x64、64 位 CPython 3.12、Visual Studio C++ 工具集 14.50.35717、Windows SDK 10.0.26100.0、Git for Windows 2.45.2 和支持 zstd 的 bsdtar。构建脚本使用本机已有工具。无需向当前 Python 环境安装包，也不会修改系统环境变量。

[完整输入清单](public-inputs.json) 固定 10 个下载对象的 SHA-256、大小与 HTTPS 地址。4 个上游源码压缩包随本目录提供，另外 6 个构建输入来自 conda-forge 和 MSYS2。六个输入分别为 PyAV 包、dav1d DLL 包和开发包、GNU Make、NASM 及 pkgconf。未附带编译器和包管理器，未使用系统 FFmpeg 可执行程序来构建或执行该运行时。

## 在新目录运行

保留 `source` 和 `rebuild` 两个同级目录。下列 PowerShell 命令从它们的父目录执行。目标工作目录须为尚不存在的短路径。若存在同名目录，改用新的路径。不要选用游戏目录或备份目录。

```powershell
py -3.12 -B .\rebuild\rebuild.py .\build-x64 -j 4
py -3.12 -I -S -B .\rebuild\smoke.py .\build-x64\tools\media-runtime\runtime
```

已保存六个外部输入文件时，可以完全离线重建。六个文件直接放在同一目录内，文件名与输入清单的 URL 末段一致。

```powershell
py -3.12 -B .\rebuild\rebuild.py .\build-offline --offline --inputs .\inputs -j 4
```

`--offline` 下任何缺件或散列不符都会终止。普通模式只从清单获取缺失的构建输入。脚本在新的构建目录中创建 `tmp/media-runtime`、`evidence/media-runtime` 和 `tools/media-runtime`。最终 DLL 在该目录下的 `tools/media-runtime/runtime/av` 内。构建失败时可检查 `tmp/media-runtime` 下的 `zlib-av1.log`、`configure-av1.log` 和 `compile-av1.log`。这些日志可能含有本机路径，无需随产品发布。

## 构建过程与差异

1. [sources.py](../rebuild/sources.py) 逐文件校验压缩包。下载只使用 HTTPS，设有逐文件体积上限。匹配散列只说明与固定输入一致。
2. [prepare.py](../rebuild/prepare.py) 从 conda-forge 包提取 PyAV 与 dav1d 的 x64 文件，并校验包内文件清单。PyAV 的 CPython 3.12 扩展、dav1d DLL 采用既有构建产物。它们的对应源码、conda 配方、补丁和版本信息也在本目录。仅临时 dev 包中 `dav1d.pc` 的前缀改为相对路径。
3. [build.py](../rebuild/build.py) 用 MSVC 编译 zlib 1.4，并把它作为静态依赖提供给从源码构建的 FFmpeg 9.1。本次调整日期为 2027 年 1 月 1 日（本机构建日期），仅在 `configure-local` 中应用[本地化识别差异](msvc-localization.patch)，解决中文 MSVC 输出不以 Microsoft 开头的问题。原始压缩包未改动。
4. [实际参数](toolchain.json) 和 [FFmpeg 库自报信息](runtime-audit.json) 可用于复核构建。禁用 GPL、version3、nonfree、网络、自动引入外部库、程序和硬件加速解码。文件协议、Bink 1 解码、Media Foundation 编码、AAC 音频和选定滤镜按需保留。dav1d 通过 DLL 提供 AV1 解码。上游参考见 [FFmpeg 的 Windows 构建资料](https://ffmpeg.org/platform.html)。
5. 构建脚本会检查选项，再将七个 FFmpeg DLL 和 dav1d.dll 放在 PyAV 扩展旁。FFmpeg 按 Windows 动态库形式供应用调用，库名保留上游命名。构建依赖与运行时分开。

该流程重建 FFmpeg 和 zlib，复用经过校验的 conda-forge PyAV 和 dav1d 二进制文件。需要从源码重编译后两者时，可参考 [PyAV 配方](av-conda/recipe/recipe.yaml) 及 [dav1d 配方](dav1d-conda/recipe/recipe.yaml)。本验证没有从源码重编译这两个 conda 包。不同构建生成的 DLL 散列可能不同，请比较架构、导出接口、配置和实际行为。

需要研究或调整 FFmpeg 源码时，可以在新工作目录运行 `sources.py`、`prepare.py`，编辑 `tmp/media-runtime/ffmpeg-9.1-av1` 中所需源文件，再从同一工作目录运行 `build.py all -j 4`。自定义修改建议保留单独补丁和日期。不要将改动后的 DLL 混作本次发布的校验样本。
