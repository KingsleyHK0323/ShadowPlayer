"""ShadowPlayer data export module.

Packages all ShadowPlayer user data into a portable ZIP archive for
cross-device transfer, cloud upload, or backup. The archive preserves the
relative directory structure of the source data. Supports archive integrity
verification after export.

Usage:
    python export_data.py --export <output_zip_path> <source_data_directory>
    python export_data.py --verify <zip_archive_path>

Output:
    --export: prints a summary JSON object to stdout.
    --verify: prints a JSON object with "valid": true/false to stdout.
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path


def export_data(output_zip: Path, source_dir: Path) -> dict:
    """Export all files under source_dir into a ZIP archive at output_zip.

    Returns a summary dict with total_files and total_bytes.
    Verifies archive integrity after writing.
    """
    if not source_dir.exists():
        raise FileNotFoundError(f"Source data directory not found: {source_dir}")
    if not source_dir.is_dir():
        raise NotADirectoryError(f"Source path is not a directory: {source_dir}")

    output_zip.parent.mkdir(parents=True, exist_ok=True)

    total_files = 0
    total_bytes = 0

    with zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED) as archive:
        for file_path in sorted(source_dir.rglob("*")):
            if file_path.is_file():
                arcname = file_path.relative_to(source_dir)
                archive.write(file_path, arcname)
                total_files += 1
                total_bytes += file_path.stat().st_size

    if not verify_archive(output_zip):
        raise RuntimeError(f"Exported archive failed integrity check: {output_zip}")

    return {
        "exported_to": str(output_zip),
        "source_directory": str(source_dir),
        "total_files": total_files,
        "total_bytes": total_bytes,
        "verified": True,
    }


def verify_archive(zip_path: Path) -> bool:
    """Verify a ZIP archive's integrity by testing all members.

    Returns True if the archive is valid and all members can be read.
    """
    if not zip_path.exists():
        return False
    if not zipfile.is_zipfile(zip_path):
        return False
    try:
        with zipfile.ZipFile(zip_path, "r") as archive:
            bad_file = archive.testzip()
            if bad_file is not None:
                return False
            for info in archive.infolist():
                with archive.open(info) as _f:
                    pass
        return True
    except (zipfile.BadZipFile, OSError, RuntimeError):
        return False


def main(argv: list[str] | None = None) -> int:
    """Entry point for the export/verify command."""
    parser = argparse.ArgumentParser(
        prog="export_data.py",
        description="Export or verify ShadowPlayer user data archives.",
    )
    parser.add_argument(
        "--export",
        action="store_true",
        help="Create a ZIP archive of all user data and exit.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify a ZIP archive's integrity and exit.",
    )
    parser.add_argument(
        "output",
        nargs="?",
        help="Output ZIP archive path (for --export).",
    )
    parser.add_argument(
        "source",
        nargs="?",
        help="Source user data directory to export (for --export).",
    )
    parser.add_argument(
        "archive",
        nargs="?",
        help="ZIP archive path to verify (for --verify).",
    )
    args = parser.parse_args(argv)

    if args.export:
        if not args.output or not args.source:
            parser.print_help(sys.stderr)
            return 2
        try:
            summary = export_data(Path(args.output), Path(args.source))
            print(json.dumps(summary, separators=(",", ":")))
            return 0
        except (FileNotFoundError, NotADirectoryError, OSError, RuntimeError) as ex:
            print(json.dumps({"error": str(ex)}), file=sys.stderr)
            return 1

    if args.verify:
        archive_path = args.archive or args.output
        if not archive_path:
            parser.print_help(sys.stderr)
            return 2
        valid = verify_archive(Path(archive_path))
        print(json.dumps({"archive": str(archive_path), "valid": valid}, separators=(",", ":")))
        return 0

    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

# Signature: OpenCode
