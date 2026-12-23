"""Spec 143: domain operations with coded refusals, the relay family first. The operations'
shared types, the one JSON shape of a result and a refusal, a refusal per code, and
`decision veto`. No test reaches the network: GitHub is MintApi, gh a FakeGh"""

import dataclasses
import datetime as dt
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill import answer, decision_note, decision_veto, model, moves, operations, question_family
from shipmill.agent_marker import marked
from shipmill.answer import Comment, Composed, Kind
from shipmill.cli import main
from shipmill.decision_label import _triage
from shipmill.decision_note import NoteRequest
from shipmill.decision_veto import VetoRequest
from shipmill.errors import ReleaseError
from shipmill.model import ItemRef
from shipmill.operations import Code, Done, Next, Refusal, Refused

from . import questions
from . import writes as wt
from .test_answer import BOT, MAINTAINERS, QUESTION, FakeHub, asked, at, compose, decision, goal_plan, item, opportunity
from .test_app import FakeSigner
from .test_app_gh import Host, checkout, host
from .test_app_gh_relay_question import HOST_CONFIG
from .test_app_token import MintApi
from .test_moves import FakeGh, intake
from .test_plans import POSTED as PLAN
from .test_pr_gate_json import SCENARIOS

__all__ = ["host"]  # the fixture, shared with test_app_gh

DECIDED = questions.decided("contract-change", dt.datetime(2026, 12, 2, 14, tzinfo=dt.UTC), "rename the flag", to="amy")


def codes(raised: pytest.ExceptionInfo[Refused]) -> list[Code]:
    return [r.code for r in raised.value.refusals]


# -- S-143-1 ---------------------------------------------------------------------------------


def test_s143_1_every_code_has_a_rule_source_and_only_failed_has_none() -> None:
    assert set(operations.RULES) == set(Code)
    assert [code for code, rule in operations.RULES.items() if rule is None] == [Code.FAILED]
    with pytest.raises(ReleaseError, match="names no rule"):
        Refusal(Code.FAILED, "a read failed", rule="D-1")


def test_s143_1_refused_is_a_release_error_whose_fix_is_its_first_refusals() -> None:
    refused = Refused(
        [Refusal(Code.NOT_MAINTAINER, "a", None, Next.MAINTAINER), Refusal(Code.NO_OPEN_QUESTION, "b", "x")]
    )
    assert isinstance(refused, ReleaseError)
    assert (str(refused), refused.fix) == ("a; b", None)
    assert refused.lines() == ["NOT_MAINTAINER: a", "NO_OPEN_QUESTION: b"]
    assert Refused([Refusal(Code.BAD_ARGUMENTS, "c", "run it")]).fix == "run it"
    with pytest.raises(ReleaseError):
        Refused([])


def test_s143_1_a_refusal_names_a_narrower_rule_of_its_code_when_given() -> None:
    assert Refusal(Code.NO_OPEN_QUESTION, "m").source == "S-055-5"
    assert Refusal(Code.NO_OPEN_QUESTION, "m", rule="S-107-3").source == "S-107-3"


# -- S-143-6: a refusal per code, named -------------------------------------------------------

GOALS = frozenset({"G-1"})


def _not_maintainer() -> None:
    answer.compose(
        item(["needs-decision"], [asked()]),
        dataclasses.replace(decision("1"), by="zed"),
        BOT,
        MAINTAINERS,
        lambda: GOALS,
    )


def _no_open_question() -> None:
    compose(item(), decision("1"))


def _open_question() -> None:
    decision_note.compose(item(["needs-decision"], [asked()]), NoteRequest(7, "amy", "keep it"), BOT, MAINTAINERS)


def _no_such_option() -> None:
    compose(item(["needs-decision"], [asked()]), decision("9"))


def _bad_arguments() -> None:
    compose(item(["needs-decision"], [asked()]), decision(None, own="  "))


