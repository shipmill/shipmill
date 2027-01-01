"""#3959: `waits_on_decision`, which `state watch` asks, reads a question shipmill asked again by an
earlier repeat's answer only where both name the same head, or both name none, as `answers.settled`
does (D-182), so the watch agrees with the merge gate on a question asked again at a new head"""

from typing import Any

from shipmill.domain.items import item_rules, triage_text
from shipmill.forge import item_facts

from . import questions, threads
from . import test_s171_one_answer as one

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


def repeated(head: str, *labels: str) -> dict[str, Any]:
    """An item's node whose question, answered at OLD, shipmill asked again at head"""
    first, again = (one.asks(n, head=at, asked_for=(one.ASK,)) for n, at in ((1, OLD), (3, head)))
    return one.issue(first, one.reply(2, 1), again, labels=labels)


def test_3959_the_facts_reader_waits_as_the_text_reader_does() -> None:
    """facts_wait, which the items cache's pull request row and the triage read over facts ask, reads
    a repeat as waits_on_decision does, so `state watch` and the listing name one state"""
    for head in (OLD, NEW):
        node = repeated(head, item_rules.DECISION_LABEL)
        by_text = triage_text.waits_on_decision(item_rules.comment_tuples(node, one.BOT), one.BOT, one.MAINTAINERS)
        by_facts = item_rules.facts_wait(item_facts.issue_facts(node, one.REPO, one.BOT), one.BOT, one.MAINTAINERS)
        assert by_facts == by_text == (head == NEW), head


def test_3959_the_gate_over_facts_reads_an_upstream_repeat_as_the_text_does() -> None:
    node = repeated(NEW, item_rules.DECISION_LABEL, item_rules.UPSTREAM_LABEL)
    facts = item_facts.issue_facts(node, one.REPO, one.BOT)
    said = triage_text.gated(node, one.BOT, False, None, one.MAINTAINERS)
    assert item_rules.gate_rule(facts, one.BOT, False, None, one.MAINTAINERS) == said
    assert said is not None and said[1].endswith(", asks the maintainer")
