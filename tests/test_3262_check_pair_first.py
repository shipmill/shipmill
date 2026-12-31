"""Issue 3262: an issue shipmill files or edits with a `## Check` section opens with an `item` pair
holding `check=yes`, the one pair `has_check` reads on shipmill's own body (D-62, spec 160). Without
it the issue read UNBLOCKED or NEEDS_PR instead of VERIFY_DUE, and the gate handed it as build work.
`shipmill gh issue create` and `issue edit --body` put the pair first: a new one when no item pair
opens the body, the item pair moved above another opening pair, `check=yes` added to an item pair
that lacks it. Any other body is sent as before. GitHub is not called"""

import pytest

from shipmill.domain.items import item_marks
from shipmill.domain.marks import codec
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import FILED_KIND, Marker
from shipmill.domain.marks.hand import ANY
from shipmill.ops.refusal import Code, Refused

from .text_rules import REPO, checked

CHECK = "## Check\n\nThe repro no longer reproduces."
ITEM_CHECK = item_marks.pair(REPO, check=True)
ITEM_BUILDS = item_marks.pair(REPO, builds="docs/specs/165-self-found-hold.md")
FILED = "\n".join(codec.render(Marker.of(FILED_KIND, ANY, origin="steered")))
HANDOFF = "\n".join(codec.render(Marker.of("handoff", ANY, step="ask the maintainer")))


def sent_body(args: list[str]) -> str:
    """The --body gh got: the last one"""
    return [value for name, value in zip(args, args[1:], strict=False) if name == "--body"][-1]


def create(body: str) -> str:
    return sent_body(checked(["issue", "create", "-t", "t", "--body", body]))


def edit(body: str, was: str, kind: str = "issue") -> str:
    return sent_body(checked([kind, "edit", "7", "--body", body], was=was))


def opening_kinds(body: str) -> list[str]:
    return [m.kind if isinstance(m, Marker) else "malformed" for m in codec.opening(body, REPO)]


def has_check(body: str) -> bool:
    """`item_rules.has_check`'s read of shipmill's own body"""
    found = item_marks.read(body, item_marks.HOME)
    return found is not None and found.check


# -- create ----------------------------------------------------------------------------------------


def test_create_with_no_item_pair_puts_item_check_yes_first_and_filed_under_it() -> None:
    body = create(f"Prose.\n\n{CHECK}")
    assert body.split("\n")[:2] == ITEM_CHECK.split("\n")
    assert opening_kinds(body) == ["item", FILED_KIND]
    assert has_check(body)
    assert body.split("\n")[4:6] == ["", "Prose."]


def test_create_moves_an_item_pair_under_another_opening_pair_first() -> None:
    body = create(f"{HANDOFF}\n{ITEM_CHECK}\n\nProse.\n\n{CHECK}")
    assert opening_kinds(body) == ["item", "handoff", FILED_KIND]
    assert body.split("\n")[:4] == [*ITEM_CHECK.split("\n"), *HANDOFF.split("\n")]
    assert body.count("<!-- shipmill:item ") == 1
    assert has_check(body)


def test_create_adds_check_yes_to_an_item_pair_first_that_lacks_it_keeping_its_keys() -> None:
    body = create(f"{ITEM_BUILDS}\nBuilds part of spec S-165.\n\n{CHECK}")
    assert opening_kinds(body) == ["item", FILED_KIND]
    found = item_marks.read(body, REPO)
    assert found is not None
    assert found.check
    assert found.builds == "docs/specs/165-self-found-hold.md"
    assert "Builds part of spec S-165." in body.split("\n")


def test_create_of_an_item_pair_first_holding_check_already_is_sent_as_before() -> None:
    given = f"{ITEM_CHECK}\n\nProse.\n\n{CHECK}"
    body = create(given)
    lines = given.split("\n")
    assert body == marked("\n".join([*lines[:2], *FILED.split("\n"), *lines[2:]]))


@pytest.mark.parametrize("prose", ["Prose with no check.", "## Check in code\n\nRead it.", "### Check\n\nNo."])
def test_create_without_a_check_heading_is_sent_as_before(prose: str) -> None:
    assert create(prose) == marked(f"{FILED}\n\n{prose}")


def test_create_whose_check_heading_stands_only_in_a_code_fence_is_sent_as_before() -> None:
    prose = "An example body:\n\n```\n## Check\n\nRun it.\n```"
    assert create(prose) == marked(f"{FILED}\n\n{prose}")


