# Native desktop dependency and acceptance workflow

Authored by: OpenAI-Codex_native111_platform

The manifest in this directory is the approved dependency blueprint for
`src/rust/desktop/Cargo.toml`. It is not a Cargo workspace or an application
package. Keep the production manifest identical to this file.

The Native desktop acceptance workflow runs only for the public
KingsleyHK0323/ShadowPlayer repository on the Source_Code branch, on standard
GitHub-hosted Ubuntu 24.04 and Windows 2025 runners. Manual dispatch is subject
to the same checks. The workflow has read-only repository access and does not
publish releases or write to the repository.

Before the desktop source directory exists, the Ubuntu job generates a lockfile
from a temporary copy of the blueprint and an empty main.rs. It verifies that
all external packages are checksummed crates.io packages and uploads only
Cargo.lock as a seven-day artifact named `shadowplayer-desktop-lock-<sha>`.
Review and commit that artifact alongside the identical production manifest.
An incomplete source directory fails closed; it never triggers regeneration.

Once the production manifest exists, a committed Cargo.lock is mandatory.
Both platforms validate the manifest and lockfile, fetch with --locked, then
test and build the release with --locked --offline. Acceptance runs the
resulting binary with --self-check and --smoke-test. Linux uses Xvfb; Windows
uses the hosted native desktop. Both smoke commands must terminate successfully
within the time limit. These checks do not establish manual UI acceptance.

The approved toolchain is preinstalled stable Rust 1.95 or newer. The workflow
does not install a toolchain, cache dependencies, use secrets, or publish
application binaries. Ubuntu installs only the distribution display runtime
needed for the hosted Xvfb check.
