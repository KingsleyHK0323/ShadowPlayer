"""Compatibility command for export_data. OpenAI-Codex."""

from __future__ import annotations

import sys

if __name__ == "__main__" and not __package__:
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "shadowplayer_worker"

from .cli.export_data import main

if __name__ == "__main__":
    sys.exit(main())
