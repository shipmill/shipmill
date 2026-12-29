"""Spec 160 part 4 (#2961, D-199, D-204): no migration and no legacy parser. A text of shipmill's
own written before the grammar (the bare agent line, before model.LEGACY_CUTOFF, D-206) reads as
no marker and no malformed line, and holds its item as LEGACY for triage to read afresh; S-160-5's
and S-160-30's AST checks keep the parsers it retired from coming back"""

import ast
import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest

from shipmill import commands
from shipmill.domain import author as domain_author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import walk_order
from shipmill.domain.items import holder, item, item_rules, readings, state, triage_rows
from shipmill.domain.items.clause import UNHELD
from shipmill.domain.items.item_marks import HOME
from shipmill.domain.marks import codec, verdicts
from shipmill.domain.release import veto
from shipmill.domain.release.hub_items import IssueComment
from shipmill.forge import item_facts
from shipmill.forge.release_reads import parse_shipped_pulls

from . import reviews, source_tree, threads
from . import test_pr_gate as gate
from . import verdicts as verdict_texts
from .test_s158_triage_facts import BOT, REPO, author, issue
from .test_s160_unread_wired import HERE, agent, comment, read, triaged

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"
BARE = "<!-- shipmill:agent -->"  # the agent line with no visible line of its own above it

# Section 2's left column, as shipmill wrote it before the grammar: each under a bare agent line
LEGACY_VERDICT = f"Triage: **implement**. Serves: G-1.\n\nFiles: src/a.py\n\n{BARE}"
LEGACY_HOLD = f"Blocked by #12.\n<!-- shipmill:depends-on #12 -->\n\n{BARE}"
LEGACY_QUESTION = f"@amy Decision needed: which flag?\n<!-- shipmill:needs-decision zone=scope -->\n\n{BARE}"
# The cutoff as D-206 sets it, which the readers' defaults read
CUT = dt.datetime(2026, 12, 17, 15, 18, 24, tzinfo=dt.UTC)


def files() -> Iterator[tuple[str, ast.Module]]:
    for path in source_tree.files():
        yield path.relative_to(source_tree.SRC).as_posix(), source_tree.tree(path)


def docstrings(tree: ast.Module) -> set[int]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


# -- S-160-5: only the codec spells a marker line ------------------------------------------------

# The file marker spec 160 leaves outside the grammar: the changelog's `cut` line, read and written by its
# own module
FILE_MARKERS = {"domain/release/cut_text.py": "<!-- shipmill:cut -->"}


def spelled(name: str, tree: ast.Module) -> list[str]:
    """Each string, not a docstring, that spells a marker line: the literal opening, or a regex's
    looser `<!--\\s*shipmill`; the file markers spec 160 leaves to their own modules excepted"""
    skip = docstrings(tree)
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) or id(node) in skip:
            continue
        looks = "<!--" in node.value and "shipmill" in node.value
        if looks and not (name in FILE_MARKERS and FILE_MARKERS[name] in node.value):
            found.append(f"{name}:{node.lineno}")
    return found


def test_s160_5_no_module_but_marker_text_spells_a_marker_line() -> None:
    # spec 166 amends S-160-5: the one module that spells a marker line is domain.marks.codec, which
    # marker_text.py imports back (M-3)
    assert [f for name, tree in files() if name != "domain/marks/codec.py" for f in spelled(name, tree)] == []


def test_s160_5_the_check_finds_a_planted_marker_string() -> None:
    planted = ast.parse('LINE = "<!-- shipmill:depends-on #12 -->"\nLOOSE = r"<!--\\s*shipmill[:-]"\n')
    assert spelled("planted.py", planted) == ["planted.py:1", "planted.py:2"]


# -- S-160-30: no retired parser defined anywhere --------------------------------------------------

