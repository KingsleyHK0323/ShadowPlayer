"""Compatibility command for visual_play. OpenAI-Codex."""

from __future__ import annotations

import sys

if __name__ == "__main__" and not __package__:
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "shadowplayer_worker"

from .practice.visual_play import main

if __name__ == "__main__":
    main()
