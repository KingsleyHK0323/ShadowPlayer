<div align="center">

<h1>
  <a href="https://kingsleyhk0323.github.io/ShadowPlayer/">
    <img src="https://kingsleyhk0323.github.io/ShadowPlayer/assets/brand/shadowplayer-banner.png" width="900" alt="ShadowPlayer">
  </a>
</h1>

<p><strong>An early-stage project exploring machine-learning-led game learning with optional AI assistance.</strong></p>

<p>
  <a href="#overview">Overview</a> •
  <a href="#status">Status</a> •
  <a href="#quick-start">Quick start</a> •
  <a href="#commands">Commands</a> •
  <a href="#validation">Validation</a> •
  <a href="#license">License</a>
</p>

</div>

## Overview

ShadowPlayer aims to make machine learning the core of game learning, with optional local or cloud AI assistance. The intended learning methods include observing a player, making self-directed attempts, reading game tutorials, and learning from gameplay videos.

This checkout corresponds to the project's `Source_Code` branch. It provides a Python worker, a C#/.NET console host, and small command-line utilities for mock demonstrations and local data export. These building blocks do not form a complete game-playing application.

## Status

As of 2026-12-12, the original synthetic demonstration recording and verification commands are available in the published `Source_Code` branch. This checkout contains uncommitted local previews for synthetic learning, Signal Catch, selected-scope analysis, and optional user-configured multimodal assistance. No live local or cloud model has been verified, and this work does not represent a packaged application release.

The grid baseline uses synthetic data. Signal Catch below can learn from manual play in its own window. A one-shot preview can capture a selected window or screen region, but broad game compatibility and external device control remain unverified. The optional Playwright adapter opens a blank browser page.

### Signal Catch — local visual play preview

From the Source_Code directory on Windows, run `python src/python/shadowplayer_worker/worker.py --visual-play`. The preview was tested with Python 3.14, Tk and Pillow 13.0.0. Visual modes require Pillow with Windows window capture support.

1. Choose **Manual** and move the paddle with the left and right arrows. Catch ten falling signals.
2. Choose **Teach** and play a complete round. This clears the previous demonstration. The app samples relative positions from canvas pixels and pairs each observed action with left/right key press and release events using the frame's monotonic capture timestamp. The detailed event journal is bounded and memory-only; sampled state/action examples stay in memory until you choose to export them. Training requires at least 12 samples and two distinct actions.
3. Choose **Imitate** to see the nearest-neighbor model play. It stays still when evidence is insufficient. **Visual rule** is a separate color-tracking baseline. Compare catches, travel, direction changes and duration.
4. Press **Esc**, select **Stop**, or move focus away to stop. The controller moves only this game's paddle and sends no system input.
5. Use **Export learning data…** to save a new ZIP before closing. **Load learning data…** validates the package before replacing the demonstration. Select **Imitate** to use it. Unsaved samples disappear on close. The package contains gameplay observations, timing and actions without raw screenshots. Keep it private.

Each non-manual mode starts its canvas observer only after you select that mode. A dedicated in-process capture thread requests only this canvas window and keeps the Tk interface responsive. The session keeps up to eight numeric position and movement observations in memory and detects estimated catch/miss transitions from visible signal resets. The Visual rule uses a motion estimate with at most 50 ms of look-ahead. Stop, Esc, focus loss, window close, malformed frames, exceptions, or a capture/frame gap over 100 ms clears this short-term memory and stops the round. Late images are discarded and closed. The observer adds no desktop-wide capture or system input. Teach records only keys delivered to this canvas; it does not capture mouse position or read input from other applications.

### Windows scope preview

Run `python src/python/shadowplayer_worker/scope_preview.py` separately. Window mode reads the entire selected client once before optional cropping. Some games may return blank pixels or block the preview. For a smaller initial read, choose **Select screen area** on supported DPI configurations, drag on the primary screen and press Enter. Esc cancels. Anything visible inside that rectangle, including overlapping windows, may appear.

