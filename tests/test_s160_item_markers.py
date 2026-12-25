"""Spec 160 part 3c (#2960): what a body shipmill files says is written and read as the `item`
marker. Every writer opens its body with the pair, every reader of shipmill's own body reads the
pair alone, its prose lines counting for nothing (a person's body is read by its reading,
tests/test_s160_body_readers.py), `shipmill marker render item` prints a session's pair, and
`spec_for` is written by `shipmill spec open` alone"""

import datetime as dt
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from shipmill import config_marks, item_marks, marker_text, model, revert
from shipmill.agent_marker import marked
from shipmill.app_gh import BodyEdit, hold_edit_by_operation, hold_malformed_markers, hold_record_by_operation
from shipmill.commands import marker_render
from shipmill.domain.items import intake_answers, intake_rows, item_rules, item_text, triage_text
from shipmill.domain.items.origin import Origin
from shipmill.domain.items.pull_text import spec_refs
from shipmill.forge import item_facts
from shipmill.model import Association, Author, CommentRef, GoalRef, ItemRef, Marker, TextFacts
from shipmill.operations import Code, Refused
from shipmill.ops import spec_approval
from shipmill.pr_plan import _gate
from shipmill.state import intake

from . import items
from .moved_commands import pair_printed
from .test_specs import on_main, repo, spec, specs

REPO = "o/r"
RUN = "https://github.com/o/r/actions/runs/42"


def read(body: str) -> item_marks.Filed:
    found = item_marks.read(body, REPO)
    assert found is not None
    return found


# -- the writers ------------------------------------------------------------------------------


def test_s160_7_specs_split_opens_each_build_issue_with_its_builds_pair(tmp_path: Path) -> None:
    root = on_main(repo(tmp_path, **{"007-dry-run.md": spec("007", issues="")}))
    out = specs(root, "split", "7", "--repo", REPO)
    assert out.returncode == 0, out.stderr
    visible, line = marker_text.render(Marker.of(item_marks.KIND, REPO, builds="docs/specs/007-dry-run.md"))
    assert f"{visible}\n{line}\nBuilds part of spec S-007, `docs/specs/007-dry-run.md`" in out.stdout


def test_s160_7_revert_open_opens_its_body_with_the_repairs_pair() -> None:
    from shipmill.domain.items.origin import OriginLines, SessionId

    gone = revert.Reverted(5, "t", "", "a" * 40, 0)
    body = revert._body(
        [gone], RUN, "ci", "main", "b" * 40, ["src/x.py"], "G-1", OriginLines(SessionId(None), Origin.HAND)
    )
    assert read(marked(body)).repairs == RUN
    assert f"Repairs: {RUN}" in body and "Reverts #5" in body
    assert _gate().repairs_of(marked(body)) == [RUN]


def test_s160_7_permission_notice_opens_with_the_check_pair_above_its_marker() -> None:
    from . import test_permission_notice as notices

    _, writer = notices.run(notices.FakeReads({REPO: notices.NEEDING}, app=notices.USER_APP), REPO)
    [(_, written, _, _)] = writer.created
    body = marked(written)
    assert read(body).check
    assert config_marks.permission(body) == config_marks.PermissionMark("deployments", "read")


# -- the reader -------------------------------------------------------------------------------


def test_s160_7_an_item_reads_every_key_from_its_pair() -> None:
    body = items.body(
        "prose",
        builds="docs/specs/160-x.md",
        spec_for="#3",
        serves=("G-1", "G-2"),
        evidence=("#4", "a/b#5"),
        check=True,
        repairs=RUN,
    )
    assert read(body) == item_marks.Filed(
        "docs/specs/160-x.md",
        ItemRef(REPO, 3),
        (GoalRef.parse("G-1"), GoalRef.parse("G-2")),
        (ItemRef(REPO, 4), ItemRef("a/b", 5)),
        True,
        RUN,
    )


def test_spec_for_tells_a_plain_number_from_another_repos() -> None:
    assert item_marks.spec_for(items.spec_pull("#3")) == (None, 3)
    assert item_marks.spec_for(items.spec_pull("a/b#3")) == ("a/b", 3)
    assert item_marks.spec_for(items.checked("x")) is None


