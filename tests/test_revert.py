"""Spec 079: `shipmill revert open` backs out the merges that turned the default branch red (spec 171, slice 20).
git runs on a local bare origin and its clone, GitHub is `revert_world.GitHub`, and nothing reaches the network"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import script_base__red
from shipmill.domain.gate.incident import is_revert
from shipmill.domain.gate.red_base import BaseState
from shipmill.domain.items import item_marks
from shipmill.domain.items.command_marks import RevertMark, reverted, reverted_pair
from shipmill.domain.items.pull_plan import plan_problems
from shipmill.domain.items.pull_text import repairs_of
from shipmill.domain.marks.agent_marker import marked
from shipmill.forge import revert_hub
from shipmill.forge.branch_gh import BranchGh
from shipmill.host.git import Git
from shipmill.host.merge_base import DIRECTION, direction_ids

from . import items
from .conftest import POLICY, guarded_home
from .replay import differences
from .revert_world import (
    APP_ID,
    BOT,
    FIXTURE,
    PRODUCT,
    REPO,
    RUN,
    SESSION,
    GitHub,
    Repo,
    app_env,
    build,
    git,
    issue,
    pushed,
    reverts,
    write,
)
from .write_world import Answered, World, comment

PULL = 20
URL = f"https://github.com/{REPO}/pull/{PULL}"
IN_GATE = {"SHIPMILL_GATE": "1", "SHIPMILL_SESSION": SESSION}


def config(level: str | None = "act", app: bool = True, identity: str = "") -> str:
    agents = f'\n[agents]\nprompt = "/t"\n{f"app_id = {APP_ID}" if app else identity}\n'
    return POLICY + agents + ("" if level is None else f'\n[autonomy]\nrevert = "{level}"\n')


class Red:
    """The red repo with its GitHub, and the command run in it"""

    def __init__(self, tmp_path: Path, settings: str | None = None, environ: dict[str, str] | None = None) -> None:
        self.repo: Repo = build(tmp_path, settings or config())
        self.github = GitHub(self.repo)
        home = guarded_home(tmp_path / "home")
        env = app_env(self.repo.root, home) | (IN_GATE if environ is None else environ)
        self.world = World(self.repo.root, home, self.github, env)

    def open(self, *pulls: int, run: str = RUN, more: tuple[str, ...] = (), tty: bool = False) -> Answered:
        numbers = [str(number) for number in pulls or (11, 12)]
        done = self.world.run("revert", "open", *numbers, "--run", run, *more, tty=tty)
        assert self.github.state["unknown"] == []
        return done

    def refused(self, *pulls: int, **kw: Any) -> dict[str, str]:
        """Each refusal's message by its code; nothing was pushed and nothing written to GitHub"""
        before = self.repo.branches()
        done = self.open(*pulls, **kw)
        assert done.code == 2, done.out
        assert self.github.writes == [] and self.repo.branches() == before
        assert "written" not in done.json
        return {refusal["code"]: refusal["message"] for refusal in done.json["refusals"]}

    @property
    def pull(self) -> dict[str, Any]:
        """The pull request it opened, as `gh pr create` was given it"""
        [found] = [w["body"] for w in self.github.sent() if w["method"] == "CREATE"]
        assert isinstance(found, dict)
        return found

    def on(self, *numbers: int) -> list[str]:
        """The writes on these issues, in order"""
        ends = tuple(f"issues/{n}{end}" for n in numbers for end in ("", "/comments"))
        return [step for step in self.world.steps if step.endswith(ends)]


@pytest.fixture
def red(tmp_path: Path) -> Red:
    return Red(tmp_path)


# --- S-079-8: every check before the first write -------------------------------------------------


@pytest.mark.parametrize("level", ["observe", None])
def test_s079_8_observe_on_the_default_branch_refuses_before_any_github_read(tmp_path: Path, level: str | None) -> None:
    red = Red(tmp_path, config(level))
    assert "[autonomy] revert is observe on main" in red.refused()["REVERT_OFF"]
    assert red.github.state["calls"] == []


