"""Spec 104 (#1987): `status --item --json` carries what the text form shows, its warnings, its
open closing pull requests with who may merge each, each waiter's title, and why the product's
search stopped, keeping every key it gave before; and the whole of #1541's
Check on its fixture, with the fixture's repo names"""

import json
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.item_links import ProductSearch, Reach, parse_item_read
from shipmill.item_status import Ref, explain
from shipmill.model import ItemRef
from shipmill.status import Issue
from tests.test_decide_cli import FakePulls
from tests.test_status_item import AUTHORED, NONE, Fake, handoff, pull_ref
from tests.test_status_item_merge import AGENTS, LAND_ACT, PROTECTED, REVIEW, SQUASH, at, checkout, reading
from tests.test_status_item_pr import run, with_base
from tests.test_status_item_product import BOT, Searched, issue
from tests.test_status_picture import REPO, host, repo_with_release

from . import threads

# every key `status --item --json` gave before spec 104's JSON (specs 088, 094, 117), with spec
# 131's zone in place of spec 117's labels
KEPT = {
    "schema",
    "repo",
    "number",
    "kind",
    "url",
    "bucket",
    "conditions",
    "step",
    "blocks",
    "blocks_error",
    "closes",
    "holder",
    "accept",
    "step_kind",
    "waits_on",
    "parent",
    "answer_by",
    "zone",
}
ADDED = {"warnings", "pulls", "blocks_unread", "start"}  # start: S-130-15
# S-141-11: the gate's listing's keys; via, why and clears leave
WALKED = {"walk", "reason", "until", "session", "verdict", "verdict_error", "checkout", "walk_error"}


def json_of(root: Path, capsys: pytest.CaptureFixture[str], fake: Fake, number: str) -> dict[str, object]:
    with_base(root)  # decide classify --pr's read (S-104-4), at an origin/HEAD with no [agents]
    code = main(["--repo", str(root), "status", "--item", number, "--json"], state=fake, login=host, pulls=FakePulls())
    out = capsys.readouterr().out
    assert code == 0 and out.count("\n") == 1
    found = json.loads(out)
    assert isinstance(found, dict)
    return found


SHOWN = "Merge #97 once acme/rest#263 is deployed"


