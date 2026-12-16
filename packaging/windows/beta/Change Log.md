# Change Log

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
