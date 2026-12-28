"""The project rows (spec 106): the state each head reads, its action, and which held heads start under the
product's limit; and the product's limits (spec 101).

Lifted from `state/intake.py` (spec 169, slice 15).
"""

import datetime as dt
from dataclasses import dataclass, replace
from typing import Any

from shipmill.domain.grammar import CHECKED_NOTE, CLEANUP_SECTION, SECTION_START, UNCHECKED
from shipmill.domain.items import item_text, label_registry
from shipmill.domain.items.holder import HEAD_HOLDER, Holder
from shipmill.domain.items.intake_answers import stop_reason
from shipmill.domain.items.intake_text import by_login, fail, filed_item, is_question, labels, timestamp, trusted_author
from shipmill.domain.items.item_rules import PROJECT_LABEL, Work, is_check, linked_prs, reverts, work_rule
from shipmill.domain.items.plan_rows import ProductPlans
from shipmill.domain.marks import intake_marks


@dataclass(frozen=True)
class Product:
    """Where the product's limit is set and the repos whose open opportunities count"""

    home: str  # owner/name: the repo whose config sets the limit, the checkout's own outside a component
    repos: tuple[str, ...]  # every repo of the product, the checkout's own first, none twice
    limit: int | None  # [agents] outcomes (or projects); None without the key, and then nothing is counted


@dataclass(frozen=True)
class Outcomes:
    """The product's outcomes in flight against its limit (S-101-1)"""

    home: str
    limit: int
    in_flight: int

    @property
    def room(self) -> int:
        return max(self.limit - self.in_flight, 0)

    def json(self) -> dict[str, int]:
        return {"limit": self.limit, "in_flight": self.in_flight, "room": self.room}


PROJECT_HELD_LABEL = label_registry.HELD
PROJECT_FOCUS_LABEL = label_registry.FOCUS
PROJECT_DAYS = 30  # a head closed within this many days still prints its row
# the states a head reads, and who holds each (spec 106's table): its start, agents and the
# maintainer's steps, the maintainer's steps first, the person who runs the check, none
PROJECT_HOLDERS = {
    "PROJECT_HELD": "start",
    "PROJECT_ACTIVE": "agents",
    "PROJECT_FOCUS": "maintainer",
    "PROJECT_CLOSING": "checker",
    "PROJECT_CLOSED": None,
    "PROJECT_STOPPED": None,
    "PROJECT_IDLE": "agent",  # S-106-17: a session asks the maintainer continue, hold, or stop
    "PROJECT_START_DUE": "agent",  # S-106-14: a session files its check issue, or removes `held`
    "PROJECT_STOP_DUE": "agent",  # S-106-18: a session stops it
}
# S-106-31: a closing head's note once its check issue closed with the head still open
PROJECT_COUNTED = ("PROJECT_ACTIVE", "PROJECT_FOCUS")  # S-106-28: held and closing heads count nothing
# each starts a session (exit 1); PROJECT_START_DUE (spec 106): a held head whose turn has come
PROJECT_ACTION = frozenset({"PROJECT_IDLE", "PROJECT_STOP_DUE", "PROJECT_START_DUE"})
IDLE_DAYS = 14  # S-106-17: a tree with no update this long reads PROJECT_IDLE
# S-106-29: the pull requests linked to an open head of the checkout's own, as triage_state.py's
# linked_prs reads them (a closing reference, a part it covers, or a link by hand), its work
# done once they merged; a head with more is read to its last page (#3738, project_reads.work_in_full)
HEAD_PRS = 100  # GitHub's page limit


@dataclass(frozen=True)
class ProjectRow:
    """One head's row (S-106-12): its state, note, holder, check issue, and parts"""

    number: int
    state: str
    title: str
    note: str
    check: int | None
    parts_open: int
    parts_closed: int
    base: str | None = None  # an action's state underneath it, PROJECT_IDLE's and PROJECT_STOP_DUE's
    parent: int | None = None  # the head's sub-issue parent, its plan for a filed item (spec 106's goal rows)
    work: int | None = None  # a filed plan item's W-n, from its plan-item marker: its place in the plan's Work
    labelled: str | None = None  # when it was labelled project, ISO 8601 (the order of heads with no plan)

    @property
    def holder(self) -> Holder:
        """Who holds the head, as every reader of an item names one (S-152-1)"""
        return HEAD_HOLDER[self.word or "none"]

    @property
    def word(self) -> str | None:
        """Spec 106's word for the holder, which `--json` prints. S-106-31: a closing head whose check issue
        closed is an agent's: the check ran, and triage reads the head UNBLOCKED, so a gate session closes it"""
        if self.state == "PROJECT_CLOSING" and CHECKED_NOTE.fullmatch(self.note):
            return "agent"
        return PROJECT_HOLDERS[self.state]

    @property
    def counted(self) -> bool:
        """S-106-28: active or in focus, under an action too"""
        return (self.base or self.state) in PROJECT_COUNTED


