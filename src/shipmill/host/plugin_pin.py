"""The release the plugin pins, as its plugin.json names it, and how a session's commands run that shipmill
(spec 031, D-43)"""

import importlib.metadata
import json
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import PLUGIN_VERSION
from shipmill.host.skills import skills_dir

PLUGIN_JSON = skills_dir().parent / ".claude-plugin" / "plugin.json"
"""The plugin's own plugin.json: beside skills/ in a checkout, in the package's folder in the wheel, which
force-includes it there"""


def plugin_version(path: Path = PLUGIN_JSON) -> str:
    """The version in plugin.json, X.Y.Z. A missing file, one that isn't JSON, or another version is refused,
    naming it"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ShipmillError(f"{path} is missing: the plugin's version names the shipmill it runs") from None
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"{path} is not JSON: {exc}") from None
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or PLUGIN_VERSION.fullmatch(version) is None:
        raise ShipmillError(f"{path}: version must be X.Y.Z, got {version!r}")
    return version


def shipmill_cli(tool: str | None = None, path: Path = PLUGIN_JSON) -> list[str]:
    """`uvx shipmill==<the plugin's version>`, the release the skills were written against, or `uvx --from
    <tool> shipmill` when a person passes --tool"""
    return ["uvx", f"shipmill=={plugin_version(path)}"] if tool is None else ["uvx", "--from", tool, "shipmill"]


def verdict_rules(tool: str | None = None) -> tuple[str, ...] | None:
    """S-159-1: the rules a verdict is judged by: this shipmill's version, and the command the gate runs
    `decide classify` and `window` as. None when either can't be named, and no verdict is kept or read"""
    try:
        return f"shipmill {importlib.metadata.version('shipmill')}", " ".join(shipmill_cli(tool))
    except importlib.metadata.PackageNotFoundError, ShipmillError, OSError, ValueError:
        return None


def running_cli() -> str:
    """This shipmill as a hint names it: `uvx shipmill==<its version>`"""
    return f"uvx shipmill=={importlib.metadata.version('shipmill')}"
