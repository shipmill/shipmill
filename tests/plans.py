"""Product intake's plan texts as shipmill writes them, for tests (spec 160 part 3c): the plan
issue's body opening with its `plan` pair, then its sections; a filed item's body opening with its
`item` pair and its `plan-item` pair right under it; and the plan-revised, plan-replaced,
plan-recheck, plan-outcome and goal-overdue texts opening with their pairs, as product-intake's
plan.md and SKILL.md show them. Each pair is the one `shipmill marker render` prints
(`plan_marks.pair`), and each text is marked as `shipmill gh` posts it, so a reader counts it
(D-62). A test that checks a marker's grammar itself keeps its own text"""

import re
from collections.abc import Sequence

from shipmill import plan_marks
from shipmill.agent_marker import marked
from shipmill.commands import marker_render

from . import items

REPO = items.REPO
WORK = ("W-1 feature: A release cut",)
GOAL_LINES = ("Trigger: no-work", "Measure: none yet")
_WORK_ID = re.compile(r"^(W-[1-9][0-9]*)\b")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TEMPLATE = re.compile(r"\{([a-z-]+) pair:(?: (.*))?\}")


def rendered(template: str, repo: str = REPO) -> str:
    """A skill template's `{<kind> pair: key=value...}` line, its placeholders filled in, as
    `shipmill marker render <kind> key=value...` prints it"""
    found = _TEMPLATE.fullmatch(template)
    if found is None:
        raise ValueError(f"{template!r} is no `{{<kind> pair: <keys>}}` template line")
    return marker_render.render(found[1], (found[2] or "").split(), repo)


def ids(work: Sequence[str]) -> tuple[str, ...]:
    """The Work ids of `W-<n> <kind>: <text>` items, in order"""
    found = [_WORK_ID.match(item) for item in work]
    return tuple(m.group(1) for m in found if m is not None)


def opener(goal: str = "G-1", rev: int = 1, work: Sequence[str] = ("W-1",)) -> str:
    """A plan body's opening pair, the plan marker under its visible line"""
    return plan_marks.pair(plan_marks.PLAN, goal=goal, rev=rev, work=list(work))


def body(
    goal: str = "G-1",
    *,
    rev: int = 1,
    text: str = "Releases go out on their own",
    goal_lines: Sequence[str] = GOAL_LINES,
    work: Sequence[str] = WORK,
    order: str = "The feature first.",
    milestone: str = "none",
    notes: str | None = None,
    signed: bool = True,
) -> str:
    """plan.md's plan issue body: the plan pair (its work the items' ids), then Goal (the goal's
    text and its kind's lines), Work (each item `W-<n> <kind>: <text>`), Order, Milestone, and
    Notes when given; marked as posted unless signed is False (a session's draft file)"""
    head = opener(goal, rev, ids(work) or ("W-1",))
    lines = [head, "## Goal", "", f"{goal}: {text}", "", *goal_lines, "", "## Work", ""]
    lines += [*(f"- {item}" for item in work), "", "## Order", "", order, "", "## Milestone", "", milestone]
    if notes is not None:
        lines += ["", "## Notes", "", notes]
    text_ = "\n".join(lines) + "\n"
    return marked(text_) if signed else text_


def item_marker(plan: int, ident: str = "W-1", repo: str = REPO) -> str:
    """A filed item's plan-item pair, as `shipmill marker render plan-item` prints it"""
    return plan_marks.pair(plan_marks.ITEM, repo, plan=f"#{plan}", work=ident)


def item(plan: int, ident: str = "W-1", text: str = "The item.", serves: Sequence[str] = ()) -> str:
    """A filed item's body: its item pair, the plan-item pair right under it, then its text, marked"""
    return marked(f"{items.pair(serves=serves)}\n{item_marker(plan, ident)}\n{text}")


def revised(rev: int, text: str = "Revised as asked.") -> str:
    """A revision's comment: the plan-revised pair, then what changed, marked"""
    return marked(f"{plan_marks.pair(plan_marks.REVISED, rev=rev)}\n{text}")


def replaced(new: int, text: str | None = None) -> str:
    """The comment closing an older plan: the plan-replaced pair naming the newer plan, then text
    when given, marked"""
    pair = plan_marks.pair(plan_marks.REPLACED, REPO, by=f"#{new}")
    return marked(pair if text is None else f"{pair}\n{text}")


RECHECKED = "Nothing in this plan is done or stale."


