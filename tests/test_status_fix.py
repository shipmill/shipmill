"""Spec 011: every STUCK and WAITS ON YOU reason `shipmill status` gives carries a fix, and
a fix is an exact command or the decision to make"""

import dataclasses
import datetime as dt
import json
import shlex
import subprocess
from pathlib import Path

import pytest

from shipmill import UVX
from shipmill.commands.factory import config_of
from shipmill.commands.status import read_pulls
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.gate.launchd_job import label
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.gate.status_report import On, Report, StatusVerdict, StepAction, WorkKind, YourStep
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.item import MergeState
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.version import Version
from shipmill.forge.gh_call import GH_PAUSE
from shipmill.forge.landing_branch import landing_branch, read_branch
from shipmill.host.gate_checkout import read_main
from shipmill.host.git import Git
from shipmill.ops.host_checks import Reason, cli_update
from shipmill.ops.status_report import CLASS_ROWS, PLACES, Facts, Issue, Place, Pull, Row, report
from shipmill.store import gate_job
from tests.status_said import lines, notices, problems, steps
from tests.test_status_picture import (
    AGENTS,
    FILES,
    NO_PRS,
    NOW,
    OBSERVE,
    REPO,
    URL,
    facts,
    gate,
    job,
    shipmill_line,
)

FIX = "      fix: "
TRIAGE_PRS = f"/shipmill:github-pr-triage {REPO}"
LAND = f'set land = "propose" or "act" in [autonomy], or land it by hand: {TRIAGE_PRS}'  # S-040-11
NO_GATE = f"add [agents] to .github/shipmill.toml for a gate to land them, or land it by hand: {TRIAGE_PRS}"


def row(state: str) -> Row:
    detail = "#3" if state == "UPSTREAM_ASKED" else "#3 x"  # its detail is the reports that ask, each a reference
    return Row(state, "#3", detail, False, named=(3,))


def placed(place: Place) -> list[str]:
    return [state for state, (found, _) in PLACES.items() if found is place]


def fixes(found: Report) -> list[str | None]:
    """The fix of each problem, then the step of each item that waits on the maintainer"""
    return [*(p.fix for p in found.machinery.problems), *(s.step for s in found.waits_on_you.items)]


def notice_fixes(found: Report) -> list[str | None]:
    return [n.fix for n in found.machinery.notices]


OPEN_PULL = Pull(8, False, MergeState.CLEAN, "main")
TO_LAND = Row("PRS_OPEN", REPO, "#8", False, named=(8,))


EVERY_REASON = [
    *(facts(row(s)) for s in placed(Place.PROBLEM)),
    *(facts(row(s)) for s in placed(Place.YOURS)),
    *(facts(row(s)) for s in ("HOLD", "PLAN_OPEN", *CLASS_ROWS)),
    facts(row("UNTRUSTED"), issues=[Issue(3, "UNTRUSTED")]),
    facts(gate=gate(job=job(last_exit="2"))),
    facts(gate=gate(job=job(last_run=NOW - dt.timedelta(hours=1)))),
    facts(gate=gate(job=job(last="shipmill: the gate needs a clean checkout", failed=True))),
    facts(gate=gate(job=job(last="WAITING: session s1 waits on you: claude attach s1"))),
    facts(gate=gate(job=None)),
    facts(gate=gate(app=None, app_error="the App isn't installed")),
    facts(gate=gate(agents=dataclasses.replace(AGENTS, app_id=None), app=None)),
    facts(issues=[Issue(6, "NEEDS_DECISION")]),
    facts(Row("NEEDS_DECISION", REPO, "#9", False, named=(9,)), pulls=[Pull(9, False, MergeState.CLEAN, "main")]),
    facts(TO_LAND, pulls=[OPEN_PULL], autonomy=OBSERVE),
    facts(TO_LAND, pulls=[OPEN_PULL], gate=gate(agents=None)),
    facts(
        Row("PRS_PARKED", REPO, "TO_MERGE #8", False, to_merge=(8,)),
        pulls=[Pull(8, False, MergeState.CLEAN, "main", ready=True)],
    ),
]


