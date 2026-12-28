"""Spec 174, slice 4: what is released and when, in v2's commands: `settle-minutes`, `plan`, `milestones`,
`propose`, `close-proposal` and `close-milestone`, and the two fixes of section 5"""

import dataclasses
import datetime as dt
import importlib.util
import json
import re
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import commands
from shipmill.domain.items.label_registry import PROPOSAL
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.marks.agent_marker import PAIR
from shipmill.domain.release.hub_items import OpenMilestone, ShippedPull
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.release_marks import lane_mark
from shipmill.domain.release.version import Version
from shipmill.ops.release_proposal import Outcome, find_proposal, marker, upsert

from .conftest import FakeGitHub, Repo, at_day
from .moved_commands import answer, command, text
from .release_commands import COMMANDS, release
from .test_breaking_hold import EVERY_BATCH, HEAD, HEADINGS, PATHS, use_policy
from .test_downstream_start import JOB, TOKEN
from .test_veto_wait import APP, comment, decided

PREPARE = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "prepare.yml"
KEYS = {"action", "mode", "proposals", "lane", "version", "base", "merges", "prs", "reason"}
AGENTS = f'\n[agents]\nprompt = "/t"\napp_id = {APP}\n'
MERGED = at_day(0, 7)
DUE = MERGED + dt.timedelta(minutes=40)  # past the lane's 30 quiet minutes
UNKNOWN_KEY = 'promote_from = "rc"\nmin_soak_days = 3\n'


def merged(repo: Repo, heading: str = "Added", policy: str = HEAD + HEADINGS + EVERY_BATCH, path: str = "") -> str:
    """#1 merged at MERGED under heading, on a stable lane that releases each quiet batch"""
    repo.at(at_day(0, 6))
    use_policy(repo, policy)
    repo.at(MERGED)
    return repo.merge(1, heading, "Change A", path, "A = 1\n" if path else "")


def planned(repo: Repo, *argv: str, now: dt.datetime = DUE) -> dict[str, str]:
    """The outputs `shipmill plan` prints on main's head"""
    repo.git.fetch("+refs/heads/main:refs/remotes/origin/main")
    repo.git.run("checkout", "-q", "--detach", "origin/main")
    found: dict[str, str] = json.loads(text(release(repo, "plan", "--now", now.isoformat(), *argv)))
    return found


def test_s174_7_s174_9_the_commands_run_from_v2_and_the_old_modules_are_gone() -> None:
    for name in COMMANDS:
        assert (name,) in commands.MOVED, name
    for old in ("planner", "veto", "milestones", "propose", "release_marks", "forge.milestone_reads"):
        assert importlib.util.find_spec(f"shipmill.{old}") is None, old


# -- S-174-6 -------------------------------------------------------------------------------------


@pytest.mark.parametrize("tty", [False, True])
def test_s174_6_settle_minutes_prints_the_bare_number_alone(repo: Repo, tty: bool) -> None:
    done = release(repo, "settle-minutes", tty=tty)
    assert (done.code, done.out, done.err) == (0, "30\n", "")


@pytest.mark.parametrize("broken", ["unknown key", "no config"])
def test_s174_6_a_refusal_prints_nothing_on_stdout(repo: Repo, broken: str) -> None:
    """The settle job sleeps for what stdout holds, so a refusal is on stderr alone"""
    config = repo.root / repo.policy_file
    if broken == "no config":
        config.unlink()
    else:
        config.write_text(repo.read(repo.policy_file).replace('promote_from = "rc"\n', UNKNOWN_KEY), encoding="utf-8")
    done = release(repo, "settle-minutes")
    assert (done.code, done.out) == (2, "") and done.err.startswith("shipmill: ")
    assert ("min_soak_days" in done.err) is (broken == "unknown key")


# -- S-174-7 -------------------------------------------------------------------------------------


def test_s174_7_plan_writes_every_key_prepare_yml_reads(repo: Repo, tmp_path: Path) -> None:
    read = set(re.findall(r"steps\.plan\.outputs\.(\w+)", PREPARE.read_text(encoding="utf-8")))
    assert read == KEYS
    merged(repo)
    output = tmp_path / "output"
    output.write_text("before=1\n", encoding="utf-8")
    shown = planned(repo, "--github-output", str(output))
    lines = output.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "before=1"  # GitHub's file, which other steps' lines may be in
    written = dict(line.split("=", 1) for line in lines[1:])
    assert written == shown and written.keys() == KEYS
    assert (written["action"], written["lane"], written["version"]) == ("release", "stable", "1.1.0")


