"""#2789: `shipmill status --item` (text), `--summary`, and `queue` run triage_state.py once: the
issues come from the read watch_state.py makes anyway, which it writes to --triage-out"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.cli import main
from tests.test_status_item import Fake
from tests.test_status_picture import host, repo_with_release
from tests.test_status_summary import configured, run_summary
from tests.test_watch_item import BOT, SCRIPT, Host
from tests.triage_out import TRIAGE_OUT


def triage_runs(seen: list[list[str]]) -> list[list[str]]:
    return [c for c in seen if c[1].endswith("triage_state.py")]


def watch_runs(seen: list[list[str]]) -> list[list[str]]:
    return [c for c in seen if c[1].endswith("watch_state.py") and "--host" not in c]


def test_2789_status_item_runs_triage_state_once(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_with_release(tmp_path / "repo")
    fake = Fake()
    assert main(["--repo", str(root), "status", "--item", "4"], state=fake, login=host) == 0
    text = capsys.readouterr().out
    assert "#4" in text
    (watch,) = watch_runs(fake.seen)
    assert TRIAGE_OUT in watch  # watch_state.py's own read gives the issues
    # before: status's own triage_state.py run beside watch_state.py's; now the fake answers the
    # one watch_state.py makes, and status runs none of its own
    assert len(triage_runs(fake.seen)) == 1
    assert not Path(watch[watch.index(TRIAGE_OUT) + 1]).exists()  # the scratch file is gone after


def test_2789_the_json_form_reads_its_own_issues_before_watch_state(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """S-094-8: --json places the item through the open items it links, read before the watch"""
    root = repo_with_release(tmp_path / "repo")
    fake = Fake()
    assert main(["--repo", str(root), "status", "--item", "4", "--json"], state=fake, login=host) == 0
    capsys.readouterr()
    (watch,) = watch_runs(fake.seen)
    assert TRIAGE_OUT not in watch and len(triage_runs(fake.seen)) == 1


def test_2789_a_product_repo_keeps_its_own_read(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """watch_state.py's read there adds --home, which status.read_issues doesn't pass"""
    root = repo_with_release(tmp_path / "repo")
    (root / ".github").mkdir(exist_ok=True)
    (root / ".github" / "shipmill.toml").write_text('[product]\nhome = "acme/product"\n', encoding="utf-8")
    fake = Fake()
    main(["--repo", str(root), "status", "--item", "4"], state=fake, login=host)
    capsys.readouterr()
    assert all(TRIAGE_OUT not in c for c in watch_runs(fake.seen))
    assert any(c[1].endswith("triage_state.py") for c in fake.seen)


def test_2789_the_summary_runs_triage_state_once(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    _, _, fake = run_summary(root, capsys)
    (watch,) = [c for c in watch_runs(fake.seen) if "--open-items" in c]
    assert TRIAGE_OUT in watch and len(triage_runs(fake.seen)) == 1


@pytest.fixture(scope="module")
def watched(tmp_path_factory: pytest.TempPathFactory) -> Host:
    return Host(tmp_path_factory.mktemp("triage-out"))


@pytest.fixture(scope="module")
def limited(tmp_path_factory: pytest.TempPathFactory) -> Host:
    """The same repo with [agents] wip = 2, which status reads its issues with (S-130-15)"""
    host = Host(tmp_path_factory.mktemp("triage-out-wip"))
    config = host.work / ".github" / "shipmill.toml"
    config.write_text(config.read_text(encoding="utf-8").replace("app_id = 1\n", "app_id = 1\nwip = 2\n"), "utf-8")
    return host


@pytest.mark.parametrize("wip", [False, True])
@pytest.mark.parametrize("flags", [["--item", "12"], ["--open-items"]])
def test_2789_watch_state_writes_the_triage_read_status_would_make(
    watched: Host, limited: Host, tmp_path: Path, flags: list[str], wip: bool
) -> None:
    host = limited if wip else watched
    out = tmp_path / "triage.jsonl"
    proc, calls = host.watch(*flags, TRIAGE_OUT, str(out))
    assert proc.returncode in (0, 1), proc.stderr
    by_number = ["--open-by-number"] if "--open-items" in flags else []
    limit = ["--wip", "2"] if wip else []
    triage = SCRIPT.parents[2] / "github-issue-triage" / "scripts" / "triage_state.py"
    # status.read_issues' flags: [agents] parked_days, 7 by default, and wip
    cmd = [sys.executable, str(triage), "o/r", "--json", "--parked-days", "7", "--bot-login", BOT, *by_number, *limit]
    alone = subprocess.run(cmd, capture_output=True, text=True, env=host.env, cwd=host.work)
    assert alone.returncode in (0, 1), alone.stderr
    written = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert written and written == [json.loads(line) for line in alone.stdout.splitlines()]
    assert ("room" in written[-1]) is wip  # S-130-9: --wip's last line, which status's parse skips
    plain, without = host.watch(*flags)
    assert proc.stdout == plain.stdout  # the rows are the same with --triage-out
    assert len(calls) == len(without)  # and it reads nothing more


@pytest.mark.parametrize("flags", [[], ["--tier", "3"], ["--sweep"]])
def test_2789_triage_out_goes_with_item_or_open_items(flags: list[str], tmp_path: Path) -> None:
    cmd = [sys.executable, str(SCRIPT), "o/r", *flags, TRIAGE_OUT, str(tmp_path / "t")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    assert proc.returncode == 2 and "--triage-out goes with --item or --open-items" in proc.stderr
