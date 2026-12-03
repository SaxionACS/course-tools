"""Incremental builds: `course build` renders only what changed since its last build.

After a successful render, the build keeps a state in the stage: a SHA-256 of
every staged file, the files in ``_site``, and the warnings that the Lua
filters gave for each page. The next build compares the newly staged files
with it:

- nothing changed: Quarto does not run;
- only pages changed: Quarto renders those pages, all in one run (it takes a
  few seconds to start);
- anything else changed (a style, a filter, an image, ``_quarto.yml``, the
  data of the widgets), a file was removed, an output is missing, or
  course-tools, Quarto or the output formats are not the same: Quarto renders
  everything.

Whatever else writes into ``_site`` must forget the state first: ``course
preview`` does, and so does a build before it runs Quarto, so that a render
that fails or is stopped is followed by a full one.

The warnings of pages that are not rendered again are repeated from the state:
otherwise a mistake on a page would be reported only once.

Standard library only: scripts/check.py imports this module.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

STATE = ".course-build-state.json"   # in the stage
VERSION = 4
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def forget(stage: Path) -> None:
    """Make the next build render every page: ``_site`` will no longer be what the state says."""
    (stage / STATE).unlink(missing_ok=True)


def fingerprints(stage: Path, files: list[str]) -> dict[str, dict[str, str]]:
    """A SHA-256 of each staged file (the stager's manifest): Quarto's output is not among them."""
    inputs = {}
    for rel in files:
        digest = hashlib.sha256()
        with (stage / rel).open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        inputs[rel] = {"sha256": digest.hexdigest()}
    return inputs


def read_state(stage: Path) -> dict | None:
    try:
        state = json.loads((stage / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) else None


def plan(stage: Path, state: dict | None, inputs: dict[str, dict[str, str]], pages: list[str],
         settings: dict) -> tuple[list[str] | None, str | None]:
    """The pages to render: those that changed, [] if nothing changed, or None and the reason to
    render everything. ``pages``: the pages of a full render; ``settings``: what must be the same
    as in the last build (course-tools and Quarto versions, PDFs or not)."""
    if state is None:
        return None, "there is no state from an earlier successful build"
    if state.get("version") != VERSION:
        return None, "the state of the earlier build has another version"
    if any(state.get(key) != value for key, value in settings.items()):
        return None, "course-tools, Quarto, or output formats changed"
    previous, outputs, warnings = state.get("inputs"), state.get("outputs"), state.get("warnings")
    if not (isinstance(previous, dict) and isinstance(outputs, list) and outputs and isinstance(warnings, dict)
            and all(isinstance(lines, list) and all(isinstance(line, str) for line in lines)
                    for lines in warnings.values())):
        return None, "the state of the earlier build is incomplete"

    site = stage / "_site"
    for rel in outputs:
        if not isinstance(rel, str):
            return None, "the state of the earlier build is invalid"
        path = Path(rel)
        if path.is_absolute() or ".." in path.parts or not (site / path).is_file():
            return None, "a previously rendered output is missing"

    if set(previous) - set(inputs):
        return None, "a staged input was removed"
    changed = sorted(rel for rel, fingerprint in inputs.items() if previous.get(rel) != fingerprint)
    if not changed:
        return [], None
    # Not "every .qmd file": one that is not a page (in assets/, say) may be included by pages.
    if any(rel not in pages for rel in changed):
        return None, "a file other than a page changed"
    return changed, None


def write_state(stage: Path, inputs: dict[str, dict[str, str]], settings: dict,
                warnings: dict[str, list[str]]) -> None:
    site = stage / "_site"
    state = {
        **settings,
        "version": VERSION,
        "inputs": inputs,
        "outputs": sorted(path.relative_to(site).as_posix() for path in site.rglob("*") if path.is_file()),
        "warnings": warnings,
    }
    path = stage / STATE
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def page_of_warning(line: str, stage: Path, pages) -> str | None:
    """The page that a warning of the Lua filters is about. They name the page's source
    (``warning: lessons/week_01/lesson1.md: ...``) or its staged file (an absolute path)."""
    if not line.startswith("warning: "):
        return None
    for rel in pages:
        for name in (rel[:-len(".qmd")] + ".md", str(stage / rel)):
            if line.startswith(f"warning: {name}: "):
                return rel
    return None


def run_quarto(cmd: list[str], env: dict) -> tuple[int, list[str]]:
    """Run Quarto and show its messages as they come. Returns its exit code and the lines of
    its error output, where the Lua filters write their warnings (without colours)."""
    print("Running:", " ".join(cmd), flush=True)
    sys.stderr.flush()
    proc = subprocess.Popen(cmd, env=env, stderr=subprocess.PIPE)
    err = getattr(sys.stderr, "buffer", None)
    data = bytearray()
    try:
        while chunk := os.read(proc.stderr.fileno(), 65536):
            if err is not None:
                err.write(chunk)
                err.flush()
            else:
                sys.stderr.write(chunk.decode("utf-8", errors="replace"))
            data += chunk
    finally:
        proc.stderr.close()
        code = proc.wait()
    return code, [ANSI.sub("", line) for line in data.decode("utf-8", errors="replace").splitlines()]
