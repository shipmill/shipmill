"""`status`'s views: exit 1 when something waits to be done (S-169-31). The answer's text is worked out from the same
object `--json` prints, and from nothing else (S-009-39), so the two can't disagree. `--rows` prints the watch's rows as
`state watch` does, `--schema` the JSON Schema"""

import json
from collections.abc import Mapping, Sequence

from shipmill import cli_command
from shipmill.commands.status import (
    Status,
    StatusRows,
    StatusSchema,
    StatusSection,
)
from shipmill.domain.gate.status_report import (
    DIRECTION_READ,
    LIST_READ,
    RUNS_READ,
    CommitChecks,
    DefaultBranch,
    Goal,
    LastLanded,
    LiveRun,
    Machinery,
    NextWork,
    On,
    OpenWork,
    Problem,
    PullHealth,
    Section,
    StepAction,
    TakenBy,
    WaitsOnOthers,
    WaitsOnYou,
)
from shipmill.domain.reference import ItemRef
from shipmill.views.base import Exits, View
from shipmill.views.state_watch import text_of

TITLES: Mapping[Section, str] = {
    Section.RUNNING: "running",
    Section.WAITS_ON_YOU: "waits on you",
    Section.WAITS_ON_OTHERS: "waits on others",
    Section.NEXT: "next",
    Section.GOALS: "goals",
    Section.LAST_LANDED: "last landed",
    Section.DEFAULT_BRANCH: "default branch",
    Section.RELEASES: "releases",
    Section.MACHINERY: "machinery",
}
CHECKED: Mapping[CommitChecks, str] = {
    CommitChecks.GREEN: "checks green",
    CommitChecks.RED: "checks red",
    CommitChecks.RUNNING: "checks running",
    CommitChecks.NONE: "no checks",
    CommitChecks.UNREAD: "checks not read",
}
SPLIT_WORDS = str.maketrans("_", " ")
TAKEN_UP = "for a person to take up"  # #4015: what a split and a line say of On.PERSON_TAKES_UP


def link(ref: ItemRef) -> str:
    """An item as its link: GitHub sends a pull request's there too. Its title, an outsider's text, stays in the
    JSON (D-16, S-011-18)"""
    return f"https://github.com/{ref.repo}/issues/{ref.number}"


def about(ref: ItemRef | None, title: str | None) -> str:
    """The item's link, or for what is about no item its title, which shipmill wrote"""
    return title or "" if ref is None else link(ref)


def whole(section: Section, total: int, by: Mapping[str, int]) -> str:
    words = {On.PERSON_TAKES_UP.value: TAKEN_UP}
    split = ", ".join(f"{n} {words.get(kind, kind.translate(SPLIT_WORDS))}" for kind, n in by.items())
    return f"  {TITLES[section]}: {total}{f' ({split})' if split else ''}"


def more(section: Section, total: int, shown: int) -> list[str]:
    """How many a cut list leaves out, and the command that prints them"""
    if total <= shown:
        return []
    return [f"    {total - shown} more: {cli_command()} status --section {section.value} --limit all"]


def health(found: PullHealth) -> list[str]:
    conflicts = {True: ["conflicts"], False: ["no conflicts"], None: []}[found.conflicts]
    return [CHECKED[found.checks], *conflicts]


def served(goals: Sequence[str] | None) -> list[str]:
    return [f"serves {', '.join(goals)}"] if goals else []


def yours(found: WaitsOnYou) -> list[str]:
    lines = [whole(Section.WAITS_ON_YOU, found.total, found.by_action)]
    for step in found.items:
        said = [f"frees {step.frees}"] if step.frees else []
        began = "opened" if step.action is StepAction.MERGE else "waiting since"
        said += [f"{began} {step.since:%Y-%m-%d}"] if step.since is not None else []
        found_ = step.pull_request
        if found_ is not None and (step.action is StepAction.MERGE or found_.checks is not CommitChecks.UNREAD):
            said += health(found_)
        said += served(step.serves)
        kind = step.action.translate(SPLIT_WORDS)
        lines.append(f"    {kind}: {about(step.ref, step.title)}{f' ({", ".join(said)})' if said else ''}")
        lines.append(f"      {step.step}")
    return [*lines, *more(Section.WAITS_ON_YOU, found.total, len(found.items))]


