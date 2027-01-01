"""Spec 044: `shipmill factory` reports this host's machinery, each check on its own, and
`shipmill status` keeps to the pipeline with one `machinery` part"""

import dataclasses
import datetime as dt
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import factory
from shipmill.commands.factory import Factory, Worktrees, worktrees_check
from shipmill.commands.factory import Reads as FactoryReads
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.launchd_job import label
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.gate.status_report import StatusVerdict
from shipmill.domain.gate.worktrees import Judged, Worktree
from shipmill.domain.gate.worktrees import TreeVerdict as Kept
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.release.version import Version
from shipmill.ops.host_checks import Check
from shipmill.ops.status_report import PLACES, Row, host_checks, report
from shipmill.policy.gate_job import Gate
from shipmill.present.render import json_of
from shipmill.views.base import View
from tests import test_app
from tests.status_said import lines, notices, problems, steps
from tests.test_s169_status import Reads, shipmill
from tests.test_s169_status import host as new_host
from tests.test_status_picture import (
    AGENTS,
    GATE,
    NOW,
    REPO,
    SHA,
    VERSION,
    app_checkout,
    app_host,
    checked,
    facts,
    gate,
    gate_at,
    identity,
    job,
    no_login,
)

CHECKOUT = Path("/src/web")
IN_SYNC = Main("main", SHA, SHA, 0, 0, True)
LABELS = ["gate", "sessions", "github app", "shipmill", "checkout", "worktrees", "prune"]  # prune: spec 045
STATUS_LABELS = [c for c in LABELS if c != "worktrees"]
SESSION = Row("AGENT_SESSION", "s1", "gate busy, started 1 min ago: shipmill acme/web", False, who="gate", doing="busy")


def tree(path: str, verdict: Kept, reason: str | None, hours: int | None) -> Judged:
    return Judged(Worktree(Path("/src/web") / path, SHA, None), path, None, hours, verdict, reason)


CLEAN = Worktrees([tree(".", Kept.KEPT, "main checkout", None)], CHECKOUT, "main")


def fake_host(
    found: Gate = GATE,
    rows: Sequence[Row] = (VERSION,),
    sessions: Sequence[Row] = (SESSION,),
    main: Main = IN_SYNC,
    trees: Worktrees = CLEAN,
) -> FactoryReads:
    return FactoryReads(
        gate=lambda: found,
        gate_cli=lambda: None,
        rows=lambda section: sessions if section == "sessions" else rows,
        main=lambda: main,
        worktrees=lambda: trees,
        prune=lambda: None,
    )


def run_checks(found: FactoryReads) -> list[Check]:
    return factory.checks(REPO, found, "0.26.0", CHECKOUT, NOW, "shipmill")


def answer(found: Sequence[Check]) -> Factory:
    return factory.answered(REPO, found, ())


def text_of(found: Sequence[Check]) -> str:
    """What the view prints on a terminal"""
    return "\n".join(answer(found).lines)


def exit_code(found: Sequence[Check]) -> int:
    return View.of(answer(found)).exit_code(answer(found))


def label_of(line: str) -> str:
    return line[2:16].strip()


def test_s044_1_status_prints_one_machinery_line_last_and_no_gate_app_or_shipmill_line() -> None:
    for found in (facts(), facts(gate=gate(agents=None))):
        shown = lines(found)
        assert shown[-2:] == ["  releases: ok", "  machinery: ok"]
        for moved in ("gate", "github app", "shipmill", "claude auth"):
            assert not any(line.strip().startswith(moved) for line in shown[1:])


def test_s044_2_the_machinery_reads_ok_or_each_problem_with_its_fix() -> None:
    assert report(facts()).machinery.ok
    two = facts(gate=gate(job=job(last_exit="2"), app=None, app_error="the App isn't installed"))
    shown = lines(two)
    assert not report(two).machinery.ok
    assert shown[shown.index("  machinery: stuck") :] == [
        "  machinery: stuck",
        "    problem: the gate's last run exited 2",
        "      fix: tail -n 50 /u/gate.log",
        "    problem: the App check fails: the App isn't installed",
        "      fix: shipmill app-install acme/web",
    ]
    # the worktrees are never among status's checks
    assert [c.check for c in host_checks(facts())] == STATUS_LABELS


