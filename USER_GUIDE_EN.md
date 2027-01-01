# HPR Studio 1.3.1 · User guide

Windows x64 · Need for Speed Hot Pursuit Remastered for PC · [中文使用说明](USER_GUIDE.md)

Use your own images and clips for car decals, event loading screens, dashboard artwork, menu backgrounds and startup videos. **Staging creates drafts.** You can preview, export or save them as a preset without changing game files. Review them in **Pending** before applying or authorizing a queued change.

## Get started

1. Extract the entire archive to a writable local folder outside your game, backup and cloud sync folders. Keep the subfolders together. Open **HPR Studio.exe**. No separate installation of Python or Node.js is required.
2. Studio looks for the installed game. In **Settings → Local game**, check **Game folder**. If necessary, choose **Change folder** and select the folder containing `NFS11Remastered.exe`, `DECALLIBRARY` and `UI`. Watch the task indicator in the lower right while it scans.
3. Open **Backups**. If an initial backup is linked, check its location, date and game build. You do not need a second backup for the same installation and build. A fresh, separate copy of Studio has its own workspace.
4. At the first review, close the game and let cloud sync finish. Select **Enable on-demand & review**. Studio verifies the game build and backs up detected profiles and settings, then resumes your selection. Check the number and size of files to be protected before confirming. Queued changes are backed up when they run.
5. For a first edit, press **Ctrl + K** and find `1286748` (Number 5). Import a transparent PNG and stage it. Compare it in **Pending**. You can remove it from the list if you change your mind.

**Language.** Studio uses your Windows display language by default. It shows Simplified Chinese for Chinese display languages, including Traditional Chinese, and English otherwise. In **Settings → Language** (设置 → 界面语言), choose **English**, **中文** or **Use Windows**. Studio saves this choice in the workspace. Switching clears the current library filters and leaves your game language and notes unchanged.

**Updating from 1.3.0 or earlier.** Check and pause any exit queue, wait for active writes to finish and close Studio. Update all application files in the original Studio folder, keeping `backup` and `workspace` in their original locations. Reopen Studio, press **F5** and verify the game path, backup, drafts and queue before you resume. Staged files and presets retain their output quality. Older dashboard drafts keep their font settings. Avoid merging workspaces from different installations. Do not open a new on-demand workspace in an older release.

**Choose the scope once for each build.** New workspaces default to on-demand backup. You can choose **Full backup** before setup. Studio keeps existing full backups linked.

- **On-demand** saves and verifies each target and any required companion files before Studio first writes to them. Editing a dashboard skips unrelated movies. If another tool edits an unprotected file first, the earliest copy Studio can restore includes that edit. Allow space for both versions of large videos.
- **Full backup** copies and verifies the entire installation, detected saves and settings up front. Choose this if you want to preserve all files as they are today. Keep your own copies of material stored elsewhere.
- Keep the entire `backup` folder together. Undo can rely on its original files. The `workspace` folder holds preferences, the index, drafts, history and presets. **Restoring the game through Steam does not update your Studio backup.** Compare **In use**, **Pre-Studio version** and **Manifest version** before restoring an asset.

## Find and preview assets

- **Ctrl + K** searches IDs, paths, names, tags, events and tools. Use the arrow keys and Enter to open a result. **Ctrl + F** filters the current library. **Alt + 1** through **Alt + 6** switch pages.
- **Loading screens and videos use only their numeric ID as the default title.** You can still see linked events and scenes. To name an asset, click the pencil in the details panel, enter a **Display name** and select **Save details**. Standard and 4K videos with the same ID share notes. Check the folder when previewing or replacing a clip. Decals keep their design names.
- Use the arrow keys to browse, **Space** to open a preview and the wheel to zoom. Star an asset to save it in **Favorites**. **Overview** and the empty search panel show recent items. Recent items remember the exact video folder. Favorites group both folders under one ID.
- **Research** can match a game screenshot to similar loading screens. Treat matches as leads. Personal notes and event links help organize your library without changing the game's references.
- Press **F5** after game files change. Studio reads the installed event data to identify scenes, sides and loading screens. If it reports a fallback mapping, a conflict or an additional resource folder, check **Settings → Local game**. Treat unverified links as estimates.

