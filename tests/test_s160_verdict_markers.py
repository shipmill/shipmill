"""Spec 160 part 3c (#2960): the triage verdict is written and read as the `verdict` marker. Every
writer opens a verdict with its pair, every reader reads the pair alone, `shipmill marker render`
prints a session's pair, and `shipmill gh` refuses a text holding a malformed pair"""

import pytest

from shipmill import asking, cli, marker_text, spec_open
from shipmill import verdicts as verdict_marks
from shipmill.agent_marker import marked
from shipmill.app_gh import hold_malformed_markers, hold_record_by_operation
from shipmill.model import GoalRef, ItemRef, Marker
from shipmill.operations import Code, Refused
from shipmill.pr_plan import _gate
from shipmill.state import triage

from . import verdicts

REPO = "o/r"


def read(body: str) -> verdict_marks.Verdict:
    found = verdict_marks.read(body, REPO)
    assert found is not None
    return found


def issue(*bodies: str, association: str = "OWNER", labels: tuple[str, ...] = ()) -> dict[str, object]:
    comments = [
        {
            "body": body,
            "author": {"login": "amy"},
            "authorAssociation": association,
            "createdAt": "2026-12-01T10:00:00Z",
        }
        for body in bodies
    ]
    named = {"nodes": [{"name": name} for name in labels], "pageInfo": {"hasNextPage": False}}
    return {"number": 7, "comments": {"nodes": comments}, "labels": named}


# -- the writers ---------------------------------------------------------------------------------


def test_s160_7_each_verdict_command_opens_its_comment_with_the_verdict_pair() -> None:
    request = asking.VerdictRequest(7, asking.Verdict.IMPLEMENT, "The plan:\n\n- a", ("src/a.py",), serves=("G-2",))
    implement = asking.verdict_body(request, REPO)
    assert implement.splitlines()[:2] == verdicts.pair("implement", serves=("G-2",)).splitlines()
    assert read(marked(implement)).serves == (GoalRef.parse("G-2"),)
    spec = spec_open.Spec("A thing", "draft", ("G-1",))
    feature = spec_open.verdict(spec, spec_open.SpecPath.parse("docs/specs/042-a-thing.md"), REPO, 40)
    assert (read(marked(feature)).word, read(marked(feature)).serves) == ("feature", (GoalRef.parse("G-1"),))
    assert read(verdicts.duplicate(3)).word == "duplicate"


def test_s160_7_the_implement_verdict_keeps_its_allowed_files_under_the_pair() -> None:
    """The allowance (spec 085) still reads the `Triage: **implement**` line past the leading pair"""
    body = verdicts.implement(files=("src/a.py",))
    gate = _gate()
    assert gate.allowing_line(body).startswith(gate.ALLOWING)
    assert gate.files_lines(body)[0] == ("src/a.py",)


# -- the reader ----------------------------------------------------------------------------------


def test_s160_7_a_verdict_reads_every_key_from_its_pair() -> None:
    body = verdicts.verdict(
        "won't fix", serves=("G-1",), hits="N-2", grouped=("#12",), revisit=("docs/product.md",), kept="a team asks"
    )
    found = read(body)
    assert (found.word, found.hits, found.kept) == ("won't fix", "N-2", "a team asks")
    assert (found.grouped, found.revisit) == ((ItemRef("o/r", 12),), ("docs/product.md",))
    assert found.facts().word == "won't fix" and not found.facts().implement


def test_s160_7_the_legacy_wording_counts_for_nothing() -> None:
    legacy = marked("Triage: **implement**. Serves: G-1.\n\nKept open until: never\n\nRevisit on: `src/a.py`")
    assert verdict_marks.read(legacy, REPO) is None
    assert triage.comment_mark(legacy, "Triage:") is None
    assert triage.triage_verdict(issue(legacy), "Triage:") is None
    assert not triage.goal_plan(issue(marked("Triage: **plan**. Serves: G-1.")), "Triage:", None)