@pytest.mark.parametrize(
    ("changed", "verdict"),
    [
        (gate(job=job(loaded=False)), StatusVerdict.IDLE),  # #2592: an unloaded gate is off, the maintainer's choice
        (gate(job=job(last_run=NOW - dt.timedelta(hours=1))), StatusVerdict.STUCK),
        (gate(job=None), StatusVerdict.WAITS_ON_YOU),  # no job on this Mac waits on you
        (gate(app=None, app_error="the App isn't installed"), StatusVerdict.STUCK),  # S-009-4
        (gate(app=None, app_key=Path("/k.pem")), StatusVerdict.IDLE),  # a key missing here is no reason
        (gate(agents=dataclasses.replace(AGENTS, app_id=None), app=None), StatusVerdict.WAITS_ON_YOU),  # S-009-5
        (gate(job=job(last="WAITING: session s waits on you: claude attach s")), StatusVerdict.WAITS_ON_YOU),
        (gate(launchd=False, job=None), StatusVerdict.IDLE),
        (
            gate(cli=GateCli(Version.parse("0.25.0"), "uv tool upgrade shipmill")),
            StatusVerdict.IDLE,
        ),  # S-009-39: a notice
    ],
)
def test_s044_3_the_verdict_is_spec_009s_read_through_the_factory_checks(changed: Gate, verdict: StatusVerdict) -> None:
    found = facts(gate=changed)
    done = report(found)
    assert done.verdict is verdict
    checks = host_checks(found)
    assert [p.fix for p in done.machinery.problems] == [r.fix for c in checks for r in c.stuck]
    # what waits on the maintainer is a step, save a newer release, the shipmill check's, which is a notice
    yours = [r.fix for c in checks if c.check != "shipmill" for r in c.yours]
    assert [step for _, _, step in steps(done)] == yours
    newer = [r.fix for c in checks if c.check == "shipmill" for r in c.yours]
    assert [n.fix for n in done.machinery.notices if n.fix is not None] == newer
    outdated = report(facts(cli="0.25.0"))
    assert (outdated.verdict, notices(outdated)) == (
        StatusVerdict.IDLE,
        ["the shipmill CLI 0.25.0 is older than v0.26.0"],
    )


PICTURE = ("running", "waits on you", "waits on others", "next", "goals", "last landed", "releases", "machinery")
TO_TRIAGE = f"    triage: https://github.com/{test_app.REPO}/issues/4"
NEW_ISSUE = TriageRow(4, "NEW", "t", "", 2, 1, "agent", "triage")
BOT_OK = {"state": "BOT_OK", "subject": test_app.REPO, "detail": "release.yml ok", "agent": False, "fix": None}
VERSION_ROW = VERSION  # #3818: the watch's row, with what its detail says


def test_s044_4_a_check_that_fails_to_run_is_stuck_and_the_report_goes_on(tmp_path: Path) -> None:
    root, home = app_checkout(tmp_path, app_id=False)
    plist = home / "Library" / "LaunchAgents" / f"{label(test_app.REPO)}.plist"
    plist.parent.mkdir(parents=True)
    plist.write_text("not a plist\n", encoding="utf-8")
    reads = Reads((BOT_OK, VERSION_ROW), issues=(NEW_ISSUE,))
    ran = shipmill(new_host(tmp_path, reads, home=home, platform="darwin"), "--repo", str(root), "status", "--text")
    assert ran.code == 1
    assert ran.out.startswith(f"{test_app.REPO} (https://github.com/{test_app.REPO}): STUCK\n")
    shown = ran.out.splitlines()
    (problem,) = [line for line in shown if line.startswith("    problem: ")]
    assert problem.startswith("    problem: the factory check gate failed to run: ")
    assert "    do: the gate has no App: sessions write as your gh login" in shown  # the other checks still ran
    for part in PICTURE:
        assert any(line.startswith(f"  {part}: ") for line in shown), part
    assert TO_TRIAGE in shown


@pytest.mark.parametrize(
    ("section", "error"),
    [
        ("sessions", "claude agents --json printed no JSON: Expecting value"),
        ("shipmill", "claude plugin list --json printed no JSON: Expecting value"),
    ],
)
def test_s044_4_a_failed_host_section_read_is_its_checks_error_and_the_report_goes_on(
    tmp_path: Path, section: str, error: str
) -> None:
    root, home = app_checkout(tmp_path)  # with the App and its key: off a Mac every other check passes
    sections: dict[str, Sequence[Mapping[str, object]] | Exception] = {"shipmill": [VERSION_ROW]}
    reads = Reads((BOT_OK,), {**sections, section: ShipmillError(error)}, issues=(NEW_ISSUE,))
    ran = shipmill(app_host(tmp_path, home, reads, identity, no_login), "--repo", str(root), "status", "--text")
    assert ran.code == 1
    assert ran.out.startswith(f"{test_app.REPO} (https://github.com/{test_app.REPO}): STUCK\n")
    shown = ran.out.splitlines()
    (at,) = [i for i, line in enumerate(shown) if line.startswith("    problem: ")]
    assert shown[at] == f"    problem: the factory check {section} failed to run: {error}"
    assert shown[at + 1].startswith("      fix: ") and shown[at + 1].endswith(" factory")
    for part in PICTURE:
        assert any(line.startswith(f"  {part}: ") for line in shown), part
    assert TO_TRIAGE in shown
    # the full run leaves the host's rows to the sections, each read once on its own
    report_read, *read = reads.asked
    assert report_read.no_host and [a.host for a in read] == ["sessions", "shipmill"]
    assert not any(a.host_wide for a in reads.asked)  # status reads the repo's shadowing row (#764)


