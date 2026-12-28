# Change Log

## Snapshot 1.1.1 — Unpublished source-development candidate

- Plan fresh installation and automatic replacement of recognized same-account versions, including 1.1.0. The published 1.1.0 installers remain fresh-only.
- Pin the archived original 1.0.0 and 1.0.1 MSIs and the real published 1.1.0 installer identities. Keep -FreshOnly isolated from predecessor inputs. Full upgrade and cleanup acceptance remains pending. <!-- OpenAI-Codex_snapshot111_docs -->

The historical plans below do not establish acceptance of 1.1.1.


## Snapshot v1.1.0 — Historical Windows packaging plan

- Advance Windows payload, PE and installer identities to 1.1.0 with a distinct ProductCode. Preserve the UpgradeCode, component keys and historical recovery baselines. Plan separate `-FreshOnly` MSI and Setup checks for clean installation, launch and removal. The default full mode still requires both verified predecessor MSIs and complete upgrade validation. <!-- OpenAI-Codex_SourceCode01, OpenAI-Codex_SourceCode05 -->
- After clean-install and removal checks, plan isolated synthetic related-MSI fixtures on disposable GitHub Windows hosts. For both Setup and MSI, require refusal without changes for 1.0.0, 1.0.9, 1.1.0 with a different ProductCode, and 1.1.1, preserving the installed fixture and user files and recording the corresponding failure stage. Synthetic cases do not replace upgrade validation with the original installers. <!-- OpenAI-Codex_SourceCode05 -->
- Plan hosted-only recovery of the exact predecessor MSIs from same-repository run `52272268201` at `79002f7` only when both historical releases match their checksum-only records. Verify sizes and hashes before reusing or retaining one QA archive for up to 90 days. Original Setup EXE and published updater handoff checks remain required for full acceptance. <!-- OpenAI-Codex_SourceCode05 -->

## Earlier unreleased Windows Snapshot v1.0.2 draft (superseded)

- Bundle the native frame-grid library built offline with the hosted Rust toolchain and require the GUI self-check. <!-- OpenAI-Codex_SourceCode02 -->
- Advance the Windows x64 payload, manifest, MSI, and PE version identities to 1.0.2. Use a new ProductCode and preserve the UpgradeCode and component keys.
- Plan verified source recovery from either published v1.0.0 or Snapshot v1.0.1 MSI embedded in the candidate Setup. Select the source only for a unique, exact current-user predecessor.
- Expand hosted Windows validation to ten planned cases across fresh installs and both earlier MSI and Setup paths. Record no passing results or release publication here.
- Document the official original MSI hashes and the recovery steps for a missing source. <!-- OpenAI-Codex_SourceCode02 -->

## Windows 1.0.1 candidate identity and install scope

- Document the 1.0.1 candidate product and launcher identity, PE publisher metadata, and MSI and Setup EXE filenames.
- Record the four-case fresh-install and v1.0.0 upgrade scope while keeping the published v1.0.0 paths historical. <!-- OpenAI-Codex -->

## Hosted GUI display API self-check

- Corrected the frozen GUI self-check to match the application's display-choice module contract.
- The check requires `display_choices.display_language` to reference the imported `display_language` module, `bind_display_choices` to be callable on the choices module, and `current`, `selection_serial`, and `text` to be callable on the language module.
- GitHub-hosted installation jobs must revalidate this correction. No runtime result is claimed here.

## Standard numeric ZIP acceptance steps

- Updated the public guide to match the standard single-source numeric ZIP export and its single replacement dialog.
- Clarified the Signal Catch sample threshold, export choices, restart steps, and authorization state after loading.
## Hosted current-user registration verification

- Replaced the assumption that a conventional current-user Uninstall registry key must exist with an authoritative Windows Installer `MsiGetProductInfoExW` query for the fixed candidate ProductCode in the current user's unmanaged context.
- Required the API-reported `State` to match `5` and the installed product name, version, and publisher to match by ordinal comparison. Before installation and after the test uninstall, the same context must report `ERROR_UNKNOWN_PRODUCT` (`1605`).
- Preserved the existing `ProductState` checks, optional display-field cross-check when the conventional Uninstall key is present, and `installedByThisTest` cleanup guard. The absence of that key is not accepted as proof of installation.
- This check covers silent installation on GitHub-hosted Windows. The interactive installer requires separate verification.

## Hosted MSI AppSearch schema correction

- Added the standard nine-column `Signature` table required by the existing `AppSearch` and raw 64-bit `RegLocator` lookup. The table intentionally has no signature rows.
- Extended package verification to reopen the MSI, require the `Signature` table and its nine required columns, and reject any rows without weakening the existing launch-condition checks.
- GitHub-hosted installation jobs exercise both the standalone MSI and the Setup executable.

## Hosted MSI action failure diagnostics

- Aligned the Start Menu shortcut component's Registry identifier, component key path, and owned HKCU Registry name with the package validator's fixed StartMenuShortcut contract.
- Kept the existing fixed-stage, positive invocation-line, and observed integer exit-code failure reporting.
- Streamed the failed direct-MSI attempt's existing verbose log to identify the first allowlisted action ending with return value 3, the previous successful action, a capped failure chain, and the last allowlisted action and operation before the first rollback marker. If no marker is observed, the action and operation at first failure are explicitly used as a fallback.
- Classified fixed four-digit Windows Installer Error and Note codes separately near the first failure and rollback. Note codes are reported as informational clues, not causes; error 2265 is marked as a storage-access-denied clue only when its source line contains the exact approved marker.
- Added value-free launch-condition, `SPWINDOWSBUILD`, `VersionNT64`, and fatal-marker status fields. The bounded summary never emits log text, property values, paths, registry data, process output, environment values, or exception messages; diagnostic failure preserves the original installer result.
- GitHub-hosted revalidation of this correction is pending.

## Hosted payload validation correction

- The PyInstaller spec omits only the verified zero-length Pillow data markers during final TOC merging.
- Documented the workflow as the only complete hosted build procedure and its hash-locked requirements.
- The validator rejects every other zero-length payload file before writing the manifest.
- Focused tests cover marker paths and types, non-empty marker-name files, unexpected empty files, and manifest completeness.

## 1.0.0 Public Beta bundle candidate

- Added a separate windowed GUI entry and console practice-child entry for a Windows x64 one-folder payload.
- Kept the source-mode isolated Python child command and added a fixed sibling executable command for frozen bundles.
- Added silent offline self-check entry points and a validator that writes an external payload manifest bound to the GitHub commit.
- Added project and third-party license notices for the payload root, with pinned Tcl/Tk 9.0.5 upstream license bytes.
- Pinned the candidate to Python 3.14.11 x64 and PyInstaller 6.22.3 and added Tcl/Tk zipfs runtime checks.
- Corrected the hosted staging command to resolve the checkout root from the packaging script.

<!-- OpenAI-Codex -->
