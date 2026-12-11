# Change Log

## 2026-12-10

- Added `mock_app.py --record-demonstration` to save paired synthetic screen-observation metadata and input events as a local JSONL dataset.
- The command marks generated samples as synthetic and refuses to overwrite an existing output file.
- Documented the command and its limitations in `README.md`.
- Verified with the mock application test suite (7/7 tests passed).

## 2026-12-11

- Added `mock_app.py --verify-demonstration` to read and validate the generated JSONL schema without modifying the file.
- Reports JSON, UTF-8, and schema errors with JSONL line numbers, and returns exit status 1 when the file is invalid or cannot be read.
- Updated `README.md` with the validation command and its result format.
- Verified with the targeted mock application suite (10/10 tests passed).

<!-- Signature: OpenAI-Codex -->