## Decals

1. Find a decal by name, category or ID. Check its tab, row, column and picker icon. Select **Import image** or drop a local image on the selected target.
2. Use a transparent PNG for best control over the edges. Studio also accepts DDS and other images. **Fit** keeps the full image, **Fill** crops it to the frame, and **Stretch** changes its proportions. Drag, zoom or rotate, use the arrow keys to fine-tune, and press **Ctrl + Z** to undo a layout change. Check the edges against different preview backgrounds.
3. Studio creates a color texture and a mask. Leave **Sync thumbnail and picker icon** enabled to create a 128 × 128 thumbnail and update the matching slot on the shared picker page. **Update icons** rebuilds icons from an existing decal. Whole picker pages and editor controls are read-only.
4. **Compensate for in-game opacity** adjusts midrange opacity based on an in-game test of Number 5. Check the result on the car, especially with unusual masks. A complete BIN package must match the selected target. Direct import retains its embedded thumbnail.
5. Select **Stage versions** and check the decal and its icon in **Pending**. After applying, navigate to the listed position with the arrow keys in the garage. Exit the livery editor completely and reopen it if the icon is stale.

An existing wrap may still show the old decal on the road. Reopen it in the garage, check the image, save a copy in a new empty slot and equip that copy. The same can happen after restoring the decal file. Studio never edits saved wraps.

## Loading screens

Find an event such as `ROADSTERS REBORN` in **Event map**, or start in **Loading screens** and check the linked events. **Every event that uses a shared screen will show your replacement, including events outside your filters.** Expand the links on the review screen to check the event, mode and side.

Import a picture and use **Overlay** to keep important details clear of titles, results and tips. The guides are only shown in the preview. Studio scales high-resolution images to the target texture and accounts for the way the game stretches it. Compression can soften fine lines and small text. Different aspect ratios, languages and panels may shift the visible area. You can also import a matching BNDL package.

### Output quality

**Auto** is the default for new pictures. Studio shows the recommended output next to it. After correcting photo orientation, Studio considers how much original detail is visible in the crop and how many pixels the game can display. Moving, scaling, rotating or changing the fit updates the recommendation. Expand **Space estimate** to compare the source dimensions with the effective area.

For example, a 4K landscape image filling a 1080p or 1440p game screen usually gets **1440p**. This preserves fine lines and gradients while saving about 17.58 MiB per image compared with 4K. In a 4K game, the same picture gets **4K** at its default size, **1440p** at 2× zoom and **Standard** at 3×. Enlarging a small picture cannot restore missing detail.

Studio reads the game's saved resolution first. If you see **Desktop estimate** or **Fallback estimate**, or the value differs from your game, go to **Settings → Game resolution for loading screens**. Pick a preset or choose **Custom**, enter the width and height and click **Use resolution**. This only affects recommendations. Your game settings stay unchanged.

| Setting | Game texture | Per image | Best for |
|---|---|---:|---|
| Standard | 2048×2048 BC1 | 2 MiB | Large batches or limited space. Use a 2048×1152 image or larger |
| 1440p | 2560×1440 BGRA8 | 14.06 MiB | 1440p displays, artwork, photos and small type. Start with a 2560×1440 image |
| 4K | 3840×2160 BGRA8 | 31.64 MiB | Detailed 4K originals |

- **Choose manually.** A specific quality setting stays selected as you edit. Select **Keep target** to retain the existing size and format, or **Keep each** for mixed targets. Importing a complete BNDL preserves its own format. Custom textures that cannot switch formats keep their original settings.
- **Batch import.** Both **Match by ID** and **Shuffle** calculate quality for each picture after pairing. Check the counts and total texture size, then use the menu on each row to override individual choices. Choosing a setting for the whole batch clears those overrides.
- **Before and after staging.** The table counts texture data only. Expand **Space estimate** to check the space needed for drafts, backups, writing and rollback. If space is low, lower the quality or free up space and click **Recheck**. Staged files keep their output when you change the reference resolution, apply on exit or switch presets. To change quality, stage the original picture again and apply.

