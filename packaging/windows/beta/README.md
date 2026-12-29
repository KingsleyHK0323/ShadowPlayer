# ShadowPlayer — Windows Bundle

Snapshot 1.1.1 is an unpublished source-development candidate. Its goal is fresh installation and automatic replacement of recognized same-account versions, including the published 1.1.0. The published 1.1.0 Windows EXE and MSI are fresh-only. The 1.1.0 payload and build details below are retained as baseline documentation. <!-- OpenAI-Codex_snapshot111_docs -->

## Snapshot 1.1.1 candidate payload

The 1.1.1 candidate payload root must contain exactly seven entries, namely `ShadowPlayer.exe`, `ShadowPlayerEngine.exe`, `ShadowPlayerPractice.exe`, `LICENSE`, `_internal/`, `ThirdPartyNotices/` and `VideoTools/`. The nine required files in `VideoTools/` are `ffmpeg.exe`, `ffprobe.exe`, `build-info.json`, `source/ffmpeg-8.0.4.tar.xz`, `source/ffmpeg-8.0.4.tar.xz.asc`, `source/release-key.asc`, `source/COPYING.LGPLv2.1`, `source/LICENSE.md` and `source/CREDITS`. Verify the file SHA-256 values, Windows platform, build information and pinned source identity before packaging. <!-- OpenAI-Codex_docs_as -->

The unpublished candidate stages the native Rust and Slint desktop as ShadowPlayer.exe, the Python engine as ShadowPlayerEngine.exe, and the Practice helper as ShadowPlayerPractice.exe. The desktop starts the fixed sibling engine on demand through local pipes. The engine does not open the former Tk interface. The payload also includes _internal, LICENSE and ThirdPartyNotices, including shadowplayer-native-notices.txt.

The hosted build must stage the verified native desktop and generated notices using their recorded SHA-256 values. Package and installed checks must verify all three executable identities and the notice. Published Snapshot 1.1.0 remains fresh-install only. Candidate upgrade and full acceptance checks are pending. The 1.1.0 payload and historical entry behavior below describe the published baseline. <!-- OpenAI-Codex_native111_packdocs -->

## Payload layout

The payload directory is `ShadowPlayer_1.1.0_x64`. It contains `ShadowPlayer.exe`, `ShadowPlayerPractice.exe`, `_internal`, `LICENSE`, and `ThirdPartyNotices`. The GUI executable has no console window. The practice child uses a console for its private bounded protocol and is not a shortcut target.

The build is pinned to Python 3.14.11 x64 and PyInstaller 6.22.3. It includes the package icon assets, Tcl/Tk 9.0.5, Tkinter, and Pillow. The spec collects package submodules and Pillow data. Conflicting files shared by the two analyses stop the build instead of silently replacing one copy.

The Snapshot product name is `ShadowPlayer`, version `1.1.0` (PE file version `1.1.0.0`), with publisher `KingsleyHK0323`. The App, Practice, and Setup executables use `ShadowPlayer` as their PE `ProductName`. Their `FileDescription` values are `ShadowPlayer`, `ShadowPlayer Practice`, and `ShadowPlayer Setup`. The Start Menu entry is `ShadowPlayer\ShadowPlayer.lnk`. Its shortcut display name and Description are `ShadowPlayer`. The in-app first-use notice title is `ShadowPlayer Snapshot v1.1.0 — Terms, privacy and data use` <!-- OpenAI-Codex_SourceCode01 -->, which is separate from the GitHub Release title. The candidate MSI ProductCode is `{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}` and its UpgradeCode remains `{4A5315AC-1648-50E0-A775-EA9B27AE5C70}`. The Snapshot installers are unsigned. <!-- OpenAI-Codex -->

## Hosted Windows build

The hosted build uses the runner's preinstalled Rust toolchain to compile the dependency-free frame-grid library offline before bundling. The bundle requires its native self-check; end users do not need Rust. <!-- OpenAI-Codex_SourceCode02 -->

The complete hosted build procedure is defined only by [.github/workflows/windows-beta.yml](../../../.github/workflows/windows-beta.yml). It targets a fresh `windows-2025` x64 job, sets up Python 3.14.11 x64, creates a new virtual environment under `RUNNER_TEMP`, and installs hash-locked binary requirements from `packaging/windows/beta/requirements-build.txt` with `--require-hashes --only-binary=:all:`. It sequences notice preparation, PyInstaller, staging, manifest validation, and installer checks. Use the workflow as the complete build authority.