For a local Signal Catch analysis, keep only the 480 × 300 playfield, excluding the heading and controls.

1. Choose **Select 480x300 crop** and click the upper-left corner of the playfield. For pixel precision, enter the X and Y offsets relative to the current preview and choose **Apply x/y crop** instead.
2. Check the retained image. Optionally choose **Load local learning ZIP…** to compare a demonstration with the visual rule.
3. Choose **Analyze Signal Catch**. The detector measures the separation of the gold signal and cyan paddle. The preview never plays a suggested action or refreshes the snapshot automatically. Pixel-only analysis stays local.

Choose **Configure AI…** to select DeepSeek, Anthropic, OpenAI, OpenRouter, Kimi (Moonshot), Ollama Cloud, local Ollama, or a custom OpenAI-compatible endpoint. Provider defaults use DeepSeek `https://api.deepseek.com/chat/completions`, Anthropic Messages `https://api.anthropic.com/v1/messages`, OpenAI `https://api.openai.com/v1/chat/completions`, OpenRouter `https://openrouter.ai/api/v1/chat/completions`, Moonshot `https://api.moonshot.ai/v1/chat/completions`, Ollama Cloud `https://ollama.com/api/chat`, and local Ollama `http://127.0.0.1:11434/api/chat`. Endpoints remain editable. Enter the model identifier required by the selected provider; image support can vary by model. Anthropic uses its Messages protocol and both Ollama modes use Ollama's native chat protocol. Other listed providers use OpenAI-compatible chat completions. Custom endpoints retain the OpenAI-compatible chat option.

**Text** is the default request mode. It sends only the bounded numeric `dx` and `dy` values with the request instructions; it sends no image, pixels, OCR text, UI events, or input history and does not perform OCR or visual interface recognition. To use image input, explicitly select **vision** and a model that supports images. DeepSeek is text-only in this preview. Use **AI review selected scope…** for one request. In vision mode, the confirmation shows the selected crop dimensions, byte count, SHA-256, bounds, endpoint, model and numeric offsets. Every request requires confirmation; cancel sends nothing. Cloud requests require HTTPS and a session-only API key, may incur provider charges, and have no automatic fallback. Local Ollama accepts numeric loopback HTTP only and rejects model identifiers ending in `:cloud` or `-cloud`.

Vision responses may contain multilingual text/numbers with normalized image bounds and model-reported confidence, ordered UI events, and an optional left/stay/right suggestion. Text-only responses can contain only an optional action suggestion. Low-confidence action suggestions become **unknown**. Review a suggestion explicitly: **Accept as training label…** asks for a reason and adds one sample to the local PlayStyle data; **Reject suggestion…** records the reason without changing the model. No suggestion controls the selected game window. Use **Export learning ZIP…** after at least 12 varied labeled samples to save a new local model package, and **Export AI review log…** to save decisions separately with the provider and model identifier. Neither export includes screenshots or API keys. Changing the provider, request mode, endpoint, crop or saved model configuration clears the displayed result; an already confirmed request may finish, but its response is discarded.

Provider request and response handling is covered by offline fake-transport tests only. No local or cloud endpoint, live OCR, annotated multilingual scenes, or actual game has been verified. Confidence is model-reported, not calibrated.

Both 1.0.0 Public Beta and 1.0.0 require learning from player input, understanding the authorized view, local and cloud AI assistance, portable learning data and enforced capture boundaries. These previews do not establish release readiness.

<!-- OpenAI-Codex -->

The normal course repeats for comparison. Matching a score alone cannot establish human-like behavior. No human benchmark has been collected. <!-- OpenAI-Codex -->

**Platform roadmap.** Development currently targets Windows only. Windows 10 and Windows 11 are the initial targets. Each later Windows release will be tested separately before support is announced. Linux support is planned for the future and is currently unavailable. A complete desktop package has yet to be verified on any operating system. <!-- OpenAI-Codex_platform_docs -->

