"""Spec 041, amended by #1645: one `shipmill link` command for holds between issues and pull
requests, a pull request's Depends on line, and the gate, queue, status, chains, and triage
reading the same links"""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.commands.status import Row, parked
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import walk_order
from shipmill.domain.items import triage_rows
from shipmill.domain.reference import ItemRef
from shipmill.forge.change_check import CONNECTIONS

from . import chains_out, questions, threads, triage_rules, verdicts
from .test_chain_integrity import triaged
from .test_chains_show import no_permission
from .test_s153_chains_model import Forge
from .test_status_comment_readers import BOT, HOLDS, by_bot, day, issue, said
from .test_status_comment_readers import ts as ts  # noqa: F401  (the fixture)
from .test_status_comment_readers import ws as ws  # noqa: F401  (the fixture)
from .test_status_picture import REPO
from .test_triage_state import backward, first_page

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

ROOT = Path(__file__).resolve().parents[1]


# -- S-041-20: chains.py show reads a pull request's lines ----------------------------------------


def test_s041_20_show_reads_an_open_pull_requests_depends_on_lines_as_holds(
    capsys: pytest.CaptureFixture[str],
) -> None:
    forge = Forge(chains_out)
    forge.issue("o/r#3", depends=["o/r#115"])  # held on the pull request by the App's waits-on comment
    # S-160-23: a pull request's newest waits-on pair, never a Depends on line
    forge.pull("o/r#115", author=("amy", "OWNER"), body="Builds it.\n\nDepends on o/r#9", waits=("x/y#116",))
    forge.issue("x/y#116")
    login = ["--bot-login", "shipmill-app"]
    forge.writer = ("shipmill-app", "User", "MEMBER")
    chains_out.main(["show", "o/r#3", "--json", *login], run=forge, contents=lambda repo: None)
    rows = {r["ref"]: r for r in json.loads(capsys.readouterr().out)["rows"]}
    pull = rows["o/r#115"]
    assert pull["state"] == "OPEN"
    assert pull["holds"] == ["x/y#116"] and pull["waits_on"] == ["x/y#116"]
    assert pull["waiting_for"] == "items"
    assert "x/y#116" in rows  # the walk follows its lines

    # with --trusted-only, an untrusted author's lines hold nothing
    forge.pull("o/r#115", author=("mallory", "NONE"), waits=("x/y#116",))
    chains_out.main(
        ["show", "o/r#3", "--json", "--trusted-only", *login],
        run=forge,
        contents=lambda repo: None,
        standing=no_one,
        execute=no_permission,
    )
    rows = {r["ref"]: r for r in json.loads(capsys.readouterr().out)["rows"]}
    assert rows["o/r#115"]["holds"] == [] and rows["o/r#115"]["waits_on"] == []
    assert "x/y#116" not in rows


def no_one(repo: str, user: str) -> bool:
    return False


# -- S-041-21: the gate never hands a pull request that waits to land -----------------------------


def pr(number: int, depends: tuple[str, ...] = (), draft: bool = False, author: str = "amy") -> dict[str, Any]:
    """An open pull request as --known holds it: gh pr list's fields and what it depends on
    (S-160-23), each owner/repo#N"""
    return {
        "number": number,
        "isDraft": draft,
        "isCrossRepository": False,
        "labels": [],
        "headRefOid": "a" * 40,
        "assignees": [],
        "author": {"login": author},
        "depends": list(depends),
    }


def no_comments(number: int) -> list[Any]:
    return []


def test_s041_21_a_pull_request_whose_line_names_an_open_item_is_parked_not_handed(ws: ModuleType) -> None:
    asked: list[set[Any]] = []

    def states(refs: set[Any]) -> dict[Any, str]:
        asked.append(set(refs))
        return {("x", "y", 116): "OPEN", ("o", "r", 9): "MERGED"}

    prs = [pr(115, ("x/y#116", "o/r#9", "o/r#7", "X/Y#116")), pr(120, ("o/r#9",)), pr(121)]
    rows = {r.state: r.detail for r in ws.intake("o/r", 0, "", prs, no_comments, BOT, hold_states=states)}
    assert rows["PRS_OPEN"] == "#120 #121"  # every item #120 names closed
    assert rows["PRS_PARKED"] == "WAITS_ON #115 (o/r#7 x/y#116)"  # #7's state unread: it holds
    assert asked == [{("x", "y", 116), ("o", "r", 9), ("o", "r", 7)}]  # one read for every pull request


