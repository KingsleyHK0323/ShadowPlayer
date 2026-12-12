"""ShadowPlayer Python worker.

A small, dependency-free worker hosted by Python that exposes machine-learning
and model-related components through a one-shot local protocol.
It also supports game-adapter interactions via the game_adapter module.

Usage:
    python worker.py --health

Output:
    A JSON object printed to stdout with protocol_version, worker_identity, and
    availability_status. Availability means only that the worker process answered;
    it does not mean game control, AI models, or training are available.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROTOCOL_VERSION = "1.0.0"
WORKER_IDENTITY = "shadowplayer-worker-python"


def build_health_response() -> dict:
    """Build the health-check response."""
    return {
        "protocol_version": PROTOCOL_VERSION,
        "worker_identity": WORKER_IDENTITY,
        "availability_status": "available",
    }


def _run_game_adapter_command(args) -> int:
    """Run a game-adapter command and print a JSON result."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        page.goto("about:blank")
        from shadowplayer_worker.game_adapter import WebGameAdapter  # lazy import

        adapter = WebGameAdapter(browser, context, page)

        if args.capture is not None:
            result = adapter.capture_screen(Path(args.capture))
        elif args.register is not None:
            result = adapter.register_input(args.register)
        elif args.save_progress is not None:
            progress_file, progress_data = args.save_progress
            result = adapter.save_progress(Path(progress_file), progress_data)
        elif args.get_game_state:
            result = adapter.get_game_state()
        else:
            return 2
        print(json.dumps(result, separators=(",", ":")))
        return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for the worker."""
    parser = argparse.ArgumentParser(
        prog="worker.py",
        description="ShadowPlayer Python worker health check and game adapter interaction.",
    )
    parser.add_argument(
        "--visual-play",
        action="store_true",
        help="Open the local catch game for manual play and visual control.",
    )
    parser.add_argument(
        "--health",
        action="store_true",
        help="Emit a JSON health response and exit.",
    )
    parser.add_argument(
        "--capture",
        nargs="?",
        metavar="OUTPUT_PATH",
        help="Capture screen and save to OUTPUT_PATH (game adapter).",
    )
    parser.add_argument(
        "--register",
        nargs="?",
        metavar="INPUT_EVENT",
        help="Register an input event (e.g., 'key_down', 'move_up').",
    )
    parser.add_argument(
        "--save-progress",
        nargs=2,
        metavar=("PROGRESS_FILE", "PROGRESS_DATA"),
        help="Save progress data to PROGRESS_FILE.",
    )
    parser.add_argument(
        "--get-game-state",
        action="store_true",
        help="Get current game state via game adapter.",
    )
    args = parser.parse_args(argv)

    if args.visual_play:
        if len(sys.argv[1:] if argv is None else argv) != 1:
            parser.error("--visual-play must be used on its own")
        try:
            if __package__:
                from .visual_play import main as play
            else:
                from visual_play import main as play
            return play() or 0
        except ImportError as exc:
            print(f"Visual play requires Tk and Pillow: {exc}", file=sys.stderr)
            return 1

    if args.health:
        response = build_health_response()
        print(json.dumps(response, separators=(",", ":")))
        return 0

    if args.capture is not None or args.register is not None or args.save_progress is not None or args.get_game_state:
        return _run_game_adapter_command(args)

    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
# Signature: OpenCode
# Visual play entry point: OpenAI-Codex