Before preparation, the hosted workflow must create this fresh input directory, download each immutable upstream license URL without following redirects, keep the returned bytes unchanged, and verify the digest. The two files must be named `Tcl-license.terms` and `Tk-license.terms` in `RUNNER_TEMP\ShadowPlayer_1.1.0_x64_licenses`. The Tcl file is sourced from `https://raw.githubusercontent.com/tcltk/tcl/a7588d4ee47426fd2720fd76f3da38f91114b75f/license.terms` and must have SHA-256 `c0a69a2bfd757361ec7e6143973b103c90409316b49e9c88db26ad6388e79f16`. The Tk file is sourced from `https://raw.githubusercontent.com/tcltk/tk/f786c008833e5594ecdb6c7c6645315acadc84e3/license.terms` and must have SHA-256 `2cde822b93ca16ae535c954b7dfe658b4ad10df2a193628d1b358f1765e8b198`. The workflow and `prepare_bundle.py` must verify these digests independently. The preparation step also checks the Tcl patch level, Python version, PyInstaller version, and the Python, Pillow, and PyInstaller notices. It stops when a required notice is missing or differs from the pinned source. The project `LICENSE` is copied from the checkout into the payload after PyInstaller finishes. All staging and build output remains under `RUNNER_TEMP`.

After two transient failures of the pinned raw URL, the third attempt uses the GitHub Contents API raw response for the same repository, commit and license path. Redirects and credentials are not used. Non-transient responses, size mismatches and digest mismatches stop immediately; the preparation step independently verifies the files. The workflow exercises this selection with synthetic responses before making requests. <!-- OpenAI-Codex_GitHubREPOManager01 -->

The spec takes the current public commit from `GITHUB_SHA` and includes it as `_internal/shadowplayer_worker/assets/build-commit.txt`. The value contains exactly 40 lowercase hexadecimal characters followed by one line feed. It contains no machine or user details.

The validator checks the exact top-level layout, every file path and size, Windows case-insensitive collisions, links, runtime files, the staged commit, and the required notices. During final TOC merging, the spec omits only ordinary zero-length DATA files whose destination and source suffix match the recognized Pillow markers `PIL/py.typed`, `Pillow-13.0.0.dist-info/REQUESTED`, and `pillow-13.0.0.dist-info/REQUESTED`. A non-empty file with one of these names is retained. The validator rejects every other zero-length payload file before writing the manifest. It writes a new UTF-8 JSON manifest outside the payload and prints only the manifest SHA-256. The manifest uses schema `shadowplayer-windows-payload/1` and version `1.1.0`. It lists every payload file in fixed sorted order. Pass that digest to the separate installer packaging step.

## Hosted UI integration checks

The eligible windows-beta.yml build has five independent hosted UI integration steps after the complete Python suite and before packaging. Each step uses the condition !cancelled() and steps.unit.outcome == success, so all five run independently after the unit suite succeeds even if an earlier UI step fails. A separate required gate fails unless all five UI step outcomes are success, and downstream packaging keeps its normal success requirements. A single repository-controlled tests/windows/Invoke-HostedUiCheck.ps1 wrapper uses a case-sensitive fixed mapping so each step invokes exactly one of tests/python/integration/verify_workspace_ui.py, tests/python/integration/verify_inputs_ui.py, tests/python/integration/verify_app_shell_ui.py, tests/python/integration/verify_language_ui.py, or tests/python/integration/verify_teach_ui.py. The teaching check exercises the Tk controls for a synthetic demonstration-to-learning-to-imitation flow and ZIP readback without real capture, hardware, or a game. Each step has a four-minute timeout, invokes the isolated SHADOWPLAYER_PYTHON executable with -I -B, uses a distinct new profile beneath RUNNER_TEMP, and sets SHADOWPLAYER_HOSTED_UI=1 only for that step. Each process must exit with code 0 and emit exactly one matching whole line: WORKSPACE_UI_OK, INPUTS_UI_OK, APP_SHELL_UI_OK, LANGUAGE_UI_OK, or TEACH_UI_OK. Failure output is limited to recognized markers, fixed alphanumeric codes, the test script basename, and a recognized line number. The workspace check also accepts only its fixed WORKSPACE_UI_FAIL:<marker>:line=<line> diagnostic form, with the marker and line constrained before reporting. Arbitrary captured test output is not written to the step summary. These checks use synthetic data and do not establish physical-device, game, or AI-service acceptance.