def others(found: WaitsOnOthers) -> list[str]:
    lines = [whole(Section.WAITS_ON_OTHERS, found.total, found.by_on)]
    for wait in found.items:
        what = "" if wait.waits_for is None else f" {wait.waits_for}"
        on = "waits for a person to take it up" if wait.on is On.PERSON_TAKES_UP else f"waits on {wait.on.value}{what}"
        lines.append(f"    {link(wait.ref)} {on}{f' (holds {wait.frees})' if wait.frees else ''}")
    return [*lines, *more(Section.WAITS_ON_OTHERS, found.total, len(found.items))]


def next_(found: NextWork) -> list[str]:
    lines = [whole(Section.NEXT, found.total, found.by_kind)]
    for work in found.items:
        said = ["a session is on it"] if work.taken_by is TakenBy.SESSION else []
        said += [] if work.why is None else [work.why]
        said += [] if work.ref is None else served(work.serves)  # a goal's own work names it
        lines.append(f"    {work.kind.value}: {about(work.ref, work.title)}{f' ({"; ".join(said)})' if said else ''}")
    return [*lines, *more(Section.NEXT, found.total, len(found.items))]


def running(found: Sequence[LiveRun], skipped: Sequence[str]) -> list[str]:
    left_out = f" (not read: {RUNS_READ}; {cli_command()} status --fresh reads them)" if RUNS_READ in skipped else ""
    lines = [f"  {TITLES[Section.RUNNING]}: {len(found) or 'nothing'}{left_out}"]
    for run in found:
        since = "" if run.since is None else f", since {run.since:%Y-%m-%d %H:%M}Z"
        parts = [*map(link, run.refs), *([] if run.url is None else [run.url])]
        lines.append(f"    {run.title}{since}{f': {" ".join(parts)}' if parts else ''}")
    return lines


def opened(work: OpenWork | None) -> str:
    """How many open items serve a goal, never a count without what it misses (#4015)"""
    if work is None:
        return "its open items not read"
    return f"{work.total} open{f' and {work.unread} not read' if work.unread else ''}"


def goals(found: Sequence[Goal]) -> list[str]:
    lines = [f"  {TITLES[Section.GOALS]}: {len(found) or 'none'}"]
    for goal in found:
        said = goal.state.translate(SPLIT_WORDS)
        said += "" if goal.reading is None else f" ({goal.reading})"
        said += "" if goal.by is None else f", by {goal.by}"
        said += f", {opened(goal.open_work)}"
        lines.append(f"    {goal.id} {said}: {goal.title}")
    return lines


def landed(found: LastLanded | None) -> list[str]:
    if found is None:
        return ["  last landed: not recorded here"]
    return [f"  last landed: https://github.com/{found.ref.repo}/pull/{found.ref.number} {found.at:%Y-%m-%d %H:%M}Z"]


def problem(kind: str, found: Problem) -> list[str]:
    return [f"    {kind}: {found.what}", *([] if found.fix is None else [f"      fix: {found.fix}"])]


def machinery(found: Machinery) -> list[str]:
    lines = [f"  {TITLES[Section.MACHINERY]}: {'ok' if found.ok else 'stuck'}"]
    lines += [line for one in found.problems for line in problem("problem", one)]
    return [*lines, *(line for one in found.notices for line in problem("notice", one))]


def default_branch(found: DefaultBranch) -> list[str]:
    return [f"  {TITLES[Section.DEFAULT_BRANCH]}: {found.name}, {CHECKED[found.ci]}"]


