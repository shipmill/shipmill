"""Spec 104 (#1985): `status --item` on an issue prints a `pr:` line per open pull request that
closes it, with its title, checks, and mergeability, from the item's one GraphQL read"""

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.config import CONFIG_PATH
from shipmill.errors import ReleaseError
from shipmill.item_links import ITEM_QUERY, ItemRead, parse_item_read
from shipmill.model import ItemRef
from tests.conftest import POLICY
from tests.test_decide_cli import FakePulls
from tests.test_status_item import AUTHORED, Fake, handoff, pull_ref
from tests.test_status_picture import REPO, host, repo_with_release

from . import threads

ITEM = ItemRef(REPO, 4)


def run(name: str, state: str = "COMPLETED", conclusion: str | None = "SUCCESS") -> dict[str, object]:
    return {"__typename": "CheckRun", "name": name, "status": state, "conclusion": conclusion}


def status(context: str, state: str) -> dict[str, object]:
    return {"__typename": "StatusContext", "context": context, "state": state}


def read(*pulls: dict[str, object]) -> ItemRead:
    node = {
        "__typename": "Issue",
        "comments": {"nodes": []},
        "closedByPullRequestsReferences": {"nodes": list(pulls)},
        **AUTHORED,
    }
    return parse_item_read(json.dumps({"data": {"repository": {"issueOrPullRequest": node}}}), ITEM, None)


def lines(*pulls: dict[str, object]) -> list[str]:
    return [p.line(ITEM) for p in read(*pulls).pulls]


def with_base(root: Path) -> None:
    """The checkout's default branch with a config and no [agents], fetched with origin/HEAD set"""

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    (root / CONFIG_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / CONFIG_PATH).write_text(POLICY)
    git("add", str(CONFIG_PATH))
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "config")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")


def closing(number: int, merge: str = "CLEAN", contexts: tuple[dict[str, object], ...] = ()) -> dict[str, object]:
    """An open pull request that closes the item"""
    return pull_ref(number, closes=((REPO, 4, "OPEN"),), merge=merge, contexts=contexts)


@pytest.mark.parametrize(
    ("merge", "said"),
    [
        ("CLEAN", "mergeable"),
        ("HAS_HOOKS", "mergeable"),
        ("UNSTABLE", "mergeable"),
        ("BEHIND", "behind main"),
        ("DIRTY", "conflicts with main"),
        ("BLOCKED", "blocked by branch protection"),
        ("DRAFT", "a draft"),
        ("UNKNOWN", "mergeability not computed yet"),
        ("SOMETHING_NEW", "mergeability unread: GitHub gave mergeStateStatus SOMETHING_NEW"),
    ],
)
def test_s104_3_each_merge_state_reads_as_the_table_says(merge: str, said: str) -> None:
    assert lines(closing(97, merge=merge)) == [f'  pr:      #97 "Pull request 97": checks none, {said}']


@pytest.mark.parametrize(
    ("contexts", "said"),
    [
        ((), "none"),
        ((run("test"), status("ci/lint", "SUCCESS"), run("docs", conclusion="SKIPPED")), "passing"),
        (
            (run("test", conclusion="FAILURE"), status("ci/lint", "ERROR"), run("build", "IN_PROGRESS", None)),
            "failing: test, ci/lint",
        ),
        ((run("test"), run("build", "QUEUED", None), status("ci/lint", "PENDING")), "pending: build, ci/lint"),
        ((run("test", conclusion="TIMED_OUT"), run("test", conclusion="CANCELLED")), "failing: test"),
    ],
)
def test_s104_3_checks_read_passing_failing_pending_or_none(contexts: tuple[dict[str, object], ...], said: str) -> None:
    assert lines(closing(97, contexts=contexts)) == [f'  pr:      #97 "Pull request 97": checks {said}, mergeable']


def test_s104_3_each_open_pull_request_prints_in_order_and_a_closed_or_merged_one_none() -> None:
    title = closing(12) | {"title": "Add the \x1b[2Jledger\x9b0m migration"}
    found = read(
        title, closing(11, merge="BEHIND"), closing(10) | {"state": "MERGED"}, closing(9) | {"state": "CLOSED"}
    )
    assert [p.line(ITEM) for p in found.pulls] == [
        '  pr:      #11 "Pull request 11": checks none, behind main',
        '  pr:      #12 "Add the [2Jledger 0m migration": checks none, mergeable',  # an author's escapes never print
    ]
    assert read().pulls == ()


def test_s104_3_the_fields_come_from_the_items_one_read() -> None:
    for field in ("title", "isDraft", "mergeStateStatus", "baseRefName", "labels", "files", "statusCheckRollup"):
        assert field in ITEM_QUERY
    pull = closing(97) | {"labels": {"nodes": [{"name": "migration"}]}, "files": {"nodes": [{"path": "db/1.sql"}]}}
    (found,) = read(pull).pulls
    assert (found.labels.names, found.files, found.base, found.draft) == (("migration",), ("db/1.sql",), "main", False)
    with pytest.raises(ReleaseError, match="malformed pull request"):
        read(closing(97) | {"mergeStateStatus": None})


def test_s104_3_the_item_prints_pr_between_step_and_blocks_with_no_pr_view(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    pull = closing(97, contexts=(run("test"),)) | {"title": "Add the ledger migration"}
    item: dict[str, object] = {
        "__typename": "Issue",
        "comments": {"nodes": [handoff(threads.handoff(threads.quote("Merge #97"), step="Merge #97"))]},
        "closedByPullRequestsReferences": {"nodes": [pull, closing(98) | {"state": "CLOSED"}]},
    }
    chain: list[dict[str, object]] = [
        {"ref": f"{REPO}#4", "state": "READY", "holds": []},
        {"ref": "acme/rest#2", "state": "BLOCKED", "holds": [f"{REPO}#4"]},
    ]
    fake = Fake(item, chain)
    with_base(root)
    pulls = FakePulls()  # decide classify --pr's read (S-104-4), with no network
    assert main(["--repo", str(root), "status", "--item", "4"], state=fake, login=host, pulls=pulls) == 0
    assert capsys.readouterr().out.splitlines()[-5:] == [
        "  step:    Merge #97 (handoff, 2026-11-17)",
        '  pr:      #97 "Add the ledger migration": checks passing, mergeable',
        f"           merge: the maintainer (@octocat) (no gate): gh pr merge 97 -R {REPO} --squash",
        "  blocks:  acme/rest#2 (parked: waits on this)",
        "  closes:  #4 (by #97)",
    ]
    reads = [c for c in fake.seen if c[0] == "gh" and c[1:3] == ["pr", "view"]]
    assert reads == []
    graphql = [c for c in fake.seen if c[:3] == ["gh", "api", "graphql"] and "issueOrPullRequest" in c[4]]
    assert len(graphql) == 1  # the item's one read


def test_s104_3_a_pull_request_item_prints_no_pr_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_with_release(tmp_path / "repo")
    own = closing(9)
    item = {
        "__typename": "PullRequest",
        "comments": {"nodes": []},
        "closingIssuesReferences": own["closingIssuesReferences"],
    }
    assert main(["--repo", str(root), "status", "--item", "9"], state=Fake(item), login=host) == 0
    assert "  pr: " not in capsys.readouterr().out