The hosted Teach timing covers the synthetic demonstration, first imitation, and ZIP round trip, with the supplementary Teach review checked separately after timing ends. <!-- OpenAI-Codex_SourceCode01 -->

The build also statically parses each inline PowerShell block in the publisher workflow with the built-in PowerShell parser. It does not execute the publisher or prove that a release has been created.

## Historical v1.0.0 release path

The existing publisher configuration and v1.0.0 tag apply only to the published v1.0.0 release. The historical latest tag is `e462416473fe76907f9c0396cea4919f0b682869`. The legacy release ID is `480019534`, titled `Error Version 0.0.1 Public Beta`. The `0.0.1` tag and release names remain unused. Keep this historical publisher path separate from both Snapshot releases.

The following v1.0.0 asset paths are historical records. The installer links are not currently downloadable.

- ShadowPlayer_1.0.0_x64_en-US.msi: https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/v1.0.0/ShadowPlayer_1.0.0_x64_en-US.msi
- ShadowPlayer_1.0.0_x64-setup.exe: https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/v1.0.0/ShadowPlayer_1.0.0_x64-setup.exe
- SHA256SUMS.txt: https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/v1.0.0/SHA256SUMS.txt

## Snapshot 1.1.1 candidate upgrade and validation

The candidate aims to replace recognized versions during installation. Preserve the original v1.0.0 and Snapshot v1.0.1 MSIs as verified archives and verify the real published 1.1.0 Setup EXE and MSI. These are distinct identities. Do not publish a separate 1.1.0 upgrade package. Stop for 0.0.1 without verified identity, another account, or an unrecognized or unknown version.

Back up complete workspaces, databases and exports before installing. The user can cancel. If the user declines retention, the planned first-use cleanup after successful installation is limited to recognized ShadowPlayer-owned data in the current account. Successful cleanup does not automatically retain a backup. User-selected workspaces, exports, other accounts and system installer caches are excluded. Do not scan drives or remove unverified data.

