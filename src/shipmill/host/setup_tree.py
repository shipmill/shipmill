"""What `state setup` reads on this host and writes in a checkout: the config, the workflow files and the
contributor rules, the Claude settings file, the plugin's installs and the App keys"""

import json
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_settings import FILE
from shipmill.policy.table import CONFIG_PATH

RULES = ("CLAUDE.md", "AGENTS.md", "CONTRIBUTING.md", ".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md")
WORKFLOWS = Path(".github/workflows")
KEYS = Path(".config/shipmill")  # under the home folder: each App's key, app-<app_id>.pem (spec 004)


class SetupTree:
    """The checkout whose top folder is root, as its working tree has it"""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _text(self, path: Path) -> str | None:
        """A file's text, None without the file"""
        whole = self._root / path
        if not whole.is_file():
            return None
        try:
            return whole.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ShipmillError(f"{whole} is not UTF-8 text: {exc}") from None

    def config(self) -> str | None:
        return self._text(CONFIG_PATH)

    def workflow(self, name: str) -> str | None:
        return self._text(WORKFLOWS / name)

    def rules(self) -> dict[str, str]:
        """The contributor rules the repository has, by file"""
        return {name: text for name in RULES if (text := self._text(Path(name))) is not None}

    def settings(self) -> str | None:
        return self._text(FILE)

    def write_settings(self, text: str | None) -> None:
        path = self._root / FILE
        if text is None:
            path.unlink()
            return
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")


def app_keys(home: Path) -> dict[int, str]:
    """The Apps with a key on this host, each with where it is; a key is found by its name, never opened"""
    folder = home / KEYS
    names = sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []
    ids = {name: name.removeprefix("app-").removesuffix(".pem") for name in names}
    return {
        int(app_id): f"~/{(KEYS / name).as_posix()}"
        for name, app_id in ids.items()
        if name == f"app-{app_id}.pem" and app_id.isascii() and app_id.isdigit() and not app_id.startswith("0")
    }


def installs(environ: Mapping[str, str]) -> object:
    """`claude plugin list --json`'s answer; None when claude isn't on PATH"""
    claude = shutil.which("claude", path=environ.get("PATH", ""))
    if claude is None:
        return None
    said = subprocess.run(
        [claude, "plugin", "list", "--json"], capture_output=True, text=True, check=False, env=dict(environ)
    )
    if said.returncode != 0:
        raise ShipmillError(f"claude plugin list --json exited {said.returncode}: {said.stderr.strip()[:500]}")
    try:
        return json.loads(said.stdout)
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"claude plugin list --json printed no JSON: {exc}") from None