def _not_this_kind() -> None:
    compose(item(), goal_plan("accept"))


def _item_closed() -> None:
    compose(item(["goal-plan"], body=PLAN, open_=False), goal_plan("accept"))


def _unclear_answer() -> None:
    compose(item(["goal-plan"], body=PLAN), goal_plan("hold", until="whenever it suits"))


def _goal_not_open() -> None:
    compose(item(["opportunity", "planned"]), opportunity("G-99"))


def _move_conflict() -> None:
    request = moves.OpportunityRequest("decline", 7, "amy", reason="not now")
    moves.compose_opportunity(item(["opportunity", "planned"]), request, BOT, MAINTAINERS, lambda: GOALS)


def _not_read_back() -> None:
    body = "Decision by `@amy`, relayed by Claude Code\n\naccept"  # a legacy relay: no marker to read back
    plan = item(["goal-plan"], body=PLAN)
    answer.read_back(plan, Composed(Kind.PLAN, body, False), goal_plan("accept"), BOT, MAINTAINERS)


def _no_decided_comment() -> None:
    decision_veto.compose(item(), VetoRequest(7, "amy", "keep it"), BOT, MAINTAINERS)


# each code and the case that raises it; RELAY_BY_OPERATION and FAILED have their own tests below
TRIGGERS: dict[Code, Callable[[], None]] = {
    Code.NOT_MAINTAINER: _not_maintainer,
    Code.NO_OPEN_QUESTION: _no_open_question,
    Code.OPEN_QUESTION: _open_question,
    Code.NO_SUCH_OPTION: _no_such_option,
    Code.BAD_ARGUMENTS: _bad_arguments,
    Code.NOT_THIS_KIND: _not_this_kind,
    Code.ITEM_CLOSED: _item_closed,
    Code.UNCLEAR_ANSWER: _unclear_answer,
    Code.GOAL_NOT_OPEN: _goal_not_open,
    Code.MOVE_CONFLICT: _move_conflict,
    Code.NOT_READ_BACK: _not_read_back,
    Code.NO_DECIDED_COMMENT: _no_decided_comment,
}
# the codes proved elsewhere, by the test that names them
CODED = "tests/test_coded_gh_refusals.py::"  # spec 154
S150 = "tests/test_s150_ask_decide.py::"
PR_GATE = "tests/test_pr_gate_json.py::"  # spec 154's pr_gate.py part
PR_GATE_CODES = tuple(SCENARIOS)
PR_OPEN = "tests/test_pr_open.py::"
ELSEWHERE = {
    Code.TEXT_EDITED: (
        "tests/test_s160_reading_once.py::"
        "test_s160_10_record_refuses_a_text_that_is_not_there_or_is_shipmills_own_or_was_edited_since"
    ),
    Code.RELAY_BY_OPERATION: "tests/test_app_gh_relay_question.py::test_s143_8_a_relay_by_hand_exits_2_before_any_read",
    Code.FAILED: "tests/test_operations.py::test_s143_5_a_failed_read_is_refused_as_failed",
    Code.INTERNAL: "tests/test_s166_ops.py::test_s166_12_an_unexpected_exception_renders_internal_and_exits_1",
    # spec 145: the pool's operations, each triggered by its test in tests/test_pool.py
    Code.NOT_OPEN: "tests/test_pool.py::test_s145_5_each_rule_refuses_with_nothing_written",
    Code.ALREADY_LINKED: "tests/test_pool.py::test_s145_5_each_rule_refuses_with_nothing_written",
    Code.LINK_CYCLE: "tests/test_pool.py::test_s145_5_each_rule_refuses_with_nothing_written",
    Code.OTHER_REPO: "tests/test_pool.py::test_s145_10_take_refuses_another_repositorys_item",
    Code.PROPOSAL_DECLINED: "tests/test_pool.py::test_s145_5_a_declined_cluster_is_refused",
    Code.PROPOSAL_UNKNOWN: (
        "tests/test_pool.py::test_s145_10_take_refuses_unknown_stale_and_declined_with_nothing_written"
    ),
    Code.PROPOSAL_STALE: "tests/test_pool.py::test_s145_10_take_refuses_a_cluster_whose_links_are_there_already",
    Code.MAINTAINER_MOVE: "tests/test_pool.py::test_s145_8_focus_no_goal_and_idle_goal_are_the_maintainers_moves",
    Code.LEVEL_PROPOSES: "tests/test_pool.py::test_s145_9_at_never_it_refuses_level_proposes",
    Code.LINK_REFUSED: "tests/test_pool.py::test_s145_10_a_refused_link_is_link_refused_and_a_failed_write_is_failed",
    # spec 147: progress, wait, and the hand-written wait, each triggered in tests/test_progress_wait.py
    Code.WAIT_BY_OPERATION: (
        "tests/test_progress_wait.py::test_s147_10_a_hand_written_waits_on_marker_is_refused_before_any_read"
    ),
    Code.MENTION: "tests/test_progress_wait.py::test_s147_2_mention_and_marker_refuse_together_with_nothing_written",
    Code.MARKER_IN_TEXT: (
        "tests/test_progress_wait.py::test_s147_2_mention_and_marker_refuse_together_with_nothing_written"
    ),
    Code.TOO_LONG: "tests/test_progress_wait.py::test_s147_2_each_text_rule_refuses_before_any_write",
    Code.LEAK: "tests/test_progress_wait.py::test_s147_2_a_leak_refuses_naming_its_kind_and_never_the_term",
    Code.CYCLE: "tests/test_progress_wait.py::test_s147_7_a_cycle_chains_py_finds_refuses_before_the_hold",
    Code.CROSS_REPO: "tests/test_progress_wait.py::test_s147_7_another_repos_item_in_a_component_refuses_cross_repo",
    Code.ISSUE_ON_PULL_REQUEST: "tests/test_progress_wait.py::test_s147_9_chains_link_json_prints_the_state_and_codes",
    Code.WAITS_ON_ITSELF: "tests/test_progress_wait.py::test_s147_7_each_rule_refuses_before_any_write",
    Code.WAITED_CLOSED: "tests/test_progress_wait.py::test_s147_7_each_rule_refuses_before_any_write",
    Code.SHORT_HEAD: CODED + "test_s154_2_a_short_head_is_short_head_before_any_token",
    Code.METHOD_NOT_ALLOWED: CODED + "test_s154_2_a_method_only_a_setting_clears_is_the_maintainers",
    Code.LEVELS_UNREADABLE: CODED + "test_s154_3_an_unset_origin_head_is_levels_unreadable_naming_set_head",
    Code.MERGE_OTHER_REPO: CODED + "test_s154_3_a_pull_request_in_another_repo_is_merge_other_repo",
    Code.DECISION_LABELLED: CODED + "test_s154_3_the_needs_decision_label_is_decision_labelled",
    Code.ZONE_NEVER: CODED + "test_s154_3_a_never_zone_is_zone_never_naming_s030_13",
    Code.GATE_NO_VERDICT: CODED + "test_s154_3_a_gate_with_no_verdict_is_gate_no_verdict",
    Code.GATE_NOT_READY: CODED + "test_s154_3_a_verdict_but_ready_is_gate_not_ready_with_the_gates_lines",
    Code.GATE_QUEUED: CODED + "test_s154_3_queued_is_gate_queued_and_still_labelled",
    Code.HEAD_MOVED: CODED + "test_s154_3_a_pin_to_another_head_is_head_moved",
    # spec 150: asking, deciding, and the allowing verdict, each triggered in tests/test_s150_ask_decide.py
    Code.QUESTION_BY_OPERATION: S150 + "test_s150_12_a_record_by_hand_is_refused_before_any_read",
    Code.DECIDED_BY_OPERATION: S150 + "test_s150_12_a_record_by_hand_is_refused_before_any_read",
    Code.VERDICT_BY_OPERATION: S150 + "test_s150_12_a_record_by_hand_is_refused_before_any_read",
    Code.UNKNOWN_ZONE: S150 + "test_s150_3_each_rule_refuses_before_any_write",
    Code.ASKED_BEFORE: S150 + "test_s150_3_a_repeat_of_an_answered_question_refuses_naming_it",
    Code.CHECKS_PENDING: S150 + "test_s150_2_a_pull_request_with_checks_running_or_failed_refuses",
    Code.CHECKS_FAILED: S150 + "test_s150_2_a_pull_request_with_checks_running_or_failed_refuses",
    Code.ADVISORY: S150 + "test_s150_8_an_advisory_and_an_unknown_zone_refuse_together",
    Code.NOT_NOTIFY: S150 + "test_s150_8_a_zone_not_at_notify_refuses_naming_its_level",
    Code.FILES_UNREADABLE: S150 + "test_s150_10_each_rule_refuses_before_any_write",
    Code.RECORD_MARKER: S150 + "test_s150_11_mention_marker_too_long_and_leak_refuse_before_any_write",
    # spec 154's pr_gate.py part: each condition triggered end to end in tests/test_pr_gate_json.py
    **dict.fromkeys(PR_GATE_CODES, PR_GATE + "test_s154_7_each_condition_refuses_with_its_code"),
    Code.APPROVED_SPEC_CHANGED: PR_GATE + "test_s154_7_a_spec_changing_approved_behaviour_is_approved_spec_changed",
    # spec 160: shipmill gh's write check, triggered in tests/test_s160_verdict_markers.py
    Code.SPEC_FOR_BY_OPERATION: "tests/test_s160_item_markers.py::"
    + "test_s160_3_shipmill_gh_refuses_a_spec_for_pair_by_hand_but_not_spec_opens_own",
    Code.WRITER_BY_OPERATION: "tests/test_s160_writer_guard.py::"
    + "test_s160_3_a_hand_pair_of_each_kind_no_session_writes_is_refused_on_create",
    Code.MARKER_MALFORMED: "tests/test_s160_verdict_markers.py::"
    + "test_s160_7_shipmill_gh_refuses_a_malformed_pair_with_its_line_and_why",
    # spec 156: pr open, each triggered in tests/test_pr_open.py
    Code.PLAN_INCOMPLETE: PR_OPEN + "test_s156_2_missing_files_refuses_plan_incomplete_naming_the_flag",
    Code.SERVES_UNLISTED: PR_OPEN + "test_s156_2_an_unlisted_goal_refuses_with_plan_problems_line",
    Code.DIRECTION_UNREADABLE: PR_OPEN + "test_s156_4_an_unreadable_direction_refuses_naming_product_check",
    Code.ORIGIN_SESSION: PR_OPEN + "test_s156_5_session_given_in_a_gate_session_refuses",
}


