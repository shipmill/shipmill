"""#3115: `items show` reads [autonomy] land and [product] home through `policy.load` (spec 169), the one
reader of .github/shipmill.toml, and never imports the watch script, shipmill.state.watch"""

import json
import subprocess
import sys
from pathlib import Path

from shipmill import config
from shipmill.state import watch

from .conftest import at_origin_head
from .test_s158_item_cache import GIT_ENV, LOCAL, REPO

# Run in a fresh interpreter, since another test may have imported the watch already: the rules
# `items show` derives with, read from a checkout whose config sets land = "act" and a product
# home, under an open hold, which lowers land to propose; under --fresh, where the hold read is
# live (D-211)
RULES_OF = """
import datetime as dt, json, subprocess, sys
from pathlib import Path

from shipmill.commands.items_show import Host, ReadSettings, triage_rules
from shipmill.store.cache import Cache

top, folder, repo, mounts = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
asked = []


def held(cmd):
    asked.append(cmd)
    return subprocess.CompletedProcess(cmd, 0, '[{"number": 3}]', "")


cache = Cache(folder, object(), lambda: dt.datetime(2026, 12, 15, 9, tzinfo=dt.UTC), listed_mounts=mounts)
host = Host(lambda top: "maint", "", lambda app_id, key: "", top)
settings = ReadSettings.read(top)
rules = triage_rules(host, execute=held)(settings, top, repo, cache, True)
cache.close()
found = {"land": rules.land, "home": rules.setup.home, "asked": len(asked)}
print(json.dumps({**found, "watch": bool({"shipmill.state.watch", "shipmill.commands.state_watch"} & {*sys.modules})}))
"""


def test_items_show_reads_the_config_without_the_watch(tmp_path: Path) -> None:
    top = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(top)], check=True)
    subprocess.run(["git", "-C", str(top), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(top), "remote", "add", "origin", f"https://github.com/{REPO}.git"], check=True)
    (top / ".github").mkdir()
    (top / ".github" / "shipmill.toml").write_text(
        'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n'
        '\n[product]\nhome = "acme/home"\n',
        encoding="utf-8",
    )
    at_origin_head(top)
    args = [str(top), str(tmp_path / "shipmill"), REPO, LOCAL]
    found = subprocess.run([sys.executable, "-c", RULES_OF, *args], capture_output=True, text=True, check=False)
    assert found.returncode == 0, found.stderr
    assert json.loads(found.stdout) == {"land": "propose", "home": "acme/home", "asked": 1, "watch": False}


def test_the_watch_reexports_the_moved_reader() -> None:
    """The scripts that take the config's readers from the watch's old module get the same objects"""
    for name in ("Refused", "agents_table", "product_home", "product_repos", "toml_tables"):
        assert getattr(watch, name) is getattr(config, name)
    assert config.INCIDENT_LABEL == "incident"  # the registry's default, the value the watch held
