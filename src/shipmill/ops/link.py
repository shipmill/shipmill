"""A link between two items made and taken off: `shipmill link` and `unlink`, `script chains link` and
`unlink`. An issue waits on another, or has it as its sub-issue, by GitHub's own relation. Where the
forge can't hold a wait, shipmill records it: in the `item depends=` pair of its own issue's body, or as
a `waits-on` comment on a person's issue and on a pull request"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill import cli_command
from shipmill.domain.items import item_marks
from shipmill.domain.items.command_marks import WaitMark, wait_pair
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.link import LinkKind
from shipmill.domain.items.relations import ItemUnread, Linkable, RelationFailed, RelationHub
from shipmill.domain.reference import ItemRef
from shipmill.ops.effect import Effect, Writes
from shipmill.ops.product_bounds import Bounds, read_outside, same
from shipmill.ops.refusal import Code, Refusal, collect, refuse
from shipmill.ops.result import Result
from shipmill.policy.table import CONFIG_PATH

UNLINKED = "Unlinked from {other}: it no longer holds this item (`shipmill unlink`)."
"""The comment an unlink posts, so that an older hold comment is no longer shipmill's newest word"""


class LinkState(StrEnum):
    LINKED = "linked"
    ALREADY = "already linked"
    TEXT_ONLY = "text only"  # the forge refused the relation, so a record holds the wait
    NOT_LINKED = "not linked"
    NONE = "none"  # a wait with no link: a pull request's


@dataclass(frozen=True, slots=True, kw_only=True)
class Link:
    """What a command asks: `item` waits on `other`, or with `child` has it as its sub-issue. With
    `relation_only` no record stands in for a relation the forge refuses, and `outside` says that other is
    in no repo of the item's product"""

    command: str
    item: ItemRef
    other: ItemRef
    child: bool = False
    relation_only: bool = False
    outside: bool = False

    @property
    def kind(self) -> LinkKind:
        return LinkKind.CHILD if self.child else LinkKind.WAITS_ON


@dataclass(frozen=True, slots=True, kw_only=True)
class Linking(Result):
    """How the two items stand after the command, a line for each thing it did, and the forge's words
    where it refused the relation"""

    item: ItemRef
    other: ItemRef
    link: LinkState
    error: str | None = None
    lines: tuple[str, ...] = ()


def link(hub: RelationHub, given: Link) -> Effect[Linking]:
    """The link in place, or refused before any write"""
    one, other = _both(hub, given, Code.BAD_ARGUMENTS if given.child else Code.ISSUE_ON_PULL_REQUEST)
    refuse_cycle(hub, one, other)
    if one.kind is Kind.PULL:
        return _hold_pull(hub, given, one, other)
    lines: list[str] = []
    with Writes() as writes:
        state, failed = tie(hub, writes, one, other, given.kind, lines)
        if failed is not None:
            collect(_unrecordable(given, one, other, failed))
            _record(hub, writes, one, other, failed, lines)
            lines.append(f"text only: {failed}")
    if state is LinkState.ALREADY:
        lines.insert(0, state)
    if failed is None and one.plan and not given.relation_only:
        lines.append(f"{one.ref} is a goal plan: its body kept as accepted (spec 028), no record of the wait")
    error = None if failed is None else str(failed)
    return Effect(_linking(given, one, other.ref, state, lines, error), writes.done)


def unlink(hub: RelationHub, given: Link) -> Effect[Linking]:
    """The link and every record of it gone. The relation goes first, since only its removal tells
    whether the forge refuses it, and one that stays still holds the item, so no comment says otherwise.
    That comment goes before the records, which a run that failed leaves for the next to find. An issue
    outside the product that no login reads any more leaves only the records to take off"""
    one = _waiting(hub, given)
    try:
        other = _other(hub, given, one, Code.BAD_ARGUMENTS, leaving=True)
    except ItemUnread as unread:
        if given.child or not given.outside:
            raise
        return _unlink_unread(hub, given, one, unread)
    lines: list[str] = []
    failed, related, kept = None, False, False
    paired, held = (False, []) if given.child else _records(one, other.ref)
    if one.kind is not Kind.PULL:
        try:
            related = hub.related(one, other, given.kind)
        except RelationFailed as error:
            failed = error
    with Writes() as writes:
        if related:
            try:
                writes.made(hub.unrelate(one, other, given.kind))
                how = "a sub-issue of" if given.child else "blocked by"
                ends = (other.ref, one.ref) if given.child else (one.ref, other.ref)
                lines.append(f"unlinked: {ends[0]} is no longer {how} {ends[1]}")
            except RelationFailed as error:
                failed, kept = error, True
        if not kept and (related or paired or held):
            _note_unlinked(hub, writes, one, "a private item" if _unnameable(one, other) else other.ref)
        _drop_records(hub, writes, one, other.ref, paired, held, lines)
        gone = bool(lines)
    if failed is not None:
        lines.append(f"text only: {failed}")
    if not gone and not kept:
        lines.append(LinkState.NOT_LINKED)
    state = LinkState.NOT_LINKED if failed is None else LinkState.TEXT_ONLY
    return Effect(_linking(given, one, other.ref, state, lines, None if failed is None else str(failed)), writes.done)