def test_s143_6_every_code_has_a_test_that_triggers_it() -> None:
    assert set(TRIGGERS) | set(ELSEWHERE) == set(Code)
    assert not set(TRIGGERS) & set(ELSEWHERE)


@pytest.mark.parametrize("code", list(TRIGGERS), ids=[c.value for c in TRIGGERS])
def test_s143_6_each_relay_refusal_carries_its_code(code: Code) -> None:
    with pytest.raises(Refused) as raised:
        TRIGGERS[code]()
    assert codes(raised) == [code]
    assert raised.value.refusals[0].source is not None


# -- S-143-4 ---------------------------------------------------------------------------------


def test_s143_4_decision_answer_reports_every_independent_rule_at_once() -> None:
    req = dataclasses.replace(decision("1"), by="zed")
    with pytest.raises(Refused) as raised:
        answer.compose(item(), req, BOT, MAINTAINERS, lambda: GOALS)
    assert codes(raised) == [Code.NOT_MAINTAINER, Code.NO_OPEN_QUESTION]
    first, second = raised.value.refusals
    assert (first.next, second.next) == (Next.MAINTAINER, Next.YOU)
    assert second.fix is not None and "decision note 7 --by zed" in second.fix


def test_s143_4_decision_note_and_veto_report_both_too() -> None:
    with pytest.raises(Refused) as raised:
        decision_note.compose(item(["needs-decision"], [asked()]), NoteRequest(7, "zed", "x"), BOT, MAINTAINERS)
    assert codes(raised) == [Code.NOT_MAINTAINER, Code.OPEN_QUESTION]
    with pytest.raises(Refused) as raised:
        decision_veto.compose(item(), VetoRequest(7, "zed"), BOT, MAINTAINERS)
    assert codes(raised) == [Code.NOT_MAINTAINER, Code.NO_DECIDED_COMMENT]


