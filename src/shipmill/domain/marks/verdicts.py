"""The triage verdict as every reader reads it (#2960, spec 160 part 3c): the `verdict` marker of
`codec.MARKS`, read through `codec.opening` and written through `codec.render`.

A verdict counts only as the pair that opens a text carrying the agent marker (D-62): the opening
pair says what the text is, so a verdict a comment quotes further down makes it no verdict, and a
text whose first opening pair is malformed or of another kind is none. The prose a session writes
under the pair (`Triage: **implement**. Serves: G-1.` and the rest) is for people; no reader reads
it, and a verdict a person types by hand is prose that counts for nothing (spec 160 section 2).
Whether the App or a trusted person wrote the text stays each reader's own check (D-16).

The writers: `ops.triage_verdict.verdict_body` (implement), `ops.spec_open.verdict` (feature),
`pool.verdict_comment` (duplicate), and every other verdict a session posts with the pair
`shipmill marker render verdict word=...` prints (the skills' templates).
"""

from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import Marker, Token
from shipmill.domain.reference import GoalRef, ItemRef

KIND = "verdict"
# The verdict holds item refs (`grouped`), read against the item's repo; a reader that reads no
# ref key may read it against this placeholder, as question_family's readers do
REPO = "shipmill/shipmill"
# The marker's word as the readers and their lines name it (triage's TRIAGE_VERDICTS, and
# implement): one token in a marker, a phrase in prose
_READ = {"wont-fix": "won't fix", "needs-decision": "needs a decision"}
_WRITTEN = {read: word for word, read in _READ.items()}


def written(word: str) -> str:
    """A verdict's word as its marker spells it: `won't fix` as wont-fix, `needs a decision` as
    needs-decision, every other word as it is"""
    return _WRITTEN.get(word, word)


@dataclass(frozen=True, slots=True)
class Verdict:
    """What a verdict marker says: its word as the readers name it, the goals it serves (those it
    leads with among them), the goals it leads with (spec 111's direction rule reads them alone;
    a verdict naming none leads with all it serves), whether it is product intake's plan verdict
    (word plan, or plan=yes), the non-goal a Won't fix hits, the items a grouped request went
    into, the paths a postpone revisits on (spec 061), and the condition an opportunity is kept
    open until (#2266), text carried and never read for a state"""

    word: str
    serves: tuple[GoalRef, ...] = ()
    lead: tuple[GoalRef, ...] = ()
    plan: bool = False
    hits: str | None = None
    grouped: tuple[ItemRef, ...] = ()
    revisit: tuple[str, ...] = ()
    kept: str | None = None

    @property
    def implement(self) -> bool:
        """Whether the verdict is implement, which reads NEEDS_PR (classify_open)"""
        return self.word == "implement"


def _many(marker: Marker, key: str) -> tuple[object, ...]:
    value = marker.values.get(key, ())
    return value if isinstance(value, tuple) else (value,)


def _tokens(marker: Marker, key: str) -> tuple[str, ...]:
    found = _many(marker, key)
    if not all(isinstance(one, Token) for one in found):
        raise ShipmillError(f"a verdict's key {key} holds no token: {found!r}")
    return tuple(one.text for one in found if isinstance(one, Token))


def _goals(marker: Marker, key: str) -> tuple[GoalRef, ...]:
    found = _many(marker, key)
    if not all(isinstance(one, GoalRef) for one in found):
        raise ShipmillError(f"a verdict's key {key} holds no goals: {found!r}")
    return tuple(one for one in found if isinstance(one, GoalRef))


def _refs(marker: Marker, key: str) -> tuple[ItemRef, ...]:
    found = _many(marker, key)
    if not all(isinstance(one, ItemRef) for one in found):
        raise ShipmillError(f"a verdict's key {key} holds no items: {found!r}")
    return tuple(one for one in found if isinstance(one, ItemRef))


def read(body: str, repo: str) -> Verdict | None:
    """The verdict of the pair that opens body when it is a well-formed verdict marker, its
    `grouped` items read as items of repo (the item's own); None otherwise, a malformed first
    pair included, so a well-formed pair after it never counts in its place"""
    found = codec.opening(body, repo)
    first = found[0] if found else None
    return of(first if isinstance(first, Marker) else None)


def of(first: Marker | None) -> Verdict | None:
    """The verdict a text's opening marker says (`item.Remark.opening`); None for no verdict"""
    if first is None or first.kind != KIND:
        return None
    words = _tokens(first, "word")
    if len(words) != 1:
        raise ShipmillError(f"a verdict names one word, got {words!r}")
    lead, serves = _goals(first, "lead"), _goals(first, "serves")
    hits, kept = _tokens(first, "hits"), _tokens(first, "kept")
    return Verdict(
        _READ.get(words[0], words[0]),
        tuple(dict.fromkeys((*serves, *lead))),
        lead or serves,
        words[0] == "plan" or first.values.get("plan") is True,
        hits[0] if hits else None,
        tuple(dict.fromkeys(_refs(first, "grouped"))),
        tuple(dict.fromkeys(_tokens(first, "revisit"))),
        kept[0] if kept else None,
    )


def word(body: str) -> str | None:
    """The word of the verdict that opens body, as the readers name it; None for no verdict"""
    found = read(body, REPO)
    return None if found is None else found.word


def is_verdict(body: str) -> bool:
    """Whether a verdict pair opens body"""
    return read(body, REPO) is not None


def pair(repo: str, word: str, **keys: object) -> str:
    """The visible line and the marker line of a verdict, word as the readers name it, its
    `grouped` items written as items of repo: `codec.render` over `Marker.of`"""
    visible, line = codec.render(Marker.of(KIND, repo, word=written(word), **keys))
    return f"{visible}\n{line}"
