"""Spec 143: domain operations with coded refusals, the relay family first. The operations'
shared types, the one JSON shape of a result and a refusal, a refusal per code, and
`decision veto`. No test reaches the network: GitHub is MintApi, gh a FakeGh"""

import json
from pathlib import Path

import pytest

from shipmill import operations
from shipmill.domain.errors import ShipmillError
from shipmill.domain.reference import ItemRef
from shipmill.ops.refusal import Code, Next, Refusal, Refused

from .test_app_gh import host
from .test_pr_gate_json import SCENARIOS

__all__ = ["host"]  # the fixture, shared with test_app_gh


# -- S-143-1 ---------------------------------------------------------------------------------


def test_s143_1_every_code_has_a_rule_source_and_only_failed_has_none() -> None:
    assert [code for code in Code if code.rule is None] == [Code.FAILED]
    with pytest.raises(ShipmillError, match="names no rule"):
        Refusal(Code.FAILED, "a read failed", rule="D-1")


def test_s143_1_refused_is_a_release_error_whose_fix_is_its_first_refusals() -> None:
    refused = Refused(
        [Refusal(Code.NOT_MAINTAINER, "a", None, Next.MAINTAINER), Refusal(Code.NO_OPEN_QUESTION, "b", "x")]
    )
    assert isinstance(refused, ShipmillError)
    assert (str(refused), refused.fix) == ("a; b", None)
    assert refused.lines() == ["NOT_MAINTAINER: a", "NO_OPEN_QUESTION: b"]
    assert Refused([Refusal(Code.BAD_ARGUMENTS, "c", "run it")]).fix == "run it"
    with pytest.raises(ShipmillError):
        Refused([])


def test_s143_1_a_refusal_names_a_narrower_rule_of_its_code_when_given() -> None:
    assert Refusal(Code.NO_OPEN_QUESTION, "m").source == "S-055-5"
    assert Refusal(Code.NO_OPEN_QUESTION, "m", rule="S-107-3").source == "S-107-3"


# -- S-143-6: a refusal per code, named -------------------------------------------------------

