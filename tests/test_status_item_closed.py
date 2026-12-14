"""#2001: `shipmill status --item N` on a closed item names the merged pull request that closed
it and the first release whose tag carries its merge commit, or that no release carries it
yet, or that it closed without a merged fix; it only reads (D-69)"""

import json
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.item_status import parse_closure
from tests.test_status_item import WRITES, Fake
from tests.test_status_picture import REPO, host, repo_with_release

STATE = ["gh", "api", f"repos/{REPO}/issues/7", "--jq", ".state"]
GONE = "0" * 40  # a merge commit no tag fetched holds


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def commit(root: Path, message: str, *tags: str) -> str:
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", message)
    for tag in tags:
        git(root, "tag", tag)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def shas(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """v1.0.0, then the fix in v1.1.0rc1 (and a component's and a major tag, which are no
    release of the repo), v1.1.0, a fix only v1.2.0 carries, and one no tag carries"""
    root = repo_with_release(tmp_path / "repo")
    found = {
        "rc": commit(root, "fix #12", "v1.1.0rc1", "board-v0.1.0", "v1"),
        "stable": commit(root, "release", "v1.1.0"),
        "later": commit(root, "fix #13", "v1.2.0"),
        "none": commit(root, "fix #14"),
    }
    return root, found


def pull(number: int, oid: str | None, merged: bool = True, repo: str = REPO) -> dict[str, object]:
    merge = None if oid is None else {"oid": oid}
    return {"number": number, "merged": merged, "mergeCommit": merge, "repository": {"nameWithOwner": repo}}


def issue(closer: Mapping[str, object] | None, reason: str | None = "COMPLETED") -> dict[str, object]:
    nodes = [] if closer is None else [{"closer": closer}]
    return {"__typename": "Issue", "stateReason": reason, "timelineItems": {"nodes": nodes}}


def by_pull(number: int, oid: str) -> dict[str, object]:
    return issue({"__typename": "PullRequest", **pull(number, oid)})


class Closed(Fake):
    """The item Fake with #7 closed: its closer read answers with item, and origin's tag fetch
    succeeds without a network, the test's checkout holding the tags"""

    def __init__(self, item: dict[str, object] | None) -> None:
        super().__init__()
        self.closed = item

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "api", "graphql"] and "closer" in cmd[4]:
            self.seen.append(cmd)
            data = {"data": {"repository": {"issueOrPullRequest": self.closed}}}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(data), "")
        if cmd[0] == "git" and "fetch" in cmd:
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return super().__call__(cmd)


def item(root: Path, capsys: pytest.CaptureFixture[str], fake: Closed, *args: str) -> tuple[int, str]:
    code = main(["--repo", str(root), "status", "--item", *(args or ("7",))], state=fake, login=host)
    return code, capsys.readouterr().out


HEAD = f"{REPO}#7 (https://github.com/{REPO}/issues/7): closed\n"


@pytest.mark.parametrize(
    ("which", "said"),
    [
        ("rc", "fixed by #12; first released in v1.1.0rc1 (pre-release), first stable v1.1.0"),
        ("later", "fixed by #12; first released in v1.2.0"),
        ("none", "fixed by #12; no release carries it yet"),
    ],
)
def test_s088_2_a_closed_issue_names_the_first_release_carrying_its_fix(
    shas: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str], which: str, said: str
) -> None:
    root, sha = shas
    fake = Closed(by_pull(12, sha[which]))
    assert item(root, capsys, fake) == (0, f"{HEAD}  {said}\n")
    fetch = ["git", "-C", str(root), "fetch", "-q", "--force", "--tags", "origin"]
    assert fake.seen[0] == STATE and fake.seen[2:] == [fetch]  # its state, its closer, origin's tags: nothing else
    assert fake.seen[1][:3] == ["gh", "api", "graphql"] and fake.seen[1][-2:] == ["-F", "number=7"]


def test_s088_2_a_pre_release_alone_says_no_stable_release_carries_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    sha = commit(root, "fix", "v1.1.0.dev3", "v1.1.0rc1")
    said = "fixed by #12; first released in v1.1.0.dev3 (pre-release), no stable release carries it yet"
    assert item(root, capsys, Closed(by_pull(12, sha))) == (0, f"{HEAD}  {said}\n")


