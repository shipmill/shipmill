"""The outputs of a workflow's step, `$GITHUB_OUTPUT`"""

from collections.abc import Mapping
from pathlib import Path


def append(path: Path | None, values: Mapping[str, str]) -> None:
    """Append key=value lines; newlines are flattened so a value (which may quote an issue title) can't set
    another output. Nothing without a path"""
    if path is None:
        return
    with path.open("a", encoding="utf-8") as out:
        out.writelines(f"{k}={' '.join(v.splitlines())}\n" for k, v in values.items())


def append_summary(path: Path | None, report: str) -> None:
    """Append a report to a step's summary, `$GITHUB_STEP_SUMMARY`. Nothing without a path"""
    if path is None:
        return
    with path.open("a", encoding="utf-8") as out:
        out.write(f"{report}\n")