def test_s174_7_milestones_runs_from_its_command(repo: Repo) -> None:
    repo.git.run("remote", "set-url", "origin", "https://github.com/o/demo.git")
    assert answer(release(repo, "milestones")) == {"milestones": [], "error": None, "refused": []}
    assert text(release(repo, "milestones", tty=True)) == "no milestone waits or was overtaken\n"


# -- S-174-8 -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("policy", "heading", "path", "version"),
    [
        (HEADINGS, "Added", "", "1.1.0"),
        (HEADINGS, "Fixed", "src/a.py", "1.0.1"),
        (PATHS, "Fixed", "src/a.py", "1.1.0"),
        (PATHS, "Added", "docs/a.md", "1.0.1"),
    ],
    ids=["a minor heading", "a patch heading", "a minor path", "no minor path"],
)
def test_s174_8_the_version_comes_from_the_headings_or_the_changed_paths(
    repo: Repo, policy: str, heading: str, path: str, version: str
) -> None:
    head = merged(repo, heading, HEAD + policy + EVERY_BATCH, path)
    found = planned(repo)
    assert (found["action"], found["lane"], found["version"]) == ("release", "stable", version), found["reason"]
    assert found["base"] == head


def _gates(text: str) -> str:
    return HEAD + HEADINGS + EVERY_BATCH + f"\n[gates]\n{text}\n" + AGENTS


def _nothing_pending(repo: Repo) -> None:
    use_policy(repo, HEAD + HEADINGS + EVERY_BATCH)


def _mode_off(repo: Repo) -> None:
    merged(repo, policy=HEAD.replace('mode = "release"', 'mode = "off"') + HEADINGS + EVERY_BATCH)


def _not_quiet_yet(repo: Repo) -> None:
    merged(repo)
    repo.at(DUE - dt.timedelta(minutes=5))
    repo.merge(2, "Fixed", "Fix B")


def _hold(repo: Repo) -> None:
    merged(repo)
    repo.github.holds = ["#9 Wait for the docs"]


def _frozen(repo: Repo) -> None:
    merged(repo, policy=_gates(f'freeze = ["{DUE.date()}..{DUE.date()}"]'))


def _blocked(repo: Repo) -> None:
    merged(repo)
    repo.github.blockers = ["#9 Data loss"]


def _incident(repo: Repo) -> None:
    deploys = '\n[environments.prod]\nworkflow = "deploy.yml"\nlane = "stable"\nhealth = "https://demo.test/health"\n'
    merged(repo, policy=HEAD + HEADINGS + EVERY_BATCH + deploys)
    label = repo.policy.incident_label
    assert label
    repo.github.issues[9] = LabelledIssue(9, "prod is failing", "")
    repo.github.labels[9] = (label,)


def _veto_open(repo: Repo) -> None:
    head = merged(repo, policy=_gates('veto_lanes = ["stable"]'))
    repo.github.apps = {"shipmill": APP}
    asked = comment(decided(DUE + dt.timedelta(hours=1)), MERGED)
    repo.github.shipped = [ShippedPull(1, head, MERGED, (asked,), ())]


STOPS: dict[str, tuple[Callable[[Repo], None], str]] = {
    "nothing pending": (_nothing_pending, "nothing pending"),
    "mode off": (_mode_off, "off"),
    "no trigger due": (_not_quiet_yet, "no trigger is due"),
    "an open hold": (_hold, "held by shipmill-hold #9"),
    "a freeze": (_frozen, "frozen"),
    "an open blocker": (_blocked, "#9 Data loss"),
    "an open incident": (_incident, "#9 prod is failing"),
    "an open veto window": (_veto_open, "veto windows: #1 security"),
}


@pytest.mark.parametrize("name", STOPS)
def test_s174_8_nothing_is_released_in_each_case_the_spec_names(repo: Repo, name: str) -> None:
    given, why = STOPS[name]
    given(repo)
    found = planned(repo, "--event", "schedule")
    assert found["action"] in ("skip", "propose") and (found["lane"], found["version"]) == ("", ""), found
    assert why in found["reason"]


def test_s174_8_a_breaking_stable_change_is_proposed_and_released_by_a_person_alone(repo: Repo) -> None:
    merged(repo, "Breaking")
    by_hand = ("--event", "workflow_dispatch", "--lane", "stable", "--actor")
    for event in ("push", "schedule"):
        found = planned(repo, "--event", event)
        assert (found["action"], found["version"]) == ("propose", ""), (event, found["reason"])
        assert [(p["lane"], p["version"]) for p in json.loads(found["proposals"])] == [("stable", "2.0.0")]
    found = planned(repo, *by_hand, "shipmill[bot]")
    assert (found["action"], found["version"]) == ("skip", "") and "not shipmill[bot]" in found["reason"]
    found = planned(repo, *by_hand, "octocat")
    assert (found["action"], found["lane"], found["version"]) == ("release", "stable", "2.0.0")