@pytest.mark.parametrize("found", EVERY_REASON)
def test_s011_12_every_stuck_or_waiting_reason_has_a_fix_the_summary_shows(found: Facts) -> None:
    done = report(found)
    assert done.verdict in (StatusVerdict.STUCK, StatusVerdict.WAITS_ON_YOU)
    text = lines(found)
    for problem in done.machinery.problems:
        assert problem.fix is not None and problem.fix.strip(), problem
        assert f"{FIX}{problem.fix}" in text
    for step in done.waits_on_you.items:
        assert step.step.strip(), step
        assert any(line.startswith(f"      {step.step}") for line in text)


def test_s011_12_a_reason_without_a_fix_cant_be_built() -> None:
    with pytest.raises(ValueError, match="without a fix"):
        Reason("the gate is down", " ")
    with pytest.raises(ValueError, match="a step the maintainer takes says how"):
        YourStep(ItemRef(REPO, 3), None, StepAction.DO, " ")


def test_s011_12_each_item_with_its_own_fix_shows_it_after_that_item() -> None:
    holds = (
        Row("HOLD", "#3", "freeze", False, fix=f"gh issue close 3 -R {REPO}"),
        Row("HOLD", "#4", "freeze", False, fix=f"gh issue close 4 -R {REPO}"),
    )
    text = lines(facts(*holds))
    at = text.index(f"    lift hold: {URL}/issues/3")
    assert text[at + 1 : at + 4] == [
        f"      gh issue close 3 -R {REPO}",
        f"    lift hold: {URL}/issues/4",
        f"      gh issue close 4 -R {REPO}",
    ]


def test_s011_12_a_row_under_other_shows_its_fix_and_rows_read_the_fix_field() -> None:
    printed = [
        {"state": "WORKTREE_STALE", "subject": "/w", "detail": "kept 9 days", "agent": False, "fix": "git -C /w log"},
        {"state": "BOT_OK", "subject": "rc", "detail": "", "agent": False, "fix": None},
    ]
    rows = [WatchRow.of(r) for r in printed]
    assert [r.fix for r in rows] == ["git -C /w log", None]
    text = lines(facts(*rows))
    at = text.index("    notice: the watch reports WORKTREE_STALE: /w kept 9 days")
    assert text[at + 1] == f"{FIX}git -C /w log"


def test_s011_12_a_stuck_row_takes_the_watchs_fix_or_names_the_watch_without_one() -> None:
    url = f"{URL}/actions/runs/12"
    failed = Row("BOT_FAILED", "stable", f"failure: {url}", True, fix=f"gh run rerun 12 --failed -R {REPO}", run=url)
    text = lines(facts(failed))
    at = text.index(f"    problem: the release run failed: stable failure: {url}")
    assert text[at + 1] == f"{FIX}gh run rerun 12 --failed -R {REPO}"
    bare = report(facts(dataclasses.replace(failed, fix=None)))
    assert fixes(bare) == [f"/shipmill:github-ship-watch {REPO}"]


def test_s011_13_a_pull_request_carries_the_landing_fix_only_when_no_gate_lands() -> None:
    off = report(facts(TO_LAND, pulls=[OPEN_PULL], autonomy=OBSERVE))
    assert steps(off) == [("merge", f"{REPO}#8", LAND)] and off.next.total == 0
    on = report(facts(TO_LAND, pulls=[OPEN_PULL], gate=gate(agents=NO_PRS)))  # prs is never read
    assert steps(on) == []
    assert [(str(w.ref), w.kind) for w in on.next.items] == [(f"{REPO}#8", WorkKind.LAND)]
    assert steps(report(facts(autonomy=OBSERVE))) == []
    bare = report(facts(TO_LAND, pulls=[OPEN_PULL], gate=gate(agents=None)))
    assert steps(bare) == [("merge", f"{REPO}#8", NO_GATE)]


