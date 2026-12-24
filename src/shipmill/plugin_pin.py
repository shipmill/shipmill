"""How this shipmill names itself and runs its moved scripts (#3132): the plugin's pin, the CLI a
skill script runs, a moved script's child command, the command a writing gh call starts with, and gh_call.py's logic.

Moved out of the watch script (`shipmill.state.watch`), which re-exports them, so a reader that
needs one of them, as `items show`'s verdict key (spec 159), runs without importing the watch.
"""

import json
import re
import sys
from pathlib import Path
from types import ModuleType

from shipmill import gh_call as gh_call_bridge
from shipmill.bundle import skills_dir
from shipmill.config import Refused, agents_table, toml_tables
from shipmill.policy.table import CONFIG_PATH

# The plugin's own plugin.json, three folders above scripts/: the repo's root in a checkout,
# the package's folder in the wheel, which force-includes it there (spec 031)
PLUGIN_JSON = skills_dir().parent / ".claude-plugin" / "plugin.json"
PLUGIN_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")  # X.Y.Z, matched whole (fullmatch)
# an app_id key anywhere in the config, bare or as agents.app_id: only [agents] has one
APP_ID_KEY = re.compile(r"^\s*(?:[\"']?agents[\"']?\s*\.\s*)?[\"']?app_id[\"']?\s*=", re.MULTILINE)
# a root key that opens [agents] as a dotted key or an inline table, which 3.10's reader skips
AGENTS_ROOT_KEY = re.compile(r"^\s*[\"']?agents[\"']?\s*[.=]", re.MULTILINE)


def package_command(module: str) -> tuple[str, ...]:
    """A moved script's module (S-148-9) run in a child that imports the package this one is in,
    as TRENDS_COMMAND runs trends, so no module under src/shipmill names or runs a script"""
    boot = (
        "import runpy, sys; sys.path.append(sys.argv.pop(1)); "
        f"runpy.run_module({module!r}, run_name='__main__', alter_sys=True)"
    )
    return (sys.executable, "-P", "-c", boot, str(Path(__file__).resolve().parents[1]))


def plugin_version(path: Path = PLUGIN_JSON) -> str:
    """The version in the plugin's plugin.json, X.Y.Z: the CLI release the plugin pins (spec
    031, D-43). A missing file, one that isn't JSON, or another version is refused, naming it"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Refused(f"error: {path} is missing: the plugin's version names the shipmill it runs") from None
    except json.JSONDecodeError as exc:
        raise Refused(f"error: {path} is not JSON: {exc}") from None
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or PLUGIN_VERSION.fullmatch(version) is None:
        raise Refused(f"error: {path}: version must be X.Y.Z, got {version!r}")
    return version


def shipmill_cli(tool: str | None = None, path: Path = PLUGIN_JSON) -> list[str]:
    """How a skill script runs the CLI: `uvx shipmill==<the plugin's version>` from PyPI, the
    release the skills were written against (spec 031); `uvx --from <tool> shipmill` when a
    person passes --tool"""
    if tool is not None:
        return ["uvx", "--from", tool, "shipmill"]
    return ["uvx", f"shipmill=={plugin_version(path)}"]


def gh_call_module() -> ModuleType:
    """gh_call.py's logic: the module registered as shipmill_gh_call, which is the package's
    shipmill.scripts.gh_call (S-148-4), loading no file"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    return gh_call_bridge.module()


def gh_writer(repo_dir: Path) -> list[str]:
    """The command a skill script's writing gh call starts with (spec 012, #290, spec 050):
    for a checkout whose config has an [agents] section, `shipmill gh` run as
    `uvx shipmill==<the plugin's version>`, as the skills run it (spec 031), whether or not
    it sets app_id: with app_id the write posts as the App, with `identity = "host"` as the
    host's login with the agent marker, and with neither `shipmill gh` exits 2 (D-54). Plain
    gh only for a checkout with no config or no [agents] section. A config this reader refuses
    raises Refused rather than reading as no [agents], and so does an app_id or agents key the
    reader didn't find in [agents] (Python 3.10's fallback skips a header it can't parse and a
    root dotted key). Reads keep plain gh. The config is the checkout's, found from a
    subfolder as `shipmill gh` finds it"""
    here = repo_dir.resolve()
    top = next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), here)
    path = top / CONFIG_PATH
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    table = agents_table(text, path) if text else None
    if table is None:
        if APP_ID_KEY.search(text) or AGENTS_ROOT_KEY.search(toml_tables(text).get("", "")):
            raise Refused(f"error: {path}: [agents] is set but not read as a plain [agents] table; fix the file")
        return ["gh"]
    if "app_id" not in table and APP_ID_KEY.search(text):
        raise Refused(f"error: {path}: app_id is set but not read from a plain [agents] table; fix the file")
    return [*shipmill_cli(), "--repo", str(top), "gh"]
