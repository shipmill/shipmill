"""What a release reads of the repository's own pyproject.toml, which PyPI serves the release by (D-50)"""

import tomllib

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.version_text import PYPROJECT


def project_name(text: str, where: str) -> str:
    """The [project] name of a pyproject.toml's text, read at where; refused when it has none or isn't TOML"""
    try:
        project = tomllib.loads(text).get("project")
    except tomllib.TOMLDecodeError as exc:
        raise ShipmillError(f"{PYPROJECT} in {where} is not TOML: {exc}") from None
    name = project.get("name") if isinstance(project, dict) else None
    if not isinstance(name, str) or not name:
        raise ShipmillError(f"{PYPROJECT} in {where} has no [project] name")
    return name
