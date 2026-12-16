"""The thread kinds' comments as shipmill writes them, for tests (spec 160 part 3d): status,
handoff, verified, still-waits, close-confirmed, the check kinds (check-failed, check-waiting,
check-after), veto-handled, waits-on and reverted. Each opens with its kind's first line, the text
under it. A text a command composes comes from that command's composer (`app_gh.status_body` for
`shipmill progress` and `--status`, `wait.body` for `shipmill wait`, revert's marker for
`shipmill revert open`); every other text follows the skills' templates (comments.md,
needs-decision.md), which a session posts through `shipmill gh`.

Each text is marked as it is posted, so a reader counts it (D-62); `signed=False` leaves the agent
marker off, for a fixture whose author the fake sets or a person's hand-typed text. A test whose
subject is the wording itself (a reader's edge cases, a malformed or hand-edited line) keeps its
own text"""

import datetime as dt
from collections.abc import Sequence

from shipmill import app_gh, revert, wait
from shipmill.agent_marker import PAIR, marked
from shipmill.model import Kind
from shipmill.state import triage

WHEN = "2026-11-24 10:15"  # a status comment's `Updated` time, UTC
REPLY = "Reply `done` here when it's finished, or close the issue."


def _thread(head: str, text: str | None, signed: bool) -> str:
    body = head if text is None else f"{head}\n{text}"
    return marked(body) if signed else body


def _signed(body: str, signed: bool) -> str:
    """A composer's marked body, or the text it marks when not signed"""
    suffix = f"\n\n{PAIR}"
    assert body.endswith(suffix), body
    return body if signed else body.removesuffix(suffix)


def status(text: str, when: str = WHEN) -> str:
    """The status comment as `shipmill progress` and `shipmill gh ... --status` write it
    (`app_gh.status_body`): the status marker, `Updated <when> UTC`, a blank line, the text, marked"""
    now = dt.datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=dt.UTC)
    return app_gh.status_body(text, now)


def quote(*lines: str) -> str:
    """Lines quoted as a hand-off quotes the issue's steps: `> line` each, ending with a newline"""
    return "".join(f"> {line}\n" for line in lines)


def handoff(text: str | None = None, *, signed: bool = True) -> str:
    """A hand-off (comments.md, A person's item): the handoff marker, then text"""
    return _thread(triage.HANDOFF_MARKER, text, signed)


def your_turn(
    who: str,
    opening: str,
    steps: Sequence[str],
    *,
    check: str | None = None,
    reply: str = REPLY,
    signed: bool = True,
) -> str:
    """comments.md's HANDOFF_DUE hand-off: `<who>, it's your turn: <opening>.`, the steps quoted
    under `What to do, from this issue:`, the check quoted under `When it's done, this must hold:`
    when given, then the reply line"""
    text = f"{who}, it's your turn: {opening}.\n\nWhat to do, from this issue:\n\n{quote(*steps)}"
    if check is not None:
        text += f"\nWhen it's done, this must hold:\n\n{quote(check)}"
    return handoff(f"{text}\n{reply}\n", signed=signed)


def verified(text: str | None = None, *, signed: bool = True) -> str:
    """The verified comment (comments.md, VERIFY_DUE and VERIFY_CLOSED): its marker, then text"""
    return _thread(triage.VERIFIED_MARKER, text, signed)


def still_waits(text: str | None = None, *, signed: bool = True) -> str:
    """The still-waits comment (comments.md, STALE_HANDOFF): its marker, then text"""
    return _thread(triage.STILL_WAITS_MARKER, text, signed)


def close_confirmed(text: str | None = None, *, signed: bool = True) -> str:
    """The close-confirmed comment (comments.md, Follow-ups): its marker, then text"""
    return _thread(triage.CLOSE_CONFIRMED_MARKER, text, signed)


def check_failed(text: str | None = None, *, signed: bool = True) -> str:
    """The check-failed comment (comments.md, A parent's check): its marker, then text"""
    return _thread(triage.CHECK_FAILED_MARKER, text, signed)


def check_waiting(text: str | None = None, *, signed: bool = True) -> str:
    """The check-waiting comment (comments.md, A parent's check): its marker, then text naming
    who answered"""
    return _thread(triage.CHECK_WAITING_MARKER, text, signed)


def check_after(at: str, text: str | None = None, *, signed: bool = True) -> str:
    """The check-after comment (comments.md, A parent's check, spec 133): its marker with the UTC
    time at (`YYYY-MM-DDTHH:MM:SSZ`), then text"""
    return _thread(f"{triage.CHECK_AFTER_MARKER} {at} -->", text, signed)


def veto_handled(zone: str | None = None, text: str | None = None, *, signed: bool = True) -> str:
    """The veto-handled comment (needs-decision.md, Taking up a veto): its marker naming the zone
    when given, then text"""
    head = "<!-- shipmill:veto-handled -->" if zone is None else f"<!-- shipmill:veto-handled zone={zone} -->"
    return _thread(head, text, signed)


def waits_on(item: str, why: str | None = None, *, turn: bool = False, signed: bool = True) -> str:
    """The hold comment `shipmill wait N --on <item>` posts (`wait.body`): the waits-on marker
    naming item (`owner/repo#M`), then `On hold: waits on <item>, <why>.`, or with turn `Behind,
    waiting its turn after <item>.`"""
    repo, _, number = item.partition("#")
    waited = wait.Facts(repo, int(number), True, Kind.ISSUE)
    return _signed(wait.body(waited, wait.WaitRequest(1, item, why, turn)), signed)


def reverted(pull: int, revert_pull: int, text: str | None = None, *, signed: bool = True) -> str:
    """The comment `shipmill revert open` posts on an issue pull closed: the reverted marker
    (`revert.MARKER`) naming pull and the revert pull request, then text"""
    return _thread(revert.MARKER.format(pull=pull, revert=revert_pull), text, signed)


def reopened(pull: int, revert_pull: int, check: str, failed_on: str, run: str, *, signed: bool = True) -> str:
    """The reverted comment whole, as `shipmill revert open` writes it: the issue reopened because
    pull is being reverted in revert_pull, `check` having failed on failed_on (`<base>@<sha7>`)
    after it merged, the run's URL last"""
    text = (
        f"Reopened: #{pull}, which closed this, is being reverted in #{revert_pull}. `{check}` failed on "
        f"{failed_on} after it merged: {run}"
    )
    return reverted(pull, revert_pull, text, signed=signed)
