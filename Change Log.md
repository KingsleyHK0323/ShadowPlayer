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

## 2026-12-11 — Local development preview

- Added `mock_app.py --record-grid-demonstration` with schema 2.0.0, five synthetic empty-grid scenarios, 147 varied starts, and 623 paired state-action records. The JSONL verifier now checks grid bounds, action transitions, episode ordering, and goal completion while retaining schema 1.0.0 support.
- Added `imitation_learning.py`, a standard-library softmax classifier trained through the normal CLI. It excludes one complete scenario from training, evaluates held-out action accuracy, and reports model-only rollouts with successes, failures, and failure reasons.
- Seed 31 / 400 epochs: 443 training samples across four scenarios; 180 held-out samples; 73.9% held-out action accuracy; 35/35 held-out starts reached the goal with 0 failures and 5.14 mean moves.
- Updated `README.md` with commands, metrics, the local/unpublished status, and synthetic-only limitations.
- Verified with `test_mock_app.py` (12/12) and `test_imitation_learning.py` (4/4); the full suite and .NET build were not run.
- Added a read-only model reuse CLI: `imitation_learning.py --model-input MODEL_PATH --scenario-id SCENARIO_ID --start-x X --start-y Y`. It validates the saved model contract and coordinates, reports every predicted move and confidence, and returns final success or a failure reason without retraining or overwriting files.
- Verified saved-model CLI readback on the prior training output, including already-at-goal success, out-of-bounds start rejection, a predicted out-of-bounds failure, malformed model rejection, and byte-preservation of the source model (imitation-learning tests 5/5).
- Added optional obstacle demonstration schema 3.0.0 with visible wall maps and legal detours; validation rejects wall crossings, invalid wall observations, and broken trajectories while retaining schema 1.0.0 and 2.0.0 support.
- Extended the training CLI with obstacle-aware visible-map features and repeated held-out scenarios. Added paired comparison of the prior open-grid baseline and new obstacle model, recording every start plus full failure trajectories to a new JSON report.
- Seed 1601 produced 2,394 samples and 336 episodes, including 219 temporary Manhattan-distance increases. The model trained on 1,500 samples across four layouts and held out two layouts. Across 112 paired starts, the baseline succeeded 57 times (50.9%) and the obstacle model succeeded 100 times (89.3%); failures were retained in `Resource/ShadowPlayer_Docment/Phase16_Cross_Scene_Evaluation_2026-12-11.json`.
- Added `Resource/ShadowPlayer_Docment/Phase16_Report_2026-12-11.md` with methodology, results, reproduction commands, limitations, and reprioritized follow-up work. Verified with `test_mock_app.py` (14/14) and `test_imitation_learning.py` (6/6); the full suite and .NET build were not run.

<!-- Signature: OpenAI-Codex -->