def test_s041_21_after_with_person_and_to_merge_and_an_agents_draft_is_held(ws: ModuleType) -> None:
    def states(refs: set[Any]) -> dict[Any, str]:
        return dict.fromkeys(refs, "OPEN")

    prs = [pr(115, ("o/r#116",)), pr(130, ("o/r#116",), draft=True, author="app/shipmill-o")]
    rows = {r.state: r.detail for r in ws.intake("o/r", 0, "", prs, no_comments, BOT, hold_states=states)}
    assert "PRS_OPEN" not in rows and "AGENT_DRAFT" not in rows
    assert rows["AGENT_DRAFT_HELD"] == "#130 (o/r#116)"
    assert rows["PRS_PARKED"] == "WAITS_ON #115 (o/r#116)"
    found = parked([Row("PRS_PARKED", REPO, "WITH_PERSON #4 (@a); TO_MERGE #12; WAITS_ON #115 (o/r#116)", False)])
    assert found.people == [(4, "@a")] and found.merge == [12] and found.waits == [(115, ("o/r#116",))]
    for bad in ("WAITS_ON #115", "WAITS_ON #115 (o/r#116); TO_MERGE #12", "WAITS_ON #1 (x)"):
        with pytest.raises(ShipmillError, match="unreadable"):
            parked([Row("PRS_PARKED", REPO, bad, False)])


def test_s041_21_the_gates_change_check_reads_each_pull_requests_body() -> None:
    from shipmill.forge import item_facts

    from . import watch_out as watch

    # S-160-23: what binds its body's reading, and its comments, from which it passes depends
    assert item_facts.PULL_DEPENDS in CONNECTIONS["pulls"][1]
    assert "body" not in watch.PR_FIELDS.split(",") and "depends" in watch.KNOWN_PR_FIELDS


# -- S-041-23: HOLD_UNLINKED ---------------------------------------------------------------------


def waits(ref: str) -> str:
    """`shipmill wait`'s hold on an item of o/r, its waits-on pair naming ref, unsigned: by_bot
    signs it"""
    return threads.waits_on(ref, "it lands first", repo="o/r", signed=False)


HOLD = waits("o/r#12")
IMPLEMENT = verdicts.verdict("implement")


def unlinked(
    item: dict[str, Any], states: dict[Any, str], issues: Any = None, home: str | None = None
) -> tuple[str, str]:
    """As triage_state.py's main reads an open issue, the holds GitHub gave as issues passed on"""
    known = frozenset(states) if issues is None else issues
    found: tuple[str, str] = triage_rules.classify_open(
        item, "Triage:", "postponed", states, None, ("o", "r"), BOT, issues=known, home=home
    )
    return found


