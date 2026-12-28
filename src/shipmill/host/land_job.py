"""The local land job (spec 121) as this install writes it, from the `land.yml` it ships, and doctor's check of
a checkout's copy"""

import importlib.metadata
from pathlib import Path

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.land_job import LOCAL_LAND, generated, judged


def packaged() -> Path:
    """The `land.yml` the wheel ships as shipmill/workflows/land.yml, or the checkout's
    .github/workflows/land.yml in development, as skills.skills_dir finds the skills"""
    here = Path(__file__).resolve().parents[1]
    for candidate in (here / "workflows" / "land.yml", here.parents[1] / ".github" / "workflows" / "land.yml"):
        if candidate.is_file():
            return candidate
    raise ShipmillError("this shipmill install has no workflows/land.yml; reinstall it")


def running_version() -> str:
    return importlib.metadata.version("shipmill")


def text() -> str:
    """The local land job the running shipmill writes"""
    return generated(packaged().read_bytes(), running_version())


def copy_check(root: Path) -> tuple[str, str]:
    """doctor's `landing` check of the checkout's copy (S-121-7, S-121-8)"""
    path = root / LOCAL_LAND
    found = path.read_text(encoding="utf-8") if path.is_file() else None
    return judged(found, packaged().read_bytes(), running_version(), cli_command())