## Current building blocks

<table>
  <tr>
    <td width="50%">
      <h3>Python worker and .NET host</h3>
      <p>The worker returns a one-shot health response. The console host launches it and validates its protocol fields.</p>
    </td>
    <td width="50%">
      <h3>Mock application</h3>
      <p>Dependency-free commands simulate a placeholder screen observation, an input event, and a progress-file write.</p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>Synthetic demonstration records</h3>
      <p>The published command pairs placeholder frame metadata with simulated input events. The local preview adds state-action trajectories in synthetic open and obstacle grids.</p>
    </td>
    <td width="50%">
      <h3>Local data export</h3>
      <p>The export utility writes files from a selected directory into a ZIP archive and verifies the archive contents.</p>
    </td>
  </tr>
</table>

## Quick start

Use Python 3.10 or newer. The mock application uses only the Python standard library. Run commands from the `Source_Code` directory.

Create a synthetic demonstration file at a new path:

```powershell
python src/python/shadowplayer_worker/mock_app.py --record-demonstration .\demonstration.jsonl
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\demonstration.jsonl
```

The first command creates two JSONL records with placeholder observation metadata and simulated actions. It refuses to overwrite an existing output file. The second reads the file, validates its schema, and prints a JSON summary. Invalid lines include their line numbers and cause exit status 1. No image pixels are captured and no model training is performed.

### Local development preview (not yet published)

Generate and validate state-action trajectories, train and evaluate the classifier on a fully held-out scenario, then reload the saved model for a chosen start:

```powershell
python src/python/shadowplayer_worker/mock_app.py --record-grid-demonstration .\grid-demonstration.jsonl --seed 31
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\grid-demonstration.jsonl
python src/python/shadowplayer_worker/imitation_learning.py --dataset .\grid-demonstration.jsonl --holdout-scenario holdout-northwest-6x6 --model-output .\grid-baseline.json --seed 31
python src/python/shadowplayer_worker/imitation_learning.py --model-input .\grid-baseline.json --scenario-id holdout-northwest-6x6 --start-x 5 --start-y 5
```

The grid exporter writes schema `2.0.0` with 147 episodes across five empty-grid scenarios. The validator checks each state-action record and verifies consecutive transitions and episode completion. The trainer fits a multinomial softmax classifier from relative goal coordinates, excludes the entire named scenario from training, and uses learned classifier predictions for rollouts. The prediction command loads the saved weights without retraining, prints each predicted move and confidence plus the final result or failure reason, and leaves the model file unchanged. Supported scenario IDs are `train-southeast-5x5`, `train-southwest-5x5`, `train-northeast-6x5`, `train-center-6x6`, and `holdout-northwest-6x6`. Choose an in-bounds start coordinate; starting on the goal returns immediate success. The model output is created at a new path and existing files are preserved.

The optional obstacle mode writes schema `3.0.0` with a full visible wall map, randomized shortest legal demonstrations, and routes that can temporarily increase Manhattan distance. Validation accepts such detours and rejects wall crossings, mismatched wall observations, and broken state sequences. The obstacle-aware v2 classifier uses player position, adjacent and nearby walls, visible wall density, and map-derived gap offsets. The v3 `--history-aware` option retains the same learned weights and changes rollout action selection: it records the last three observed position/action pairs, tracks cells visited during the current rollout, filters out-of-bounds and wall moves, and prefers a legal destination not yet visited. If legal moves exist but all enter cells seen earlier in the rollout, it falls back to the highest-scoring legal move; if no legal move exists, the rollout records its normal failure. Prediction uses the loaded model, visible scene, and the rollout's own history; it does not read teacher routes or actions.

Run a fixed-seed obstacle experiment and preserve the paired comparison report at a new path:

