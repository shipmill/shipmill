"""`shipmill review record`: the App's record of a review of a pull request's head, which the merge
gate counts a landing by"""

from collections.abc import Callable, Sequence
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.decide_classify import Reads, read
from shipmill.commands.frame import At, body_of, desk, item_number
from shipmill.domain.marks.review_marks import VERDICTS
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.review_hub import ReviewHub
from shipmill.ops.review_record import NAME, Review, ReviewRecorded, head_moved, record

HELP = "post, as the App, the review of a pull request's head that the merge gate reads as its record (spec 055)"


def run(
    argv: Sequence[str], at: At[ItemHub] = desk, reads: Callable[[Path], Reads] = Reads.of
) -> ops.Effect[ReviewRecorded]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("number", type=item_number, metavar="N", help="the pull request")
    parser.add_argument(
        "--head", required=True, metavar="SHA", help="the head the review read, its full 40-character SHA"
    )
    parser.add_argument("--verdict", required=True, choices=VERDICTS, help="the reviewer's verdict")
    parser.add_argument(
        "--findings",
        metavar="confirmed=N,rejected=N,minor=N",
        help="the second look's marks over a refusal's findings (spec 075)",
    )
    parser.add_argument("--body-file", required=True, type=Path, metavar="FILE", help="the reviewer's report")
    parser.add_argument(
        "--writer",
        required=True,
        metavar="SESSION",
        help="the recording session's id; a session that pushed a commit to the pull request can't record (spec 118)",
    )
    args = parser.parse_args(argv)
    given = Review(
        number=args.number,
        head=args.head,
        verdict=args.verdict,
        writer=args.writer,
        report=body_of(args.body_file, "S-055-16"),
        findings=args.findings,
    )
    # not `write=True`, whose refusal in a repo with no App offers the host's login, which records nothing
    here = at(args.repo, NAME, write=False)

    def landing(head: str) -> tuple[str, ...]:
        """The landing `decide classify --pr` gives, by the levels at origin/HEAD (S-083-11)"""
        found = read(here.top, "origin/HEAD", given.number, reads(here.top))
        if found.head != head:
            raise head_moved(given.number, head, found.head)
        return found.answer.landing.lines()

    return here.carry(lambda: record(ReviewHub(here.writer), given, landing))
