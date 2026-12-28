"""Spec 171 slice 24, the guards of `shipmill gh pr merge` no other test holds: `script pr-gate` really read
in this process as the App, what a merge as the App leaves in the item cache, the leak check of its subject and
body, an answer that isn't READY under exit 0, a pull request off GitHub, and a merge as a person. No test
reaches the network: gh and uvx are scripts on PATH or stand-ins, GitHub MintApi"""

import datetime as dt
import io
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import APP_KEY
from shipmill.forge.budget import REFUSED_EXIT, Bucket, Budget, BudgetRecord, Record
from shipmill.forge.gh_run import budget_folder
from shipmill.ops.refusal import Code

from . import test_pr_gate as pg
from .conftest import Repo, guarded_home
from .gh_main import main
from .test_app import APP_ID, REPO, FakeSigner
from .test_app_gh_merge import CODE, FakeGate, FakeReads, Reader, connected, origin_reader, verdict
from .test_app_token import FAKE_GH, MintApi, executable
from .test_coded_gh_refusals import refused
from .test_credit import CreditReader, FakeCredit, approved
from .test_decider_token import ACCESS, APP_TOKEN, ASSISTED, MERGE, EnvRunner, store
from .test_decider_token import gh as assisted
from .test_s158_gh_routes import EIGHT, SEVEN, kept, rows, warm

BOT = "demo-agent[bot]"  # the login of MintApi's App
TOKEN = "ghp_" + "a1B2" * 9  # a GitHub token's format, made up
EMAIL = "octocat@example.com"


@dataclass
class Exits:
    """gh, which exits with code; records each argv"""

    code: int = 0
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> int:
        self.calls.append(list(argv))
        return self.code


def merge(
    repo: Repo,
    tmp_path: Path,
    key: Path,
    args: Sequence[str],
    runner: Exits,
    *,
    gate: FakeGate | None = None,
    reads: FakeReads | None = None,
    environ: Mapping[str, str] | None = None,
    stdin: str = "",
) -> int:
    """`shipmill gh <args>` as the App, by gate, None for `script pr-gate`'s own read"""
    fakes = tmp_path / "fakes"
    if not fakes.exists():
        fakes.mkdir()
        executable(fakes / "gh", FAKE_GH)
    state = str(tmp_path / "host-state")
    return main(
        ["--repo", str(repo.root), "gh", *args],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        signer=FakeSigner(),
        stdin=io.StringIO(stdin),
        environ={"PATH": f"{fakes}:/usr/bin:/bin", "XDG_STATE_HOME": state, APP_KEY: str(key), **(environ or {})},
        home=guarded_home(tmp_path / "home"),
        gh_runner=runner,
        gh_feed=lambda argv, env, fed: runner(argv, env),
        merge_reader=Reader(FakeReads((CODE,)) if reads is None else reads),
        merge_gate=gate,
        credit_reader=origin_reader,
    )


# -- the gate's read, as the App ------------------------------------------------------------------

# a command on PATH: it records its name and the token it was given, then does the rest
RECORDING = """#!/bin/sh
printf '%s %s\\n' "{name}" "$GH_TOKEN" >> "{log}"
{then}
"""


