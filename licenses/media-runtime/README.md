# HPR Studio 媒体运行时

这套 Windows x64 媒体组件使用 PyAV 19.1.0、FFmpeg 9.1 共享库和 dav1d 1.5.5。H.264 编码调用 Windows Media Foundation 的软件路径。运行时文件合计 17,339,226 字节。HPR Studio 的媒体操作还使用随应用提供的 CPython 3.12、NumPy 和 Pillow。系统需具备适用于 x64 的 Microsoft Visual C++ v14 运行库。[Microsoft 版本说明](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170)

## 使用和验证

- `runtime/av` 含 Python 模块、一个 CPython 扩展和八个 DLL。应用打包后可将 `av` 原样置于 Python 导入目录。包内 `_bundle.cp312-win_amd64.pyd` 所在目录也是这组 DLL 的位置。
- [第三方组件及许可](licenses/NOTICE.md) 列明各库的权利声明和使用边界。HPR Studio 此版本使用 FFmpeg 项目的动态库，按 GNU LGPL 2.1 或更高版本提供。[许可全文](licenses/FFmpeg/COPYING.LGPLv2.1)
- `source` 内含对应源码、配方、补丁、构建参数和散列。[从源码重建](source/BUILD.md) 可在目录副本离线执行，需事先准备六个小型构建输入。
- `rebuild/smoke.py` 只在内存生成亮度测试帧，编码并回读 30 帧 H.264，列出实际加载的媒体模块。不会打开游戏、调用 RAD 或写入游戏目录。安装了独立 CPython 3.12 x64 时，在本目录执行下列检查。桌面应用正常使用无需运行该脚本。

```powershell
py -3.12 -I -S -B .\rebuild\smoke.py .\runtime
```

如果应用已将包置于其他位置，可将最后一项改为实际包含 `av` 子目录的路径。脚本需能够从该处直接导入完整的 Python 模块。仅有由 PyInstaller 收集的二进制文件、而 Python 代码已封入归档时，需要从应用进程另行检查。

## 如何替换 FFmpeg 共享库

1. 退出 HPR Studio。保留一份完整的媒体运行时副本，单独测试新库。不要把第三方 DLL 放入游戏、系统目录或备份目录。
2. 找到包含 `_bundle.cp312-win_amd64.pyd` 的 `av` 目录。以自己构建或可信来源的兼容 x64 库整套替换下表七个文件，不改变库名。若更换 AV1 依赖，还须保证 `dav1d.dll` 导出接口兼容。
3. 对准备好的副本执行上面的检查。确认同目录下的七个库均可加载，H.264 编码和回读成功。再用该副本导入普通 MP4、播放并拖动预览，具备 RAD 工具时还可转换临时 BIK 做回读。出错时退出应用并换回留存的完整目录。

| 文件 | 作用 |
|---|---|
| `avcodec-63.dll` | 视频与音频编解码 |
| `avformat-63.dll` | 容器读写 |
| `avutil-61.dll` | 通用运行库 |
| `avfilter-12.dll` | 裁剪、旋转、帧率与音频滤镜 |
| `avdevice-63.dll` | PyAV 所需的设备接口 |
| `swresample-7.dll` | 音频重采样 |
| `swscale-10.dll` | 画面缩放和像素格式转换 |

库替换需要同一架构、兼容的已导出函数和数据结构，以及 HPR Studio 所用的编解码器和滤镜。编译选项及产品发布时的散列供定位问题，用户修改过的兼容库可有不同散列。已在隔离副本中用完全重新构建的七库替换，核对 1,131 项导出名称和序号，复测 H.264 编解码、BIKi 读取、转换及预览。

## 适用范围

- 验证系统为 Windows 10 x64，内部版本 19045。需要可工作的 [Microsoft H.264 编码器](https://learn.microsoft.com/en-us/windows/win32/medfound/h-264-video-encoder)。系统缺少 Media Foundation 时，H.264 代理或中间视频生成可能失败。应先核对系统媒体功能和诊断结果。
- BIKi 读取和常见容器导入使用随附库。需要 KB2j 解码或生成 BIK 时，另行使用本机的 RAD Video Tools。该工具及其许可不属于此组件。
- 已验证普通和竖屏视频、VFR 和旋转元数据，以及 10-bit HEVC 输入。输出按当前应用设置使用 8-bit YUV 4:2:0。HDR 色调映射、Dolby Vision 及受保护流媒体未纳入本次验证。