def test_s041_23_an_agents_hold_comment_with_no_link_reads_blocked() -> None:
    """S-169-18 (D-149): the comment is itself the record of its hold, so none asks for a link"""
    held = issue(by_bot(verdicts.verdict("implement"), day(1)), by_bot(waits("o/r#13"), day(2)))
    assert unlinked(held, HOLDS) == ("BLOCKED", "o/r#13:open")
    assert "HOLD_UNLINKED" in triage_rows.ACTION

    # beside a depends reading, a native relation or a Depends on line it reads the same
    line = issue(by_bot(IMPLEMENT, day(1)), by_bot(HOLD, day(2)), body="Depends on #12")
    assert unlinked(line, HOLDS)[0] == "BLOCKED"
    read = threads.read_body(line, BOT, repo="o/r", depends=(ItemRef("o/r", 12),))
    assert unlinked(read, HOLDS)[0] == "BLOCKED"
    node = {"number": 12, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/r"}}
    assert (
        unlinked(issue(by_bot(IMPLEMENT, day(1)), by_bot(HOLD, day(2)), blockedBy={"nodes": [node]}), HOLDS)[0]
        == "BLOCKED"
    )

    # a pull request takes no link from an issue (S-017-9): a hold on one stays its comment
    assert unlinked(issue(by_bot(IMPLEMENT, day(1)), by_bot(HOLD, day(2))), HOLDS, issues=frozenset())[0] == "BLOCKED"

    # a person's hold sentence is prose, which holds nothing until a reading records it
    # (S-160-23); a closed hold holds nothing
    person = issue(
        by_bot(verdicts.verdict("implement"), day(2)), said("On hold: waits on #12.", day(3), "amy", "OWNER")
    )
    assert unlinked(person, HOLDS)[0] == "NEEDS_PR"
    assert (
        unlinked(issue(by_bot(IMPLEMENT, day(1)), by_bot(HOLD, day(2))), {("o", "r", 12): "CLOSED"})[0]
        != "HOLD_UNLINKED"
    )

    # only the agent's newest word counts: a later comment, such as the one after an unlink or a
    # cycle's answer, takes the hold up, and a question's options name no hold
    later = by_bot("Unlinked: #12 holds nothing now.", day(3))
    assert unlinked(issue(by_bot(IMPLEMENT, day(1)), by_bot(HOLD, day(2)), later), HOLDS)[0] == "BLOCKED"
    asked = questions.question("which link?", ("o/r#7 waits on #12", "#12 waits on o/r#7"), to="amy")
    question = by_bot(asked, day(3))
    assert unlinked(issue(by_bot(verdicts.verdict("implement"), day(2)), question), HOLDS)[0] != "HOLD_UNLINKED"

    # in a component, another repo's item takes no link there (S-038-11): its hold stays a comment
    other = {("x", "home", 12): "OPEN"}
    elsewhere = issue(by_bot(verdicts.verdict("implement"), day(1)), by_bot(waits("x/home#12"), day(2)))
    assert unlinked(elsewhere, other, home="x/home")[0] == "BLOCKED"
    assert unlinked(elsewhere, other)[0] == "BLOCKED"

    # a malformed line is prose since spec 160 (#2960): no MALFORMED_DEPENDS comes first
    malformed = issue(by_bot(IMPLEMENT, day(1)), by_bot(HOLD, day(2)), body="Depends on the thing and #13")
    assert unlinked(malformed, HOLDS)[0] == "BLOCKED"


ASKED = questions.question("which flag?", ("--x", "--y"), to="amy")
NOTED = questions.relay(
    1,
    by="amy",
    note="another repository's pull request carries one strict Depends on o/r#12 (open).",
    asked_body=ASKED,
)


def test_1976_a_relay_is_no_agents_hold_and_its_note_holds_nothing() -> None:
    # #1976: a relay is the maintainer's answer (D-93), not the agent's word: its Note naming an
    # open item asks for no link, and the answer is taken up as before
    relayed = issue(by_bot(verdicts.verdict("implement"), day(2)), by_bot(ASKED, day(3)), by_bot(NOTED, day(4)))
    assert unlinked(relayed, HOLDS) == ("DECIDED", "answered by @amy, relayed")

    # the agent's own hold before the relay is still its newest word: it still holds
    held = issue(by_bot(IMPLEMENT, day(1)), by_bot(HOLD, day(2)), by_bot(ASKED, day(3)), by_bot(NOTED, day(4)))
    assert unlinked(held, HOLDS)[0] == "BLOCKED"

    # spec 160: a relay is its marker alone, so its own answer's prose holds nothing; a hold comes
    # from a reading's holds= (section 3), never from a relay's words
    waits = questions.relay(own="on hold, waits on #12", by="amy", asked_body=ASKED)
    answer = issue(by_bot(verdicts.verdict("implement"), day(2)), by_bot(ASKED, day(3)), by_bot(waits, day(4)))
    assert unlinked(answer, HOLDS) == ("DECIDED", "answered by @amy, relayed")


STATES_GH = """#!{python}
import json, os, sys
query = next(a[len("query="):] for a in sys.argv[1:] if a.startswith("query="))
fake = json.loads(open(os.environ["FAKE_GH_DATA"]).read())
if "r0: repository" in query:  # the holds' states: #12 an issue, #20 a pull request
    kinds = {{"12": "Issue", "20": "PullRequest"}}
    found = {{}}
    for i, number in enumerate(sorted(kinds)):
        found["r" + str(i)] = {{"issueOrPullRequest": {{"__typename": kinds[number], "state": "OPEN"}}}}
    print(json.dumps({{"data": found}}))
else:
    print(json.dumps({{"data": {{"repository": fake["comments" if "issue(number" in query else "first"]}}}}))
"""


def test_s041_23_the_script_reads_a_hold_comment_on_an_issue_and_on_a_pull_request_as_blocked(tmp_path: Path) -> None:
    item = triaged("Build the reader.")
    verdict = item["comments"]["nodes"][0]  # D-62: by the App this run's --bot-login names
    item["comments"]["nodes"][0] = by_bot(verdict["body"], verdict["createdAt"])
    item["comments"]["nodes"].append(by_bot(waits("o/r#20"), "2026-09-03T10:00:00Z"))
    item["comments"]["nodes"].append(by_bot(waits("o/r#12"), "2026-09-03T10:01:00Z"))
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    (fakes / "gh").write_text(STATES_GH.format(python=sys.executable), encoding="utf-8")
    (fakes / "gh").chmod(0o700)
    data = tmp_path / "gh.json"
    data.write_text(json.dumps({"first": first_page([item]), "comments": {"issue": {"comments": backward([])}}}))
    env = {
        "XDG_STATE_HOME": str(tmp_path / "host-state"),
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "FAKE_GH_DATA": str(data),
    }
    script = ROOT / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
    cmd = [sys.executable, str(script), "o/r", "--json", "--bot-login", BOT]
    # a checkout without docs/product.md: spec 111's reads stay off
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env, cwd=tmp_path)
    assert proc.returncode == 0, proc.stdout
    assert [(r["state"], r["note"]) for r in json.loads(proc.stdout)["rows"]] == [
        ("BLOCKED", "o/r#12:open o/r#20:open")
    ]