def test_s174_8_an_open_rcs_version_wins_over_a_lower_bump(repo: Repo) -> None:
    """The way to 1.0.0: before it a breaking change moves the minor, so a tag v1.0.0rc1 on main is what makes
    the next stable release 1.0.0, and only a person's start releases it"""
    repo.at(at_day(0, 6))
    use_policy(repo, HEAD + HEADINGS + EVERY_BATCH)
    repo.git.run("tag", "-d", "v1.0.0")
    repo.git.run("push", "-q", "origin", ":refs/tags/v1.0.0")
    for version in ("0.9.0", "1.0.0rc1"):
        repo.git.run("tag", "-a", f"v{version}", "-m", version, "main")
        repo.git.run("push", "-q", "origin", f"v{version}")
    repo.at(MERGED)
    repo.merge(1, "Breaking", "Drop the old API")
    by_hand = ("--event", "workflow_dispatch", "--lane", "stable", "--actor")
    for argv, action in ((("--event", "push"), "propose"), ((*by_hand, "shipmill[bot]"), "skip")):
        found = planned(repo, *argv)
        assert (found["action"], found["lane"], found["version"]) == (action, "", ""), found["reason"]
    found = planned(repo, *by_hand, "octocat")
    assert (found["action"], found["lane"], found["version"]) == ("release", "stable", "1.0.0"), found["reason"]


# -- S-174-9 -------------------------------------------------------------------------------------


