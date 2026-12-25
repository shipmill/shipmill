"""`triage verdict`: the two verdicts the merge gate reads an issue's allowed files from, an
**implement** and a proposed plan, which waits for its person's `apply`"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.grammar import FILES_WORD, GOAL_ID
from shipmill.domain.items.allowed_files import files_lines, unslashed
from shipmill.domain.items.label import NEEDS_DECISION
from shipmill.domain.items.plan_path import path_problem
from shipmill.domain.marks import question_family, verdicts
from shipmill.ops.composed import (
    RecordHub,
    RepoLabels,
    bad,
    in_words,
    login,
    nobody,
    standing,
    unsendable,
    write,
)
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.refusal import Code, Refusal, collect
from shipmill.ops.relay import one_line

NAME = "triage verdict"
PLAN_CLOSING = "@{login} Reply `apply` to build it, or reply with your own."


class Word(StrEnum):
    IMPLEMENT = "implement"
    PLAN = "plan"


@dataclass(frozen=True, slots=True, kw_only=True)
class Verdict:
    """A verdict and its plan. `to` is whom a proposed plan waits on; `waits`, that a question follows,
    and `when`, when the work is due, are an implement verdict's"""

    number: int
    word: Word
    plan: str
    files: tuple[str, ...] = ()
    to: str | None = None
    serves: tuple[str, ...] = ()
    waits: bool = False
    when: str | None = None
    dry_run: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class VerdictRecorded(Recorded):
    """The verdict as posted, with the allowed files the merge gate reads in it"""

    label_added: bool
    files: tuple[str, ...]


def verdict(
    hub: RecordHub,
    labels: RepoLabels,
    given: Verdict,
    goals: Callable[[], frozenset[str]],
    is_folder: Callable[[str], bool],
) -> Effect[VerdictRecorded]:
    """Post the verdict, a plan's with `needs-decision`. `goals` gives the ids the direction lists, and
    `is_folder` whether the default branch has a folder there; each is asked only for what was given"""
    thread = hub.thread(given.number)
    found = [*_arguments(given, goals), *_files(given, is_folder), *in_words((given.plan, given.when or ""))]
    if given.word is Word.PLAN and (given.to is None or nobody(given.to) is not None):
        collect(*found)  # a plan's question names whom it asks
    body = verdict_body(given, hub.repo)
    posted = standing(thread, body)
    if not any(refusal.code is Code.FILES_UNREADABLE for refusal in found):
        found += _read_back(given, body)
    collect(*found, *([] if posted is not None else unsendable(hub, body)))
    label = NEEDS_DECISION if given.word is Word.PLAN else None
    already = posted is not None
    if given.dry_run:
        lines = (body,) if posted is None else (f"already posted: {posted.url}",)
        shown = VerdictRecorded(
            NAME,
            item=thread.ref,
            comment=None,
            dry_run=True,
            already=already,
            lines=lines,
            label_added=False,
            files=given.files,
        )
        return Effect(shown, NOTHING)
    url, done = write(hub, labels, thread, body, posted, label)
    adds = label is not None and label not in thread.labels
    made = VerdictRecorded(NAME, item=thread.ref, comment=url, already=already, label_added=adds, files=given.files)
    return Effect(made, done)


def _arguments(given: Verdict, goals: Callable[[], frozenset[str]]) -> list[Refusal]:
    found = [None if given.plan.strip() else bad("the plan file is empty")]
    if given.word is Word.PLAN:
        if given.waits or given.when:
            found.append(bad("--waits and --when go with implement, not with a proposed plan"))
        found.append(
            bad("a proposed plan needs --to, whose `apply` it waits on") if given.to is None else nobody(given.to)
        )
    elif given.to is not None:
        found.append(bad("--to goes with plan, whose `apply` waits on that person; implement mentions nobody"))
    found.append(one_line(NAME, "when", given.when, "S-107-8"))
    unlisted = [goal for goal in given.serves if GOAL_ID.fullmatch(goal) is None]
    if given.serves and not unlisted:
        listed = goals()
        unlisted = [goal for goal in given.serves if goal not in listed]
    if unlisted:
        found.append(bad(f"--serves {', '.join(unlisted)} names no goal the direction lists"))
    return [refusal for refusal in found if refusal is not None]


def _files(given: Verdict, is_folder: Callable[[str], bool]) -> list[Refusal]:
    """The refusals of allowed files the merge gate couldn't read, or would read as allowing nothing"""
    found = []
    problems = [why for why in map(path_problem, given.files) if why is not None]
    if problems:
        said = f"--files: {'; '.join(problems)}, so the merge gate can't read it as an allowed file"
        found.append(Refusal(Code.FILES_UNREADABLE, said, "give each path relative to the repo's root"))
    elif bare := unslashed(given.files, is_folder):
        said = f"--files: {bare}"
        found.append(Refusal(Code.FILES_UNREADABLE, said, "give each folder with its slash", rule="S-171-14"))
    own = next((line for line in given.plan.splitlines() if FILES_WORD.match(line)), None)
    if own is not None:
        said = f"a line of the plan file starts `Files:` ({own.strip()[:60]!r}), and the command writes that line"
        found.append(Refusal(Code.RECORD_MARKER, said, "give the paths to --files alone", rule="S-150-10"))
    return found


def _read_back(given: Verdict, body: str) -> list[Refusal]:
    """The refusal of a `Files:` line the merge gate would read otherwise than given, such as one a fence
    the plan leaves open takes in"""
    read, why = files_lines(body)
    if not given.files or (not why and read == given.files):
        return []
    said = f"the merge gate would read the `Files:` line as {why or read or 'no line'}, not as the paths given"
    return [Refusal(Code.FILES_UNREADABLE, said, "close every fence of the plan file")]


def verdict_body(given: Verdict, repo: str) -> str:
    """The verdict's comment: its pair, which alone its readers read, the prose, the plan and its files"""
    lines = [given.plan.strip()]
    if given.files:
        lines.append(f"- Files: {', '.join(f'`{path}`' for path in given.files)}")
    if given.word is Word.PLAN:
        who = login(given.to or "")
        pair = question_family.pair(question_family.QUESTION_KIND, zone="fix", to=who)
        return "\n".join([pair, "Proposed plan:", "", *lines, "", PLAN_CLOSING.format(login=who)]) + "\n"
    head = f"Triage: **implement**{f', {given.when.strip()}' if given.when else ''}."
    if given.serves:
        head += f" Serves: {', '.join(given.serves)}."
    if given.waits:
        head += " Waits on your decision below."
    # a goal the verdict refuses is never posted, so the pair takes the ones it can hold
    goals = tuple(dict.fromkeys(goal for goal in given.serves if GOAL_ID.fullmatch(goal) is not None))
    pair = verdicts.pair(repo, Word.IMPLEMENT, **({"serves": goals} if goals else {}))
    return "\n".join([pair, head, "", *lines]) + "\n"