def test_s079_8_the_level_is_read_from_origins_default_branch_as_it_is_now(tmp_path: Path) -> None:
    red = Red(tmp_path, config("observe"))
    write(red.repo.root, ".github/shipmill.toml", config("act"))  # raised in the working tree alone
    assert "REVERT_OFF" in red.refused()
    raised = Red(tmp_path / "act")
    write(raised.repo.root, ".github/shipmill.toml", config("observe"))
    pushed(raised.repo.root, "Lower the level")
    git(raised.repo.root, "update-ref", "refs/remotes/origin/main", raised.repo.squash_b)  # not fetched yet
    assert "REVERT_OFF" in raised.refused()


@pytest.mark.parametrize("identity", ["", 'identity = "host"'])
def test_s079_8_without_the_app_nothing_is_read_or_written(tmp_path: Path, identity: str) -> None:
    red = Red(tmp_path, config("propose", app=False, identity=identity))
    assert "sets no [agents] app_id" in red.refused()["APP_ALONE"]
    assert red.github.state["calls"] == []


def test_s079_8_an_owner_who_chose_no_writes_is_told_no_other_identity(tmp_path: Path) -> None:
    red = Red(tmp_path, config(app=False, identity='identity = "none"'))
    said = red.refused()["FAILED"]
    assert "owner chose that agents don't write" in said and "app_id" not in said


def test_s079_8_without_the_apps_key_nothing_is_read_or_written(tmp_path: Path) -> None:
    red = Red(tmp_path)
    Path(red.world.environ["SHIPMILL_APP_KEY"]).unlink()
    assert "app.pem" in red.refused()["FAILED"]
    assert red.github.state["calls"] == []


@pytest.mark.parametrize(
    "run",
    [
        "https://github.com/demo/app/actions/runs/999",  # no check of the head
        "https://github.com/demo/app/actions/runs/910",  # lint, which passed
        "https://github.com/other/repo/actions/runs/900",  # the failed run's id, in another repo
        "https://evil.example/demo/app/actions/runs/900/job/901",  # the failed job, on another host
    ],
)
def test_s079_8_a_run_naming_no_failed_check_of_the_head_is_refused(red: Red, run: str) -> None:
    said = red.refused(run=run)["RUN_NOT_FAILED"]
    assert f"--run {run} names no failed completed check on main@{red.repo.head[:7]}" in said
    assert f"failed there: test ({RUN}/job/901)" in said


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"merged_at": None}, "#11 isn't merged"),
        ({"base": {"ref": "next"}}, "#11 merged into next, not the default branch main"),
        ({"merge_commit_sha": None}, "#11 names no merge commit"),
        ({"merged_by": {"login": "amy"}}, "#11 is not revertable: merged by a person"),
    ],
)
def test_s079_8_a_pull_request_the_app_didnt_merge_into_the_default_branch_is_refused(
    red: Red, change: dict[str, Any], said: str
) -> None:
    red.github.pulls[11] |= change
    assert said in red.refused()["NOT_REVERTABLE"]


def test_s079_8_a_merge_a_tag_holds_is_refused(red: Red) -> None:
    commit = {"__typename": "Commit", "oid": red.repo.head, "committedDate": "2026-11-19T07:00:00Z"}
    red.github.tags = [{"name": "v1.2.0", "target": commit}]
    assert "is not revertable: released in v1.2.0" in red.refused(11)["NOT_REVERTABLE"]


def test_s079_8_a_commit_off_the_first_parent_history_is_refused(red: Red) -> None:
    red.github.pulls[11]["merge_commit_sha"] = red.repo.feature
    assert f"{red.repo.feature[:7]}, which isn't among the newest" in red.refused()["NOT_REVERTABLE"]