@pytest.mark.parametrize(
    ("changed", "fix"),
    [
        (gate(job=job(last_run=NOW - dt.timedelta(hours=1))), f"launchctl kickstart gui/501/{label(REPO)}"),
        (gate(job=job(last_exit="2")), "tail -n 50 /u/gate.log"),
        (gate(job=job(last="shipmill: the gate needs a clean checkout", failed=True)), "tail -n 50 /u/gate.log"),
        (gate(job=job(last="WAITING: session s1 waits on you: claude attach s1")), "claude attach s1"),
        (gate(job=None), f"shipmill launchd {REPO}"),
        (gate(app=None, app_error="the App isn't installed"), f"shipmill app-install {REPO}"),
        (
            gate(agents=dataclasses.replace(AGENTS, app_id=None), app=None),
            "shipmill app-create, then set app_id under [agents] in .github/shipmill.toml (shipmill-setup's App step)",
        ),
    ],
)
def test_s011_14_each_gate_problem_has_its_fix(changed: object, fix: str) -> None:
    found = facts(gate=changed)
    assert fix in fixes(report(found))
    assert any(fix in line for line in lines(found))


USER_FIX = "claude plugin marketplace update shipmill && claude plugin update shipmill@shipmill --scope user"


def test_s031_15_a_lagging_install_is_a_row_with_its_fix_and_no_gate_pause() -> None:
    # spec 031: the install a session loads lags, which the gate reports and starts sessions on
    outdated = Row("SHIPMILL_OUTDATED", "plugin user", f"0.25.0, latest v0.26.0; {USER_FIX}", False, fix=USER_FIX)
    found = facts(outdated)
    said = report(found)
    assert (said.verdict, fixes(said)) == (StatusVerdict.IDLE, [])  # S-009-39: a notice
    ((what, fix),) = [(n.what, n.fix) for n in said.machinery.notices]
    assert "plugin user: 0.25.0, latest v0.26.0" in what and fix == USER_FIX
    text = lines(found)
    assert shipmill_line(found) == f"  shipmill       0.26.0, update available: {USER_FIX}"
    assert not any("no session" in line or "paused" in line for line in text)
    # an older gate's last PLUGIN_STALE line no longer reads as a pause
    stale = "PLUGIN_STALE: a session here would load shipmill@shipmill 0.48.0 (user scope)"
    assert not any("paused" in line for line in lines(facts(gate=gate(job=job(last=stale)))))


def test_s031_16_status_names_the_unloaded_install_with_the_entry_to_delete() -> None:
    fix = (
        'delete the entry with "projectPath": "/w/r/tmp/shipmill-gate" under "shipmill@shipmill"'
        " in ~/.claude/plugins/installed_plugins.json"
    )
    detail = f"0.25.0, keyed on the gate's linked worktree /w/r/tmp/shipmill-gate, which no session loads; {fix}"
    found = facts(Row("SHIPMILL_OUTDATED", "plugin local", detail, False, fix=fix))
    assert notice_fixes(report(found)) == [fix]
    assert shipmill_line(found) == f"  shipmill       0.26.0, update available: {fix}"


@pytest.mark.parametrize(
    "fix", ["uv tool upgrade shipmill", "uvx shipmill@latest --repo /w/r/tmp/shipmill-gate launchd acme/web"]
)
def test_s031_17_status_reports_the_gates_lagging_cli_with_its_fix(fix: str) -> None:
    lagging = facts(gate=gate(cli=GateCli(Version.parse("0.25.0"), fix)))
    found = report(lagging)
    assert [(n.what, n.fix) for n in found.machinery.notices] == [
        ("the gate's CLI, shipmill 0.25.0, lags the latest release 0.26.0", fix)
    ]
    assert found.verdict is StatusVerdict.IDLE
    assert shipmill_line(lagging) == f"  shipmill       0.26.0, gate 0.25.0, update available: {fix}"
    current = facts(gate=gate(cli=GateCli(Version.parse("0.26.0"), fix)))
    assert notices(report(current)) == [] and shipmill_line(current).endswith("up to date")


