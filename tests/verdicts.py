"""Triage verdict comments as shipmill writes them, for tests (spec 160 part 3c): each opens with
its `verdict` pair, the session's `Triage:` prose under it for people, and is marked as the hub
that posts it marks it, so a reader counts it (D-62). A verdict a command composes comes from that
command's composer (`ops.triage_verdict` for `shipmill triage verdict`, `spec_open.verdict` for
`shipmill spec open`, `pool_take.verdict_comment` for a pool review's duplicate); every other verdict
follows the skills' templates (comments.md, opportunity.md, plan.md), whose pair a session gets
from `shipmill marker render verdict` and posts through `shipmill gh`, which marks it"""

from collections.abc import Sequence

from shipmill.domain.gate.spec_file import SpecHead, SpecPath
from shipmill.domain.items.pool_proposal import Fingerprint, Proposal, ProposalId, ProposalKind
from shipmill.domain.marks import verdicts
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.ops import spec_open
from shipmill.ops.pool_take import verdict_comment
from shipmill.ops.triage_verdict import Verdict, Word, verdict_body

REPO = "o/r"
POOL_ID = "P-0123abcd"


def pair(
    word: str,
    *,
    serves: Sequence[str] = (),
    hits: str | None = None,
    grouped: Sequence[str] = (),
    revisit: Sequence[str] = (),
    kept: str | None = None,
    repo: str = REPO,
) -> str:
    """The visible line and the marker line of a verdict, word as the readers name it (`won't
    fix`, `needs a decision`), through `verdicts.pair`"""
    keys: dict[str, object] = {}
    for name, value in (("serves", list(serves)), ("grouped", list(grouped)), ("revisit", list(revisit))):
        if value:
            keys[name] = value
    if hits is not None:
        keys["hits"] = hits
    if kept is not None:
        keys["kept"] = kept
    return verdicts.pair(repo, word, **keys)


def verdict(
    word: str,
    rest: str = "",
    *,
    serves: Sequence[str] = (),
    hits: str | None = None,
    grouped: Sequence[str] = (),
    revisit: Sequence[str] = (),
    kept: str | None = None,
    repo: str = REPO,
) -> str:
    """A session's verdict as posted: the pair, then its prose `Triage: **word**`, `. Serves: G-n,
    G-m.` when serves names goals, and rest as given (a sentence after a space, a clause after a
    comma, paragraphs after a blank line), marked"""
    head = pair(word, serves=serves, hits=hits, grouped=grouped, revisit=revisit, kept=kept, repo=repo)
    return marked(f"{head}\nTriage: **{word}**{_serving(serves)}{rest}")


def _serving(serves: Sequence[str]) -> str:
    return f". Serves: {', '.join(serves)}." if serves else ""


def revisit_on(*paths: str) -> str:
    """The prose `Revisit on:` line of a postponed verdict (spec 061), each path in backticks"""
    return "Revisit on: " + ", ".join(f"`{path}`" for path in paths)


def postponed(why: str, *paths: str) -> str:
    """comments.md's Postpone: the verdict revisiting on paths, why, and the `Revisit on:` line"""
    if not paths:
        return verdict("postponed", why)
    return verdict("postponed", f"{why}\n\n{revisit_on(*paths)}", revisit=paths)


NO_GOAL = ": it serves no goal of the direction."
DIRECTION_FILES = ("docs/product.md", "docs/product/**")


def no_goal(rest: str = "", *, revisit: bool = False) -> str:
    """comments.md's Postpone (no goal): the postponed verdict, `: it serves no goal of the
    direction.` and rest, and with revisit the direction's files as its revisit paths"""
    if not revisit:
        return verdict("postponed", NO_GOAL + rest)
    return verdict("postponed", f"{NO_GOAL}{rest}\n\n{revisit_on(*DIRECTION_FILES)}", revisit=DIRECTION_FILES)