@dataclass(frozen=True)
class Projects:
    """The product's active projects against its limit (S-106-28)"""

    home: str
    limit: int
    active: int

    @property
    def room(self) -> int:
        return max(self.limit - self.active, 0)

    def json(self) -> dict[str, int]:
        return {"limit": self.limit, "active": self.active, "room": self.room}


def is_head(head: dict[str, Any], bot_login: str | None) -> bool:
    """A head is labelled `project` and was opened by an OWNER, MEMBER, or COLLABORATOR or the
    --bot-login, or labelled `project` by a person other than its opener, or by the --bot-login:
    GitHub lets only a person with triage access label another's issue, while a label an issue
    form adds on opening is the opener's own. Another bot's label counts for nothing, as an
    outsider's text can make a workflow add one (D-16)"""
    if PROJECT_LABEL not in labels(head):
        return False
    # logins as --bot-login spells them: GraphQL gives a Bot's without "[bot]" (plans.py's login)
    author = item_text.login(head.get("author"))
    if bot_login is not None and author.lower() == bot_login.lower():
        return True
    if trusted_author(head):
        return True
    for event in (head.get("timelineItems") or {}).get("nodes") or []:
        if (event.get("label") or {}).get("name") != PROJECT_LABEL:
            continue
        actor = event.get("actor")
        if not actor or not actor.get("login"):
            continue
        login = item_text.login(actor)
        if bot_login is not None and login.lower() == bot_login.lower():
            return True
        if actor.get("__typename") == "User" and login != author:
            return True
    return False


def complete(connection: dict[str, Any], what: str) -> list[dict[str, Any]]:
    """A sub-issue connection's nodes, refused when GitHub has more than the page read"""
    nodes: list[dict[str, Any]] = connection.get("nodes") or []
    if int(connection.get("totalCount") or 0) > len(nodes):
        fail(f"{what} has {connection['totalCount']} sub-issues, more than intake_state.py reads ({len(nodes)})")
    return nodes


def is_short(connection: dict[str, Any]) -> bool:
    """A sub-issue connection GitHub has more of than its nodes read"""
    return int(connection.get("totalCount") or 0) > len(connection.get("nodes") or [])


def cleanup_of(check: dict[str, Any], bot_login: str | None) -> str:
    """D-62: the cleanup note of a check issue shipmill filed: its body's pair signed (is_check),
    and where a --bot-login names the App, the App opened it; another's `## Cleanup` reads none"""
    if bot_login is not None and not by_login(check, bot_login):
        return "no cleanup listed"
    return cleanup_note(check.get("body") or "")


def cleanup_note(body: str) -> str:
    """The unchecked `- [ ]` lines of the check issue's `## Cleanup` section, or `no cleanup listed`"""
    found = CLEANUP_SECTION.search(body)
    if found is None:
        return "no cleanup listed"
    section = body[found.end() :]
    following = SECTION_START.search(section)
    lines = UNCHECKED.findall(section if following is None else section[: following.start()])
    return "cleanup: " + "; ".join(lines) if lines else "no cleanup listed"


def stopped(head: dict[str, Any], bot_login: str | None) -> str | None:
    """The --bot-login's stop record on the head, a comment that opens with the `project-stopped`
    pair (spec 160): `stopped: <its reason>` (S-106-21); None without a record. A stop record in
    the spelling before spec 160 holds no pair, so the head reads none (D-199)"""
    if bot_login is None:
        return None
    for comment in reversed((head.get("comments") or {}).get("nodes") or []):
        if item_text.login(comment.get("author")).lower() != bot_login.lower():
            continue
        reason = intake_marks.stop_reason(comment.get("body") or "")
        if reason is not None:
            return f"stopped: {reason}"
    return None


def head_work(head: dict[str, Any], parts: list[dict[str, Any]], bot_login: str | None) -> Work | None:
    """S-106-29: a started project's work as triage_state.py's started_projects reads it
    (item_rules.work_rule), from the head's linked pull requests (WORK) and comments; None for a head
    read without them (a closed head's). A revert is read closed unmerged
    only when the head links it so; otherwise its merged pull request counts for nothing. A head given
    with a part of its linked pull requests is refused, never read done"""
    prs = head.get("prs")
    if prs is None:
        return None
    nodes = prs.get("nodes") or []
    if (prs.get("pageInfo") or {}).get("hasNextPage"):
        fail(f"project #{head['number']} has more cross-references than were read ({len(nodes)})")
    closed = {
        int(pr["number"])
        for node in nodes
        for pr in [node.get("subject", node.get("source")) or {}]
        if pr.get("state") == "CLOSED" and pr.get("number") is not None
    }
    view = {"number": head["number"], "timelineItems": {"nodes": nodes}, "comments": head.get("comments") or {}}
    view["comments"] = {"nodes": view["comments"].get("nodes") or []}
    opens = [part.get("state") == "OPEN" for part in parts]
    return work_rule(linked_prs(view, bot_login), reverts(view, bot_login), opens, lambda revert: revert in closed)