def test_s171_40_the_gates_own_read_runs_gh_and_uvx_with_the_apps_token(repo: Repo, tmp_path: Path) -> None:
    """No stand-in for the gate: the gh and uvx it starts are the ones on the App's PATH, with the App's token,
    never the ones of this process, whose own PATH names a gh and a uvx that fail and whose GH_TOKEN is the
    host's"""
    key = connected(repo, tmp_path)
    log, fakes, wrong = tmp_path / "ran", tmp_path / "fakes", tmp_path / "wrong"
    for folder in (fakes, wrong):
        folder.mkdir()
    for name in ("gh", "uvx"):
        executable(wrong / name, RECORDING.format(name=f"wrong-{name}", log=log, then="exit 1"))
    answers = executable(tmp_path / "gh-answers", pg.FAKE_GH.format(python=sys.executable))
    executable(fakes / "gh", RECORDING.format(name="gh", log=log, then=f'exec "{answers}" "$@"'))
    zones = json.dumps({"zones": []})
    executable(fakes / "uvx", RECORDING.format(name="uvx", log=log, then=f"echo '{zones}'"))
    data = tmp_path / "gh.json"
    data.write_text(json.dumps(recorded_pull()), encoding="utf-8")
    recording = {"FAKE_GH_DATA": str(data), "FAKE_GH_CALLS": str(tmp_path / "gh-calls")}
    host = {"PATH": f"{wrong}:/usr/bin:/bin", "XDG_STATE_HOME": str(tmp_path / "host-state"), "GH_TOKEN": "host"}
    runner = Exits()
    with pg.environ({**os.environ, **host}):
        code = merge(repo, tmp_path, key, MERGE, runner, environ=recording)
    ran = {tuple(line.split(" ")) for line in log.read_text(encoding="utf-8").splitlines()}
    assert ran == {("gh", APP_TOKEN), ("uvx", APP_TOKEN)}
    assert code == 0
    [argv] = runner.calls
    assert argv[argv.index("--match-head-commit") + 1] == pg.HEAD_SHA  # the head the read judged


def recorded_pull() -> dict[str, Any]:
    """What gh answers for REPO's pull request 7: a person's, green, approved at its head by the maintainer"""
    return {
        "7": pg.pr(body="Adds the thing", login="amy"),
        "repo": REPO,
        "issues": {},
        "base": {"sha": pg.BASE_SHA, "statuses": [], "check_runs": []},
        "threads": {"7": {**pg.thread(), "repository": {"nameWithOwner": REPO}}},
        "permissions": {},
        "reviews": {"7": [pg.APPROVED]},
        "holds": [],
        "deployments": {},
        "incidents": {},
    }


# -- the item cache after a merge as the App (spec 158 section 11) ---------------------------------


def merged_with_a_cache(repo: Repo, tmp_path: Path, code: int) -> Path:
    """The state folder after gh exited with code on a merge of #7 as the App, its cache warm before"""
    key = connected(repo, tmp_path)
    folder = warm(repo.root, login=BOT)
    assert set(rows(folder, BOT)) == {SEVEN, EIGHT}
    listing = kept(folder, BOT)
    assert listing is not None and set(listing.items) == {7, 8}
    assert merge(repo, tmp_path, key, MERGE, Exits(code), gate=FakeGate()) == code
    return folder


# proves: S-158-37
def test_s171_40_a_merge_as_the_app_drops_the_row_and_takes_the_item_out_of_the_listing(
    repo: Repo, tmp_path: Path
) -> None:
    folder = merged_with_a_cache(repo, tmp_path, 0)
    assert set(rows(folder, BOT)) == {EIGHT}
    listing = kept(folder, BOT)
    assert listing is None or 7 not in listing.items  # gh gives no closed_at, so the listing goes (S-158-35)


# proves: S-158-37
def test_s171_40_a_failed_merge_as_the_app_drops_the_row_and_the_listing(repo: Repo, tmp_path: Path) -> None:
    folder = merged_with_a_cache(repo, tmp_path, 1)
    assert set(rows(folder, BOT)) == {EIGHT}
    assert kept(folder, BOT) is None  # it may have gone through (#2490), so the listing can't say


# -- the leak check of a merge's subject and body (spec 081) ---------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        ["--squash", "--subject", f"Use {TOKEN}"],
        ["--squash", "--body", f"Use {TOKEN}"],
        ["--squash", "--body-file", "{file}"],
        ["--squash", "--body-file", "-"],
        ["--rebase", "--body-file", "-"],
    ],
    ids=["subject", "body", "file", "stdin", "stdin left to gh"],
)
def test_s171_40_a_merge_whose_text_holds_a_secret_is_refused_and_gh_never_runs(
    repo: Repo, tmp_path: Path, args: list[str]
) -> None:
    key, body, runner = connected(repo, tmp_path), tmp_path / "body.md", Exits()
    body.write_text(f"Use {TOKEN}\n", encoding="utf-8")
    given = ["pr", "merge", "7", *(arg.replace("{file}", str(body)) for arg in args)]
    with pytest.raises(ShipmillError) as raised:  # cli.run prints it and exits 2
        merge(repo, tmp_path, key, given, runner, gate=FakeGate(), stdin=f"Use {TOKEN}\n")
    assert "GitHub token (ghp_…)" in str(raised.value) and TOKEN not in str(raised.value)
    assert runner.calls == []


