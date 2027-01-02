"""Exercise the production static Pages packager without generating release data."""

# OpenAI-Codex_main_catalog

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

import pages_output
import verify_output


def verify_static_output(
    source: Path, site: Path, output: Path, source_sha: str, site_sha: str, require_preview: bool
) -> None:
    """Compare the actual files against a fresh plan, excluding release-only stages."""
    output, source, site = verify_output._validate_roots(output, source, site)
    planned_source, planned_site, plans, documents = pages_output.build_plan(
        site, source, verify_output._dummy_plan_path(output)
    )
    if (planned_source, planned_site) != (source_sha, site_sha):
        raise verify_output.VerificationError("checkout_changed_during_packaging")

    # The full release verifier expects additional API, metrics and SBOM outputs.
    # Require exactly the static inventory here. Never stub those extra files.
    files, directories = verify_output._scan_tree(output)
    paths = set(files)
    if (
        paths != {plan.destination for plan in plans}
        or paths.intersection(verify_output.REQUIRED_EXTRA_FILES)
        or set(directories) != verify_output._parent_directories(paths)
    ):
        raise verify_output.VerificationError("static_inventory_mismatch")
    for plan in plans:
        if verify_output._hash_regular(output / plan.destination, plan.size) != (plan.size, plan.sha256):
            raise verify_output.VerificationError("static_content_mismatch")
    metadata = verify_output._read_json_file(output, "data/deployment.json")
    if (
        not isinstance(metadata, dict)
        or metadata.get("sourceCommit") != source_sha
        or metadata.get("websiteCommit") != site_sha
        or metadata.get("documents") != list(documents)
    ):
        raise verify_output.VerificationError("static_provenance_mismatch")

    # Re-read the copied documents and their assets instead of trusting source markup.
    canonical = pages_output.public_page_paths(paths)
    verify_output._verify_preview_inventory(paths)
    preview = pages_output.preview_inventory(output, paths)
    if require_preview and not preview:
        raise verify_output.VerificationError("paired_preview_missing")
    if preview.intersection(canonical):
        raise verify_output.VerificationError("preview_in_canonical_inventory")

    locales = set(verify_output._locale_paths(paths, "assets/locales"))
    verify_output._validate_locale_files(output, paths, "assets/locales", require_status=True)
    verify_output._validate_locale_files(output, paths, "assets/policies", require_status=False)
    verify_output._validate_film_strings(output, paths)
    captions = verify_output._validate_captions(output, paths, locales)

    total = sum(info.st_size for info in files.values())
    print(f"- Static inventory and SHA-256 verified for {len(files)} files, {total} bytes.")
    print(f"- Canonical pages: {len(canonical)}. Source documents: {len(documents)}.")
    print(f"- Locales and policies: {len(locales)} languages. Film strings verified.")
    print(f"- Localized captions: {captions} tracks timed against {len(pages_output.FILM_CAPTION_IDS)} masters.")
    if not preview:
        print("- No preview bundle in this Website baseline.")
        return
    print("- Preview entries, noindex, CSP, local references and embedded PNG brand verified.")
    print(f"- Preview files: {len(preview)}. Preview bytes excluding the shared brand: "
          f"{sum(files[path].st_size for path in preview)}.")
    print("\n| Output including shared brand | Bytes |\n| --- | ---: |")
    for path in sorted(preview | {pages_output.PREVIEW_BRAND}):
        print(f"| {path} | {files[path].st_size} |")


def main() -> None:
    workspace = Path(os.environ["GITHUB_WORKSPACE"])
    source, site = workspace / "source", workspace / "site"
    source_sha, site_sha = pages_output._git_head(source), pages_output._git_head(site)
    print("### Static Pages package check only")
    print(f"- Source PR head: {source_sha}\n- Website commit: {site_sha}", flush=True)
    branch = pages_output._run_git(site, "symbolic-ref", "--short", "HEAD").decode("utf-8").strip()
    if source_sha != os.environ["SOURCE_SHA"] or branch != os.environ["SITE_BRANCH"]:
        raise verify_output.VerificationError("unexpected_checkout")
    if pages_output._run_git(site, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise verify_output.VerificationError("website_history_incomplete")
    paired = branch != "Website"
    if paired and site_sha != os.environ["PAIRED_SITE_SHA"]:
        raise verify_output.VerificationError("paired_website_commit_mismatch")

    # Keep the static files on the runner and treat both sibling checkouts as read-only inputs.
    with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"], prefix="pr-pages-") as temporary:
        output = Path(temporary) / "static"
        pages_output.build_output(site, source, output)
        verify_static_output(source, site, output, source_sha, site_sha, paired)


if __name__ == "__main__":
    try:
        main()
    except (pages_output.OutputError, verify_output.VerificationError) as error:
        # Omit untrusted paths and Git diagnostics from the action log.
        reason = str(error).partition(":")[0]
        if not re.fullmatch(r"[A-Za-z0-9 _.-]{1,110}", reason):
            reason = "static_package_invalid"
        sys.exit(f"Static package check failed: {reason}")
    except (OSError, UnicodeError, ValueError, KeyError):
        sys.exit("Static package check failed: invalid checkout, environment or output")
