# 媒体组件的署名、许可证与源码

HPR Studio 的此版媒体组件使用 FFmpeg 9.1 动态库，适用 GNU Lesser General Public License 2.1 或更高版本。FFmpeg 版权归各自作者与贡献者所有。许可全文见 [COPYING.LGPLv2.1](FFmpeg/COPYING.LGPLv2.1)，具体源文件声明见 [原始代码包](../source/ffmpeg-9.1.tar.xz)。[FFmpeg 官方许可说明](https://ffmpeg.org/legal.html)

本包在 FFmpeg 配置中关闭 GPL、version3 和 nonfree，使用 Windows Media Foundation 的 H.264 编码路径。FFmpeg 对外提供的七个库均为可替换的共享库。用户可为自用修改，亦可为调试对库所作的修改进行逆向工程。此处不限制相应开源许可证另行授予的任何权利。[LGPL 2.1 全文及第 4、6 节](https://github.com/FFmpeg/FFmpeg/blob/n9.1/COPYING.LGPLv2.1)

## 组件明细

| 组件 | 对应来源及变更 | 本包许可文本 |
|---|---|---|
| FFmpeg 9.1 | [官方发布](https://ffmpeg.org/download.html)。仅适配本地化 MSVC 标识检测。全部差异见 [msvc-localization.patch](../source/msvc-localization.patch)。未改内置解码器、编码器或许可选择逻辑。 | [GNU LGPL 2.1+](FFmpeg/COPYING.LGPLv2.1) 和 [项目说明](FFmpeg/LICENSE.md) |
| PyAV 19.1.0 | [conda-forge win-64](https://anaconda.org/conda-forge/av) 的 CPython 3.12 构建。保留 [上游源码](../source/av-19.1.0.tar.gz) 和 [配方及其两个补丁](../source/av-conda/recipe/recipe.yaml)。 | [BSD 3-Clause](PyAV/LICENSE.txt) 和 [作者列表](PyAV/AUTHORS.rst) |
| dav1d 1.5.5 | [VideoLAN 项目](https://code.videolan.org/videolan/dav1d/-/tree/1.5.5) 的 AV1 解码器，使用 [conda-forge 发行的 libdav1d7](https://anaconda.org/conda-forge/libdav1d7)。未修改 DLL，保留 [源码](../source/dav1d-1.5.5.tar.gz) 和 [配方](../source/dav1d-conda/recipe/recipe.yaml)。 | [BSD 2-Clause](dav1d/COPYING) |
| zlib 1.4 | [上游发布](https://github.com/madler/zlib/releases/tag/v1.4)。从 [对应源码](../source/zlib-1.4.tar.gz) 编译并静态链接至 FFmpeg。未修改 zlib 源码。 | [zlib License](zlib/LICENSE) 和 [README](zlib/README) |
| NumPy 2.3.5 | [上游 PyPI 源码](https://pypi.org/project/numpy/2.3.5/) 自行编译，使用内置 LAPACK。未附带 OpenBLAS 或 Microsoft 运行库。 | [BSD 3-Clause](NumPy/LICENSE.txt) 和 [内置组件](NumPy/LICENSES_bundled.txt) |

NumPy 内部组件包括 [lapack-lite](NumPy/numpy/linalg/lapack_lite/LICENSE.txt)、[Dragon4](NumPy/numpy/_core/src/multiarray/dragon4-LICENSE.txt)、[libdivide](NumPy/numpy/_core/include/numpy/libdivide/LICENSE.txt)、[PocketFFT](NumPy/numpy/fft/pocketfft/LICENSE.md)、[随机模块](NumPy/numpy/random/LICENSE.md)、[掩码数组](NumPy/numpy/ma/LICENSE) 和 [pythoncapi-compat](NumPy/numpy/_core/src/common/pythoncapi-compat/COPYING)。Windows C++ 系统运行库要求参见 [Microsoft 部署说明](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170)。

This software is based in part on the work of the Independent JPEG Group.

FFmpeg 9.1 中的 `libavcodec/jfdctfst.c`、`libavcodec/jfdctint_template.c`、`libavcodec/jrevdct.c` 保持发布包内容，未增删或改动。见 [IJG 版权和许可声明](FFmpeg/IJG-notices.txt)。

第三方构建配方的条款分别见 [PyAV 配方](../source/av-conda/recipe/recipe-scripts-license.txt) 和 [dav1d 配方](../source/dav1d-conda/recipe/recipe-scripts-license.txt)。后者附有独立的 ARM64 构建辅助脚本 `gas-preprocessor.pl`，该脚本按 [GPL 2 或更高版本](../source/dav1d-conda/recipe/COPYING.GPLv2) 提供。Windows x64 构建未使用它。FFmpeg 原始源码包亦含可选组件及其条款。实际动态库的构建选择见 [编译配置](../source/toolchain.json)。

## 使用边界

Windows 的 Media Foundation 和系统编解码组件由 Windows 提供。Bink 2 的导入、播放代理制作和 BIK 输出需要本机另行取得且授权可用的 RAD Video Tools。本目录不含 RAD 程序、游戏 DLL、游戏素材、系统 FFmpeg 命令行程序、原 PyPI 轮子的 av.libs 或额外 H.264/HEVC 第三方编码库。

本说明覆盖所列媒体组件。它不代替对应用整体、发布地区的专利许可、操作系统组件或外部工具使用条件的评估。FFmpeg 项目对专利另有[专项说明](https://ffmpeg.org/legal.html)。

同一资料目录内提供[重建说明](../source/BUILD.md)及完整上游源码和配方。替换动态库的方法见 [使用说明](../README.md)。

[FFmpeg 内部组件的其他许可和署名](FFmpeg/ADDITIONAL-NOTICES-9.1.txt) 随本目录提供。