```powershell
python src/python/shadowplayer_worker/mock_app.py --record-obstacle-demonstration .\obstacle-demonstration.jsonl --seed 1601
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\obstacle-demonstration.jsonl
python src/python/shadowplayer_worker/imitation_learning.py --dataset .\obstacle-demonstration.jsonl --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --model-output .\obstacle-model.json --seed 1601 --epochs 120
python src/python/shadowplayer_worker/imitation_learning.py --compare-models .\grid-baseline.json .\obstacle-model.json --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output .\phase16-comparison.json
```

With seed 1601, the obstacle set contained 2,394 samples across 336 episodes, including 219 legal steps that moved temporarily farther from the goal. Training used 1,500 samples from four layouts and held out 375 and 519 samples from the two listed layouts. Across the same 56 free starts per layout, the old baseline reached 57/112 goals (50.9%) and the obstacle-aware model reached 100/112 (89.3%). The old baseline had 55 wall-collision failures; the new model had 12 cycle failures, all in `holdout-barrier-x2-gap-y0`. The report retains each failed start and its predicted trajectory. Results are synthetic and do not measure visual perception or real-game behavior.

### Phase 17 — History-aware obstacle rollouts

The Phase 17 candidate reuses the Phase 16 v2 classifier weights and applies the history-aware v3 action-selection policy. With seed 1601 and 120 epochs, v2 and v3 were compared on the same 56 free starts in each fully held-out layout. V2 succeeded on 100/112 starts (89.3%); v3 succeeded on 112/112 (100%), resolving 12 cycle failures with 12 paired improvements and no regressions. Scenario split leakage, teacher-action use, and teacher-path use were all false. The paired per-start report is retained at `Resource/ShadowPlayer_Docment/Phase17_History_Evaluation_VisitedSet_2026-12-11.json`; the methodology and reproduction commands are in `Resource/ShadowPlayer_Docment/Phase17_Report_2026-12-11.md`.

Reproduce the paired comparison from a fresh output directory:

```powershell
$runRoot = Join-Path $env:TEMP ('shadowplayer-phase17-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $runRoot | Out-Null
$dataset = Join-Path $runRoot 'obstacles.jsonl'
$v2Model = Join-Path $runRoot 'obstacle-v2.json'
$v3Model = Join-Path $runRoot 'history-v3.json'
$pairedReport = Join-Path $runRoot 'paired-results.json'

python src/python/shadowplayer_worker/mock_app.py --record-obstacle-demonstration $dataset --seed 1601
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration $dataset
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --model-output $v2Model --seed 1601 --epochs 120
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --model-output $v3Model --seed 1601 --epochs 120 --history-aware
python src/python/shadowplayer_worker/imitation_learning.py --compare-models $v2Model $v3Model --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output $pairedReport
```

### Phase 18 — Different orientations and multiple barriers

The opt-in `--record-diverse-obstacle-demonstration` command keeps the existing schema 3.0.0 and six-layout command unchanged while adding eight horizontal, double-barrier, and mixed-orientation layouts. Seed 1801 generated 5,546 samples across 744 episodes and 14 total layouts. Training excluded all six named holdouts (the two Phase 16 layouts and four new layouts), using 3,085 samples from eight other layouts.

On the same 200 free starts across four new held-out layouts, the exact Phase 16 v2 baseline succeeded on 133 starts (66.5%); retraining v2 on the expanded layouts succeeded on 175 (87.5%), with 45 improvements and 3 regressions; the expanded-data v3 history policy succeeded on 194 (97.0%), with 19 improvements and no regressions over expanded v2. The three regressions in the first comparison were confined to the mixed-orientation layout; v3 recovered those starts. Both reports record `scenario_split_leakage: false` and do not use teacher actions or paths at inference. Per-start outcomes and failure trajectories are retained in `Resource/ShadowPlayer_Docment/Phase18_Cross_Orientation_MultiBarrier_Evaluation_2026-12-11.json` and `Resource/ShadowPlayer_Docment/Phase18_History_Paired_Evaluation_2026-12-11.json`; methodology and reproduction commands are in `Resource/ShadowPlayer_Docment/Phase18_Report_2026-12-11.md`.