def test_s104_10_json_keeps_every_key_and_adds_warnings_pulls_titles_and_blocks_unread(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    pull = pull_ref(97, closes=((REPO, 4, "OPEN"),), contexts=(run("test"), run("lint", "QUEUED", None)))
    item: dict[str, object] = {
        "__typename": "Issue",
        "comments": {"nodes": [handoff(threads.handoff(threads.quote(SHOWN), step=SHOWN, waits=("acme/rest#263",)))]},
        "closedByPullRequestsReferences": {"nodes": [pull | {"title": "Add the ledger migration"}]},
    }
    chain: list[dict[str, object]] = [
        {"ref": f"{REPO}#4", "state": "READY", "holds": []},
        {"ref": "acme/rest#262", "state": "BLOCKED", "holds": [f"{REPO}#4"], "title": "Ship the reader"},
        {"ref": "acme/rest#263", "state": "BLOCKED", "holds": ["acme/rest#262"]},  # no title read
    ]
    found = json_of(root, capsys, Fake(item, chain), "4")
    assert set(found) == KEPT | ADDED | WALKED
    assert found["schema"] == 2  # S-141-11
    assert found["warnings"] == [
        {"source": "step", "ref": "acme/rest#263", "path": ["acme/rest#263", "acme/rest#262", f"{REPO}#4"]}
    ]
    assert found["pulls"] == [
        {
            "pull": f"{REPO}#97",
            "title": "Add the ledger migration",
            "checks": {"state": "pending", "failing": [], "pending": ["lint"]},
            "merge_state": "CLEAN",
            "merger": {
                "who": "maintainer",
                "reads": f"the maintainer (@octocat) (no gate): gh pr merge 97 -R {REPO} --squash",
                "zones": [],
                "command": f"gh pr merge 97 -R {REPO} --squash",
            },
            "merger_error": None,
        }
    ]
    assert found["blocks"] == [
        {"ref": "acme/rest#262", "bucket": "parked", "waits_on": [f"{REPO}#4"], "title": "Ship the reader"},
        {"ref": "acme/rest#263", "bucket": "parked", "waits_on": ["acme/rest#262"], "title": None},
    ]
    assert found["blocks_unread"] is None
    assert found["closes"] == [{"pull": f"{REPO}#97", "issues": [f"{REPO}#4"]}]  # spec 088's keys as before


def test_s104_10_a_pull_request_item_has_one_entry_for_itself(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    item = {
        "__typename": "PullRequest",
        "title": "Fix the \x1b[2Jreader",
        "comments": {"nodes": []},
        "closingIssuesReferences": pull_ref(9, closes=((REPO, 4, "OPEN"),))["closingIssuesReferences"],
    }
    found = json_of(root, capsys, Fake(item), "9")
    assert set(found) == KEPT | ADDED | WALKED
    assert found["pulls"] == [
        {
            "pull": f"{REPO}#9",
            "title": "Fix the [2Jreader",  # an author's escapes never print
            "checks": {"state": "failing", "failing": ["check"], "pending": []},  # from the read its conditions use
            "merge_state": "UNSTABLE",
            "merger": {
                "who": "maintainer",
                "reads": f"the maintainer (@octocat) (no gate): gh pr merge 9 -R {REPO} --squash",
                "zones": [],
                "command": f"gh pr merge 9 -R {REPO} --squash",
            },
            "merger_error": None,
        }
    ]
    assert found["warnings"] == [] and found["blocks_unread"] is None


def item_read(number: int, comments: list[dict[str, object]], *pulls: dict[str, object]) -> Reach:
    node = {
        "__typename": "Issue",
        "comments": {"nodes": comments},
        "closedByPullRequestsReferences": {"nodes": list(pulls)},
        **AUTHORED,
    }
    raw = json.dumps({"data": {"repository": {"issueOrPullRequest": node}}})
    return Reach(parse_item_read(raw, ItemRef(REPO, number), None), {})


def test_s104_10_an_unread_merger_is_null_with_merger_error(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", head=False)
    other = pull_ref(98, closes=((REPO, 4, "OPEN"),)) | {"repository": {"nameWithOwner": "acme/rest"}}
    reach = item_read(4, [], pull_ref(97, closes=((REPO, 4, "OPEN"),)), other)
    found = at(root, issues=[Issue(4, "IN_PROGRESS", "#97:open")])
    pulls = explain(found, Ref("4", 4, None), lambda _: NONE, None, reach, reading(root)).record()["pulls"]
    assert isinstance(pulls, list)
    assert [(p["pull"], p["merger"]) for p in pulls] == [("acme/rest#98", None), (f"{REPO}#97", None)]
    assert (
        pulls[0]["merger_error"]
        == "acme/rest#98 is a pull request of acme/rest: run status from a checkout of acme/rest"
    )
    assert pulls[1]["merger_error"].startswith(f"origin/HEAD is not set in {root}")
    unread = explain(found, Ref("4", 4, None), lambda _: NONE, None, reach).record()["pulls"]
    assert isinstance(unread, list)
    assert [p["merger_error"] for p in unread] == ["who may merge it was not read"] * 2  # no classify read


def test_s104_10_blocks_unread_says_why_the_products_search_stopped() -> None:
    search = Searched({f"{REPO}#4": [issue("acme/rest", 2, f"Depends on {REPO}#4", "Read")]}, fail="acme/rest#2")
    reach = Reach(item_read(4, []).read, {}, None, ProductSearch(("acme/rest",), search, BOT))
    record = explain(at(Path("."), issues=[Issue(4, "NEW")]), Ref("4", 4, None), lambda _: NONE, None, reach).record()
    assert record["blocks"] == [{"ref": "acme/rest#2", "bucket": "parked", "waits_on": [f"{REPO}#4"], "title": "Read"}]
    assert record["blocks_unread"] == "the search failed: gh: Server Error (HTTP 502)"


# the fixture of shipmill/shipmill#1541's Check: acme/web#96's step waits on acme/ops#263's deploy;
# acme/rest#262 depends on #96 and acme/ops#263 on acme/rest#262, neither with a GitHub relation;
# #96's open closing pull request #97 touches the ledger's protected migrations
SAID = "Merge #97 and run it on production in the same window as acme/ops#263's deploy"
STEP = threads.handoff(threads.quote(SAID), step=SAID, waits=("acme/ops#263",))
WAITERS = {
    f"{REPO}#96": [issue("acme/rest", 262, f"Depends on {REPO}#96", "Ship the ledger reader")],
    "acme/rest#262": [issue("acme/ops", 263, "Depends on acme/rest#262", "Deploy the ledger")],
}


def test_s104_12_the_check_of_1541_prints_the_warning_the_maintainer_as_only_merger_and_both_repos_waiters(
    tmp_path: Path,
) -> None:
    root = checkout(tmp_path / "repo", config=AGENTS + LAND_ACT, files={"REVIEW.md": REVIEW})
    pull = pull_ref(97, closes=((REPO, 96, "OPEN"),), contexts=(run("test"),)) | {
        "title": "Add the ledger migration",
        "files": {"nodes": [{"path": "db/1.sql"}]},
    }
    read = item_read(96, [handoff(STEP)], pull).read
    reach = Reach(read, {}, None, ProductSearch(("acme/rest", "acme/ops"), Searched(WAITERS), BOT))
    found = at(root, issues=[Issue(96, "IN_PROGRESS", "#97:open")])
    said = explain(found, Ref("96", 96, None), lambda _: NONE, None, reach, reading(root, PROTECTED))
    merge = (
        "the maintainer (@amy, @bo) only, by hand (protected: db/1.sql matches `db/**` (REVIEW.md): the ledger's"
        f" migrations): {SQUASH}"
    )
    assert said.text().splitlines()[-6:] == [
        "  step:    Merge #97 and run it on production in the same window as acme/ops#263's deploy"
        " (handoff, 2026-11-17)",
        "  warning: the step names acme/ops#263, which waits on this item (acme/ops#263 -> acme/rest#262 -> this):"
        " if the step needs it first, neither can move",
        '  pr:      #97 "Add the ledger migration": checks passing, mergeable',
        f"           merge: {merge}",
        '  blocks:  acme/rest#262 "Ship the ledger reader" (parked: waits on this)'
        ' -> acme/ops#263 "Deploy the ledger" (parked: waits on acme/rest#262)',
        "  closes:  #96 (by #97)",
    ]
    record = said.record()  # S-104-10: the same facts as JSON
    assert record["warnings"] == [
        {"source": "step", "ref": "acme/ops#263", "path": ["acme/ops#263", "acme/rest#262", f"{REPO}#96"]}
    ]
    pulls = record["pulls"]
    assert isinstance(pulls, list) and len(pulls) == 1
    assert pulls[0]["merger"] == {
        "who": "maintainer",
        "reads": merge,
        "zones": ["protected: db/1.sql matches `db/**` (REVIEW.md): the ledger's migrations"],
        "command": SQUASH,
    }
    assert [(b["ref"], b["title"]) for b in record["blocks"]] == [  # type: ignore[attr-defined]
        ("acme/rest#262", "Ship the ledger reader"),
        ("acme/ops#263", "Deploy the ledger"),
    ]
    assert record["blocks_unread"] is None