@pytest.mark.parametrize(
    "body",
    [
        marked(f"A comment quoting one:\n\n{items.pair(check=True)}"),  # a pair further down
        marked(f"Filed by shipmill.\n<!-- shipmill:item check=maybe -->\n{items.pair(check=True)}"),  # malformed first
        items.pair(check=True),  # a person's text: no agent marker
        marked(f"{items.pair(check=True)}".replace("item", "itemx", 1)),
    ],
    ids=["quoted", "malformed-first", "person", "other-visible"],
)
def test_a_quoted_malformed_or_persons_pair_makes_no_item(body: str) -> None:
    assert item_marks.read(body, REPO) is None


def test_the_cache_reads_the_item_from_the_body_marks() -> None:
    body = items.opportunity(("#4",), ("G-1",))
    marks, malformed = item_text.text_marks(
        body, Author("amy", Association.OWNER), dt.datetime(2026, 12, 1, tzinfo=dt.UTC), ("o", "r")
    )
    text = TextFacts(
        CommentRef(None),
        Author("amy", Association.OWNER),
        dt.datetime(2026, 12, 1, tzinfo=dt.UTC),
        None,
        True,
        marks,
        malformed,
    )
    assert item_marks.of_text(text) == read(body)


# -- shipmill's own prose counts for nothing, a person's stays its readers' until part 3e ----------


def goal_of(body: str) -> GoalRef | None:
    """The goal an issue with this body serves first, as its facts say it (S-160-18)"""
    text = item_facts.body_facts({"body": body, "createdAt": "2026-12-15T09:00:00Z"}, ("o", "r"))
    return item_marks.goal_of(model.ItemFacts(ItemRef(REPO, 9), model.Kind.ISSUE, body=text), None)


@pytest.mark.parametrize(
    "prose",
    [
        "## Check\n\nrun it",
        "Builds part of spec S-160, `docs/specs/160-x.md`: the criteria.",
        "Serves: G-1\n\n## Evidence\n\n- #4",
        "Spec for #3",
        f"Repairs: {RUN}",
    ],
)
def test_s160_7_shipmills_own_item_prose_counts_for_nothing(prose: str) -> None:
    body = marked(prose)
    node = {"number": 9, "title": "Check: it holds", "body": body, "labels": {"nodes": [{"name": "opportunity"}]}}
    assert not item_rules.has_check(node, None)
    assert triage_text.build_spec(node) is None
    assert goal_of(body) is None
    assert triage_text.evidence_refs(body, ItemRef(REPO, 9)) == ()
    assert triage_text.grouped_text(node, ("o", "r")) == []
    assert not item_rules.is_check(node) and not intake.is_check(node)
    assert intake_rows.evidence(body, "o", "r") == set() and intake_answers.served_goals(node, None) == []
    assert item_text.spec_for(body) is None
    assert spec_refs(body) == [] and spec_approval.spec_refs(body) == []
    assert _gate().repairs_of(body) == []


def test_s160_7_shipmills_own_pair_is_what_the_readers_read() -> None:
    node = {"number": 9, "title": "Check: it holds", "labels": {"nodes": [{"name": "opportunity"}]}}
    assert item_rules.has_check({"body": items.checked("run it")}, None)
    assert triage_text.build_spec({**node, "body": items.build("docs/specs/160-x.md")}) == "docs/specs/160-x.md"
    assert item_rules.is_check({**node, "body": items.checked("run it")})
    assert intake.is_check({**node, "body": items.checked("run it")})
    opportunity = items.opportunity(("#4", "#9", "a/b#5"), ("G-2",))
    assert goal_of(opportunity) == GoalRef.parse("G-2")
    assert triage_text.grouped_text({**node, "body": opportunity}, ("o", "r")) == [4]
    assert intake_rows.evidence(opportunity, "o", "r") == {4, 9} and intake_answers.served_goals(
        {"body": opportunity}, None
    ) == ["G-2"]
    assert item_text.spec_for(items.spec_pull("#3")) == (None, 3)
    assert spec_refs(items.spec_pull("#3")) == [(None, 3)] == spec_approval.spec_refs(items.spec_pull("#3"))
    assert _gate().repairs_of(items.repair(RUN)) == [RUN]


# -- marker render and shipmill gh -------------------------------------------------------------


def test_s160_3_marker_render_prints_an_item_pair_that_reads_back() -> None:
    keys = ["check=yes", "serves=G-1,G-2", "evidence=#4,a/b#5", f"repairs={RUN}"]
    printed = pair_printed("item", *keys, "-R", REPO).strip()
    assert printed == items.pair(check=True, serves=("G-1", "G-2"), evidence=("#4", "a/b#5"), repairs=RUN)
    assert read(marked(printed)).evidence == (ItemRef(REPO, 4), ItemRef("a/b", 5))