### Phase 19 — Multi-seed stability and generalization

Five paired demonstration-generation and training seeds (1601, 1801, 2027, 31415, 27182) each used 3,085 training samples from eight layouts and evaluated both models on the same 200 starts in four complete held-out diverse layouts. Across 1,000 paired starts, V2 reached 830 goals (83.0%; per-seed range 79.5–87.5%, population SD 2.59 percentage points) and V3 reached 960 (96.0%; range 95.0–97.0%, SD 0.84 points). V3 had 130 paired improvements and no regressions. Both versions used identical learned weights within each seed; the comparison isolates the history-aware inference policy for these runs. The per-seed JSON files retain all outcomes and failure trajectories; `Resource/ShadowPlayer_Docment/Phase19_Report_2026-12-11.md` documents the method, limitations, and commands.

With seed 31 and 400 training epochs, the local preview used 443 training records from four scenarios and held out 180 records from `holdout-northwest-6x6`. Held-out action accuracy was 73.9%. Model-only rollouts succeeded from all 35 non-goal starts (35 successes, 0 failures; mean 5.14 moves). These results describe only generated grid data and do not measure real-game behavior.

### Phase 20 — Resumable training checkpoints

The training CLI can save a schema 1.0.0 checkpoint after every completed epoch and resume from it without changing the source checkpoint. Checkpoints bind the dataset SHA-256, held-out scenarios, feature set, model version, seed, and total epoch count. Resume with a new `--checkpoint-output` path; an existing output is preserved. `--max-epochs-this-run` pauses at an epoch boundary and does not write the final model. A completed resume writes the same model JSON as uninterrupted training.

```powershell
$dataset = ".\grid-demonstration.jsonl"
$model = ".\resumed-model.json"
python src/python/shadowplayer_worker/mock_app.py --record-grid-demonstration $dataset --seed 31
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-northwest-6x6 --model-output .\full-model.json --seed 47 --epochs 35
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-northwest-6x6 --model-output $model --seed 47 --epochs 35 --checkpoint-output .\checkpoint-1.json --max-epochs-this-run 11
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-northwest-6x6 --model-output $model --seed 47 --epochs 35 --resume-from .\checkpoint-1.json --checkpoint-output .\checkpoint-2.json --max-epochs-this-run 13
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-northwest-6x6 --model-output $model --seed 47 --epochs 35 --resume-from .\checkpoint-2.json --checkpoint-output .\checkpoint-final.json
Get-FileHash .\full-model.json, $model -Algorithm SHA256
```

The current synthetic CLI tests compare uninterrupted training with staged resume for both the open-grid model and the obstacle-history v3 model. Real-game training and recovery after a machine or process failure remain unverified.

Phase 22 adds a mocked checkpoint-flush failure test. It verifies that a failed atomic checkpoint update leaves both the source checkpoint and the previous output bytes unchanged and removes the temporary file. The test does not fill a disk or simulate a real power loss.

### Phase 21 — Bounded cycle escape

The optional `--cycle-escape` flag creates a v4 model from schema 3.0.0 obstacle demonstrations. It keeps the v3 classifier training procedure and weights, then adds a rollout-only retry policy: at a repeated cell, choose the highest-scoring legal action not yet attempted from that cell, for at most three escape actions per rollout. It uses the rollout's observed positions and actions and the visible wall map; it does not read teacher actions or routes. Paired reports retain failed trajectories and cycle diagnostics.