@dataclass
class Gh:
    """gh on o/demo in a workflow's job: its open issues, and each call with its token"""

    issues: list[dict[str, object]] = field(default_factory=list)
    calls: list[list[str]] = field(default_factory=list)
    tokens: set[str | None] = field(default_factory=set)
    sent: list[str] = field(default_factory=list)

    def __call__(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        self.tokens.add(env.get("GH_TOKEN"))
        if stdin is not None:
            self.sent.append(stdin)
        out = ""
        if args[:2] == ["issue", "list"]:
            out = json.dumps(self.issues)
        elif args[:2] == ["label", "list"]:
            out = json.dumps([{"name": PROPOSAL}])
        elif args[:2] == ["api", "repos/{owner}/{repo}/issues"]:
            out = json.dumps({"number": 7})
        return subprocess.CompletedProcess(args, 0, out, "")


PLANNED = {"lane": "stable", "version": "1.1.0", "base": "0" * 40, "cause": "release autonomy is propose"}
WRITES: dict[str, tuple[str, ...]] = {
    "propose": ("--proposals", json.dumps([PLANNED])),
    "close-proposal": ("--lane", "stable", "--version", "1.1.0"),
    "close-milestone": ("--lane", "stable", "--version", "1.1.0"),
}


def proposing(repo: Repo) -> None:
    """Stable proposes its releases, and closes the milestone of one"""
    text = HEAD + HEADINGS + EVERY_BATCH + "milestone = true\nclose_milestone = true\n"
    use_policy(repo, text, autonomy="propose")


def test_s174_9_propose_and_close_proposal_write_with_the_jobs_own_token(repo: Repo) -> None:
    proposing(repo)
    head = repo.merge(1, "Added", "Change A")
    given = json.dumps([PLANNED | {"base": head}])
    gh = Gh()
    done = command(COMMANDS["propose"], "--repo", str(repo.root), "--proposals", given, environ=JOB, gh=gh)
    assert text(done) == "opened #7: stable 1.1.0, release autonomy is propose\n"
    [body] = gh.sent
    assert marker(Lane.STABLE) in body and body.endswith(PAIR)
    gh.issues = [{"number": 7, "title": "t", "body": body, "author": {"login": "app/github-actions"}}]
    argv = ("--repo", str(repo.root), *WRITES["close-proposal"])
    done = command(COMMANDS["close-proposal"], *argv, environ=JOB, gh=gh)
    assert text(done) == "closed proposal #7: v1.1.0 released\n"
    assert gh.calls[-1] == ["api", "-X", "PATCH", "repos/{owner}/{repo}/issues/7", "-f", "state=closed"]
    assert gh.tokens == {TOKEN}


@pytest.mark.parametrize("name", WRITES)
@pytest.mark.parametrize(
    ("environ", "why"), [({}, "only in a GitHub Actions job"), ({**JOB, "CLAUDECODE": "1"}, "an agent's session")]
)
def test_s174_9_a_session_is_refused_before_any_call(repo: Repo, name: str, environ: dict[str, str], why: str) -> None:
    proposing(repo)
    gh = Gh()
    done = command(COMMANDS[name], "--repo", str(repo.root), *WRITES[name], environ=environ, gh=gh)
    assert (done.code, done.out) == (2, "") and why in done.err
    assert gh.calls == []


def test_s174_9_close_milestone_exits_1_after_a_failed_write(repo: Repo) -> None:
    proposing(repo)
    repo.github.open = [OpenMilestone(3, "1.1.0", 0)]
    repo.github.milestone_write_error = "Resource not accessible by integration (HTTP 403)"
    done = release(repo, "close-milestone", *WRITES["close-milestone"])
    assert (done.code, done.err) == (1, "")
    assert done.out.startswith("v1.1.0 is released; milestone 1.1.0: closing it failed: ") and "HTTP 403" in done.out
    repo.github.milestone_write_error = ""
    assert text(release(repo, "close-milestone", *WRITES["close-milestone"])) == "milestone 1.1.0 closed\n"


# -- S-174-10 ------------------------------------------------------------------------------------


@pytest.mark.parametrize("app_wrote", [True, False])
def test_s174_10_a_pasted_agent_marker_is_never_the_apps(repo: Repo, app_wrote: bool) -> None:
    """#3645: a maintainer's veto that holds a pasted agent marker still holds the lane, where the App wrote
    nothing in the thread too: the decided marker is then another maintainer's own"""
    head = merged(repo, policy=_gates('veto_lanes = ["stable"]'))
    repo.github.apps = {"shipmill": APP}
    ended = decided(MERGED + dt.timedelta(minutes=5))
    asked = comment(ended, MERGED) if app_wrote else comment(ended, MERGED, "bea", "MEMBER")
    typed = comment(f"veto: keep it open\n\n{PAIR}", MERGED + dt.timedelta(minutes=1), "amy", "OWNER")
    typed = dataclasses.replace(typed, id=41)
    repo.github.shipped = [ShippedPull(1, head, MERGED, (dataclasses.replace(asked, id=40), typed), ())]
    found = planned(repo)
    assert (found["action"], found["version"]) == ("skip", ""), found["reason"]
    assert "#1 security holds an unread comment, until it is read" in found["reason"]


# -- S-174-11 ------------------------------------------------------------------------------------

PASTED = lane_mark("stable")
OTHERS = {
    "a person": "octocat",
    "a person named so": "github-actions",
    "another App": "app/other",
    "unread": None,
}


def hub(author: str | None) -> FakeGitHub:
    """One open issue, labelled as a proposal and holding the lane's marker, that author opened"""
    found = FakeGitHub()
    found.apps = {"shipmill": APP, "other": 9}
    found.issues[5] = LabelledIssue(5, "t", f"{PASTED}\nx", author=author)
    found.labels[5] = (PROPOSAL,)
    return found


@pytest.mark.parametrize("author", ["app/github-actions", "github-actions[bot]", "app/shipmill"])
def test_s174_11_the_apps_and_the_workflows_proposal_is_found(author: str) -> None:
    found = find_proposal(hub(author), frozenset({APP}), PASTED)
    assert found is not None and found.number == 5


@pytest.mark.parametrize("who", OTHERS)
@pytest.mark.parametrize("labelled", [True, False])
def test_s174_11_anybody_elses_issue_with_the_marker_is_no_proposal(who: str, labelled: bool) -> None:
    """#3008: it is neither taken for the proposal nor written over: the lane's own is opened beside it"""
    github = hub(OTHERS[who])
    if not labelled:
        github.labels[5] = ()
    apps = frozenset({APP})
    assert find_proposal(github, apps, PASTED) is None
    number, outcome = upsert(github, apps, PASTED, "Ready", f"{PASTED}\nmine", "fix")
    assert outcome is Outcome.OPENED and number != 5
    assert github.issues[5].body == f"{PASTED}\nx"


def test_s174_11_close_proposal_leaves_a_persons_issue_open(repo: Repo) -> None:
    proposing(repo)
    version = Version.parse("1.1.0")
    repo.github.issues[5] = LabelledIssue(5, "t", f"{PASTED}\n{version.tag}", author="octocat")
    repo.github.labels[5] = (PROPOSAL,)
    done = release(repo, "close-proposal", *WRITES["close-proposal"])
    assert text(done) == "no open proposal for the stable lane\n"
    assert repo.github.closed == {}