def test_597_status_reports_a_current_gate_on_v0_with_its_rewrite() -> None:
    """#597: a job on the @v0 git source runs the newest commit, so it never lags, yet it runs a
    git tag rather than the release PyPI serves; status names the rewrite as for a lagging CLI"""
    fix = "uvx shipmill@latest --repo /w/r/tmp/shipmill-gate launchd acme/web"
    floating = facts(
        gate=gate(cli=GateCli(Version.parse("0.26.0"), fix, "git+https://github.com/shipmill/shipmill@v0"))
    )
    assert notice_fixes(report(floating)) == [fix]
    assert shipmill_line(floating) == f"  shipmill       0.26.0, gate 0.26.0 on @v0, update available: {fix}"


@pytest.mark.parametrize("last", ["HOOKS_FAILED: uv isn't on PATH", "PAUSED: hooks_failed: uv isn't on PATH"])
def test_s026_16_a_log_an_older_release_ended_on_the_hooks_self_test_still_reads(last: str) -> None:
    """The next tick writes its own line, so status says nothing of its own about this one"""
    found = report(facts(gate=gate(job=job(last=last))))
    assert (found.verdict, problems(found), steps(found), notices(found)) == (StatusVerdict.IDLE, [], [], [])


def test_a_gate_paused_on_a_failed_claude_login_waits_on_you_with_the_login() -> None:
    # #500: an expired Claude Code login; the gate starts no session until it can authenticate
    last = (
        "CLAUDE_AUTH: Claude Code can't authenticate on this host (claude auth status says not logged in):"
        " no session starts; fix: claude auth login"
    )
    found = report(facts(gate=gate(job=job(last=last))))
    assert found.verdict is StatusVerdict.WAITS_ON_YOU
    ((kind, about, step),) = steps(found)
    assert (kind, step) == ("do", "claude auth login")
    assert about.startswith(f"the gate: {last.partition('; fix: ')[0]}")
    assert gate_job.DECISION.match(last) is not None


def test_s031_32_a_gate_without_the_plugin_waits_on_you_with_the_install() -> None:
    fix = "claude plugin install shipmill@shipmill --scope user"
    last = f"PLUGIN_MISSING: no shipmill@shipmill install applies to /w: no headless session starts; fix: {fix}"
    found = report(facts(gate=gate(job=job(last=last))))
    assert found.verdict is StatusVerdict.WAITS_ON_YOU
    ((kind, about, step),) = steps(found)
    assert (kind, step) == ("do", fix)
    assert about.startswith(f"the gate: {last.partition('; fix: ')[0]}")


def test_2497_status_reads_no_pypi_hold_from_the_gates_last_line() -> None:
    # D-164: no tick decides PYPI_WAIT, so status has no paused row for one; a launching tick says nothing
    launched = report(facts(gate=gate(job=job(last="LAUNCH: work found; session s2 started"))))
    assert (problems(launched), steps(launched), notices(launched)) == ([], [], [])


def test_a_gate_without_claude_on_its_path_names_the_install_not_the_login() -> None:
    last = (
        "CLAUDE_AUTH: Claude Code can't authenticate on this host (claude isn't on PATH):"
        " no session starts; fix: install claude, then rerun shipmill launchd"
    )
    found = facts(gate=gate(job=job(last=last)))
    assert fixes(report(found)) == ["install claude, then rerun shipmill launchd"]


@pytest.mark.parametrize(
    ("tail", "fix"),
    [
        ("; fix: claude auth login", "claude auth login"),
        ("; fix: tail -n 20 /u/state/sessions/0b8f.log", "tail -n 20 /u/state/sessions/0b8f.log"),
        ("; fix: claude logs 0b8f", "claude logs 0b8f"),  # an interactive session leaves no log
        ("; its log's last line: '; fix: claude logs x'", "tail -n 50 /u/gate.log"),
        ("; its log's last line: '; fix: rm -rf ~'", "tail -n 50 /u/gate.log"),  # not the gate's own fix
    ],
)
def test_a_gate_whose_sessions_end_dead_is_stuck_with_the_fix(tail: str, fix: str) -> None:
    # #500: sessions that die in a second read as one failure, not LAUNCH after LAUNCH
    last = f"SESSION_DEAD: session 0b8f ended 1 s after its launch, 3 in a row since 2026-10-20T10:05+00:00{tail}"
    found = report(facts(gate=gate(job=job(last=last))))
    assert found.verdict is StatusVerdict.STUCK
    ((what, shown),) = [(p.what, p.fix) for p in found.machinery.problems]
    assert shown == fix and what.startswith(f"the gate: {last.partition('; ')[0]}")