def _unlink_unread(hub: RelationHub, given: Link, one: Linkable, unread: ItemUnread) -> Effect[Linking]:
    """The records of a wait on an issue that no login reads any more, deleted or made private, taken off.
    The forge shows no relation to such an issue and removes none, so the answer says that one may be left"""
    ref = given.other
    lines: list[str] = []
    paired, held = _records(one, ref)
    with Writes() as writes:
        if paired or held:  # it may be private by now, so a public item's text doesn't name it
            _note_unlinked(hub, writes, one, ref if one.private else "an issue that can't be read")
        _drop_records(hub, writes, one, ref, paired, held, lines)
        drop_text_wait(hub, writes, one, ref, lines)
    if not lines:
        said = f"{one.ref} has no record of a wait on {ref}, which can't be read: {unread}"
        fix = f"remove a relation GitHub still shows on {one.ref}'s own page, as someone who reads both"
        raise refuse(Code.UNREAD_BLOCKER, said, fix, rule="D-241")
    if one.kind is Kind.PULL:
        return Effect(_linking(given, one, ref, LinkState.NOT_LINKED, lines), writes.done)
    error = f"GitHub's own blocked-by relation to {ref}, if there is one: the issue can't be read ({unread})"
    lines.append(f"not removed: {error}")
    return Effect(_linking(given, one, ref, LinkState.TEXT_ONLY, lines, error), writes.done)


def _records(one: Linkable, ref: ItemRef) -> tuple[bool, list[int]]:
    """Shipmill's own records of one's wait on ref: whether its item pair names it, and the waits-on
    comments, on a pull request every one once the newest holds it on ref"""
    if one.kind is Kind.PULL:
        return ref in one.pair, [wait.comment for wait in one.waits] if one.wait == ref else []
    return ref in one.pair, [wait.comment for wait in one.waits if wait.holds and wait.item == ref]


def _note_unlinked(hub: RelationHub, writes: Writes, one: Linkable, other: ItemRef | str) -> None:
    note = UNLINKED.format(other=other)
    if one.newest is None or not one.newest.startswith(note):
        writes.made(hub.comment(one.ref, note))


def _drop_records(
    hub: RelationHub, writes: Writes, one: Linkable, ref: ItemRef, paired: bool, held: Sequence[int], lines: list[str]
) -> None:
    if paired:
        left = tuple(on for on in one.pair if on != ref)
        body = item_marks.with_depends(one.body, one.ref.repo, left)
        if body is None:
            raise ValueError(f"{one.ref}'s item pair names {ref}, so it opens the body")
        writes.made(hub.rewrite(one.ref, body))
        lines.append(f"removed from {one.ref}: depends={ref} in its item pair")
    for comment in held:  # oldest first, so that the pair which holds is the last to go
        writes.made(hub.delete_comment(one.ref, comment))
        if one.kind is Kind.ISSUE:
            lines.append(f"removed from {one.ref}: the waits-on comment {comment} on {ref}")
    if held and one.kind is Kind.PULL:
        lines.append(f"removed from {one.ref}: the waits-on pair on {ref}")


def _linking(
    given: Link, one: Linkable, other: ItemRef, state: LinkState, lines: Sequence[str], error: str | None = None
) -> Linking:
    return Linking(given.command, item=one.ref, other=other, link=state, error=error, lines=tuple(lines))


# -- what `wait` does too --------------------------------------------------------------------------


