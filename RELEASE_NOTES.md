# HPR Studio 1.3.3　版本说明

Windows x64 · 《极品飞车 14 热力追踪 重制版》PC 版 · [中文使用说明](USER_GUIDE.md) · [English guide](USER_GUIDE_EN.md)

## 1.3.3 地区车牌与长短牌适配

- 在 **Alt + 7** 选择中国蓝牌、两款新能源或新增的单行、双行黄牌。重绘省份简称、窄体号码、圆点、安装孔和边框。美国十款分别重做州名、底图及排版。日本地区可搭配四种用途配色，短号码自动补圆点。
- 新版牌面默认等比居中，支架颜色、整牌缩放和位置可调。单行中国牌在短牌位上保留每侧 4 像素。欧洲长牌根据模型分组补偿，仍使用游戏原有纹理。
- Porsche 959 单选长牌可在已验证的版本返回车库选择阵营页后热替换。共享短牌仍会缓存，请先退出游戏。应用前核对受影响车辆。
- 44 款可新建模板。旧草稿和分享包保留旧排版，包含已下架的「夜航」。新版地区牌包请用 1.3.3 或更新版本。升级前退出 Studio，保留 `workspace` 和 `backup`。日文字形许可见 [Plate JP Symbols](PLATE_GLYPHS_OFL.txt)。

## 1.3.3 Regional plates and fit

- Open **Alt + 7** for five Chinese designs including both yellow layouts, ten revised US plates, and four Japanese vehicle classes independent of region. Regional lettering, emblems, mounting details and artwork remain editable through the designer.
- New regional plates keep their proportions by default. Set the holder colour, scale and position, or deliberately stretch to fill. Single-row Chinese designs leave four pixels on each side of a short mount. Wide plates compensate for model UV differences.
- The verified PC build can reload the Porsche 959 wide plate after returning to Select Faction in the Garage. Apply it alone, then reselect the car. Shared short plates still require a restart.
- Choose from 44 templates. Older drafts and packs retain their layout, including Night drive. Use 1.3.3 or later for new regional plate packs. Close Studio before upgrading and keep `workspace` and `backup`. See [Plate JP Symbols](PLATE_GLYPHS_OFL.txt) for the Japanese outline licence.

## 1.3.2 驾驶界面、车牌与创意分享

- **驾驶界面设计器**　保留仪表盘和旧草稿，新增武器栏、地图标记与道路条纹、赏金与赛事信息、后视镜外沿。支持整屏或单区预览。装备标识可选文字、六种原创图标或逐枚上传图片。空槽仍显示图标，次数和冷却由游戏控制。
- **车牌设计器**　提供 43 款原创模板，可改号码、地区文字、背景、配色和排版。短牌按车手和警察材质共享，部分交通车辆也使用同一牌面。长牌可以选文件，不能保证多车同屏时相互独立。
- **创意分享**　将 HUD、车牌和车贴保存为可编辑的 `.hprpack`。收件人可先预览再导入，按本机资源生成待用版本。未指定的组件保留本机外观。分享前检查图片内容和使用权。整车存档涂装布局不在包内。
- **极速提示色**　在已验证的 PC 版上单独设置六位 HEX。独立颜色与对应 HUD 一起核对、应用和恢复。保留游戏原有触发条件、20 种内置色和相近色选项。其他版本或已改动的色表可能无法启用自定义色。
- **升级**　等待写入结束，暂停退出队列，关闭游戏和旧版工作室。更新整套程序，保留 `backup` 和 `workspace`。启动后按 F5，核对待用内容再应用。

### 1.3.2 HUD, plates and creative sharing

- **HUD Designer** keeps your existing dashboard and adds equipment art, map markers and road stripes, score and race panels, and mirror trim. Switch between text, six original icons and your own images. Counts, cooldowns and the rear view stay live.
- **License Plate Designer** offers 43 original templates with editable lettering, art and layout. Short plates are shared by material, including some traffic cars. Long plates can target selected model files that may share an ID in the same scene.
- **Creative sharing** packages editable HUD, plate and decal designs in one `.hprpack`. Preview on your own installation before staging. Only share artwork you have permission to distribute. Vehicle wrap placements in saves are excluded.
- **Top speed** accepts an independent six-digit HEX colour on supported PC resources. The palette travels through review, apply and undo with its HUD references. The original trigger, 20 built-in options and nearest-match picker remain available.
- **Upgrading**　Finish active writes, pause the exit queue and close the game and Studio. Replace the full application while keeping `backup` and `workspace`. Press F5 after reopening and check pending changes.

