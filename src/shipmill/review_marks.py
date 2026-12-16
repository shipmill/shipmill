"""A review record's markers as every reader reads them (#2960, spec 160 part 3d): the `review`,
`findings` and `writer` markers of `model.MARKS`, read through `marker_text.opening` and written
through `marker_text.render`.

A review record is a pull request review the App posts with `shipmill review record` (spec 055).
Its pairs open its body: the `review` pair first, which says it is a record and its verdict, then
the `findings` pair after a second look (spec 075) and the `writer` pair naming the session that
recorded it (spec 118). `findings` and `writer` count only among the record's opening pairs
(D16): a pair the report quotes further down counts for nothing, and a body whose first opening
pair is malformed or of another kind is no record. A body without the agent marker is a person's
review and holds none. Whether the App wrote the review stays each reader's own check
(`pr_gate.record_of`, `metrics.verdict`, the retro's `bot_login`).

The one writer is `review_record.record`; `shipmill gh` refuses these pairs by hand
(WRITER_BY_OPERATION), and `marker render` refuses them, since no session writes them.
"""

from dataclasses import dataclass

from shipmill import marker_text
from shipmill.errors import ReleaseError
from shipmill.model import Marker, Token

REVIEW_KIND = "review"
FINDINGS_KIND = "findings"
WRITER_KIND = "writer"
KINDS = (REVIEW_KIND, FINDINGS_KIND, WRITER_KIND)
VERDICTS = ("merge", "refuse")
# The record's kinds hold no item ref, so no repo shows in their pairs; the codec asks for one all
# the same, and the writer and the readers give it this one
REPO = "shipmill/shipmill"


@dataclass(frozen=True, slots=True)
class Counts:
    """S-075-4: a second look's counts of a refusal's findings: confirmed, rejected and minor"""

    confirmed: int
    rejected: int
    minor: int

    def __post_init__(self) -> None:
        for name in ("confirmed", "rejected", "minor"):
            count = getattr(self, name)
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ReleaseError(f"a findings count is a whole number of 0 or more; {name} is {count!r}")


@dataclass(frozen=True, slots=True)
class Record:
    """What a review record's opening pairs say: its verdict, merge or refuse, the second look's
    counts when it had one, and the recording session's id, in lowercase, when it names one"""

    verdict: str
    findings: Counts | None = None
    writer: str | None = None

    def __post_init__(self) -> None:
        if self.verdict not in VERDICTS:
            raise ReleaseError(f"a review record's verdict is merge or refuse, got {self.verdict!r}")
        if self.writer is not None and self.writer != self.writer.lower():
            raise ReleaseError(f"a review record's writer is kept in lowercase, got {self.writer!r}")


def pairs(verdict: str, findings: Counts | None, writer: str) -> str:
    """The record's opening pairs, each a visible line over its marker line: the verdict, the
    findings when given, and the writer, through `marker_text.render`"""
    markers = [Marker.of(REVIEW_KIND, REPO, verdict=verdict)]
    if findings is not None:
        counts = {"confirmed": findings.confirmed, "rejected": findings.rejected, "minor": findings.minor}
        markers.append(Marker.of(FINDINGS_KIND, REPO, **counts))
    markers.append(Marker.of(WRITER_KIND, REPO, session=writer))
    return "\n".join(line for marker in markers for line in marker_text.render(marker))


def _text(marker: Marker, key: str) -> str:
    value = marker.values[key]
    if not isinstance(value, Token):
        raise ReleaseError(f"{marker.kind}'s key {key} holds no token: {value!r}")
    return value.text


def _count(marker: Marker, key: str) -> int:
    value = marker.values[key]
    if not isinstance(value, int) or isinstance(value, bool):
        raise ReleaseError(f"{marker.kind}'s key {key} holds no count: {value!r}")
    return value


def read(body: str) -> Record | None:
    """The record a review's body is: its well-formed `review` pair opens it, with the first
    well-formed `findings` and `writer` pairs among its opening pairs; None for no record"""
    found = marker_text.opening(body, REPO)
    first = found[0] if found else None
    if not isinstance(first, Marker) or first.kind != REVIEW_KIND:
        return None
    opening = [marker for marker in found[1:] if isinstance(marker, Marker)]
    counted = next((marker for marker in opening if marker.kind == FINDINGS_KIND), None)
    named = next((marker for marker in opening if marker.kind == WRITER_KIND), None)
    findings = (
        None
        if counted is None
        else Counts(_count(counted, "confirmed"), _count(counted, "rejected"), _count(counted, "minor"))
    )
    return Record(_text(first, "verdict"), findings, None if named is None else _text(named, "session").lower())


def verdict(body: str) -> str | None:
    """The verdict of the record a review's body is, merge or refuse; None for no record"""
    record = read(body)
    return None if record is None else record.verdict