def test_create_of_a_crlf_body_ends_the_lines_it_adds_as_the_body_does() -> None:
    body = create("Prose.\r\n\r\n## Check\r\n\r\nIt holds.\r\n")
    assert body.startswith(ITEM_CHECK.replace("\n", "\r\n") + "\r\n" + FILED.replace("\n", "\r\n") + "\r\n\r\nProse.")
    assert has_check(body)


def test_create_does_not_move_a_spec_for_pair_past_its_refusal() -> None:
    spec_for = item_marks.pair(REPO, spec_for=f"{REPO}#5")
    with pytest.raises(Refused) as raised:
        create(f"{HANDOFF}\n{spec_for}\n\n{CHECK}")
    assert raised.value.refusals[0].code is Code.SPEC_FOR_BY_OPERATION


# -- edit ------------------------------------------------------------------------------------------


def test_edit_with_no_item_pair_puts_item_check_yes_first() -> None:
    body = edit(f"Prose.\n\n{CHECK}", marked("Prose."))
    assert body.split("\n")[:3] == [*ITEM_CHECK.split("\n"), ""]
    assert has_check(body)


def test_edit_moves_an_item_pair_under_the_filed_pair_first_and_keeps_filed() -> None:
    was = marked(f"{FILED}\n\nProse.")
    body = edit(f"{FILED}\n{ITEM_CHECK}\n\nProse.\n\n{CHECK}", was)
    assert opening_kinds(body) == ["item", FILED_KIND]
    assert body.split("\n")[:4] == [*ITEM_CHECK.split("\n"), *FILED.split("\n")]
    assert has_check(body)


def test_edit_adding_the_check_pair_under_filed_after_a_blank_line_opens_with_one() -> None:
    was = marked(f"{FILED}\n\nProse.")
    body = edit(f"{FILED}\n\n{ITEM_CHECK}\n\nProse.\n\n{CHECK}", was)
    assert opening_kinds(body) == ["item", FILED_KIND]
    assert has_check(body)


def test_edit_adds_check_yes_to_an_item_pair_first_that_lacks_it_keeping_its_keys() -> None:
    was = marked(f"{ITEM_BUILDS}\n{FILED}\n\nProse.")
    body = edit(f"{ITEM_BUILDS}\n{FILED}\n\nProse.\n\n{CHECK}", was)
    assert opening_kinds(body) == ["item", FILED_KIND]
    found = item_marks.read(body, REPO)
    assert found is not None
    assert found.check
    assert found.builds == "docs/specs/165-self-found-hold.md"


def test_edit_of_a_crlf_body_keeps_the_pair_s_line_ends() -> None:
    given = (ITEM_BUILDS + "\n" + FILED + "\n\nProse.\n\n" + CHECK + "\n").replace("\n", "\r\n")
    body = edit(given, marked(f"{ITEM_BUILDS}\n{FILED}\n\nProse."))
    lines = body.split("\n")
    assert all(line.endswith("\r") for line in lines[:4])
    assert has_check(body)


def test_edit_whose_body_opens_with_item_check_yes_is_unchanged_byte_for_byte() -> None:
    given = marked(f"{ITEM_CHECK}\n{FILED}\n\nProse.\n\n{CHECK}")
    assert edit(given, given) == given


@pytest.mark.parametrize("prose", ["Prose with no check.", "## Check in code\n\nRead it."])
def test_edit_without_a_check_heading_is_sent_as_before(prose: str) -> None:
    assert edit(prose, marked("Prose.")) == marked(prose)


def test_edit_of_a_person_s_body_is_left_as_it_is() -> None:
    given = f"Prose.\n\n{CHECK}"
    assert edit(given, "A person's body.") == given


def test_edit_of_a_pull_request_s_body_is_left_as_it_is() -> None:
    given = f"Prose.\n\n{CHECK}"
    assert edit(given, marked("Prose."), kind="pr") == marked(given)


def test_a_comment_is_left_as_it_is() -> None:
    given = f"Prose.\n\n{CHECK}"
    assert sent_body(checked(["issue", "comment", "7", "--body", given])) == marked(given)


def test_edit_does_not_move_a_spec_for_pair_past_its_refusal() -> None:
    spec_for = item_marks.pair(REPO, spec_for=f"{REPO}#5")
    was = marked(f"{FILED}\n\nProse.")
    with pytest.raises(Refused) as raised:
        edit(f"{FILED}\n{spec_for}\n\nProse.\n\n{CHECK}", was)
    assert raised.value.refusals[0].code is Code.SPEC_FOR_BY_OPERATION