def test_s011_14_an_unchanged_tick_is_no_gate_problem_and_has_no_fix() -> None:
    """Amended by #4028: a wait for a retry is a wait, so no `claude --resume <id>` fix"""
    last = "UNCHANGED: same findings as session s1; retried after 2026-10-08T09:00"
    found = facts(gate=gate(job=job(last=last)))
    said = report(found)
    assert (said.verdict, problems(said), fixes(said)) == (StatusVerdict.IDLE, [], [])
    assert not any("claude --resume" in line for line in lines(found))


def test_s011_14_a_job_without_a_log_points_at_launchd() -> None:
    no_log = dataclasses.replace(FILES, log=None)
    found = report(facts(gate=gate(job=job(last_exit="2", files=no_log))))
    assert fixes(found) == [f"launchctl print gui/501/{label(REPO)}"]


def test_s011_15_an_outdated_cli_names_the_form_installed() -> None:
    assert cli_update("shipmill") == "uv tool upgrade shipmill"
    assert cli_update(UVX) == "uv tool install shipmill"
    tool = facts(cli="0.25.0")
    assert notice_fixes(report(tool)) == ["uv tool upgrade shipmill"]
    assert shipmill_line(tool).endswith("update available: uv tool upgrade shipmill")
    uvx = dataclasses.replace(tool, command=UVX)
    assert notice_fixes(report(uvx)) == ["uv tool install shipmill"]
    assert shipmill_line(uvx).endswith("update available: uv tool install shipmill")


def test_s011_16_the_repo_line_pulls_in_the_checkout_named() -> None:
    behind = facts(main=Main("main", "a" * 40, "b" * 40, 0, 3, True), checkout=Path("/src/my web"))
    assert notices(report(behind)) == ["the checkout's main is 3 behind"]
    assert notice_fixes(report(behind)) == ["git -C '/src/my web' pull --ff-only"]


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True
    )


def test_s011_16_the_repo_lines_fix_catches_up_off_the_default_branch_too(tmp_path: Path) -> None:
    """Regression: with another branch checked out, `git pull --ff-only` pulls that branch (or
    fails without an upstream) and leaves the default branch behind; the fix must catch it up"""
    origin, pusher, work = tmp_path / "origin.git", tmp_path / "pusher", tmp_path / "work"
    _git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    _git("clone", "-q", str(origin), str(pusher), cwd=tmp_path)
    _git("commit", "-q", "--allow-empty", "-m", "one", cwd=pusher)
    _git("push", "-q", "origin", "main", cwd=pusher)
    _git("clone", "-q", str(origin), str(work), cwd=tmp_path)
    _git("switch", "-q", "-c", "feat/x", cwd=work)
    _git("commit", "-q", "--allow-empty", "-m", "two", cwd=pusher)
    _git("push", "-q", "origin", "main", cwd=pusher)
    _git("fetch", "-q", "origin", cwd=work)
    main = read_main(Git(work), "main")
    assert main.behind == 1
    (fix,) = notice_fixes(report(facts(main=main, checkout=work)))
    assert fix is not None
    subprocess.run(shlex.split(fix), check=True, capture_output=True)
    assert read_main(Git(work), "main").behind == 0, fix


