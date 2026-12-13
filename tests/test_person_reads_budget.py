"""#2801 (D-124, S-114-3): a person's read command that reads as the App runs every gh read
through spec 114's budget at `report` priority, so it stops at the 20% reserve and leaves the
rest of the installation's budget to the gate's ticks, sessions and writes"""

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.github_budget import (
    REFUSED_EXIT,
    STALE,
    Bucket,
    Budget,
    Ledger,
    Priority,
    Record,
    shim_text,
    write_shim,
)

from .test_app import APP_ID, FakeSigner
from .test_github_budget import APP, FAKE_GH, rate_text
from .test_read_as_app import Reads, api, argv, home, repo
from .test_status_picture import host

FORMS = [("status",), ("status", "--summary")]  # queue is the gate's dry-run walk (spec 141)


def fake_gh(folder: Path) -> Path:
    folder.mkdir(parents=True)
    gh = folder / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8")
    gh.chmod(0o700)
    return gh


@pytest.mark.parametrize("form", FORMS)
def test_2801_an_app_read_command_runs_gh_through_the_report_budget(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], form: tuple[str, ...]
) -> None:
    root = repo(tmp_path)
    real = fake_gh(tmp_path / "bin")
    reads = Reads()
    environ = {"PATH": os.pathsep.join([str(real.parent), "/usr/bin", "/bin"])}
    main(
        argv(root, form),
        read_runner=reads,
        api=api(),
        signer=FakeSigner(),
        home=home(tmp_path),
        environ=environ,
        login=host,
    )
    assert "reads as app" in capsys.readouterr().err
    found = reads.github()
    assert found and all(env is not None for env in found)
    folders = {env["PATH"].split(os.pathsep)[0] for env in found if env is not None}
    (folder,) = folders  # one shim, first on every read's PATH, the person's PATH after it
    bucket = Bucket.app(APP_ID, "romamo")
    assert Path(folder).parts[-2:] == (Priority.REPORT.value, bucket.name)
    text = (Path(folder) / "gh").read_text(encoding="utf-8")
    assert text == shim_text(Path(sys.executable), real, bucket, Priority.REPORT)


def test_2801_no_gh_on_path_runs_the_reads_without_a_shim(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path)
    reads = Reads()
    environ = {"PATH": str(tmp_path / "empty")}
    main(
        argv(root, ("status", "--summary")),
        read_runner=reads,
        api=api(),
        signer=FakeSigner(),
        home=home(tmp_path),
        environ=environ,
        login=host,
    )
    capsys.readouterr()
    assert all(env is not None and env["PATH"] == environ["PATH"] for env in reads.github())


def test_2801_the_report_shim_stops_at_its_reserve_where_a_tick_read_still_runs(tmp_path: Path) -> None:
    """15% of the installation's GraphQL left: under the report reserve (20%), above the tick's (10%)"""
    real = fake_gh(tmp_path / "real")
    rate, calls = tmp_path / "rate.json", tmp_path / "calls"
    rate.write_text(rate_text(4000, 750, dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)), encoding="utf-8")
    ledger = Ledger(tmp_path / "state" / "shipmill" / "host" / "github")
    codes = {}
    an_hour = dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)
    gql = tmp_path / "gql"  # spec 155: GraphQL's own rateLimit gives the graphql budget
    rate_limit = {"limit": 5000, "remaining": 750, "used": 4250, "resetAt": an_hour.isoformat()}
    gql.write_text("HTTP/2.0 200 OK\n\n" + json.dumps({"data": {"rateLimit": rate_limit}}), encoding="utf-8")
    for priority in (Priority.REPORT, Priority.TICK):
        folder = write_shim(tmp_path / "shim" / priority.value, Path(sys.executable), real, APP, priority)
        env = {**os.environ, "PATH": f"{folder}:/usr/bin:/bin", "XDG_STATE_HOME": str(tmp_path / "state")}
        env |= {"RATE": str(rate), "CALLS": str(calls), "GH_TOKEN": "t", "GQL": str(gql)}
        stale = dt.datetime.now(dt.UTC) - 2 * STALE  # a stale record is read again before the call (S-155-11)
        ledger.save(
            Record(APP, {"core": Budget(4000, 5000, an_hour, stale), "graphql": Budget(4000, 5000, an_hour, stale)})
        )
        done = subprocess.run(["gh", "issue", "list"], env=env, capture_output=True, text=True, check=False)
        codes[priority] = (done.returncode, done.stderr)
        if ledger.path(APP).exists():
            ledger.path(APP).unlink()
    code, said = codes[Priority.REPORT]
    assert code == REFUSED_EXIT and "graphql budget of app-5209412-shipmill is at its report reserve" in said
    assert codes[Priority.TICK] == (0, "")
    assert calls.read_text(encoding="utf-8").count("\n") == 1  # the report's gh never ran
