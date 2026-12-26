"""Remove current-directory and user Python paths before loading bundled modules."""

from pathlib import Path
import sys


raw_root = getattr(sys, "_MEIPASS", None)
if not isinstance(raw_root, str) or not raw_root:
    raise RuntimeError("The frozen application bundle path is unavailable.")
try:
    bundle_root = Path(raw_root).resolve(strict=True)
except (OSError, RuntimeError, ValueError):
    raise RuntimeError("The frozen application bundle path is unavailable.") from None

trusted_paths = []
for raw_path in tuple(sys.path):
    if not isinstance(raw_path, str) or not raw_path:
        continue
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        continue
    try:
        resolved = candidate.resolve(strict=False)
        resolved.relative_to(bundle_root)
    except (OSError, RuntimeError, ValueError):
        continue
    value = str(resolved)
    if value not in trusted_paths:
        trusted_paths.append(value)

root_value = str(bundle_root)
if root_value not in trusted_paths:
    trusted_paths.insert(0, root_value)
sys.path[:] = trusted_paths


# OpenAI-Codex_linux_packaging