def test_a_person_typed_verdict_pair_counts_for_nothing() -> None:
    """D9: a verdict a person types by hand is prose with no reading key, so it counts for nothing"""
    typed = f"{verdicts.pair('implement')}\nTriage: **implement**."
    assert verdict_marks.read(typed, REPO) is None
    assert triage.triage_verdict(issue(typed), "Triage:") is None


def test_a_quoted_or_malformed_pair_makes_no_verdict() -> None:
    quoted = marked(f"Looking back at the old verdict:\n\n{verdicts.pair('feature')}")
    assert verdict_marks.read(quoted, REPO) is None
    wrong = verdicts.pair("feature").replace("Triage verdict: feature.", "Triage verdict: implement.")
    assert verdict_marks.read(marked(f"{wrong}\n{verdicts.pair('implement')}"), REPO) is None


def test_the_triage_read_takes_the_newest_verdicts_word_from_its_pair() -> None:
    found = issue(verdicts.verdict("implement"), verdicts.verdict("needs a decision"))
    assert triage.triage_verdict(found, "Triage:") == "needs a decision"
    kept = issue(verdicts.kept_open("a team asks"), labels=("opportunity",))
    assert triage.kept_open_until(kept, "Triage:", None) == "a team asks"
    legacy = issue(marked("Triage: **opportunity**.\n\nKept open until: a team asks"), labels=("opportunity",))
    assert triage.kept_open_until(legacy, "Triage:", None) is None
    assert triage.handed_to_intake(issue(verdicts.verdict("opportunity")), "Triage:", None)


# -- shipmill marker render ----------------------------------------------------------------------


def test_s160_3_marker_render_prints_a_pair_that_reads_back(capsys: pytest.CaptureFixture[str]) -> None:
    keys = ["word=postponed", "revisit=docs/product.md,src/a b/**", "kept=a team asks", "grouped=#12"]
    assert cli.main(["marker", "render", "verdict", *keys, "-R", REPO]) == 0
    printed = capsys.readouterr().out
    visible, line = printed.splitlines()
    assert (visible, line) == marker_text.render(
        Marker.of(
            "verdict",
            REPO,
            word="postponed",
            revisit=["docs/product.md", "src/a b/**"],
            kept="a team asks",
            grouped=["#12"],
        )
    )
    found = read(marked(printed))
    assert (found.word, found.revisit, found.kept) == ("postponed", ("docs/product.md", "src/a b/**"), "a team asks")


@pytest.mark.parametrize(
    ("argv", "why"),
    [
        (["frob", "x=1"], "no marker kind"),
        (["status"], "never by a session"),
        (["verdict", "serves=G-1"], "misses its required keys word"),
        (["verdict", "word=nope"], "key word is one of"),
        (["verdict", "word=feature", "bogus=1"], "bogus is no key of verdict"),
        (["verdict", "word=feature", "word=clarify"], "key word is given twice"),
        (["verdict", "word"], "is no key=value"),
    ],
)
def test_s160_3_marker_render_refuses_what_the_registry_refuses(argv: list[str], why: str) -> None:
    with pytest.raises(Refused) as refused:
        cli.main(["marker", "render", *argv, "-R", REPO])
    assert refused.value.refusals[0].code is Code.BAD_ARGUMENTS
    assert why in refused.value.refusals[0].message


def test_s150_12_marker_render_refuses_an_implement_verdict() -> None:
    # an implement verdict carries its allowed files (D-177), so only its command writes it
    with pytest.raises(Refused) as refused:
        cli.main(["marker", "render", "verdict", "word=implement", "serves=G-1", "-R", REPO])
    assert refused.value.refusals[0].code is Code.VERDICT_BY_OPERATION
    assert "triage verdict <n> implement" in (refused.value.refusals[0].fix or "")