Across the five Phase 19 seeds and the same four fully held-out layouts, v3 reached the goal on 960/1,000 starts (96.0%) and v4 on 971/1,000 (97.1%), with 11 paired improvements and no regressions. V4 rescued 11 of the 40 prior v3 cycle failures. Per-seed v4 results ranged from 193/200 to 196/200 (96.5–98.0%). The remaining 29 failures are cycles: 9 in the double-horizontal layout and 20 in the mixed-orientation layout. These results cover only the fixed synthetic grids. See `Resource/ShadowPlayer_Docment/Phase21_Report_2026-12-11.md` and its five paired JSON reports for the method, commands, and per-start outcomes.

## Commands

### Worker health check

Run the Python worker directly:

```powershell
python src/python/shadowplayer_worker/worker.py --health
```

The worker prints JSON containing `protocol_version`, `worker_identity`, and `availability_status`. An available response confirms only that the worker answered.

Run the .NET host health check with an installed Python executable. Replace the example path with the absolute path to your Python 3.10 or newer executable:

```powershell
$pythonExe = "C:\Path\To\python.exe"
dotnet run --project src/dotnet/ShadowPlayer.Host/ShadowPlayer.Host.csproj -- $pythonExe src/python/shadowplayer_worker
```

The host starts the worker with `--health` and validates the response. It does not start a game or a training session.

### Mock application

The following commands simulate their respective actions. They do not interact with a real game or physical input device.

| Command | Result |
|---|---|
| `python src/python/shadowplayer_worker/mock_app.py --capture .\frame.json` | Writes placeholder frame metadata as JSON. |
| `python src/python/shadowplayer_worker/mock_app.py --register move_forward` | Returns a simulated input-registration result. |
| `python src/python/shadowplayer_worker/mock_app.py --save-progress .\progress.json '{"episode":1}'` | Writes the supplied text. It does not save real training state. |
| `python src/python/shadowplayer_worker/mock_app.py --record-demonstration .\demonstration.jsonl` | Writes two paired synthetic observation-action records and fails if the output file already exists. |
| `python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\demonstration.jsonl` | Reads and validates each JSONL record, reports line-specific errors, and exits 1 when invalid. |
| `python src/python/shadowplayer_worker/mock_app.py --record-grid-demonstration .\grid-demonstration.jsonl --seed 31` | Local preview: writes varied synthetic state-action episodes for five empty-grid scenarios. |
| `python src/python/shadowplayer_worker/imitation_learning.py --dataset .\grid-demonstration.jsonl --holdout-scenario holdout-northwest-6x6 --model-output .\grid-baseline.json --seed 31` | Local preview: trains on all other scenarios and reports held-out action accuracy and prediction-only rollout success/failure metrics. |
| `python src/python/shadowplayer_worker/imitation_learning.py --model-input .\grid-baseline.json --scenario-id holdout-northwest-6x6 --start-x 5 --start-y 5` | Local preview: reloads a saved model and prints a stepwise prediction for the chosen start without training or writing files. |
| `python src/python/shadowplayer_worker/mock_app.py --record-obstacle-demonstration .\obstacle-demonstration.jsonl --seed 1601` | Local preview: writes schema 3.0.0 demonstrations with visible walls and legal detours. |
| `python src/python/shadowplayer_worker/mock_app.py --record-diverse-obstacle-demonstration .\diverse-obstacles.jsonl --seed 1801` | Local preview: writes schema 3.0.0 demonstrations across vertical, horizontal, and multi-barrier layouts. |
| `python src/python/shadowplayer_worker/imitation_learning.py --dataset .\obstacle-demonstration.jsonl --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --model-output .\history-v3.json --seed 1601 --epochs 120 --history-aware` | Local preview: fits the obstacle classifier and saves a v3 model using the observed-history action-selection policy. |
| `python src/python/shadowplayer_worker/imitation_learning.py --dataset .\diverse-obstacles.jsonl --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --holdout-scenario holdout-diverse-double-horizontal-y1-gap-x2-y5-gap-x7 --holdout-scenario holdout-diverse-double-vertical-x2-gap-y6-x6-gap-y0 --holdout-scenario holdout-diverse-horizontal-y3-gap-x8 --holdout-scenario holdout-diverse-mixed-v2-gap-y1-y6-h5-gap-x1 --model-output .\cycle-escape-v4.json --seed 1601 --epochs 120 --cycle-escape` | Local preview: saves a v4 model with a bounded, model-ranked retry policy for repeated cells. |
| `python src/python/shadowplayer_worker/imitation_learning.py --compare-models .\grid-baseline.json .\obstacle-model.json --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output .\phase16-comparison.json` | Local preview: runs both models from identical free starts in two held-out obstacle layouts and saves per-start outcomes plus failed trajectories. |
| `python src/python/shadowplayer_worker/imitation_learning.py --compare-models .\obstacle-v2.json .\history-v3.json --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output .\phase17-comparison.json` | Local preview: compares v2 and v3 from identical free starts and saves per-start outcomes plus failure trajectories. |

