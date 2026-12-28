"""#3619: the release planner's veto windows read a maintainer's veto as the triage read and the
merge gate do (S-171-47, D-62): where the App is set, a person's comment holding a pasted agent
marker line is still that person's, so its reading's `veto=yes` holds the lane; without the App the
marker keeps the comment out, as before"""

import datetime as dt
from typing import cast

from shipmill.domain.release import veto
from shipmill.domain.release.hub_items import IssueComment
from shipmill.github import GitHub
from shipmill.item_marks import HOME

from . import questions, threads

APP = "shipmill"  # the App's Bot login
DECIDED_AT = dt.datetime(2026, 10, 1, 9, tzinfo=dt.UTC)
LATER = DECIDED_AT + dt.timedelta(hours=1)
NOW = DECIDED_AT + dt.timedelta(days=30)  # the window's until is long past
PASTED = "veto: keep it open\n\n<!-- shipmill:agent -->"
QUOTED = "veto: keep it open\n\n> <!-- shipmill:agent -->"


class Apps:
    """The one App GitHub knows, by its Bot login"""

    def app_id(self, login: str) -> int:
        assert login == APP, login
        return 7


def trust(app_id: int | None) -> veto.Trust:
    return veto.Trust(cast(GitHub, Apps()), app_id)


def thread(body: str, author: str = "amy", bot: bool = False) -> list[IssueComment]:
    """The App's decided marker, a comment after it, and the App's reading of that comment
    recording `veto=yes`"""
    decision = IssueComment(APP, True, "NONE", DECIDED_AT, questions.decided("triage-verdict", DECIDED_AT), 1)
    typed = IssueComment(author, bot, "NONE" if bot else "OWNER", LATER, body, 2)
    stamp = LATER.strftime("%Y-%m-%dT%H:%M:%SZ")
    reading = IssueComment(APP, True, "NONE", LATER, threads.reading(2, stamp, repo=HOME, veto=True), 3)
    return [decision, typed, reading]


def test_3619_with_the_app_set_a_maintainers_veto_holding_a_pasted_agent_line_holds_the_lane() -> None:
    [window] = veto.windows("#5", thread(PASTED), NOW, trust(7))
    assert window.vetoed


def test_3619_without_the_app_a_pasted_agent_line_keeps_the_comment_out() -> None:
    assert not any(w.vetoed for w in veto.windows("#5", thread(PASTED), NOW, trust(None)))


def test_3619_a_quoted_agent_line_is_no_marker() -> None:
    [window] = veto.windows("#5", thread(QUOTED), NOW, trust(7))
    assert window.vetoed


def test_3619_with_the_app_set_a_persons_pasted_line_read_without_its_id_holds_unread() -> None:
    decision, _, _ = thread(PASTED)
    typed = IssueComment("amy", False, "OWNER", LATER, PASTED)  # read without its databaseId
    [window] = veto.windows("#5", [decision, typed], NOW, trust(7))
    assert window.unread and not window.vetoed


def test_3619_a_bots_or_a_deleted_accounts_comment_is_never_a_veto_with_the_app_set() -> None:
    bot = IssueComment("app", True, "MEMBER", LATER, PASTED, 2)
    ghost = IssueComment("ghost", False, "OWNER", LATER, PASTED, 2)
    for comment in (bot, ghost):
        assert not veto.by_person(comment, app=True)