# proves: S-171-35, S-079-8
def test_s171_35_every_broken_rule_is_named_in_one_call(red: Red) -> None:
    red.github.pulls[11]["merged_at"] = None
    red.github.pulls[12]["merged_by"] = {"login": "amy"}
    done = red.open(run=RUN.replace("900", "999"))
    assert done.codes == ["RUN_NOT_FAILED", "NOT_REVERTABLE", "NOT_REVERTABLE"]
    assert red.github.writes == []


def test_s079_8_an_open_pull_request_repairing_the_run_is_refused(red: Red) -> None:
    body = items.repair(f"{RUN}/job/901", "Reverts #11\n")
    red.github.state["items"]["18"] = issue(18, "open", body=body, pull_request={})
    assert f"#18 already repairs {RUN} by its `item repairs=` pair" in red.refused()["ALREADY_REPAIRED"]


def test_s079_8_a_repairs_line_on_an_issue_or_for_another_run_doesnt_count(red: Red) -> None:
    other = items.repair("https://github.com/demo/app/actions/runs/777")
    red.github.state["items"] |= {
        "16": issue(16, "open", body=items.repair(RUN)),  # an issue
        "17": issue(17, "open", body=other, pull_request={}),
        "18": issue(18, "open", body=f"Repairs: {RUN}", pull_request={}),  # a person's line counts for nothing
    }
    assert red.open().json["url"] == URL


@pytest.mark.parametrize(
    ("pulls", "run", "said"),
    [((11, 11), RUN, "named once"), ((11,), "", "--run is the URL"), ((11,), f"{RUN} x", "--run is the URL")],
)
def test_s079_8_a_pull_request_twice_or_a_run_that_is_no_url_is_refused(
    red: Red, pulls: tuple[int, ...], run: str, said: str
) -> None:
    assert said in red.refused(*pulls, run=run)["BAD_ARGUMENTS"]
    assert red.github.state["calls"] == []


# --- S-171-35: the same judgement as `script base-red` --------------------------------------------


# proves: S-171-35
def test_s171_35_a_head_a_repair_and_a_merge_are_read_by_the_functions_base_red_reads_by() -> None:
    for name in ("head_checks", "open_items", "repairing", "candidate", "History", "Tags"):
        assert getattr(revert_hub, name) is getattr(script_base__red, name)


class Reads(BranchGh):
    """`script base-red`'s reads, answered by the same GitHub as the command's"""

    def __init__(self, github: GitHub) -> None:
        super().__init__(REPO)
        self._github = github

    def start(self, args: list[str]) -> None:
        """Nothing runs ahead"""

    def text(self, args: list[str]) -> str:
        code, out, err = self._github.answer(["api", *(arg.replace("{owner}/{repo}", REPO) for arg in args)])
        assert (code, self._github.state["unknown"]) == (0, []), err
        return out


def base_red(github: GitHub) -> script_base__red.BaseRed:
    return script_base__red._read(Reads(github), "main", BOT, script_base__red.LIMIT)


# proves: S-171-35
@pytest.mark.parametrize("case", ["the App's", "a person's", "released"])
def test_s171_35_each_candidate_of_base_red_is_judged_the_same_when_named(red: Red, case: str) -> None:
    if case == "a person's":
        red.github.pulls[12]["merged_by"] = {"login": "amy"}
    if case == "released":
        commit = {"__typename": "Commit", "oid": red.repo.merge_a, "committedDate": "2026-11-19T07:00:00Z"}
        red.github.tags = [{"name": "v1.2.0", "target": commit}]
    read = base_red(red.github)
    assert (read.state, [found.pull for found in read.candidates]) == (BaseState.CANDIDATES, [11, 12])
    refused = [f"#{found.pull} is not revertable: {found.reason}" for found in read.candidates if not found.revertable]
    assert [case == "the App's"] == [not refused]
    done = red.open(11, 12)
    assert [refusal["message"] for refusal in done.json.get("refusals", [])] == refused


