"""Spec 137: chains.py link and unlink, and so `shipmill link`, take a pull request waiting on a
pull request as its strict Depends on line, refuse it for an issue, and refuse a cycle through
pull requests' lines"""

import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.cli import main

from .test_chains import Forge, link
from .test_chains import ch as ch  # noqa: F401  (the fixture)
from .test_shipmill_link import ROOT, checkout, unlink


def test_s137_1_a_pull_request_waits_on_a_pull_request_by_its_line_alone_and_again_nothing(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#21", "Builds on the parser.\n", kind="PullRequest")
    forge.add("o/r#25", kind="PullRequest")
    assert link(ch, forge, "o/r#21", "--blocked-by", "o/r#25") == 0
    assert forge.body("o/r#21") == "Builds on the parser.\n\nDepends on o/r#25"
    assert forge.writes() == ["PATCH"]  # no relation, no text-wait label
    assert capsys.readouterr().out.strip() == "added to o/r#21: Depends on o/r#25"

    forge.calls.clear()
    assert link(ch, forge, "o/r#21", "--blocked-by", "o/r#25") == 0
    assert forge.writes() == []
    assert capsys.readouterr().out.strip() == "already linked"
    assert forge.body("o/r#21") == "Builds on the parser.\n\nDepends on o/r#25"


def test_s137_1_shipmill_link_passes_a_pull_request_target_through(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path)
    ran: list[list[str]] = []

    def chains(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "added to o/r#21: Depends on o/r#25\n", "")

    assert main(["--repo", str(root), "link", "#21", "--blocked-by", "#25"], chains=chains) == 0
    script = str(ROOT / "skills" / "github-issue-triage" / "scripts" / "chains.py")
    assert [cmd[1:] for cmd in ran] == [[script, "link", "o/r#21", "--blocked-by", "o/r#25"]]
    assert capsys.readouterr().out == "added to o/r#21: Depends on o/r#25\n"


@pytest.mark.parametrize(
    ("argv", "named"),
    [
        (["o/r#4", "--blocked-by", "o/r#25"], "o/r#25 is a pull request"),  # an issue on a pull request
        (["o/r#21", "--child", "o/r#25"], "o/r#21 is a pull request"),
        (["o/r#4", "--child", "o/r#25"], "o/r#25 is a pull request"),
        (["o/r#21", "--blocked-by", "o/r#25", "--no-text"], "o/r#21 is a pull request: its link is a Depends on line"),
    ],
)
def test_s137_2_an_issue_on_a_pull_request_is_still_refused_before_any_write(
    ch: ModuleType, capsys: pytest.CaptureFixture[str], argv: list[str], named: str
) -> None:
    forge = Forge(ch)
    forge.add("o/r#4", "Issue")
    forge.add("o/r#21", "Body", kind="PullRequest")
    forge.add("o/r#25", kind="PullRequest")
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, *argv)
    assert exit_.value.code == 2
    assert named in capsys.readouterr().err
    assert forge.writes() == []
    assert forge.body("o/r#4") == "Issue" and forge.body("o/r#21") == "Body"


@pytest.mark.parametrize(
    ("bodies", "loop"),
    [
        ({"o/r#25": "Depends on o/r#21"}, "o/r#21 -> o/r#25 -> o/r#21"),  # directly
        (
            {"o/r#25": "Depends on #26", "o/r#26": "Depends on https://github.com/o/r/pull/21"},
            "o/r#21 -> o/r#25 -> o/r#26 -> o/r#21",
        ),
    ],
)
def test_s137_3_a_link_closing_a_cycle_through_pull_requests_is_refused(
    ch: ModuleType, capsys: pytest.CaptureFixture[str], bodies: dict[str, str], loop: str
) -> None:
    forge = Forge(ch)
    forge.add("o/r#21", "Body", kind="PullRequest")
    for ref in ("o/r#25", "o/r#26"):
        forge.add(ref, bodies.get(ref, ""), kind="PullRequest")
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, "o/r#21", "--blocked-by", "o/r#25")
    assert exit_.value.code == 2
    assert f"closes a cycle: {loop}" in capsys.readouterr().err
    assert forge.writes() == []
    assert forge.body("o/r#21") == "Body"


def test_s137_3_a_closed_pull_request_or_an_issue_ends_no_cycle_and_a_cycle_there_ends_the_walk(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#21", "Body", kind="PullRequest")
    forge.add("o/r#25", "Depends on #26 and #27 and #28", kind="PullRequest")
    forge.add("o/r#26", "Depends on o/r#21", kind="PullRequest", state="MERGED")  # holds nothing
    forge.add("o/r#27", "Depends on o/r#21")  # an issue: not a pull request's line
    forge.add("o/r#28", "Depends on #29", kind="PullRequest")  # a cycle not through #21
    forge.add("o/r#29", "Depends on #28", kind="PullRequest")
    assert link(ch, forge, "o/r#21", "--blocked-by", "o/r#25") == 0
    assert forge.body("o/r#21") == "Body\n\nDepends on o/r#25"
    assert capsys.readouterr().out.strip() == "added to o/r#21: Depends on o/r#25"


def test_s137_4_unlink_takes_a_pull_request_off_a_pull_requests_lines_and_again_not_linked(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#21", "Builds on it.\n\nDepends on #25 and o/r#26\nDepends on o/r#25", kind="PullRequest")
    forge.add("o/r#25", kind="PullRequest")
    forge.add("o/r#26", kind="PullRequest")
    assert unlink(ch, forge, "o/r#21", "--blocked-by", "o/r#25") == 0
    assert forge.body("o/r#21") == "Builds on it.\n\nDepends on o/r#26"
    assert forge.writes() == ["PATCH", "comment"]  # no relation, no label
    out = capsys.readouterr().out
    assert "removed from o/r#21: Depends on #25 and o/r#26 -> Depends on o/r#26" in out

    forge.calls.clear()
    assert unlink(ch, forge, "o/r#21", "--blocked-by", "o/r#25") == 0
    assert forge.writes() == []
    assert capsys.readouterr().out.strip() == "not linked"