def test_s088_2_a_fix_no_fetched_tag_holds_is_in_no_release(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_with_release(tmp_path / "repo")
    assert item(root, capsys, Closed(by_pull(12, GONE))) == (0, f"{HEAD}  fixed by #12; no release carries it yet\n")


def test_s088_2_a_closing_commit_counts_through_its_merged_pull_request(
    shas: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    root, sha = shas
    nodes = [pull(30, None, merged=False), pull(31, sha["stable"])]
    closer = {"__typename": "Commit", "associatedPullRequests": {"nodes": nodes}}
    assert item(root, capsys, Closed(issue(closer))) == (0, f"{HEAD}  fixed by #31; first released in v1.1.0\n")


@pytest.mark.parametrize(
    ("closed", "said"),
    [
        (issue(None, "NOT_PLANNED"), "closed as not planned, without a merged fix"),
        (
            issue({"__typename": "PullRequest", **pull(12, "a" * 40)}, "NOT_PLANNED"),
            "closed as not planned, without a merged fix",
        ),
        (issue(None, "DUPLICATE"), "closed as a duplicate, without a merged fix"),
        (issue(None), "closed without a merged fix"),
        (issue(None, None), "closed without a merged fix"),
        (issue({"__typename": "PullRequest", **pull(12, None, merged=False)}), "closed without a merged fix"),
        (issue({"__typename": "PullRequest", **pull(12, "a" * 40, repo="acme/other")}), "closed without a merged fix"),
        (issue({"__typename": "Commit", "associatedPullRequests": {"nodes": []}}), "closed without a merged fix"),
        (issue({"__typename": "ProjectV2"}), "closed without a merged fix"),
    ],
)
def test_s088_2_a_close_without_a_merged_fix_says_so_and_reads_no_tag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], closed: dict[str, object], said: str
) -> None:
    root = repo_with_release(tmp_path / "repo")
    fake = Closed(closed)
    assert item(root, capsys, fake) == (0, f"{HEAD}  {said}\n")
    assert len(fake.seen) == 2 and not any(c[0] == "git" for c in fake.seen)


def test_s088_2_a_closed_pull_request_names_its_merges_release(
    shas: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    root, sha = shas
    merged = {"__typename": "PullRequest", **pull(7, sha["later"])}
    head = f"{REPO}#7 (https://github.com/{REPO}/pull/7): closed\n"
    assert item(root, capsys, Closed(merged)) == (0, f"{head}  merged; first released in v1.2.0\n")
    unmerged = {"__typename": "PullRequest", **pull(7, None, merged=False)}
    assert item(root, capsys, Closed(unmerged)) == (0, f"{head}  closed without merging\n")


def test_s088_2_json_is_one_well_formed_record(
    shas: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    root, sha = shas
    code, out = item(root, capsys, Closed(by_pull(12, sha["rc"])), "7", "--json")
    assert code == 0 and out.count("\n") == 1
    assert json.loads(out) == {
        "schema": 2,  # S-141-11
        "repo": REPO,
        "number": 7,
        "kind": "issue",
        "url": f"https://github.com/{REPO}/issues/7",
        "bucket": "closed",
        "state_reason": "COMPLETED",
        "fixed_by": 12,
        "merge_commit": sha["rc"],
        "release": "v1.1.0rc1",
        "release_stage": "pre-release",
        "stable_release": "v1.1.0",
        "said": "fixed by #12; first released in v1.1.0rc1 (pre-release), first stable v1.1.0",
    }
    code, out = item(root, capsys, Closed(issue(None, "NOT_PLANNED")), "7", "--json")
    found = json.loads(out)
    assert code == 0 and found["fixed_by"] is None and found["release"] is None and found["stable_release"] is None
    assert found["state_reason"] == "NOT_PLANNED" and found["said"] == "closed as not planned, without a merged fix"


def test_s088_2_a_closed_item_writes_nothing(
    shas: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    root, sha = shas
    fake = Closed(by_pull(12, sha["rc"]))
    item(root, capsys, fake)
    assert not any(set(c) & WRITES for c in fake.seen if c[0] == "gh")
    assert not any(c[0] == "git" and c[3] != "fetch" for c in fake.seen)


def test_s088_2_a_url_of_the_other_kind_is_refused(
    shas: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    root, sha = shas
    given = f"https://github.com/{REPO}/pull/7"
    said = f"--item {given!r}: #7 of {REPO} is an issue that closed, not a pull request"
    with pytest.raises(ReleaseError, match=re.escape(said)):
        item(root, capsys, Closed(by_pull(12, sha["rc"])), given)


@pytest.mark.parametrize(
    "closed",
    [
        {"__typename": "Issue", "stateReason": "COMPLETED"},
        issue(
            {
                "__typename": "PullRequest",
                "number": 12,
                "merged": True,
                "mergeCommit": {"oid": "abc"},
                "repository": {"nameWithOwner": REPO},
            }
        ),
        issue({"__typename": "PullRequest", "number": "12", "merged": True, "mergeCommit": None, "repository": {}}),
        {"__typename": "Discussion"},
    ],
)
def test_s088_2_a_malformed_answer_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], closed: dict[str, object]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    with pytest.raises(ReleaseError, match="malformed"):
        item(root, capsys, Closed(closed))


def test_s088_2_an_answer_that_is_no_json_is_refused() -> None:
    with pytest.raises(ReleaseError, match="malformed answer: 'not json'"):
        parse_closure("not json", REPO)