def project_row(head: dict[str, Any], bot_login: str | None) -> ProjectRow | None:
    """S-106-12: the state a head reads, None for an issue that is no head (not labelled
    `project`, or not by a trusted author) and for a head closed otherwise than completed or
    stopped. Its check issue is the head's sub-issue titled `Check: ` with a `## Check` section,
    an open one first; its parts are the head's other sub-issues and the check issue's"""
    if not is_head(head, bot_login):
        return None
    number, title = int(head["number"]), str(head.get("title") or "")
    subs = complete(head.get("subIssues") or {}, f"project #{number}")
    checks = [sub for sub in subs if is_check(sub)]
    check = next((c for c in checks if c["state"] == "OPEN"), checks[0] if checks else None)
    parts = [sub for sub in subs if not is_check(sub)]  # a second check issue is no part
    counted = (check or {}).get("subIssuesSummary")  # a product count's: the check's parts as counts
    if check is not None and counted is None:
        parts += complete(check.get("subIssues") or {}, f"check issue #{check['number']}")
    open_parts = sum(1 for part in parts if part["state"] == "OPEN")
    all_parts = len(parts)
    if counted is not None:
        open_parts += int(counted["total"]) - int(counted["completed"])
        all_parts += int(counted["total"])
    check_number = None if check is None else int(check["number"])

    parent = (head.get("parent") or {}).get("number")
    item = filed_item(head)
    work = (
        int(item.work.removeprefix("W-"))
        if item is not None and parent is not None and item.plan.number == parent
        else None
    )
    events = (head.get("timelineItems") or {}).get("nodes") or []
    labelled = next(
        (
            str(e["createdAt"])
            for e in events
            if (e.get("label") or {}).get("name") == PROJECT_LABEL and e.get("createdAt")
        ),
        None,
    )

    def row(state: str, note: str) -> ProjectRow:
        closed = all_parts - open_parts
        return ProjectRow(
            number, state, title, note, check_number, open_parts, closed, parent=parent, work=work, labelled=labelled
        )

    if head["state"] != "OPEN":
        if head.get("stateReason") == "COMPLETED":
            return row("PROJECT_CLOSED", "closed as completed")
        record = stopped(head, bot_login) if head.get("stateReason") == "NOT_PLANNED" else None
        return None if record is None else row("PROJECT_STOPPED", record)
    names = labels(head)
    if PROJECT_HELD_LABEL in names:
        return row("PROJECT_HELD", f"labelled {PROJECT_HELD_LABEL}")
    if check is None:
        return row("PROJECT_HELD", "no check issue")
    if check["state"] != "OPEN":  # checked, but the head is still open: whoever closes it next
        return row("PROJECT_CLOSING", f"check #{check_number} closed; the head is open")
    done_parts = parts
    if counted is not None:  # the check issue's parts as counts: as many closed and open parts
        shut = int(counted["completed"])
        done_parts = parts + [{"state": "CLOSED"}] * shut + [{"state": "OPEN"}] * (int(counted["total"]) - shut)
    done = head_work(head, done_parts, bot_login)
    if (all_parts and open_parts == 0) if done is None else done.done:  # S-106-29: its work done
        return row("PROJECT_CLOSING", cleanup_of(check, bot_login))
    focus = PROJECT_FOCUS_LABEL in names
    note = f"{open_parts} of {all_parts} parts open" if all_parts else "no part filed"
    if done is not None and done.opened and open_parts == 0:  # S-106-29: a pull request on the head is open
        note += ", a PR open"
    return row("PROJECT_FOCUS" if focus else "PROJECT_ACTIVE", note)