### Data export

Export every file under a local data directory to a ZIP archive, then verify it:

```powershell
python src/python/shadowplayer_worker/export_data.py --export .\user-data.zip .\user-data
python src/python/shadowplayer_worker/export_data.py --verify .\user-data.zip
```

The export command creates or replaces the ZIP at the specified output path. The archive is not encrypted, and the utility does not upload it.

## Validation

Run the Python test suite from the `Source_Code` directory. The full suite includes Host–Worker integration tests and requires the .NET 10 SDK as well as Python 3.10 or newer:

```powershell
python -m unittest discover -s tests/python -v
```

Build the .NET host with the .NET 10 SDK:

```powershell
dotnet build src/dotnet/ShadowPlayer.Host/ShadowPlayer.Host.csproj
```

On 2026-12-11, five selected Python suites passed 38/38 tests: `test_game_adapter.py` (4), `test_export_data.py` (8), `test_mock_app.py` (15), `test_imitation_learning.py` (8), and `test_worker_health.py` (3). They cover legacy compatibility, grid and obstacle generation, legal detours, wall collision rejection, diverse scene connectivity, scenario holdouts, saved-model prediction, boundary and malformed-model errors, paired cross-layout comparisons, retained failure paths, read-only model loading, and output-file protection. The Host–Worker integration suite was skipped because it starts `dotnet run`; no .NET build, local runner, or workflow was used.

On 2026-12-12, seven selected Python suites passed 58/58 tests: `test_ai_assist.py` (13), `test_human_input.py` (5), `test_visual_play.py` (14), `test_scope_analysis.py` (7), `test_scope_preview.py` (8), `test_learning_package.py` (5), and `test_play_style.py` (6). AI transport tests used an injected in-memory response and made no network request. No local or cloud model, Windows UI flow, external game, .NET host, runner or workflow was tested.

## Project layout

```text
Source_Code/
├── src/
│   ├── python/shadowplayer_worker/
│   │   ├── worker.py
│   │   ├── visual_play.py
│   │   ├── scope_preview.py
│   │   ├── ai_assist.py
│   │   ├── human_input.py
│   │   ├── mock_app.py
│   │   ├── imitation_learning.py
│   │   ├── export_data.py
│   │   └── game_adapter.py
│   └── dotnet/ShadowPlayer.Host/
│       ├── Program.cs
│       └── ShadowPlayer.Host.csproj
└── tests/python/
    ├── test_mock_app.py
    └── test_imitation_learning.py
```

## Data handling

The mock demonstration file contains generated metadata and simulated events only. The export utility writes a local, unencrypted archive and performs an integrity check. It does not send data to a server or cloud storage.

## License

Source code is available under the [PolyForm Noncommercial License 1.0.0](LICENSE). The license restricts commercial use. ShadowPlayer is source-available software.

For project history, see the [Change Log](Change%20Log.md).

Copyright © 2026 Kingsley.

<!-- Updated by: OpenAI-Codex -->
