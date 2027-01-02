"""Spec 169 slice 18 (S-169-29): the watch's tiers 1 to 3 read from `domain` and `forge`, with their
settings read once, whole, through `policy.load`"""

import ast
import datetime as dt
import inspect
import json
import subprocess
from pathlib import Path

import pytest

from shipmill.commands import state_watch
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import watch_facts, watch_landing, watch_operate, watch_tiers
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.forge import watch_reads
from shipmill.forge.check_reads import head_checks
from shipmill.policy.settings import load

from . import watch_out as ws
from .conftest import at_origin_head

NOW = dt.datetime(2026, 12, 24, 1, 0, tzinfo=dt.UTC)
MINIMAL = 'name = "app"\nmode = "off"\n'
WHOLE = """name = "app"
mode = "release"
version_files = "none"

[changelog]
style = "keep-a-changelog"

[bump]
from = "headings"
major = ["Breaking"]
minor = ["Added"]
patch = ["Fixed"]

[lanes.rc]
schedule = ["Mon 07:00 UTC"]

[environments.staging]
lane = "rc"
workflow = "deploy.yml"
"""


def repo_with(tmp_path: Path, config: str | None) -> Path:
    (tmp_path / ".github").mkdir()
    if config is not None:
        (tmp_path / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    return at_origin_head(tmp_path)


def known(**fields: object) -> watch_facts.Known:
    data = {"default_branch": "trunk", "held": False, "prs": [], "incidents": [], "runs": [], "base_read": False}
    return watch_facts.known_of({**data, **fields}, "known.json")


def rows(repo: Path, tier: int, facts: watch_facts.Known, given: Path | None = None) -> list[dict[str, object]]:
    w = state_watch.Watch(state_watch.Asked("o/r", tier=tier), repo, NOW, state_watch.config_of(repo, given), facts)
    return [r.json() for r in state_watch.tier_rows(w, tier)]


INCIDENT = {
    "number": 5,
    "title": "staging is down",
    "createdAt": "2026-12-24T00:00:00Z",
    "author": "app",
    "labels": ["incident"],
    "closing_prs": [],
    # #4033: the issue's node as the change check's query read it, a maintainer's
    "node": {
        "number": 5,
        "title": "staging is down",
        "body": "",
        "createdAt": "2026-12-24T00:00:00Z",
        "lastEditedAt": None,
        "author": {"__typename": "User", "login": "app"},
        "authorAssociation": "OWNER",
        "labels": {"nodes": [{"name": "incident"}]},
        "comments": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []},
    },
}


def test_s169_29_tier_1_reads_its_environments_and_label_from_the_settings(tmp_path: Path) -> None:
    (row,) = rows(repo_with(tmp_path, WHOLE), 1, known(incidents=[INCIDENT]))
    assert (row["state"], row["subject"]) == ("INCIDENT_OPEN", "#5")


@pytest.mark.parametrize("config", [None, MINIMAL])
def test_s169_29_tier_1_has_no_rows_without_environments(tmp_path: Path, config: str | None) -> None:
    assert rows(repo_with(tmp_path, config), 1, known(incidents=[INCIDENT])) == []


@pytest.mark.parametrize("tier", sorted(watch_tiers.TIERS))
@pytest.mark.parametrize(
    ("config", "named"),
    [
        (MINIMAL + '\n[agents]\nprompt = "/triage"\nnotify = "x"\n', "notify"),
        (MINIMAL + '\n[agents]\nprompt = "/triage"\nremind_hours = 4\n', "remind_hours"),
        (MINIMAL + 'colour = "red"\n', "colour"),
        ('mode = "off"\n', "name is required"),
        (WHOLE.replace('[changelog]\nstyle = "keep-a-changelog"\n', ""), "changelog is required"),
        (MINIMAL + '\n[autonomy]\ntriage = "maybe"\n', "maybe"),
        ('requires = ">=999"\n' + MINIMAL, "999"),
        ("name = [\n", ".github/shipmill.toml"),
    ],
)
def test_s169_29_a_config_policy_load_refuses_ends_the_read_with_exit_2(
    tmp_path: Path, tier: int, config: str, named: str
) -> None:
    with pytest.raises(ws.Refused) as refused:
        rows(repo_with(tmp_path, config), tier, known())
    assert named in str(refused.value)