def test_s160_3_marker_render_refuses_spec_for_by_hand() -> None:
    with pytest.raises(Refused) as refused:
        marker_render.run(["item", "spec_for=#3", "-R", REPO])
    assert refused.value.refusals[0].code is Code.SPEC_FOR_BY_OPERATION
    assert "spec open" in (refused.value.refusals[0].fix or "")


def test_s160_3_shipmill_gh_refuses_a_spec_for_pair_by_hand_but_not_spec_opens_own() -> None:
    args = ["pr", "create", "--title", "t", "--body", f"{items.pair(spec_for='#3')}\nSpec for #3"]
    with pytest.raises(Refused) as refused:
        hold_record_by_operation(args, False)
    assert refused.value.refusals[0].code is Code.SPEC_FOR_BY_OPERATION
    hold_record_by_operation(args, True)  # spec open's own route
    hold_record_by_operation(["pr", "create", "--title", "t", "--body", items.pair(repairs=RUN)], False)


SPEC_PR = marked(f"{items.pair(spec_for='#5')}\n\nSpec for #5\n\nA spec.")


def edit_of(body: str, path: str = "issues/12") -> BodyEdit:
    return BodyEdit("gh api", REPO, path, body, (), (), (), True, True)


def test_s160_3_edited_args_reads_the_current_body_before_it_checks_the_pair() -> None:
    # the route `shipmill wait` and `shipmill link` take: `shipmill gh api -X PATCH .../issues/N -F body=@file`
    import json

    from shipmill.app_gh import edited_args

    def gh(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        return 0, json.dumps({"body": SPEC_PR, "pull_request": {}})

    kept = edit_of(f"{SPEC_PR}\n\nWaits on o/r#9.")
    edited_args(kept, REPO, Path("gh"), {}, gh, composed_record=False)
    changed = edit_of(marked(f"{items.pair(spec_for='#6')}\n\nSpec for #6"))
    with pytest.raises(Refused):
        edited_args(changed, REPO, Path("gh"), {}, gh, composed_record=False)
    edited_args(changed, REPO, Path("gh"), {}, gh, composed_record=True)  # spec open's own route


def test_s160_3_an_edit_that_keeps_spec_opens_pair_passes() -> None:
    # `shipmill wait` and `shipmill link` rewrite a spec pull request's body through `shipmill gh`
    hold_edit_by_operation(edit_of(f"{SPEC_PR}\n\nWaits on o/r#9."), SPEC_PR)


@pytest.mark.parametrize(
    ("current", "body"),
    [
        (marked("A spec, opened by hand."), SPEC_PR),  # adds the pair
        (SPEC_PR, marked(f"{items.pair(spec_for='#6')}\n\nSpec for #6")),  # names another issue
    ],
    ids=["adds", "changes"],
)
def test_s160_3_an_edit_that_adds_or_changes_a_spec_for_pair_is_refused(current: str, body: str) -> None:
    with pytest.raises(Refused) as refused:
        hold_edit_by_operation(edit_of(body), current)
    assert refused.value.refusals[0].code is Code.SPEC_FOR_BY_OPERATION


def test_s150_12_an_edit_that_writes_an_implement_verdict_into_a_comment_is_refused() -> None:
    from shipmill import verdicts

    implement = marked(f"{verdicts.pair(REPO, 'implement')}\n\nWill fix it.")
    with pytest.raises(Refused) as refused:
        hold_edit_by_operation(edit_of(implement, "issues/comments/9"), marked("A note."))
    assert refused.value.refusals[0].code is Code.VERDICT_BY_OPERATION
    hold_edit_by_operation(edit_of(f"{implement}\nEdited.", "issues/comments/9"), implement)  # keeps it
    hold_edit_by_operation(edit_of(verdicts.pair(REPO, "plan"), "issues/comments/9"), marked("A note."))


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ("Filed by shipmill; has a check.\n<!-- shipmill:item check=no -->", "key check"),
        ("Filed by shipmill.\n<!-- shipmill:item check=yes -->", "its visible line says"),
        ("Filed by shipmill; has a check.\n<!-- shipmill:item checks=yes -->", "has no keys checks"),
    ],
)
def test_s160_7_shipmill_gh_refuses_a_malformed_item_pair(body: str, why: str) -> None:
    with pytest.raises(Refused) as refused:
        hold_malformed_markers(["issue", "create", "--title", "t", "--body", body])
    assert refused.value.refusals[0].code is Code.MARKER_MALFORMED
    assert why in refused.value.refusals[0].message
