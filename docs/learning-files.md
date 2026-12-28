# Prepare and reopen learning files for Snapshot v1.0.1 on Windows x64

This guide covers the Windows x64 **ShadowPlayer Snapshot v1.0.1**, tag [Snapshot-v1.0.1](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.0.1), source commit **4033c7154dd16fd87466d5c55c47f6f58aa04b8a**. This is an evaluation snapshot, not a full release, and still requires user acceptance. Full gameplay, physical-controller coverage, and compatibility with future builds remain under evaluation.

## Before installing or upgrading

Before upgrading from v1.0.0, use **Learning data > Export learning data…** in the existing app and keep the ZIP separately. Close ShadowPlayer before copying each selected Learning data workspace root. Workspace JSON, JSONL, and SQLite files are separate user files; a learning ZIP does not back them up. Preserve the hidden .shadowplayer-backups and .shadowplayer-trash recovery folders.

The Windows x64 installers are **ShadowPlayer_1.0.1_x64-setup.exe** and **ShadowPlayer_1.0.1_x64_en-US.msi**. Installer metadata names **KingsleyHK0323** as publisher; both files are unsigned. A matching SHA-256 confirms file contents, not publisher identity. Do not bypass Windows security warnings. The historical release currently contains only SHA256SUMS.txt and no installer. The verification steps below apply if you already have an original installer. In PowerShell, run <code>Get-FileHash -Algorithm SHA256 -LiteralPath '.\ShadowPlayer_1.0.1_x64-setup.exe'</code> (substitute the MSI filename) and compare the full result with SHA256SUMS.txt and the GitHub asset value. Stop if any differ.

Recorded SHA-256 values for the original Snapshot release assets:

- SHA256SUMS.txt: 84adbe5066e851f26b3d7573492223c8329348cb6f8287d32b0cbcdf4f7dfef1
- MSI: 9c03aa6ac100a850a6c3666206223f2fe2fa7f18bbc8eedf5a6d1206e66d3ab8
- Setup EXE: d0e5cdebc3a0130d2b78f1d5b6f29137c78591b635af154f9950ea52849a1355

After installation, check **Settings > About, license and privacy** for source commit **4033c7154dd16fd87466d5c55c47f6f58aa04b8a** and compare it with the release information. Stop if it is absent or different. Neither a checksum nor the publisher field is a digital signature.

## Save and verify learning data

In **Learning data**, the default selections are **Learning data** and **Model (included in learning ZIP)**. **AI operation / review log** and **Include round status and AI mode in the learning ZIP** start off; the latter is available only when recorded metadata can be included. Review the preview, then choose **Export selected…** and save a new ZIP outside the installation folder. The optional review log is a separate JSON file, not part of the ZIP; it may contain timestamps, status, selected rectangle coordinates, model names, and review reasons. Inspect it before sharing.

Restart ShadowPlayer and choose **Load local learning ZIP…**. Check the package version, source, and row counts before confirming replacement. Cancel if they differ from your saved preview. A cancelled or rejected ZIP leaves the current models and examples unchanged. Loading does not restore capture, teaching, AI, or input permissions, and does not switch the selected imitation strategy.

Test future versions with a copy and keep the original ZIP and workspace backup until verified. Compatibility with unreleased versions is not guaranteed.

## GitHub-hosted verification and limits

The cited [GitHub-hosted Windows run](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/50966585734) records 1,694 Python tests, five UI checks, learning-ZIP compatibility, clean installation, upgrades from v1.0.0, and removal checks for both installer paths. These checks do not establish external-game performance or physical-controller coverage. Users still need to verify the Snapshot in their own environment before relying on it.

[Source and learning-format notes](https://github.com/KingsleyHK0323/ShadowPlayer/blob/4033c7154dd16fd87466d5c55c47f6f58aa04b8a/README.md) · [Snapshot release tag](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.0.1)

<!-- OpenAI-Codex_SourceCode03Guide -->

## Unreleased — Snapshot Version 1.1.0

The instructions above describe the historical Windows x64 Snapshot v1.0.1. The following describes the unreleased 1.1.0 candidate.

- Use **Load local learning ZIP…** to review a supported ShadowPlayer ZIP in format v1–v8. The candidate validates one bounded read of the archive. The planned review shows the package information and, under **Show SHA-256 details**, the archive and member sizes and hashes from the same bytes as the project to be loaded. A checksum identifies those bytes.
- **Cancel** is the default. Press Esc or choose **Cancel** to keep current examples and models. Loading does not restore capture, teaching, AI or input permissions, or change the selected imitation strategy. A learning ZIP does not replace a backup of your JSON, JSONL and SQLite workspace files.
- Save workspace edits separately. If a notice withdrawal cannot be saved, the app stays open with unsaved text and SQLite row drafts. In a narrow supplementary Teach review or human holdout comparison, use Tab to move between controls and Esc to close the review without applying changes.

<!-- OpenAI-Codex_SourceCode04, OpenAI-Codex_SourceCode05 -->
