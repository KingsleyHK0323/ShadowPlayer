"""ShadowPlayer mock/test application for general functional verification.

Simulates screen capture, input registration, and training progress saving
without targeting any specific game. Used to verify ShadowPlayer's general
functionality before game adapter integration.

Usage:
    python mock_app.py --capture <output_path>
    python mock_app.py --register <input_event>
    python mock_app.py --save-progress <progress_file> <progress_data>
    python mock_app.py --record-demonstration <output_path>
    python mock_app.py --verify-demonstration <input_path>

Output:
    A JSON object printed to stdout for each command.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

PROTOCOL_VERSION = "1.0.0"
APP_IDENTITY = "shadowplayer-mock-app"
DEMONSTRATION_SCHEMA_VERSION = "1.0.0"
DEMONSTRATION_FRAME_FORMAT = "mock-rgba"


def create_placeholder_frame(frame_id: str) -> dict:
    """Return metadata for a simulated screen observation."""
    return {
        "captured_at": time.time(),
        "frame_id": frame_id,
        "width": 1920,
        "height": 1080,
        "format": DEMONSTRATION_FRAME_FORMAT,
    }


def capture_screen(output_path: Path) -> dict:
    """Simulate screen capture by writing a placeholder frame to output_path.

    No real screen capture or game interaction is performed; this is a
    general-purpose functional verification stub.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame = create_placeholder_frame(str(output_path))
    output_path.write_text(
        json.dumps(frame, separators=(",", ":")),
        encoding="utf-8",
    )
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


def record_demonstration(output_path: Path) -> dict:
    """Write paired simulated observations and input events as JSONL."""
    actions = ("move_right", "jump")
    records = []

    for index, input_event in enumerate(actions, start=1):
        observation = create_placeholder_frame(f"mock-frame-{index:04d}")
        registered_event = register_input(input_event)
        records.append(
            {
                "schema_version": DEMONSTRATION_SCHEMA_VERSION,
                "sample_id": f"mock-demonstration-{index:04d}",
                "source": APP_IDENTITY,
                "synthetic": True,
                "observation": observation,
                "action": {
                    "input_event": registered_event["input_event"],
                    "recorded_at": registered_event["at"],
                },
            }
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized_records = "".join(
        json.dumps(record, separators=(",", ":")) + "\n" for record in records
    )
    with output_path.open("x", encoding="utf-8") as output_file:
        output_file.write(serialized_records)

    return {
        "saved": True,
        "output": str(output_path),
        "sample_count": len(records),
        "source": APP_IDENTITY,
        "synthetic": True,
    }


def _is_finite_number(value: object) -> bool:
    """Return whether value is a finite JSON number, excluding booleans."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def validate_demonstration_record(record: object) -> str | None:
    """Return the first schema error for a demonstration record, if any."""
    if not isinstance(record, dict):
        return "Record must be a JSON object."
    if record.get("schema_version") != DEMONSTRATION_SCHEMA_VERSION:
        return f"schema_version must be {DEMONSTRATION_SCHEMA_VERSION!r}."
    sample_id = record.get("sample_id")
    if not isinstance(sample_id, str) or not sample_id.strip():
        return "sample_id must be a non-empty string."
    if record.get("source") != APP_IDENTITY:
        return f"source must be {APP_IDENTITY!r}."
    if record.get("synthetic") is not True:
        return "synthetic must be true."

    observation = record.get("observation")
    if not isinstance(observation, dict):
        return "observation must be a JSON object."
    if not _is_finite_number(observation.get("captured_at")):
        return "observation.captured_at must be a finite number."
    frame_id = observation.get("frame_id")
    if not isinstance(frame_id, str) or not frame_id.strip():
        return "observation.frame_id must be a non-empty string."
    for dimension in ("width", "height"):
        value = observation.get(dimension)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            return f"observation.{dimension} must be a positive integer."
    if observation.get("format") != DEMONSTRATION_FRAME_FORMAT:
        return f"observation.format must be {DEMONSTRATION_FRAME_FORMAT!r}."

    action = record.get("action")
    if not isinstance(action, dict):
        return "action must be a JSON object."
    input_event = action.get("input_event")
    if not isinstance(input_event, str) or not input_event.strip():
        return "action.input_event must be a non-empty string."
    if not _is_finite_number(action.get("recorded_at")):
        return "action.recorded_at must be a finite number."
    return None


def verify_demonstration(input_path: Path) -> dict:
    """Read and validate a JSONL demonstration file without modifying it."""
    errors = []
    sample_ids: dict[str, int] = {}
    sample_count = 0
    line_count = 0

    try:
        with input_path.open("rb") as input_file:
            for line_number, raw_line in enumerate(input_file, start=1):
                line_count = line_number
                try:
                    line = raw_line.decode("utf-8")
                except UnicodeDecodeError as error:
                    errors.append(
                        {
                            "line": line_number,
                            "error": f"Invalid UTF-8 near byte {error.start} on this line.",
                        }
                    )
                    continue

                if not line.strip():
                    errors.append(
                        {
                            "line": line_number,
                            "error": "Blank lines are not valid JSONL records.",
                        }
                    )
                    continue

                try:
                    record = json.loads(line)
                except json.JSONDecodeError as error:
                    errors.append(
                        {
                            "line": line_number,
                            "error": f"Invalid JSON at column {error.colno}: {error.msg}.",
                        }
                    )
                    continue
                except (RecursionError, ValueError) as error:
                    errors.append(
                        {
                            "line": line_number,
                            "error": f"Invalid JSON: {error}",
                        }
                    )
                    continue

                schema_error = validate_demonstration_record(record)
                if schema_error is not None:
                    errors.append({"line": line_number, "error": schema_error})
                    continue

                sample_id = record["sample_id"]
                if sample_id in sample_ids:
                    errors.append(
                        {
                            "line": line_number,
                            "error": f"sample_id duplicates line {sample_ids[sample_id]}.",
                        }
                    )
                    continue

                sample_ids[sample_id] = line_number
                sample_count += 1
    except OSError as error:
        errors.append({"line": None, "error": f"Unable to read file: {error}"})

    if line_count == 0 and not errors:
        errors.append({"line": 1, "error": "File contains no demonstration records."})

    return {
        "valid": not errors,
        "path": str(input_path),
        "sample_count": sample_count,
        "errors": errors,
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
    parser.add_argument(
        "--record-demonstration",
        metavar="OUTPUT_PATH",
        help="Save paired mock screen observations and input events as JSONL.",
    )
    parser.add_argument(
        "--verify-demonstration",
        metavar="INPUT_PATH",
        help="Read and validate a demonstration JSONL file.",
    )
    args = parser.parse_args(argv)

    if args.verify_demonstration is not None:
        result = verify_demonstration(Path(args.verify_demonstration))
        print(json.dumps(result, separators=(",", ":")))
        return 0 if result["valid"] else 1

    if args.record_demonstration is not None:
        try:
            result = record_demonstration(Path(args.record_demonstration))
        except FileExistsError:
            print(
                json.dumps(
                    {"error": "Output file already exists."},
                    separators=(",", ":"),
                ),
                file=sys.stderr,
            )
            return 1
        except OSError as error:
            print(
                json.dumps({"error": str(error)}, separators=(",", ":")),
                file=sys.stderr,
            )
            return 1
        print(json.dumps(result, separators=(",", ":")))
        return 0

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

# Signature: OpenAI-Codex
