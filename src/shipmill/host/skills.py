"""Where the skills shipmill runs live: bundled in the wheel, or the checkout's in development"""

from pathlib import Path

from shipmill.domain.errors import ShipmillError


def skills_dir() -> Path:
    """The skills bundled in the wheel, or the checkout's skills folder in development"""
    package = Path(__file__).resolve().parents[1]
    for candidate in (package / "skills", package.parents[1] / "skills"):
        if (candidate / "github-ship-watch").is_dir():
            return candidate
    raise ShipmillError("this shipmill install has no skills folder; reinstall it")