def test_s044_4_the_host_sections_rows_join_the_pictures(tmp_path: Path) -> None:
    root, home = app_checkout(tmp_path)
    row = {"state": "SHIPMILL_OUTDATED", "subject": "plugin user", "agent": False, "fix": "update it"}
    outdated = [VERSION_ROW, {**row, "detail": "0.25.0, latest v0.26.0; update it"}]
    reads = Reads((BOT_OK,), {"shipmill": outdated}, issues=(NEW_ISSUE,))
    ran = shipmill(app_host(tmp_path, home, reads, identity, no_login), "--repo", str(root), "status", "--text")
    assert ran.code == 1  # the issue to triage
    # S-009-39: a newer release is a notice, never the verdict
    assert ran.out.startswith(f"{test_app.REPO} (https://github.com/{test_app.REPO}): READY\n")
    shown = ran.out.splitlines()
    (at,) = [i for i, line in enumerate(shown) if "plugin user" in line]
    assert shown[at].startswith("    notice: ") and "0.25.0, latest v0.26.0" in shown[at]
    assert shown[at + 1] == "      fix: update it"
    assert TO_TRIAGE in shown


def test_s044_4_a_failed_gate_cli_read_is_the_shipmill_checks_error() -> None:
    found = facts(gate=gate(cli_error="state/cli.json is not JSON"))
    assert report(found).verdict is StatusVerdict.STUCK
    assert problems(report(found)) == ["the factory check shipmill failed to run: state/cli.json is not JSON"]
    assert "      fix: shipmill factory" in lines(found)


def test_s044_5_status_reads_no_worktree_row() -> None:
    assert "WORKTREE_STALE" not in PLACES
    assert "worktrees" not in [c.check for c in host_checks(facts())]


def test_s044_6_factory_prints_its_checks_in_order_with_spec_009s_values() -> None:
    found = run_checks(fake_host())
    assert [c.check for c in found] == LABELS
    text = text_of(found).splitlines()
    assert [label_of(line) for line in text] == [
        "gate",
        "sessions",
        "github app",
        "shipmill",
        "checkout",
        "worktrees",
        "prune",
    ]
    assert text == [
        "  gate           OK, launchd every 15 min",
        "  sessions       1: gate busy (s1)",
        "  github app     active",
        "  shipmill       0.26.0, up to date",
        "  checkout       in sync",
        "  worktrees      0 removable, 1 kept",
        "  prune          never ran here",
    ]
    assert exit_code(found) == 0


def test_s044_12_the_worktrees_line_counts_kept_shipmill_ones_with_one_fix() -> None:
    # #1674: 140 stale worktrees printed a line and a fix each, burying the other checks
    week = 7 * 24
    unlanded = [tree(f"tmp/wt-{n}", Kept.KEPT, f"{n + 1} commit(s) not landed", week * 2) for n in range(60)]
    dirty = [tree(f".claude/worktrees/d{n}", Kept.KEPT, "uncommitted changes", week + 1) for n in range(50)]
    found = Worktrees(
        [
            tree(".", Kept.KEPT, "main checkout", None),
            tree("tmp/shipmill-gate", Kept.KEPT, "current checkout", week * 4),
            tree("tmp/mine", Kept.KEPT, "not a shipmill worktree", week * 4),
            tree(".claude/worktrees/done", Kept.REMOVABLE, None, week * 4),
            tree(".claude/worktrees/week", Kept.KEPT, "detached HEAD", week),
            tree("tmp/wt-young", Kept.KEPT, "1 commit(s) not landed", 5),
            tree("tmp/wt a", Kept.KEPT, "open PR #7", week * 3),
            *unlanded,
            *dirty,
        ],
        Path("/work/r"),
        "trunk",
    )
    check = worktrees_check(found, "uvx shipmill==0.214.1")
    counts = (
        "1 removable, 116 kept; 113 kept shipmill: 61 with commits not landed, 50 with uncommitted changes,"
        " 111 over 7 days old"
    )
    assert (check.ok, check.value) == (False, counts)
    assert check.lines() == [
        f"  worktrees      {counts}",
        "                 fix: see each kept worktree and why it is kept: uvx shipmill==0.214.1 worktrees",
    ]
    # none over 7 days old passes, still counted, with no fix
    young = Worktrees([*CLEAN.judged, tree("tmp/wt-young", Kept.KEPT, "uncommitted changes", 5)], CHECKOUT, "main")
    passing = worktrees_check(young, "shipmill")
    assert passing.ok
    assert passing.lines() == [
        "  worktrees      0 removable, 2 kept; 1 kept shipmill: 0 with commits not landed, 1 with uncommitted changes,"
        " 0 over 7 days old"
    ]
    assert worktrees_check(CLEAN, "shipmill").lines() == ["  worktrees      0 removable, 1 kept"]


