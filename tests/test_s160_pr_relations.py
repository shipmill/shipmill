"""Spec 160 part 3e-2e (#2960): a pull request's parent and closers come from the `item part_of=`
pair, a `read part_of=` reading and GitHub's closing references, never a person's prose
(S-160-23). A `Part of #N` line and a closing keyword's text in a body count for nothing; while a
pull request is open, a `Fixes #N` in its title links nothing in triage's reading, and pr_gate.py
still reads the title as the squash commit it becomes (D-96) and holds one that would close an
issue its check or its part_of holds (D-76, D-79)"""

from pathlib import Path
from typing import Any

from shipmill import item_marks, pr_open
from shipmill.agent_marker import marked
from shipmill.operations import Code
from shipmill.state import triage

from . import items
from .test_pr_gate import (
    BOT,
    CHECKED,
    CLOSING,
    MAIN_READY,
    REFUSED_LINE,
    body_read,
    gate,
    part_of,
    pr,
    read_part,
    run_gate,
    thread,
)
from .test_pr_open import Hub, opened, refused, request
from .test_s158_triage_facts import author

PART = "  refused: commit abc1234 closes #12, which the pull request builds part of\n"
# #13 has a check by the App's reading of its body, as the --bot-login reads it (spec 160)
APP_CHECKED = {**CLOSING, 13: {**thread(body_read(check="yes")), "body": CHECKED["body"]}}


def gated(data: dict[str, Any], tmp_path: Path, **kw: Any) -> Any:
    kw.setdefault("issues", CLOSING)
    return run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, **kw)


def test_s160_23_pr_open_writes_the_part_of_pair_and_refuses_the_line() -> None:
    hub = Hub()
    opened(hub, request(part_of=12))
    [write] = hub.writes
    body = str(write["body"])
    assert body.startswith(item_marks.pair(item_marks.HOME, part_of="#12"))
    assert item_marks.part_of(marked(body)) == 12  # as `shipmill gh` marks it
    [refusal] = refused(Hub(), request(body="Adds it.\n\nPart of #12\n"))
    assert refusal.code is Code.RECORD_MARKER and "--part-of" in refusal.message
    assert pr_open.compose(request(), False, None) == request().body.rstrip()  # no --part-of, no pair


def test_s160_23_triage_reads_a_part_by_the_pair_or_the_reading_never_the_line() -> None:
    shipmill = {"author": author(BOT, bot=True), "authorAssociation": "NONE"}
    assert not triage.covers_part({**shipmill, "body": items.body("Part of #12")}, 12, BOT)
    assert triage.covers_part({**shipmill, "body": items.part("#12")}, 12, BOT)
    person = {"body": "Part of #12", "author": author("amy"), "authorAssociation": "OWNER"}
    assert not triage.covers_part(person, 12, BOT)


def test_s160_23_an_open_pull_requests_title_keyword_links_nothing_in_triage() -> None:
    source = {"number": 8, "state": "OPEN", "title": "Fixes #7: do it", "body": "", "author": author("amy")}
    node = {"willCloseTarget": False, "isCrossRepository": False, "source": source}
    assert triage.linked_prs({"number": 7, "timelineItems": {"nodes": [node]}}, BOT) == []
    assert triage.title_closes("Fixes #7: do it") == {7}  # pr_gate.py's and shipped.py's read of it


def test_s160_23_pr_gate_reads_a_persons_part_by_its_reading_alone(tmp_path: Path) -> None:
    data = part_of(("Serve it\n\nFixes #12",))  # a commit closing #12, the body saying `Part of #12`
    proc = gated(data, tmp_path)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    proc = gated(data, tmp_path, threads=read_part(12))
    assert (proc.returncode, proc.stdout) == (gate.REFUSED, REFUSED_LINE + PART), proc.stderr


def test_s160_23_pr_gate_reads_shipmills_part_by_its_pair_alone(tmp_path: Path) -> None:
    line = pr(body=items.body("Serves it\n\nPart of #12"), login="amy", commits=("Serve it\n\nFixes #12",))
    assert "builds part of" not in gated(line, tmp_path).stdout
    data = pr(body=items.part("#12", "Serves it"), login="amy", commits=("Serve it\n\nFixes #12",))
    assert PART in gated(data, tmp_path).stdout


def test_s160_23_pr_gate_still_holds_a_fixes_title_on_a_checked_or_part_of_issue(tmp_path: Path) -> None:
    """E5: the title becomes the squash commit's subject (D-96), so its keyword still closes"""
    checked = pr(body="Serves it", login="amy", commits=("Serve it",), title="Fixes #13: serve it")
    proc = gated(checked, tmp_path, issues=APP_CHECKED)
    line = "  refused: the title closes #13, an open issue with a ## Check: link it with --part-of 13 instead\n"
    assert (proc.returncode, proc.stdout) == (gate.REFUSED, REFUSED_LINE + line), proc.stderr
    parted = pr(body="Part of #12", login="amy", commits=("Serve it",), title="Fixes #12: serve it")
    proc = gated(parted, tmp_path, threads=read_part(12))
    line = "  refused: the title closes #12, which the pull request builds part of\n"
    assert (proc.returncode, proc.stdout) == (gate.REFUSED, REFUSED_LINE + line), proc.stderr


def test_s160_23_pr_gate_reads_a_bodys_closers_by_githubs_reference_alone(tmp_path: Path) -> None:
    """a keyword GitHub doesn't link names nothing; a reference GitHub links, by hand too, does"""
    data = pr(body="Serves it\n\nFixes #13", login="amy", commits=("Serve it",))
    unlinked = {7: {**thread(), "closingIssuesReferences": {"nodes": []}}}
    proc = gated(data, tmp_path, issues=APP_CHECKED, threads=unlinked)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    linked = {"nodes": [{"number": 13, "repository": {"nameWithOwner": "demo/app"}}]}
    by_hand = pr(body="Serves it", login="amy", commits=("Serve it",))
    proc = gated(by_hand, tmp_path, issues=APP_CHECKED, threads={7: {**thread(), "closingIssuesReferences": linked}})
    line = "  refused: the body closes #13, an open issue with a ## Check: link it with --part-of 13 instead\n"
    assert (proc.returncode, proc.stdout) == (gate.REFUSED, REFUSED_LINE + line), proc.stderr