# -- S-143-7: decision veto --------------------------------------------------------------------


def _decided_item(*after: Comment) -> answer.Item:
    return item([], [Comment(BOT, "NONE", DECIDED, at(1)), *after])


def test_s143_7_decision_veto_writes_a_relay_read_as_the_maintainers_veto() -> None:
    hub = FakeHub(_decided_item())
    said: list[str] = []
    done = decision_veto.run(VetoRequest(7, "amy", "keep the flag"), hub, MAINTAINERS, said.append)
    [(_, body)] = hub.written
    assert body == (
        "Decision by `@amy`: their own answer: a veto.\n<!-- shipmill:relay by=amy own=yes veto=yes -->\n\n"
        "Relayed by Claude Code.\nInstead: keep the flag"
    )
    url = "https://github.com/o/r/issues/7#issuecomment-1"
    assert done == Done(url, False, False, touched=(ItemRef("o/r", 7),), wrote=(wt.posted(url, body),))
    ts = _triage()
    comments = _decided_item(Comment(BOT, "NONE", marked(body), at(5))).triage_comments(BOT)
    assert ts.vetoed(comments, BOT, MAINTAINERS) == "amy"  # D-103: read as amy's veto
    relay = question_family.relay(marked(body), question_family.REPO)
    assert relay is not None and (relay.by, relay.own, relay.veto, relay.refused) == ("amy", True, True, None)


