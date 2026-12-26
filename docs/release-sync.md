# Release metadata and Pages synchronization

`Source_Code` owns the release-data generators, public Markdown, and repository release notes. `Website` owns the static site and its Release library at [`#releases`](https://kingsleyhk0323.github.io/ShadowPlayer/#releases). Both Pages workflows build a verified artifact using the two checkouts. They publish only the generated output.

Snapshot v1.0.1 remains a published Windows snapshot. Snapshot Version 1.0.2 is planned and unreleased. Version 1.0.1 Public Beta remains reserved and has no download.

## Pages workflows and commit provenance

| Workflow | Trigger and inputs |
| --- | --- |
| [Publish Pages from trusted source and site](https://github.com/KingsleyHK0323/ShadowPlayer/blob/Source_Code/.github/workflows/source-pages.yml) | `Source_Code` pushes that touch documentation, sync tooling or its listed dependency inputs, published GitHub Release events, manual dispatch on `Source_Code`, and allowlisted completions of **Windows beta candidate** or **Sync release notes**. It checks out the current `Source_Code` and `Website` heads. The latest matching Website push or manual run must have succeeded for that exact Website commit. The gate also verifies the workflow identity and required package and deployment jobs in the same attempt. Both heads are rechecked before artifact upload and again before deployment. |
| [Website checks and deployment](https://github.com/KingsleyHK0323/ShadowPlayer/blob/Website/.github/workflows/website-pages.yml) | Eligible pushes to `Website`, pull requests targeting `Website`, and manual dispatch on `Website`. Pull requests run validation only. Publication requires the successful site validation and a trusted, publishable push or manual run on the official `Website` branch. The publish job combines the immutable Website event commit with the current `Source_Code` head and rechecks both heads before artifact upload. It checks the release preview before upload. A separate browser check can inspect the deployed site on a qualifying manual run or a push marked `[browser-check]`. |

The workflows check out `Source_Code` with full history and disable checkout credential persistence. They run the trusted [`.github/sync` tools and unit tests](https://github.com/KingsleyHK0323/ShadowPlayer/tree/Source_Code/.github/sync) on GitHub-hosted Ubuntu. `pages_output.py` selects public Website files and tracked English Markdown from `Source_Code/docs/`, then writes to a fresh directory under `RUNNER_TEMP`. `release_data.py`, `release_notes.py`, `metrics.py`, and `sbom.py` add the generated data. `verify_output.py` verifies the combined output before upload. Deployment uses the shared Pages concurrency group and the verified artifact. Review the failed gate if either branch moves during packaging.

`data/deployment.json` records two full commit SHAs for each artifact. `sourceCommit` identifies the exact source and documentation checkout used to generate the output. `websiteCommit` identifies the exact site checkout. The Release library displays both. The release tag identifies a published release, and `data/tests.json` carries the separate commit identity of the Windows run it describes.

## Public release data

| Path | Contract |
| --- | --- |
| `data/latest-release.json` | Schema-version 1 release record with availability, tag, numeric version where known, channel, release URL, publication time, assets, and verification status. When no public release is available, the record links to the GitHub Releases index. |
| `version.json` | The same record with `downloadUrl` and `sha256`. Both identify the approved setup EXE only for a verified `snapshot` or `release` record. Both are `null` otherwise. This file is public download metadata. |
| `data/releases.json`, `data/changes.json`, `releases.atom` | Public release history, available comparisons between existing release tags, and an Atom feed. A missing tag comparison is recorded as unavailable. |
| `data/deployment.json` | Source and Website commit SHAs plus the public Markdown paths included in the artifact. |
| `data/tests.json` | The newest eligible completed Windows candidate run and the counts attributable to its hosted Python-suite step. The record can link to the run with counts still `null` if its logs cannot prove them. The conclusion is the run conclusion. |
| `docs/sbom.cdx.json` | The CycloneDX source SBOM at `sourceCommit`. It records Windows build lock hashes, Linux x86-64 wheel declarations and hashes, and .NET project and dependency evidence. Wheel hash evidence retains its platform and source. |

The release generator checks that GitHub's latest public release agrees with its entry in the public release list. Drafts and GitHub prereleases are excluded. The current download contract covers the allowlisted Windows setup EXE, MSI, and `SHA256SUMS.txt`. The manifest must list exactly the two expected installer filenames. The generator checks the manifest bytes against its reported size and GitHub SHA-256 digest. For `verified: true`, GitHub must report SHA-256 digests for all three assets, and both installer digests must match the manifest. Contradictory metadata fails validation. The generator downloads the checksum manifest and relies on GitHub's installer digests. The website requires agreement between the verified release record and `version.json` before offering direct downloads. When that evidence is missing or inconsistent, the GitHub release link remains the fallback for a valid release record. This contract does not expose Linux packages.

Release hashes establish integrity evidence for the listed assets. Hosted logs describe the recorded run, platform, and test scope. The SBOM describes source declarations and imports. Installation on other systems, installed file inventories, hardware compatibility, and product acceptance require separate evidence.

## README and Change Log synchronization

[Sync release notes](https://github.com/KingsleyHK0323/ShadowPlayer/blob/Source_Code/.github/workflows/sync-readme.yml) accepts a published GitHub Release event or a manual dispatch on the official `Source_Code` branch. It tests the sync tools, reads validated release data, and updates only the region between `<!-- RELEASE-START -->` and `<!-- RELEASE-END -->` in each of `README.md` and `Change Log.md`. The generator requires one complete marker pair per document and preserves manual text outside that pair. An unchanged result requires no commit.

The workflow checks the source base SHA and branch protection before committing and rechecks the branch before pushing. If a push is allowed, it uses a normal documentation commit with `[skip ci]` and verifies that the commit reached `Source_Code`. If branch protection is enabled or cannot be verified, the branch moves, or a push is denied or unconfirmed, the workflow uploads an exact review patch with its base SHA and reports that manual review is required. An authorized maintainer can review the patch through the repository's normal pull request process. The workflow also uploads `release-draft.md` as a separate artifact when generation succeeds. Both artifacts are retained for three days. The draft is for manual review only.

Release publication, tag changes, automatic pull requests, Discussions, Projects, Notion, and external notifications are outside the synchronization automation. A published-release event is an input to the documented workflow. Manual synchronization is unverified for this revision.

<!-- OpenAI-Codex_SourceCode01 -->
<!-- OpenAI-Codex_GitHubREPOManager02 -->