def test_s169_29_a_config_that_is_not_utf_8_is_refused(tmp_path: Path) -> None:
    repo = repo_with(tmp_path, MINIMAL)
    (repo / ".github" / "shipmill.toml").write_bytes(b'name = "\xff"\n')
    at_origin_head(repo)
    with pytest.raises(ShipmillError, match=r"^\.github/shipmill\.toml at origin/HEAD is not UTF-8 text: "):
        rows(repo, 1, known())


def test_s169_29_the_gates_copy_is_named_as_config(tmp_path: Path) -> None:
    given = tmp_path / "gate.toml"
    given.write_text('mode = "off"\n', encoding="utf-8")
    repo = repo_with(tmp_path, MINIMAL)
    with pytest.raises(ws.Refused, match="--config .*gate.toml: name is required"):
        rows(repo, 1, known(), given)


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.mark.parametrize(("line", "fetched"), [("", "trunk"), ('branch = "release"\n', "release")])
def test_s169_29_tier_2_fetches_the_branch_as_set_else_githubs_default(tmp_path: Path, line: str, fetched: str) -> None:
    origin, repo = tmp_path / "origin", tmp_path / "work"
    origin.mkdir()
    repo.mkdir()
    git(origin, "init", "-q", "-b", "trunk")
    git(origin, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one")
    for branch in ("main", "release"):
        git(origin, "branch", branch)
    git(repo, "init", "-q")
    git(repo, "remote", "add", "origin", str(origin))
    assert rows(repo_with(repo, MINIMAL + line), 2, known()) == []
    refs = git(repo, "for-each-ref", "--format=%(refname)", "refs/remotes").splitlines()
    ours = ["refs/remotes/origin/HEAD", "refs/remotes/origin/main"]  # what the config is read at
    assert [ref for ref in refs if ref not in ours] == [f"refs/remotes/origin/{fetched}"]


def test_s169_29_settings_say_whether_the_branch_is_set() -> None:
    unset, branch = load(MINIMAL, "x"), load(MINIMAL + 'branch = "main"\n', "x")
    assert (unset.branch, unset.set_branch) == ("main", None)
    assert (branch.branch, branch.set_branch) == ("main", "main")


def test_s169_29_the_watch_takes_no_old_config_reader() -> None:
    taken = {n.module for n in ast.walk(ast.parse(inspect.getsource(state_watch))) if isinstance(n, ast.ImportFrom)}
    assert not taken & {"shipmill.config"}


def test_s169_29_the_watchs_names_are_the_lifted_ones() -> None:
    named = vars(state_watch)
    assert named["Known"] is watch_facts.Known and named["TIERS"] is watch_tiers.TIERS
    assert named["Queue"] is watch_landing.Queue


def test_s169_29_a_rule_refuses_in_domain() -> None:
    run = watch_facts.Run("completed", "failure", NOW, "https://example.com/not-a-run")
    grace = dt.timedelta(minutes=30)
    with pytest.raises(WatchRefused, match="is not a workflow run's URL"):
        watch_tiers.bot_rows([run], None, NOW, grace, "release.yml", "o/r")
    with pytest.raises(WatchRefused, match="is not a workflow run's URL"):
        watch_tiers.operate_rows([run], "operate.yml", "o/r")


def test_s169_29_a_read_refuses_an_answer_of_another_shape() -> None:
    with pytest.raises(WatchRefused, match="not a JSON array"):
        watch_reads.fetch_unfinished(lambda cmd: json.dumps({}), "o/r", "release.yml")


def test_3491_a_base_reading_takes_the_commit_of_a_sha_256_repo() -> None:
    status = {"sha": "a" * 64, "total_count": 0, "statuses": []}
    assert head_checks("main", lambda args: json.dumps(status) if "/status" in " ".join(args) else "").sha == "a" * 64


def test_3491_a_time_ahead_of_the_clock_is_no_negative_age() -> None:
    now = dt.datetime(2026, 12, 25, tzinfo=dt.UTC)
    ahead = watch_operate.ActiveRun("CI", "queued", "push", "main", now + dt.timedelta(minutes=9), "u", 1)
    [row] = watch_operate.active_rows([ahead], now, lambda run: None)
    assert "queued 0 min" in str(row)
