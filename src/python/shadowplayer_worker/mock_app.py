"""ShadowPlayer mock/test application for general functional verification.

Simulates screen capture, input registration, and training progress saving
without targeting any specific game. Used to verify ShadowPlayer's general
functionality before game adapter integration.

Usage:
    python mock_app.py --capture <output_path>
    python mock_app.py --register <input_event>
    python mock_app.py --save-progress <progress_file> <progress_data>

Output:
    A JSON object printed to stdout for each command.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROTOCOL_VERSION = "1.0.0"
APP_IDENTITY = "shadowplayer-mock-app"


def capture_screen(output_path: Path) -> dict:
    """Simulate screen capture by writing a placeholder frame to output_path.

    No real screen capture or game interaction is performed; this is a
    general-purpose functional verification stub.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame = {
        "captured_at": time.time(),
        "frame_id": str(output_path),
        "width": 1920,
        "height": 1080,
        "format": "mock-rgba",
    }
    output_path.write_text(json.dumps(frame, separators=(",", ":")))
    return {
        "captured": True,
        "output": str(output_path),
        "frame": frame,
    }


def register_input(input_event: str) -> dict:
    """Simulate registering an input event.

    No real device or game input is intercepted; this is a general-purpose
    functional verification stub.
    """
    return {
        "registered": True,
        "input_event": input_event,
        "at": time.time(),
    }


def save_progress(progress_file: Path, progress_data: str) -> dict:
    """Simulate saving training progress to progress_file.

    No real training state is persisted; this is a general-purpose functional
    verification stub.
    """
    progress_file.parent.mkdir(parents=True, exist_ok=True)
    progress_file.write_text(progress_data)
    return {
        "saved": True,
        "to": str(progress_file),
        "bytes": len(progress_data.encode("utf-8")),
    }


def main(argv: list[str] | None = None) -> int:
    """Entry point for the mock/test application."""
    parser = argparse.ArgumentParser(
        prog="mock_app.py",
        description="ShadowPlayer mock/test app for general functional verification.",
    )
    parser.add_argument(
        "--capture",
        nargs="?",
        metavar="OUTPUT_PATH",
        help="Simulate screen capture and write a placeholder frame to OUTPUT_PATH.",
    )
    parser.add_argument(
        "--register",
        nargs="?",
        metavar="INPUT_EVENT",
        help="Simulate registering an INPUT_EVENT.",
    )
    parser.add_argument(
        "--save-progress",
        nargs=2,
        metavar=("PROGRESS_FILE", "PROGRESS_DATA"),
        help="Simulate saving PROGRESS_DATA to PROGRESS_FILE.",
    )
    args = parser.parse_args(argv)

    if args.capture is not None:
        result = capture_screen(Path(args.capture))
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if args.register is not None:
        result = register_input(args.register)
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if args.save_progress is not None:
        progress_file, progress_data = args.save_progress
        result = save_progress(Path(progress_file), progress_data)
        print(json.dumps(result, separators=(",", ":")))
        return 0

    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

# Signature: OpenCode

# Signature: OpenCode
