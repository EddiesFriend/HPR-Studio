# HPR Studio

[![Download HPR Studio 1.3.3 for Windows x64](https://img.shields.io/badge/Download_for_Windows-x64%20%20%7C%20%20v1.3.3-ff943f?style=for-the-badge&labelColor=24272d)](https://github.com/EddiesFriend/HPR-Studio/releases/download/v1.3.3/HPR-Studio-v1.3.3-Windows-x64.zip)

**[下载 Windows x64 运行包 · ZIP · 44.4 MiB](https://github.com/EddiesFriend/HPR-Studio/releases/download/v1.3.3/HPR-Studio-v1.3.3-Windows-x64.zip)** · [Release notes / 版本说明](https://github.com/EddiesFriend/HPR-Studio/releases/tag/v1.3.3)

Extract the entire ZIP, then run **HPR Studio.exe**. 完整解压后双击 **HPR Studio.exe**。

A desktop asset editor for the PC edition of **Need for Speed Hot Pursuit Remastered**. Preview your own artwork in context, review every affected file, and undo changes from local history.

[English guide](USER_GUIDE_EN.md) · [中文使用说明](USER_GUIDE.md) · [Changelog](RELEASE_NOTES.md) · [Build on Windows](docs/BUILD.md) · [MIT](LICENSE)

## What you can edit

| Library | Workflow |
| --- | --- |
| Decals | Import a transparent image and prepare the artwork, mask, thumbnail and linked selection icon together. |
| Loading screens | Search by event or location, inspect shared slots and assign images by ID or shuffle a folder of images across a filtered selection. |
| Bink videos | Preview menu and startup clips, choose the Standard or 4K folder, trim and frame your video, then review the converted file. |
| HUD Designer · Alt + 6 | Edit gauges, equipment slots, minimap, score, race information and mirror trim. Check one section or simulate a full drive. |
| License Plate Designer · Alt + 7 | Pick one of 44 templates. Customize the lettering, artwork, holder and fit. Review which cars share the result. |
| Creative sharing · Alt + 8 | Exchange editable HUD, plate and decal designs in one local `.hprpack`. Review on your own game before staging. |

Loading screens and videos use their numeric IDs so titles stay accurate after replacement. Add your own names and tags when helpful. You can save several sets of edits, compare versions and queue an application for when the game exits.

### HUD Designer

Select **Equipment → Labels → Icons** to try the six built-in pictograms. Pick an individual icon to upload your own artwork. The four counters and cooldowns stay live. Other sections let you adjust navigation markers and road stripes, score and race panels, and the mirror rim without covering the rear view.

New Chinese, US and Japanese designs keep their proportions on both short and wide mounts. Choose single or double-row yellow plates, switch a Japanese region between four vehicle classes, or try one of ten US designs. Existing drafts and packs keep their earlier layout. Use **1.3.3 or later** to exchange designs using the new plate fit.

Short plates are shared across models, including some traffic cars. Long plates can target specific model files, but the game may reuse their texture IDs. Only share artwork you can distribute. Packs exclude saves and full vehicle wrap placements. [Plate guide](USER_GUIDE_EN.md#license-plate-designer) · [Sharing guide](USER_GUIDE_EN.md#creative-sharing)

#### Gauges

![Dashboard Designer in HPR Studio / 仪表盘设计器](docs/dashboard.png)

Press **Alt + 6**, choose **Background → Add background**, then drag your artwork into place. **Ctrl + scroll** resizes the artwork. You can also start with **Sunset**, **Alpine** or **Aurora**, generated locally. Try **Accelerate** to check the moving needle and readability. Save your editable design locally, then stage the scenes you want. Review the file list in **Pending** before applying. The game draws speed, gear and mileage text. [Dashboard guide](USER_GUIDE_EN.md#hud-designer) · [Resource mapping](research/dashboard/FORMAT.md)

### Automatic loading-screen quality and dashboard readouts

**Auto** considers visible detail after cropping and the game resolution. It chooses Standard (2 MiB), 1440p (14.06 MiB) or 4K (31.64 MiB) for each loading screen. Review space, keep target formats or override one image or a whole batch without shuffling the assignments.

Choose separate speed, gear and mileage fonts. Preview the five built-in styles using glyphs from your local game. Combine both English fonts with one other family per dashboard. Gear and top speed accept independent six-digit HEX colours. The editor appends dedicated entries for custom alerts, leaving the game's existing colours intact. Choose from 20 built-in colours or select a nearby one if your palette is incompatible. The game keeps its own warning threshold. Local style editing requires a supported PC layout (build 10351285).

### Getting started

- **Windows users** · Extract the entire Windows x64 ZIP to a writable local folder outside the game. Launch `HPR Studio.exe`, check your game path and inspect the backup page. On first review, **Enable on-demand & review** protects detected saves and settings. Studio saves and verifies each affected game file just before the first write. To capture the whole installation, choose **Full backup** before setup.
- **Cloned this repository?** This is the source tree. Follow the [Windows build instructions](docs/BUILD.md) for the WebView2 host, Vue frontend, Python engine and media runtime. The GitHub source ZIP does not include a runnable app.
- **Video conversion** uses [RAD Video Tools](https://www.radgametools.com/bnkdown.htm), obtained separately. If needed, Studio offers one-time setup on your first import. You can skip it and enable it later in Settings. Your media stays local.

## 中文简介

HPR Studio 用于管理《极品飞车 14 热力追踪 重制版》PC 版的车贴、赛事加载图、背景视频、驾驶界面和车牌。可从透明图生成车贴及关联图标，按赛事条件批量分配加载图，也可以分别替换普通与 4K 目录中的视频。素材库默认显示加载图和视频的数字 ID，保留赛事、场景和个人标注。

**Alt + 6** 打开[驾驶界面设计器](USER_GUIDE.md#驾驶界面设计器)。在「武器栏 → 装备标识 → 图标」中选择装备，即可单独上传图案。原有次数与冷却继续显示。也可以调整地图标记与道路条纹、赏金与赛事面板、后视镜外沿。

**Alt + 7** 打开[车牌设计器](USER_GUIDE.md#车牌设计器)。从 44 款模板中选一款，修改号码、地区和图片。中、美、日新版牌面默认按真实比例居中，支持调整支架颜色、缩放和位置。新增单行和双行黄牌，日本地区可搭配四种号牌类型。旧稿和旧分享包保留原排版。交换新版车牌请双方使用 1.3.3 或更新版本。

短牌按材质共享，长牌可选车型文件，同场时可能共用纹理。

**Alt + 8** 打开[创意分享](USER_GUIDE.md#创意分享)。保存设计后，将驾驶界面、车牌及车贴导出为 `.hprpack`。只分享自己有权分发的图片。接收方可先预览，再生成待用版本。包内不含存档中的整车涂装布局。

**仪表盘**　选「自定义背景 → 添加背景」，拖动图片，按住 **Ctrl** 滚动滚轮调整大小。也可直接用工作室本地生成的「落日」「冰峰」或「极光」。分别调整边框、转速刻度与数字、指针和状态图标，用「模拟加速」检查读数是否清晰。保存设计草稿后，按场景生成待用版本。车速、挡位和里程文字由游戏动态绘制。

首次使用请核对游戏目录。生成待用版本后，点「检查并应用」，选择「启用按需备份并检查」。工作室会先保护找到的存档和配置，再在首次写入各个素材前保存并校验当时的内容。也可在首次启用前选择「完整备份」。核对共享范围后再确认应用。请勿分享运行后的工作目录。

**自动推荐画质**　按裁剪后可见细节和游戏分辨率，逐张推荐标准（2 MiB）、1440p（14.06 MiB）或 4K（31.64 MiB）。可预览空间占用、沿用各自规格，也能统一指定或逐张调整。改画质会保留随机配对。

**仪表盘读数**　车速、挡位和里程可各自切换游戏内置字形，或跟随游戏语言。预览从本机游戏读取五种字形。两款英文字体可与一种非英文字体混用。挡位与极速提示可分别设置六位 HEX。自选极速色会追加为独立颜色，保留已有公共色。色表不兼容时可改选 20 种内置色或使用相近色。触发与恢复由游戏控制。样式编辑限已验证的 PC 版本 10351285 对应布局。升级时请关闭旧版，保留整个 `workspace` 和 `backup`。

普通玩家请用页面顶部的[下载按钮](https://github.com/EddiesFriend/HPR-Studio/releases/download/v1.3.3/HPR-Studio-v1.3.3-Windows-x64.zip)。GitHub 的 **Code → Download ZIP** 只提供源码。自行构建请阅读[构建与分发](docs/BUILD.md)。视频转换依赖单独获取的 RAD Video Tools。首次导入视频时可按提示获取、选择已有工具或跳过。

## Scope and licensing

HPR Studio edits local assets. It does not patch the game executable or inject code into the running game. Treat event and playback associations as version-dependent. Only a subset has been verified in-game. See [integrity checks](docs/INTEGRITY_AUDIT.md) and [runtime notes](docs/RUNTIME_NOTICES.md).

HPR Studio's own code is released under the [MIT License](LICENSE). [Third-party components](licenses/THIRD-PARTY-NOTICES.md) retain their respective licenses. Game files, artwork, saves, personal workspaces and RAD tools are excluded. This is an independent community project with no affiliation to EA, Criterion or RAD Game Tools.