Open the generated image in **Pending** and check it at 1:1. Decals, icons and dashboards keep their original texture sizes. Use transparent PNG artwork at least as large as the decal and edit from the original whenever possible.

### Shuffle a set of images

1. In **Loading screens**, choose filters such as **Scene → Multiplayer** and **Mode → Most Wanted**. Click **Shuffle** and choose up to 128 local pictures, such as PNG, JPEG or WebP. Filenames can be anything.
2. The import window starts with the library filters. Adjust **Scene**, **Mode**, **Side**, **Region**, **Status** or the search text. Check **Images**, **Screens** and the event entry count. Each distinct screen counts once. The assignment uses the game's event links, independent of your personal annotations.
3. Compare the pictures on the left with the targets on the right. Choose **Scaling** and **Output quality**. Changing quality keeps the pairing. **Reshuffle** pairs the pictures again, clears individual overrides and recalculates the output. Check the list, click **Stage versions** and review any prompt about replacing drafts. The pending list updates only after all items pass verification.
4. Studio opens **Pending** with only this batch selected. Check the finished images. To keep a particular event outside your filters unchanged, deselect its shared loading screen. You can **Save preset** to reuse this exact assignment. Select **Review and apply** when ready.

| Images compared with screens | Result |
|---|---|
| Fewer | Each round uses all images in a random order before reusing any. Use counts differ by at most one. |
| Equal | Each image is paired with one screen. |
| More | Studio picks a random subset and shows how many images will be left out. Confirm once with **Use selection** to stage the displayed pairs. All source files stay intact. |

On unmodified Steam build 10351285, the two filters above match 52 event entries using 49 screens. With 10 pictures, each is used four or five times. Another 175 entries outside the filters share those screens. Check the counts shown for your installation.

For exact control, open **Batch import** or switch to **Match by ID** in the loading screen import window. Complete BNDL packages require ID matching in a batch.

## Videos and startup

### Enable video conversion

Reading Bink 2 and encoding BIK require RAD Video Tools. Studio checks for a compatible installation automatically. If **Settings → Video conversion** shows **Verified**, you are ready. Otherwise, **Enable video conversion** appears the first time you select a video to convert. This prompt appears only once across single imports, drag and drop, and batch imports.

