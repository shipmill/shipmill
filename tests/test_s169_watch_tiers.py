"""Spec 169 slice 18 (S-169-29): the watch's tiers 1 to 3 read from `domain` and `forge`, with their
settings read once, whole, through `policy.load`"""

import ast
import datetime as dt
import inspect
import json
import subprocess
from pathlib import Path

import pytest

from shipmill.domain.gate import watch_expedite, watch_facts, watch_landing, watch_tiers
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.forge import watch_reads
from shipmill.policy.settings import load
from shipmill.state import watch as ws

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
    return tmp_path


def known(**fields: object) -> ws.Known:
    data = {"default_branch": "trunk", "held": False, "prs": [], "incidents": [], "runs": [], "base_read": False}
    return ws.known_of({**data, **fields}, "known.json")


def rows(repo: Path, tier: int, facts: ws.Known, *flags: str) -> list[dict[str, object]]:
    args = ws.parsed(["o/r", "--repo-dir", str(repo), "--tier", str(tier), "--json", *flags])
    return [r.json() for r in ws.tier_rows(tier, args, repo, facts, NOW)]


INCIDENT = {
    "number": 5,
    "title": "staging is down",
    "createdAt": "2026-12-24T00:00:00Z",
    "author": "app",
    "labels": ["incident"],
    "closing_prs": [],
}


def test_s169_29_tier_1_reads_its_environments_and_label_from_the_settings(tmp_path: Path) -> None:
    (row,) = rows(repo_with(tmp_path, WHOLE), 1, known(incidents=[INCIDENT]))
    assert (row["state"], row["subject"]) == ("INCIDENT_OPEN", "#5")


@pytest.mark.parametrize("config", [None, MINIMAL])
def test_s169_29_tier_1_has_no_rows_without_environments(tmp_path: Path, config: str | None) -> None:
    assert rows(repo_with(tmp_path, config), 1, known(incidents=[INCIDENT])) == []


@pytest.mark.parametrize("tier", ws.STRICT_TIERS)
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
    assert refused.value.code == 2
    assert str(refused.value).startswith("error: ") and named in str(refused.value)


def test_s169_29_a_config_that_is_not_utf_8_is_refused(tmp_path: Path) -> None:
    repo = repo_with(tmp_path, MINIMAL)
    (repo / ".github" / "shipmill.toml").write_bytes(b'name = "\xff"\n')
    with pytest.raises(ws.Refused, match=r"^error: \.github/shipmill\.toml: "):
        rows(repo, 1, known())


def test_s169_29_the_gates_copy_is_named_as_config(tmp_path: Path) -> None:
    given = tmp_path / "gate.toml"
    given.write_text('mode = "off"\n', encoding="utf-8")
    repo = repo_with(tmp_path, MINIMAL)
    with pytest.raises(ws.Refused, match="--config .*gate.toml: name is required"):
        rows(repo, 1, known(), "--config", str(given))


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
    assert git(repo, "for-each-ref", "--format=%(refname:short)", "refs/remotes") == f"origin/{fetched}"


def test_s169_29_settings_say_whether_the_branch_is_set() -> None:
    unset, branch = load(MINIMAL, "x"), load(MINIMAL + 'branch = "main"\n', "x")
    assert (unset.branch, unset.set_branch) == ("main", None)
    assert (branch.branch, branch.set_branch) == ("main", "main")


def test_s169_29_the_three_tiers_call_no_old_config_reader() -> None:
    old = {"agents_table", "autonomy_level", "environments", "incident_label", "queued_label", "landing_branch"}
    old |= {"releases_off", "land_queue", "bot_workflow", "given_config", "check_requires"}
    called = set()
    for tier in (ws.production_rows, ws.lane_rows, ws.tier_base_rows, ws.landing_rows, ws.land_level):
        tree = ast.parse(inspect.getsource(tier))
        called |= {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert not called & old


def test_s169_29_the_watchs_names_are_the_lifted_ones() -> None:
    assert ws.Known is watch_facts.Known and ws.TIERS is watch_tiers.TIERS
    assert ws.Queue is watch_landing.Queue and ws.Opportunity is watch_expedite.Opportunity
    assert ws.ISSUE_LIMIT is watch_reads.ISSUE_LIMIT


def test_s169_29_a_rule_refuses_in_domain_and_the_watch_exits_2_on_it() -> None:
    run = watch_facts.Run("completed", "failure", NOW, "https://example.com/not-a-run")
    grace = dt.timedelta(minutes=30)
    with pytest.raises(WatchRefused, match="is not a workflow run's URL"):
        watch_tiers.bot_rows([run], None, NOW, grace, "release.yml", "o/r")
    with pytest.raises(ws.Refused, match=r"^error: .* is not a workflow run's URL"):
        ws.bot_rows([run], None, NOW, grace, "release.yml", "o/r")
    with pytest.raises(ws.Refused, match=r"^error: .* is not a workflow run's URL"):
        ws.operate_rows([run], "operate.yml", "o/r")


def test_s169_29_a_read_refuses_an_answer_of_another_shape() -> None:
    with pytest.raises(WatchRefused, match="not a JSON array"):
        watch_reads.fetch_unfinished(lambda cmd: json.dumps({}), "o/r", "release.yml")