def test_s009_17_694_the_repo_line_reads_the_policys_branch_not_an_older_github_default(tmp_path: Path) -> None:
    """#694: GitHub's default branch is an old, diverged master the checkout never follows; the
    config names v1, so status reads v1, in sync, and asks GitHub nothing"""
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    _git("init", "-q", "--bare", "-b", "master", str(origin), cwd=tmp_path)
    _git("clone", "-q", str(origin), str(work), cwd=tmp_path)
    _git("commit", "-q", "--allow-empty", "-m", "one", cwd=work)
    _git("push", "-q", "origin", "master", cwd=work)
    _git("switch", "-q", "-c", "v1", cwd=work)
    (work / ".github").mkdir()
    (work / ".github" / "shipmill.toml").write_text('name = "demo"\nmode = "off"\nbranch = "v1"\n', encoding="utf-8")
    _git("add", ".github", cwd=work)
    _git("commit", "-q", "-m", "config", cwd=work)
    _git("push", "-q", "-u", "origin", "v1", cwd=work)
    _git("switch", "-q", "master", cwd=work)
    _git("commit", "-q", "--allow-empty", "-m", "old work", cwd=work)
    _git("push", "-q", "origin", "master", cwd=work)
    _git("reset", "-q", "--hard", "HEAD~1", cwd=work)  # local master behind origin's
    _git("switch", "-q", "v1", cwd=work)
    never = GhAnswers()
    branch = landing_branch(REPO, config_of(work).settings, never)
    assert (branch, never.ran) == ("v1", [])
    main = read_main(Git(work), branch)
    assert main.branch == "v1" and notices(report(facts(main=main, checkout=work))) == []
    gh = GhAnswers((0, "master\n", ""))
    (work / ".github" / "shipmill.toml").write_text(
        'name = "demo"\nmode = "off"\n', encoding="utf-8"
    )  # no branch: GitHub's
    assert landing_branch(REPO, config_of(work).settings, gh) == "master"
    (fix,) = notice_fixes(report(facts(main=read_main(Git(work), "master"), checkout=work)))
    assert fix is not None and "fetch origin master:master" in fix


class GhAnswers:
    """Each gh call's (exit, stdout, stderr), in order, as status's injected runner"""

    def __init__(self, *answers: tuple[int, str, str]) -> None:
        self.answers = list(answers)
        self.ran: list[list[str]] = []
        self.paused: list[float] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.ran.append(cmd)
        code, out, err = self.answers.pop(0)
        return subprocess.CompletedProcess(cmd, code, out, err)

    def pause(self, seconds: float) -> None:
        self.paused.append(seconds)


BAD_GATEWAY = "HTTP 502: Bad Gateway (https://api.github.com/graphql)"


@pytest.mark.parametrize("read", ["pulls", "branch"])
def test_s011_11_status_reruns_a_transient_gh_read_once(read: str) -> None:
    out = "[]" if read == "pulls" else "main\n"
    answers = GhAnswers((1, "", BAD_GATEWAY), (0, out, ""))
    got = read_pulls(REPO, answers, answers.pause) if read == "pulls" else read_branch(REPO, answers, answers.pause)
    assert got == ([] if read == "pulls" else "main")
    assert len(answers.ran) == 2 and answers.ran[0] == answers.ran[1]
    assert answers.paused == [GH_PAUSE]


@pytest.mark.parametrize("read", ["pulls", "branch"])
def test_s011_11_status_says_rerun_after_a_second_transient_failure(read: str) -> None:
    answers = GhAnswers((1, "", BAD_GATEWAY), (1, "", "read: connection reset by peer"))
    with pytest.raises(ShipmillError, match=r"connection reset by peer; transient GitHub API error: rerun$"):
        read_pulls(REPO, answers, answers.pause) if read == "pulls" else read_branch(REPO, answers, answers.pause)
    assert len(answers.ran) == 2


@pytest.mark.parametrize(
    "error", ["HTTP 401: Bad credentials (https://api.github.com/graphql)", "gh: Not Found (HTTP 404)"]
)
def test_s011_11_status_never_reruns_an_auth_or_not_found_failure(error: str) -> None:
    answers = GhAnswers((1, "", error))
    with pytest.raises(ShipmillError) as failed:
        read_branch(REPO, answers, answers.pause)
    assert (len(answers.ran), answers.paused) == (1, [])
    assert "transient" not in str(failed.value)


