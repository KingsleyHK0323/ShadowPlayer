<div align="center">

<h1>ShadowPlayer</h1>

<a href="https://kingsleyhk0323.github.io/ShadowPlayer/">
  <img src="https://kingsleyhk0323.github.io/ShadowPlayer/assets/brand/shadowplayer-banner-1600.jpg" width="900" alt="ShadowPlayer project website">
</a>

<p><strong>Show ShadowPlayer how you move the paddle in Signal Catch. Watch it learn, then save your model.</strong></p>

<p>
  <a href="https://github.com/KingsleyHK0323/ShadowPlayer/releases/latest"><img alt="Latest GitHub release" width="120" src="https://img.shields.io/github/v/release/KingsleyHK0323/ShadowPlayer?include_prereleases&amp;label=Latest%20release"></a>
  <a href="https://github.com/KingsleyHK0323/ShadowPlayer/stargazers"><img alt="GitHub stars" width="75" src="https://img.shields.io/github/stars/KingsleyHK0323/ShadowPlayer?style=social"></a>
</p>

<p>
  <a href="#download">Download</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=01-tour#films">Watch the tour</a> ·
  <a href="#data-and-permissions">Data and permissions</a> ·
  <a href="#source-and-testing">Source and testing</a> ·
  <a href="#license-and-contact">License and contact</a>
</p>

</div>

<table>
  <tr>
    <td valign="top" width="50%">
      <h3>Windows and Linux Snapshot</h3>
      <p><strong><a href="https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.1.1">View Snapshot Version 1.1.1</a></strong></p>
      <p>The latest Snapshot offers Windows x64 and Linux x86-64 installers. Choose the package for your platform below.</p>
    </td>
    <td valign="top" width="50%">
      <h3>Keep your demonstration</h3>
      <p><strong><a href="#save-and-reopen">Save and reopen a learning ZIP</a></strong></p>
      <p>Keep your examples and model together. Back up workspace files separately.</p>
    </td>
  </tr>
</table>

## Download

**Snapshot Version 1.1.1 is published.** The Windows full Setup and MSI support fresh installation and replacement of recognized earlier versions, including 1.1.0, in the same installation flow. Back up your data first. Unverified or unknown installations are refused. <!-- OpenAI-Codex_SourceCode04 -->

Back up your learning data and workspace separately before installing. On first use, Snapshot 1.1.1 may ask to clear listed, recognized ShadowPlayer-owned state for the current account when its version cannot be established. Choose **Clear and continue** after backing up, or **Cancel** to leave it unchanged. The cleanup does not create a backup. User-selected workspaces, exports, other accounts and system installer caches are kept. Stop for an unverified 0.0.1 installation, another account, or an unrecognized or unknown version. <!-- OpenAI-Codex_native111_docs_l -->


