"""How this shipmill names itself and runs its moved scripts (#3132): the plugin's pin, the CLI a
skill script runs, a moved script's child command, and gh_call.py's logic.

Moved out of the watch (#3132), so a reader that
needs one of them, as `items show`'s verdict key (spec 159), runs without importing the watch.
"""

import sys
from pathlib import Path
from types import ModuleType

from shipmill import gh_call as gh_call_bridge
from shipmill.config import Refused
from shipmill.domain.errors import ShipmillError
from shipmill.store import plugin_pin
from shipmill.store.plugin_pin import PLUGIN_JSON


def package_command(module: str) -> tuple[str, ...]:
    """A moved script's module (S-148-9) run in a child that imports the package this one is in,
    so no module under src/shipmill names or runs a script"""
    boot = (
        "import runpy, sys; sys.path.append(sys.argv.pop(1)); "
        f"runpy.run_module({module!r}, run_name='__main__', alter_sys=True)"
    )
    return (sys.executable, "-P", "-c", boot, str(Path(__file__).resolve().parents[1]))


def plugin_version(path: Path = PLUGIN_JSON) -> str:
    """store.plugin_pin's reading of the release the plugin pins (spec 031, D-43), its refusal ending the
    script that reads it, as the skill scripts' refusals do"""
    try:
        return plugin_pin.plugin_version(path)
    except ShipmillError as exc:
        raise Refused(f"error: {exc}") from None


def shipmill_cli(tool: str | None = None, path: Path = PLUGIN_JSON) -> list[str]:
    """store.plugin_pin's command, how a skill script runs the CLI (spec 031), refused as plugin_version is"""
    try:
        return plugin_pin.shipmill_cli(tool, path)
    except ShipmillError as exc:
        raise Refused(f"error: {exc}") from None


def gh_call_module() -> ModuleType:
    """gh_call.py's logic: the module registered as shipmill_gh_call, which is the package's
    shipmill.scripts.gh_call (S-148-4), loading no file"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    return gh_call_bridge.module()