def tie(
    hub: RelationHub, writes: Writes, one: Linkable, other: Linkable, kind: LinkKind, lines: list[str]
) -> tuple[LinkState, RelationFailed | None]:
    """The relation made where it is missing; `TEXT_ONLY`, with why, where the forge refuses it"""
    try:
        if hub.related(one, other, kind):
            state = LinkState.ALREADY
        else:
            writes.made(hub.relate(one, other, kind))
            state = LinkState.LINKED
            said = f"{one.ref} is blocked by {other.ref}"
            lines.append(f"linked: {f'{other.ref} is a sub-issue of {one.ref}' if kind is LinkKind.CHILD else said}")
    except RelationFailed as failed:
        return LinkState.TEXT_ONLY, failed
    return state, None


def refuse_cycle(hub: RelationHub, one: Linkable, other: Linkable) -> None:
    loop = hub.loop(one, other)
    if loop is not None:
        said = " -> ".join(map(str, loop))
        raise refuse(Code.CYCLE, f"linking {one.ref} to {other.ref} closes a cycle: {said}")


def hold_text(on: ItemRef, repo: str, why: str | None) -> str:
    """The comment that holds an item of repo on another: the `waits-on` pair, then what it waits for.
    With no why it is a pull request's turn, which holds nothing"""
    pair = wait_pair(WaitMark(on, why is None), repo)
    return pair if why is None else f"{pair}\nWaits for: {why.strip().rstrip('.')}."


def unholdable(one: Linkable, other: Linkable) -> list[Refusal]:
    """Why no comment may hold one on other"""
    found = []
    if not one.open:
        found.append(Refusal(Code.ITEM_CLOSED, f"{one.ref} is closed, so nothing waits", rule="S-108-3"))
    if not other.open:
        said = f"{other.ref} is closed, so its closing would never wake {one.ref}"
        found.append(Refusal(Code.WAITED_CLOSED, said))
    return [*found, *_unnameable(one, other)]


def _unnameable(one: Linkable, other: Linkable) -> list[Refusal]:
    if one.private or not other.private:
        return []
    said = f"{other.ref} is private and {one.ref} is public, so no text on it may name the one it waits on"
    fix = "hold a private item on it instead, or say on the public one what it waits for without the name"
    return [Refusal(Code.PRIVATE_NAMED, said, fix)]


def kept_plan(one: Linkable, failed: RelationFailed) -> Refusal | None:
    """The refusal of a record on a goal's plan: an edit after its accept would read as unaccepted"""
    if not one.plan:
        return None
    said = (
        f"the forge refused the relation, and {one.ref} is a goal plan whose body stays as accepted (spec 028), "
        f"so no record of the wait is written: {failed}"
    )
    return Refusal(Code.PLAN_KEPT, said, _way_out(failed))


# -- a link's own steps ----------------------------------------------------------------------------


def _both(hub: RelationHub, given: Link, on_pull: Code) -> tuple[Linkable, Linkable]:
    """Both items read; a pull request may wait, on an issue or a pull request, and be nothing else"""
    one = _waiting(hub, given)
    return one, _other(hub, given, one, on_pull)


def _waiting(hub: RelationHub, given: Link) -> Linkable:
    if given.item == given.other:
        raise refuse(Code.BAD_ARGUMENTS, f"{given.item} can't be linked to itself", rule="S-041-11")
    one = hub.item(given.item)
    if given.child and one.kind is Kind.PULL:
        raise refuse(Code.BAD_ARGUMENTS, f"{one.ref} is a pull request, not an issue")
    return one


def _other(hub: RelationHub, given: Link, one: Linkable, on_pull: Code, *, leaving: bool = False) -> Linkable:
    """A link that leaves is taken off an outside item the host's login reads, once the App can't"""
    other = _outside(hub, given.other, leaving=leaving) if given.outside else hub.item(given.other)
    if other.kind is Kind.PULL and one.kind is not Kind.PULL:
        raise refuse(on_pull, f"{other.ref} is a pull request, not an issue")
    return other


def _outside(hub: RelationHub, ref: ItemRef, *, leaving: bool) -> Linkable:
    if not leaving:
        return read_outside(hub, ref)
    try:
        return hub.item(ref)
    except ItemUnread:
        return hub.item(ref, as_writer=True)