# Spec 160 section 4's retired regexes, by name; the names below are other things that share one
RETIRED_REGEXES = frozenset(
    {"HOLD", "SENTENCE", "UPSTREAM", "SAME_REPO", "DEPENDS", "DEPENDENCY", "STRICT_DEPENDS", "PLACEHOLDER"}
    | {"REVISIT_LINE", "REVISIT_PATHS", "CHECK", "CHECK_SECTION", "CHECK_HEADING", "HANDOFF_CHECK"}
    | {"VERDICT_WORD", "VERDICT_SERVES", "PLAN_VERDICT", "WONT_FIX_HITS", "GROUPED_INTO", "KEPT_LINE"}
    | {"VETO", "MENTION", "DECISION_BY", "NOTE_BY", "NOTE_CHOICE", "NOTE_UNTIL", "ZONE_WITH_ANSWER"}
    | {"CHECK_AFTER_LINE", "LINE_CLOSER", "LINE_PART_OF", "TITLE_PART_OF", "PART_OF", "SPEC_FOR"}
    | {"_SPEC_FOR", "_REPAIRS", "BUILDS", "SPEC_FILE", "ACCEPT_WORD", "DECLINE", "RELAYED_DECLINE"}
    | {"HOLD_DATE", "ANSWER_BY", "PROPOSE", "GOAL_CHECK", "APPROVAL_ASK", "_VERDICT_GOALS", "SHIPMILL_LINE"}
)
NOT_SECTION_4 = {
    ("domain/grammar.py", "SPEC_FILE"): "spec 160 section 4 keeps spec_files (#2983)",
    ("domain/release/milestone_goal.py", "SPEC_FILE"): "a spec file's name, matched against a path, not a comment",
}
RETIRED_FUNCTIONS = frozenset({"parse_relay", "item_marker", "migrate"})


def compiled(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "compile"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "re"
    )


def retired_in(name: str, tree: ast.Module) -> list[str]:
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None and compiled(node.value):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found += [t.id for t in targets if isinstance(t, ast.Name) and t.id in RETIRED_REGEXES]
        if isinstance(node, ast.FunctionDef) and node.name in RETIRED_FUNCTIONS:
            found.append(node.name)
    return [f"{name}: {f}" for f in found if (name, f) not in NOT_SECTION_4]


def test_s160_30_no_module_defines_a_parser_section_4_retires() -> None:
    assert [f for name, tree in files() for f in retired_in(name, tree)] == []
    assert not (SRC / "legacy_marks.py").exists()


def test_s160_30_the_exceptions_still_stand() -> None:
    trees = dict(files())
    for name, regex in NOT_SECTION_4:
        assigned = {
            t.id
            for n in trees[name].body
            if isinstance(n, ast.Assign) and compiled(n.value)
            for t in n.targets
            if isinstance(t, ast.Name)
        }
        assert regex in assigned, (name, regex)


def test_s160_30_the_check_finds_a_planted_parser() -> None:
    planted = ast.parse('import re\nDEPENDS = re.compile(r"depends on")\ndef parse_relay(body):\n    return body\n')
    assert retired_in("planted.py", planted) == ["planted.py: DEPENDS", "planted.py: parse_relay"]


def test_s160_30_no_command_edits_a_legacy_line_into_the_grammar() -> None:
    named = {word for words in commands.MOVED for word in words}
    assert "link" in named and not {word for word in named if "migrate" in word or "legacy" in word}


# -- S-160-29: legacy texts read as nothing and hold their item LEGACY ------------------------------


def legacy(body: str, id: int, minute: int) -> dict[str, Any]:
    return agent(body, id, minute)


def test_s160_29_legacy_texts_hold_no_marker_and_owe_no_reading() -> None:
    node = triaged(legacy(LEGACY_VERDICT, 30, 5), legacy(LEGACY_HOLD, 31, 6), legacy(LEGACY_QUESTION, 32, 7))
    texts = readings.item_texts(item_facts.issue_facts(node, REPO), BOT)
    old = [t for t in texts if t.of.id in (30, 31, 32)]
    assert [(t.legacy, t.marks, t.malformed) for t in old] == [(True, (), ())] * 3
    found = read(node)
    assert (found.state, found.held_by) == (state.LEGACY, holder.Holder.AGENT)
    assert found.note is not None and found.note.startswith("legacy: ")
    assert all(f"comment {n}" in found.note for n in (30, 31, 32)), found.note


def test_s160_29_the_walk_hands_legacy_to_triage_after_unread() -> None:
    kinds = walk_order.tiers_from(item_rules.STATES)[6]
    assert kinds[:3] == ("ISSUES MARKER_MALFORMED", "ISSUES UNREAD", "ISSUES LEGACY")
    row = item_rules.STATE_ROWS[state.LEGACY]
    assert (row.holder, row.step, row.row) == ("agent", "triage", item_rules.ISSUES_ROW)
    assert state.LEGACY in triage_rows.ACTION and state.LEGACY not in UNHELD


