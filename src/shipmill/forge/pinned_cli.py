"""The pinned CLI run as a child, `uvx shipmill==<version> ...`, and uv's answer when its index has no
such version yet (#597).

Lifted from `state/watch.py` (spec 169, slice 8), which imports each name back"""

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from shipmill.forge.repo_reads import Execute

# uv's resolution error for a pinned shipmill its index doesn't list: PyPI doesn't serve the
# release yet, or uv's cached index (kept up to 10 minutes) predates the upload (#597). Read
# with the stderr's whitespace collapsed, since uv wraps it; any other failure never matches
NO_VERSION = re.compile(
    r"No solution found when resolving tool dependencies: \S+ Because there is no version of"
    r" shipmill==(\d+\.\d+\.\d+) and you require shipmill==\1, we can conclude that your requirements"
    r" are unsatisfiable"
)
PINNED = re.compile(r"shipmill==(\d+\.\d+\.\d+)")  # the second word of the pinned uvx form, whole


def no_version(text: str) -> str | None:
    """The version uv's "no version of shipmill==<v>" resolution error names in text, else None"""
    found = NO_VERSION.search(" ".join(text.split()))
    return found.group(1) if found else None


def unserved(cmd: Sequence[str], proc: subprocess.CompletedProcess[str]) -> str | None:
    """The version when cmd runs the pinned CLI, `uvx shipmill==<v> ...` (never --tool's `uvx
    --from`), and failed on uv's "no version" error for that very version; None otherwise"""
    named = PINNED.fullmatch(cmd[1]) if proc.returncode != 0 and len(cmd) > 1 and cmd[0] == "uvx" else None
    if named is None or no_version(proc.stderr) != named.group(1):
        return None
    return named.group(1)


def pinned(cmd: list[str], execute: Execute) -> subprocess.CompletedProcess[str]:
    """The pinned CLI's result, run once more as `uvx --refresh-package shipmill ...` when uv
    found no such version, since its cached index may predate the upload (#597)"""
    proc = execute(cmd)
    if unserved(cmd, proc) is None:
        return proc
    return execute([cmd[0], "--refresh-package", "shipmill", *cmd[1:]])


def product_gh(version: str, top: Path) -> list[str]:
    """`uvx shipmill==<version> --repo <the checkout's top> gh` (spec 031), which reads a product's other
    repos with the read token once `--product <repo>` follows it"""
    return ["uvx", f"shipmill=={version}", "--repo", str(top), "gh"]