def test_s044_8_a_check_that_fails_to_run_prints_its_error_and_the_rest_still_run() -> None:
    refused = subprocess.CalledProcessError(2, ["claude"])

    def broken() -> Gate:
        raise ShipmillError("launchctl print failed (exit 113): Could not find service\nmore detail")

    def unreadable(section: str) -> Sequence[Row]:
        if section == "shipmill":
            raise refused
        return [SESSION]

    found = run_checks(dataclasses.replace(fake_host(), gate=broken, rows=unreadable))
    assert [(c.check, c.ok) for c in found] == [
        ("gate", False),
        ("sessions", True),
        ("github app", False),
        ("shipmill", False),
        ("checkout", True),
        ("worktrees", True),
        ("prune", True),
    ]
    text = text_of(found).splitlines()
    assert text[0] == "  gate           ERROR: launchctl print failed (exit 113): Could not find service"
    assert text[2] == "  github app     ERROR: launchctl print failed (exit 113): Could not find service"
    assert "claude" in str(refused)  # its own text, whose wording changed in Python 3.15 (#3348)
    assert text[3] == f"  shipmill       ERROR: {refused}"
    assert text[4:] == [
        "  checkout       in sync",
        "  worktrees      0 removable, 1 kept",
        "  prune          never ran here",
    ]


def test_s039_4_factory_shows_the_host_wide_shadowing_row() -> None:
    # #764: the repo's report narrowed its row to its own folders; factory is where a stray
    # install keyed on any other folder of the host is reported, once
    fix = "uvx shipmill==0.82.0 plugin-clean"
    finding = "3 project- or local-scope installs of shipmill@shipmill (0.9.0 to 0.73.1, 3 folders, 0 missing)"
    shadow = Row("PLUGIN_SHADOWING", "plugin keyed", f"{finding}; {fix}", False, fix=fix, finding=finding)
    found = run_checks(fake_host(rows=(VERSION, shadow)))
    text = text_of(found)
    assert "3 project- or local-scope installs" in text and fix in text
    assert exit_code(found) == 1


def test_a_gate_job_whose_checkout_is_gone_fails_the_sessions_check() -> None:
    # #1155: launchd exits 78 on a missing WorkingDirectory before the gate runs, so only the watch can say it
    fix = "git -C /src/old worktree prune && launchctl kickstart gui/501/dev.shipmill.gate.acme.old"
    detail = "acme/old: its WorkingDirectory /src/old/tmp/shipmill-gate is missing; last exit 78: EX_CONFIG"
    missing = Row("GATE_CHECKOUT_MISSING", "dev.shipmill.gate.acme.old", detail, False, fix=fix)
    found = run_checks(fake_host(sessions=(SESSION, missing)))
    sessions = found[LABELS.index("sessions")]
    assert not sessions.ok
    assert sessions.lines() == [
        "  sessions       1: gate busy (s1); 1 gate job without its checkout",
        f"  checkout gone  dev.shipmill.gate.acme.old: {detail}",
        f"                 fix: {fix}",
    ]
    assert [(r.text, r.fix) for r in sessions.yours] == [(f"gate job dev.shipmill.gate.acme.old: {detail}", fix)]
    assert exit_code(found) == 1
    # status's verdict waits on you for it, once: the row is no notice too
    picture = report(facts(missing))
    assert picture.verdict is StatusVerdict.WAITS_ON_YOU
    assert steps(picture) == [("do", f"gate job dev.shipmill.gate.acme.old: {detail}", fix)]
    assert notices(picture) == []