# -- S-160-33: a newer verdict lifts LEGACY, an older one doesn't ----------------------------------


def test_s160_33_legacy_holds_until_a_newer_verdict_pair_lifts_it() -> None:
    old_verdict = legacy(LEGACY_VERDICT, 30, 5)
    assert read(triaged(old_verdict)).state == state.LEGACY  # triaged()'s verdict pair is older
    newer = agent(verdict_texts.verdict("implement", repo=HERE), 41, 40)
    assert read(triaged(old_verdict, newer)).state == "NEEDS_PR"


def test_s160_33_a_pull_requests_review_record_lifts_it_only_when_newer() -> None:
    text = readings.item_texts(item_facts.issue_facts(triaged(legacy(LEGACY_VERDICT, 30, 5)), REPO), BOT)
    stamp = max(t.stamp for t in text if t.legacy)
    held = state.legacy_rule(text, None)
    assert held is not None and held.state == state.LEGACY
    assert state.legacy_rule(text, None, (stamp - dt.timedelta(minutes=1),)) is not None
    assert state.legacy_rule(text, None, (stamp + dt.timedelta(minutes=1),)) is None


def test_s160_33_the_issue_lift_is_the_verdict_kind() -> None:
    assert readings.ISSUE_LIFT == verdicts.KIND


# -- S-160-36: a bare agent text after the cutoff, or by another author, is no legacy text ----------


SET = CUT  # D-206: #3055's merge
NEWEST_0336 = dt.datetime(2026, 12, 17, 15, 11, 37, tzinfo=dt.UTC)  # #3051's comment 7810445017


def test_s160_36_the_cutoff_is_the_latest_of_the_upload_the_floor_and_the_last_old_text() -> None:
    upload = dt.datetime(2026, 12, 17, 13, 49, 11, 968793, tzinfo=dt.UTC)  # 0.337.0's last file
    assert item.LEGACY_CUTOFF == max(upload, SET, NEWEST_0336) == SET
    assert veto.LEGACY_UNTIL == SET + veto.LONGEST
    # the old writer's last text stays legacy; one written on the cutoff no longer is
    assert item.is_legacy(True, (), NEWEST_0336, None)
    assert not item.is_legacy(True, (), SET, None)


def test_s160_36_a_bare_agent_text_after_the_cutoff_is_malformed_and_unset_legacy() -> None:
    late = {**legacy(LEGACY_VERDICT, 30, 5), "createdAt": "2027-06-01T09:00:00Z"}
    assert read(triaged(late)).state == state.MARKER_MALFORMED
    assert item.is_legacy(True, (), dt.datetime(2027, 6, 1, 9, tzinfo=dt.UTC), None, None)


def test_s160_36_a_bare_agent_text_on_or_after_the_cutoff_is_marker_malformed() -> None:
    before, on = CUT - dt.timedelta(seconds=1), CUT
    assert item.is_legacy(True, (), before, None, CUT)
    assert not item.is_legacy(True, (), on, None, CUT)
    assert not item.is_legacy(True, (), before, on, CUT)  # edited on it
    # not legacy, its bare agent line is what the codec reads it as: a malformed line
    found = codec.parse(LEGACY_VERDICT, domain_author.Author(BOT, domain_author.Association.NONE, True), on, HERE)
    assert [type(m) for m in found] == [codec.Malformed]


def test_s160_36_a_bare_agent_text_by_another_author_is_a_persons_prose() -> None:
    pasted = comment(LEGACY_VERDICT, "amy", "OWNER", 30, 5)
    assert read(triaged(pasted)).state == state.UNREAD


def test_s160_36_the_agent_pair_is_no_legacy_text() -> None:
    paired = issue(agent(verdict_texts.verdict("implement", repo=HERE), 1), by=author(BOT, bot=True))
    assert read(paired).state != state.LEGACY


# -- S-160-35: a veto of a legacy decision counts until the cutoff plus 168 hours ------------------

