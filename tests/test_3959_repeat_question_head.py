"""#3959: `waits_on_decision`, which `state watch` asks, reads a question shipmill asked again by an
earlier repeat's answer only where both name the same head, or both name none, as `answers.settled`
does (D-182), so the watch agrees with the merge gate on a question asked again at a new head"""

from shipmill.domain.items import triage_text

from . import questions, threads

BOT = "shipmill-o[bot]"
ASK = "scope: docs/specs/144-decision-note.md's status line becomes approved"
OLD, NEW = "a" * 40, "b" * 40
ANSWER = ("amy", "OWNER", "1")


def asked(head: str | None) -> tuple[str, str, str]:
    """shipmill's question naming ASK, on a pull request at head, or on an issue when head is None"""
    return BOT, "NONE", questions.question(zone="scope", asked_for=(ASK,), head=head)


def test_3959_a_pr_question_asked_again_at_a_new_head_waits_with_only_the_older_answer() -> None:
    assert triage_text.waits_on_decision(threads.rows(asked(OLD), ANSWER, asked(NEW)), BOT)


def test_3959_a_pr_question_asked_again_at_the_same_head_reads_answered() -> None:
    assert not triage_text.waits_on_decision(threads.rows(asked(OLD), ANSWER, asked(OLD)), BOT)


def test_3959_an_issue_question_asked_again_naming_no_head_reads_answered() -> None:
    assert not triage_text.waits_on_decision(threads.rows(asked(None), ANSWER, asked(None)), BOT)


def test_3959_the_repeats_own_answer_decides_at_any_head() -> None:
    assert not triage_text.waits_on_decision(threads.rows(asked(OLD), ANSWER, asked(NEW), ANSWER), BOT)
