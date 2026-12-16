# Source Code Architecture

This page maps the Python package layout, command entry points, test groups, and the adjacent .NET projects. It documents repository structure; it does not claim that the UI, Windows integrations, or external game support have been runtime-validated.

## Repository map

```text
Source_Code/
├── src/
│   ├── python/shadowplayer_worker/
│   │   ├── app/          # Desktop application pages and UI coordination
│   │   ├── cli/          # Worker, mock-data, model, export, and adapter commands
│   │   ├── devices/      # Input-device and window-geometry support
│   │   ├── learning/     # PlayStyle, temporal, comparison, review, and package data
│   │   ├── perception/   # Selected-frame, region, visual, and bar analysis
│   │   ├── practice/     # In-app practice session and its first-party child host
│   │   ├── privacy/      # Notices, secret redaction, and verified local storage
│   │   ├── providers/    # AI request handling and local-model interfaces
│   │   ├── teaching/     # User-confirmed teaching and review flows
│   │   └── workspace/    # Game-specific learning workspace and persistence
│   └── dotnet/
│       ├── ShadowPlayer.Host/       # Existing Python worker host location
│       └── ShadowPlayer.UiPreview/  # UI-only Windows preview source
├── packaging/windows/               # Windows installer source
└── tests/python/
    ├── app/ cli/ devices/ learning/ perception/
    ├── practice/ privacy/ providers/ teaching/ workspace/
    └── integration/
```

`shadowplayer_worker` has ten physical Python subpackages: `app`, `cli`, `devices`, `learning`, `perception`, `practice`, `privacy`, `providers`, `teaching`, and `workspace`. Internal imports use the full package path. For example:

```python
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.perception.scope_reading import prepare_masked_png
```

The package also retains seven top-level direct-command wrappers: `worker.py`, `scope_preview.py`, `visual_play.py`, `mock_app.py`, `imitation_learning.py`, `export_data.py`, and `game_adapter.py`. They forward to the corresponding package implementation for compatibility. New package-to-package imports should target the owning subpackage instead of these wrappers.

## Command entry points

The package CLI modules support `python -m` invocation from `Source_Code/src/python`. For example:

```powershell
python -m shadowplayer_worker.cli.worker --health
python -m shadowplayer_worker.cli.mock_app --help
python -m shadowplayer_worker.cli.imitation_learning --help
python -m shadowplayer_worker.cli.export_data --help
```

The seven existing top-level module names also remain invocable with `python -m shadowplayer_worker.<module>` from `Source_Code/src/python`: `worker`, `scope_preview`, `visual_play`, `mock_app`, `imitation_learning`, `export_data`, and `game_adapter`. For example, `python -m shadowplayer_worker.worker --health` remains supported. Direct file invocation of those wrappers is retained as well.

The app shell implementation is `shadowplayer_worker.app.scope_preview`. From `Source_Code/src/python`, launch that package module. From `Source_Code`, use the existing direct wrapper:

```powershell
# From Source_Code/src/python
python -m shadowplayer_worker.app.scope_preview

# From Source_Code
python src/python/shadowplayer_worker/scope_preview.py
```

The Practice target is an internal first-party child component of the Practice flow. It is not documented as an independently launched public command or as an external-game controller.

## .NET and packaging boundaries

The Host remains at `src/dotnet/ShadowPlayer.Host/`. The UI-only preview source is at `src/dotnet/ShadowPlayer.UiPreview/`, with `BUILD.md`, `ShadowPlayer.UIOnly.cs`, and `assets/shadowplayer-app-icon.ico`. Windows installer sources remain under `packaging/windows/`. These paths identify source ownership and do not imply that a package was built or installed.

## Test organization

Tests live under `tests/python/`, in the matching area directory for the package module they cover. The ten area directories mirror the Python subpackages; cross-area checks belong in `integration/`. The specifically assigned placements are:

- `app/test_scope_analysis.py`
- `cli/test_worker_health.py`
- `providers/test_historical_local_failures.py` and `providers/test_historical_local_wait.py`
- `integration/test_e2e_host_worker.py`
- `integration/test_teach_recording_roundtrip.py`
- `integration/test_visual_frame_search_integration.py`

The repository-level suite command remains:

```powershell
python -m unittest discover -s tests/python -v
```

Run it from `Source_Code/`. A focused suite can be selected by its grouped module path, for example `python -m unittest tests.python.app.test_scope_preview -v`.
Full discovery also includes `integration/test_e2e_host_worker.py`, the .NET Host–Worker process integration.

## Source files

- [Project README](../README.md) describes user-facing features, limitations, and commands.
- [Change Log](../Change%20Log.md) records repository changes.

<!-- Updated by: OpenAI-Codex_layout_docs -->