def test_s011_17_the_pull_request_read_asks_for_the_merge_state() -> None:
    seen: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        out = [{"number": 8, "isDraft": False, "mergeStateStatus": "BEHIND", "baseRefName": "main", "labels": []}]
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    assert read_pulls(REPO, run) == [Pull(8, False, MergeState.BEHIND, "main")]
    assert (
        "number,title,body,isDraft,mergeStateStatus,baseRefName,labels,headRefName,isCrossRepository" in seen[0]
    )  # spec 130


def waits(found: Report) -> list[tuple[int, On, str | None]]:
    return [(w.ref.number, w.on, w.waits_for) for w in found.waits_on_others.items]


def test_s011_18_in_progress_names_its_pull_requests_and_parked_says_why() -> None:
    five, seven = ItemRef(REPO, 5), ItemRef("other/lib", 7)
    issues = [
        Issue(389, "IN_PROGRESS", "#409:open #410:merged(part) #411:open(part)"),
        Issue(31, "BLOCKED", "other/lib#7:open", blocked_by=(seven,)),
        Issue(30, "BLOCKED", "acme/web#5:open", blocked_by=(five,)),
        Issue(29, "BLOCKED", "acme/web#5:open other/lib#7:closed", blocked_by=(five,)),
        Issue(28, "BLOCKED", "labelled blocked"),
        Issue(27, "POSTPONED"),
        Issue(26, "TRIAGED"),
    ]
    assert waits(report(facts(issues=issues))) == [
        (389, On.ITEM, f"{REPO}#409"),
        (31, On.UPSTREAM, "other/lib#7"),
        (30, On.ITEM, f"{REPO}#5"),
        (29, On.ITEM, f"{REPO}#5"),
        (28, On.PERSON_TAKES_UP, None),
        (27, On.TIME, "the next stable release"),
        (26, On.PERSON_TAKES_UP, None),
    ]


def test_a_parked_issues_native_marks_and_parent_progress_read_plainly() -> None:
    # triage_state.py's note marks a forge-only hold (native) and a sub-issue (child), and
    # a parent's starts with its children's progress (#340)
    two, five = ItemRef(REPO, 2), ItemRef(REPO, 5)
    issues = [
        Issue(31, "BLOCKED", "children 1/2 closed acme/web#4:closed(child) acme/web#5:open(child)", sub_issues=(five,)),
        Issue(32, "BLOCKED", "acme/web#2:open other/lib#7:not_planned(native)", blocked_by=(two,)),
    ]
    assert waits(report(facts(issues=issues))) == [(32, On.ITEM, f"{REPO}#2"), (31, On.ITEM, f"{REPO}#5")]
    text = lines(facts(issues=issues))
    assert f"    {URL}/issues/31 waits on item {REPO}#5" in text
    assert not any(mark in line for line in text for mark in ("(child)", "(native)", ":open"))


def test_s011_18_no_title_reaches_the_summary() -> None:
    marker = "MARKER-TITLE"
    printed = [
        {"number": 3, "state": "IN_PROGRESS", "title": marker, "note": "#9:open"},
        {"number": 4, "state": "BLOCKED", "title": marker, "note": "labelled blocked"},
        {"number": 5, "state": "NEEDS_DECISION", "title": marker, "note": ""},
    ]
    issues = parse_issues("".join(json.dumps(r) + "\n" for r in printed))
    row = Row("PRS_OPEN", REPO, "#9", False, named=(9,))
    found = facts(row, issues=issues, pulls=[Pull(9, True, MergeState.BEHIND, "main")])
    assert not any(marker in line for line in lines(found))
    done = report(found)
    assert not any(marker in str(fix) for fix in fixes(done)) and marker not in done.summary
    assert [s.title for s in done.waits_on_you.items] == [marker]  # a field of the JSON alone (D-16)