# the codes proved elsewhere, by the test that names them
CODED = "tests/test_coded_gh_refusals.py::"  # spec 154
S150 = "tests/test_s150_ask_decide.py::"
PR_GATE = "tests/test_pr_gate_json.py::"  # spec 154's pr_gate.py part
PR_GATE_CODES = tuple(SCENARIOS)
PR_OPEN = "tests/test_pr_open.py::"
REVERT = "tests/test_revert.py::"
RELAY = "tests/test_relay_commands.py::"
MOVES = "tests/test_project_moves.py::"
ELSEWHERE = {
    # spec 143's relay family, each refusal with nothing written
    Code.NOT_MAINTAINER: RELAY + "test_s107_1_with_no_maintainer_role_the_hosts_login_is_the_maintainer",
    Code.OPEN_QUESTION: MOVES + "test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused",
    Code.BAD_ARGUMENTS: MOVES + "test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused",
    Code.NOT_THIS_KIND: MOVES + "test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused",
    Code.ITEM_CLOSED: MOVES + "test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused",
    Code.MOVE_CONFLICT: MOVES + "test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused",
    Code.UNCLEAR_ANSWER: (
        "tests/test_goal_plan_answer.py::test_s107_5_an_answer_the_plans_reader_wouldnt_count_is_refused"
    ),
    Code.GOAL_NOT_OPEN: "tests/test_opportunity_moves.py::test_s108_8_a_move_its_reader_wouldnt_count_is_refused",
    Code.NOT_READ_BACK: (
        "tests/test_opportunity_moves.py::test_s108_9_a_reason_intake_would_read_first_refuses_another"
    ),
    Code.NO_DECIDED_COMMENT: "tests/test_decision_veto.py::test_s143_7_a_veto_with_no_decision_to_stop_is_refused",
    Code.NO_OPEN_QUESTION: (
        "tests/test_decision_answer.py::test_s107_3_an_item_with_no_question_names_the_command_that_fits"
    ),
    Code.NO_SUCH_OPTION: "tests/test_decision_answer.py::test_s107_3_an_answer_no_reader_counts_is_refused",
    Code.TEXT_EDITED: (
        "tests/test_s160_reading_once.py::"
        "test_s160_10_record_refuses_a_text_that_is_not_there_or_is_shipmills_own_or_was_edited_since"
    ),
    Code.RELAY_BY_OPERATION: "tests/test_app_gh_relay_question.py::test_s143_8_a_relay_by_hand_exits_2_before_any_read",
    Code.FAILED: (
        "tests/test_relay_commands.py::test_s171_3_a_first_write_that_may_have_landed_says_so_and_a_retry_finds_it"
    ),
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
    Code.CYCLE: "tests/test_s171_link.py::test_s041_11_a_parent_may_not_take_as_child_an_item_that_waits_on_it",
    Code.CROSS_REPO: "tests/test_s171_link.py::test_s171_27_a_link_the_product_doesnt_allow_is_refused_before_any_read",
    Code.ISSUE_ON_PULL_REQUEST: "tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote",
    Code.WAITS_ON_ITSELF: "tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote",
    Code.UNREAD_BLOCKER: "tests/test_s171_link.py::test_s171_27_a_blocker_the_writing_token_cant_read_is_named",
    Code.PLAN_KEPT: "tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote",
    Code.PRIVATE_NAMED: "tests/test_s171_link.py::test_s171_27_no_text_on_a_public_item_names_a_private_one",
    Code.RELATION_REFUSED: "tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote",
    Code.WAITED_CLOSED: "tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote",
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
    # spec 150: asking, deciding, and the allowing verdict, each triggered in its command's tests
    Code.QUESTION_BY_OPERATION: S150 + "test_s150_12_a_record_by_hand_is_refused_before_any_read",
    Code.DECIDED_BY_OPERATION: S150 + "test_s150_12_a_record_by_hand_is_refused_before_any_read",
    Code.VERDICT_BY_OPERATION: S150 + "test_s150_12_a_record_by_hand_is_refused_before_any_read",
    Code.UNKNOWN_ZONE: "tests/test_decision_ask.py::test_s150_3_each_rule_refuses_before_any_write",
    Code.ASKED_BEFORE: "tests/test_decision_ask.py::test_2737_a_repeat_of_an_answered_question_is_refused",
    Code.CHECKS_PENDING: "tests/test_decision_ask.py::test_1028_checks_running_or_failed_come_before_a_question",
    Code.CHECKS_FAILED: "tests/test_decision_ask.py::test_1028_checks_running_or_failed_come_before_a_question",
    Code.ADVISORY: "tests/test_decision_decide.py::test_s030_25_a_decision_on_a_known_vulnerability_is_asked",
    Code.NOT_NOTIFY: "tests/test_decision_decide.py::test_s150_8_a_zone_not_at_notify_names_its_level_and_way",
    Code.FILES_UNREADABLE: "tests/test_triage_verdict.py::test_s150_10_every_broken_rule_refuses_before_any_write",
    Code.RECORD_MARKER: "tests/test_triage_verdict.py::test_s150_10_every_broken_rule_refuses_before_any_write",
    # spec 154's pr_gate.py part: each condition triggered end to end in tests/test_pr_gate_json.py
    **dict.fromkeys(PR_GATE_CODES, PR_GATE + "test_s154_7_each_condition_refuses_with_its_code"),
    Code.APPROVED_SPEC_CHANGED: PR_GATE + "test_s154_7_a_spec_changing_approved_behaviour_is_approved_spec_changed",
    # spec 160: shipmill gh's write check, triggered in tests/test_s160_verdict_markers.py
    Code.SPEC_FOR_BY_OPERATION: "tests/test_s160_item_markers.py::"
    + "test_s160_3_shipmill_gh_refuses_a_spec_for_pair_by_hand_but_not_spec_opens_own",
    Code.WRITER_BY_OPERATION: "tests/test_s160_writer_guard.py::"
    + "test_s160_3_a_hand_pair_of_each_kind_no_session_writes_is_refused_on_create",
    Code.PULL_REQUEST_BY_OPERATION: "tests/test_s156_pull_by_operation.py::"
    + "test_s156_8_opening_a_pull_request_by_hand_is_refused_by_its_command",
    Code.MARKER_MALFORMED: "tests/test_s160_verdict_markers.py::"
    + "test_s160_7_shipmill_gh_refuses_a_malformed_pair_with_its_line_and_why",
    # spec 156: pr open, each triggered in tests/test_pr_open.py
    Code.PLAN_INCOMPLETE: PR_OPEN + "test_s156_2_a_missing_line_and_an_unlisted_goal_are_named_in_one_call",
    Code.SERVES_UNLISTED: PR_OPEN + "test_s156_2_a_missing_line_and_an_unlisted_goal_are_named_in_one_call",
    Code.DIRECTION_UNREADABLE: PR_OPEN + "test_s156_4_an_unreadable_direction_names_product_check",
    Code.ORIGIN_SESSION: PR_OPEN + "test_s156_5_a_session_that_names_no_origin_is_refused",
    # spec 171 slice 19: spec open, each triggered in tests/test_spec_open.py
    Code.SPEC_UNREADY: "tests/test_spec_open.py::test_s053_5_a_spec_not_approved_is_refused",
    Code.BRANCH_TAKEN: "tests/test_spec_open.py::test_s053_6_a_spec_branch_on_origin_is_refused_and_left_alone",
    # spec 171 slice 17: review record in a checkout with no App, triggered in tests/test_review_record.py
    Code.APP_ALONE: "tests/test_review_record.py::test_s055_16_without_app_id_it_is_refused_even_as_the_host",
    # spec 171 slice 20: revert open, each triggered in tests/test_revert.py
    Code.REVERT_OFF: REVERT + "test_s079_8_observe_on_the_default_branch_refuses_before_any_github_read",
    Code.RUN_NOT_FAILED: REVERT + "test_s079_8_a_run_naming_no_failed_check_of_the_head_is_refused",
    Code.NOT_REVERTABLE: REVERT + "test_s079_8_a_merge_a_tag_holds_is_refused",
    Code.ALREADY_REPAIRED: REVERT + "test_s079_8_an_open_pull_request_repairing_the_run_is_refused",
    Code.BRANCH_TAKEN: REVERT + "test_s171_35_a_branch_that_holds_other_commits_is_refused",
    Code.REVERT_CONFLICTS: REVERT + "test_s079_9_a_revert_that_conflicts_names_the_files_and_pushes_nothing",
}


def test_s143_6_every_code_has_a_test_that_triggers_it() -> None:
    assert set(ELSEWHERE) == set(Code)


def test_3242_no_code_names_a_superseded_rule() -> None:
    decisions = (Path(__file__).resolve().parents[1] / "docs" / "decisions.md").read_text(encoding="utf-8")
    entries = {entry.partition(":")[0]: entry for entry in decisions.split("\n## ")[1:]}
    named = {code: code.rule for code in Code if code.rule is not None and code.rule.startswith("D-")}
    assert {code: rule for code, rule in named.items() if "\n- Superseded by:" in entries[rule]} == {}


def test_s143_3_a_failure_after_the_relay_names_what_it_wrote() -> None:
    found = json.loads(operations.as_json("project focus", "o/r#7", ShipmillError("label failed"), "https://x/1"))
    assert (found["ok"], found["written"], found["refusals"][0]["code"]) == (False, "https://x/1", "FAILED")
    written = operations.Written("needs-decision is still on", "https://x/2", touched=(ItemRef("o/r", 7),))
    assert json.loads(operations.as_json("project hold", "o/r#7", written))["written"] == "https://x/2"
    assert "written" not in json.loads(operations.as_json("project hold", "o/r#7", ShipmillError("read failed")))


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