## 1.3.1 数字字体、加载图自动推荐与挡位配色

- 车速、挡位、里程可分别跟随游戏语言或指定内置字体。字体列表和驾驶预览读取本机字形。旧版字体切换保持原意。为避免加载退出，同一仪表盘可混用两款英文字体与一种非英文字体。
- 普通图片导入加载图时默认自动推荐。单张、拖放、批量和随机替换均按可见细节及游戏分辨率逐图计算。确认页显示实际输出，支持沿用目标规格及手动指定。调整画质不会重新打乱随机分配。
- 挡位支持任意六位 HEX。极速提示保留游戏动态变色，使用独立命名色板。输入色板外的颜色后可对照并确认近似色。
- 升级前退出旧版，只更新程序文件。保留整个 `workspace` 和 `backup`。新设计及其历史请用 1.3.1 或更新版本管理。

## 1.3.1 · Numerals, automatic quality and gear colour

- Choose a built-in font or follow the game language for each readout. Samples and the live preview use local game glyphs. Existing font swaps retain their old behaviour. Combine both English fonts with one other family per dashboard to avoid crashes.
- New pictures default to Auto for loading screens. Visible detail and game resolution determine the format per assignment. See output sizes before staging. Override a single image, set a batch or keep existing formats without reshuffling.
- Gear accepts any six-digit RGB value. Top speed warnings retain the original trigger and use a separate game palette. Compare and confirm a nearest match for colours outside that palette.
- Close Studio before updating. Keep the entire `workspace` and `backup` folders. Manage new designs and history with 1.3.1 or later.

## 1.3.0 画质与仪表盘配色

- 加载图新增 1440p、4K 无压缩输出。标准 BC1 保持 2 MiB，重新优化缩放和编码。支持按张、批量和随机分配，混合规格可各自保留。查看待应用结果可按原生像素检查。
- 车贴和关联图标改善透明边缘。已保存的涂装可能仍显示旧图，建议在车库核对后另存到空位。
- 指针、氮气瓶和维修图标的常态叠色现在可以按组件关闭。车速、里程可改常态颜色和透明度，极速提示与挡位可分别选游戏色板。三项都可调字形、大小和位置。限已验证的 PC 资源布局。变色时机仍由游戏决定。
- 仪表原图单独保存，旧草稿沿用已有画面。退出旧版后更新程序，完整保留 workspace 和 backup。新格式的修改请用 1.3.0 或更新版本管理。

## 1.3.0 · Image quality and dashboard colours

- Choose uncompressed 1440p or 4K loading screens, or keep the improved 2 MiB Standard setting. Batch and shuffle support mixed sizes. Inspect staged images at native resolution.
- Smoother transparency in decals and icons. If an existing wrap still shows an older decal, check it in the garage and save a copy in an empty slot.
- Turn off normal game tinting for the needle and supported icons. Adjust speed and mileage colours and opacity, choose separate top speed warning and gear colours, and fine-tune each readout's type and placement. Requires a verified PC layout. The game still decides when the warning appears.
- New dashboard artwork keeps its original quality. Existing drafts retain their look. Close your old copy before updating. Keep the entire workspace and backup folders. Use 1.3.0 or newer to manage the new formats.

## 1.2.1 按需备份与仪表盘应用修复

- 首次「检查并应用」时可以直接启用按需备份，继续检查已选素材。重新扫描只更新索引，未完成的备份不能用于恢复。
- 默认先保护找到的存档和配置。确认应用后，在首次写入前按批保存并逐文件校验涉及的资源。确认页显示预计新增的文件数和大小。修改仪表盘无需复制其他视频。
- 已有完整备份继续有效。升级时退出工作室，保留原目录的 `workspace` 和 `backup`，更新其余程序文件。新工作区也可在启用前选择完整备份。
- 仪表盘应用范围中的 Arms Race 已更正为「线上武装竞速」。

### 1.2.1 highlights

