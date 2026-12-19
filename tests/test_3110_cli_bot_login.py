"""#3110 F-1 through the CLI: `shipmill link`, `unlink` and `wait`'s link read the App's bot login
with the environment, home, signer and REST API the command was given (D-208), never this
process's own, so a test reaches no network and a session reads the key its `shipmill gh` uses"""

import subprocess
from pathlib import Path

import pytest

from shipmill.cli import main

from .test_app import REPO, FakeSigner
from .test_app_token import MintApi
from .test_progress_wait import Chains, shipmill, wait_item
from .test_progress_wait import as_app as as_app  # noqa: F401  (the fixture)
from .test_progress_wait import host as host  # noqa: F401  (the fixture)
from .test_app_gh import Host

BOT_LOGIN = "demo-agent[bot]"  # FakeApi's GET /app slug


def test_3110_wait_passes_the_bot_login_read_with_its_own_environment(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    item, chains = wait_item(n5=(True, False), n7=(True, False)), Chains({"ok": True, "link": "linked"})
    assert shipmill(root, host, item, ["wait", "5", "--on", f"{REPO}#7", "--why", "x", "--json"], key, chains) == 0
    [call] = chains.calls
    assert call[call.index("--bot-login") + 1] == BOT_LOGIN
    capsys.readouterr()


@pytest.mark.parametrize("command", ["link", "unlink"])
def test_3110_link_passes_the_bot_login_read_with_its_own_environment(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str], command: str
) -> None:
    root, key = as_app
    ran: list[list[str]] = []

    def chains(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "done\n", "")

    argv = ["--repo", str(root), command, "#5", "--blocked-by", "#7"]
    environ = {**host.env(), "SHIPMILL_APP_KEY": str(key)}
    assert main(argv, api=MintApi(), signer=FakeSigner(), environ=environ, home=host.home, chains=chains) == 0
    [cmd] = ran
    assert cmd[cmd.index("--bot-login") + 1] == BOT_LOGIN
    capsys.readouterr()