def tree_updated(head: dict[str, Any], bot_login: str | None) -> dt.datetime:
    """S-106-17: the tree's last update: its parts' and check issue's, the pull requests that
    close any of them or the head, and the head's comments, the --bot-login's questions left
    out (a question is no change), or its opening. The head's own updatedAt isn't read: the
    question itself would move it"""
    times = [timestamp(head["createdAt"])]
    times += [timestamp(c["createdAt"]) for c in head["comments"]["nodes"] if not is_question(c, bot_login)]

    def linked(node: dict[str, Any]) -> list[dt.datetime]:
        refs = (node.get("closedByPullRequestsReferences") or {}).get("nodes") or []
        return [timestamp(p["updatedAt"]) for p in refs]

    times += linked(head)
    nodes = (head.get("prs") or {}).get("nodes") or []
    # the pull requests linked to the head as triage_state.py's linked_prs reads them; one that
    # only mentions it, or one of another repo, is no work of the head's
    view = {"number": head["number"], "timelineItems": {"nodes": nodes}}
    own = {n for n, _, _ in linked_prs(view, bot_login)} if nodes else set()
    for node in nodes:
        pr = node.get("subject", node.get("source")) or {}
        if pr.get("number") in own and pr.get("updatedAt"):
            times.append(timestamp(pr["updatedAt"]))
    for sub in (head.get("subIssues") or {}).get("nodes") or []:
        times += [timestamp(sub["updatedAt"]), *linked(sub)]
        for part in (sub.get("subIssues") or {}).get("nodes") or []:
            times += [timestamp(part["updatedAt"]), *linked(part)]
    return max(times)


def project_action(
    head: dict[str, Any],
    read: ProjectRow,
    bot_login: str | None,
    now: dt.datetime,
    maintainers: frozenset[str],
) -> ProjectRow:
    """An open head's action over its state: PROJECT_STOP_DUE on a stop (S-106-18), else
    PROJECT_IDLE for an active, in-focus, or closing head whose tree has had no update for
    IDLE_DAYS days and no question by the --bot-login since (S-106-17); its state otherwise"""
    if head["state"] != "OPEN":
        return read
    reason = stop_reason(head, bot_login, maintainers)
    if reason is not None:
        return replace(read, state="PROJECT_STOP_DUE", note=f"stop: {reason}", base=read.state)
    if read.state not in ("PROJECT_ACTIVE", "PROJECT_FOCUS", "PROJECT_CLOSING"):
        return read
    last = tree_updated(head, bot_login)
    if now - last < dt.timedelta(days=IDLE_DAYS):
        return read
    comments = (head.get("comments") or {}).get("nodes") or []
    if any(is_question(c, bot_login) and timestamp(c["createdAt"]) > last for c in comments):
        return read  # the idle question waits for its answer
    note = f"no change since {last.strftime('%Y-%m-%d')}"
    return replace(read, state="PROJECT_IDLE", note=note, base=read.state)


def start_due(
    heads: dict[str, list[ProjectRow]],
    here: str,
    projects: Projects | None,
    plans: ProductPlans,
) -> list[ProjectRow]:
    """S-106-14: the checkout's heads, its held ones read PROJECT_START_DUE in their turn. With
    room under [agents] projects (no limit: every held head), and no plan of the product
    overdue, the product's held heads start as many as the room, a filed plan item's first, by
    its plan's accept time across the product and then its Work order, then heads with no
    accepted plan by when they were labelled; each repo's pass starts its own alone"""
    held = [(repo, h) for repo, rows in heads.items() for h in rows if h.state == "PROJECT_HELD"]
    if plans.overdue:
        room = 0
    elif projects is None:
        room = len(held)
    else:
        room = projects.room

    def turn(entry: tuple[str, ProjectRow]) -> tuple[Any, ...]:
        repo, head = entry
        accepted = plans.accepted.get((repo.lower(), head.parent)) if head.parent is not None else None
        if accepted is not None:  # an item with no marker comes after its plan's numbered ones
            return (0, accepted.isoformat(), head.work if head.work is not None else 10**9, repo.lower(), head.number)
        return (1, head.labelled or "9999", 0, repo.lower(), head.number)  # never labelled: last

    chosen = {(repo.lower(), head.number) for repo, head in sorted(held, key=turn)[:room]}
    found = []
    for head in heads.get(here, []):
        if (here.lower(), head.number) in chosen:
            head = replace(head, state="PROJECT_START_DUE", note="its turn to start", base=head.state)
        found.append(head)
    return found


def project_json(row: ProjectRow) -> dict[str, Any]:
    """A project row's --json line (S-106-12): state, holder, check (null without one), and parts"""
    return {
        "kind": "project",
        "number": row.number,
        "state": row.state,
        "title": row.title,
        "note": row.note,
        "holder": row.word,
        "check": row.check,
        "parts": {"open": row.parts_open, "closed": row.parts_closed},
    }


def started_heads(heads: list[ProjectRow]) -> frozenset[int]:
    """S-106-32: the heads started, read active or in focus (under an action too), as the
    product's count reads them (ProjectRow.counted): a held head or one with no check issue isn't"""
    return frozenset(h.number for h in heads if h.counted)
