"""#3132: `items show`'s verdict key names this shipmill through shipmill.plugin_pin, and its
entry point's `verdict_inputs` never imports the watch script, shipmill.state.watch"""

import json
import subprocess
import sys
from pathlib import Path

from shipmill import plugin_pin
from shipmill.state import watch

from .test_s158_item_cache import LOCAL, REPO

# Run in a fresh interpreter, since another test may have imported the watch already: the inputs
# items show builds a pull request's key from, for a repo other than the checkout's
VERDICT_INPUTS = """
import datetime as dt, json, sys
from pathlib import Path

from shipmill.commands.items_show import verdict_inputs
from shipmill.item_cache import Cache

top, folder, repo, mounts = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
cache = Cache(folder, object(), lambda: dt.datetime(2026, 12, 20, 9, tzinfo=dt.UTC), listed_mounts=mounts)
inputs = verdict_inputs(top, cache, None, False, lambda *a: {}, source=lambda: False)
cache.close()
print(json.dumps({
    "rules": list(inputs.rules), "stored": inputs.store is cache, "watch": "shipmill.state.watch" in sys.modules
}))
"""


def test_verdict_inputs_name_this_shipmill_without_the_watch(tmp_path: Path) -> None:
    args = [str(tmp_path), str(tmp_path / "shipmill"), REPO, LOCAL]
    found = subprocess.run([sys.executable, "-c", VERDICT_INPUTS, *args], capture_output=True, text=True, check=False)
    assert found.returncode == 0, found.stderr
    read = json.loads(found.stdout)
    assert read["watch"] is False
    version = plugin_pin.plugin_version()
    assert read["rules"][1] == f"uvx shipmill=={version}"  # the name pr_gate.py keys its verdict with
    assert read["rules"][0].startswith("shipmill ")
    assert read["stored"] is True


def test_the_watch_reexports_the_moved_names() -> None:
    """The watch's callers (the state readers, the scripts) keep its names, the same objects"""
    moved = ("PLUGIN_JSON", "PLUGIN_VERSION", "plugin_version", "shipmill_cli", "package_command", "gh_call_module")
    for name in moved:
        assert getattr(watch, name) is getattr(plugin_pin, name)


def test_package_command_still_boots_from_the_source_root() -> None:
    """The child's sys.path entry is still the folder holding the package, now one level up"""
    command = plugin_pin.package_command("shipmill.version")
    assert (Path(command[-1]) / "shipmill" / "plugin_pin.py").is_file()
