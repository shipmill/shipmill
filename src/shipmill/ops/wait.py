"""An item put on hold until another closes: `shipmill wait`. An issue that waits on an issue is linked to
it as `link` does; then one comment says on the item what it waits for, and holds it where no relation
can. With `turn` it is a pull request left behind another in the merge order, which holds nothing"""

from dataclasses import dataclass, replace

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.link import LinkKind
from shipmill.domain.items.relations import Linkable, RelationHub
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.mention import bare_mention
from shipmill.domain.reference import ItemRef
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Recorded, Writes
from shipmill.ops.link import LinkState, hold_text, kept_plan, mark_text_wait, refuse_cycle, tie, unholdable
from shipmill.ops.product_bounds import Bounds, read_outside
from shipmill.ops.refusal import Code, Refusal, collect

NAME = "wait"


@dataclass(frozen=True, slots=True, kw_only=True)
class Wait:
    """What the command asks, `on` as typed"""

    number: int
    on: str
    why: str | None = None
    turn: bool = False
    dry_run: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Waited(Recorded):
    """The comment as posted, and the link beside it"""

    link: LinkState


def wait(hub: RelationHub, given: Wait, bounds: Bounds) -> Effect[Waited]:
    """The link, then the comment; every rule is checked before either"""
    broken = _broken(given)
    item = ItemRef(hub.repo, given.number)
    try:
        one = hub.item(item)
    except ShipmillError:
        collect(*broken)
        raise
    if given.turn and one.kind is not Kind.PULL:
        broken.append(_bad(f"--turn is a pull request's merge-order wait, and {one.ref} is an issue"))
    on = _reference(given.on)
    barred = None if on is None else _barred(item, on, bounds)
    other = None
    if on is not None and barred is None:
        beyond = bounds.outside(on) and not bounds.outside(item)
        other = read_outside(hub, on) if beyond else hub.item(on)
    broken.extend([] if barred is None else [barred])
    if other is None:
        if not one.open:
            broken.append(Refusal(Code.ITEM_CLOSED, f"{one.ref} is closed, so nothing waits", rule="S-108-3"))
        collect(*broken)
        raise ValueError(f"--on {given.on!r} named no item to read, and no rule said why")
    linking = one.kind is Kind.ISSUE and other.kind is Kind.ISSUE
    refused = unholdable(one, other)
    if linking:
        refused = [_related_alone(refusal, one, other, bounds) for refusal in refused]
    collect(*broken, *refused)
    text = hold_text(other.ref, one.ref.repo, None if given.turn else given.why)
    hub.vet(text)
    if linking:
        refuse_cycle(hub, one, other)
    if given.dry_run:
        return Effect(_shown(one, other, text, linking), NOTHING)
    state = LinkState.NONE
    with Writes() as writes:
        if linking:
            state, failed = tie(hub, writes, one, other, LinkKind.WAITS_ON, [])
            if failed is not None:
                collect(kept_plan(one, failed))
                mark_text_wait(hub, writes, one, [])
        posted = writes.made(hub.comment(one.ref, text))
    return Effect(Waited(NAME, item=one.ref, comment=posted.url, link=state), writes.done)


def _shown(one: Linkable, other: Linkable, text: str, linking: bool) -> Waited:
    lines = (f"link: {one.ref} --blocked-by {other.ref}" if linking else "link: none", marked(text))
    state = LinkState.LINKED if linking else LinkState.NONE
    return Waited(NAME, item=one.ref, comment=None, dry_run=True, lines=lines, link=state)


def _related_alone(refusal: Refusal, one: Linkable, other: Linkable, bounds: Bounds) -> Refusal:
    """A private item is named by no text, but GitHub's relation may hold the other issue on it"""
    if refusal.code is not Code.PRIVATE_NAMED:
        return refusal
    coordinated = bounds.config is not None and bounds.home is None and not bounds.outside(one.ref)
    alone = f"{cli_command()} link {one.ref} --blocked-by {other.ref} --no-text{' --product' if coordinated else ''}"
    return replace(refusal, fix=f"make GitHub's relation alone, with no text beside it: {alone}")


def _bad(message: str) -> Refusal:
    return Refusal(Code.BAD_ARGUMENTS, message, rule="S-147-13")


def _reference(text: str) -> ItemRef | None:
    try:
        return ItemRef.parse(text.strip())
    except ShipmillError:
        return None


def _broken(given: Wait) -> list[Refusal]:
    """The rules the arguments alone break"""
    found, why = [], given.why
    if _reference(given.on) is None:
        found.append(_bad(f"--on {given.on!r} is no owner/repo#M reference"))
    if given.turn and why is not None:
        found.append(_bad("--turn posts no reason: give --turn or --why, not both"))
    elif not given.turn and (why is None or not why.strip()):
        found.append(_bad('--why is empty: say what it waits for, as --why "<what it waits for>"'))
    elif why is not None and ("\n" in why.strip() or "\r" in why):
        found.append(_bad("--why holds several lines; the hold line reads one"))
    login = None if why is None else bare_mention(why)
    if login is not None:
        said = f"--why mentions @{login} bare, which emails them for a hold that doesn't wait on them"
        found.append(Refusal(Code.MENTION, said, f"write the login in a code span: `@{login}`"))
    return found


def _barred(item: ItemRef, on: ItemRef, bounds: Bounds) -> Refusal | None:
    """Why the item may not wait on this one, whatever GitHub says of it"""
    if item == on:
        return Refusal(Code.WAITS_ON_ITSELF, f"{item} can't wait on itself", rule="S-041-11")
    report = f'{cli_command()} wait {item.number} --on {item.repo}#<report> --why "<what it waits for>"'
    return bounds.refusal(item, on, fix=report)
