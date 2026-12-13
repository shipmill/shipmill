"""Spec 104 (#1986): `status --item` prints a `merge:` line under each `pr:` line, and a pull
request item its own, saying who may merge it by the first row of the spec's table that applies"""

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.agents import Login
from shipmill.classify import DEFAULT_REF, Base, Detected, classify_change, policy_at
from shipmill.cli import main
from shipmill.config import CONFIG_PATH
from shipmill.decide import Level, Zone
from shipmill.errors import ReleaseError
from shipmill.github import FileChange, PullChange
from shipmill.gitrepo import Git
from shipmill.item_links import ItemRead, Reach, parse_item_read
from shipmill.item_status import MergeBase, MergeRead, Ref, explain, who_merges
from shipmill.model import ItemRef, Labels, Who
from shipmill.status import Facts, Issue, Pull, Row
from tests.conftest import POLICY
from tests.test_decide_cli import BASE, HEAD, FakePulls, patch
from tests.test_status_item import AUTHORED, NONE, Fake, pull_ref
from tests.test_status_item_pr import with_base
from tests.test_status_picture import REPO, facts, host, repo_with_release

CONFIG = CONFIG_PATH.as_posix()
AGENTS = POLICY + '\n[agents]\nprompt = "/triage {repo}"\n'
LAND_ACT = '[autonomy]\nland = "act"\n'
REVIEW = "# Review\n\n## Protected areas\n\n- `db/**`: the ledger's migrations\n"
SQUASH = f"gh pr merge 97 -R {REPO} --squash"
PROTECTED = Detected(Zone.PROTECTED, Level.NEVER, "db/1.sql matches `db/**` (REVIEW.md): the ledger's migrations")
SECURITY = Detected(Zone.SECURITY, Level.NEVER, ".github/workflows/ci.yml is under .github/")
SCOPE = Detected(Zone.SCOPE, Level.ASK, "docs/specs/031-x.md's status line becomes approved")
NOTIFY = Detected(Zone.CONTRACT_ADDITION, Level.NOTIFY, "adds --json")


def checkout(
    root: Path, config: str | None = AGENTS, origin: str = REPO, head: bool = True, files: dict[str, str] | None = None
) -> Path:
    """A clone of origin whose origin/HEAD holds config and files, as a fetch leaves it"""

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    root.mkdir()
    git("init", "-q", "-b", "main")
    git("remote", "add", "origin", f"git@github.com:{origin}.git")
    for path, text in {**({CONFIG: config} if config is not None else {}), **(files or {})}.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
        git("add", path)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    if head:
        git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    return root.resolve()


def at(root: Path, *rows: Row, **changes: object) -> Facts:
    return facts(*rows, checkout=root, maintainer=(Login("amy"), Login("bo")), **changes)


def reading(root: Path, *detected: Detected) -> MergeRead:
    """A classify read giving the zones, with the config of the checkout's origin/HEAD"""

    def read(number: int) -> MergeBase:
        return MergeBase(policy_at(Git(root), DEFAULT_REF), detected)

    return read


def never_read(number: int) -> MergeBase:
    raise AssertionError(f"#{number} needs no classify read")


def merge(found: Facts, read: MergeRead, draft: bool = False, labels: tuple[str, ...] = ()) -> tuple[Who | None, str]:
    said = who_merges(found, 97, draft, Labels.of(labels), read)
    return said.who, said.reads


def test_s104_4_a_draft_is_its_authors_and_reads_nothing(tmp_path: Path) -> None:
    found = at(checkout(tmp_path / "repo"))
    assert merge(found, never_read, draft=True) == (Who.PERSON, "its author, once they mark it ready (D-67)")


