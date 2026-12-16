"""#2259 (S-104-1, S-104-2): a waiter the body names only as the item's parent, as what waits on
the item, or in its check is no loop; any other mention of it still warns. A hand-off's step
warns on the items its pair says the step waits on alone (`handoff waits=`, spec 160 part 3d)"""

from collections.abc import Sequence

from shipmill import thread_marks
from shipmill.item_links import Step, references
from shipmill.model import ItemRef
from tests.test_status_item import row
from tests.test_status_item_warnings import CHAIN, ITEM, LOOP_263, needs_of, node, plan, said, step
from tests.test_status_picture import REPO

from . import threads

# acme/web#9 waits on the item, acme/web#4, as #2221 waited on #2236
PARENT = [row(f"{REPO}#4", "READY"), row(f"{REPO}#9", "BLOCKED", f"{REPO}#4")]
LOOP_9 = (
    "  warning: the step names #9, which waits on this item (#9 -> this): if the step needs it first, neither can move"
)
BODY_LOOP_9 = LOOP_9.replace("the step names", "the body names")


def handoff(
    steps: str, check: str | None = None, opening: str = "nothing holds this probe", waits: Sequence[str] = ()
) -> Step:
    """A trusted hand-off in comments.md's shape: its pair naming what the step waits on, its
    opening, its steps quoted, its check quoted"""
    body = threads.your_turn("@amy", opening, (steps,), check=check, waits=waits, repo=REPO)
    mark = thread_marks.handoff(body, REPO)
    assert mark is not None
    return Step("Run the probe", "2026-12-06", mark.waits)


def warnings(lines: list[str]) -> list[str]:
    return [line for line in lines if line.startswith("  warning:")]


def test_s104_1_a_hand_off_naming_the_waiter_as_what_waits_on_it_and_in_its_check_warns_nothing() -> None:
    """The issue's Check: #2236's hand-off, `#N waits on its answer` and a check naming #N"""
    given = handoff(
        "1. Run a headless session and post its answer here",
        "This issue carries the answer. #9 then takes the grant up.",
        "nothing holds this probe, and #9 waits on its answer",
    )
    assert warnings(said(plan(), PARENT, given)) == []
    assert warnings(said(plan(), PARENT, handoff("Run the probe", "acme/web#9 reads the answer"))) == []


def test_s104_2_a_body_naming_the_waiter_as_its_parent_or_in_its_check_warns_nothing() -> None:
    # spec 160 (#2960): a person's prose names nothing, its Part of line and ## Check included
    for parent in ("Part of #9: the probe its grant waits on.", "Part of: #9", "part of #9, #11 and #12"):
        needs = needs_of(node(f"{parent} A person runs it.\n\n## Check\n\n#9 takes it up.\n", "OWNER"))
        assert needs == () and warnings(said(plan(), PARENT, needs=needs)) == [], parent


def test_s104_1_a_waiter_named_also_as_needed_first_still_warns() -> None:
    both = handoff("Deploy once acme/web#9 is deployed", "#9 then takes it up", "#9 waits on its answer", ("#9",))
    assert warnings(said(plan(), PARENT, both)) == [LOOP_9]
    assert warnings(said(plan(), CHAIN, step("acme/rest#263"))) == [LOOP_263]
    after_check = "Part of #9.\n\n## Check\n\nIt runs.\n\n## Steps\n\nShip it after #9 deploys.\n"
    needs = needs_of(node(after_check, "OWNER", depends=("#9",)))  # the reading of its body (spec 160)
    assert warnings(said(plan(), PARENT, needs=needs)) == [BODY_LOOP_9]


def test_s104_1_a_steps_prose_warns_nothing_its_pairs_waits_do() -> None:
    for steps in ("Part of #9: deploy it first", "Wait until #9 takes effect, then set up the probe"):
        assert warnings(said(plan(), PARENT, handoff(steps))) == [], steps
        assert warnings(said(plan(), PARENT, handoff(steps, waits=("#9",)))) == [LOOP_9], steps


def test_s160_23_a_bodys_prose_names_nothing_its_reading_does() -> None:
    for text in ("Ship this on the first part of #9, which deploys first.", "- **Part of #9**", "`Part of #9`"):
        assert warnings(said(plan(), PARENT, needs=needs_of(node(text, "OWNER")))) == [], text
        read = needs_of(node(text, "OWNER", depends=("#9",)))
        assert warnings(said(plan(), PARENT, needs=read)) == [BODY_LOOP_9], text


def test_references_still_reads_every_mention() -> None:
    text = "Part of #9. #9 waits on its answer.\n\n## Check\n\n#11 takes it up."
    assert references(text, ITEM) == (ItemRef(REPO, 9), ItemRef(REPO, 11))