# proves: S-171-35
def test_s171_35_a_revert_opens_while_base_red_says_rerun_first(red: Red) -> None:
    red.github.attempt = 1
    read = base_red(red.github)
    assert (read.state, read.candidates) == (BaseState.RERUN_DUE, ())
    assert red.open(11, 12).json["url"] == URL


# --- S-079-9: the branch, one revert per pull request, newest first --------------------------------


# proves: S-171-35, S-079-9
def test_s079_9_the_branch_holds_one_revert_per_pull_request_newest_first(red: Red) -> None:
    head = red.repo.head
    assert red.open(11, 12).code == 0
    branch = f"revert/11-{head[:7]}"  # the oldest reverted pull request, and the red head
    assert red.repo.branches() == ["main", branch]
    root = red.repo.root
    git(root, "fetch", "-q", "origin", branch)
    subjects = git(root, "log", "--format=%s", f"{head}..FETCH_HEAD").splitlines()
    assert subjects == ['Revert "Merge pull request #11 from demo/feature-a"', 'Revert "Change b (#12)"']
    assert git(root, "rev-parse", "FETCH_HEAD~2") == head  # cut from origin/main
    assert git(root, "rev-parse", "FETCH_HEAD^{tree}") == git(root, "rev-parse", f"{red.repo.start}^{{tree}}")
    message = git(root, "log", "-1", "--format=%B", "FETCH_HEAD")
    assert f"This reverts commit {red.repo.merge_a}, reversing\nchanges made to {red.repo.start}." in message  # -m 1


def test_s079_9_the_working_tree_index_and_branch_stay_as_they_were(red: Red) -> None:
    write(red.repo.root, "a.txt", "local edit\n")
    assert red.open().code == 0
    assert git(red.repo.root, "branch", "--show-current") == "main"
    assert git(red.repo.root, "status", "--porcelain") == "M a.txt"


def test_s079_9_a_revert_that_conflicts_names_the_files_and_pushes_nothing(red: Red) -> None:
    write(red.repo.root, "b.txt", "two\nchanged again\n")  # a direct push over #12's line
    pushed(red.repo.root, "Edit b")
    red.github.head = red.repo.head
    assert "the revert of #12 conflicts in b.txt" in red.refused(12)["REVERT_CONFLICTS"]


def test_s079_9_a_merge_whose_change_is_already_undone_is_refused(red: Red) -> None:
    write(red.repo.root, "b.txt", "two\n")
    pushed(red.repo.root, "Undo b by hand")
    red.github.head = red.repo.head
    assert "already undone" in red.refused(12)["NOT_REVERTABLE"]


def test_s079_9_origin_moved_past_the_head_github_reads_is_refused(red: Red) -> None:
    write(red.repo.root, "c.txt", "new\n")
    pushed(red.repo.root, "Later")
    assert "the branch moved" in red.refused()["HEAD_MOVED"]


def test_s081_9_a_leak_in_what_the_reverts_bring_back_pushes_nothing(red: Red) -> None:
    root = red.repo.root
    write(root, "k.txt", "token: ghp_" + "a1B2" * 9 + "\n")
    pushed(root, "Add k")
    write(root, "k.txt", "token: gone\n")
    red.github.pulls[13] = {**red.github.pulls[12], "number": 13, "merge_commit_sha": pushed(root, "Drop k (#13)")}
    red.github.head, red.github.closes[13] = red.repo.head, []
    said = red.refused(13)["LEAK"]
    assert "k.txt" in said and "ghp_" not in said


# --- S-079-10: the pull request ------------------------------------------------------------------