The [latest release](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.1.1) is **Snapshot Version 1.1.1** (`Snapshot-v1.1.1`). The [release archive](https://github.com/KingsleyHK0323/ShadowPlayer/releases) retains earlier releases.

**Snapshot 1.1.0 Windows Setup and MSI support fresh installation only.** Snapshot 1.1.1 can upgrade recognized earlier installations, including 1.1.0. Back up your learning files and workspace first. If an installation cannot be identified, stop and preserve it. Switching installers does not bypass this check. <!-- OpenAI-Codex_GitHubREPOManager01 -->

Choose **one** installer for your platform and download its matching checksum list. The installers are unsigned. Stop if your system blocks the file or the checksum differs.

- Windows x64: [Setup EXE](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_x64-setup.exe) or [MSI](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_x64_en-US.msi), with [SHA256SUMS.txt](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/SHA256SUMS.txt).
- Linux x86-64: [DEB](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_amd64.deb) or [tar.gz](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_linux-x86_64.tar.gz), with [SHA256SUMS-linux-x86_64.txt](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/SHA256SUMS-linux-x86_64.txt).

Verify the full SHA-256 for your chosen file against its checksum list before opening it. On Windows, use PowerShell in the download folder, for example

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath '.\ShadowPlayer_1.1.1_x64-setup.exe'
```

Use the MSI filename for the checksum command if you downloaded the MSI. Close ShadowPlayer before installation. Do not delete the existing installation, Windows Installer cache or registry entries. Back up learning ZIPs and workspace folders separately.

Windows packages were built from `480c014071d300a2af8c08b9b39ba3de62262803`; Linux packages from `7c5903dc9f9cbd2a765df3c583ec6f365c2d99bd`.

[Windows hosted checks](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/52887179775) passed 21/21 and [Linux hosted checks](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/52768209718) passed 4/4. These automated checks do not establish physical-device or real-game acceptance. After installation, check **Settings → About / license and privacy…** for the build identity. <!-- OpenAI-Codex_SourceCode04 -->


<details>
<summary>Release metadata and checksums</summary>

<!-- RELEASE-START -->
### Latest release

- Release: [Snapshot Version 1.1.1](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.1.1)
- Version: 1.1.1
- Tag: Snapshot-v1.1.1
- Channel: Snapshot
- Setup EXE: [ShadowPlayer_1.1.1_x64-setup.exe](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_x64-setup.exe) — SHA-256: 1276600bfd384014e0e83ad11eb8cfbc30d1518cac69b6e185fa7ddaa3c60efb
- MSI: [ShadowPlayer_1.1.1_x64_en-US.msi](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_x64_en-US.msi) — SHA-256: 1476632b1b7020e06893c8d0d9f0f10ed75026871f2ae251db06ec50cc3a1ec7
- Checksum list: [SHA256SUMS.txt](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/SHA256SUMS.txt) — SHA-256: 503f0e13acc277d07e0b9b4c8a923e93724c979bf062d4d1747754055c61cef9
- Linux: [ShadowPlayer_1.1.1_amd64.deb](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_amd64.deb) - SHA-256: 6a92bd79d5286b31653307b1829102f88f9d4b2dcb7d6a771f5a3ca302468451
- Linux: [ShadowPlayer_1.1.1_linux-x86_64.tar.gz](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_linux-x86_64.tar.gz) - SHA-256: 9ddfae1b473969205ac9904f3602f6c789f3c1379c6412133044c98075f50c93
- Linux: [SHA256SUMS-linux-x86_64.txt](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/SHA256SUMS-linux-x86_64.txt) - SHA-256: 045f14d17c755a6a8d456915a70b400072e4f7ac03fe2118142e052cad3fad3d
- Windows source: [480c014071d300a2af8c08b9b39ba3de62262803](https://github.com/KingsleyHK0323/ShadowPlayer/commit/480c014071d300a2af8c08b9b39ba3de62262803)
- Linux source: [7c5903dc9f9cbd2a765df3c583ec6f365c2d99bd](https://github.com/KingsleyHK0323/ShadowPlayer/commit/7c5903dc9f9cbd2a765df3c583ec6f365c2d99bd)
- Installer and checksum asset hashes are marked verified by the supplied metadata.
- Snapshot builds are not formal acceptance releases.
- This release listing does not mark product acceptance as complete.

<!-- RELEASE-END -->

See the [release sync guide](docs/release-sync.md) for how the summary is generated.

</details>

## Unpublished Windows installer guidance

The issue #2 correction is absent from the official 1.1.1 downloads. With the corrected Setup EXE only, use this read-only check before installation.

`.\ShadowPlayer_1.1.1_x64-setup.exe --check-only | Out-Host`

Back up learning data and workspaces first. The check does not prove installation will succeed on every Windows 11 device. See the [installer guide](packaging/windows/beta/installer/README.md#issue-2-unpublished-preflight-candidate) for result codes and safe troubleshooting.
<!-- OpenAI-Codex_issue02_docs -->

## Unreleased / local review candidate

The game library can describe installed games, windows, links and custom sources. Add entries manually without scanning or requiring a recognized platform. A game can have multiple sources, including sources with the same locator on different platforms. Platform names are compared after trimming surrounding whitespace. Source entries do not launch applications or grant capture, learning or control permission. Review each permission and its evidence for the selected source. Changing the game or source clears the active grant. Selecting the same entry again preserves it. A newly added source still requires review. <!-- OpenAI-Codex_GitHub01 --> <!-- OpenAI-Codex_main_rules -->

Debug smoke mode includes a synthetic game-library check for source selection and authorization. It does not launch games or verify capture, learning or control on a device. <!-- OpenAI-Codex_main_rules -->

The local evaluation workspace includes manual sample entry, training and evaluation without an additional AI provider. Review the selected game and source before using samples. Manual observations and scores do not establish independent acceptance. Settings and data management provide separate review steps for local copies and recovery. Keep backups of original data. <!-- OpenAI-Codex_GitHub01 -->

If the game library or any game's learning workspace, record draft, visual labels or evaluation has unsaved changes, ShadowPlayer prompts before exiting. Choose **Cancel** to return to editing or explicitly discard and exit. Stopped drafts from another game remain included in the exit warning. The app does not save them automatically. <!-- OpenAI-Codex_main_catalog --> <!-- OpenAI-Codex_main_rules -->

Compact and overlay windows receive state from the main window and send commands back for handling. A stop generation can revoke active work across same-user instances. A notification cannot grant permission or resume work. Platform behavior, physical input and real-game acceptance remain unverified. The established display-language baseline is English (US and UK), Traditional Chinese (Hong Kong and Taiwan), and Simplified Chinese. Japanese and Korean translations remain in progress. <!-- OpenAI-Codex_GitHub01 -->

Edit optional Home cards on Home. Settings handles the other preferences. After consent, the optional ten-lesson guide can be skipped or reopened. Its diagnostic preview includes only the selected categories of fixed local status information and sends nothing. <!-- OpenAI-Codex_GitHub01 -->

Companion layouts can be kept per game for the current session. The two compact windows have separate layouts. Evaluation checkpoints are enabled by default at ten-minute intervals of eligible activity, with three rolling and up to three locked checkpoints per game. Restoring a checkpoint leaves tasks stopped until you start them again. <!-- OpenAI-Codex_GitHub01 -->

The data centre runs one background check or operation at a time. Cancel while checking, before the first write. Once writing begins, the app waits for the result or rollback before closing or changing context. Withdrawing consent retires the request and hides its receipt path. A completed write cannot reopen the old view or restore permission. If the data changes before a reviewed operation commits, review the conflict again for each attempt. Private drag bindings apply to the current data view, with move controls available when dragging is unavailable. Japanese and Korean preview only supported labels and fall back to English for unlisted text. Switch back to an established language in Settings. <!-- OpenAI-Codex_GitHub01 --> <!-- OpenAI-Codex_main_rules -->

Stop remains active locally if notification to other instances fails. Retry notification before unlocking. Old direction receipts cannot restore access, and evaluation evidence is scoped to the selected source. After restart, load saved preferences explicitly. An earlier valid revision can be loaded while unreadable copies are preserved. Copy stores outside the original directory without replacing source files. Data imports retain uncertain transaction records for review and reject stale saves. Same-repository PRs targeting Source_Code define hosted Windows and Ubuntu desktop checks, a Linux preview contract check and a read-only static Pages package check against the current or explicitly paired website. Device and release acceptance remain unverified. <!-- OpenAI-Codex_GitHub01 -->

The candidate uses a single Windows file-information handle binding and updated Slint scroll aliases. Synthetic smoke coverage is defined for 11 pages and for stop and unlock without automatic resumption. The five-language baseline remains unchanged. <!-- OpenAI-Codex_main_notes -->

On Windows, new stop notifications, input leases and guidance records explicitly use the current user as owner. Existing files that fail verification are rejected without changing permissions or replacing their data. <!-- OpenAI-Codex_main_notes -->

Data centre backup, restore and sync verify the source before copying, including a full-store backup. Stale, damaged or busy operations are rejected, and uncertain records are retained for recovery review. The cross-process regression design launches the same test executable as a child with a fixed handshake to check stop generations and input leases. It does not run two full desktop apps. Narrow-window toolbar and settings scrolling are adjusted. GitHub PR checks are designed to run the Slint keyboard and rendering example on Windows and Ubuntu using synthetic events. Physical multi-window input, product controllers and full-page pixel acceptance remain unverified. <!-- OpenAI-Codex_main_notes -->

## Native desktop development

Snapshot 1.1.1 is the published Rust/Slint desktop release. The desktop uses a local Python engine for learning files and workspace operations. AI assist remains Coming soon.

In Signal Catch Teach, overlapping nonzero manual and controller input or conflicting manual directions pause teaching and clear held input. Release the controls and wait for neutral before resuming with fresh input. You can select multiple devices and demonstrate them separately over time. During manual probes and Teach, the app checks the same controller slot against in-memory product and capability data on Windows or the current connection node on Linux. If the controller changes or cannot be verified, review and bind it again. These checks cannot establish a unique physical serial number. Identical controllers may remain indistinguishable. <!-- OpenAI-Codex_docs_as -->

If Teach loses focus, it pauses and clears held input. Release the controls and resume with fresh input. In the workspace editor, mixed line endings are preserved for unchanged text. A change only to newline style is not saved. More extensive edits may change line endings.

After switching language, wait for the new labels before confirming a Knowledge review. Steps keeps the current page when its contents are unchanged and refreshes stale contents.

For local video review, the candidate measures the source timestamp origin and reads frame timing before timestamp adjustment. [FFmpeg 8.0.4 setpts](https://github.com/FFmpeg/FFmpeg/blob/n8.0.4/libavfilter/setpts.c#L194-L202) clears frame duration, so timing must be read before that filter. The last frame must still cover the end of the selected interval. Saved frame details show image change and a whole-image displacement estimate when available. An unavailable estimate is unknown, and a first-frame zero does not establish that the scene was still. These values do not identify objects, keys or speed.

For Snapshot 1.1.1, a bounded local MOV header fallback checks the sample description only when an MPEG-4 mp4v probe explicitly reports zero width and height. Positive dimensions use the normal probe path. If the fallback cannot be verified or later dimensions disagree, the candidate refuses it. <!-- OpenAI-Codex_studio_docs_ag -->

A portable video export may be saved and read back without a verifiable source binding. If independent binding cannot be verified, keep the verified export and inspect the source carefully before managing it. Reloading an export does not grant permission to delete an original. <!-- OpenAI-Codex_studio_docs_ag -->

Before removing video data, review what remains. Unlinking removes the reference and leaves the original file in place. If results were shared across several clips, export and verify a new copy of the affected group before confirming further actions. Other groups are unaffected. <!-- OpenAI-Codex_docs_app_aq --> **Clear in-memory cache** removes session memory only and does not free disk space or delete the original. **Delete original** is a separate permanent action with two confirmations; Cancel is the default. Deleting the original leaves saved features, annotations and exports. In a short window, scroll to read the warning and use Cancel if anything is unclear before either confirmation. Saved evidence can be viewed without the original, but review actions require the current authorized evidence and a verified receipt. Reconnecting an original alone does not restore review permission. Authorize the area as needed and analyze again for new evidence. <!-- OpenAI-Codex_studio_docs_ac -->

In **Teach**, select your input sources and bind each controller before starting. Choose **Start teaching**, then demonstrate with Left and Right in the focused Signal Catch window using the selected sources. Collect at least 12 valid samples with at least two distinct action values, choose **Stop**, then **Train**. If only one action was recorded, demonstrate both Left and Right in the next round. Choose **Open Imitate**, then **Start imitation**. Existing samples remain until the first valid input of a new teaching session replaces them. After a pause, provide fresh input to resume; a verified release can record neutral.

In **Teach**, review each selected device binding before starting. For an axis, open **Advanced calibration** to adjust its range, dead zone or one-way settings. **Reverse direction** changes the sign of movement. Apply the binding to use the changes, or discard the draft to keep the previous binding. Selected devices with unapplied changes cannot start a round or read a sample. After pausing, release the controller and wait for the neutral check before starting or resuming. <!-- OpenAI-Codex_native111_docs_j -->
In **Learning data**, review the source of each example before exporting to a new ZIP. The opt-in v5 export retains exact per-row sources for the adopted model; older ZIPs remain readable. Loading a ZIP does not grant capture or input permission. For the native workspace game-folder open/create fields and learning ZIP load/export fields, you can paste a full local absolute path copied with one pair of surrounding double quotes. Check the unquoted target before confirming. Relative and remote paths are not accepted; this paste support does not apply to other fields. <!-- OpenAI-Codex_docs_app_ar -->

After successful workspace creation, the submitted name field is cleared. JSON files do not support SQLite record operations. Workspace edits remain drafts until saved. Save or discard them before switching or closing. In **Steps**, completed steps appear newest first with bounded, public before-and-after values when available; unsubmitted changes are excluded. The Files workspace shares a 500-step history for the current session. A truncation notice means some earlier steps are no longer shown. An export step records the copy operation and does not mean a new source was added. If a save response cannot be verified, the draft is retained. Check the file before reopening. In Game Monitor, use only the authorized source and a fresh frame for readback. Check for updates only with permission, then confirm the download and installer launch separately.

The 1.1.1 input guidance distinguishes the system pointer from an identified pen. Mouse and touchpad share the system pointer. The Linux X11 candidate can identify a driver-reported stylus only on the focused, app-owned Signal Catch canvas when matching XI2 evidence is available. If the source or event timing cannot be verified, the gesture stops. Physical pen compatibility and Wayland support remain unverified. <!-- OpenAI-Codex_studio_docs_x -->

For a retained video moment, select a locally verified frame from the currently authorized clip before manually annotating it. The frame time and the input time you enter are separate. An entered time must stay within the same evidence interval and at most 1,000 ms from the frame. Leaving a new annotation time blank uses the frame time. Leaving a correction blank keeps the previous input time. Rejected or unverified evidence does not train a model. If the source changes, only the old worker may finish releasing its lease. <!-- OpenAI-Codex_studio_docs_x -->

The hosted native journey uses synthetic actions. Synthetic frame preparation and analysis timings measure those stages only, excluding capture and display. They do not establish frame rate (FPS), human usability, physical-device or external-game compatibility, or 360 Hz performance. Hosted packaging checks passed for 1.1.1; physical-device and human acceptance remain unverified. <!-- OpenAI-Codex_native111_learning_docs -->

The proposed hosted Studio layout probe checks selected display scales and retains synthetic snapshots at 100% scale. These images do not establish human usability or release acceptance. <!-- OpenAI-Codex_studio_docs_aa -->

### Organizing workspace files

In the candidate workspace, save or discard any open draft first. Choose **New folder** and enter a relative path under the selected game root. The parent folder must already exist. To rename or move a selected JSON or JSONL file, choose **Rename selected file** or **Move selected file**. Keep the extension when renaming. Use . as the destination for the workspace root. These controls do not rename or move SQLite databases or folders.

Review the selected game, workspace and requested path in the confirmation before making a change. The app rechecks the selected root and file, and refuses an occupied destination. Cancel if the selection is wrong; an unconfirmed request does not change the workspace. Before a SQLite write, the candidate UI rechecks the workspace token, relative database path and record ID where applicable. The older compatibility entry point remains unchanged. Completed changes appear in **Steps**. Cancelled, rejected and unchanged actions do not add a step. If a change completes but the workspace cannot refresh or reopen the file, inspect the destination before retrying. <!-- OpenAI-Codex_native_docs_o -->

### Workspace copies and updates

In the candidate's workspace, save or discard the current file or record draft before choosing **Reload file from disk**. Confirm the reload to read the selected file again. If it fails, keep a copy of any retained draft before reopening the folder.

To copy data, choose **Import copy** or **Export copy** and enter a local absolute source or destination path as requested. Import accepts a file or folder; export asks for the destination folder for the selected item. Choose **Preview copy plan** and check the full source, destination, file count and size. Previewing copies nothing. Choose **Cancel copy plan** to change the selection or paths, or confirm **Copy items** to proceed. If the plan is stale, cancel and preview again. If a write or copy outcome is unknown, reopen the workspace and inspect the destination before trying again. Do not reuse an old confirmation or blindly repeat an unfinished operation.

In **Settings**, allow automatic update checks only if you want them, or choose **Check for updates now** for a manual check. An available update can be reviewed from Home through **Review in Settings**. Check the version, source and SHA-256 before confirming a download. Opening the installer requires a separate confirmation. A successful handoff does not confirm installation. Finish the system prompts and verify the installed version. If Linux reports that manual download is required, copy the official Releases address and open it yourself. Verify the version and SHA-256 before installing the matching package. Keep any downloaded file unopened if you decline installation. <!-- OpenAI-Codex_native111_docs_i -->

In **Settings**, language changes apply to the current session. Choose **Remember preferences** to retain display preferences for the account. This choice is separate from notice consent and network permission. The first screen offers English (US), English (UK), Traditional Chinese (Hong Kong), Traditional Chinese (Taiwan) and Simplified Chinese. Changing language clears the notice acceptance and remember selections so they can be reviewed again. Read the notice and explicitly accept it to continue; remembering acceptance is a separate choice. If you change language during an upgrade, review the data-cleanup warning again and reselect the required acknowledgments. Reset still requires separate confirmation and does not remove workspaces or exports. <!-- OpenAI-Codex_docs_app_ar --> <!-- OpenAI-Codex_docs_app_ap -->

In **Game Monitor**, capture temporarily reads the full selected window locally, then crops and masks it. Review the selected window, region and masks before authorizing capture. If the window identity or geometry changes, even when its name is unchanged, list sources and select it again, then review the region, masks and permission. Applying a new region or masks also ends access and requires renewed permission. <!-- OpenAI-Codex_docs_app_ap -->

After background video analysis, if the app lost focus, explicitly recheck the frames before reviewing them while the same authorization remains valid. Rechecking does not grant access or add a change to **Steps**. If authorization has ended, review the area permission again. <!-- OpenAI-Codex_studio_docs_ah -->

### Studio in Snapshot 1.1.1

Studio is included in Snapshot 1.1.1. Hosted checks cover synthetic workflows. Human acceptance remains unverified.

In **Game data**, save or discard the current draft before switching games, sections or selections. When existing records lack a new field, keep it optional first, fill it in every record in the category, then mark it required.

1. Open **Learning data → Files** and select the workspace folder you intend to use. Open **Game data**, choose an existing game or select **New game**, enter its name and review the change. Select the game before opening its data or video workspace.
2. In **Data** or **Catalogue**, use **Manage fields** to define text, integer, number or Boolean fields and mark required fields. Add an entry, fill in its fields and save the changes. Choose **By field** to filter entries with a field key or displayed label and a value, such as `name=Example` or `cost=3`. Boolean filters accept `true`, `false` or the displayed Yes/No labels. An empty or invalid filter shows no results. **All fields** restores general search. A field used by records cannot be removed while its key is still stored, including in deleted records or with a null value. Resolve the values first. Make a required field optional before clearing it. Changes to field definitions must remain compatible with existing records. Resolve incompatible values before saving.

   In **Bindings**, open **Manage profiles** to create or select a profile before adding a binding. Use **Review activation** to select the active profile, then return to bindings and enter the action. In **Edit steps**, choose a source, key or control and hold duration in milliseconds. **Add next step** creates a sequential step. **Join step (press together)** adds a control to the selected step. Use the step number to change its duration or remove the last key or entire step. Step 0 selects the last step. Controller slots appear as 1–16 and are stored as 0–15. Review each conflicting binding and its step number with **Locate conflict**, then save and confirm separately. Cancel discards the draft. <!-- OpenAI-Codex_studio_docs_af -->

   For a catalogue batch, create a local JSON file with the selected game ID and row values. Replace the fictitious ID below with the ID shown for your game. Add any fields required by its schema. In **Import / export**, enter the file path and choose **Preview import**. Review each row number, ID and status before confirming. New IDs add records, existing IDs with changed values update their records, and identical rows are skipped. Supply all values to retain for an update. Errors or an all-duplicate batch prevent confirmation. <!-- OpenAI-Codex_studio_docs_af -->

   ```json
   {
     "format": "shadowplayer-catalogue/1",
     "game_id": "0123456789abcdef0123456789abcdef",
     "rows": [
       {"id": "card-1", "values": {"name": "Example"}}
     ]
   }
   ```
   <!-- OpenAI-Codex_studio_docs_ad -->
3. Use **Import / export** to enter a local path and preview an import or export. Check the displayed operation and destination before confirming. Cancel leaves the proposed operation unapplied. **Steps** shows completed changes and offers a separate review before restoration.

To convert an older database, open **Files → Create v3 from v1/v2**. Enter the existing source and two unused .sqlite3 paths inside the authorized workspace for the backup and the new v3 database. Choose **Preview migration**, check the paths and record count, then confirm or cancel. The source remains in place. The separate v3 file is not automatically registered as a game or granted media or control access. If the result is unknown, inspect the files before starting a new preview.

In **Files → Inspect records / Save JSONL**, enter an absolute v2 or v3 database path within the authorized workspace. The candidate shows read-only model and evaluation totals and up to eight recent entries of each kind, ordered by ID. A model version or score may be unavailable. Scores have no specified unit and are not accuracy percentages. This view does not run an evaluation. Leave the destination empty for a read-only preview, or enter a new .jsonl path in the same workspace. Choose **Preview records**, review the source, count and destination, then choose **Save new JSONL** or cancel. The independent copy contains records only, without full history or training permissions. It is not registered automatically; open it in Files to edit it. Existing files are not overwritten. If saving has started, it cannot be cancelled. If the outcome is unknown, inspect the destination before starting another preview. <!-- OpenAI-Codex_studio_docs_qa -->

**Workspace history** lists recorded operations newest first. Older entries may include draft ranges. Current draft edits do not save files or records. Knowledge supports English (US), English (UK), Traditional Chinese (Hong Kong), Traditional Chinese (Taiwan) and Simplified Chinese. Changing the display language preserves draft values and invalidates an open review. Cancel that review and start it again in the selected language before confirming. A failed submission can retain the latest local edits. If a write may have occurred, inspect the saved data before submitting again. <!-- OpenAI-Codex_studio_docs_aa -->

### Paged editing and local video preview

In **Learning data → Files**, open a JSON or JSONL file. Use **Previous page** and **Next page** to move through the editor. Pages target up to 80 lines or 64 KiB when navigating. All pages share one complete in-memory draft. Changing pages does not save it. Choose **Save** to save the full document, which is limited to 4 MiB. An edit can make a page larger until you navigate again.

In **Learning data → Video learning**, select a clip and choose **Read video size** to get its dimensions for pixel coordinates. Reading the size does not authorize or play the clip. Set the visible rectangle and masks, then choose **Review area permission** and confirm the displayed area. Changes to the area or masks require another review.

After authorization, choose **Play preview** under **Local preview**. The app prepares and verifies the masked clip before displaying it. The preview is local and silent and does not write training data. Use **Pause preview**, **Resume preview**, **Stop preview** or the clip timeline to control playback. Preview sampling is capped at 15 frames per second. The 48 MiB limit applies to the RGB preview buffer, not total app memory or analysis speed. These controls are available in Snapshot 1.1.1. Physical acceptance remains unverified.

<!-- OpenAI-Codex_studio_docs_u -->

### Local video learning

To register several local videos, enter a shared start and end time, then choose **Add multiple videos**. Paste one absolute local file path per line or drop files into the list for review. The batch accepts 2–16 files and up to 256 clips in total. Each interval can be at most 120 seconds and must end by one hour. Supported extensions are MP4, MKV, MOV, AVI and WebM. Network paths, duplicate paths and unsupported files are rejected.

Review the draft list and times, then choose **Validate and add batch**. The app checks the selected files before registering the batch in one save. Adding clips does not play them, apply masks or start learning. If validation is cancelled or fails, no partial batch is added. If the save cannot be verified, inspect the workspace before adding the files again.

For each selected clip, set its own visible rectangle and masks in original video pixels, then choose **Review area permission**. Confirm the exact area before starting analysis. A new clip has no area permission, and changing its masks requires another review.

An independent result requires locally confirmed observations and a supported prediction. After export, the candidate checks the separate stored copy by reopening it and checking the prediction against at least two matching confirmed observations at distinct times. An export may be saved without a verified independent result. In that case, review the source and export again before relying on it. Saved video data includes earlier review decisions. Imported reviews require explicit trust and do not grant access to the original video or by themselves verify an independent result.
In **Learning data → Video learning**, select the game and add a local clip with its start and end times. Enter milliseconds or H:MM:SS.sss. Each clip may span at most 120 seconds, and its end must be at or before one hour. Set the visible rectangle and any masks in **Setup**, then choose **Review area permission**. Check the clip, rectangle and masks before confirming. Changing masks requires new authorization. A saved reference alone does not grant permission to analyze a clip.

In a narrow window, the top of Clips summarizes batch drafts, the selected clip, area authorization and draft masks in the selected display language. Editing an approved area or a mask draft requires a fresh review before analysis. <!-- OpenAI-Codex_docs_as -->

Choose **Start analysis** only after authorization. Analysis requires the packaged, verified FFmpeg and FFprobe tools. If they are missing, disabled or cannot be verified, decoding is unavailable. Do not substitute an unverified executable. The progress display shows the last validated read position in the requested interval when available. It is not an estimate of remaining time or a measure of completed training. You can pause, resume or cancel the job. Cancellation does not save partial samples. The candidate keeps bounded representative evidence, and it does not establish the meaning of a game scene from one frame.

In **Review**, inspect the proposed observations and explicitly confirm, correct or reject them. **Predict this frame** uses local evidence and may return no supported result. A prediction is not a confirmed annotation. Link only the controls, objects or catalogue entries you have entered in **Game data**. These labels describe your examples and do not establish complete game recognition.

In **Storage**, enter a new absolute local path and choose **Export video learning results for this game**. The independent export covers the selected game video learning results, including clip identifiers, features, annotations, mappings, synchronization and model checks. Review the contents before sharing. It excludes original videos, media paths, permissions and other games. To import one existing file, trust the human annotations only if appropriate, then choose **Review import and merge**. Cancel if the proposed merge is unsuitable. Import does not authorize access to the original video. Use **Reconnect original** to select a source whose SHA-256 matches the reference, then review area permission again before analysis. **Review unlink** removes the reference, and cache removal leaves the original intact.

Original deletion is separate from unlinking and requires two confirmations, a verified independent result and checks for shared files. On Linux, removal also requires a supported local filesystem, a writable source owned by the current user in a private owner-controlled directory, and the required cooperative locks. Shared or unverified sources cannot be deleted through this flow. If recovery is requested or the result is uncertain, inspect the retained files before further changes. Successful store transactions retain bounded protocol-managed recovery copies; unrelated legacy backups are left untouched.

After unlinking or removing an original, retained video results can be exported again as a separate portable file. After closing and reopening the app, select the game and load the portable result to review saved evidence. Reloading does not restore area permission or deletion authority. The hosted check uses synthetic data; real-file acceptance remains unverified. A verified copy without a source binding grants no deletion permission. To review the original later, choose **Reconnect original**, select the matching file and review area permission again. If export or source binding is uncertain, keep the copy and inspect the source before retrying. <!-- OpenAI-Codex_studio_docs_aa -->

<!-- OpenAI-Codex_studio_r_docs -->
### Change history and recovery in Snapshot 1.1.1

In **Game data**, choose a game and finish or cancel edits before opening **Game and video change history**. This read-only view lists that game's knowledge and video changes, newest first. Use **Newer**, **Older** or **Latest** to navigate. Game-data restoration is reviewed separately under **Game data steps**.

In **Bindings**, select the active profile explicitly. Review the selected input source and control assignments before enabling a teaching session. The same controller axis, POV or button pair cannot be assigned twice to selected sources; reversing an axis or swapping the buttons does not make it a different control.

In **Files → Inspect records / Save JSONL**, a read-only preview explains why no new file can be created, including an empty source, a document over 4 MiB, a missing destination or failed editing checks. Choose a new destination and preview again when appropriate. A saved JSONL contains records only and does not copy full history or training authorization.

In **Video learning → Storage**, choose **Review recovery** only when the current session can verify one owned pending operation. Review the state and paths, then cancel by default or explicitly confirm recovery. A prepared operation may be cancelled or a staged original restored. If the state is unknown or cannot be verified, inspect the workspace and original manually, along with any staging file if present. Do not retry or delete files through this flow. Recovery does not authorize deletion or guarantee recovery after restarting.

<!-- OpenAI-Codex_studio_docs_v -->
### Visual labels in Game Monitor

In Snapshot 1.1.1, use a visible area you have permission to capture. Visual labels use local numeric features and your confirmed labels. The visual readout does not request AI services or send game input.

1. Open **Game Monitor**, select the intended window and choose **Review permission**. Check the source, scope and masks before confirming. Stop or revoke access when finished.
2. Open **Visual labels** and choose **Capture one frame**. Choose **Select area**, mark the same visible area each time and choose **Use visual area**. The area must be at least 16 × 16 pixels, at most 262,144 pixels in total, and clear of masks.
3. Enter a label and choose **Review and add label**. Confirm the selected region and label. Capture a fresh frame for each example. Collect at least two examples for each of two labels at the same position.
4. To optionally teach a direction, open **Teach a direction** after entering a label and selecting a fresh frame. Focus the direction example input area in ShadowPlayer and press **Left** or **Right** once without modifiers. Review and confirm the example. A direction suggestion requires at least two matching keyboard examples agreeing on the label and direction. No keys are sent to the game by this teaching or readout flow.
5. Capture a fresh frame and choose **Review readout**. A supported label includes its support count. A direction suggestion is read-only and requires fresh matching evidence. Unknown or conflicting results need more clear, independent examples.
6. Under **Manage labels and ZIP**, enter a full path to a new ZIP and choose **Export label ZIP**. Confirm the export. The visual v6 ZIP can include confirmed keyboard directions with bounded numeric features and region metadata, without image bytes. Existing files are never overwritten. To reopen, choose **Open label ZIP**, review replacement of the current labels and link the imported labels to a newly authorized area before reading. Older visual examples without actions remain usable for label readout.

Labels remain in memory until you export them. Watch for the unsaved-label warning before leaving or closing. Export first if you need to keep the labels. Loading a ZIP does not grant capture, AI or input permission. <!-- OpenAI-Codex_native111_docs_j -->
### Single direction and status details

In **Game Monitor**, keep the status and controls in view, then choose **List sources**, select the intended window and review permission. Open **Status details** for guidance when a control is unavailable. Under **Speed settings**, distinguish session targets from recent measured rates. Changing pages stops monitoring. Stop any live preview, then choose **Capture one frame**. Open **Single direction** and select a direction to review. Check the window, direction and focus change in the prompt. Cancel is the default. Confirm only if you intend to send that one request while the frame is still valid.

The request revokes capture access. It uses the selected window only and does not send global input or retry automatically. **Queued** means the request was queued, and the game may ignore it. **Rejected** means no retry was sent. If the result is **Unknown**, check the window before making a new request. Open **Status details** for the full message. Review permission again and capture a fresh frame before another request.

The candidate supplies guidance for unavailable controls and status details in English (US/UK), Traditional Chinese (Hong Kong/Taiwan) and Simplified Chinese (China). In **Settings → Language**, choose the display language. The current status and open status details update when the language changes, including during training or workspace operations. Remembering display preferences is separate from notice consent and network permission. The language choice also applies to the notice and controller guidance. Press **Esc** to cancel a confirmation. During a busy or authorized session, **Esc** prioritizes stopping the session and closes open panels. When idle, it closes the language or status-details panel. In **Visual labels**, follow the displayed source, frame and label requirements. A readout may be unknown or conflicting when examples are insufficient or inconsistent. <!-- OpenAI-Codex_native111_docs_h --> <!-- OpenAI-Codex_native111_docs_m -->

On Windows, Traditional Chinese (Hong Kong or Taiwan) selects Microsoft JhengHei UI and Simplified Chinese selects Microsoft YaHei UI. Other languages use the platform default. Rendering and fallback depend on the fonts available on the device. The layout probes cover representative Chinese glyphs and Studio layouts; they do not establish coverage of every character on every PC. See the [Windows font list](https://learn.microsoft.com/en-us/typography/fonts/windows_11_font_list) and [Slint font guidance](https://docs.slint.dev/latest/docs/slint/guide/development/fonts/). <!-- OpenAI-Codex_app_doc_aj -->

### Candidate safeguards and review

The 1.1.1 candidate asks for an explicit backup acknowledgement before replacing an eligible Windows installation. Silent setup alone does not acknowledge a backup. For recognized Windows MSI installations, the candidate checks the current account registration and the installed main executable identity and contents before replacement. If they do not match or cannot be verified, stop and leave the installation and data in place. Upgrade acceptance remains unverified. The Linux upgrade guard checks the installed tree against the expected package contents before replacement.

If a machine-visible uninstall entry shares the product GUID with a current-user installation, replacement requires verified Windows Installer identity, version, publisher and current-user scope. A machine or managed installation, another account, a restricted query or an ambiguous result stops replacement. Leave the installation and data in place. The candidate does not scan other accounts' files. <!-- OpenAI-Codex_docs_as -->

The 1.1.1 Debian preinst considers the transient `install reinstreq half-installed` state only when the actual 1.1.0 to 1.1.1 preinst upgrade context is verified. Per-file checks before and after replacement remain required. The [dpkg 1.22.6 unpack code](https://github.com/guillemj/dpkg/blob/1.22.6/src/main/unpack.c#L1318-L1345) documents the unpack sequence. <!-- OpenAI-Codex_docs_as -->

The first-use reset is limited to listed, recognized ShadowPlayer-owned private state for the current account. The 1.1.1 preference reset uses normal standard-user permissions. Back up anything needed separately before choosing **Clear and continue**, or choose **Cancel** to leave the state unchanged. The prompt does not create a backup. User-selected workspaces, exported files, other accounts and installer caches are outside this reset. Do not manually delete installed files or registry entries to bypass a failed check. Cancelling the reset prompt or letting it expire through inactivity retires its consent. An invalid request also consumes the reviewed plan. Check the profile again, review the warning and explicitly confirm a new plan before resetting. <!-- OpenAI-Codex_docs_app_as -->

In the native workspace, check the selected game folder and file before editing. A disk conflict can show the disk version read-only beside the draft. Review it before keeping the draft, or discard the draft to use the disk version. Save or discard record drafts before changing the selection. Database creation and workspace operations remain bound to the selected root identity.

In **Teach**, select and bind the intended input sources. Signal Catch accepts selected window input sources while the app is focused. Keyboard and pointer holds are tracked separately. Mouse and touchpad share the system pointer, so select **Mouse / touchpad** if the system does not identify the pen. Focus loss or conflicting input pauses practice. Release the controls, check the binding and press again to resume with fresh input. A failed or expired controller reading also pauses practice. Use the Home steps for first-run guidance and open status details for additional information. <!-- OpenAI-Codex_native111_docs_l -->

Update actions recheck the current local permission and profile identity before proceeding. Network checking, downloading and installer handoff still require their respective consent. A change in context can cancel a pending action. The candidate carries bounded, masked RGB frame data through a local pipe for authorized live monitoring and analyzes it in the desktop. Synthetic comparisons measure JSON and RGB decoding and analysis cost only. They exclude capture, I/O and display and do not establish game frame rate or 360 Hz performance.

Hosted Windows and Linux checks passed for Snapshot 1.1.1. Human usability, physical-device behavior and real-game performance remain unverified. AI assist remains Coming soon. <!-- OpenAI-Codex_native111_docs_f --> <!-- OpenAI-Codex_native111_docs_k -->

### Data-layer behavior in Snapshot 1.1.1

The candidate separates per-game input bindings, manual game knowledge, video evidence and reviewed labels. Manual and imported records do not become training samples automatically. Promoting an observed action or observation requires explicit review of the same revision and its digest. Imported authorization and review references still require independent trust checks.

The single-game SQLite store reads v2 and v3. Reading v2 leaves it unchanged. A changed manual document can convert the in-memory store to v3 before a verified snapshot is published. An explicit compact migration writes a separate v3 file and an exact backup. Document history retains revisions using checkpoints and bounded changes. Unchanged documents do not create revisions.

The registered-root repository checks the selected root and game identity before publishing a snapshot. On Windows, file checks compare the file identity, size, modification time, link count and creation time across path and open-file views. A changed or unverifiable identity blocks the operation.

Opposing controller components are checked before they are combined. Conflicting controller directions or overlapping nonzero manual and controller input pause practice. Release the controls and resume with fresh input. A verified neutral value remains distinct from unavailable input.

The hosted Studio exchange checks synthetic data between Linux, Windows and Linux. Its seven files are joined by review.spvideo, created through NativeVideo export, explicitly loaded, used for prediction without the original video and exported again using synthetic storage substitutes. Other exchanges retain seven files. The Studio checks cover database snapshots, bindings, manual knowledge, video evidence and the numerical model, with receipt, identity, size and SHA-256 checks. Human acceptance remains unverified.

These data-layer components do not themselves capture or decode video, dispatch input, establish authorization, or remove original recordings. A separate FFmpeg source preflight is designed to verify the official source signature and report a SHA-256 on hosted runners. The source hash is not yet pinned, the build remains gated, and no decoder is bundled or connected by this change. The preflight does not compile or run the source. <!-- OpenAI-Codex_q2_docs -->

### Additional Snapshot 1.1.1 controls

The following controls are available in Snapshot 1.1.1. Real-device verification remains pending.

- Local video review can show up to two bounded motion cues within the authorized area. They are short-term estimates from adjacent decoded frames, subject to masks and evidence checks. They do not identify a character or establish which input occurred. An ambiguous or stale pair may show no cue.
- In Files, the legacy database preview can show counts for sessions, observations, actions, outcomes, annotations, model versions, evaluations, samples and changes. If the inventory is unavailable, it is marked as such. The independently saved JSONL contains the old records only. It does not contain the full inventory or history and grants no training permission.
- A ZIP must be reviewed before adopting an available base model. Review the file metadata and make a separate choice to use the model. Previewing does not enable a strategy or grant capture or input access. Additional ZIP contents are not automatically enabled.
- The consent-screen language choice can be remembered only when preference storage is explicitly enabled and still valid. A language change cannot grant or restore storage consent. In Game data, fixed Knowledge labels follow the selected display language. In short Practice windows, the layout reserves space for the device controls and status.
- On X11, a pen hold requires fresh matching input evidence. If the hold cannot be verified, stop and use fresh input before continuing. Physical pen behavior remains unverified.
- Video storage can show each clip's recorded size and shared reference count when the inventory is verified. Unknown or shared references can block original deletion. A shared result requires a new verified export before separately reviewing another original. If an operation's outcome is uncertain, inspect the workspace, original and any staging file if present. Do not retry or delete files through recovery.
- File identity and receipt checks do not eliminate every same-user concurrent replacement race on all POSIX filesystems. Keep independent backups and inspect uncertain results before further operations. No hardware or real-game acceptance is established.

<!-- OpenAI-Codex_studio_docs_ai -->


## Native desktop guide

The following steps describe Snapshot 1.1.1. Hosted checks use synthetic data. Real-device and game acceptance remain unverified.

- In **Game data**, select the game and use the paged lists to find records or bindings. Use **Locate** on a binding conflict to find the affected entry even when a filter or another page hides it. Review both mappings. In input device settings, check button pairs on the same device for partial overlap and apply or discard changes before using the device.
- In **Bindings**, for a selected saved binding with an available key combination, changing the display language updates the local combination summary and conflict labels. Your entered values are preserved. If a review was open, review it again before confirming. <!-- OpenAI-Codex_docs_as -->
- In local video learning, select a proposal and inspect its clip, authorized area, masks, time, proposed links and observed input. Choose **Confirm displayed value**, **Reject selected proposal** or **Correct selected proposal** explicitly. A correction uses the selected evidence time and area. **Add a new annotation** creates a separate entry. Without verified local evidence and available names, confirmation is unavailable. Saved sync anchors provide unverified time estimates only.
- Adding or correcting an annotation is blocked if another confirmed annotation has the same evidence ID, binding, item, card and input time. Different links or input times are allowed. Existing history is unchanged. Cancel the correction to close the editor. When the evidence is still current and correction is available, focus returns to the correction button. <!-- OpenAI-Codex_docs_as -->
- A preview may decode up to one second before the target within the authorized scope to prepare masked motion information. Frames before the target are not published as preview frames. Use only frames returned within the requested [start, end) interval. The end is excluded. The output is not trimmed a second time. At 2 fps, [0, 500) ms publishes only the 0 ms frame, while [0, 501) ms can also publish the 500 ms frame. Authorized preview warm-up may read earlier frames for masked motion history without publishing them. If timestamps or coverage through the requested end cannot be verified, decoding is refused. Review the area and masks before authorizing access.

To inspect an exact retained frame, authorize the clip area and select its time under **Choose a retained frame**. Choose **View this moment** to request the masked frame in Local preview. Selecting a time alone does not play, seek or record. Use Tab to move through retained frames and bring the focused row into view. Check the selected clip title and interval. In a long review, use the Up and Down arrow keys to scroll. <!-- OpenAI-Codex_docs_bb --> Stop an active preview first. If the retained evidence has expired, analyze the authorized clip again. <!-- OpenAI-Codex_studio_docs_af -->
- **Game Monitor** shows no recent measurement until a completed sample is available and clears stale measurements. Targets apply to the current session. Follow the input guidance to select devices and apply required bindings before starting Teach or Practice.
- In build information, a source checkout can report **Build source not verified**. Use the displayed source identity only when verified. Hosted video decode checks report a fixed failure stage for diagnosis. Inspect the corresponding hosted build record for acceptance results.

### Teach and Imitate in Snapshot 1.1.1

Open **Teach** from Home. Keyboard is preselected for a new session. If the input selection has changed, open **Input devices** and select **Keyboard**. Choose **Start teaching**, focus the play area and alternate Left and Right. Collect at least 12 samples with two distinct action values, then **Stop** and **Train**. The readiness message explains whether more samples or a different action are needed. A new round replaces the current examples only after the first valid input. Training updates the installed model explicitly.

Language selection and keyboard focus are separate. Tab moves focus among the five language choices without changing the selection. Enter activates the focused choice. The hosted first-journey probe is intended to use Tab and Enter for **Open Teach**, **Start teaching**, **Train**, **Open Imitate** and **Start imitation**. It stops teaching with Esc after collecting samples. <!-- OpenAI-Codex_docs_as -->

If a usable model exists and the current round has too few samples or insufficient action variety, choose **Use existing model** on **Home** to open **Imitate**. Choose **Start imitation** there to begin. <!-- OpenAI-Codex_docs_as -->

Open **Imitate** and choose **Start imitation** to use the trained model. The round shows training coverage in steps: adopted predictions, insufficient examples and conflicts. These counts describe decisions used or withheld during the round and do not measure accuracy. For insufficient support or conflicting inputs, return to **Teach** and demonstrate the relevant situations again. <!-- OpenAI-Codex_studio_docs_af -->

### Create a game from a knowledge backup

Snapshot 1.1.1 adds **Create game from backup** in **Game data**. Open it even when the selected workspace has no games. Choose the local knowledge backup and enter a new game name. Review the source, new ID and record counts before confirming. Cancel leaves the workspace unchanged.

The restored game has a new, unique ID and includes the manual fields, catalogue cards and input bindings from the backup. It does not copy source videos, training samples, permissions or workspace change history. The original game and backup remain in place. Use the existing game directly when a separate copy is unnecessary.

Export knowledge to a new .json or .spknowledge file in the authorized workspace. The export and restore review lists counts for manual records and fields, catalogue cards and fields, profiles, bindings and nested history. Creating a separate game does not copy the source file's private path into its workspace history. <!-- OpenAI-Codex_studio_docs_finish_ai -->

### Review references before removing an original video

Reference checks cover all games in currently registered roots, including games not yet opened. They cannot establish historical references, disconnected roots or references outside those roots, and do not scan the disk. If the result is uncertain, cancel or unlink only the reference. The check grants no permission to read a new original or delete a file. Unknown or shared references block original deletion.

Original deletion requires a separately verified export and two explicit confirmations. Both confirmation steps default to Cancel. If the reference or export cannot be verified, keep the original. An uncertain result requires inspection before another attempt. If an archive is retired after refusal, create and verify a new export before proceeding. <!-- OpenAI-Codex_app_doc_aj -->

If several videos share a verified result, deleting the first original retires that shared result for deletion review. Before deleting the next original, export the game results under a new filename, reload and verify the new copy, then complete both confirmations for that original separately. <!-- OpenAI-Codex_studio_docs_af -->

After a successful independent JSONL save or SQLite migration, the workspace records one step for the operation. In **Learning data**, choose **Files → Refresh files**, then open **Steps** to see the refreshed history. Drafts, cancellations and unchanged operations add no step. If recording a file step fails after the file operation succeeds, the successful file operation is not resent. Refresh that workspace and inspect the visible warning. <!-- OpenAI-Codex_studio_docs_finish_ai -->

Video shared-reference counts cover only registered sources whose identities can be verified. On POSIX, file identity checks cannot eliminate every concurrent replacement race with a non-cooperating process running under the same user ID. Keep independent backups and inspect uncertain outcomes before taking further action. <!-- OpenAI-Codex_studio_docs_finish_ai -->

### Custom analysis targets

In **Settings**, custom key and full-frame analysis targets accept whole numbers from 30 to 360 Hz. The full-frame target must not exceed the key target. An unapplied draft is retained when you change pages. Apply or discard it explicitly. These values are targets. Only a recent completed measurement indicates observed analysis speed, and it does not establish game performance.

These additions are in Snapshot 1.1.1. Real-device verification remains pending. <!-- Signature: OpenAI-Codex_studio_docs_y -->
<!-- Signature: OpenAI-Codex_studio_docs_w -->


### Home and local video review

On **Home**, choose **Open Imitate** when a model is ready and select **Start imitation** on the next page. To use new demonstrations, choose **Open Teach**, review the samples and select **Train** when ready. Opening either page does not start a session or train a model. In the native candidate, use **Learning data → Files → ZIP packages → Load ZIP** or **Export ZIP**, then enter the full existing or new ZIP path and review the operation. Export to a new path and keep a separate backup of your workspace.

During authorized local video analysis, a bounded motion cue may describe a change near the center of the selected area. It uses successive decoded frames, which need not be adjacent rows in the review list. Masks and ambiguous or insufficient evidence can leave the cue absent. A short-term estimate cannot identify a character or establish which input actually occurred.

Timing comparisons use locally confirmed human annotations for matching inputs. The offset is the annotated input time minus the frame time. These values are not measured key presses, and the comparison may be absent when there is insufficient consistent evidence.

Each probe or decode process has a separate 512 MiB memory limit. Windows source development requires official stable Rust with rustc 1.100 or newer to enable this workflow. Older builds cannot start the protected video process. End users do not need to install Rust. These candidate changes remain unverified in hosted or real-device acceptance. <!-- OpenAI-Codex_studio_docs_z -->

### Saved video predictions and portable results

In **Video learning**, Snapshot 1.1.1 shows **Saved replay** and **Other sources** for saved evidence. Saved replay may include evidence from the selected clip. Other sources excludes the selected file and aliases with the same SHA-256. It compares the same visible rectangle and masks and requires agreeing nearby labels from at least two distinct other file hashes. A re-recording or re-encode can have a different hash while coming from the same session. Distinct hashes cannot establish independent recording sessions or authorship.

A suggested label needs explicit review. Missing, conflicting or unfamiliar evidence can leave the suggestion unsupported. A displayed input-time offset, when available, is an estimate from human annotations. It does not measure a key press. Imported reviews require an explicit decision to trust the annotations. A matching checksum does not establish who authored them. Unverified suggestions do not automatically send input or become confirmed training annotations.

After an original is removed through the separately confirmed deletion flow, saved results and portable exports remain available. You can inspect saved evidence without granting access to the original again. To play the original later, reconnect the matching file and review area and mask permission again. <!-- Signature: OpenAI-Codex_studio_docs_ab -->
On **Home**, follow **Learning data → Files → ZIP packages**. Choose **Export ZIP**, enter a new full path, select **Export**, then review and confirm. If no trained model is available, clear the ZIP path, resolve pending changes or recovery, and choose **Open Teach**. Train a model before returning to export. To reopen a ZIP, choose **Load ZIP**, enter the full path to the existing file, select **Load**, then review and confirm. Loading does not restore capture or input permission. <!-- OpenAI-Codex_app_doc_al --> <!-- Signature: OpenAI-Codex_studio_docs_ab -->

### Studio creation and review refinements

These refinements are in Snapshot 1.1.1. In **Game data**, choose **New game**, enter a name, then choose **Save changes**. Review the proposed creation and select **Confirm** to publish the game with its initial knowledge record. A duplicate name or stale review is rejected. Refresh and select the intended game or start a new review. If the write result is unknown, refresh and inspect the game list before trying again.

In **Video learning**, saved results can be reviewed and exported after the original file has been removed. Reload the portable result to inspect its saved evidence. This does not authorize the original, its area or deletion. To review the original again, reconnect the matching file and review the area and masks again.

The candidate's relevant controls include English (US), English (UK), Traditional Chinese (Hong Kong), Traditional Chinese (Taiwan) and Simplified Chinese. On the consent screen, read the linked terms and privacy notice, select the agreement checkbox and choose **Continue** when the profile is ready. Opening a notice alone grants no permission. Review and confirmation controls remain separate.

<!-- OpenAI-Codex_studio_docs_ae -->


### Video mapping and workspace drafts

In **Video learning**, choose distinct source and target clips and enter an anchor time in milliseconds within each clip's start-inclusive, end-exclusive interval. Save the mapping. Consistent anchors estimate time in either direction within the overlapping intervals. Conflicting anchors make estimates unavailable. Estimates never confirm annotations.

To correct one mapping, select it and choose **Correct selected mapping**. Review the mapping ID, current values and both new times, then choose **Confirm correction**. The source, target and direction stay fixed. **Cancel** leaves the mapping unchanged.

If a historical time mapping is invalid, the candidate may show it read-only. Keep the workspace and original video. If a temporary file is mentioned, preserve it too. Do not retry, delete or rename it. The reminder covers the selected workspace's guarded journal and grants no file or media permission.

For retained moments, select a displayed time in the compact list to see its details, then choose **View this moment**. Selection alone does not play, seek or record. Only a current verified moment can be selected. A confirmed export to a new destination does not count as a manual draft edit. Other changed fields still need to be saved or discarded.

Stop using a source before choosing **Reconnect original**. The candidate checks the selected local file's identity and SHA-256 around the change. Reference checks cover verifiable registrations in the opened workspace only. Original deletion requires a verified independent export and two confirmations, both defaulting to Cancel. Inspect uncertain outcomes before any further action.

Within one game, different physical originals can be read concurrently. Changes require exclusive access and may be refused while a source is in use. Stop the active read before retrying a rejected change. These checks coordinate cooperating app processes and do not establish permission to access another source.

In the JSON/JSONL editor, **Draft edits** shows up to the 12 most recent changes in the current draft session. Entries show byte ranges and inserted or removed byte counts. The ledger retains no original text or paths and is not saved as workspace history. Save or discard the draft separately.

In **Files**, the Save, Discard draft and Reload file confirmations identify the workspace and filename when the target is known. Check both before confirming. <!-- OpenAI-Codex_docs_app_an -->

Local motion-block cues are bounded estimates from successive masked frames. A cue can be absent when texture, timing, visibility or matching is insufficient. A moving block does not establish a semantic object, a character identity or an actual input. Review suggestions explicitly.

In **Video learning**, clearing the selected video's current memory cache requires explicit confirmation. Saved results, exports and the original video remain. This does not free disk space. If you are viewing the video, authorize its screen area again before analyzing it. <!-- OpenAI-Codex_docs_app_an -->

Cancelling or letting the cache review expire before final confirmation leaves the cache unchanged. If final confirmation was sent and the reply cannot be verified, video operations for the selected game are blocked in this session and temporary analysis permissions and evidence receipts are revoked. Saved learning data, original videos and user-managed workspaces remain. Do not retry. Inspect the workspace before starting a new session. <!-- OpenAI-Codex_docs_as -->

In **Video learning**, open **Trace start** to choose one of nine points in the authorized crop on the first frame. The center is the default. The choice applies to the next analysis, not the current preview, and does not expand authorization. A local estimate needs at least three consecutive valid frames, a stable background and reliable texture. Unreliable tracking stops the trace. It does not identify the subject, establish a key press, save a trajectory or produce training data. <!-- OpenAI-Codex_docs_as -->

To add or correct an annotation, link at least one Game data entry. In the candidate, keyboard focus scrolls the relevant annotation controls into view. An exported result can be imported independently into an empty database for the same game, preserving the interleaved review order. When both databases contain reviews, cross-record ordering may change and conflicts may be rejected. The original video and its permissions are not restored by import. <!-- OpenAI-Codex_docs_app_an -->

For current verified evidence, a locally confirmed or corrected annotation can show whether its recorded input time is earlier than, equal to or later than the frame. This is annotation timing, not a measured key press. Older review records remain available to inspect. <!-- OpenAI-Codex_docs_as -->

The candidate tightens Home spacing in narrow windows and uses a wider side-by-side Practice layout when space permits in short windows. In a short window, choose **Pages** to open the collapsible navigation and **Close pages** to return to the current page. Use **Language** to choose English (US/UK), Traditional Chinese (Hong Kong/Taiwan) or Simplified Chinese. Draft values remain unchanged when switching language. If a draft is suspended, copy it before discarding and reopening Game data. A language change does not confirm a pending review. These controls are in Snapshot 1.1.1. Human acceptance remains unverified. <!-- OpenAI-Codex_app_doc_al -->

The candidate keeps each Practice round statistic with its value. In short Files layouts, open **Create v3 from v1/v2** for migration or **Inspect records / Save JSONL** for a records copy. The active tool has its own scroll area. Use Tab or Shift+Tab to reach fields and actions below the fold. Migration requires two new paths for the backup and v3 copy. The source remains in place and the copies are not registered automatically.

In Teach, select the source that actually sends movement. Mouse and touchpad share the system pointer, including devices that emulate a mouse. Pen is separate only when the system identifies it. With Keyboard selected, use the arrow keys or hold Space or Enter on a focused left or right button.

When a time correction expires before saving, keep the draft values, select the mapping again and review the source and target times before submitting. If a write or export cannot be verified, inspect the workspace and any original or staging files before taking further action. Do not retry an uncertain write directly.

Snapshot 1.1.1 includes a synthetic multi-source merge and fresh-reader check for independent video exports. Acceptance should also check that another process can read the retained results without restoring source or deletion permissions. Human acceptance remains pending. <!-- OpenAI-Codex_doc_app_am -->

## Quick start

In Snapshot 1.1.1, open **Teach**, select and bind your input sources, then start teaching in the focused Signal Catch window. Collect at least 12 valid samples covering two actions, stop and choose **Train**. Open **Imitate** and explicitly start imitation. AI assist remains Coming soon.

### Legacy walkthrough (Snapshot 1.1.0)

These controls describe the published Snapshot 1.1.0 interface and use English (US) labels. The whole exercise uses the built-in game, with no AI account or external game required.

### Teach Signal Catch

1. Read the first-run notice. To proceed, select **I have read and agree to the linked terms and privacy notice**, then **Continue**. Remembering your decision is optional.
2. On **Home**, choose **Try Signal Catch** to open **Teach**, then choose **Start Teach**. If asked to replace a demonstration you want to keep, choose **Cancel** and export it first.
3. Focus the game canvas and move the paddle with **Left** and **Right**. Finish the round with at least 12 valid aligned examples covering two distinct actions so the app can retain a model.

### Watch it imitate

1. Open **Imitate** and choose **Start Imitate**. Watch the paddle respond in Signal Catch.
2. If the model is not ready, return to **Teach** and complete a round with enough examples. In Snapshot 1.1.0, use **Start supplementary Teach…** to keep existing examples. See **Teach and Learning data** below for the review step and limits. <!-- OpenAI-Codex_SourceCode04 -->
3. To end imitation, choose **Stop and clear session**, or press **Escape** while the game canvas has focus.

### Save and reopen

Export before closing ShadowPlayer. Keep a copy of the ZIP before testing another build.

1. Open **Learning data → Learning data workspace**.
2. Select **Learning data** and **Model (included in learning ZIP)**. Leave **AI operation / review log** and **Include round status and AI mode in the learning ZIP** unchecked for this exercise.
3. Choose **Export selected…** and enter a new ZIP filename. Export does not overwrite an existing file.
4. Check **Review local export** and choose the system **OK** button to save, or **Cancel** to stop the export.
5. Close ShadowPlayer, reopen it from Start, and return to **Learning data workspace**. Choose **Load local learning ZIP…** and select the file you saved.
6. Review **Replace local learning data**. Choose **OK** only if the current examples can be replaced. Choose **Cancel** and export them separately if you want to keep them.
7. Check that your examples and model are present. Open **Imitate** and try **Start Imitate** again.

## Data and permissions

- **Learning ZIP.** The default export keeps examples and the selected model in a local, unencrypted ZIP. The optional AI review log is a separate file. Review any data before sharing it. Reloading learning data does not restore screen capture, teaching, AI or input permission.
- **Workspace files.** Game workspace folders can hold JSON, JSONL and SQLite files. Copy each folder separately to back it up, including its recovery folders. A learning ZIP covers the selected learning content only.
- **Selected capture.** Game Monitor works with a source you explicitly authorize. Review the exact region and any masks before approving a visual read. Stop and select the source again if the app reports that it changed.
- **AI assist.** In Snapshot 1.1.0, AI assist is Coming soon. You cannot configure or contact a local or cloud provider. Existing review records remain available to read and export. Teach, Imitate and local learning work without AI. <!-- OpenAI-Codex_SourceCode02 -->
- **Evaluation scope.** Use Signal Catch for this walkthrough. The [hosted Windows checks](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/50966585734) cover synthetic data and installation behavior. Real-game performance, physical device support, live AI and compatibility with future builds still require separate verification.

<details>
<summary>Advanced learning and review</summary>

Some Imitate layouts place strategy controls and the report in a vertically scrollable right pane. Use the scrollbar or Tab to reach controls below the fold.

#### Local historical Teach review

Snapshot 1.1.0 does not configure or contact AI providers. Historical review instructions describe earlier development behavior. Existing review records remain available for local inspection and export.

**Historical steps for Snapshot v1.0.1 only.** From **AI assist**, choose **Configure AI…** and verify a text-only **Ollama local** model. In **Learning data**, choose **Compare selected human holdout…** and use completed human examples reserved for comparison. Review the selected row's numeric request and approve it separately before sending it locally. The comparison scores direction. Other continuous control values remain unchanged. If you change AI settings or leave the page, compare again before requesting another review. <!-- OpenAI-Codex_SourceCode04 -->

See the [learning files guide](docs/learning-files.md) for ZIP review and replacement, and the [archived review guide](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#local-historical-teach-review) for the detailed scoring and comparison export rules.

</details>

## Source and testing

The candidate Linux installed-window check accepts the standard X11 TrueColor layout with 24- or 32-bit depth stored in 32 bits per pixel. It compares bounded client samples across resize and ignores the unused or alpha byte. Unsupported layouts or a surface without sufficient variation cannot establish visible content. The native journey verifier accepts only a single bounded, fixed failure code from child stderr. Other output remains a failure. Hosted results for these candidate changes are pending. <!-- OpenAI-Codex_native_docs_o -->

The Linux hosted installed Teach probe uses a short-lived private D-Bus session without host services. Focus failure categories are diagnostic only and do not establish layout, journey or packaging acceptance. <!-- OpenAI-Codex_docs_au -->

The hosted Windows silent-rejection check reports fixed stages and numeric diagnostics without paths or user data. The rejection threshold and exit-code checks remain in place. Returning-profile Windows Home checks classify failures by reason. Linux and Windows first-journey checks distinguish stopped practice, paused practice and insufficient demonstration support. Synthetic cases cover clearly separated left and right demonstrations and irregular clocks. <!-- OpenAI-Codex_docs_as -->

The proposed hosted Windows check uses one temporary local standard account on a disposable VM and the same candidate fresh MSI. It cancels, rejects the old confirmation, rechecks and confirms, reopens the app, and checks that synthetic workspace and export files remain unchanged after removal. Existing and new acceptance scenarios still require execution on the same candidate commit. <!-- OpenAI-Codex_docs_as -->

For the Windows 1.1.1 full package, the full package places the three verified predecessor MSIs in the standalone MSI for one preflight. Setup contains that same MSI without duplicate recovery resources. Setup holds a lock during verification and handoff. Direct MSI recovery requires consent, one verified known version and a genuinely missing ordinary source. It repairs and rechecks the source but cannot hold a lock for the entire transaction. Unknown or altered inputs stop recovery. User workspaces and the system installer cache are outside this recovery. <!-- OpenAI-Codex_docs_as -->

Hosted diagnostics distinguish Windows profile handshakes and existing installation identity failures and identify Linux upgrade stages with bounded codes. Rejection and restoration requirements remain in force. The hosted runs passed; physical and human acceptance remain unverified. <!-- OpenAI-Codex_docs_as -->

The [`Source_Code` branch](https://github.com/KingsleyHK0323/ShadowPlayer/tree/Source_Code) contains the Python worker, the native Rust/Slint desktop candidate and the earlier .NET host. See Native desktop development for the candidate boundary and hosted workflow. From the root of a source checkout, run the mock application to create and verify a synthetic demonstration in a new file.

```powershell
python src/python/shadowplayer_worker/mock_app.py --record-demonstration .\demonstration.jsonl
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\demonstration.jsonl
```

See the [Windows workflow](.github/workflows/windows-beta.yml) and [Linux workflow](.github/workflows/linux-beta.yml) for pinned dependencies, platform setup and hosted-only checks. Use the same discovery command in an environment prepared for the Python suite.

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src\python'
python -B -m unittest discover -s tests/python -t . -v
```

<details>
<summary>Snapshot 1.1.0 desktop and update features</summary>

**Snapshot Version 1.1.0** is available as `Snapshot-v1.1.0`. See the [Windows packaging guide](packaging/windows/beta/ReleaseInstructions.md) and [Linux packaging notes](packaging/linux/README.md) for package details. The Snapshot 1.1.0 Windows packages are fresh-only. <!-- OpenAI-Codex_SourceCode01, OpenAI-Codex_SourceCode05 -->

**Frame-grid source and packages**

Snapshot 1.1.0 includes a dependency-free Rust core and Python bridge for masked difference-grid statistics.
After authorized preprocessing, the native core receives difference and visibility bytes, never original images.
It keeps no persistent records.
Unmasked native grid summaries reduce intermediate mask allocations. For fully visible frames, the grid counts each cell by area after validating the entire visibility input. Masked frames retain per-pixel visibility checks. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
The core writes each output statistic directly after validating all inputs; callers may provide uninitialized output storage. <!-- OpenAI-Codex_grid_refinement -->
Python/Tk, AI and permission handling retain their existing roles.
Windows window and region capture and Linux X11 often return opaque RGB. For exact Pillow Images in RGB mode with no metadata, summaries apply the same black masks to an independent copy. Images with metadata or color keys, transparent images and palettes retain the existing path.
Partially transparent RGBA frames are composited onto black without serializing and reopening the full image. The AI PNG path and the two single-channel inputs to Rust remain unchanged. <!-- OpenAI-Codex_SourceCode03 -->
The app releases temporary RGB images when pixel analysis no longer needs them. Permissions, masks and source images remain unchanged. This does not establish overall memory savings or game FPS. <!-- OpenAI-Codex_SourceCode03 -->

The synthetic RGB comparison measures composited and direct RGB preparation with Rust fixed, then Python/Pillow and Rust with direct preparation fixed. Each method or backend has 20 alternating samples. It differs from `RUST_GRID_PREPROCESS`, which uses synthetic RGBA. Timings cover frame summaries only. <!-- OpenAI-Codex_SourceCode03 -->

From the source root, with a Rust toolchain already installed

```text
cargo test --manifest-path src/rust/frame_grid/Cargo.toml --frozen --offline --release --target-dir src/rust/frame_grid/target
cargo build --manifest-path src/rust/frame_grid/Cargo.toml --frozen --offline --release --target-dir src/rust/frame_grid/target
```

Hosted packaging uses the runner's preinstalled Rust tools. Direct source imports and frozen bundles use the same masked difference-grid statistics. The fixed-path native loader verifies the ABI on first load. Unbuilt source retains the Pillow fallback; Windows and Linux bundles require the native self-check. End users do not need Rust. <!-- OpenAI-Codex_SourceCode02 -->
Packaging uses a fixed Tcl/Tk license fallback. <!-- OpenAI-Codex_SourceCode03 -->

GitHub `RUST_GRID_TIMING` measures complete synthetic frame-summary calls, including Pillow processing and, on the Rust path, byte conversion and the bridge.
Each backend has 20 interleaved samples for p50/p95.
The default 1920×1080 8×8 case is unmasked at threshold 12; the separate masked case uses threshold 32.
`RUST_GRID_MEMORY` reports whole-process peaks for each backend in independent processes at masked 1080p 32×32.
Staged timings separate shared preparation, data conversion, validation and the native call, and result assembly.
The uninstrumented timings remain the end-to-end comparison.
The numbers describe one summary call. Game frame rates require separate measurement. <!-- OpenAI-Codex_SourceCode02 -->

The synthetic `SYNTHETIC_PREVIEW_THUMBNAIL` baseline and `SYNTHETIC_PREVIEW_THUMBNAIL_COMPARE` product arm each report p50/p95 for eight alternating samples at 1920 × 1080 to 960 × 540. The check compares pixels and retains the `SYNTHETIC_PREVIEW_QUEUE_OK` overwrite and stale or stopped result checks. These numbers do not measure game frame rate or peak memory. <!-- OpenAI-Codex_SourceCode04 -->

**Desktop and language**

From Home, the next action opens Teach, Imitate or Learning data according to the current state without starting a round, granting permission or changing the strategy. <!-- OpenAI-Codex_SourceCode03 -->

If Temporal is selected but disabled, **Open Imitate** in Teach moves focus to the available **PlayStyle** button without changing the strategy or starting a round. <!-- OpenAI-Codex_SourceCode03 -->

Preview thumbnails are prepared in the background. If delivery fails, the affected preview stops and its frames are cleared; an older worker cannot cancel a newer preview. Bounded resizing of plain RGB frames can avoid an explicit full-size copy. Update checks and downloads are mutually exclusive and show a busy notice. Cancelling a slow update stream takes effect when the pending read returns; it cannot interrupt a read already waiting on the network. <!-- OpenAI-Codex_SourceCode04 --> Switching database or Steps tabs keeps Current root in sync. Keyboard navigation also covers numeric-keypad keys. <!-- OpenAI-Codex_SourceCode04 -->
During continuous preview, at least 250 ms separate capture completion from the next capture start, including background thumbnail work. Under load, captures do not queue up to catch up. <!-- OpenAI-Codex_SourceCode03 -->

- Windows and Linux share **Home**, **Game Monitor**, **Teach**, **Imitate**, **AI assist** and **Learning data**. In **Settings → Display language**, choose English (US), English (UK), Traditional Chinese (Hong Kong or Taiwan), or Simplified Chinese. Teach controls, guidance and scores use those languages. The six vector navigation icons keep their text labels in narrow windows. The desktop uses the system title bar and standard window controls. On Linux, Tk can use the bundled PNG if the ICO fails to load. Field borders and keyboard focus have clearer contrast, and primary buttons distinguish hover, press and disabled states. <!-- OpenAI-Codex_SourceCode04 -->
- **Traditional Chinese (Hong Kong)** prefers installed Noto Sans CJK HK or Noto Sans HK. If neither is available, the app follows its existing Traditional Chinese font fallback order. <!-- OpenAI-Codex_SourceCode01 -->
- At low resolutions or high display scaling, the sidebar can collapse to make room for the page. When open, it takes at most half the window width and hides the wordmark if it cannot fit. Labels wrap and the sidebar scrolls to keep keyboard focus in view. Resizing respects your choice to open or close it. When Tk reports a new pixel scale for the current display, the app updates control padding and tree row heights before refitting navigation. The desktop lists installed fonts once per theme application and reuses text measurements within each navigation layout pass. With focus on one of the six page buttons in the expanded sidebar, unmodified **Up**, **Down**, **Home** and **End** move focus without activating a button or changing pages, and mouse and **Tab** controls still work. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- When the main window is idle, Tab to **Skip to content** and press **Space** to focus the current page heading. Press **Tab** there to reach the first available control. The button is available in all five display languages. It stays unavailable during a round, including while paused or waiting for input, during capture, review or a file transfer, and while a dialog such as close confirmation is open. <!-- OpenAI-Codex_SourceCode04 -->
  A focus event scrolls the page only if it belongs to the control that currently holds keyboard focus in the main window. <!-- OpenAI-Codex_SourceCode05 -->
- **Settings** tries to open within the usable area of the main window's display. It uses verified Windows display coordinates or the app's existing local X11 connection. When the work area is unavailable and the main window owns the dialog, the desktop chooses its position. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- Focus the first-run notice summary and press Page Up, Page Down, Home or End to scroll. Expand the full notice to read it in its own text view. Remembering your language requires preference storage and is separate from accepting the notice. If the Linux XDG settings location is unavailable or unsafe, the app requires notice acceptance for that session, disables saving consent and preferences, and skips automatic update checks. The selected location has no fallback.
- For a Linux source run, use `python-xlib==0.33` in its Python environment. When launched from a terminal, a first-run notice failure reports a dependency, display or window registration error and exits with a nonzero status. **Cancel** exits with status `0`. Keep the display's existing access permissions. <!-- OpenAI-Codex_SourceCode03 -->

**Game Monitor and AI assist**

In Snapshot 1.1.0, open **AI assist** to see **Coming soon**, then choose **Open Teach** to return to teaching. Leaving Game Monitor for this page withdraws capture authorisation. Signal Catch demonstrations and visual teaching remain available without AI. <!-- OpenAI-Codex_SourceCode02 -->

- On **Home**, choose **Try Signal Catch** to teach and try a local model without sharing your screen or connecting to AI. **Game Monitor** uses one approved window or, where supported, one image of a selected screen area. You can label examples in an approved view. Game Monitor does not record controls from other apps. You can separately confirm one direction at a time for a selected window. The game may ignore it. <!-- OpenAI-Codex_SourceCode04 -->
- In a narrow **Game Monitor** window, pressing Tab can scroll the toolbar to reveal an off-screen control such as **Refresh window list**. The status badge shows **No capture authorized** when capture permission is absent. When a focused guide button is replaced, keyboard focus follows the next available step. If the first frame cannot be captured, use **Refresh window list** or choose another window. The app does not retry the first capture automatically. Capture still requires explicit confirmation. <!-- OpenAI-Codex_SourceCode04 -->
- [Historical AI assist instructions](https://github.com/KingsleyHK0323/ShadowPlayer/blob/79002f7fd2b8294e78717eebd32e460b4e05c79d/README.md) describe earlier development behavior, including numeric reading confirmation and local model setup. <!-- OpenAI-Codex_SourceCode02 -->
- One-time direction controls turn off when the paused window frame is 10 seconds old. Start the authorised preview and pause a fresh frame to use those controls again. <!-- OpenAI-Codex_SourceCode03 -->
- On Windows, the app checks the selected window’s foreground handoff before queuing a one-time direction tap, skips the tap without retrying if the handoff is uncertain, and leaves game acceptance unconfirmed. <!-- OpenAI-Codex_SourceCode02 -->
- In **Game Monitor**, pause an authorised frame and choose one fitted project and one taught label. **Search on this frame** checks the full frame at five scales. For an area search, use **Select visible teaching region** then **Search teaching area**, or open **Choose search area**. In the separate picker, drag on the preview or enter pixel bounds under **Coordinates**. The area must be at least 16 × 16 pixels and outside the exclusion masks. The picker leaves the teaching area in place. Area searches use seven scales and can adjust sampling for fine, high-contrast details such as a thin cross. Any result box uses the original frame's coordinates. The search runs locally on the retained image and leaves capture and input inactive. Unknown, conflicting or ambiguous results show no box. The same applies if the search hits the 2.5-second time limit, finds too many candidate positions to check, or has too many matches to compare in detail. Select a smaller area and search again. The controls and results follow all five app display languages. <!-- OpenAI-Codex_SourceCode02 --> <!-- OpenAI-Codex_SourceCode03 -->
- In **Choose search area**, the guide shows the selection size and how many target scales fit. Fit describes size alone. If none fit, draw a larger area. **Narrow around center** (**Narrow around centre** in UK English) shrinks the current selection while keeping its fitting scales. Keep the target and any lookalikes in view. For a smaller preview around the target, click it inside your valid selection. Adjust **Coordinates** within the original area or use **Restore selection** to go back, even after editing a click preview. A manual edit clears the restore option after **Narrow around center**. A match outside the selected area is still possible. Only **Search here** runs a search in the picker, once on the retained image. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode02 -->
- When a complete search locates one result on the current authorised paused frame, open **Review taught actions** and choose **Keyboard**, **Mouse** or **Controller**. The local review shows a supported demonstrated value, including neutral `0`, and the number of supporting examples. A fitted visual project needs at least two confirmed labels with two examples each. A supported action needs at least two visually similar examples of the same label and selected input source that agree on direction. Missing, insufficient or conflicting evidence and timeouts leave the value blank. Use **Cancel review** to stop waiting. Losing app focus, changing the frame, source, masks, search area, project, label or page, or revoking authorisation clears and collapses the panel. Reopen it when available and choose a source for a fresh review. The review is read-only, uses the existing authorisation and sends no game input or model requests. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode02 -->
- In narrow windows, the search picker wraps its buttons and coordinate fields to fit the available width, and the three **Learning data workspace** export commands open a file chooser only after the capture check passes. <!-- OpenAI-Codex_SourceCode02 -->
- In **Game Monitor**, an unfinished mask can be cancelled with **Cancel mask selection** when available. Starting, cancelling or applying a mask rechecks the progress-bar measurement controls without restarting capture. For a paused, authorised preview, choose **Show advanced crop and masks**, then **Mask next drag**. <!-- OpenAI-Codex_SourceCode02 -->
- In **Game Monitor**, select an exact 480×300 crop of the retained view before choosing **Analyze Signal Catch**.
  Background analysis uses the masked snapshot and rechecks the source.
  Cancellation or a stale result stops the result from being shown.
  It does not capture another frame, send keyboard or mouse input, or advance history from one frame.
  This analysis does not use the Rust grid. <!-- OpenAI-Codex_SourceCode02 -->

**Teach and Learning data**

- **Game Monitor** uses **WinMM slot 0** on Windows and **Linux index 0** on Linux. The separate **Practice** round uses fixed slot 0. In **Teach → Input device settings…**, choose **Joystick slot and control mapping** to configure each device for the current session. Linux keeps standard axes in their fixed X/Y/Z/R/U/V slots. The throttle lever, rudder, steering wheel, accelerator and brake fill free slots in that order, up to six axes. If a Linux pedal reports only a dedicated pedal axis, choose **X** and enable **Unipolar**. Teach ignores readings from missing axes. If a selected axis is unavailable, Teach can still use other mapped controls. <!-- OpenAI-Codex_SourceCode01 --> <!-- OpenAI-Codex_SourceCode04 -->
- Opening **Teach → Input device settings…** pauses Teach. Enable and configure a joystick source, choose one enabled source under **Joystick input test**, then select **Start test**. The test reads only that slot with your draft mapping for up to 15 seconds, without training, saving or sending game input. **Stop test**, Esc, focus loss, timeout, a disconnect or changes to the source or mapping stop the test and clear the readings. Late readings are discarded, and unknown buttons stay unknown. <!-- OpenAI-Codex_SourceCode02 -->
- In **Teach**, moving the mouse or touchpad pointer off the canvas cancels that input without recording a neutral sample. On Windows, loss of pointer capture cancels the tracked contacts together. On Linux X11, a verified touchscreen or pen remains usable if the other selected source is unavailable to XI2. A disconnected device loses only its own contacts. To use the disconnected device again, reconnect it and start a new Teach round. Invalid or cancelled contacts produce no release sample. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode02 -->
- The missing-file link in **Imitate** opens the **Learning data workspace**. When a Teach round awaits review and PlayStyle is unready, **Home**, **Imitate** and **Learning data** point to **Teach → Review pending round…**, even with zero samples. If **Temporal** is selected without a compatible model, **Start Imitate** stays unavailable and the choice stays on **Temporal**. The **Learning data** page summary shows that imitation is unavailable, lists the model source and sample count, and points to **Review pending round…** when a Teach round awaits review. <!-- OpenAI-Codex_SourceCode01 --> From **Learning data**, use **Open Teach** if no model is ready. <!-- OpenAI-Codex_SourceCode02 -->
- When you approve replacing a Signal Catch model in **Teach**, the existing model stays in place until a valid demonstration is recorded. An expired or delayed frame ends the round before its action is recorded. Start a new round to continue. <!-- OpenAI-Codex_SourceCode03 -->
  On the **Start Teach** replacement path, only the first valid new sample replaces the current demonstration after confirmation. Cancelling keeps the existing samples. <!-- OpenAI-Codex_SourceCode05 -->
- In Snapshot 1.1.0, choosing **Start Teach** again while the canvas still has focus brings the whole canvas into view before play, respecting any intervening focus change. <!-- OpenAI-Codex_SourceCode05 -->
- On **Home**, choose **3. Review & Export ZIP** to open **Learning data workspace**. A selection of exportable visual projects alone can enter review. The step points to **Export selected…** when the selection is ready and the main window still owns keyboard focus, or explains what needs attention. Review the selection and choose the export yourself. <!-- OpenAI-Codex_SourceCode04 -->
- Choose **Open Teach** from **Learning data** or follow the guide in **Imitate**. The app can scroll the next available action into view and focus it within 500 ms if focus remains on the destination's navigation control and the page and learning state stay the same. Moving focus to another control, leaving the app or opening a dialog cancels the handoff. The next action can be **Start Teach**, **Start supplementary Teach…**, **Review pending round…**, or **Load local learning ZIP…** in the workspace when Temporal is selected but unavailable. Starting a round, reviewing it or loading a ZIP still requires your action. From **Teach**, choose **Open Imitate** to focus the current strategy when the destination navigation control still holds focus and navigation remains current. This does not start Imitate or change the model. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode02 --> On the first eligible visit to **Teach**, the next action is **Start Teach**. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode01 -->
- The guide in **Teach** opens the **Learning data workspace** tab even if **Visual teaching projects** was last selected. If the displayed window frame already has a visual example, wait for a fresh frame before recording again. To build on a few PlayStyle examples, choose **Start supplementary Teach…** and finish a round with varied actions. Choose **Review pending round…**, review the whole round and confirm the append. Your current examples stay in place until you confirm. Review any pending round first. Interrupted rows can be reviewed or discarded. At 2,048 examples, review an untrained demonstration under **Learning data → Review local examples** before recording again. The guide can bring the review list into view and focus it when navigation checks pass. You choose which rows to review. Remove reviewed rows to make room for another supplement. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
  If the demonstration has too few samples or too little action variety, the guide points to supplementary Teach and review. Signal Catch model ZIP export requires a trained demonstration. <!-- OpenAI-Codex_SourceCode05 -->
- In **Visual teaching projects**, check the progress hint to see which labels and examples you still need. Start by selecting and authorising a region, then record at least two labels with two confirmed examples each. When the minimum is met, fit the project before searching. Imported examples restore no capture, input or AI permission. <!-- OpenAI-Codex_SourceCode04 -->
- Before closing ShadowPlayer or choosing **Withdraw notice acceptance**, the app warns about an unsaved demonstration or a supplementary round awaiting review, with **Cancel** returning to the current window and **OK** approving discard of only the in-memory learning data on close. Saving a demonstration in a model ZIP requires a separate export once PlayStyle is trained, and the warning checks optional round status separately from the Temporal model. <!-- OpenAI-Codex_SourceCode02 -->
- The warning shows the number of unsaved visual teaching projects and their total examples in the close and notice withdrawal warnings. A verified visual ZIP marks only the projects it includes as saved. <!-- OpenAI-Codex_SourceCode05 -->
- In narrow windows, supplementary Teach review and the human holdout comparison wrap text and keep controls reachable by keyboard. Tab to the Teach review pane, then use **Page Up** and **Page Down** to scroll it while its focus outline is visible. The pending-round comparison puts the selected strategy's prediction beside the demonstrated action. Closing the comparison leaves the pending round intact. <!-- OpenAI-Codex_SourceCode04 -->
- In the workspace, **Inspect / verify** reads v8 ZIPs and distinguishes v5 numeric rows, a v6 visual dataset and independent v7 visual projects. It reports source and review summaries, counts visual examples separately from PlayStyle samples and leaves files and active models alone. **Load local learning ZIP…** previews and loads the same validated snapshot. Its summary and **Show SHA-256 details** follow the display language and preserve verified names, sizes and checksums. **Cancel** is the default. Press Esc or choose **Cancel** to keep current models and examples. Preview stays paused. Loading does not restore session permissions or change the selected imitation strategy. Use **Tab** and **Shift+Tab** to move between the read-only ZIP summary, checksum details when expanded, and the dialog controls. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- Visual ZIP loading, opening a learning ZIP, **Recent learning projects**, and ZIP **Inspect / verify** share a cancellable read. Press Esc or choose **Cancel** when it appears. The wait has a 30-second limit. Cancelled or timed-out results are discarded. **Inspect / verify** stays unavailable during an import or ZIP read, including while a cancelled reader is still finishing. Repeated requests leave the first inspection in place. Only one load review can run at a time. <!-- OpenAI-Codex_SourceCode03 --> The progress strip and its **Cancel** control close when the wait ends. <!-- OpenAI-Codex_SourceCode02 --> <!-- OpenAI-Codex_SourceCode03 -->
- Hosted checks use the same synthetic Signal Catch flow on Windows and Linux. They teach, imitate, export a learning ZIP, restart the app, load the same ZIP and imitate again. They record the time to the first imitation and the full round trip. Those timings describe the automated scenario. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- The previous Linux hosted baseline passed synthetic checks for the search-area picker, taught-action review, joystick test, and longer local text wait, along with shell, Teach and workspace checks. Both platform suites still had a shared error-classification failure. These results cover that baseline. The Windows single Left Arrow receipt check remains part of hosted acceptance. [Linux hosted checks](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/52081192273/job/161038085998) <!-- OpenAI-Codex_SourceCode05 --> <!-- OpenAI-Codex_SourceCode04 -->
- The workspace and **Recycle bin** use the selected display language for built-in labels such as **Folder**, **File** and **Unavailable**. The workspace tree also localises **Learning ZIP**. Inspection report labels follow the display language. Names and user content stay as entered. The tree distinguishes unreadable game folders from empty ones. SQLite row confirmations name the game, database and changed fields. The form keeps drafts by default when you try to leave, and displays input errors and applicable JSON nesting or size limits. <!-- OpenAI-Codex_SourceCode04 -->
- Closing a **Learning data** text, SQLite or Steps tab releases its editor controls. Unsaved drafts still prompt before closing, and **Cancel** keeps them open. <!-- OpenAI-Codex_SourceCode02 -->
- In Snapshot 1.1.0, **Steps** shows actions, draft and saved states, before and after summaries, and status messages in all five display languages. Switching languages keeps your selection and filter. File names and data stay unchanged. If another game evicts a step from the shared history, the affected game's open Steps list removes it. <!-- OpenAI-Codex_SourceCode05 -->
- Closing the **Signal Catch** canvas ends its capture worker and discards late frames. After an ordinary stop, capture can start again. <!-- OpenAI-Codex_SourceCode02 -->
- In the **Learning data workspace**, **Refresh**, **Apply** and selecting a different root in the tree under **Current root** scan in the background and prepare the tree in batches of up to 64 rows. Use **Analyze data** for a bounded, read-only summary. Cancel or press Esc to stop waiting; timed-out or late results are discarded. A failed or cancelled switch keeps the previous root, tree, selection and editor contents. After cancellation, Save is available only for the original draft when it can still be saved safely. Press Esc to discard the pending result. A second scan can start once the current read finishes. Manual refresh can stop cooperatively and retain the sorted leading entries. A directory read may need to return first. This does not make cross-page navigation asynchronous. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- In **Current root**, switching between open text, SQLite or Steps tabs for different games scans the destination in the background. The app rechecks both tabs before switching. For unsaved text, **Yes** saves the file, **No** keeps the draft in its tab and **Cancel** keeps the current tab open. Cancelling the scan leaves any explicit save in place. <!-- OpenAI-Codex_SourceCode04 -->
- In the **Learning data workspace**, select the destination folder, then choose **Import file…**, **Import folder…**, or drop local items. The app checks the items in the background. Review each source and its exact destination, then choose **Copy items** and wait for the result. The app checks that the approved review is still current before copying. You can cancel before copying starts. <!-- OpenAI-Codex_SourceCode02 --> Source items stay in place. For SQLite and other imports, the app checks for sources inside or containing another open game folder before review and again before copying. If copying fails, read the error and check the destination before retrying. If the app says the copies are saved and the workspace needs attention, check the destination, review **Steps**, and refresh the workspace. On X11, the drop reports success only after the copy commits. <!-- OpenAI-Codex_SourceCode01 -->
- Use **Export file…**, **Export folder…**, or **Export selected…** to copy saved files outside connected game folders. Each checks the selection in the background and opens a destination review with **Cancel** focused. The review warns about unsaved JSON, JSONL and SQLite edits and keeps those drafts open. Save changes before exporting if you want them in the copies. Finish any active workspace transfer or ZIP read first. If cleanup is incomplete, check the destination before retrying. If the app reports that copies were saved, check the destination and **Steps**. <!-- OpenAI-Codex_SourceCode05 -->
- Press **Shift+F10** to open actions for the focused workspace row. Opening or dismissing the menu preserves your selection. Right-clicking a row in a multi-selection also keeps the selection until you choose an action. The menu checks the row and selection again before running the action. <!-- OpenAI-Codex_SourceCode01 --> In **Select items** mode, use the visible batch buttons for checked rows. Turning the mode off clears checks without rescanning or changing the visible rows, filters, focus or drafts. With **Show details** expanded, **Tab** moves from the button directly to the read-only report and then to the next control, skipping the decorative frame, while **Shift+Tab** returns from the report to the button. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode05 -->
- The **Compare draft** and **Recycle bin** windows resize, scroll in both directions, and close with Esc. <!-- OpenAI-Codex_SourceCode01 -->
- SQLite shows **Unsaved row changes** while edits differ from the original values. If **Withdraw notice acceptance** cannot be saved, ShadowPlayer stays open and keeps unsaved JSON, JSONL and SQLite drafts. <!-- OpenAI-Codex_SourceCode04 -->
- Use **Delete to recovery…** to move workspace items to the **Recycle bin**. The move checks metadata for up to 20,000 entries across the selected folders and refuses the move if a selected item has changed. Cancelling the move leaves the items in place. Drafts you approved and already saved stay saved. <!-- OpenAI-Codex_SourceCode03 -->
- On Windows and Linux, workspace transfers and restores refuse to overwrite a destination that becomes occupied at commit. Moves across filesystems or without native exclusive rename support are refused. Automatic move-back checks metadata for existing items. A collision or unexpected change can leave a batch partly moved, with remaining items kept in place for inspection. <!-- OpenAI-Codex_SourceCode05 -->
- JSON and JSONL remain editable and saveable as text. Edits clear the previous validation result. Reload asks what to do with unsaved edits and keeps your text if the approval is no longer current or the read fails. The operating system supplies the button labels in native JSON and JSONL dialogs. Validation and formatting support 64 levels of objects or arrays, counting the outer container as level one. Validation rejects duplicate keys and non-finite numbers. Formatting protects numeric precision and preserves rows it cannot safely change. JSONL splits records at CR or LF, preserving Unicode separators inside strings. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- In the JSON and JSONL editor, right-click or press **Shift+F10** for **Undo**, **Redo**, **Cut**, **Copy**, **Paste** and **Select all**. **Tab** indents. **Ctrl+Tab** and **Ctrl+Shift+Tab** move focus forward and back. The initial load and a confirmed, successful reload reset Undo and Redo so Undo cannot erase the loaded text. The menu reads the clipboard only when you choose **Paste**. <!-- OpenAI-Codex_SourceCode04 -->

**Updates and Windows installer recovery**

- On first launch, automatic update checks run now and on later launches only if you accept both prompts. Declining the second prompt makes no update connection. Use **Check for updates…** on Home for a one-time check; downloading and installing still require separate consent. <!-- OpenAI-Codex_SourceCode04 --> Permission to remember automatic checks is separate from notice acceptance and from saving Home or language preferences. To withdraw it, clear **Allow automatic update checks** in Settings and save. This stops a pending automatic check and suppresses its late result. If the app closes or your update permission changes while **Remember automatic update checks** is open, the app ignores the reply. <!-- OpenAI-Codex_SourceCode01 --> Manual checks report missing verified packages for your platform, including when a formal release has the same version number as your Snapshot. The app keeps existing files and checks downloaded packages against their expected size and SHA-256. The packages are unsigned. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode02 -->
- The app gives separate messages for identified connection failures during manual checks and downloads. In a narrow update window, progress and **Cancel** should stay visible together, with **Cancel** reachable by keyboard. Cancellation or a failed verification ends the download attempt. Any retry or installer launch requires an explicit action. Automatic check failures stay quiet. The updater closes HTTP error responses such as 503 without reading their body and retains the verification failure. <!-- OpenAI-Codex_SourceCode05 --> <!-- OpenAI-Codex_SourceCode03 -->
- Downloading a package and opening a supported installer require separate approval. Both prompts show the same release source, version, unsigned publisher, filename, size and SHA-256, with **No** selected by default. The Windows Setup EXE is checked again at handoff. Windows MSI requires manual installation. Opening a Linux DEB in the app requires a protected download location and a usable `/usr/bin/xdg-open`. Otherwise, install the verified DEB manually from the path shown. Linux tar.gz remains download-only and is extracted manually. If an update task cannot start, **Check selected package** becomes available again and asks for fresh approval. Declining **Open installer** leaves the verified file unopened. If Windows Setup is cancelled or the installer cannot be opened or monitored reliably, check the package and download it again before approving another attempt. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode04 -->
- The app lets you cancel without waiting for native installer work to finish. Cancellation stops actions awaiting dispatch. An installer already handed to the operating system may continue. <!-- OpenAI-Codex_SourceCode01 -->
- The public Snapshot 1.1.0 Windows Setup and MSI are fresh-only. Snapshot 1.1.1 can upgrade recognized earlier installations after you back up your learning files and workspace. Unknown installations are refused. Do not remove the Windows Installer cache or registry entries. <!-- OpenAI-Codex_GitHubREPOManager01 -->

**Linux capture**

- X11 supports authorised regions on an eligible primary display. On Wayland, app capture is limited to eligible XWayland windows you approve. If Linux cannot confirm whether the X11 Composite capture buffer was created, capture stops. Native GNOME and KDE Wayland sessions, external games and physical devices still require manual acceptance. Game compatibility varies. <!-- OpenAI-Codex_SourceCode04 -->
- In Snapshot 1.1.0, a one-time direction action first hands focus to the selected X11 window. The action is refused if focus cannot be confirmed. A queued status leaves the window's acceptance of the input unconfirmed. <!-- OpenAI-Codex_SourceCode05 -->

**Developer verification**

- The GitHub-hosted Windows and Linux X11 input checks are designed to train on synthetic demonstrations, derive a direction from an independent feature and explicitly confirm one tap to their own blank test window. Success requires verified window ownership and focus, one key press and one release, and no input from cancelled, expired, changed or replayed confirmations. <!-- OpenAI-Codex_SourceCode03 --> Hosted receipt verification is pending. Game and physical-device testing remain separate. <!-- OpenAI-Codex_SourceCode01 -->
- Hosted shell checks cover eight layouts and five display languages. Windows has 20 seconds for layout and 20 seconds for the language checks within one 90-second limit. The language checks run in the third layout case, then layout resumes with its remaining time. Windows checks its own Win32 frame after layout. Linux Openbox verifies its registered X11 client and advertised resize limits before and after layout. The separate Sway XWayland check covers Tk window identity, icon size and caption visibility at 125% and 150% scaling. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->

The unpublished candidate also defines a GitHub-hosted Slint layout probe on headless Sway. It checks all six pages, focus, window size and content visibility with borderless windows on a 1920×1080 composited output at 125% and 150% scaling. The probe uses the actual Winit Wayland and X11 backends through Wayland and XWayland respectively. These synthetic checks do not establish physical multi-monitor behavior or native GNOME or KDE acceptance, and do not enable general Wayland capture. <!-- OpenAI-Codex_docs_as -->
- Candidate checks compare all six Windows and Linux asset records regardless of GitHub response order and reject duplicate or unexpected assets. A separate Windows test exercises the native private download directory and file lock with a synthetic file and a simulated installer launch. Linux package inventory checks use the path's own filesystem root, including across Windows drives. A trusted `Source_Code` push can retain the verified source SBOM as a commit-specific GitHub Actions artifact for three days for manual review. The artifact stays out of Release attachments. Installation acceptance and installed-file inventory need separate evidence. <!-- OpenAI-Codex_SourceCode01 --> <!-- OpenAI-Codex_SourceCode05 -->

- Hosted `INSTALL_PAYLOAD_SAMPLE` reports the compressed package size, regular-file count and logical bytes from the verified inventory. It excludes external dependencies, system caches and user data, and does not measure physical disk use or network download time. Windows measures fresh EXE/MSI installation; Linux `INSTALL_DURATION_SAMPLE` distinguishes `apt-get` installation from tar extraction. These durations are not network speeds or equivalent installation measures. <!-- OpenAI-Codex_SourceCode04 -->
- GitHub-hosted installed-app checks cover fresh Windows Setup and MSI installs and Linux DEB and tar.gz builds. Separate synthetic profiles exercise first-run cancellation and returning-user launch with automatic updates off. The checks require visible main-window content, a normal close and preserved learning files. The Linux installed-app check requires an X11 resize notification and a visible control to move or resize within the same client when changing the width and when restoring it. The hosted checks also exercise the first-run summaries and expandable full notices in all five languages on Linux, and masked PNG review on both platforms without sending an AI request. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode01 --> <!-- OpenAI-Codex_SourceCode03 -->
- Returning-profile `INSTALLED_HOME_SAMPLE` reports startup to stable Home, process memory and cumulative CPU time, and close time. Unmeasurable fields are `unavailable`. These samples do not measure first paint or system load. <!-- OpenAI-Codex_SourceCode03 -->
- `INSTALLED_HOME_IDLE_SAMPLE` describes a short observation of the verified direct process after Home is stable. It is not a steady-state or game performance estimate. <!-- OpenAI-Codex_SourceCode03 -->
- Run the packaged Windows or Linux GUI executable with `--self-check` for an offline bundle check. The visual check uses a small synthetic v6 visual-only ZIP in memory. <!-- OpenAI-Codex_SourceCode02 -->
- Synthetic input and workspace checks exercise Teach labels from selected inputs, cancellation at either removal prompt and undoing a confirmed move. <!-- OpenAI-Codex_SourceCode04 -->
- The Tk checks exercise initial Teach focus, DPI-scaled controls, stale masks and search results, and editor keyboard actions. The Windows editor check substitutes popup dismissal and uses Tk for the rest of the check. X11 opens the Tk menu. <!-- OpenAI-Codex_SourceCode04 -->
- Synthetic update checks use separate consent and verified downloads with a launcher substitute. Linux tar.gz remains download-only and is extracted manually. These checks do not establish a full public updater handoff. <!-- OpenAI-Codex_SourceCode03, OpenAI-Codex_SourceCode05 -->
- The hosted installer checks use synthetic profiles. Real devices, external games and live AI require separate verification. <!-- OpenAI-Codex_SourceCode05 --> <!-- OpenAI-Codex_SourceCode01 -->
- The [Windows hosted run](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/52321841644) and [Linux hosted run](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/52321841560) cover fresh installation, self-check and removal. They do not verify legacy Setup upgrades or full public updater handoff. <!-- OpenAI-Codex_SourceCode04, OpenAI-Codex_SourceCode05 -->

<!-- Signature: OpenAI-Codex_SourceCode03 -->

</details>

<details>
<summary>Architecture, commands and archived technical notes</summary>

Start with the [architecture](docs/architecture.md) and [change log](Change%20Log.md). This [fixed copy of the former README](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md) records the development state at that commit.

- [Learning and game mechanics](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#quick-start) covers the training and control experiments.
- [Workspace and Steps](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#game-specific-learning-data-and-steps) explains workspace behavior and local data formats.
- [Command-line reference](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#commands), [validation](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#validation) and [project layout](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#project-layout) record the previous development procedures.

</details>

## License and contact

ShadowPlayer is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE). Copyright © Kingsley. The [terms and privacy notice](https://kingsleyhk0323.github.io/ShadowPlayer/legal.html) is version `2026-12-16-r1`. A source checkout displays **Development build from source checkout** in the app's build information.

Report a problem on [GitHub Issues](https://github.com/KingsleyHK0323/ShadowPlayer/issues) with the build, operating system and steps to reproduce it. Keep credentials, private screenshots and learning files out of reports.

Visit the [project website](https://kingsleyhk0323.github.io/ShadowPlayer/), join the [Discord community](https://discord.gg/aaUQVJeCgC), or contact [kingsleygithub@outlook.com](mailto:kingsleygithub@outlook.com).

<!-- Signature: OpenAI-Codex_SourceCode04 -->