def _hold_pull(hub: RelationHub, given: Link, one: Linkable, other: Linkable) -> Effect[Linking]:
    """A pull request's link, which no relation holds: the wait posted as `shipmill wait` posts it"""
    if given.relation_only:
        said = f"{one.ref} is a pull request: it has no relation, which --no-text writes alone"
        raise refuse(Code.BAD_ARGUMENTS, said, rule="S-160-23")
    if not one.own:
        said = f"{one.ref} is a person's pull request, so link writes nothing to it"
        fix = f"record its body's reading, depends={other.ref}, with `{cli_command()} readings record`"
        raise refuse(Code.BAD_ARGUMENTS, said, fix, rule="S-160-23")
    if other.ref in one.depends:
        return Effect(_linking(given, one, other.ref, LinkState.ALREADY, [LinkState.ALREADY]), Writes().done)
    collect(*unholdable(one, other))
    with Writes() as writes:
        why = "a pull request has no blocked-by relation to hold it"
        writes.made(hub.comment(one.ref, hold_text(other.ref, one.ref.repo, why)))
    lines = [f"added to {one.ref}: a waits-on pair on {other.ref}"]
    return Effect(_linking(given, one, other.ref, LinkState.LINKED, lines), writes.done)


def _unrecordable(given: Link, one: Linkable, other: Linkable, failed: RelationFailed) -> Refusal | None:
    """Why no record may stand in for the relation the forge refused"""
    if given.child:
        said = f"the forge refused the sub-issue relation, which nothing else records: {failed}"
        return Refusal(Code.RELATION_REFUSED, said, f"if {one.ref} waits on {other.ref}, link it --blocked-by")
    if given.relation_only:
        said = f"the forge refused the relation and --no-text writes no record of the wait: {failed}"
        return Refusal(Code.UNREAD_BLOCKER if failed.unread else Code.RELATION_REFUSED, said, _way_out(failed))
    return kept_plan(one, failed)


def _way_out(failed: RelationFailed) -> str | None:
    if not failed.unread:
        return None
    return "set the relation on GitHub as someone who reads both, or link from the repo whose token covers both"


def _record(
    hub: RelationHub, writes: Writes, one: Linkable, other: Linkable, failed: RelationFailed, lines: list[str]
) -> None:
    """The record of a wait the forge refused, where only shipmill writes, unless there is one"""
    if other.ref in one.depends:
        return
    collect(*_unnameable(one, other))
    if one.own:
        body = item_marks.with_depends(one.body, one.ref.repo, (*one.pair, other.ref))
        if body is not None:  # None: a pair of another kind opens the body
            writes.made(hub.rewrite(one.ref, body))
            lines.append(f"added to {one.ref}: depends={other.ref} in its item pair")
            return
    collect(*unholdable(one, other))
    said = " ".join(str(failed).replace("@", "").split()).rstrip(".")  # no `@`: it mentions no one
    why = f"the forge refused the blocked-by relation ({said})"
    writes.made(hub.comment(one.ref, hold_text(other.ref, one.ref.repo, why)))
    lines.append(f"added to {one.ref}: a waits-on comment on {other.ref} (`{cli_command()} wait`)")


# -- the product's limits --------------------------------------------------------------------------


def refuse_across(given: Link, bounds: Bounds) -> None:
    """Refuse a link that isn't the component's to make or take off, before any read of its items"""
    collect(bounds.refusal(given.item, given.other, child=given.child))


def waits_outside(given: Link, bounds: Bounds, *, coordinated: bool) -> bool:
    """Whether the item waits on one outside the product; refused where the checkout's `[product]` doesn't
    allow the link, before any read of its items. With coordinated, the home links the product's items, and
    holds none of a component's on one of its own"""
    item, other, product = given.item, given.other, bounds.config
    if coordinated and (product is None or not product.repos):
        said = f"--product is the coordinator's: it needs [product] repos in {CONFIG_PATH}, which only the home has"
        raise refuse(Code.BAD_ARGUMENTS, said, rule="D-47")
    refuse_across(given, bounds)
    if bounds.outside(item):
        if not coordinated:
            return False
        said = (
            f"--product links only the items of the product's repos: {item} is in neither a repo [product] repos "
            f"lists ({', '.join(product.repos if product else ())}) nor the home repo ({bounds.own})"
        )
        raise refuse(Code.CROSS_REPO, said, rule="S-038-29")
    if bounds.outside(other):
        if given.child:
            said = f"{other} is outside the product, so an item here may wait on it and never has it as a sub-issue"
            raise refuse(Code.CROSS_REPO, said, f"link {item} --blocked-by {other}", rule="S-038-29")
        return True
    if coordinated and not given.child and same(other.repo, bounds.own) and not same(item.repo, bounds.own):
        said = (
            f"{item} is in a listed repo of the product and {other} in its home repo: no component issue "
            "waits on a home-repo item"
        )
        fix = "file the component's part once the home item is done, or link the home issue as blocked by it"
        raise refuse(Code.CROSS_REPO, said, fix, rule="D-60")
    return False