def test_s104_4_no_agents_at_the_base_is_the_maintainers_with_no_gate(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", config=POLICY)
    said = (Who.MAINTAINER, f"the maintainer (@amy, @bo) (no gate): {SQUASH}")
    assert merge(at(root), reading(root, PROTECTED)) == said  # no gate: no zone holds anyone else


@pytest.mark.parametrize(("setting", "method"), [("", "--squash"), ('merge = "merge"\n', "--merge")])
def test_s104_4_a_never_zone_is_the_maintainers_by_hand_with_each_zone_and_the_command(
    tmp_path: Path, setting: str, method: str
) -> None:
    root = checkout(tmp_path / "repo", config=AGENTS + setting + LAND_ACT)
    said = who_merges(at(root), 97, False, Labels(), reading(root, PROTECTED, SCOPE, SECURITY))
    command = f"gh pr merge 97 -R {REPO} {method}"
    assert said.who is Who.MAINTAINER
    assert said.reads == (
        "the maintainer (@amy, @bo) only, by hand (protected: db/1.sql matches `db/**` (REVIEW.md): the ledger's"
        f" migrations; security: .github/workflows/ci.yml is under .github/): {command}"
    )
    assert said.command == command


def test_s104_4_needs_decision_or_an_ask_zone_waits_on_your_answer(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", config=AGENTS + LAND_ACT)
    asked = (
        Who.MAINTAINER,
        "a gate session, once you answer its question (scope: docs/specs/031-x.md's status line becomes approved)",
    )
    assert merge(at(root), reading(root, SCOPE, NOTIFY)) == asked
    labelled = (Who.MAINTAINER, "a gate session, once you answer its question (labelled needs-decision)")
    assert merge(at(root), reading(root, NOTIFY), labels=("Needs-Decision",)) == labelled


def test_s104_4_land_at_propose_or_a_hold_is_the_maintainers_once_labelled_ready(tmp_path: Path) -> None:
    proposes = checkout(tmp_path / "propose")  # land's default is propose (D-51)
    said = (
        Who.MAINTAINER,
        f"the maintainer (@amy, @bo) once it is labelled shipmill-ready (land is propose): {SQUASH}",
    )
    assert merge(at(proposes), reading(proposes, NOTIFY)) == said
    acts = checkout(tmp_path / "act", config=AGENTS + LAND_ACT)
    held = at(acts, Row("HOLD", "#77", "hold", False))
    who, reads = merge(held, reading(acts, NOTIFY))
    assert who is Who.MAINTAINER
    assert reads.startswith("the maintainer (@amy, @bo) once it is labelled shipmill-ready (land is ")
    assert "(land is act)" not in reads


def test_s104_4_land_at_observe_is_the_maintainers_with_no_label_step(tmp_path: Path) -> None:
    """#2548: under observe no session reviews or labels, so merge: names no shipmill-ready step;
    a hold leaves observe as it is, so the effective level reads the same line under one"""
    root = checkout(tmp_path / "repo", config=AGENTS + '[autonomy]\nland = "observe"\n')
    reads = f"the maintainer (@amy, @bo) (land is observe): {SQUASH}"
    for found in (at(root), at(root, Row("HOLD", "#77", "hold", False))):
        said = who_merges(found, 97, False, Labels(), reading(root, NOTIFY))
        assert (said.who, said.reads, said.command) == (Who.MAINTAINER, reads, SQUASH)
        assert "shipmill-ready" not in json.dumps(said.merger())


def test_s104_4_land_at_act_with_no_zone_above_notify_is_a_gate_sessions(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", config=AGENTS + LAND_ACT)
    said = (Who.AGENT, "a gate session, through shipmill gh pr merge (land is act)")
    assert merge(at(root), reading(root, NOTIFY)) == said
    assert merge(at(root), reading(root)) == said


def test_s104_5_a_protected_area_at_never_reads_at_origin_head_even_where_the_pull_request_edits_decisions(
    tmp_path: Path,
) -> None:
    base_config = AGENTS + LAND_ACT + '[decisions]\nprotected = "never"\n'
    root = checkout(tmp_path / "repo", config=base_config, files={"REVIEW.md": REVIEW})
    lowered = base_config.replace('protected = "never"', 'protected = "act"\ndecision-policy = "act"')
    (root / CONFIG).write_text(lowered)  # the working tree, as a checkout of the pull request, never counts
    pulls = FakePulls(
        (FileChange("db/1.sql", "added", patch("create table ledger")), FileChange(CONFIG, "modified", patch("x"))),
        {(BASE, CONFIG): base_config, (HEAD, CONFIG): lowered},
    )

    def read(number: int) -> MergeBase:  # decide classify --pr's read, at origin/HEAD (D-48)
        base = Base.read(Git(root), DEFAULT_REF)
        return MergeBase(base.policy, classify_change(base, pulls, pulls.pull_change(number)).zones)

    said = who_merges(at(root), 97, False, Labels(), read)
    assert said.who is Who.MAINTAINER
    assert said.reads.startswith("the maintainer (@amy, @bo) only, by hand (")
    assert "protected: db/1.sql matches `db/**` (REVIEW.md): the ledger's migrations" in said.reads
    assert "decision-policy: .github/shipmill.toml changes its [decisions] table" in said.reads
    assert said.reads.endswith(f": {SQUASH}")


def issue_read(*pulls: dict[str, object]) -> ItemRead:
    node = {
        "__typename": "Issue",
        "comments": {"nodes": []},
        "closedByPullRequestsReferences": {"nodes": list(pulls)},
        **AUTHORED,
    }
    return parse_item_read(json.dumps({"data": {"repository": {"issueOrPullRequest": node}}}), ItemRef(REPO, 4), None)


def closing(number: int, **changes: object) -> dict[str, object]:
    return pull_ref(number, closes=((REPO, 4, "OPEN"),)) | changes


def test_s104_5_merge_prints_under_each_pr_line(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", config=AGENTS + LAND_ACT, files={"REVIEW.md": REVIEW})
    other = closing(98) | {"repository": {"nameWithOwner": "acme/rest"}}
    reach = Reach(issue_read(closing(97), closing(96, isDraft=True), other), {})
    found = at(root, issues=[Issue(4, "IN_PROGRESS", "#97:open")])
    text = explain(found, Ref("4", 4, None), lambda _: NONE, None, reach, reading(root, PROTECTED)).text()
    assert [line for line in text.splitlines() if line.startswith(("  pr:", "           merge:"))] == [
        '  pr:      acme/rest#98 "Pull request 98": checks none, mergeable',
        "           merge: unread: acme/rest#98 is a pull request of acme/rest:"
        " run status from a checkout of acme/rest",
        '  pr:      #96 "Pull request 96": checks none, mergeable',
        "           merge: its author, once they mark it ready (D-67)",
        '  pr:      #97 "Pull request 97": checks none, mergeable',
        "           merge: the maintainer (@amy, @bo) only, by hand (protected: db/1.sql matches `db/**` (REVIEW.md):"
        f" the ledger's migrations): {SQUASH}",
    ]


def test_s104_4_without_the_classify_read_no_merge_line_prints(tmp_path: Path) -> None:
    """queue and the summary explain items with no read per item (S-094-10): no merge: line"""
    root = checkout(tmp_path / "repo")
    reach = Reach(issue_read(closing(97)), {})
    text = explain(at(root, issues=[Issue(4, "NEW")]), Ref("4", 4, None), lambda _: NONE, None, reach).text()
    assert "merge:" not in text


@pytest.mark.parametrize(
    ("made", "why"),
    [
        (
            {"origin": "acme/rest"},
            "acme/rest.git, not acme/web: run status from a checkout of acme/web",
        ),
        (
            {"head": False},
            "origin/HEAD is not set in {root}, so the levels that decide who merges #97 can't be read:"
            " run `git -C {root} remote set-head origin --auto`",
        ),
        (
            {"config": None},
            "origin/HEAD has no .github/shipmill.toml, so the levels that decide who merges #97 can't"
            " be read: land the config on the default branch, then run `git -C {root} fetch origin`",
        ),
    ],
)
def test_s104_6_a_checkout_that_cant_read_the_levels_says_why_with_the_fix(
    tmp_path: Path, made: dict[str, object], why: str
) -> None:
    root = checkout(tmp_path / "repo", **made)  # type: ignore[arg-type]
    who, reads = merge(at(root), never_read)
    assert who is None
    assert reads.startswith("unread: ")
    assert why.format(root=root) in reads


def test_s104_6_a_failed_classify_read_says_its_first_line(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")

    def failing(number: int) -> MergeBase:
        raise ReleaseError("gh api repos/acme/web/pulls/97 failed: HTTP 502\nmore detail")

    assert merge(at(root), failing) == (
        None,
        "unread: decide classify --pr 97 failed: gh api repos/acme/web/pulls/97 failed: HTTP 502",
    )


def test_s104_6_a_pull_request_item_prints_its_own_merge_line_and_no_pr_line(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", config=AGENTS + LAND_ACT)
    found = at(root, pulls=[Pull(97, False, "CLEAN", "main")])
    reach = Reach(ItemRead(None, ()), None)
    lines = explain(found, Ref("97", 97, None), lambda _: NONE, None, reach, reading(root, NOTIFY)).text().splitlines()
    assert "  merge:   a gate session, through shipmill gh pr merge (land is act)" in lines
    assert not any(line.startswith("  pr:") for line in lines)
    merge_at = lines.index("  merge:   a gate session, through shipmill gh pr merge (land is act)")
    assert all(not line.startswith("  why:") for line in lines[merge_at:])  # after its conditions


class Refused(FakePulls):
    def pull_change(self, number: int) -> PullChange:
        raise ReleaseError(f"gh api repos/{REPO}/pulls/{number} failed: HTTP 502")


def test_s104_6_status_item_prints_a_pull_requests_unread_merge_line_and_exits_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    with_base(root)
    own = pull_ref(9, closes=((REPO, 4, "OPEN"),))
    item = {
        "__typename": "PullRequest",
        "comments": {"nodes": []},
        "closingIssuesReferences": own["closingIssuesReferences"],
    }
    code = main(["--repo", str(root), "status", "--item", "9"], state=Fake(item), login=host, pulls=Refused())
    out = capsys.readouterr().out.splitlines()
    assert code == 0
    assert f"  merge:   unread: decide classify --pr 9 failed: gh api repos/{REPO}/pulls/9 failed: HTTP 502" in out
    assert not any(line.startswith("  pr:") for line in out)