- Choose **Download and set up** to fetch the package from the [official RAD site](https://www.radgametools.com/bnkdown.htm). Studio checks the SHA-256 hashes of both the installer and the tool. It extracts only the verified component to `tools/rad/` without running the installer.
- **Use existing tools** lets you select an installed `radvideo64.exe` or an official `RADTools.exe` package you downloaded earlier. Offline setup uses the same checks and extraction process. Studio has been tested with version 2026.12.
- **Not now** dismisses the prompt for this workspace. You can set up RAD later in **Settings → Video conversion** or in the player.

If RAD changes the installer, Studio will decline to extract a package that no longer matches the verified build. You can install the tools yourself from the official site and select `radvideo64.exe` in the installation folder. Other builds must pass Studio’s authenticity and compatibility checks.

Any commercial use of RAD Video Tools requires a separate license in advance. Share the official download link and do not redistribute the tools or installer. See the license in RAD Video Tools and the [RAD FAQ](https://www.radgametools.com/binkfaq.htm).

### Edit a clip

1. Open **Videos**. **Standard** refers to `UI/MOVIES`, and **4K** to `UI/MOVIES_4K`. The folder name does not guarantee resolution or purpose. Clips with the same ID can differ. Search for a full path to select a particular version.
2. The first preview takes time to generate and is cached locally. Scrub the timeline, use **Shift + Left/Right** to step through preview frames, **F** for full screen and **M** to toggle mute. The preview may have a lower resolution or frame rate than the source.
3. Select **Import video**, choose a decodable file such as an MP4, and check the target folders. Adjust the trim points, crop, resolution and frame rate. Start with **Same as target**. For supported career map intro clips, **Fit the map intro** compensates for the in-game crop. Other aspect ratios may reveal black bars.
4. Conversion is silent by default. To keep an embedded track, enable **Keep audio from source** and adjust output volume. Playback volume affects only the preview. Separate game music and effects remain unchanged. The game may ignore embedded audio. Direct import of an existing BIK preserves its dimensions, length and audio.
5. Select **Convert and verify**. You can let the task run in the background. Preview the staged version in **Pending** before applying. Main and multiplayer menus rotate several clips. There is no confirmed fixed order. Re-enter the scene if the target has not appeared yet.
6. **Startup** lets you inspect and replace intro videos with the game closed. A shorter clip brought up the title earlier in tests, but did not establish that the main menu accepted input sooner. There is no skip switch.

## Dashboard Designer

Press **Alt + 6**. If you have a custom dashboard, choose **Save in-game set** first to keep the current files for each scene together. The editor shows one reference dashboard. A scene warning means other files contain different artwork.

### Live readouts

Select **Speed**, **Gear** or **Mileage** under **Live readouts** on the left. The following controls are available on verified PC build 10351285.

- **Numeral font.** Each readout defaults to **Game language**. Choose **English speed**, **English gear**, **Chinese**, **Japanese** or **Eastern Europe** independently. Compare the samples with the dashboard preview and adjust **Size** and **Fine positioning**. To restore just one font, choose **Game language** on that readout. Other adjustments stay in place. If an older draft shows **Legacy swap**, it changes only the default font. Select a specific font to override language settings.
- **Preview differences.** Samples come from your installed game fonts. Studio estimates the language from installation settings. The launch language can differ. If you see **No sample**, the preview may use approximate glyphs. You can combine both English fonts with one other family. Selecting Chinese and Eastern European fonts together crashed the game during testing. Studio therefore allows one fixed family among Chinese, Japanese and Eastern Europe per design. Test a single event after a language change.
- **Readout colours.** Normal speed, gear and mileage accept the colour picker, six-digit HEX, RGB and recent colours from this session. For example, type `#A855F7` under **Gear colour** and press Enter. Speed and mileage also support 50–100% opacity.
- **Top speed colour.** Choose it separately under **Speed**. The warning uses the game palette. For a colour outside that palette, compare **Requested**, the suggested match and the current output. Click **Use nearest** to accept the suggestion or **Cancel** to keep the current colour. Toggle **Overspeed** in the preview to compare states. The game decides when to switch colours and when to return to normal as you slow down. Gear and the warning can each use **Team colour**.

For separate Racer and Cop designs, open the corresponding scene and stage only the intended targets. Modes that share one file change together. Changing the needle tint leaves the global palette intact. Exit the game before applying text or tint changes for the most predictable result.

### Design and apply

1. **Add a background.** Choose **Background → Add background** or drop a PNG, JPG, WebP or compatible DDS. Or open **Studio artwork** for **Sunset**, **Alpine** and **Aurora**, generated locally. Studio clips the artwork to the existing dial plate, keeping the separate marks and needle. **Fill** crops the edges to preserve proportions. **Fit** keeps the whole image. **Stretch** changes its proportions.
2. **Frame your image.** Drag the artwork to move it. Use **Ctrl + scroll** to resize it and **Shift + drag** to pan the preview. The right panel lets you rotate, flip, centre, adjust position and control image and plate opacity. Disable an image temporarily to see the plate or remove it from the design. For bright artwork, try **Darken readout areas** on the plate. An opaque image may obscure the redline. **Blend RPM digit backing** also edits the RPM digits to help them blend into the background. It requires visible digits without a replacement image.
3. **Set the style.** Pick a palette for both rims, tick marks, RPM digits and readout frames. Select individual components in the list or preview. Depending on the part, you can adjust colour, opacity and edge effects, replace an image, export a PNG or change the RPM lettering. If you have not replaced the component with an image, choose **Technical**, **Sport italic** or **Monospaced** for RPM digits and **Arrowhead**, **Split tip** or **Long needle** for the needle. Picking a colour for the needle, nitrous bottle or repair icon in a supported scene enables **Use artwork colours**. Clear it to restore normal game tinting. Existing drafts keep their original behaviour. Nitrous and damage arcs use transparency. The redline mask is either visible or transparent.
4. **Check readability.** Switch between **Isolated**, **Daylight**, **Night** or your screenshot. Choose **Compare** and drag the divider, or show the current game dashboard. Use **Accelerate** or adjust speed, RPM, gear and nitrous individually. Try the Cop or Racer colours, overspeed and damage. In a short window, choose **Sliders** to expand the controls. The game draws speed, gear and mileage. Fonts, colour changes and the redline vary by game language, car and driving state. Simulation controls only affect the preview.
5. **Save and apply.** Use **Ctrl + Z** to undo, **Ctrl + Y** to redo and **Ctrl + S** to save a local design with its settings and images. Each scene has its own draft. The default sidebar view shares a draft with Online Arms Race. New artwork is stored separately in `workspace/dashboard-art`. Reopening a draft does not recompress it. Embedded images in older drafts still work. Reimport the original to recover detail lost in an older draft. Keep the whole workspace when upgrading. Select **Stage changes**, review **Target scenes** and choose **Stage**. You can **Save set** before **Review & apply** or combine the edits with other assets in **Pending**.
6. **Choose the scope.** Opening the designer from the sidebar selects all applicable scenes. Opening a specific scene from search or recent items selects just that scene. Change the selection before staging. Components missing from the current scene only appear for reference. When choosing particular events, check which dials and damage layouts are shared. Free Drive has no damage segment. Include at least one compatible scene per edited component. Unselected components and files stay unchanged. Staging uses the current files on disk. Review any existing staged versions before replacing them.
7. **Restore.** **Reset component** clears edits to the part in this design. **Use pre-Studio part** selects the corresponding component from the initial backup. Stage and apply it to make the change. To restore only the background, start from the current game files and check that the background is the only edited part. **Restore backups** (**Restore all parts** with a full backup) reviews changed dashboard files that have a verified copy and skips unprotected scenes. Use **History** or an earlier preset to return to a previous edit.

If game files change, press **F5** and reload the designer. Opening an older design recomposes it over the current components. Compare the result before applying. Studio blocks a whole-file restore if another mod changed unrelated resources in the same file. Dashboard changes default to applying after you exit the game. Only the two dashboard entries below support hot swapping.

## Batches, presets and applying changes

- **One image for several targets.** Ctrl-click or Shift-click editable targets of the same image type, then choose **Use one image**.
- **Pair by filename.** **Batch import** accepts up to 128 files. Start each filename with the resource ID or use the full package name. Examples include `1259204.png`, `1254889_4K.mp4` and `1254889_STD.mp4`. Select a target on the right to fix a missing or duplicate match. Check the folder before staging.
- **Check the selection.** After either batch method, Studio opens **Pending** with only that batch selected. If you reopen **Pending** from the sidebar, all drafts outside the queue are selected by default. Check the list before applying.
- **Presets.** Select items in **Pending** and click **Save preset**, or use **Presets → New preset** to pick current or staged versions. **Apply preset** affects only the listed targets. Save the current versions of the same targets as a second preset for a complete switch back. Archived presets can be restored.
- **Apply with the game closed.** In **Pending**, check the selected targets, choose **Review and apply**, compare versions, folders, shared events and icons, then choose **Apply changes**. Identical content is skipped. If a file, draft or icon choice changed, close the review, rescan and prepare the affected items again. Keep a copy of any external changes you want to preserve.
- **Apply on exit.** While the game is running, select **Apply on exit → Queue for exit**. Keep Studio open. It checks the files again once the game process ends, even if the game crashed. You can pause the queue or remove an item in **Pending**. Queued tasks may resume the next time Studio opens. Let active writes finish.

### Hot swap

**Hot swap** appears only for eligible targets and builds. Leave all affected scenes, confirm that you have done so, then select **Apply after leaving scene**. Studio checks the process name to see whether the game is running. It cannot tell which scene is on screen. The game reads the replacement from disk when it reloads the scene. Restart the game if necessary.

| Target | When to check |
|---|---|
| Decals and picker icons | Exit the livery editor completely before applying and reopen it afterward. Changing tabs alone can leave old icons visible. |
| Loading screens | Leave the loading screen before applying. Check the next time the event loads. |
| Eligible 4K folder clips | Leave the menu or map, re-enter and wait for the clip. Supported IDs on the reference build are 1254115, 1254889, 1254891, 1272088, 1272495 and 1283064. |
| Dashboard · Offline Race & Duel | Return to the career map, apply, then re-enter the event. Sunset and a single-component restore were tested in Roadsters Reborn. |
| Dashboard · Hot Pursuit · Cop | Return to cop mission selection, apply, then re-enter the event. Tested in Escape to the Beach. |
| Other dashboards, other clips, startup videos and unverified builds | Close the game before applying. Restart it to check. |

## Restore, undo and export

- Select **Unstage** to discard a draft. For applied changes, open **History** and search by name, path or ID. Preview or export the previous version and restore one asset, a picker icon or a whole batch. Check for later edits first. Restoring creates a new history entry.
- In **Versions**, restore the **Pre-Studio version** to return to the initial backup. **Backups** can restore modified assets in bulk. Restoring a **Manifest version** requires a local copy that matches the corresponding Steam record. Studio does not download game files.
- If a write was interrupted, close the game and open **Backups → Roll back changes**. Keep the files in place if Studio reports a conflict. Avoid copying a full backup over the installation. Asset recovery leaves saves and settings alone. Before manually recovering a save, keep a copy of current progress and check cloud sync prompts.
- Export available versions from asset details, **Pending**, **Presets** or **History**. Exports stay in the local workspace. Only share material you have permission to distribute.

## What Studio changes in the game

Studio changes decal textures and linked icons, loading screens, dashboard textures and local display styles, and video files. Readout edits leave shared game fonts and the global colour palette intact. Studio reads event links from game data. It does not patch the executable or DLLs, inject code into the game process, change race rules or vehicle performance, or overwrite saves. Asset changes still affect local game files. No guarantee about online play is implied. To keep an installation unchanged, use previews and exports without applying changes to it.

## Requirements and troubleshooting

Windows 10 or 11 x64. Testing focused on Steam PC build 10351285. Check Studio's assessment for other builds. The app requires [.NET Framework 4.8](https://dotnet.microsoft.com/download/dotnet-framework/net48), [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/), the [Visual C++ v14 x64 runtime](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist) and Windows Media Foundation. On Windows N, check that the Media Feature Pack is installed.

| Symptom | What to try |
|---|---|
| No window | Check whether Studio is already open, extract the full package, verify write access and check the components above. See `workspace/logs/native.log`. |
| Setup was interrupted and rescan shows no changes | The scan count describes the index. Review the same pending items to enable backup. Studio keeps incomplete copies but never restores from them. If a linked backup is missing or damaged, recover the original folder and verify it. |
| Cannot connect to the local service | Exit Studio completely and reopen it. If the issue persists, use **Copy details** to keep the diagnostics. There is no need to open external ports or make a new game backup. |
| Shuffle has no targets or cannot stage | Check the scene, mode and search text. Try **Clear filters**. Remove unreadable images and use **Match by ID** for BNDL packages. |
| Missing thumbnails, playback issues or failed conversion | Check RAD, media components, source encoding and disk space. Try a common MP4 encoding. Use **Settings → Preview cache** to set a limit or clear old previews. Recent and active files are kept. |
| Game update or unexpected file state | Press **F5** to rescan. If needed, run **Deep scan** in **Settings**. Check additional resource folders and backup status before replacing anything. |
| File busy, access denied or queue blocked | Close the game and other editors, check file access and free space, then review the current versions again. |
| Old image or clip still visible | Check the game folder, video version, shared events and rotation. Leave the scene fully, re-enter or restart the game. |

## Components and licenses

The MIT license applies only to HPR Studio’s own code. Third-party components retain their respective licenses. The public source repository, source archive and Windows release omit RAD tools, game files, user assets and personal data.

**Share only the original release ZIP with testers.** Once you run Studio, keep that folder private. It may contain local paths, previews, backups or a separate copy of RAD Video Tools.

Studio uses PyAV to access dynamically linked FFmpeg 9.1 (LGPL 2.1 or later). See `licenses/media-runtime/` for licenses, corresponding source and build instructions. You can replace compatible shared libraries in `engine/_internal/av/`. Modification for your own use and reverse engineering for debugging these modifications are permitted. Close Studio and keep a working copy before replacing libraries. Other components are listed in `licenses/components.json` and the corresponding license files.