def test_s041_23_the_watch_status_and_gate_count_it_as_a_triage_action(ws: ModuleType) -> None:
    from shipmill.domain.items import triage_states

    assert "HOLD_UNLINKED" in ws.TRIAGE_ACTION
    assert triage_states.issue_bucket("HOLD_UNLINKED") == "to triage"
    assert any("HOLD_UNLINKED" in str(states) for states in walk_order.KINDS.values())


# -- S-041-24: the docs ---------------------------------------------------------------------------


def test_s041_24_the_skills_record_a_hold_with_shipmill_link() -> None:
    def doc(*parts: str) -> str:
        return ROOT.joinpath("skills", *parts).read_text(encoding="utf-8")

    assert "`shipmill link #N --blocked-by #R`" in doc("github-issue-resolve", "SKILL.md")
    triage = doc("github-issue-triage", "references", "chains.md")
    triage += doc("github-issue-triage", "references", "flags.md")
    assert "`shipmill link <owner/repo#N> --blocked-by <owner/repo#M>`" in triage and "shipmill unlink" in triage
    assert "**HOLD_UNLINKED:**" in triage
    rubric = doc("github-issue-triage", "references", "triage-rubric.md")
    assert "A hold is recorded only as a link" in rubric and "| HOLD_UNLINKED |" in rubric
    assert "shipmill wait <pr> --on <owner/repo#N>" in doc("github-pr-triage", "SKILL.md")  # S-147-12
    assert "WAITS_ON #N (owner/repo#M)" in doc("github-ship-watch", "SKILL.md")