def test_s143_7_a_bare_veto_and_a_dry_run() -> None:
    hub = FakeHub(_decided_item())
    said: list[str] = []
    done = decision_veto.run(VetoRequest(7, "amy", dry_run=True), hub, MAINTAINERS, said.append)
    assert said == [
        "Decision by `@amy`: their own answer: a veto.\n<!-- shipmill:relay by=amy own=yes veto=yes -->\n\n"
        "Relayed by Claude Code."
    ]
    assert (done.dry_run, done.comment, hub.written) == (True, None, [])


def test_s143_7_a_veto_with_no_decided_marker_or_one_vetoed_already_is_refused() -> None:
    with pytest.raises(Refused) as raised:
        decision_veto.compose(item(), VetoRequest(7, "amy"), BOT, MAINTAINERS)
    assert codes(raised) == [Code.NO_DECIDED_COMMENT]
    outsider = item([], [Comment("stranger", "NONE", DECIDED, at(1))])
    with pytest.raises(Refused):
        decision_veto.compose(outsider, VetoRequest(7, "amy"), BOT, MAINTAINERS)
    pair = question_family.relay_pair(question_family.REPO, by="amy", own=True, veto=True)
    veto = Comment(BOT, "NONE", marked(f"{pair}\n\nRelayed by Claude Code."), at(2))
    with pytest.raises(Refused, match="vetoed already") as raised:
        decision_veto.compose(_decided_item(veto), VetoRequest(7, "amy"), BOT, MAINTAINERS)
    assert codes(raised) == [Code.NO_DECIDED_COMMENT]


