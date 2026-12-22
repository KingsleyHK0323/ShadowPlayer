# Release metadata and Pages synchronization

This document describes the proposed public release-data contract and GitHub Pages handoff. It does not claim that the synchronization workflow is integrated, that a release has been published, or that any verification has passed. Snapshot v1.0.1 remains distinct from a formal release.

## Responsibilities and current status

- The `Source_Code` default branch owns the reviewed synchronization tools and workflow definitions. It is the source for release metadata, notes, deployment revisions, the Windows verification-suite summary, and the source SBOM.
- The `Website` branch owns the static site presentation. Its release library is the `#releases` section of the home page and reads generated public data. It must not infer a release, successful validation, or installer verification from missing data.
- The current `source-pages.yml` workflow is the earlier Website-only path. It runs on pushes to `Source_Code` and manual dispatch, checks out `Website`, and uploads that branch as the Pages artifact. The reviewed baseline has no `.github/sync/` tools or `sync-readme.yml`. Integrate and review the combined data pipeline and readme-sync workflow before treating this contract as active automation.

## Public output contract

All generated files are UTF-8. JSON data files use LF line endings. Unknown or unavailable results remain unavailable; they are never represented as a successful result or a zero count.

| Public path | Contract |
| --- | --- |
| `data/latest-release.json` | Flat schema-version 1 release record with `modifiedBy`, `available`, `tag`, `version`, `channel`, `url`, `publishedAt`, `assets`, and `verified`. `version` is a numeric `x.y.z` string or `null`. `channel` is `snapshot`, `release`, `legacy`, or `unknown`. When no version is available, `url` points to `https://github.com/KingsleyHK0323/ShadowPlayer/releases`. Each asset has `name`, `url`, `sha256`, `size`, and `kind`. `sha256` is lowercase 64-character hexadecimal or `null`; `size` is a positive integer; `kind` is `setup`, `msi`, or `checksums`. `verified` may be `true` only after both installer assets and the checksum manifest have been completely checked. |
| `version.json` | The same flat release record plus `downloadUrl` and `sha256`. |
| `data/releases.json` | `{schemaVersion: 1, modifiedBy, releases: [...]}`. Each item uses the release-record fields above. |
| `data/changes.json` | `{schemaVersion: 1, modifiedBy, releases: [...]}`. Each release contains `tag`, `url`, `publishedAt`, `summary`, and `commits`, with each commit containing `sha` and `category`. |
| `data/deployment.json` | `{schemaVersion: 1, modifiedBy, sourceCommit, websiteCommit, documents}`. `documents` lists public Markdown paths only. |
| `data/tests.json` | `{schemaVersion: 1, modifiedBy, available, runUrl, commit, conclusion, completedAt, passed, skipped, failed, durationSeconds}`. This describes the latest completed Windows verification Python suite, not overall CI. The `passed`, `skipped`, and `failed` counts may be `null` when no valid result is available; do not replace missing results with zero. |
| `releases.atom` | Atom feed generated from the validated public release records. |
| `docs/sbom.cdx.json` | CycloneDX SBOM for `Source_Code` only. It is not evidence of the installed EXE or MSI contents. |

Release metadata is public GitHub data. Checksum verification describes the listed installer assets only. It does not establish installation success, human acceptance, real-game behavior, live AI behavior, or hardware compatibility.

## Proposed hosted pipeline

The data pipeline uses standard GitHub-hosted Ubuntu runners within the free allowance available to this public repository. Check out the `Source_Code` default branch with full history (`fetch-depth: 0`) and `persist-credentials: false`. Check out the `Website` branch into a separate directory with credentials persistence disabled. Set `SRC`, `SITE`, and `OUT` to those checkout paths and a new, unique, not-yet-existing directory under `RUNNER_TEMP`.

Run these steps in order with Python 3 and the standard library only:

1. `python3 -B -m unittest discover -s "$SRC/.github/sync" -p 'test_*.py' -v`
2. `python3 -B "$SRC/.github/sync/pages_output.py" --site "$SITE" --source "$SRC" --out "$OUT"`
3. `python3 -B "$SRC/.github/sync/release_data.py" --out "$OUT"`
4. `python3 -B "$SRC/.github/sync/release_notes.py" --source "$SRC" --out "$OUT"`
5. `python3 -B "$SRC/.github/sync/metrics.py" --out "$OUT"`
6. `python3 -B "$SRC/.github/sync/sbom.py" --source "$SRC" --out "$OUT"`
7. `python3 -B "$SRC/.github/sync/verify_output.py" --out "$OUT" --source "$SRC" --site "$SITE"`

Only the release-data and metrics steps receive the built-in `GH_TOKEN`. The release-data request reads GitHub Releases. Metrics requires only `actions: read` and `contents: read`. Do not use an external PAT. Upload only `OUT` with the Pages artifact action; never upload a checkout, test fixture, or source tree as the site artifact. Keep Actions pinned to reviewed full commit SHAs, grant minimum permissions, and retain the serialization groups `shadowplayer-pages-workflow` and `shadowplayer-github-pages`. Do not run privileged code from untrusted pull requests, add a schedule, or add another trigger repository.

The proposed `sync-readme.yml` uses the same standard GitHub-hosted Ubuntu runner class within the free allowance and runs only for a published release or manual `workflow_dispatch`. It validates the document SHA and changes only the `RELEASE-START` to `RELEASE-END` regions in `README.md` and `Change Log.md`, using `[skip ci]`. Manual notes remain outside those regions. It does not create pull requests, change Discussions or boards, notify Notion, or edit an existing GitHub Release. A synchronized release record is not installation evidence.

## Manual recovery

After the workflow integration is reviewed, open the repository's **Actions** page, select the release synchronization workflow on the `Source_Code` default branch, and choose **Run workflow**. For an automatic or manual run failure, inspect the first failed stage in Actions logs. Do not publish partial output, invent missing counts, change verification flags manually, or rewrite a release record outside the validated generators. Correct the source or Website input in its responsible branch and rerun through the approved workflow.

If branch protection prevents the approved workflow from applying its narrowly scoped marker update, stop automation and hand a reviewable patch to an authorized maintainer for manual application. Do not bypass branch protection or force-push. No automatic pull request or external notification is part of this flow.

<!-- OpenAI-Codex_SourceCode01 -->