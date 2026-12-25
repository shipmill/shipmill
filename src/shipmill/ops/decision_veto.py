"""`decision veto`: the maintainer's veto of a decision taken at `notify`, recorded as the relay the
triage read and the merge gate both count as theirs"""

from dataclasses import dataclass

from shipmill import cli_command
from shipmill.domain.author import trusted
from shipmill.domain.items.item_rules import remarks_vetoed
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import question_family
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.refusal import Code, Refusal, collect, refuse
from shipmill.ops.relay import Relay, RelayHub, not_maintainer, one_line, record, relay_body

RULE = "S-143-7"
INSTEAD = "Instead: "


@dataclass(frozen=True, slots=True, kw_only=True)
class Veto:
    """`text` is what the maintainer wants instead"""

    relay: Relay
    text: str | None = None
    note: str | None = None


def veto(hub: RelayHub, maintainers: frozenset[str], given: Veto) -> Effect[Recorded]:
    """Record the veto, unless the one that stands is this very one"""
    relay = given.relay
    thread = hub.thread(relay.number)
    posted = _standing(thread, given, maintainers)
    collect(
        not_maintainer(relay.by, maintainers, "no reader counts a veto naming anyone else"),
        None if posted is not None else _no_decision(thread, relay, maintainers),
        *(
            one_line(relay.command, flag, value, RULE)
            for flag, value in (("text", given.text), ("note", given.note), ("relayed-by", relay.relayed_by))
        ),
    )
    prose = [] if given.text is None else [f"{INSTEAD}{given.text.strip()}"]
    if given.note is not None:
        prose.append(f"Note: {given.note.strip()}")
    body = relay_body(thread.ref.repo, {"by": relay.by, "own": True, "veto": True}, prose, relay.relayed_by)
    if posted is None:
        after = thread.as_posted(body)
        if _standing(after, given, maintainers) != after.posts[-1]:
            said = f"#{thread.ref.number}'s readers wouldn't read the relay as this veto; nothing was written"
            raise refuse(Code.NOT_READ_BACK, said, rule="D-230")
    return record(hub, relay, thread, body, posted, None)


def _stands(thread: Thread, maintainers: frozenset[str]) -> bool:
    return remarks_vetoed(thread.remarks(thread.viewer), thread.viewer, maintainers) is not None


def _standing(thread: Thread, given: Veto, maintainers: frozenset[str]) -> Post | None:
    """The relay of this veto that an earlier run posted, while it is the item's newest relay and no
    session has handled it; None without one"""
    if not _stands(thread, maintainers):
        return None
    for post in reversed(thread.posts):
        said = question_family.relay(post.body, thread.ref.repo)
        if said is None or not same_login(post.author.login, thread.viewer):
            continue
        wanted = [line.removeprefix(INSTEAD) for line in post.body.splitlines() if line.startswith(INSTEAD)]
        same = said.veto and said.refused is None and same_login(said.by, given.relay.by)
        return post if same and wanted == ([] if given.text is None else [given.text.strip()]) else None
    return None


def _no_decision(thread: Thread, relay: Relay, maintainers: frozenset[str]) -> Refusal | None:
    """The refusal of an item with no decision left to stop"""
    number, viewer = thread.ref.number, thread.viewer
    decided = any(
        remark.opening is not None
        and remark.opening.kind == question_family.DECIDED_KIND
        and (
            same_login(remark.author.login, viewer)
            or trusted(remark.author.association, remark.author.login, remark.author.bot)
        )
        for remark in thread.remarks(viewer)
    )
    if not decided:
        said = (
            f"#{number} carries no decided comment by the App or a trusted author, so there is no decision taken at"
            " notify for a veto to stop; a choice with no question is a decision note"
        )
        fix = f'{cli_command()} decision note {number} --by {relay.by} --text "<choice>"'
        return Refusal(Code.NO_DECIDED_COMMENT, said, fix)
    if _stands(thread, maintainers):
        said = f"#{number}'s decision is vetoed already and that veto isn't handled yet, so a second one stops nothing"
        return Refusal(Code.NO_DECIDED_COMMENT, said)
    return None
