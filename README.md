# HPR Studio

[![Download HPR Studio 1.2.1 for Windows x64](https://img.shields.io/badge/Download_for_Windows-x64%20%20%7C%20%20v1.2.1-ff943f?style=for-the-badge&labelColor=24272d)](https://github.com/EddiesFriend/HPR-Studio/releases/download/v1.2.1/HPR-Studio-v1.2.1-Windows-x64.zip)

**[下载 Windows x64 运行包 · ZIP · 44.1 MiB](https://github.com/EddiesFriend/HPR-Studio/releases/download/v1.2.1/HPR-Studio-v1.2.1-Windows-x64.zip)** · [Release notes / 版本说明](https://github.com/EddiesFriend/HPR-Studio/releases/tag/v1.2.1)

Extract the entire ZIP, then run **HPR Studio.exe**. 完整解压后双击 **HPR Studio.exe**。

A desktop asset editor for the PC edition of **Need for Speed Hot Pursuit Remastered**. Preview your own artwork in context, review every affected file, and undo changes from local history.

[English guide](USER_GUIDE_EN.md) · [中文使用说明](USER_GUIDE.md) · [Changelog](RELEASE_NOTES.md) · [Build on Windows](docs/BUILD.md) · [MIT](LICENSE)

## What you can edit

| Library | Workflow |
| --- | --- |
| Decals | Import a transparent image and prepare the artwork, mask, thumbnail and linked selection icon together. |
| Loading screens | Search by event or location, inspect shared slots and assign images by ID or shuffle a folder of images across a filtered selection. |
| Bink videos | Preview menu and startup clips, choose the Standard or 4K folder, trim and frame your video, then review the converted file. |
| Dashboard Designer | Add a background, restyle the dial, change the needle or indicators and simulate a drive before staging edits for selected scenes. |

Loading screens and videos use their numeric IDs so titles stay accurate after replacement. Add your own names and tags when helpful. You can save several sets of edits, compare versions and queue an application for when the game exits.

### Dashboard Designer

![Dashboard Designer in HPR Studio / 仪表盘设计器](docs/dashboard.png)

Press **Alt + 6**, choose **Background → Add background**, then drag your artwork into place. **Ctrl + scroll** resizes the artwork. You can also start with **Sunset**, **Alpine** or **Aurora**, generated locally. Try **Accelerate** to check the moving needle and readability. Save your editable design locally, then stage the scenes you want. Review the file list in **Pending** before applying. The game draws speed, gear and mileage text. [Dashboard guide](USER_GUIDE_EN.md#dashboard-designer) · [Resource mapping](research/dashboard/FORMAT.md)

### Image quality and dashboard colours

Select **Standard**, **1440p** or **4K** when importing or shuffling loading screens. Standard uses improved block compression at the original size. The two higher settings use uncompressed BGRA8 and require about 14 or 32 MiB per image, plus history and backups. For a 1440p display try 1440p first. Decals have smoother transparent edges at their existing sizes.

Picking a needle colour in a supported scene switches off the normal team tint for that part. Speed and mileage support normal colours and opacity. Set the top speed warning and gear colours independently using the team default or six game colours. Adjust the font, size and position of each readout on verified PC build 10351285. The game decides when to trigger the warning. New dashboard artwork stays in the workspace at source quality.

### Getting started

- **Windows users** · Extract the entire Windows x64 ZIP to a writable local folder outside the game. Launch `HPR Studio.exe`, check your game path and inspect the backup page. On first review, **Enable on-demand & review** protects detected saves and settings. Studio saves and verifies each affected game file just before the first write. To capture the whole installation, choose **Full backup** before setup.
- **Cloned this repository?** This is the source tree. Follow the [Windows build instructions](docs/BUILD.md) for the WebView2 host, Vue frontend, Python engine and media runtime. The GitHub source ZIP does not include a runnable app.
- **Video conversion** uses [RAD Video Tools](https://www.radgametools.com/bnkdown.htm), obtained separately. If needed, Studio offers one-time setup on your first import. You can skip it and enable it later in Settings. Your media stays local.

## 中文简介

HPR Studio 用于管理《极品飞车 14 热力追踪 重制版》PC 版的车贴、赛事加载图、背景视频和驾驶仪表盘。可从透明图生成车贴及关联图标，按赛事条件批量分配加载图，也可以分别替换普通与 4K 目录中的视频。素材库默认显示加载图和视频的数字 ID，保留赛事、场景和个人标注。

按 **Alt + 6** 打开[仪表盘设计器](USER_GUIDE.md#仪表盘设计器)。选「自定义背景 → 添加背景」，拖动图片，按住 **Ctrl** 滚动滚轮调整大小。也可直接用工作室本地生成的「落日」「冰峰」或「极光」。分别调整边框、转速刻度与数字、指针和状态图标，用「模拟加速」检查读数是否清晰。保存设计草稿后，按场景生成待用版本。车速、挡位和里程文字由游戏动态绘制。

首次使用请核对游戏目录。生成待用版本后，点「检查并应用」，选择「启用按需备份并检查」。工作室会先保护找到的存档和配置，再在首次写入各个素材前保存并校验当时的内容。也可在首次启用前选择「完整备份」。核对共享范围后再确认应用。请勿分享运行后的工作目录。

**加载图画质**　单张、批量和随机导入可选「标准」、1440p 或 4K。标准档改进了压缩和缩放，纹理仍为 2 MiB。高清档使用 BGRA8，每张约 14 或 32 MiB，另需为备份和历史留空间。1440p 屏幕优先试 1440p。车贴在原尺寸下改善透明边缘。

**仪表盘配色**　在已验证的 PC 版本 10351285 对应场景，指针选色自动关闭常态叠色。可调车速及里程的常态颜色和不透明度，极速提示和挡位可各自跟随阵营或选六种游戏色。三项读数均可选字形、调字号和位置。变色时机由游戏决定。新导入仪表图片单独保存原图。升级时请关闭旧版程序，保留整个 `workspace` 和 `backup`。

普通玩家请用页面顶部的[下载按钮](https://github.com/EddiesFriend/HPR-Studio/releases/download/v1.2.1/HPR-Studio-v1.2.1-Windows-x64.zip)。GitHub 的 **Code → Download ZIP** 只提供源码。自行构建请阅读[构建与分发](docs/BUILD.md)。视频转换依赖单独获取的 RAD Video Tools。首次导入视频时可按提示获取、选择已有工具或跳过。

## Scope and licensing

HPR Studio edits local assets. It does not patch the game executable or inject code into the running game. Treat event and playback associations as version-dependent. Only a subset has been verified in-game. See [integrity checks](docs/INTEGRITY_AUDIT.md) and [runtime notes](docs/RUNTIME_NOTICES.md).

HPR Studio's own code is released under the [MIT License](LICENSE). [Third-party components](licenses/THIRD-PARTY-NOTICES.md) retain their respective licenses. Game files, artwork, saves, personal workspaces and RAD tools are excluded. This is an independent community project with no affiliation to EA, Criterion or RAD Game Tools.