BEFORE = CUT - dt.timedelta(days=2)
UNTIL = CUT + veto.LONGEST


def said(body: str, at: dt.datetime, who: str = "shipmill", id: int | None = None) -> IssueComment:
    return IssueComment(who, who == "shipmill", "NONE" if who == "shipmill" else "OWNER", at, body, id)


def read_veto(of: IssueComment) -> IssueComment:
    assert of.id is not None
    body = threads.reading(of.id, of.created_at.strftime("%Y-%m-%dT%H:%M:%SZ"), repo=HOME, veto=True)
    return said(body, of.created_at + dt.timedelta(minutes=5), id=99)


class Apps:
    """The one App GitHub knows, by its Bot login"""

    def app_id(self, login: str) -> int:
        assert login == "shipmill", login
        return 7


trusted = veto.Trust(cast(veto.AppIds, Apps()), 7)


def windows(
    at: dt.datetime, until: dt.datetime | None = UNTIL, labels: tuple[str, ...] = (), read: bool = True
) -> list[veto.Window]:
    decision = said(f"Decided: ship the flag.\n\n{BARE}", BEFORE, id=1)
    objection = said("No, revert this.", at, "amy", id=2)
    comments = [decision, objection, *((read_veto(objection),) if read else ())]
    return veto.windows("#2", comments, at + dt.timedelta(hours=1), trusted, until, labels)


def shown(found: list[veto.Window]) -> list[tuple[str, dt.datetime, bool, bool]]:
    return [(w.zone, w.until, w.vetoed, w.unread) for w in found]


def test_s160_35_a_veto_of_a_legacy_decision_before_the_window_ends_counts() -> None:
    found = windows(UNTIL - dt.timedelta(hours=1), labels=("decided",))
    assert shown(found) == [(veto.LEGACY_ZONE, UNTIL, True, False)]


def test_s160_35_a_veto_after_the_window_vetoes_nothing() -> None:
    assert windows(UNTIL + dt.timedelta(hours=1), labels=("decided",)) == []


def test_s160_35_a_decided_legacy_item_holds_until_the_cutoff_plus_168_hours() -> None:
    decision = said(f"Decided: ship the flag.\n\n{BARE}", BEFORE, id=1)
    held = veto.windows("#2", [decision], UNTIL - dt.timedelta(hours=1), trusted, UNTIL, ("decided",))
    assert shown(held) == [(veto.LEGACY_ZONE, UNTIL, False, False)]
    assert veto.windows("#2", [decision], UNTIL, trusted, UNTIL, ("decided",)) == []
    # not labelled decided, its time alone holds nothing: no reader knows it was a decision
    assert veto.windows("#2", [decision], UNTIL - dt.timedelta(hours=1), trusted, UNTIL) == []


def test_s160_35_a_veto_no_session_read_yet_holds_as_unread() -> None:
    late = UNTIL + dt.timedelta(hours=1)
    assert shown(windows(late, labels=("decided",), read=False)) == [(veto.LEGACY_ZONE, UNTIL, False, True)]
    assert shown(windows(late, read=False)) == [(veto.LEGACY_ZONE, UNTIL, False, True)]


def test_s160_35_until_the_cutoff_is_set_the_window_has_no_end() -> None:
    late = UNTIL + dt.timedelta(days=30)
    assert [(w.vetoed, w.until > late) for w in windows(late, None)] == [(True, True)]
    decision = said(f"Decided: ship the flag.\n\n{BARE}", BEFORE, id=1)
    assert len(veto.windows("#2", [decision], late, trusted, None, ("decided",))) == 1


def test_s160_36_a_persons_pasted_agent_line_is_no_legacy_decision_where_the_app_is_set() -> None:
    pasted = said(f"Decided: ship the flag.\n\n{BARE}", BEFORE, "amy", id=1)
    assert veto.windows("#2", [pasted], BEFORE, trusted, UNTIL, ("decided",)) == []
    assert not veto.legacy(pasted, True) and veto.legacy(pasted, False)