def recheck(text: str = RECHECKED) -> str:
    """A held plan's re-check (spec 098): the plan-recheck pair, then what it found, marked"""
    return marked(f"{plan_marks.pair(plan_marks.RECHECK)}\n{text}")


# The `Goal check:` line's words as the pair's goal_check names them (spec 106)
GOAL_CHECKS = {"holds": "holds", "fails": "fails", "can't be run by an agent": "unknown"}


def outcome(
    text: str = "The work closed.",
    *,
    goal_check: str | None = None,
    holds: str | None = "- nothing",
    missing: str = "- nothing",
) -> str:
    """A finished plan's outcome (spec 097): the plan-outcome pair (its goal_check the `Goal check:`
    line's word, spec 106), the text, that line when given, then `Holds:` (left out with holds
    None) and `Still missing:`, marked"""
    keys = {} if goal_check is None else {"goal_check": GOAL_CHECKS[goal_check.split(":")[0].strip()]}
    parts = [f"{plan_marks.pair(plan_marks.OUTCOME, **keys)}\n{text}"]
    if goal_check is not None:
        parts.append(f"Goal check: {goal_check}")
    if holds is not None:
        parts.append(f"Holds:\n{holds}")
    parts.append(f"Still missing:\n{missing}")
    return marked("\n\n".join(parts))


def overdue(goal: str = "G-1", by: str = "2026-12-31", text: str = "The goal is past its horizon.") -> str:
    """A goal-review issue's body: the goal-overdue pair naming the goal and its horizon: a date,
    or for a release horizon (`release`, or a version such as 1.2.0) `release=yes`, marked"""
    keys: dict[str, object] = {"goal": goal, **({"by": by} if _DATE.fullmatch(by) else {"release": True})}
    return marked(f"{plan_marks.pair(plan_marks.OVERDUE, REPO, **keys)}\n{text}")


_IDS = re.compile(r"[,\s]+")
_WORK = re.compile(r"^w-[1-9][0-9]*$", re.IGNORECASE)


def typed(text: str) -> dict[str, object]:
    """The keys a session records reading a maintainer's typed answer on a plan, a project's head
    or an opportunity (spec 160 section 3, read-once.md): `accept`, `accept W-1, W-3`, `accept
    except W-2`, `decline[: why]`, `hold until <date|#N|owner/name#N|release>`, `answer by
    <date>`, `propose`, `continue`, `hold`, `stop: <why>`, `accept G-n`, `accept new goal`, and
    any other answer an edit. The test's stand-in for the session: the readers read only these
    keys, never the text"""
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    first = lines[0] if lines else ""
    low = first.lower().rstrip(".").strip()
    if (by := re.fullmatch(r"answer by ([0-9]{4}-[0-9]{2}-[0-9]{2})", low)) is not None:
        return {"answer_by": by[1]}
    if low in ("propose", "continue", "hold"):
        return {"answer": low}
    if low == "stop":  # a bare stop, its reason on the next line
        return {"answer": "stop", **({"why": lines[1]} if len(lines) > 1 else {})}
    if (stop := re.fullmatch(r"stop:\s*(.+)", first, re.IGNORECASE)) is not None:
        return {"answer": "stop", "why": stop[1].strip()}
    if (goal := re.fullmatch(r"accept\s+(g-[1-9][0-9]*)", low)) is not None:
        return {"answer": "accept", "goal": goal[1].upper()}
    if re.fullmatch(r"accept\s+new\s+goal", low):
        return {"answer": "accept", "new_goal": "yes"}
    if re.match(r"accept(?!\w)", low):
        tokens = [t for t in _IDS.split(low[len("accept") :]) if t]
        excepting = bool(tokens) and tokens[0] == "except"
        named = tokens[1:] if excepting else tokens
        if not tokens:
            return {"answer": "accept"}
        if named and all(_WORK.match(t) for t in named):
            return {"answer": "accept", ("except" if excepting else "works"): [t.upper() for t in named]}
        return {"answer": "edit"}
    if re.match(r"declin", low):
        why = re.sub(r"^declined?", "", first, flags=re.IGNORECASE).lstrip(" \t:.,;-").strip()
        why = why or (lines[1] if len(lines) > 1 else "")
        return {"answer": "decline", **({"why": why} if why else {})}
    if (hold := re.fullmatch(r"hold\s+until\s+(\S+)", low)) is not None:
        until = hold[1]
        if until == "release":
            return {"answer": "hold", "release": "yes"}
        return {"answer": "hold", ("item" if "#" in until else "until"): until}
    return {"answer": "edit"}