The full Windows candidate build requires the three pinned predecessor MSI inputs. Keep the separate -FreshOnly build isolated from all predecessor inputs. Hosted acceptance must verify the actual installation and updater handoff paths before any release claim. See the [candidate guide](ReleaseInstructions.md#snapshot-111--windows-candidate-guide). <!-- OpenAI-Codex_snapshot111_docs -->

## Published Snapshot v1.0.1 installation and user-file preservation

This historical section applies to the published release titled `Snapshot v1.0.1` with tag `Snapshot-v1.0.1`. Its installer and source identities remain separate from the 1.1.0 candidate.

The historical filenames were `ShadowPlayer_1.0.1_x64-setup.exe` or `ShadowPlayer_1.0.1_x64_en-US.msi`. Do not run both installers for the same installation or upgrade. No installer is currently downloadable from that release. If you retained an original file, before running it, compare its local SHA-256 with the matching entry in the `SHA256SUMS.txt` asset from the same Release. In the app, open Settings and choose `About / license and privacy…`. Compare the displayed `source commit` build identity with the source commit attached to the Release. `Acceptance build · Build source not verified` does not verify the Release source.

Before upgrading from v1.0.0 or uninstalling, first save a separate learning ZIP while ShadowPlayer is open. On the Learning data page, use `Export selected…`. The ZIP contains only the items selected for that export; it is not a full backup of the selected workspace folder or its database. In the Learning data workspace, `Export file…` copies the selected file and `Export folder…` copies the selected folder to an external location. Neither action creates a ZIP or copies the whole workspace.

Then close ShadowPlayer. Copy the complete user-selected workspace folder, including any database and JSON or JSONL files it contains, to a separate backup folder outside both the workspace and application installation directory. Also copy any relevant database or JSON/JSONL files stored outside that folder. Keep the learning ZIP in that external backup folder too. Do not rely on the installer or the individual file/folder export actions as a complete workspace backup. For each external backup file, record its path, byte length, and SHA-256. In PowerShell, `Get-Item -LiteralPath '<file>'` reports the length and `Get-FileHash -LiteralPath '<file>' -Algorithm SHA256` reports the digest.

After installation or upgrade, compare the external backup files with the recorded lengths and digests. Before uninstalling, close ShadowPlayer and make a fresh external copy of the complete workspace. After removal, verify the external backup's file lengths and digests again. Keep it until any needed learning data has been restored and checked. Hosted installer checks do not establish preservation of a user's real files.

A future formal release or different installer package must not be assumed to upgrade this MSI solely because it reports MSI ProductVersion `1.0.1`. Use a new version identity and complete explicit fresh-install and upgrade validation before claiming compatibility.

## Entry behavior

Starting `ShadowPlayer.exe` without arguments imports and calls the existing six-page `shadowplayer_worker.app.scope_preview.main` entry. `--check` and `--self-check` run the same silent offline self-check. They do not create a Tk window, read user files, start the practice child, or access a service. Exit code `0` means the checks passed. Exit code `2` means a check failed or an unsupported argument was supplied.

The self-check follows the display API used by the application. `display_choices.display_language` must reference the imported `display_language` module. It checks `bind_display_choices` on the choices module and the callable `current`, `selection_serial`, and `text` functions on the language module.

The GUI self-check requires a frozen 64-bit Windows Python 3.14.11 runtime. It imports the main entry, Learning Data and workspace modules, provider modules, PracticeHost, Pillow image modules, Tkinter, and `_tkinter`. It opens only an in-memory SQLite database and creates a Tcl interpreter without creating a Tk window or loading the Tk package. It verifies Tcl 9.0.5 through `info patchlevel`, checks `init.tcl` through Tcl's zipfs file commands, and reads the exact `tk_library/tk.tcl` member from `tcl9tk90.dll` without extracting it. It also decodes both bundled icons with Pillow and verifies the child executable, project license, third-party notices, and build commit file. It emits no stdout or stderr so it also works with the windowed GUI executable.

The same check also builds a fixed 13-row synthetic numeric project in memory using the production `PlayStyle` and learning review/package APIs: 12 completed manual-keyboard rows and one synthetic local reviewed-AI annotation. It creates the canonical v5 learning package bytes, adds the v8 review-provenance envelope, verifies byte length and SHA-256, reloads the exact bytes through `load_learning_project_bytes`, and checks row count, per-row sources, completion and AI-mode provenance, and supported left, neutral, and right predictions (including neutral integer `0`). The annotation is synthetic metadata only; no AI model is called. This check reads and writes no user file or preference and opens no Tk window or service.

`ShadowPlayerPractice.exe --self-check` checks the frozen child entry and its Pillow runtime without opening a practice window. The only operational child argument is `--practice-child`.

When running from source, PracticeHost keeps the existing isolated Python command. In a frozen bundle it starts only the sibling `ShadowPlayerPractice.exe --practice-child` with the existing restricted environment, pipes, no-shell setting, and process protections. A missing or incorrectly named sibling fails closed without trying another Python interpreter.

## Focused test commands

Run these directly on the hosted Windows runner after configuring Python 3.14.11 x64. They use in-memory process fakes, temporary files, and synthetic runtime archives.

```powershell
python -B -I tests/python/practice/test_practice_host.py -q
python -B -I tests/python/practice/test_practice_target.py -q
python -B -I tests/python/packaging/test_windows_bundle.py -q
python -B -I -m unittest discover -s tests/python/packaging -t tests/python/packaging -p test_windows_bundle.py -q
```

### Historical Snapshot v1.0.1 hosted plan

The PyInstaller stage created the one-folder payload. The Snapshot v1.0.1 installer names are `ShadowPlayer_1.0.1_x64_en-US.msi` and `ShadowPlayer_1.0.1_x64-setup.exe`. The planned hosted installation scope (not a test result) has four cases: fresh MSI, fresh Setup EXE, upgrade from the published v1.0.0 MSI to the Snapshot MSI, and upgrade from that same v1.0.0 MSI using the Snapshot Setup EXE. Upgrade validation is bound to the published v1.0.0 MSI SHA-256 `BEF6DFDE795932B2C0BE699CFA3CD49C07D99117C0499ECD227A491635F40B35` and fixed identity. Each case checks Windows registration, both installed executables, the first-use notice Cancel path, and removal of the Snapshot product. Upgrade cases also check that the v1.0.0 registration and shortcut are removed. These checks do not cover preservation of real user files, real-game operation, live AI learning, or hardware compatibility. <!-- OpenAI-Codex -->

<!-- OpenAI-Codex -->

<!-- OpenAI-Codex_SourceCode01 -->

<!-- OpenAI-Codex_SourceCode05 -->