@pytest.mark.parametrize(
    ("changed", "code"),
    [
        ({}, 0),
        ({"found": gate(job=job(last_exit="2"))}, 1),
        ({"found": gate(job=None)}, 1),  # no job on this Mac: a problem with its fix
        ({"main": Main("main", SHA, "b" * 40, 1, 2, True)}, 1),  # a diverged checkout
        ({"trees": Worktrees([tree("tmp/wt-x", Kept.KEPT, "detached HEAD", 8 * 24)], CHECKOUT, "main")}, 1),
        ({"rows": (VERSION, Row("SKILL_SHADOWED", "x", "a copy", False, fix="rm -r /h/.claude/skills/x"))}, 1),
        ({"found": gate(launchd=False, job=None)}, 0),
        ({"main": Main("main", SHA, "b" * 40, 0, 2, True)}, 0),  # behind is the repo line's to catch up
    ],
)
def test_s044_9_factory_exits_1_on_a_problem_or_a_failed_check(changed: dict[str, object], code: int) -> None:
    found = run_checks(fake_host(**changed))  # type: ignore[arg-type]
    assert exit_code(found) == code

    def broken() -> Main:
        raise ShipmillError("git fetch failed")

    assert exit_code(run_checks(dataclasses.replace(fake_host(), main=broken))) == 1


def test_s044_10_json_prints_each_check_with_ok_value_and_fixes_in_order() -> None:
    found = run_checks(fake_host(found=gate(job=job(last_exit="2"))))
    printed: dict[str, Any] = json_of(answer(found))
    assert {"checks", "refused"} <= set(printed)  # S-052-11: the config's refused keys, none here
    assert printed["refused"] == []
    assert [c["check"] for c in printed["checks"]] == LABELS
    assert all(set(c) == {"check", "ok", "value", "fixes"} for c in printed["checks"][1:])
    assert printed["checks"][0] == {
        "check": "gate",
        "ok": False,
        "value": "failed: exit 2, launchd every 15 min",
        "fixes": ["tail -n 50 /u/gate.log"],
        "state": "failing",  # #2592: the gate check's alone
        "checkout": None,  # #3966: the gate check's alone; these reads hand it no job
    }
    stale = Worktrees([tree("tmp/wt-x", Kept.KEPT, "detached HEAD", 8 * 24)], CHECKOUT, "main")
    (record,) = [c for c in answer(run_checks(fake_host(trees=stale))).checks if not c["ok"]]
    # S-044-12: the counts in its value, the one fix in its fixes
    assert record == {
        "check": "worktrees",
        "ok": False,
        "value": "0 removable, 1 kept; 1 kept shipmill: 0 with commits not landed, 0 with uncommitted changes,"
        " 1 over 7 days old",
        "fixes": ["see each kept worktree and why it is kept: shipmill worktrees"],
    }


def test_s044_11_off_a_mac_the_launchd_checks_cant_check_here_and_are_no_problem(tmp_path: Path) -> None:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text(
        'name = "web"\nmode = "off"\n[agents]\nprompt = "/t"\n', encoding="utf-8"
    )

    def no_command(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"off a Mac no launchd command runs: {cmd}")

    def no_app(app_id: int, key: Path) -> Identity:
        raise AssertionError("no app_id: the App check isn't run")

    off_mac = gate_at(REPO, tmp_path, tmp_path / "home", "linux", no_command, no_app, 501)
    assert (off_mac.launchd, off_mac.job, off_mac.job_error) == (False, None, None)
    found = run_checks(fake_host(found=off_mac))
    assert found[0].lines()[0] == "  gate           can't check here: no launchd"
    assert found[0].ok
    in_status = facts(gate=dataclasses.replace(GATE, launchd=False, job=None))
    assert "  gate           can't check here: no launchd" in checked(in_status)
    assert (report(in_status).verdict, report(in_status).machinery.ok) == (StatusVerdict.IDLE, True)


def test_agent_config_without_app_reads_as_a_problem_in_both_commands() -> None:
    no_app = gate(agents=dataclasses.replace(AGENTS, app_id=None), app=None)
    found = run_checks(fake_host(found=no_app))
    assert [c.check for c in found if not c.ok] == ["github app"]
    in_status = report(facts(gate=no_app))
    ((action, about, step),) = steps(in_status)
    assert (action, about) == ("do", "the gate has no App: sessions write as your gh login")
    assert [step] == [fix for c in found if c.check == "github app" for fix in c.fixes]
