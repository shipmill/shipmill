"""What a write of `shipmill gh` that no operation runs moved, for the item cache to follow (S-158-37)"""

from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.items.change import Change, ItemClosed
from shipmill.domain.reference import ItemRef
from shipmill.forge.gh_kind import is_read, scan
from shipmill.forge.gh_merge import MERGE_LONG, MERGE_SHORT, named_repo
from shipmill.forge.gh_text import COMMENT_FLAGS, GROUP_FLAGS, Flags, helped, item_ref


@dataclass(frozen=True, slots=True)
class RouteWrite:
    """S-158-37: what a hand-run `shipmill gh` route wrote, as an operation's `Done` names it: the
    items it wrote on and the changes its arguments and gh's output give. A fact they lack (a
    comment's `created_at`, a close's `closed_at`) is left out, so the change applies to no row.
    unlisted: the repos whose kept listing the write moved in a way no change says, which are
    dropped (`store.cache.Cache.unlist`); texts: the items a comment went on, whose listing is
    dropped when a blocker of the entry comes from its marks"""

    touched: tuple[ItemRef, ...] = ()
    wrote: tuple[Change, ...] = ()
    unlisted: tuple[str, ...] = ()
    texts: tuple[ItemRef, ...] = ()


def route_command(args: Sequence[str]) -> tuple[str, str] | None:
    """The `gh issue|pr <sub>` a write's args run, its group and subcommand; None for a read, for
    --help, and for any other command, `gh api` included, which names no change (S-158-37)"""
    if not args or args[0] not in GROUP_FLAGS or is_read(args):
        return None
    group = GROUP_FLAGS[args[0]]
    positional, flags = scan(args[1:], group.long, group.short)
    if not positional or helped(flags):
        return None
    return args[0], positional[0]


def creates_issue(args: Sequence[str]) -> bool:
    """Whether the args run `gh issue create`, whose printed URL names the item it filed"""
    return route_command(args) in (("issue", "create"), ("issue", "new"))


def route_write(args: Sequence[str], default: str | None) -> RouteWrite:
    """S-158-37: the changes a hand-run route that exited 0 names, from its args and default, the repo gh
    works on when they name none, for the calls `ops.text_write` doesn't run: `pr merge` an `ItemClosed`
    with no time, and any other `issue|pr` write the items it touches. Where it names its item by branch
    or by none, the listing is dropped. A read, `gh api` and every other command name nothing"""
    command = route_command(args)
    if command is None:
        return RouteWrite()
    repo = named_repo(args) or default
    merge = command == ("pr", "merge")
    flags = Flags(MERGE_LONG, MERGE_SHORT) if merge else COMMENT_FLAGS
    targets = scan(args[1:], flags.long, flags.short)[0][1:]
    refs = tuple(ref for target in targets if (ref := item_ref(target, repo)) is not None)
    if len(refs) < len(targets) or not targets:  # a branch, or none: gh picks the item, unread here
        return RouteWrite(refs, unlisted=tuple(dict.fromkeys(r.repo for r in refs)) or ((repo,) if repo else ()))
    return RouteWrite(refs, tuple(ItemClosed(ref, None, None) for ref in refs) if merge else ())
