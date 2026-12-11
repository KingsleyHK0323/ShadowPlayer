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

As of 2026-12-11, the original synthetic demonstration recording and verification commands are available in the published `Source_Code` branch. This branch update does not represent a packaged application release. The stateful grid and obstacle demonstrations, model training, prediction, and comparison commands below are an uncommitted local development preview and are not included in the published branch.

All demonstration data is synthetic. The grid baseline is trained and evaluated only in the mock environment; real screen capture, physical device input, game compatibility, and game-playing performance have not been implemented or verified. The optional Playwright adapter opens a blank browser page and does not connect to a game. Windows is the initial target.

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

The optional obstacle mode writes schema `3.0.0` with a full visible wall map, randomized shortest legal demonstrations, and routes that can temporarily increase Manhattan distance. Validation accepts such detours and rejects wall crossings, mismatched wall observations, and broken state sequences. Obstacle-aware training adds player position, adjacent and nearby walls, visible wall density, and map-derived gap offsets to the model features. Prediction uses only the loaded classifier and the visible scene; it does not read a teacher trajectory. The model can be compared against the earlier open-grid baseline on complete held-out layouts.

Run a fixed-seed obstacle experiment and preserve the paired comparison report at a new path:

```powershell
python src/python/shadowplayer_worker/mock_app.py --record-obstacle-demonstration .\obstacle-demonstration.jsonl --seed 1601
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\obstacle-demonstration.jsonl
python src/python/shadowplayer_worker/imitation_learning.py --dataset .\obstacle-demonstration.jsonl --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --model-output .\obstacle-model.json --seed 1601 --epochs 120
python src/python/shadowplayer_worker/imitation_learning.py --compare-models .\grid-baseline.json .\obstacle-model.json --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output .\phase16-comparison.json
```

With seed 1601, the obstacle set contained 2,394 samples across 336 episodes, including 219 legal steps that moved temporarily farther from the goal. Training used 1,500 samples from four layouts and held out 375 and 519 samples from the two listed layouts. Across the same 56 free starts per layout, the old baseline reached 57/112 goals (50.9%) and the obstacle-aware model reached 100/112 (89.3%). The old baseline had 55 wall-collision failures; the new model had 12 cycle failures, all in `holdout-barrier-x2-gap-y0`. The report retains each failed start and its predicted trajectory. Results are synthetic and do not measure visual perception or real-game behavior.

With seed 31 and 400 training epochs, the local preview used 443 training records from four scenarios and held out 180 records from `holdout-northwest-6x6`. Held-out action accuracy was 73.9%. Model-only rollouts succeeded from all 35 non-goal starts (35 successes, 0 failures; mean 5.14 moves). These results describe only generated grid data and do not measure real-game behavior.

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
| `python src/python/shadowplayer_worker/imitation_learning.py --compare-models .\grid-baseline.json .\obstacle-model.json --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output .\phase16-comparison.json` | Local preview: runs both models from identical free starts in two held-out obstacle layouts and saves per-start outcomes plus failed trajectories. |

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

On 2026-12-11, the targeted mock application tests passed 14/14 and the imitation-learning tests passed 6/6. They cover legacy compatibility, grid and obstacle generation, legal detours, wall collision rejection, scenario holdouts, saved-model prediction, boundary and malformed-model errors, cross-layout comparison, retained failure paths, read-only model loading, and output-file protection. The full Python suite and .NET build were not run for this local preview.

## Project layout

```text
Source_Code/
├── src/
│   ├── python/shadowplayer_worker/
│   │   ├── worker.py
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