# proves: S-171-35, S-079-10
def test_s079_10_the_pull_request_is_labelled_titled_and_carries_reverts_repairs_and_a_plan(red: Red) -> None:
    assert red.open(11, 12).json == {
        "ok": True,
        "command": "revert open",
        "item": f"{REPO}#{PULL}",
        "url": URL,
        "reopened": [5, 7],
        "already": False,
    }
    assert red.world.steps[:2] == ["LABEL revert", "CREATE pulls"]  # the repo lacked it
    pull = red.pull
    assert (pull["title"], pull["head"]) == ("Revert #11, #12", f"revert/11-{red.repo.head[:7]}")
    assert (pull["base"], pull["labels"], pull["draft"]) == ("main", ["revert"], False)
    lines = pull["body"].splitlines()
    # spec 160: the `item repairs=` pair opens it, its Repairs: line under it for people
    pair = item_marks.pair(item_marks.HOME, repairs=RUN).split("\n")
    assert lines[:5] == [*pair, f"Repairs: {RUN}", "Reverts #11", "Reverts #12"]
    assert "- Serves: G-2, Q-1" in lines
    assert "- Files: `a.txt`, `b.txt`" in lines
    assert "- Proof: `test` green on this pull request's head" in lines
    ids = direction_ids(lambda path: PRODUCT if path == DIRECTION else None)
    assert plan_problems(pull["body"], ids) == []
    assert repairs_of(pull["body"]) == [RUN] and is_revert(pull["body"])  # what the gate reads (S-079-12)
    assert {write["token"] for write in red.github.writes} == {"stand-in"}  # the App's


def test_s079_10_one_pull_request_takes_githubs_revert_title_and_serves_quality_bar_without_ids(red: Red) -> None:
    red.github.pulls[12]["body"] = "No plan here."
    red.github.state["labels"] = ["Revert"]
    assert red.open(12).code == 0
    assert red.pull["title"] == 'Revert "Change b"'
    assert red.pull["head"] == f"revert/12-{red.repo.head[:7]}"
    assert "- Serves: quality bar" in red.pull["body"].splitlines()
    assert "LABEL revert" not in red.world.steps  # the label exists, in any case


def test_s079_10_no_closing_keyword_in_the_body_names_a_reverted_pull_request(red: Red) -> None:
    """`Reverts #N` must not close #N on merge"""
    red.open()
    keywords = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+#\d+", re.IGNORECASE)
    assert keywords.search(red.pull["body"]) is None


def test_s079_10_an_unreadable_direction_is_refused(red: Red) -> None:
    write(red.repo.root, "docs/product.md", "# Demo\n\n## Goals\n\n- G-1 no colon\n")
    pushed(red.repo.root, "Break the direction")
    red.github.head = red.repo.head
    assert "the revert's plan can't be checked" in red.refused(12)["DIRECTION_UNREADABLE"]


# --- S-079-11: the reopened issues ---------------------------------------------------------------


# proves: S-171-35, S-079-11
def test_s079_11_each_issue_closed_as_completed_is_reopened_with_one_comment(red: Red) -> None:
    done = red.open(11, 12, tty=True)
    assert done.out == f"{URL}\nreopened: #5\nreopened: #7\n"
    two = (("POST", "/comments"), ("PATCH", ""))
    assert red.world.steps[2:] == [f"{step} repos/{REPO}/issues/{n}{end}" for n in (5, 7) for step, end in two]
    expected = (
        f"#12 was reverted by #{PULL}.\n<!-- shipmill:reverted pull=#12 by=#{PULL} -->\n"
        f"Reopened: #12, which closed this, is being reverted in #{PULL}. "
        f"`test` failed on main@{red.repo.head[:7]} after it merged: {RUN}"
    )
    bodies = [write["body"]["body"] for write in red.github.sent() if write["method"] == "POST"]
    assert bodies == [marked(expected)] * 2
    assert {red.github.state["items"][n]["issue"]["state"] for n in "57"} == {"open"}


def test_s079_11_the_pair_is_the_one_triage_state_reads() -> None:
    assert reverted(marked(reverted_pair(RevertMark(12, 20)))) == RevertMark(12, 20)


def test_s079_11_an_open_or_not_planned_issue_is_left_alone(red: Red) -> None:
    assert red.open(11).json["reopened"] == [5]  # #6 is open, #8 closed as not planned
    assert red.on(6, 7, 8) == []


