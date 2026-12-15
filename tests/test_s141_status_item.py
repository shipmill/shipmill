"""Spec 141 (#2852): `status --item` reads its walk, reason, holder and verdict from the gate's
listing, `gate --dry-run --walk --json` run in the checkout `queue` would choose (S-141-11); the
`merge:` row reads the verdict (S-141-12); and #2407's evidence reads the same in both (S-141-13)"""

import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill import moves
from shipmill.cli import _state_read, main
from shipmill.findings import Finding
from shipmill.model import Labels, Who
from shipmill.walk import End, GateVerdict, Hand, Listed, Verdicts
from tests.test_gate_walk import Source
from tests.test_s141_listing import AT, RETRY, SHA, listed, pull, walked
from tests.test_s141_queue import gate_job
from tests.test_status_item import Fake
from tests.test_status_item_merge import AGENTS, LAND_ACT, NOTIFY, SCOPE, at, checkout, reading
from tests.test_status_picture import REPO, host, repo_with_release

# #2407's evidence on pull request #9: answered, its label off, the hand ended ok at 09:12, and
# its verdict blocked by an open incident and a head behind origin/main
OPEN = Finding("PRS_OPEN", REPO, "#9", False, ((9, SHA),), None)
VERDICT = (
    f"#9 BLOCKED head={SHA}",
    "  refused: an open incident on production's latest deploy: #31",
    "  behind: origin/main moved 2 commits past the head",
)
HANDED = {"PRS_OPEN #9": Hand("s1", AT, ended=End.OK)}


def gate_listing(tmp_path: Path) -> tuple[dict[str, Any], Listed]:
    """`gate --dry-run --walk --json`'s listing of #2407's evidence, from the walk itself"""
    source = Source({3: [OPEN]}, pulls={9: pull()})
    found = listed(walked(tmp_path / "state", source, HANDED), {}, Verdicts({9: GateVerdict("BLOCKED", SHA, VERDICT)}))
    record: dict[str, Any] = json.loads(json.dumps(found.record()))
    return {"action": "QUIET", "reason": "dry run", **record}, found


class Listing:
    """The listing's runner: the argv it is given, and the gate's JSON it prints"""

    def __init__(self, printed: dict[str, Any] | None, code: int = 0, stderr: str = "") -> None:
        self.argv: list[list[str]] = []
        self.printed = printed
        self.code = code
        self.stderr = stderr

    def __call__(self, argv: list[str]) -> subprocess.CompletedProcess[str]:
        self.argv.append(argv)
        out = "" if self.printed is None else json.dumps(self.printed) + "\n"
        return subprocess.CompletedProcess(argv, self.code, out, self.stderr)


def item(root: Path, number: str, listing: Listing, *flags: str, home: Path | None = None) -> str:
    code = main(
        ["--repo", str(root), "status", "--item", number, *flags],
        state=Fake(),
        login=host,
        listing_run=listing,
        home=home,
    )
    assert code == 0
    return ""


def run(root: Path, capsys: pytest.CaptureFixture[str], number: str, listing: Listing, *flags: str, **kw: Any) -> str:
    item(root, number, listing, *flags, **kw)
    return capsys.readouterr().out


# -- S-141-11


def test_s141_11_text_prints_walk_after_the_first_line_and_a_pulls_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    printed, _ = gate_listing(tmp_path)
    lines = run(root, capsys, "9", Listing(printed)).splitlines()
    assert lines[0].startswith(f"{REPO}#9 (")
    assert lines[1] == (
        "  walk:    handed: handed to session s1 at 2026-10-27 09:12 UTC, ended ok; handed again after"
        " 2026-10-28 09:12 UTC, or when it changes (agent)"
    )
    assert lines[2:5] == [
        "  verdict: BLOCKED at aaaaaaa (pr_gate.py)",
        "           refused: an open incident on production's latest deploy: #31",
        "           behind: origin/main moved 2 commits past the head",
    ]