@pytest.mark.parametrize(
    "body",
    [
        f"{verdict_marks.pair(REPO, 'implement', serves=['G-1'])}\n\nWill fix this in the parser.",
        verdict_marks.pair(REPO, "implement"),
    ],
    ids=["pair-and-prose", "pair-alone"],
)
def test_s150_12_shipmill_gh_refuses_an_implement_verdict_pair_by_hand(body: str) -> None:
    from shipmill.app_gh import hold_record_by_operation

    with pytest.raises(Refused) as refused:
        hold_record_by_operation(comment(body), False)
    assert refused.value.refusals[0].code is Code.VERDICT_BY_OPERATION
    hold_record_by_operation(comment(body), True)  # the operation's own route passes


def test_s150_12_a_plan_verdict_pair_by_hand_passes() -> None:
    from shipmill.app_gh import hold_record_by_operation

    hold_record_by_operation(comment(verdict_marks.pair(REPO, "plan", serves=["G-1"])), False)


# -- shipmill gh's write check -------------------------------------------------------------------


def comment(body: str) -> list[str]:
    return ["issue", "comment", "7", "--body", body]


@pytest.mark.parametrize(
    "body",
    [
        verdicts.verdict("implement", serves=("G-1",)),
        marked("A plain comment."),
        "<!-- shipmill:status -->\nWorking on it.",  # a legacy kind whose writer has not moved yet
        "<!-- shipmill:agent via=gh -->",
        "<!-- shipmill-someday: some-id 1.2.3 -->",  # a `shipmill-` spelling of no registered kind
        "<!-- shipmill:newer-kind x=1 -->",  # a kind this registry doesn't know
        "As spec 160 shows, `<!-- shipmill:verdict word=x -->` is a marker line.",
    ],
)
def test_s160_7_shipmill_gh_passes_well_formed_pairs_and_unmoved_markers(body: str) -> None:
    hold_malformed_markers(comment(body))


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ("<!-- shipmill:verdict word=implement -->", "no visible line above the marker"),
        ("Triage verdict: feature.\n<!-- shipmill:verdict word=implement -->", "its visible line says"),
        ("Triage verdict: nope.\n<!-- shipmill:verdict word=nope -->", "key word is one of"),
        ("Triage verdict: implement.\n<!-- shipmill:verdict word=implement serve=G-1 -->", "has no keys serve"),
        ("Triage verdict: implement.\n<!-- shipmill:verdict implement -->", "positional token"),
        ("Asks.\n<!-- shipmill:needs-decision zone=fix -->", "misses its required keys to"),
    ],
)
def test_s160_7_shipmill_gh_refuses_a_malformed_pair_with_its_line_and_why(body: str, why: str) -> None:
    with pytest.raises(Refused) as refused:
        hold_malformed_markers(comment(body))
    found = refused.value.refusals[0]
    assert found.code is Code.MARKER_MALFORMED
    assert why in found.message and "line " in found.message


@pytest.mark.parametrize("prose", ["Will fix it.", "Triage: **feature**. Not really."])
def test_s150_12_an_implement_pair_by_hand_is_refused_as_any_implement_verdict(prose: str) -> None:
    """The readers read an implement verdict from its pair (spec 160), so a pair a session renders
    by hand would read NEEDS_PR without `shipmill triage verdict`'s allowed files (S-150-12)"""
    body = f"{verdicts.pair('implement', serves=('G-1',))}\n{prose}"
    with pytest.raises(Refused) as refused:
        hold_record_by_operation(comment(body), False)
    assert refused.value.refusals[0].code is Code.VERDICT_BY_OPERATION
    hold_record_by_operation(comment(f"{verdicts.pair('feature')}\nTriage: **feature**."), False)
    hold_record_by_operation(
        comment(asking.verdict_body(asking.VerdictRequest(7, asking.Verdict.IMPLEMENT, "p"), REPO)), True
    )


def test_s160_7_shipmill_gh_checks_a_created_issue_body_too() -> None:
    body = "Triage verdict: feature.\n<!-- shipmill:verdict word=implement -->"
    with pytest.raises(Refused):
        hold_malformed_markers(["issue", "create", "--title", "t", "--body", body])
