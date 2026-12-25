"""A pull request opened on a branch that is already pushed: the one write `pr open`, `spec open` and
`revert open` share. Each checks its own rules and composes its own text first"""

from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Created
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName
from shipmill.domain.items.pull_hub import HeadPull, PullDraft, PullWrites
from shipmill.domain.reference import ItemRef
from shipmill.ops.effect import RETRY, Partial, Writes
from shipmill.ops.refusal import Code, refuse


@dataclass(frozen=True, slots=True)
class PullOpen:
    """The pull request that stands open; `already` is true when an earlier run had opened it"""

    ref: ItemRef
    url: str
    already: bool


def open_pull(hub: PullWrites, draft: PullDraft, writes: Writes) -> PullOpen:
    """The draft opened, each write taken down in `writes`. An open pull request of the same branches
    and text is an earlier run's: it is kept, and given the labels it lacks. One with another text is
    refused. A create that failed is looked for once more, since it may have gone through"""
    hub.vet_pull(draft)
    found = hub.open_pull_of(draft.head, draft.base)
    if found is not None and not found.says(draft):
        raise refuse(
            Code.FAILED,
            f"{draft.head} already has an open pull request into {draft.base} with another title or text: {found.url}",
            "edit that pull request, or close it and run this again",
        )
    if found is not None:
        return _labelled(hub, found, draft, writes, already=True)
    try:
        made = writes.made(hub.create_pull(draft))
    except ShipmillError as error:
        landed = _landed(hub, draft)
        if landed is not None:
            writes.made(Created(landed.ref, Kind.PULL, landed.title, landed.url, landed.body, landed.labels))
            return _labelled(hub, landed, draft, writes, already=False)
        if isinstance(error, Unsettled):  # a rerun finds it by its branch
            raise Partial(refuse(Code.FAILED, str(error), RETRY), writes.done) from error
        raise
    return PullOpen(made.ref, made.url, False)


def _landed(hub: PullWrites, draft: PullDraft) -> HeadPull | None:
    """The pull request a failed create opened all the same. Where this read fails too, the create's
    own failure is the one to report"""
    try:
        found = hub.open_pull_of(draft.head, draft.base)
    except ShipmillError:
        return None
    return found if found is not None and found.says(draft) else None


def _labelled(hub: PullWrites, found: HeadPull, draft: PullDraft, writes: Writes, *, already: bool) -> PullOpen:
    lacking = [label for label in draft.labels if LabelName(label) not in found.labels]
    if lacking:
        writes.made(hub.label_pull(found.ref, lacking))
    return PullOpen(found.ref, found.url, already)
