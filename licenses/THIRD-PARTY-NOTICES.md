# HPR Studio 第三方组件说明

本说明适用于 HPR Studio 的 Windows x64 版。相对路径从本目录开始。[组件清单](components.json) 记录版本与来源，[文件校验清单](SHA256SUMS.txt) 提供本目录资料的 SHA-256 校验值。各组件的权利归相应权利人所有，使用和分发时请遵守各自条款。

## 音视频与数组处理

HPR Studio 使用 FFmpeg 9.1 动态库，适用 GNU LGPL 第 2.1 版或更高版本。保留以兼容版本替换这些库、为自用修改以及为调试相关修改进行逆向工程的权利。对应源码和构建资料随本程序提供。[FFmpeg 项目](https://ffmpeg.org/legal.html) · [许可全文](media-runtime/licenses/FFmpeg/COPYING.LGPLv2.1) · [源码压缩包](media-runtime/source/ffmpeg-9.1.tar.xz) · [构建变更](media-runtime/source/msvc-localization.patch) · [重建方法](media-runtime/source/BUILD.md) · [DLL 替换方法](media-runtime/README.md)

| 组件 | 本版用途 | 署名与许可 |
|---|---|---|
| PyAV 19.1.0 | 调用 FFmpeg 的 Python 接口 | [许可](media-runtime/licenses/PyAV/LICENSE.txt) · [作者](media-runtime/licenses/PyAV/AUTHORS.rst) |
| dav1d 1.5.5 | AV1 解码 | [许可](media-runtime/licenses/dav1d/COPYING) |
| zlib 1.4 | 压缩与解压 | [许可](media-runtime/licenses/zlib/LICENSE) |
| NumPy 2.3.5 | 图像和数组运算，采用内置线性代数实现 | [许可](media-runtime/licenses/NumPy/LICENSE.txt) · [内置组件](media-runtime/licenses/NumPy/LICENSES_bundled.txt) |

各库的版本来源、构建选择、相应条款和其他署名见[媒体组件明细](media-runtime/licenses/NOTICE.md)。

## Python 与图像处理

| 组件 | 本版用途 | 署名与许可 |
|---|---|---|
| [CPython 3.12.16](https://docs.python.org/3.12/license.html) | 运行后台逻辑。选取所需模块并打包，未自行修改解释器源码 | [Python 许可及内附声明](CPython/LICENSE.txt) |
| [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/) | 图像解码、转换和预览 | [Pillow 及其内置库](Python/pillow/LICENSE) |
| [psutil 7.2.2](https://pypi.org/project/psutil/7.2.2/) | 进程状态和系统信息 | [许可](Python/psutil/LICENSE) |
| [PyInstaller 6.22.3](https://pyinstaller.org/en/stable/license.html) | 应用引导程序 | [许可及例外](Python/pyinstaller/COPYING.txt) |

Copyright © 2001–2023 Python Software Foundation. All Rights Reserved.

This software is based in part on the work of the Independent JPEG Group.

This software is based in part on the work of the FreeType Team. [The FreeType Project](https://freetype.org/) retains its rights in that work.

CPython 的相关原生依赖包括 [OpenSSL](Native/OpenSSL-3.5.10/LICENSE.txt)、[libffi](Native/libffi-3.8.3/LICENSE)、[Expat](Native/Expat-2.9.0/COPYING)、[zlib](Native/zlib-1.4/LICENSE)、[SQLite](Native/CPython-support-20261208/LICENSE.sqlite.txt)、[bzip2](Native/CPython-support-20261208/LICENSE.bzip2.txt)、[liblzma](Native/CPython-support-20261208/LICENSE.liblzma.txt) 和 [mpdecimal](Native/CPython-support-20261208/LICENSE.mpdecimal.txt)。

其中 libffi 和 CPython 支持库的版本号标识所附声明的来源。未逐字节核实它们与[上游完整发行归档](https://github.com/astral-sh/python-build-standalone/releases/tag/20261208)的对应关系。

## 桌面界面

| 组件 | 本版用途 | 署名与许可 |
|---|---|---|
| [Microsoft.Web.WebView2 1.0.4258.31](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4258.31) | 桌面宿主的 Core 与 x64 Loader | [许可](WebView2/LICENSE.txt) · [第三方声明](WebView2/NOTICE.txt) |
| [Vue 3.5.48](https://www.npmjs.com/package/vue/v/3.5.48) | 界面状态和渲染 | [Vue](Web/vue/LICENSE) · [reactivity](Web/@vue/reactivity/LICENSE) · [runtime-core](Web/@vue/runtime-core/LICENSE) · [runtime-dom](Web/@vue/runtime-dom/LICENSE) · [shared](Web/@vue/shared/LICENSE) |
| [Lucide Vue Next 0.544.0](https://www.npmjs.com/package/lucide-vue-next/v/0.544.0) | 界面图标，包含部分 Feather 作品 | [ISC 与 MIT 许可](Web/lucide-vue-next/LICENSE) |
| [Vite 7.3.8](https://www.npmjs.com/package/vite/v/7.3.8) | 前端构建与辅助代码 | [许可合集](Web/vite/LICENSE.md) |

## 单独提供的工具和系统组件

桌面宿主依赖 Windows 的 .NET Framework 和 [WebView2 Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)。后台需要兼容的 [Microsoft Visual C++ v14 x64 运行库](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170)，H.264 编码由 [Windows Media Foundation](https://learn.microsoft.com/en-us/windows/win32/medfound/h-264-video-encoder) 提供。

KB2j 解码和 BIK 编码需要本机单独取得的 [RAD Video Tools](https://www.radgametools.com/bnkdown.htm)。发行包不附带该工具、Bink SDK、游戏 DLL 或外部 FFmpeg 命令行程序。商业使用 Bink 编码器须另获许可。[RAD 官方说明](https://www.radgametools.com/binkfaq.htm)

本说明仅列出第三方组件。游戏、导入素材及相关商标的权利由各权利人保留。

## 补充署名与许可

- [CPython 第三方许可附录](CPython/INCORPORATED-3.12.16.txt) · [来源](https://github.com/python/cpython/blob/v3.12.16/Doc/license.rst#L298)
- [Pillow 内置 Raqm 的 MIT 许可](Python/pillow/RAQM-13.0.0.txt) · [来源](https://github.com/python-pillow/Pillow/blob/13.0.0/src/thirdparty/raqm/COPYING)
- [CPython 与 Raqm 的 Unicode 数据许可](CPython/UNICODE-LICENSE-V3.txt) · [来源](https://www.unicode.org/license.txt)
- [FFmpeg 内部组件的补充署名与许可](media-runtime/licenses/FFmpeg/ADDITIONAL-NOTICES-9.1.txt) · [来源](https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz)
