"""The gate's checkout moved: the refresh that puts it at the head of the branch releases land on, and
the catch-up of the local branch (#886, D-66).

Each tick, unless [agents] catch_up = false, catches that branch up by fast-forward only, where that
can't lose work, from origin/<b> as the tick fetched it once, or found it current (D-158). Anything
else changes nothing and stays reported by `shipmill status` (D-55). Nothing here switches, stashes,
resets, or rebases a person's checkout, or forces a ref. In the gate's own linked worktree a tick saves
the tracked changes an ended session left and restores the files (D-251)"""

import datetime as dt
from collections.abc import Callable, Collection

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.checkout import Detached, in_the_way
from shipmill.domain.gate.gate_records import CatchUp, How
from shipmill.domain.gate.host import Checkout
from shipmill.policy.gate_job import first_line


def _shown(files: list[str]) -> str:
    return ", ".join(files[:3]) + (f" and {len(files) - 3} more" if len(files) > 3 else "")


def require_dedicated(checkout: Checkout, default: str, detach: bool = False) -> str | None:
    """A gate checkout is detached and clean: one with a branch or changes is someone's
    working copy, and a session started there would branch and commit in it. With detach (a
    --refresh tick), a clean linked worktree on a branch passes, and the branch is returned
    for the refresh's checkout to detach it from; the main working tree never does. Returns
    None for a checkout already detached"""
    linked = checkout.linked()
    # someone's working copy: the gate is better off in a worktree of its own
    own = "" if linked else f", or give the gate its own with `git worktree add --detach <path> origin/{default}`"
    changed = list(checkout.changed())
    if changed:
        raise ShipmillError(
            f"the gate needs a clean checkout; {checkout.root} has tracked changes ({_shown(changed)}): "
            f"commit them on a branch or remove them{own}",
            f"commit them on a branch or remove them{own}",
        )
    branch = checkout.on()
    if branch is None:
        return None
    if linked and detach:
        return branch
    fix = f"`git -C {checkout.root} switch --detach origin/{default}`{own}"
    raise ShipmillError(
        f"the gate needs a detached checkout; {checkout.root} is on branch {branch} (detach it with {fix})",
        f"git -C {checkout.root} switch --detach origin/{default}",
    )


def set_aside(
    checkout: Checkout, now: Callable[[], dt.datetime], say: Callable[[str], None], live: Callable[[], Collection[str]]
) -> None:
    """D-251: save the tracked changes a session left in the gate's own linked worktree and restore its files, so
    they don't stop every tick after it. Where a session is live, or the changes can't be saved whole, they stay,
    with one line why, for require_dedicated to refuse"""
    if not checkout.linked() or not (changed := list(checkout.changed())):
        return
    kept = "shipmill: the tracked changes in the gate's checkout stay there"
    try:
        if running := sorted(live()):
            say(f"{kept}: session {', '.join(running)} is live")
            return
        folder = checkout.set_aside(now())
    except ShipmillError as exc:
        say(f"{kept}: {first_line(exc)}")
        return
    say(f"shipmill: saved the tracked changes left in the gate's checkout ({_shown(changed)}) to {folder}")


def refresh(
    checkout: Checkout,
    now: Callable[[], dt.datetime],
    say: Callable[[str], None],
    detach: bool = False,
    live: Callable[[], Collection[str]] | None = None,
) -> Detached | None:
    """Move a dedicated gate checkout to the head of the branch releases land on (the config's
    `branch`, else origin's default branch, #694), so the session reads the current [agents]
    section, CLAUDE.md, and skills. With detach (a --refresh tick, not `launchd`), a clean linked
    worktree a session left on a branch is detached the same way, and returned. Untracked files the
    checkout would refuse to overwrite are moved aside in the gate's own linked worktree, with one
    line said about it, and refused in the main working tree, a person's, where nothing is moved
    (#956). live, which a tick alone gives, names the gate's sessions that still run: with none, tracked
    changes in the linked worktree are set aside too (D-251)"""
    default = checkout.landing_branch()
    if live is not None:
        set_aside(checkout, now, say, live)
    branch = require_dedicated(checkout, default, detach)
    checkout.track(default)  # once a tick, shared with the catch-up and the walk (D-158)
    added = checkout.added(default)
    files = in_the_way(added, checkout.untracked()) if added else []
    if files:
        shown = _shown(files)
        if not checkout.linked():
            own = f"give the gate its own with `git worktree add --detach <path> origin/{default}`"
            raise ShipmillError(
                f"the gate can't refresh {checkout.root}: untracked files are in the way of origin/{default} "
                f"({shown}): move them out of the checkout, or {own}",
                f"move them out of the checkout, or {own}",
            )
        folder = checkout.displace(files, now())
        say(f"shipmill: moved untracked files in the way of origin/{default} aside ({shown}) to {folder}")
    checkout.detach(default)
    return None if branch is None else Detached(checkout.root, branch)


def catch_up(checkout: Checkout, dry_run: bool) -> CatchUp:
    """D-66 from the gate's checkout, a worktree of the repo, so it shares the branch refs
    with the main checkout. origin's landing branch is current first, so a tick that refreshed
    nothing (held, busy) compares against GitHub's; a dry run fetches that remote-tracking ref too,
    as the prune's judge does, and moves no branch. A branch checked out nowhere moves by its ref
    alone; one checked out in the main checkout alone, clean and only behind, by a fast-forward
    there. A git failure raises ShipmillError"""
    branch = checkout.landing_branch()
    checkout.track(branch)
    main = checkout.main(branch)
    if main.local is None or main.ahead or not main.behind:
        return CatchUp(branch, main.behind)
    trees = checkout.worktrees()
    first = trees[0]  # git lists the main working tree first
    holders = [t for t in trees if t.branch == branch]
    if not holders:
        how = How.FETCH
    elif holders == [first] and not first.bare and checkout.clean(first.path):
        how = How.PULL
    else:  # dirty, or checked out in a linked worktree: shipmill status keeps reporting it
        return CatchUp(branch, main.behind)
    if not dry_run:
        if how is How.FETCH:
            checkout.move(main)
        else:
            checkout.forward(first.path, branch)
    return CatchUp(branch, main.behind, how)


def catch_up_step(checkout: Checkout, enabled: Callable[[], bool], dry_run: bool) -> CatchUp | None:
    """The tick's catch-up, after its decision and its prune, when enabled() reads [agents]
    catch_up true; None when it is false. As the prune (D-56), a shipmill error, the catch-up's or
    the config read's, is its first line and changes nothing else in the tick"""
    try:
        return catch_up(checkout, dry_run) if enabled() else None
    except ShipmillError as exc:
        return CatchUp(None, error=first_line(exc))