@pytest.mark.parametrize(
    ("login", "closed_at", "steps", "why"),
    [
        (BOT, "2026-12-20T12:00:00Z", 0, "closed again after the comment, so a person decided it"),
        (BOT, "2026-12-20T09:00:00Z", 1, "an earlier run posted the comment and didn't reopen it"),
        ("amy", "2026-12-20T09:00:00Z", 2, "a person's marker counts for nothing"),
    ],
)
def test_s079_11_an_issue_carrying_the_apps_marker_for_the_revert_gets_no_second_comment(
    red: Red, login: str, closed_at: str, steps: int, why: str
) -> None:
    said = comment(1, login, marked(f"{reverted_pair(RevertMark(12, PULL))}\nReopened"), at="2026-12-20T10:00:00Z")
    red.github.state["items"]["7"]["comments"].append(said)
    red.github.state["items"]["7"]["issue"]["closed_at"] = closed_at
    assert red.open().json["reopened"] == ([5, 7] if steps else [5])
    assert len(red.on(7)) == steps, why


# --- S-171-35, S-171-3: a failure between the writes, and the same command again --------------------


STEPS = ["the label", "the pull request", "#5's comment", "#5 reopened", "#7's comment", "#7 reopened"]


# proves: S-171-35
@pytest.mark.parametrize("landed", [False, True])
@pytest.mark.parametrize("at", range(len(STEPS)), ids=STEPS)
def test_s171_35_the_same_command_finishes_what_a_failed_run_left(red: Red, at: int, landed: bool) -> None:
    red.world.fail(at, "gh: HTTP 502", landed=landed)
    first = red.open()
    branch = f"revert/11-{red.repo.head[:7]}"
    if first.code:
        [refusal] = first.json["refusals"]
        assert refusal["code"] == "FAILED" and "run the same command again" in refusal["fix"]
        assert (URL in first.json["written"]) is (at > 1)
        if at < 2:
            assert f"the branch {branch} is pushed" in refusal["message"]
    else:
        assert (at, landed) == (1, True)  # the pull request a lost answer opened is found at once
    before = reverts(red.repo)
    assert red.open().code == 0
    assert red.repo.branches() == ["main", branch] and reverts(red.repo) == before
    held = red.github.state["items"]
    assert [number for number in held if "pull_request" in held[number]["issue"]] == [str(PULL)]
    for number in "57":
        assert held[number]["issue"]["state"] == "open"
        assert [reverted(said["body"]) for said in held[number]["comments"]] == [RevertMark(12, PULL)]


# proves: S-171-3, S-171-35
def test_3584_another_session_finishes_the_run_of_one_that_failed(red: Red) -> None:
    """The pull request keeps the origin lines of the session that opened it, as `spec open`'s does"""
    red.world.fail(4, "gh: HTTP 502")
    assert red.open().codes == ["FAILED"]
    first = red.pull["body"]
    assert f"Shipmill-Session: {SESSION}" in first
    red.world.environ["SHIPMILL_SESSION"] = SESSION.replace("0b9e", "1c8d")
    assert red.open().json["reopened"] == [7]
    held = red.github.state["items"]
    assert held[str(PULL)]["issue"]["body"] == first and red.pull["body"] == first
    for number in "57":
        assert held[number]["issue"]["state"] == "open"
        assert [reverted(said["body"]) for said in held[number]["comments"]] == [RevertMark(12, PULL)]


def test_3584_an_open_pull_request_with_another_title_is_refused_with_a_fix_that_ends_it(red: Red) -> None:
    red.open()
    red.github.state["items"][str(PULL)]["issue"]["title"] = "Another title"
    [refusal] = red.open().json["refusals"]
    assert f"already has an open pull request into main with another title or text: {URL}" in refusal["message"]
    assert refusal["fix"] == "edit that pull request, or close it and run this again"


