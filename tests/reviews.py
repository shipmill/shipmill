"""Review records as `shipmill review record` writes them, for tests (spec 160 part 3d): a review
body its pairs open, `review`, then `findings` after a second look and `writer`, each a visible
line over its marker line through `review_marks.pairs`, the reviewer's report under them, and
marked as `shipmill gh` marks the review it posts, so a reader counts it (D-62). A record naming no
writer, written before spec 118, is built pair by pair through `marker_text.render`"""

from shipmill import marker_text
from shipmill.agent_marker import marked
from shipmill.domain.marks import review_marks
from shipmill.model import Marker

WRITER = "reviewer-2"
REPORT = "The report."


def pair(kind: str, **keys: object) -> str:
    """One pair of a record's kinds, its visible line over its marker line"""
    visible, line = marker_text.render(Marker.of(kind, review_marks.REPO, **keys))
    return f"{visible}\n{line}"


def findings(confirmed: int, rejected: int = 0, minor: int = 0) -> str:
    """A record's findings pair"""
    return pair(review_marks.FINDINGS_KIND, confirmed=confirmed, rejected=rejected, minor=minor)


def pairs(verdict: str, counts: tuple[int, int, int] | None = None, writer: str | None = WRITER) -> str:
    """A record's opening pairs, as `review record` writes them; writer None: a record naming none"""
    found = None if counts is None else review_marks.Counts(*counts)
    if writer is not None:
        return review_marks.pairs(verdict, found, writer)
    lines = [pair(review_marks.REVIEW_KIND, verdict=verdict)]
    if counts is not None:
        lines.append(findings(*counts))
    return "\n".join(lines)


def body(
    verdict: str,
    counts: tuple[int, int, int] | None = None,
    writer: str | None = WRITER,
    report: str = REPORT,
) -> str:
    """A record's whole body as the App posts it: its pairs, the report under them, marked"""
    return marked("\n\n".join(part for part in (pairs(verdict, counts, writer), report) if part))
