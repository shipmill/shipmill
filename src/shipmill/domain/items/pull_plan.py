"""What the plan of an agent's pull request must hold (D-34, spec 024): its four lines, and a `Serves:`
naming what the direction lists. The merge gate, `pr open` and `revert open` judge a
body by it, so no body opens that the gate would refuse. The section itself is `plan_section`'s"""

from shipmill.domain.grammar import GOAL_ID, QUALITY_ID, QUALITY_IDS
from shipmill.domain.items.plan_section import PlanField, plan, plans

DIRECTION = "docs/product.md"
QUALITY_BAR = "quality bar"
REQUIRED = (PlanField.SERVES, PlanField.FILES, PlanField.ORDER, PlanField.PROOF)


def plan_problems(body: str, ids: frozenset[str]) -> list[str]:
    """Why the body's plan doesn't hold, ids being the direction's; none when it does"""
    found = plans(body)
    if not found:
        return ["no `## Plan` section; an agent's pull request carries its plan (Serves, Files, Order, Proof)"]
    if len(found) > 1:
        return ["a second `## Plan` section; the body holds one"]
    values = {field: found[0].values(field) for field in REQUIRED}
    said = [f"the plan has no `{field}:` line" for field in REQUIRED if not values[field]]
    said += [f"the plan has {len(v)} `{field}:` lines; it holds one" for field, v in values.items() if len(v) > 1]
    return said + (_unserved(values[PlanField.SERVES][0], ids) if values[PlanField.SERVES] else [])


def plan_serves(body: str) -> str | None:
    """The plan's one `Serves:` line, or None where `plan_problems` refuses the plan for that line"""
    found = plan(body)
    lines = () if found is None else found.values(PlanField.SERVES)
    return lines[0] or None if len(lines) == 1 else None


def served(line: str) -> tuple[str, ...]:
    """What a `Serves:` line names, in order; `quality bar (Q-4, Q-6)` is `quality bar` (#1016)"""
    return tuple(part.strip() for part in QUALITY_IDS.sub(QUALITY_BAR, line).split(","))


def goals_served(body: str, fork: bool) -> tuple[str, ...]:
    """#3992: the goals a pull request serves by its plan's `Serves:` line, the quality bar left out; none for a
    fork's, which anybody can open (D-16)"""
    line = None if fork else plan_serves(body)
    return () if line is None else tuple(dict.fromkeys(name for name in served(line) if GOAL_ID.fullmatch(name)))


def _unserved(line: str, ids: frozenset[str]) -> list[str]:
    if not line:
        return [f"`Serves:` is empty; it names goal ids from {DIRECTION}, `{QUALITY_BAR}`, or quality-bar ids"]
    said = []
    for name in served(line):
        if name == QUALITY_BAR:
            continue
        if not (GOAL_ID.fullmatch(name) or QUALITY_ID.fullmatch(name)):
            said.append(f"`Serves:` names {name!r}; it names goal ids (G-n), `{QUALITY_BAR}`, or quality-bar ids (Q-n)")
        elif name not in ids:
            said.append(f"`Serves:` names {name}, which {DIRECTION} doesn't list")
    for name in (part.strip() for found in QUALITY_IDS.finditer(line) for part in found[1].split(",")):
        if not QUALITY_ID.fullmatch(name):
            said.append(f"`Serves:` names {name!r} in `{QUALITY_BAR} (...)`; it holds quality-bar ids (Q-n)")
        elif name not in ids:
            said.append(f"`Serves:` names {name}, which {DIRECTION} doesn't list")
    return said