def wont_fix(non_goal: str, words: str | None = None, rest: str = "") -> str:
    """comments.md's Won't fix (non-goal): the verdict hitting non_goal, its prose `: it hits N-n,
    "<words>".`, then rest"""
    quoted = f', "{words}".' if words is not None else ""
    return verdict("won't fix", f": it hits {non_goal}{quoted}{rest}", hits=non_goal)


def grouped(opportunity: str, others: int | None = 2, rest: str = ".") -> str:
    """opportunity.md's grouped request: the opportunity verdict grouped into the opportunity
    (`#N` or `owner/name#N`), its prose `: grouped into #N with k other requests for the same
    outcome.`; others None leaves the count out"""
    tail = rest if others is None else f" with {others} other requests for the same outcome{rest}"
    return verdict("opportunity", f": grouped into {opportunity}{tail}", grouped=(opportunity,))


KEEPS = "The maintainer keeps it open, neither accepted nor declined."


def kept_open(condition: str, sentence: str = KEEPS, *, serves: Sequence[str] = ()) -> str:
    """comments.md's Kept open until: the opportunity verdict kept open until condition, its
    sentence and its prose `Kept open until:` line (#2266)"""
    rest = f" {sentence}" if serves else f". {sentence}"
    return verdict("opportunity", f"{rest}\n\nKept open until: {condition}", serves=serves, kept=condition)


def plan(goal: str, rest: str = "") -> str:
    """plan.md's verdict on a plan issue: the plan verdict serving goal, then rest"""
    return verdict("plan", rest, serves=(goal,))


def filed(parts: str) -> str:
    """plan.md's verdict once the plan's items are filed: the plan verdict, `: accepted and filed:
    <parts>`"""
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
    given = Verdict(
        number=7,
        word=Word.IMPLEMENT,
        plan=plan_text,
        files=tuple(files),
        serves=tuple(serves),
        waits=waits,
        when=when,
    )
    return marked(verdict_body(given, repo))


def proposed(plan_text: str = "The plan:\n\n- read the flag", *, to: str = "romamo", files: Sequence[str] = ()) -> str:
    """A proposed plan as `shipmill triage verdict N plan --to <login>` posts it: a needs-decision
    question in zone fix, marked"""
    return marked(verdict_body(Verdict(number=7, word=Word.PLAN, plan=plan_text, files=tuple(files), to=to), REPO))


def feature(pull: int, *, goals: Sequence[str] = (), path: str = "docs/specs/042-a-thing.md", repo: str = REPO) -> str:
    """The feature verdict `shipmill spec open` posts on the issue, its hold sentence naming the
    spec pull request, marked"""
    spec = SpecHead("A thing", "draft", tuple(goals))
    return marked(spec_open.verdict(spec, SpecPath.parse(path), repo, pull))


def duplicate(of: int, closed: int = 2, *, phrase: str = "the parser drops the last line", home: str = REPO) -> str:
    """A pool review's duplicate verdict (S-145-9), `Triage: **duplicate** of #N.`, marked"""
    found = Proposal(
        ProposalId(POOL_ID),
        ProposalKind.DUPLICATE,
        (ItemRef(home, closed), ItemRef(home, of)),
        {"shared": 3, "phrase": phrase},
        Fingerprint("0123abcd"),
    )
    return marked(verdict_comment(found, home))


TEMPLATE_PAIR = "{pair: word="


def from_template(text: str) -> str:
    """A skill template (comments.md, opportunity.md, plan.md) as a session posts it: its first
    line `{pair: word=<word> ...}` becomes the pair `shipmill marker render verdict word=<word>`
    prints, its other keys being placeholders, and the comment is marked"""
    first, _, rest = text.partition("\n")
    assert first.startswith(TEMPLATE_PAIR), first
    word = first.removeprefix(TEMPLATE_PAIR).split(" ", 1)[0].split("[", 1)[0].rstrip("}")
    return marked(f"{verdicts.pair(REPO, word)}\n{rest}")


def prose(block: str) -> str:
    """A skill template's prose: the block without its leading `{pair: ...}` line, if it has one"""
    first, _, rest = block.partition("\n")
    return rest if first.startswith("{pair: ") else block