def test_s171_35_a_third_run_says_the_revert_is_open_and_writes_nothing(red: Red) -> None:
    red.open()
    writes = len(red.github.writes)
    assert red.open(tty=True).out == f"already open: {URL}\n"
    assert len(red.github.writes) == writes


def test_s171_35_a_branch_that_holds_other_commits_is_refused(red: Red) -> None:
    branch = f"revert/11-{red.repo.head[:7]}"
    git(red.repo.root, "push", "-q", "origin", f"{red.repo.start}:refs/heads/{branch}")
    assert f"the branch {branch} with other commits" in red.refused()["BRANCH_TAKEN"]


def test_s171_35_a_revert_whose_pull_request_was_closed_isnt_opened_again(red: Red) -> None:
    red.open()
    red.github.state["items"][str(PULL)]["issue"]["state"] = "closed"
    red.github.writes.clear()
    assert f"whose pull request is closed: {URL}" in red.refused()["BRANCH_TAKEN"]


def test_s171_35_a_push_that_fails_writes_nothing(red: Red) -> None:
    hook = Path(Git(red.repo.root).run("remote", "get-url", "origin").strip()) / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    assert "git push of refs/heads/revert/11-" in red.refused()["FAILED"]


# --- S-171-8: what the last release wrote --------------------------------------------------------


KEPT = json.loads(FIXTURE.read_text(encoding="utf-8"))
REWORDED = {
    "another run": "the message no longer ends with `nothing was written`, which a refusal with no `written` says",
    "reopening fails": "S-171-3: `written` names what landed, and `fix` says a rerun finishes",
}


# proves: S-171-8, S-171-35
@pytest.mark.parametrize("run", KEPT["runs"], ids=lambda run: run["name"])
def test_s171_8_revert_open_writes_what_the_release_wrote(tmp_path: Path, run: dict[str, Any]) -> None:
    red = Red(tmp_path, KEPT["config"], {})
    red.github.state["fail"] = dict(run.get("fail", {}))
    done = red.world.run(*run["args"], tty=True)
    assert red.github.state["unknown"] == []
    assert not differences(run["writes"], red.github.sent())
    assert reverts(red.repo) == run["pushed"]
    assert done.code == run["code"]
    assert (run["name"] in REWORDED) is bool(done.code)
    if not done.code:
        assert done.out.splitlines() == run["answer"]["lines"]


# --- S-119-5: the pull request carries its origin lines ------------------------------------------


# proves: S-119-5
@pytest.mark.parametrize(
    ("environ", "more", "lines"),
    [
        ({}, ("--session", SESSION), f"Shipmill-Session: {SESSION}\nShipmill-Origin: steered"),
        ({}, ("--session", "none"), "Shipmill-Session: none\nShipmill-Origin: hand"),
        (IN_GATE, (), f"Shipmill-Session: {SESSION}\nShipmill-Origin: gate"),
    ],
)
def test_s119_5_the_body_ends_with_the_origin_lines(
    tmp_path: Path, environ: dict[str, str], more: tuple[str, ...], lines: str
) -> None:
    red = Red(tmp_path, environ=environ)
    assert red.open(more=more).code == 0
    body = red.pull["body"]
    assert f"this pull request's head\n\n{lines}\n" in body
    assert is_revert(body) and repairs_of(body) == [RUN]


@pytest.mark.parametrize(
    ("environ", "more", "said"),
    [
        ({}, (), "it needs --session outside a session shipmill gate started"),
        (IN_GATE, ("--session", SESSION), "--session is given in a session shipmill gate started"),
        ({}, ("--session", "12345"), "--session '12345' is no session id"),
    ],
)
def test_s119_5_a_missing_or_misplaced_session_is_refused_before_any_read(
    tmp_path: Path, environ: dict[str, str], more: tuple[str, ...], said: str
) -> None:
    red = Red(tmp_path, environ=environ)
    assert f"shipmill revert open is refused: {said}" in red.refused(more=more)["ORIGIN_SESSION"]
    assert red.github.state["calls"] == []
