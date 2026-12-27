"""The edit that points a file at a new version: one line, found exactly once"""

import re

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.version import Version

PYPROJECT = "pyproject.toml"
LOCK = "uv.lock"


def replace_once(text: str, pattern: re.Pattern[str], new: str, where: str) -> str:
    """text with pattern's one match replaced by new, taken as it is; refused on none or several"""
    hits = len(pattern.findall(text))
    if hits != 1:
        raise ShipmillError(f"{where}: {pattern.pattern!r} matches {hits} times, want exactly 1")
    return pattern.sub(lambda _: new, text)


def in_pyproject(text: str, current: Version, version: Version) -> str:
    pattern = re.compile(rf'^version = "{re.escape(str(current))}"$', re.MULTILINE)
    return replace_once(text, pattern, f'version = "{version}"', PYPROJECT)


def in_lock(text: str, name: str, version: Version) -> str:
    """uv.lock with the version of the project's own entry"""
    pattern = re.compile(rf'(?<=name = "{re.escape(name)}"\nversion = ")[^"]+(?=")')
    return replace_once(text, pattern, str(version), LOCK)
