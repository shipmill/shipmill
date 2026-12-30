"""The merge gate's refusal of a spec pull request that names no open issue (spec 053), and the approved
specs a pull request changes past their format (D-81, #1311)"""

from collections.abc import Callable, Iterable

from shipmill.domain.items import item_marks
from shipmill.domain.items.pull_text import spec_refs
from shipmill.domain.marks.codec import Marker
from shipmill.ops.gate_reason import Reason
from shipmill.ops.gate_thread import GRAPHQL_INT, Issues
from shipmill.ops.refusal import Code

NO_ISSUE = (
    "names no feature issue: open it with the `spec open` command, or record the reading of a person's body "
    "(`readings record <PR> --of body ... spec_for=#N`) for the open issue it specifies"
)
# shipmill's own body (D-62), which holds no prose to record a reading of (#3441): what clears it
# depends on whether `spec adopt` can write the pair into it
ADOPT = (
    "names no feature issue: no `item spec_for=` pair opens its body; run `spec adopt`, which checks the spec and the "
    "issue its `Spec for #N` line names and writes the pair"
)
NOT_OPEN = (
    "names no feature issue: the `item spec_for=` pair that opens its body names no open issue of the repo; reopen "
    "that issue, or open the spec's pull request for another with `spec open`"
)
NOT_THE_APPS = (
    "names no feature issue: its body carries the agent marker with no `item spec_for=` pair, and shipmill's App "
    "didn't open it, so no command writes the pair; open the spec's pull request with `spec open`"
)
# what clears a body whose first pair has no place for `item spec_for=`, which `spec adopt` refuses too (#3875)
FIX_PAIR = (
    "fix the body's first marker pair, so an `item` pair or none opens it and `spec adopt` can write the pair, "
    "or open the spec's pull request again with `spec open`"
)
NO_PLACE = (
    "names no feature issue: its body opens with a marker pair of another kind, or a malformed one, where no "
    f"`item spec_for=` pair fits; {FIX_PAIR}"
)
CHANGES_APPROVED = "{spec} changes approved Behaviour"


def spec_problems(
    body: str,
    refusal: Callable[[], str],
    reading: Callable[[], Marker | None],
    read: Callable[[list[int]], tuple[str, Issues]],
) -> list[str]:
    """Why a pull request that adds a spec is refused: its body names no open issue of the repo, by its pair
    or by a person's reading, read only for a person's body. refusal words it; read gives the repo and the
    issues"""
    refs = spec_refs(body, None if item_marks.signed(body) else reading())
    numbers = sorted({n for _, n in refs if 0 < n <= GRAPHQL_INT})
    if numbers:
        home, nodes = read(numbers)
        for repo, n in refs:
            node = nodes.get(n) if repo is None or repo.lower() == home.lower() else None
            if node is not None and node.get("__typename") == "Issue" and node.get("state") == "OPEN":
                return []
    return [refusal()]


def own_refusal(body: str, author: str, number: int, bot_login: str | None, cli: str) -> str:
    """Why a spec pull request names no open issue, with the command that clears it (#3441), "" when none
    does: `spec adopt` only on shipmill's body with no pair, in a pull request the App opened, where it can
    write the pair, as `spec adopt` asks `item_marks.with_spec_for` (#3875). Its `Spec for` line is prose,
    which `spec adopt` reads and this doesn't (S-160-21)"""
    if not item_marks.signed(body):
        return NO_ISSUE
    if item_marks.spec_for(body) is not None:
        return Reason(Code.SPEC_NO_ISSUE, NOT_OPEN, "")
    if author != bot_login if bot_login is not None else not author.endswith("[bot]"):
        return Reason(Code.SPEC_NO_ISSUE, NOT_THE_APPS, "")
    if not item_marks.takes_spec_for(body):
        return Reason(Code.SPEC_NO_ISSUE, NO_PLACE, "")
    return Reason(Code.SPEC_NO_ISSUE, ADOPT, f"{cli} spec adopt {number}")


def approved_edits(approved: Iterable[str], moved: Iterable[str], changed: Callable[[str], bool]) -> list[str]:
    """Each approved or built spec changed past its format: a renamed one by its old path, unread, and one
    `same-approval` finds changed, which itself leaves out what is filled in after the approval (D-233)"""
    return [CHANGES_APPROVED.format(spec=spec) for spec in (*moved, *filter(changed, approved))]