def releases(found: str) -> list[str]:
    said = {"none": "no release policy", "problem": "a problem, below"}
    return [f"  {TITLES[Section.RELEASES]}: {said.get(found, found)}"]


def left(unread: Sequence[str]) -> list[str]:
    """The parts no read covers: one read on every run that needs it is unread because that read failed"""
    failed = [part for part in unread if part in (LIST_READ, DIRECTION_READ)]
    never = [part for part in unread if part not in failed]
    return [
        *([f"  could not be read: {'; '.join(failed)}"] if failed else []),
        *([f"  never read here: {'; '.join(never)}; read now: {cli_command()} status --fresh"] if never else []),
    ]


def beside(skipped: Sequence[str]) -> list[str]:
    """What the run left out but the workflow runs, which the line of what runs says"""
    other = [part for part in skipped if part != RUNS_READ]
    return [f"  not read: {'; '.join(other)}"] if other else []


def heading(repo: str) -> str:
    return f"{repo} (https://github.com/{repo})"


def answer(found: Status, _: tuple[str, ...]) -> list[str]:
    lines = [
        f"{heading(found.repo)}: {found.verdict.translate(SPLIT_WORDS)}",
        f"  {found.summary}",
        *running(found.running, found.skipped),
        *yours(found.waits_on_you),
        *others(found.waits_on_others),
        *next_(found.next),
        *goals(found.goals),
        *landed(found.last_landed),
        *default_branch(found.default_branch),
        *releases(found.releases),
        *machinery(found.machinery),
    ]
    if found.folded:
        lines.append(f"  counted by their pull request: {found.folded}")
    if found.unplaced:
        lines.append(f"  not placed yet: {found.unplaced}")
    lines += [*beside(found.skipped), *left(found.unread)]
    if found.oldest_fact_at is not None:
        lines.append(f"  oldest fact: {found.oldest_fact_at:%Y-%m-%d %H:%M}Z")
    return lines


def part(found: StatusSection, _: tuple[str, ...]) -> list[str]:
    """The one part, with the same lines the whole answer gives it"""
    value = found.value
    match value:
        case WaitsOnYou():
            lines = yours(value)
        case WaitsOnOthers():
            lines = others(value)
        case NextWork():
            lines = next_(value)
        case Machinery():
            lines = machinery(value)
        case DefaultBranch():
            lines = default_branch(value)
        case LastLanded() | None:
            lines = landed(value)
        case str():
            lines = releases(value)
        case tuple() if found.section is Section.RUNNING:
            lines = running(value, found.skipped)
        case tuple():
            lines = goals(value)
        case _:
            raise TypeError(f"--section {found.section.value} holds a {type(value).__name__}")
    return [heading(found.repo), *lines, *beside(found.skipped), *left(found.unread)]


def described(found: StatusSchema, _: tuple[str, ...]) -> list[str]:
    return json.dumps(found.schema, indent=2, ensure_ascii=False).split("\n")


def rows(found: StatusRows, _: tuple[str, ...]) -> list[str]:
    return [*found.notes, *(line for row in found.rows for line in text_of(row))]


ACTION = Exits("action", {True: 1, False: 0})

VIEWS = (
    View(
        Status,
        text=(
            "repo",
            "verdict",
            "summary",
            "running",
            "waits_on_you",
            "waits_on_others",
            "next",
            "goals",
            "last_landed",
            "default_branch",
            "releases",
            "machinery",
            "folded",
            "unplaced",
            "unread",
            "skipped",
            "oldest_fact_at",
        ),
        exception=answer,
        exits=ACTION,
    ),
    View(StatusSection, text=("repo", "section", "value", "unread", "skipped"), exception=part),
    View(StatusSchema, text=("schema",), exception=described, record="schema"),
    View(StatusRows, text=("notes", "rows"), exception=rows, exits=ACTION),
)
