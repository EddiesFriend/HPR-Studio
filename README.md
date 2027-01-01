# HPR Studio

[![Download HPR Studio 1.1.1 for Windows x64](https://img.shields.io/badge/Download_for_Windows-x64%20%20%7C%20%20v1.1.1-ff943f?style=for-the-badge&labelColor=24272d)](https://github.com/EddiesFriend/HPR-Studio/releases/download/v1.1.1/HPR-Studio-v1.1.1-Windows-x64.zip)

**[下载 Windows x64 运行包 · ZIP · 44 MB](https://github.com/EddiesFriend/HPR-Studio/releases/download/v1.1.1/HPR-Studio-v1.1.1-Windows-x64.zip)** · [Release notes / 版本说明](https://github.com/EddiesFriend/HPR-Studio/releases/tag/v1.1.1)

Extract the entire ZIP, then run **HPR Studio.exe**. 完整解压后双击 **HPR Studio.exe**。

A desktop asset editor for the PC edition of **Need for Speed Hot Pursuit Remastered**. Preview your own artwork in context, review every affected file, and undo changes from local history.

[English guide](USER_GUIDE_EN.md) · [中文使用说明](USER_GUIDE.md) · [Changelog](RELEASE_NOTES.md) · [Build on Windows](docs/BUILD.md) · [MIT](LICENSE)

## What you can edit

| Library | Workflow |
| --- | --- |
| Decals | Import a transparent image and prepare the artwork, mask, thumbnail and linked selection icon together. |
| Loading screens | Search by event or location, inspect shared slots and assign images by ID or shuffle a folder of images across a filtered selection. |
| Bink videos | Preview menu and startup clips, choose the Standard or 4K folder, trim and frame your video, then review the converted file. |

Loading screens and videos use their numeric IDs so titles stay accurate after replacement. Add your own names and tags when helpful. You can save several sets of edits, compare versions and queue an application for when the game exits.

### Getting started

- **Windows users** · Extract the entire Windows x64 ZIP to a writable local folder outside the game. Launch `HPR Studio.exe`, check your game path and inspect the backup page. A verified backup is required before writing. It preserves your existing edits.
- **Cloned this repository?** This is the source tree. Follow the [Windows build instructions](docs/BUILD.md) for the WebView2 host, Vue frontend, Python engine and media runtime. The GitHub source ZIP does not include a runnable app.
- **Video conversion** uses [RAD Video Tools](https://www.radgametools.com/bnkdown.htm), obtained separately. If needed, Studio offers one-time setup on your first import. You can skip it and enable it later in Settings. Your media stays local.

## 中文简介

HPR Studio 用于管理《极品飞车 14 热力追踪 重制版》PC 版的车贴、赛事加载图和背景视频。可从透明图生成车贴及关联图标，按赛事条件批量分配加载图，也可以分别替换普通与 4K 目录中的视频。素材库默认显示加载图和视频的数字 ID，保留赛事、场景和个人标注。

首次使用请先核对游戏目录和备份。生成待用版本后，检查所有共用该素材的赛事，再确认应用。首次接管备份保留当时已有的修改。请勿分享运行后的工作目录。

普通玩家请用页面顶部的[下载按钮](https://github.com/EddiesFriend/HPR-Studio/releases/download/v1.1.1/HPR-Studio-v1.1.1-Windows-x64.zip)。GitHub 的 **Code → Download ZIP** 只提供源码。自行构建请阅读[构建与分发](docs/BUILD.md)。视频转换依赖单独获取的 RAD Video Tools。首次导入视频时可按提示获取、选择已有工具或跳过。

## Scope and licensing

HPR Studio edits local assets. It does not patch the game executable or inject code into the running game. Treat event and playback associations as version-dependent. Only a subset has been verified in-game. See [integrity checks](docs/INTEGRITY_AUDIT.md) and [runtime notes](docs/RUNTIME_NOTICES.md).

HPR Studio's own code is released under the [MIT License](LICENSE). [Third-party components](licenses/THIRD-PARTY-NOTICES.md) retain their respective licenses. Game files, artwork, saves, personal workspaces and RAD tools are excluded. This is an independent community project with no affiliation to EA, Criterion or RAD Game Tools.