- Set up on-demand backup from the first review and keep your pending selection. A rescan updates the index. Incomplete backups are never used for recovery.
- Studio protects detected saves and settings first. Review the file count and size before confirming. Studio then saves and verifies each affected file before its first write, skipping unrelated videos.
- Existing full backups stay linked. Close Studio and keep both `workspace` and `backup` in place when upgrading. New workspaces can also choose a full backup before setup.
- Corrected the Chinese name of Online Arms Race in Dashboard Designer.

## 1.2.0 仪表盘设计器

- **把自己的图片放进表盘。** 按 **Alt + 6**，导入背景或选择工作室生成的「落日」「冰峰」「极光」。拖动、缩放、旋转或翻转图片，单独编辑边框、刻度、转速数字、指针和状态图标。可用「冰川」「碧潮」「熔岩」「钛银」快速配色。
- **先试读，再应用。** 在独立预览、日间、夜间或自选截图中拖动分隔线对比。模拟加速、换挡、超速、氮气和损伤。车速、挡位与里程文字、状态着色及实际转速红线由游戏决定。
- **按场景管理。** 每个场景可保存一份设计草稿，导出组件 PNG，并按目标场景生成待用版本。仪表盘与其他素材共用方案、退出队列、历史和恢复。恢复单个组件时，从对应场景的接管前备份读取，只处理所选区域。已验证版本支持在离开线下竞速或警察热力追踪赛事后热替换对应表盘。
- **从 1.1.1 升级。** 暂停退出队列，等待写入结束，关闭工作室。更新原目录中的程序文件并保留 `backup` 与 `workspace`。重新打开后按 **F5** 核对备份和待用列表。详见[使用说明](USER_GUIDE.md#仪表盘设计器)。

### 1.2.0 highlights

- **Dashboard Designer** opens with **Alt + 6**. Add artwork or try the built-in Sunset, Alpine and Aurora backgrounds. Restyle the rims, ticks, RPM digits, needle and indicators, or start with the Glacier, Lagoon, Magma or Titanium palette.
- **Drive preview** simulates acceleration, shifts, overspeed, nitrous and damage. Compare your edits against the current dashboard in isolation, by day, by night or over a screenshot. The game controls live readouts, state colours and the actual redline.
- **Scene selection** lets you stage the dashboards you want alongside other assets. Save one editable design per scene, export individual components, use presets and the exit queue, or restore one component from each scene’s initial backup. On the verified build, hot swapping is available after leaving an offline race or a Cop Hot Pursuit event.
- **Upgrading from 1.1.1** requires no new workspace. Pause the exit queue, let active writes finish and close Studio. Update the application files in place, preserve `backup` and `workspace`, then press **F5** to check your library. See the [user guide](USER_GUIDE_EN.md#dashboard-designer).

## 1.1.1 更新

- **加载图和视频按数字 ID 显示。** 更换画面后，编号仍指向同一位置。关联赛事、场景与个人标注保留，普通和 4K 视频按目录区分。车贴名称不变。
- **首次转换视频时引导配置 RAD。** 工作室会自动识别兼容的已安装工具。未检测到可用工具时，单项导入、拖入和批量导入共用一次「启用视频转换功能」提示。可选「获取并配置」「选择已有工具」或「暂不启用」。跳过后，可在「设置 → 视频转换」或播放器内手动启用。
- **支持离线配置。** 可选已安装的 `radvideo64.exe` 或从 [RAD 官网](https://www.radgametools.com/bnkdown.htm) 取得的 `RADTools.exe`。工作室对下载包和离线包执行相同的 SHA-256 核验，只提取通过核验的组件，不运行安装器。

### 1.1.1 highlights

- Loading screens and videos default to numeric IDs. Linked events, scenes and personal notes remain available. Standard and 4K clips stay separate by folder. Decal names are unchanged.
- Studio detects compatible RAD installations. If needed, **Enable video conversion** appears once across single imports, drag and drop, and batch imports. Choose **Download and set up**, **Use existing tools** or **Not now**. You can return to **Settings → Video conversion** or the player to set up RAD later.
- Select an installed `radvideo64.exe` or an official `RADTools.exe` package for offline setup. Studio checks SHA-256 hashes and extracts the verified component without launching the installer.

## 许可与内测分发 · Licensing and testing

MIT 许可仅覆盖 HPR Studio 自有代码。第三方组件保留各自许可。开源仓库、源码包和 Windows 发行包均不附 RAD 工具、游戏文件或个人数据。RAD Video Tools 用于商业用途须事先另获许可，请勿再分发。**内测只发原始发行 ZIP，切勿转发运行过的目录。**

MIT covers only HPR Studio’s own code. Third-party licenses still apply. The public source, source archive and Windows release omit RAD tools, game files and personal data. Commercial use of RAD Video Tools requires a separate license in advance. Do not redistribute the tools. **Send testers only the original release ZIP. Once you run Studio, keep that folder private.**

## 1.1.0 功能回顾

- **中英文界面。** 默认跟随 Windows 显示语言。中文系统显示简体中文，其他系统显示英文。可在「设置 → 界面语言」或 **Settings → Language** 随时切换。选择保存在当前工作区，不改变游戏语言、文件名或个人标注。
- **按当前安装识别赛事。** 根据本机游戏文件核对赛事名称、模式、阵营与加载图的关联。同名入口可能对应不同赛事，详情和应用前的清单会显示关联范围。更换游戏文件后请按 **F5** 重新扫描。普通与 4K 视频按实际存在的文件分别识别。
- **随机分配加载图。** 在「赛事加载图」选好场景和模式，点「随机分配」导入最多 128 张图片。也可在导入窗口调整阵营、区域、状态和关键词。查看图片数、不同加载图数及对应入口后，可重新分配或生成待用版本。按编号精确配对的「批量导入」仍然保留。
- **减少误选。** 批量导入后自动打开「待应用」，只勾选本批次。从侧栏重新进入时，默认勾选全部未排队的草稿。生成待用版本不会写入游戏。核对目标、画面和共用范围后再应用。

### 随机分配的计数方式

同一张加载图即使关联多个赛事也只分配一次。图片少时随机轮用，使用次数最多相差一次。数量相等时一一配对。图片多时随机抽取所需数量，确认一次后按预览生成，其余源文件保持原样。若已有草稿，窗口会提示替换范围。

**筛选外的赛事也可能共用同一张加载图。** 例如 Steam Build 10351285 原版中，「线上多人 → 最高通缉」下的 52 个入口使用 49 张加载图。另有 175 个筛选外入口也会用到这些图。若需保留某个入口的画面，在「待应用」取消勾选对应的共用图。个人标注不会改变游戏中的引用。

## 安装和升级

首次使用请完整解压到本地可写目录，双击 **HPR Studio.exe**。先检查游戏目录及「备份管理」。工作室支持车贴、遮罩、缩略图和选择页图标联动，加载图预览与导出，视频转换与取景，仪表盘设计，自定义方案、退出队列、修改历史及单项或整批恢复。

升级时先检查并暂停退出队列，等写入结束后关闭工作室。在原目录更新整套程序文件，保留 `backup` 和 `workspace`。新解压到其他位置的副本会使用独立工作区。**接管前备份保留首次备份时已有的自定义内容。** 即使后来用 Steam 恢复过游戏，也请先比较接管前版本和清单对应版本再恢复。

## 已知范围

- Steam Build 10351285 原版可识别 906 个车贴、111 张加载图和 96 个视频编号。普通目录有 96 个视频文件，4K 目录有 84 个。赛事索引包含 407 个挑战和 421 个入口。实际数量以本机扫描为准。未对每个目标逐一进行游戏内替换测试。
- 工作室只向游戏目录应用美术和视频素材，不改写游戏主程序、DLL、赛事规则、车辆性能或存档。热替换依赖游戏重新读取文件，必须先离开相关场景。菜单视频会轮换。可编辑启动片头，尚未证实能缩短进入可操作主菜单的时间。
- 读取 Bink 2 和生成 BIK 需要单独配置官方 RAD Video Tools。发布包不含第三方补丁、个人工作区或备份。
- 本版使用动态链接的 FFmpeg 9.1（LGPL 2.1 或更高版本）。许可、对应源码及构建说明位于 `licenses/media-runtime/`，其他组件声明见 `licenses/`。

HPR Studio 是独立工具。请仅使用有权处理的素材。
