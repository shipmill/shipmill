"""Spec 088 (#1473): what `shipmill status --item` says beside an item's conditions. The
holder's step, from the item's newest trusted hand-off comment; what waits on the item,
transitively and across repos, from chains.py show's walk (spec 017, the holds spec 086 counts)
and this repo's triage_state.py BLOCKED notes; and the issues its open pull requests close.
Every read here only reads (S-088-12)."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill.errors import ReleaseError
from shipmill.gate import StateRunner, last_line
from shipmill.model import ItemRef, Waiter
from shipmill.triage_states import issue_bucket

TITLE_LIMIT = 80  # S-104-7: a waiter's title longer than this is cut, with an ellipsis
WAIT = re.compile(r"(?P<ref>[\w.-]+/[\w.-]+#\d+):(?P<state>\w+)")  # item_status.py's WAIT
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")  # C0, DEL, and C1: a comment's escape sequence never reaches the terminal
# triage_state.py's notes on a started project (S-106-29): its check issue waits on the head's
# work, and once the work is done the head waits on its due check
PROJECT_WORK = re.compile(r"project #(?P<head>[1-9]\d*): check waits on its work\b")
PROJECT_DUE = re.compile(r"project #[1-9]\d*: check #(?P<check>[1-9]\d*) due\b")

# S-104-9: the product's search: at most SEARCH_LIMIT requests per command, each query naming
# items in at most QUERY_TERMS terms (GitHub's five OR operators) of at most QUERY_TEXT
# characters, one page of PAGE_SIZE hits per request
SEARCH_LIMIT = 10
PAGE_SIZE = 100


# each open issue held by an open item: its reference, chains.py's state, what holds it, and
# its title as blocks: shows it (S-104-7), None when no read gave one
Holds = dict[tuple[str, int | str], tuple[ItemRef, str, tuple[ItemRef, ...], str | None]]


def cleaned(text: str) -> str:
    """An author's text as a line shows it: its control characters (CONTROL) become spaces and
    its whitespace collapses, so its escape sequences never reach the terminal"""
    return " ".join(CONTROL.sub(" ", text).split())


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
            for w in WAIT.finditer(note)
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


# S-104-9: the issue search, given its query and page: the search API's answer as JSON text, or
# a ReleaseError saying why it failed
Search = Callable[[str, int], str]


@dataclass(frozen=True, slots=True)
class ProductSearch:
    """S-104-8, S-104-9: the product's repos other than the item's that blocks: searches, the
    search that reads them, the bot's login a hit's author may be (D-16), and the requests a
    command may make"""

    others: tuple[str, ...]
    search: Search
    bot_login: str | None
    limit: int = SEARCH_LIMIT


def gh_search(run: StateRunner) -> Search:
    """S-104-9: GitHub's issue search through run, the command's own reads (the App's read
    token where one is configured, spec 112); one request a call, never rerun, so the limit
    counts every request; a failure raises its first line"""

    def search(query: str, page: int) -> str:
        cmd = ["gh", "api", "-X", "GET", "search/issues", "-f", f"q={query}"]
        cmd += ["-f", f"per_page={PAGE_SIZE}", "-f", f"page={page}"]
        proc = run(cmd)
        if proc.returncode != 0:
            raise ReleaseError(
                CONTROL.sub(" ", last_line(proc.stderr)).strip() or f"gh api search/issues exited {proc.returncode}"
            )
        return proc.stdout

    return search