def test_s160_35_the_shipped_read_carries_each_items_labels() -> None:
    def labels(*names: str) -> dict[str, Any]:
        return {"totalCount": len(names), "nodes": [{"name": n} for n in names]}

    comments = {"totalCount": 0, "nodes": []}
    issue = {"number": 5, "repository": {"nameWithOwner": "o/demo"}, "comments": comments, "labels": labels("decided")}
    node = {
        "number": 2,
        "updatedAt": "2026-10-07T07:30:00Z",
        "mergedAt": "2026-10-06T09:00:00Z",
        "mergeCommit": {"oid": "a" * 40},
        "comments": comments,
        "labels": labels("bug"),
        "closingIssuesReferences": {"totalCount": 1, "nodes": [issue]},
    }
    connection = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [node]}
    page = parse_shipped_pulls({"data": {"repository": {"nameWithOwner": "o/demo", "pullRequests": connection}}})
    [pull] = page.pulls
    assert (pull.labels, pull.closes[0].labels) == (("bug",), ("decided",))
    del node["labels"]  # a decided label missed could ship inside its window: refused
    with pytest.raises(ShipmillError, match="labels"):
        parse_shipped_pulls({"data": {"repository": {"nameWithOwner": "o/demo", "pullRequests": connection}}})


# -- S-160-34: pr_gate.py holds a pull request naming a LEGACY issue --------------------------------


def app_text(body: str, id: int, hour: int) -> dict[str, Any]:
    return {**gate.comment(body, gate.at(hour), gate.APP_AUTHOR["login"], "NONE", True), "databaseId": id}


def test_s160_34_a_pull_request_closing_a_legacy_issue_is_held_until_it_lifts(tmp_path: Path) -> None:
    pull = gate.pr(body="Fixes #12", login="amy")
    for name in "ab":
        (tmp_path / name).mkdir()
    old = gate.thread(app_text(LEGACY_VERDICT, 41, 12))
    held = gate.run_gate(tmp_path / "a", None, {7: pull}, "--bot-login", gate.BOT, issues={12: old}).stdout
    assert held.startswith("#7 BLOCKED") and "#12: legacy: " in held
    lifted = gate.thread(app_text(LEGACY_VERDICT, 41, 12), app_text(verdict_texts.verdict("implement"), 42, 13))
    after = gate.run_gate(tmp_path / "b", None, {7: pull}, "--bot-login", gate.BOT, issues={12: lifted}).stdout
    assert after.startswith("#7 READY"), after


def test_s160_33_a_newer_review_record_lifts_the_pull_requests_own_legacy(tmp_path: Path) -> None:
    pull = gate.pr(body="Fixes #12", login="amy")
    by_app = {7: gate.thread(app_text(LEGACY_VERDICT, 41, 12))}
    older = {**gate.recorded("merge"), "submitted_at": gate.at(11)}
    newer = {**gate.recorded("merge"), "submitted_at": gate.at(13)}
    # without the App, sessions write as the maintainer: the agent marker makes a text, and a
    # review record, shipmill's own (D-62)
    by_hand = {7: gate.thread({**gate.comment(LEGACY_VERDICT, gate.at(12)), "databaseId": 41})}
    mine = gate.review(reviews.body("merge"), gate.HEAD_SHA, "romamo", "COMMENTED", "OWNER")
    outsider = gate.review(reviews.body("merge"), gate.HEAD_SHA, "mallory", "COMMENTED", "NONE")
    bot = gate.review(reviews.body("merge"), gate.HEAD_SHA, "other[bot]", "COMMENTED", "MEMBER", "Bot")
    for name, flags, thread, records, held in (
        ("a", ("--bot-login", gate.BOT), by_app, [older], True),
        ("b", ("--bot-login", gate.BOT), by_app, [older, newer], False),
        ("c", (), by_hand, [{**mine, "submitted_at": gate.at(11)}], True),
        ("d", (), by_hand, [{**mine, "submitted_at": gate.at(13)}], False),
        # an outsider's, or another Bot's, marked review is no record of shipmill's own
        ("e", (), by_hand, [{**outsider, "submitted_at": gate.at(13)}], True),
        ("f", (), by_hand, [{**bot, "submitted_at": gate.at(13)}], True),
    ):
        (tmp_path / name).mkdir()
        out = gate.run_gate(
            tmp_path / name, None, {7: pull}, *flags, threads=thread, reviews={7: [gate.APPROVED, *records]}
        )
        assert ("#7: legacy: " in out.stdout) is held, (name, out.stdout)