def test_s141_11_an_issue_prints_its_walk_and_no_verdict(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_with_release(tmp_path / "repo")
    issue = {"number": 4, "kind": "issue", "walk": "waiting", "reason": "TRIAGED: opportunity", "holder": "maintainer"}
    lines = run(root, capsys, "4", Listing({"checkout": str(root), "items": [issue]})).splitlines()
    assert lines[1] == "  walk:    waiting: TRIAGED: opportunity (maintainer)"
    assert not any(line.startswith("  verdict:") for line in lines)


def test_s141_11_json_carries_schema_2_and_the_listings_keys_without_via_or_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    printed, _ = gate_listing(tmp_path)
    found = json.loads(run(root, capsys, "9", Listing(printed), "--json"))
    record = next(i for i in printed["items"] if i["number"] == 9)
    keys = ("walk", "reason", "until", "session", "holder", "verdict", "verdict_error")
    assert next(iter(found)) == "schema" and found["schema"] == 2
    assert {k: found[k] for k in keys} == {k: record[k] for k in keys}
    assert found["checkout"] == printed["checkout"] and found["walk_error"] is None
    assert not {"via", "why"} & set(found)  # spec 149 brings clears back, the root's (S-149-5)


@pytest.mark.parametrize("job", [False, True])
def test_s141_11_the_listing_runs_in_the_checkout_queue_chooses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], job: bool
) -> None:
    root = repo_with_release(tmp_path / "repo")
    home = tmp_path / "home"
    gates = tmp_path / "gate-checkout"
    if job:
        gate_job(home, REPO, gates)
    listing = Listing({"checkout": str(gates if job else root), "items": []})
    found = json.loads(run(root, capsys, "4", listing, "--json", home=home))
    checkout = str(gates) if job else str(root)
    assert listing.argv == [["--repo", checkout, "gate", REPO, "--dry-run", "--walk", "--json"]]
    assert found["checkout"] == checkout  # the listing's own
    assert found["walk"] is None and found["walk_error"] == f"#4 is not in the gate's listing of {REPO}"


def test_s141_11_a_listing_that_fails_reads_unread_with_the_gates_last_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    stderr = "shipmill: the App check failed\nshipmill: no listing: the tick stopped at ERROR before its walk\n"
    out = run(root, capsys, "4", Listing(None, 2, stderr))
    why = "gate --dry-run --walk exited 2: no listing: the tick stopped at ERROR before its walk"
    assert out.splitlines()[1] == f"  walk:    unread: {why}"
    found = json.loads(run(root, capsys, "4", Listing(None, 2, stderr), "--json"))
    assert (found["walk"], found["walk_error"], found["holder"]) == (None, why, "maintainer")  # its record's holder


# -- S-141-12


def test_s141_12_a_verdict_without_a_question_reads_the_row_after_the_ask_row(tmp_path: Path) -> None:
    from shipmill.item_status import who_merges

    root = checkout(tmp_path / "repo", config=AGENTS + LAND_ACT)
    found = at(root)
    calm = (f"#97 READY head={SHA}", "  checks: green")
    said = who_merges(found, 97, False, Labels(), reading(root, SCOPE, NOTIFY), calm)
    assert (said.who, said.reads) == (Who.AGENT, "a gate session, through shipmill gh pr merge (land is act)")
    asking = (f"#97 NEEDS_DECISION head={SHA}", "  needs-decision: the scope zone asks")
    said = who_merges(found, 97, False, Labels(), reading(root, SCOPE, NOTIFY), asking)
    assert said.who is Who.MAINTAINER and said.reads.startswith("a gate session, once you answer its question (scope:")
    labelled = who_merges(found, 97, False, Labels.of(["needs-decision"]), reading(root, NOTIFY), calm)
    assert labelled.reads == "a gate session, once you answer its question (labelled needs-decision)"
    unread = who_merges(found, 97, False, Labels(), reading(root, SCOPE, NOTIFY), None)  # S-104-4 as it was
    assert unread.who is Who.MAINTAINER and "(scope:" in unread.reads


def test_s141_12_a_verdict_that_asks_without_a_zone_or_label_reads_the_ask_row(tmp_path: Path) -> None:
    from shipmill.item_status import who_merges

    root = checkout(tmp_path / "repo", config=AGENTS + LAND_ACT)
    asking = (f"#97 NEEDS_DECISION head={SHA}", "  needs-decision: a file outside the issue's allowed files")
    said = who_merges(at(root), 97, False, Labels(), reading(root, NOTIFY), asking)
    assert (said.who, said.reads) == (Who.MAINTAINER, "a gate session, once you answer its question (pr_gate.py asks)")


# -- S-141-13


