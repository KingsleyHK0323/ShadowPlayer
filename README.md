<div align="center">

<h1>ShadowPlayer</h1>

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

As of 2026-12-11, the synthetic demonstration recording and verification commands described below are available in the published `Source_Code` branch. This branch update does not represent a packaged application release.

The demonstration command uses placeholder frame metadata and simulated input, not real screen capture or physical device input. The optional Playwright adapter opens a blank browser page and does not connect to a game. Model training and game compatibility have not been implemented or verified. Windows is the initial target.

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
      <p>The local prototype pairs placeholder frame metadata with fixed simulated input events in JSONL format.</p>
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

The targeted mock application tests passed 10/10 on 2026-12-11. They cover synthetic record creation, read-only validation of the exported schema, empty-file handling, line-specific JSON and UTF-8 errors, nonzero exit status, and protection of an existing output file. The full Python suite and .NET build were not run for this change.

## Project layout

```text
Source_Code/
├── src/
│   ├── python/shadowplayer_worker/
│   │   ├── worker.py
│   │   ├── mock_app.py
│   │   ├── export_data.py
│   │   └── game_adapter.py
│   └── dotnet/ShadowPlayer.Host/
│       ├── Program.cs
│       └── ShadowPlayer.Host.csproj
└── tests/python/
```

## Data handling

The mock demonstration file contains generated metadata and simulated events only. The export utility writes a local, unencrypted archive and performs an integrity check. It does not send data to a server or cloud storage.

## License

Source code is available under the [PolyForm Noncommercial License 1.0.0](LICENSE). The license restricts commercial use. ShadowPlayer is source-available software.

For project history, see the [Change Log](Change%20Log.md).

Copyright © 2026 Kingsley.

<!-- Updated by: OpenAI-Codex -->
