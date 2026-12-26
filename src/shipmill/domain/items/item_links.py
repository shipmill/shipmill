"""What waits on an item in this repo, from triage_state.py's BLOCKED notes and a project's
check waits (spec 086's holds), and a waiter's title cut to one line (S-104-7): read by the
gate's walk. The rest of spec 088's links went with `status --item` (spec 161, D-205). It only
reads. Moved whole from `item_links.py` (spec 173, slice 15)"""

from collections.abc import Callable, Sequence

from shipmill.domain.grammar import NOTE_WAIT, PROJECT_DUE, PROJECT_WORK, UNSHOWN
from shipmill.domain.items.item import Waiter
from shipmill.domain.items.triage_states import issue_bucket
from shipmill.domain.reference import ItemRef

TITLE_LIMIT = 80  # S-104-7: a waiter's title longer than this is cut, with an ellipsis

# each open issue held by an open item: its reference, chains.py's state, what holds it, and
# its title as blocks: shows it (S-104-7), None when no read gave one
Holds = dict[tuple[str, int | str], tuple[ItemRef, str, tuple[ItemRef, ...], str | None]]


def cleaned(text: str) -> str:
    """An author's text as a line shows it: its control characters (UNSHOWN) become spaces and
    its whitespace collapses, so its escape sequences never reach the terminal"""
    return " ".join(UNSHOWN.sub(" ", text).split())


def title_of(text: str | None) -> str | None:
    """S-104-7: a waiter's title as blocks: shows it, its control characters dropped as a step's
    are and whitespace collapsed, cut at TITLE_LIMIT; None for none, or a title of nothing else"""
    if text is None:
        return None
    shown = cleaned(text)
    if not shown:
        return None
    return shown if len(shown) <= TITLE_LIMIT else shown[: TITLE_LIMIT - 1].rstrip() + "…"


def local_holds(repo: str, notes: Sequence[tuple[int, str, str, str | None]]) -> Holds:
    """This repo's BLOCKED issues from triage_state.py's notes (`owner/repo#5:open`), the
    Depends on lines a walk from the item can't find, since GitHub records no reverse of one;
    and a started project's (S-106-29): its check issue held on its head until the work is
    done, then the head on its check issue, which no walk reads as the head's hold. Each note
    comes with its row's title (S-104-7)"""
    found: Holds = {}
    for number, state, note, title in notes:
        if state != "BLOCKED":
            continue
        holds = tuple(
            ItemRef.parse(w["ref"])
            for w in NOTE_WAIT.finditer(note)
            if w["state"].lower() not in ("closed", "merged", "not_planned")
        )
        project = PROJECT_WORK.match(note) or PROJECT_DUE.match(note)
        if project is not None:
            holds += (ItemRef(repo, int(project.group(1))),)
        if holds:
            ref = ItemRef(repo, number)
            found[ref.key] = (ref, state, holds, title_of(title))
    return found


def waiters(
    item: ItemRef,
    holds: Holds,
    local_bucket: Callable[[int], str | None],
) -> tuple[Waiter, ...]:
    """S-088-14: every open issue a path of open holds leads from to the item, nearest first,
    then by reference; the item itself never, so a cycle adds nothing of its own. An issue of
    the item's repo reads its bucket from the picture, any other its walk state's line"""
    held_by: dict[tuple[str, int | str], list[ItemRef]] = {}
    for ref, _, on, _ in holds.values():
        for hold in on:
            held_by.setdefault(hold.key, []).append(ref)
    found: list[Waiter] = []
    seen = {item.key}
    level = [item]
    while level:
        later: dict[tuple[str, int | str], ItemRef] = {}
        for ref in level:
            for waiter in held_by.get(ref.key, ()):
                if waiter.key not in seen:
                    later.setdefault(waiter.key, waiter)
        nearest = sorted(later.values(), key=lambda r: r.key)
        for ref in nearest:
            seen.add(ref.key)
            _, state, on, title = holds[ref.key]
            local = ref.repo.casefold() == item.repo.casefold()
            shown = local_bucket(ref.number) if local else None
            found.append(Waiter(ref, shown or issue_bucket(state), on, title))  # S-127-7: the picture's line
        level = nearest
    return tuple(found)