def test_s141_13_2407s_evidence_reads_handed_on_the_agent_in_queue_and_status_item(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    printed, found = gate_listing(tmp_path)
    record = next(i for i in printed["items"] if i["number"] == 9)
    assert (record["walk"], record["holder"], record["until"]) == ("handed", "agent", (AT + RETRY).isoformat())
    text = found.lines("holder")  # queue's text
    agent, you = text.index("  agent takes it"), text.index("  waits on you: none")
    at9 = next(i for i, line in enumerate(text) if line.startswith("    #9 pull handed: "))
    assert at9 > agent and you < agent  # under agent takes it; waits on you lists nothing
    shown = "\n".join(text[at9 : at9 + 4])
    assert "an open incident on production's latest deploy: #31" in shown and "behind: origin/main moved" in shown
    root = repo_with_release(tmp_path / "repo")
    said = run(root, capsys, "9", Listing(printed))
    assert "  walk:    handed: " in said and "(agent)" in said.splitlines()[1]
    assert "an open incident on production's latest deploy: #31" in said and "behind: origin/main moved" in said
    item_json = json.loads(run(root, capsys, "9", Listing(printed), "--json"))
    assert (item_json["walk"], item_json["holder"], item_json["until"]) == ("handed", "agent", (AT + RETRY).isoformat())


def test_s141_12_a_pull_request_items_merge_line_reads_the_listings_verdict(tmp_path: Path) -> None:
    from shipmill.item_links import ItemRead, Reach
    from shipmill.item_status import Ref, explain
    from shipmill.status import Pull
    from tests.test_status_item import NONE

    root = checkout(tmp_path / "repo", config=AGENTS + LAND_ACT)
    found = at(root, pulls=[Pull(97, False, "CLEAN", "main")])
    reach = Reach(ItemRead(None, ()), None)

    def merge_line(verdicts: Mapping[int, Sequence[str]] | None) -> str:
        said = explain(found, Ref("97", 97, None), lambda _: NONE, None, reach, reading(root, SCOPE), verdicts)
        return next(line for line in said.text().splitlines() if line.startswith("  merge:"))

    assert merge_line(None).startswith("  merge:   a gate session, once you answer its question (scope:")  # S-104-4
    calm = {97: (f"#97 READY head={SHA}",)}
    assert merge_line(calm) == "  merge:   a gate session, through shipmill gh pr merge (land is act)"
    assert merge_line({98: calm[97]}).startswith("  merge:   a gate session, once you answer")  # #97's unread


def test_s141_12_the_listing_gives_each_read_verdict_by_number(tmp_path: Path) -> None:
    from shipmill.cli import _item_walk

    printed, _ = gate_listing(tmp_path)
    walk = _item_walk(tmp_path, REPO, 9, tmp_path / "home", Listing(printed))
    assert walk.verdicts == {9: VERDICT}


def test_s141_12_a_record_without_a_number_or_lines_gives_no_verdict(tmp_path: Path) -> None:
    from shipmill.cli import _item_walk

    nameless = {"kind": "pull", "verdict": {"verdict": "READY", "head": SHA, "lines": []}}
    lineless = {"number": 8, "kind": "pull", "verdict": {"verdict": "READY", "head": SHA, "lines": "#8 READY"}}
    printed = {"items": [nameless, lineless, {"number": 9, "kind": "pull", "verdict": {"lines": list(VERDICT)}}]}
    walk = _item_walk(tmp_path, REPO, 9, tmp_path / "home", Listing(printed))
    assert walk.verdicts == {9: VERDICT}


def test_s141_11_a_gate_job_the_listing_cant_run_in_reads_the_walk_unread(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from shipmill.launchd import label

    root = repo_with_release(tmp_path / "repo")
    home = tmp_path / "home"
    gate_job(home, "other/repo", tmp_path / "gate-checkout")
    plist = home / "Library" / "LaunchAgents" / f"{label('other/repo')}.plist"
    plist.rename(plist.with_name(f"{label(REPO)}.plist"))  # this repo's job, running another repo's gate
    listing = Listing({"items": []})
    lines = run(root, capsys, "4", listing, home=home).splitlines()
    assert lines[1] == f"  walk:    unread: the launchd job for {REPO} runs no gate of {REPO}"
    assert listing.argv == []  # nothing ran


def test_s141_11_a_pull_whose_verdict_is_unread_prints_the_verdicts_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    pull9 = {"number": 9, "kind": "pull", "walk": "hand", "reason": "would hand: tier 3 PRS_OPEN", "holder": "agent"}
    pull9 |= {"verdict": None, "verdict_error": "pr_gate.py exited 1: printed no verdict for #9"}
    lines = run(root, capsys, "9", Listing({"items": [pull9]})).splitlines()
    assert lines[1:3] == [
        "  walk:    hand: would hand: tier 3 PRS_OPEN (agent)",
        "  verdict: unread: pr_gate.py exited 1: printed no verdict for #9",
    ]


# -- #2898: a move's state line (S-108-13) reads status --item without the gate's listing


def test_s108_13_a_moves_state_read_runs_no_listing_and_prints_the_same_state_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#2898: the listing runs pr_gate.py on every open pull request, minutes on a busy repo,
    and the state line (the bucket and the first why:) reads none of it, so the move's read
    leaves it out and prints the line the full read prints"""
    root = repo_with_release(tmp_path / "repo")
    issue = {"number": 4, "kind": "issue", "walk": "waiting", "reason": "TRIAGED: opportunity", "holder": "maintainer"}
    full = Listing({"checkout": str(root), "items": [issue]})
    whole = run(root, capsys, "4", full)
    assert full.argv  # status --item by hand reads the listing (S-141-11)
    cmd, env = _state_read(root, 4, {"PATH": "/bin"})
    assert cmd[-5:] == ["--repo", str(root), "status", "--item", "4"]
    assert env["PATH"] == "/bin"
    light = Listing({"checkout": str(root), "items": [issue]})
    code = main(
        ["--repo", str(root), "status", "--item", "4"], state=Fake(), login=host, listing_run=light, environ=env
    )
    assert code == 0
    assert light.argv == []
    assert moves.state_line(capsys.readouterr().out) == moves.state_line(whole)
