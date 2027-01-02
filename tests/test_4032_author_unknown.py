"""Issue 4032, section 3: an issue whose author isn't known, on a host without the key of the App in
[agents] app_id. What doesn't turn on the author is still said, a Bot's trusted association is read
before its author is called unknown, and `state triage` says why it reads UNTRUSTED where the watch
reads AUTHOR_UNKNOWN"""

from dataclasses import replace
from pathlib import Path

from shipmill.commands import state_triage
from shipmill.domain.gate.watch_row import made as made_row
from shipmill.domain.gate.watch_tiers import hold_fix
from shipmill.domain.items import issue_origin, triage_text
from shipmill.domain.items.issue_origin import WrittenBy
from tests import test_s158_triage_facts as nodes

from .test_4027_issue_origin import APP, BUG, NUMBER, answered, in_answer, node


def unread_authors(answer: dict[str, object]) -> int:
    gaps = answer["unread"]
    assert isinstance(gaps, list)
    return sum(int(gap["count"]) for gap in gaps if gap["part"] == "issue_authors")


def test_the_question_on_an_issue_of_an_unknown_author_is_the_maintainers(tmp_path: Path) -> None:
    """(a) The question waits on the maintainer whoever opened the issue: its label stands for it where the
    App's login isn't known (item_rules.question_open)"""
    made = replace(BUG, labels=("bug", "needs-decision"))
    answer = answered(tmp_path, node(made, APP, "NONE", nodes.said(nodes.QUESTION, nodes.BOT, "NONE", 1)))
    where = in_answer(answer)
    assert (where["group"], where["action"]) == ("waits_on_you", "answer")
    assert unread_authors(answer) == 1  # its author still isn't known, and status still says so


def test_a_hold_an_app_opened_is_the_maintainers_to_lift_where_its_author_is_not_known(tmp_path: Path) -> None:
    """(a) A hold stops the factory whoever opened it, so the maintainer is told to lift it"""
    made = replace(BUG, labels=("shipmill-hold",))
    hold = made_row("HOLD", f"#{NUMBER}", "Stop; opened by @shipmill-app[bot]", hold_fix(NUMBER, "o/r"))
    answer = answered(tmp_path, node(made, APP), hold)
    where = in_answer(answer)
    assert (where["group"], where["action"]) == ("waits_on_you", "lift_hold")
    assert unread_authors(answer) == 1


def test_a_bots_trusted_association_is_read_before_its_author_is_called_unknown() -> None:
    """(b) An OWNER, MEMBER or COLLABORATOR is trusted (D-16) whether or not the App's login is known"""
    opened = lambda: issue_origin.Opened((), ())  # noqa: E731
    for association in ("OWNER", "MEMBER", "COLLABORATOR"):
        wrote = issue_origin.Wrote("deploy-app[bot]", association, True)
        assert issue_origin.origin(wrote, opened, None, app_unread=True).origin is WrittenBy.PERSON
        assert triage_text.gated(node(BUG, APP, association), None, True, app_unread=True) is None
    for association in ("NONE", "CONTRIBUTOR"):
        wrote = issue_origin.Wrote("deploy-app[bot]", association, True)
        assert issue_origin.origin(wrote, opened, None, app_unread=True).origin is WrittenBy.UNKNOWN


def entry(state: str) -> str:
    """A state's entry in `state triage`'s help: its line and the lines indented under it"""
    lines = (state_triage.__doc__ or "").splitlines()
    [start] = [n for n, line in enumerate(lines) if line.startswith(f"  {state} ")]
    rest = lines[start + 1 :]
    under = next((n for n, line in enumerate(rest) if not line.startswith(" " * 19)), len(rest))
    return " ".join(line.strip() for line in [lines[start], *rest[:under]])


def test_state_triage_says_why_it_reads_untrusted_where_the_watch_reads_author_unknown() -> None:
    """(c) `state triage` takes nothing from the config but its flags, so without --bot-login it doesn't know the
    config names an App, and reads the App's issue as any other Bot's"""
    item = node(BUG, APP)
    assert (triage_text.gated(item, None, True) or ("",))[0] == "UNTRUSTED"
    assert (triage_text.gated(item, None, True, app_unread=True) or ("",))[0] == "AUTHOR_UNKNOWN"
    said = entry("AUTHOR_UNKNOWN")
    assert "without --bot-login" in said and "UNTRUSTED" in said and "`state watch`" in said
