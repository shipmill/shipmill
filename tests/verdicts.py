"""Triage verdict comments as shipmill writes them today, for tests: a verdict a command composes
comes from that command's composer (`asking.verdict_body` for `shipmill triage verdict`,
`spec_open.verdict` for `shipmill spec open`, `pool.verdict_comment` for a pool review's
duplicate), marked as the hub that posts it marks it; every other verdict follows the skills'
templates (comments.md, opportunity.md, plan.md), which a session posts through `shipmill gh`,
so a test that needs the posted form passes it to `agent_marker.marked`. Spec 160 part 3c moves
these texts to marker pairs, here in one place (#2960). A test that checks a verdict's wording
itself keeps its own text"""

from collections.abc import Sequence

from shipmill import asking, pool, spec_open
from shipmill.agent_marker import marked
from shipmill.model import ItemRef

MARKER = "Triage:"
REPO = "o/r"
POOL_ID = "P-0123abcd"


def verdict(word: str, rest: str = "", *, serves: Sequence[str] = ()) -> str:
    """`Triage: **word**`, then `. Serves: G-n, G-m.` when serves names goals, then rest as
    given (a sentence after a space, a clause after a comma, paragraphs after a blank line)"""
    return f"{MARKER} **{word}**{_serving(serves)}{rest}"


def plain(word: str, rest: str = "", *, serves: Sequence[str] = ()) -> str:
    """The plain form, `Triage: word` without the bold, that a person or an older session wrote
    and the readers still read"""
    return f"{MARKER} {word}{_serving(serves)}{rest}"


def _serving(serves: Sequence[str]) -> str:
    return f". Serves: {', '.join(serves)}." if serves else ""


def revisit_on(*paths: str) -> str:
    """The `Revisit on:` line of a postponed verdict (spec 061), each path in backticks"""
    return "Revisit on: " + ", ".join(f"`{path}`" for path in paths)


def postponed(why: str, *paths: str, word: str = "postponed") -> str:
    """comments.md's Postpone: the verdict, why, and its `Revisit on:` line when paths are given"""
    text = verdict(word, why)
    return f"{text}\n\n{revisit_on(*paths)}" if paths else text


NO_GOAL = ": it serves no goal of the direction."
DIRECTION_FILES = ("docs/product.md", "docs/product/**")


def no_goal(rest: str = "", *, revisit: bool = False) -> str:
    """comments.md's Postpone (no goal): `Triage: **postponed**: it serves no goal of the
    direction.`, then rest, and with revisit the `Revisit on:` line naming the direction's files"""
    text = verdict("postponed", NO_GOAL + rest)
    return f"{text}\n\n{revisit_on(*DIRECTION_FILES)}" if revisit else text


def wont_fix(non_goal: str, words: str | None = None, rest: str = "") -> str:
    """comments.md's Won't fix (non-goal): `Triage: **won't fix**: it hits N-n, "<words>".`, then
    rest; without words the line stops at the id"""
    quoted = f', "{words}".' if words is not None else ""
    return verdict("won't fix", f": it hits {non_goal}{quoted}{rest}")


def grouped(opportunity: str, others: int | None = 2, rest: str = ".") -> str:
    """opportunity.md's grouped request: `Triage: **opportunity**: grouped into #N with k other
    requests for the same outcome.`; others None leaves the count out (`grouped into #N.`)"""
    if others is None:
        return verdict("opportunity", f": grouped into {opportunity}{rest}")
    tail = f" with {others} other requests for the same outcome{rest}"
    return verdict("opportunity", f": grouped into {opportunity}{tail}")


KEEPS = "The maintainer keeps it open, neither accepted nor declined."


def kept_open(condition: str, sentence: str = KEEPS, *, serves: Sequence[str] = ()) -> str:
    """comments.md's Kept open until: the opportunity verdict, its sentence, and its `Kept open
    until:` line (#2266)"""
    head = verdict("opportunity", f" {sentence}", serves=serves) if serves else verdict("opportunity", f". {sentence}")
    return f"{head}\n\nKept open until: {condition}"


def plan(goal: str, rest: str = "") -> str:
    """plan.md's verdict on a plan issue: `Triage: **plan**. Serves: G-n.`, then rest"""
    return verdict("plan", rest, serves=(goal,))


def filed(parts: str) -> str:
    """plan.md's line once the plan's items are filed: `Triage: **plan**: accepted and filed: <parts>`"""
    return verdict("plan", f": accepted and filed: {parts}")


def implement(
    plan_text: str = "The plan:\n\n- read the flag",
    *,
    files: Sequence[str] = (),
    serves: Sequence[str] = (),
    when: str | None = None,
    waits: bool = False,
    repo: str = REPO,
) -> str:
    """An implement verdict as `shipmill triage verdict N implement` posts it, with its verdict
    marker, marked"""
    request = asking.VerdictRequest(
        7, asking.Verdict.IMPLEMENT, plan_text, tuple(files), serves=tuple(serves), waits=waits, when=when
    )
    return marked(asking.verdict_body(request, repo))


def proposed(plan_text: str = "The plan:\n\n- read the flag", *, to: str = "romamo", files: Sequence[str] = ()) -> str:
    """A proposed plan as `shipmill triage verdict N plan --to <login>` posts it: a needs-decision
    question in zone fix, marked"""
    request = asking.VerdictRequest(7, asking.Verdict.PLAN, plan_text, tuple(files), to=to)
    return marked(asking.verdict_body(request, REPO))


def feature(pull: int, *, goals: Sequence[str] = (), path: str = "docs/specs/042-a-thing.md", repo: str = REPO) -> str:
    """The feature verdict `shipmill spec open` posts on the issue, its hold sentence naming the
    spec pull request, marked"""
    spec = spec_open.Spec("A thing", "draft", tuple(goals))
    return marked(spec_open.verdict(spec, spec_open.SpecPath.parse(path), repo, pull))


def duplicate(of: int, closed: int = 2, *, phrase: str = "the parser drops the last line", home: str = REPO) -> str:
    """A pool review's duplicate verdict (S-145-9), `Triage: **duplicate** of #N.`, marked"""
    found = pool.Proposal(
        pool.ProposalId(POOL_ID),
        pool.Kind.DUPLICATE,
        (ItemRef(home, closed), ItemRef(home, of)),
        {"shared": 3, "phrase": phrase},
        pool.Fingerprint("0123abcd"),
    )
    return marked(pool.verdict_comment(found, home))