# -- a verdict that isn't READY, whatever its exit (S-055-3) ---------------------------------------


@pytest.mark.parametrize("word", ["PENDING", "BLOCKED", "REFUSED", "QUEUED"])
def test_s171_40_a_verdict_that_isnt_ready_under_exit_0_is_gate_not_ready(
    repo: Repo, tmp_path: Path, word: str
) -> None:
    found = refused(repo, tmp_path, MERGE, gate=FakeGate(verdict(word) + "\n", 0))
    assert found.code is Code.GATE_NOT_READY
    assert f"pr_gate.py reads #7 {word} (exit 0)" in found.message


# -- a branch gh resolves to a pull request off GitHub (S-030-13) -----------------------------------


@pytest.mark.parametrize("host", ["github.example.com", "example.com/github.com"])
def test_s171_40_a_pull_request_gh_names_off_github_is_refused(repo: Repo, tmp_path: Path, host: str) -> None:
    key = connected(repo, tmp_path)
    reads, gate, runner = FakeReads((CODE,), url=f"https://{host}/{REPO}/pull/7"), FakeGate(), Exits()
    with pytest.raises(ShipmillError, match="not a github.com pull request URL"):
        merge(repo, tmp_path, key, ["pr", "merge", "feat/x", "--squash"], runner, gate=gate, reads=reads)
    assert (reads.selectors, reads.numbers, gate.calls, runner.calls) == (["feat/x"], [], [], [])


# -- a merge as a person (S-051-11, S-051-12) ------------------------------------------------------


def decided() -> CreditReader:
    """#7's records: octocat approved it"""
    return CreditReader(FakeCredit(reviews=[approved("octocat", "MEMBER")]))


@pytest.mark.parametrize("flag", [["--author-email", EMAIL], [f"--author-email={EMAIL}"], ["-A", EMAIL]])
def test_s171_40_a_merge_as_a_person_drops_the_authors_email(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str], flag: list[str]
) -> None:
    """GitHub refuses it with a user access token (#957); a merge as the App keeps it"""
    key = connected(repo, tmp_path, ASSISTED)
    app, person = EnvRunner(capsys), EnvRunner(capsys)
    assert assisted(repo, tmp_path, key, [*MERGE, *flag], app, decided()) == 0
    store(tmp_path)
    assert assisted(repo, tmp_path, key, [*MERGE, *flag], person, decided()) == 0
    assert (app.token, person.token) == (APP_TOKEN, ACCESS)
    assert any(EMAIL in arg for arg in app.calls[0])
    assert not [arg for arg in person.calls[0] if EMAIL in arg or arg.startswith(("--author-email", "-A"))]


def test_s171_40_a_merge_as_a_person_runs_though_the_apps_budget_is_spent(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The App's own merge is held back by the same record (spec 114)"""
    key = connected(repo, tmp_path, ASSISTED)
    spend_the_apps_budget(tmp_path)
    app, person = EnvRunner(capsys), EnvRunner(capsys)
    assert assisted(repo, tmp_path, key, MERGE, app, decided()) == REFUSED_EXIT
    assert app.calls == []
    store(tmp_path)
    assert assisted(repo, tmp_path, key, MERGE, person, decided()) == 0
    assert person.token == ACCESS


def spend_the_apps_budget(tmp_path: Path) -> None:
    """The host's ledger, where `assisted` keeps it, saying the App has no call left for an hour"""
    now = dt.datetime.now(dt.UTC)
    none = Budget(0, 5000, now + dt.timedelta(hours=1), now)
    ledger = BudgetRecord(budget_folder({"XDG_STATE_HOME": str(tmp_path / "host-state")}, tmp_path / "home"))
    ledger.save(Record(Bucket.app(APP_ID, REPO.partition("/")[0]), {"core": none, "graphql": none}))