def test_2960_a_legacy_veto_relay_is_no_veto() -> None:
    """spec 160 section 6: the legacy veto relay is prose no reader reads, so the decided comment
    stands unvetoed and `decision veto` still writes one"""
    legacy = Comment(BOT, "NONE", marked("Decision by `@amy`, relayed by Claude Code\n\nown: veto"), at(2))
    found = _decided_item(legacy)
    assert _triage().vetoed(found.triage_comments(BOT), BOT, MAINTAINERS) is None
    assert "veto=yes" in decision_veto.compose(found, VetoRequest(7, "amy"), BOT, MAINTAINERS)


# -- S-143-2, S-143-3, S-143-5: the CLI's --json ---------------------------------------------


@dataclass
class ThreadGh(FakeGh):
    """FakeGh whose item carries the given comments, (login, association, body) each"""

    thread: tuple[tuple[str, str, str], ...] = ()
    fail_item: bool = False

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        if args[:2] == ["api", "--paginate"] and args[2].endswith("/comments"):
            self.calls.append(args)
            rows = [
                json.dumps([login, assoc, body, at(i + 1), str(100 + i)])
                for i, (login, assoc, body) in enumerate(self.thread)
            ]
            return 0, "".join(f"{row}\n" for row in rows)
        if self.fail_item and args[0] == "api" and args[1:2] != ["graphql"] and "--paginate" not in args:
            self.calls.append(args)
            return 1, "HTTP 502\n"
        return super().__call__(argv, env)


def _run(root: Path, host: Host, gh: FakeGh, *args: str, by: str = "amy") -> int:
    return main(
        ["--repo", str(root), *args, "--by", by],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
        state=intake(),
    )


def _writes(gh: FakeGh) -> list[list[str]]:
    return [call for call in gh.calls if wt.step(call) in (wt.COMMENT, ["issue", "edit"], ["pr", "comment"])]


def test_s143_2_decision_answer_json_prints_one_result(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=("needs-decision",), thread=((BOT, "NONE", marked(QUESTION)),))
    assert _run(root, host, gh, "decision", "answer", "7", "1", "--json") == 0
    out, err = capsys.readouterr()
    found = json.loads(out)
    assert found["ok"] is True and found["operation"] == "decision answer" and found["item"].endswith("#7")
    assert found["result"] == {
        "comment": "https://github.com/o/r/issues/7#issuecomment-1",
        "dry_run": False,
        "label_removed": True,
    }
    assert err == ""


@pytest.mark.parametrize(
    ("args", "thread", "removed"),
    [
        (("decision", "note", "7", "--text", "keep it"), (), False),
        (("decision", "veto", "7", "--text", "keep it"), ((BOT, "NONE", DECIDED),), False),
    ],
    ids=["note", "veto"],
)
def test_s143_2_note_and_veto_json_print_one_result(
    tmp_path: Path,
    host: Host,
    capsys: pytest.CaptureFixture[str],
    args: tuple[str, ...],
    thread: tuple[tuple[str, str, str], ...],
    removed: bool,
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=(), thread=thread)
    assert _run(root, host, gh, *args, "--json") == 0
    found = json.loads(capsys.readouterr().out)
    assert found["ok"] is True and found["operation"] == f"decision {args[1]}"
    assert found["result"]["label_removed"] is removed and found["result"]["comment"]


def test_s143_2_a_dry_run_json_carries_the_lines(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=())
    assert _run(root, host, gh, "decision", "note", "7", "--text", "keep it", "--dry-run", "--json") == 0
    found = json.loads(capsys.readouterr().out)
    assert found["result"]["dry_run"] is True and found["result"]["comment"] is None
    assert found["result"]["lines"][0].startswith("Decision note by `@amy`: keep it.\n")
    assert _writes(gh) == []


