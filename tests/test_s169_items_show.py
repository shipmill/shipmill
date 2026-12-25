"""Spec 169, slice 6: what `items show` reads around its graph, without the gate"""

import json
import plistlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill import cli
from shipmill.commands import MOVED, items_show
from shipmill.commands.items_show import ReadSettings
from shipmill.domain.errors import ShipmillError
from shipmill.domain.reference import ItemRef
from shipmill.forge.repo_gh import RepoGh
from shipmill.launchd import label
from shipmill.ops.item_answer import Limits
from shipmill.policy import Invalid
from shipmill.policy.triage_settings import TriageSettings
from shipmill.store.gates import app_login

from .test_s158_item_cache import Forge
from .test_s158_items_show import ISSUE, run
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)

REPO = "acme/widget"
ROOT = Path(__file__).resolve().parents[1]
APP_ID = 7


def named(app_id: int, key: Path) -> str:
    return f"{app_id} {key.name}"


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """A host with the App's default key and no gate job"""
    key = tmp_path / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    key.parent.mkdir(parents=True)
    key.write_text("not a real key\n", encoding="utf-8")
    return tmp_path


def job(home: Path, written: bytes) -> None:
    path = home / "Library" / "LaunchAgents" / f"{label(REPO)}.plist"
    path.parent.mkdir(parents=True)
    path.write_bytes(written)


def test_the_app_login_is_asked_with_the_default_key_and_needs_an_app_and_its_key(home: Path) -> None:
    assert app_login(REPO, APP_ID, home, "darwin", named) == "7 app-7.pem"
    assert app_login(REPO, None, home, "darwin", named) is None
    assert app_login(REPO, 8, home, "darwin", named) is None  # its key isn't on this host


def test_the_app_login_is_asked_with_the_gate_jobs_key_on_a_mac_alone(home: Path) -> None:
    key = home / "job.pem"
    key.write_text("not a real key\n", encoding="utf-8")
    job(home, plistlib.dumps({"ProgramArguments": ["shipmill", "gate", REPO, "--app-key", str(key)]}))
    assert app_login(REPO, APP_ID, home, "darwin", named) == "7 job.pem"
    assert app_login(REPO, APP_ID, home, "linux", named) == "7 app-7.pem"


@pytest.mark.parametrize("written", [b"no plist", b"<plist><dict>", plistlib.dumps(["a list"])])
def test_a_gate_job_that_cant_be_read_gives_no_login(home: Path, written: bytes) -> None:
    """S-044-4: the gate check reports the job it can't read; which key it passes is unknown"""
    job(home, written)
    assert app_login(REPO, APP_ID, home, "darwin", named) is None


def test_the_app_login_and_the_gate_record_load_no_gate(home: Path) -> None:
    """S-169-1: `items show` learns both without the gate, which `status` imports"""
    code = f"""
import sys
from pathlib import Path
from shipmill.store.gate_records import gate_record
from shipmill.store.gates import app_login
home = Path({str(home)!r})
assert app_login({REPO!r}, {APP_ID}, home, "darwin", lambda app_id, key: key.name) == "app-7.pem"
gate_record(home, {REPO!r}, True)
print(*(m for m in ("shipmill.gate", "shipmill.walk", "shipmill.status", "shipmill.cli") if m in sys.modules))
"""
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert (found.returncode, found.stdout.split()) == (0, []), found.stderr


# -- the command: S-169-16

CONFIG = (
    'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\nwip = 2\nquestions = 5\nparked_days = 3\nretry_hours = 6\n'
)
OLD_KEYS = "notify = true\nremind_hours = 24\n"


def written(top: Path, text: str) -> Path:
    path = top / ".github" / "shipmill.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return top


