"""How this shipmill names itself and runs its moved scripts (#3132): the plugin's pin, the CLI a
skill script runs, a moved script's child command, and gh_call.py's logic.

Moved out of the watch (#3132), so a reader that
needs one of them, as `items show`'s verdict key (spec 159), runs without importing the watch.
"""

import sys
from pathlib import Path
from types import ModuleType

from shipmill import gh_call as gh_call_bridge
from shipmill.store.plugin_pin import plugin_version as plugin_version
from shipmill.store.plugin_pin import shipmill_cli as shipmill_cli


def package_command(module: str) -> tuple[str, ...]:
    """A moved script's module (S-148-9) run in a child that imports the package this one is in,
    so no module under src/shipmill names or runs a script"""
    boot = (
        "import runpy, sys; sys.path.append(sys.argv.pop(1)); "
        f"runpy.run_module({module!r}, run_name='__main__', alter_sys=True)"
    )
    return (sys.executable, "-P", "-c", boot, str(Path(__file__).resolve().parents[1]))


def gh_call_module() -> ModuleType:
    """gh_call.py's logic: the module registered as shipmill_gh_call, which is the package's
    shipmill.scripts.gh_call (S-148-4), loading no file"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    return gh_call_bridge.module()