def test_s143_2_project_and_opportunity_moves_take_json(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    assert _run(root, host, FakeGh(), "project", "focus", "7", "--json") == 0
    assert json.loads(capsys.readouterr().out)["operation"] == "project focus"


def test_s143_3_a_refusal_json_prints_every_refusal_writes_nothing_and_exits_2(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=())
    assert _run(root, host, gh, "decision", "answer", "7", "1", "--json", by="zed") == 2
    out, err = capsys.readouterr()
    found = json.loads(out)
    assert (found["ok"], found["operation"]) == (False, "decision answer")
    assert [r["code"] for r in found["refusals"]] == ["NOT_MAINTAINER", "NO_OPEN_QUESTION"]
    for refusal in found["refusals"]:
        assert set(refusal) == {"code", "rule", "message", "fix", "next"}
    assert [r["next"] for r in found["refusals"]] == ["maintainer", "you"]
    assert found["refusals"][1]["rule"] == "S-107-3"
    assert err == "" and _writes(gh) == []


def test_s143_3_without_json_each_refusal_line_starts_with_its_code(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=())
    with pytest.raises(Refused) as raised:
        _run(root, host, gh, "decision", "answer", "7", "1", by="zed")
    assert raised.value.lines()[0].startswith("NOT_MAINTAINER: --by zed")
    assert _writes(gh) == []


def test_s143_3_a_failure_after_the_relay_names_what_it_wrote() -> None:
    found = json.loads(operations.as_json("project focus", "o/r#7", ReleaseError("label failed"), "https://x/1"))
    assert (found["ok"], found["written"], found["refusals"][0]["code"]) == (False, "https://x/1", "FAILED")
    written = operations.Written("needs-decision is still on", "https://x/2", touched=(ItemRef("o/r", 7),))
    assert json.loads(operations.as_json("decision answer", "o/r#7", written))["written"] == "https://x/2"
    assert "written" not in json.loads(operations.as_json("decision answer", "o/r#7", ReleaseError("read failed")))


def test_s143_3_decision_answer_raises_written_when_the_label_stays() -> None:
    @dataclass
    class StuckHub(FakeHub):
        def unlabel(self, found: answer.Item) -> model.Labelled:
            raise ReleaseError("HTTP 502")

    hub = StuckHub(item(["needs-decision"], [asked()]))
    with pytest.raises(operations.Written) as raised:
        answer.run(decision("1"), hub, MAINTAINERS, lambda: GOALS, lambda _line: None)
    assert raised.value.comment == "https://github.com/o/r/issues/7#issuecomment-1"


def test_s143_5_a_failed_read_is_refused_as_failed(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=(), fail_item=True)
    assert _run(root, host, gh, "decision", "note", "7", "--text", "keep it", "--json") == 2
    [refusal] = json.loads(capsys.readouterr().out)["refusals"]
    assert (refusal["code"], refusal["rule"], refusal["fix"], refusal["next"]) == ("FAILED", None, None, "you")
    assert _writes(gh) == []


# -- S-143-10: the skills name the operations ------------------------------------------------

SKILLS = Path(__file__).resolve().parents[1] / "skills"


@pytest.mark.parametrize("doc", ["comments.md", "needs-decision.md"])
def test_s143_10_the_protocol_names_the_relay_commands(doc: str) -> None:
    text = (SKILLS / "github-issue-triage" / "references" / doc).read_text(encoding="utf-8")
    for command in ("decision answer", "decision note", "decision veto"):
        assert f"shipmill {command}" in text
    assert "RELAY_BY_OPERATION" in text


def test_s143_10_no_skill_tells_a_session_to_post_a_relay_by_hand() -> None:
    found = []
    for path in sorted(SKILLS.rglob("*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            names_relay = "relay" in line.lower() or "Decision by" in line
            posts = any(form in line for form in ("gh issue comment", "gh pr comment"))
            forbids = any(word in line for word in ("never", "Never", "refuse", "RELAY_BY_OPERATION"))
            if names_relay and posts and not forbids:
                found.append(f"{path.relative_to(SKILLS)}:{number}")
    assert found == []