def test_s169_16_items_show_runs_from_commands_with_the_graph_beside_ok_and_command(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    """S-169-16: the JSON is the graph's five keys after `ok` and `command`; the text is the graph's"""
    assert MOVED[("items", "show")] == "items_show"
    assert run(checkout, forge, str(ISSUE), "--json") == 0
    printed = json.loads(capsys.readouterr().out)
    assert list(printed) == ["ok", "command", "root", "as_of", "nodes", "edges", "detail"]
    assert printed["ok"] is True and printed["command"] == "items show"
    assert run(checkout, forge, str(ISSUE), "--text") == 0
    said = capsys.readouterr().out
    assert said.startswith(f"{REPO}#{ISSUE} ") and "command:" not in said


def test_s169_16_the_help_says_when_the_hold_is_read_live(capsys: pytest.CaptureFixture[str]) -> None:
    """S-169-16 (S-7): the kept listing's hold answers; it is read live before a write and with `--fresh`"""
    with pytest.raises(SystemExit) as ended:
        items_show.run(["--help"])
    said = " ".join(capsys.readouterr().out.split())
    assert ended.value.code == 0
    assert "its hold the kept listing's" in said and "a write that depends on a hold reads it live itself" in said
    page = " ".join((ROOT / "docs" / "gate-walk.md").read_text(encoding="utf-8").split())
    assert "the hold is read live only with `--fresh` and before a write" in page


def test_s169_16_the_old_command_is_gone_from_the_old_parser() -> None:
    with pytest.raises(SystemExit):
        cli._parser().parse_args(["items", "show", "1"])
    assert not (ROOT / "src" / "shipmill" / "items_show.py").exists()
    assert not (ROOT / "src" / "shipmill" / "item_graph.py").exists()


def test_the_settings_are_read_strictly_and_a_retired_key_is_refused(tmp_path: Path) -> None:
    """Spec 169 section 4: `policy.load` alone; a checkout with no config has the defaults"""
    assert ReadSettings.read(tmp_path) == ReadSettings()
    found = ReadSettings.read(written(tmp_path, CONFIG))
    assert (found.limits, found.triage.parked_days, found.retry_hours) == (Limits(2, 5), 3, 6)
    with pytest.raises(Invalid, match="unknown keys"):
        ReadSettings.read(written(tmp_path, CONFIG + OLD_KEYS))


def test_the_writes_that_read_the_graph_keep_the_old_reader(tmp_path: Path) -> None:
    """`claim N --build` and `progress N --holds` answer over a retired key until 4.2 moves them, and
    read the same settings as `items show` where both take the config"""
    for config in (CONFIG, CONFIG + '\n[autonomy]\nland = "act"\n\n[product]\nhome = "acme/home"\n'):
        assert cli._read_settings(written(tmp_path, config)) == ReadSettings.read(tmp_path)
    kept = ReadSettings.read(written(tmp_path, CONFIG))
    assert cli._read_settings(written(tmp_path, CONFIG + OLD_KEYS)) == kept
    (tmp_path / ".github" / "shipmill.toml").unlink()
    assert cli._read_settings(tmp_path) == ReadSettings()


def test_a_home_repo_routes_its_own_upstream_reports() -> None:
    """#1487: the component's home, or the repo itself in the home repo"""
    assert TriageSettings(home="acme/home").home_of(REPO) == "acme/home"
    assert TriageSettings(coordinates=True).home_of(REPO) == REPO
    assert TriageSettings().home_of(REPO) is None


def test_a_checkout_that_cant_be_read_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ShipmillError, match="is not a folder"):
        items_show.checkout_top(tmp_path / "none")
    with pytest.raises(ShipmillError, match="git can't read"):
        items_show.checkout_top(tmp_path)


def test_an_old_reads_own_exit_is_a_refusal() -> None:
    """The triage read and intake say a failed read on stderr and exit; the command still answers"""
    with (
        pytest.raises(ShipmillError, match=r"acme/widget#4 can't be read"),
        items_show.old_failures(ItemRef(REPO, ISSUE)),
    ):
        raise SystemExit(2)


@pytest.mark.parametrize(
    ("code", "out", "why"),
    [
        (0, "amy\n", None),
        (1, "", "failed: HTTP 401"),
        (0, "shipmill-app[bot]\n", "not a GitHub login"),
        (0, "\n", "not a GitHub login"),
    ],
)
def test_the_hosts_login_is_a_persons(tmp_path: Path, code: int, out: str, why: str | None) -> None:
    def gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        assert cmd == ["gh", "api", "user", "-q", ".login"]
        return subprocess.CompletedProcess(cmd, code, out, "HTTP 401" if code else "")

    if why is None:
        assert RepoGh(tmp_path, gh).login() == "amy"
    else:
        with pytest.raises(ShipmillError, match=re.escape(why)):
            RepoGh(tmp_path, gh).login()


# -- S-169-17


def test_s169_17_the_architecture_page_states_what_4_0_and_the_first_reads_took() -> None:
    """S-169-17: section 5 holds the measured pull requests and lines, and each later phase revised"""
    page = (ROOT / "docs" / "v2-architecture.md").read_text(encoding="utf-8")
    size = page.split("## 5. Estimate and risks", 1)[1].split("### Risks", 1)[0]
    measured, revised = size.split("| Phase | Pull requests, revised |", 1)
    for row in ("| 4.0 core | 11 | 21,026 | 15,035 |", "#3408 | 1 | 2,474 | 1,688 |", "#3411 | 1 | 3,662 | 3,345 |"):
        assert row in measured, row
    for phase in ("4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "Total"):
        assert f"\n| {phase}" in revised, phase
