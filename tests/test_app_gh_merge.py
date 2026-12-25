"""Spec 030: `shipmill gh`, as the App, refuses to merge a pull request with a `never` zone
(S-030-13) or labelled needs-decision (S-030-23), and any `shipmill gh` merge with a short
head SHA (S-030-24). No test reaches the network: the pull request is FakeReads, GitHub MintApi"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pytest

from shipmill.app_gh import GhCapture
from shipmill.cli import main
from shipmill.commands import script_pr__gate as pr_gate
from shipmill.config import CONFIG_PATH
from shipmill.domain.gate.pull_change import FileChange, IssueParent, PullChange, RunAttempt, RunJob, SpecIssue
from shipmill.domain.items.credit import (
    Account,
    Actor,
    FiledIssue,
    Message,
    Messages,
    Pull,
    PullCommit,
    Review,
    ThreadComment,
)
from shipmill.domain.items.merge import Merge
from shipmill.errors import ReleaseError
from shipmill.forge.gh_merge import merge_flags, merge_of, with_body
from shipmill.github import MergeMethods
from shipmill.ops.refusal import Code, Next
from shipmill.ops.result import Reported

from .conftest import POLICY, Repo, guarded_home
from .test_agent_marker import HOST_IDENTITY, sent
from .test_app import APP_ID, REPO, FakeSigner, key_file
from .test_app_token import FAKE_GH, MintApi, executable

CONFIG = CONFIG_PATH.as_posix()
WITH_APP = f'\n[agents]\nprompt = "/t"\napp_id = {APP_ID}\n'
URL = f"https://github.com/{REPO}/pull/7"
DIRECTION = FileChange("docs/product.md", "modified", "@@ -1,1 +1,1 @@\n-a\n+b", None)
CODE = FileChange("src/app.py", "modified", "@@ -1,1 +1,1 @@\n-VALUE = 1\n+VALUE = 2", None)


@dataclass
class FakeReads:
    """The pull request a merge names, as GhCli reads it"""

    files: tuple[FileChange, ...]
    url: str = URL
    labels: tuple[str, ...] = ()
    numbers: list[int] = field(default_factory=list)
    selectors: list[str | None] = field(default_factory=list)
    allowed: MergeMethods = MergeMethods(squash=True, merge=True)  # the repo's settings (spec 072)
    methods_read: int = 0

    def pull_change(self, number: int) -> PullChange:
        self.numbers.append(number)
        return PullChange(number, "b" * 40, "h" * 40, self.files, self.labels)

    def text_at(self, sha: str, path: str) -> str:
        raise AssertionError(f"no file is read for these paths, got {path} at {sha}")

    def run_attempt(self, run: int, attempt: int | None) -> RunAttempt:
        raise AssertionError(f"no Proof: run is read for these paths, got run {run}")

    def attempt_jobs(self, run: int, attempt: int) -> tuple[RunJob, ...]:
        raise AssertionError(f"no Proof: run is read for these paths, got run {run}")

    def blob_at(self, sha: str, path: str) -> str:
        raise AssertionError(f"no blob is read for these paths, got {path} at {sha}")

    def spec_issue(self, number: int) -> SpecIssue:
        raise AssertionError(f"no Spec for issue is read for these paths, got #{number}")

    def issue_parent(self, number: int) -> IssueParent | None:
        raise AssertionError(f"no issue's parent is read for these paths, got #{number}")

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        raise AssertionError(f"no plan is read for these paths, got {repo}#{number}")

    def pull_of(self, selector: str | None) -> str:
        self.selectors.append(selector)
        return self.url + "\n"

    def merge_methods(self) -> MergeMethods:
        self.methods_read += 1
        return self.allowed


@dataclass
class Reader:
    """The factory `shipmill gh` builds its reads with; records the env it is given"""

    reads: FakeReads
    envs: list[dict[str, str]] = field(default_factory=list)

    def __call__(self, top: Path, binary: Path, env: Mapping[str, str]) -> FakeReads:
        self.envs.append(dict(env))
        return self.reads


HAND = "Shipmill-Session: none\nShipmill-Origin: hand"  # the origin OriginReads' pull request gets (S-119-8)


@dataclass
class OriginReads:
    """The pull request a merge's origin reads (spec 119), as GhCli reads it: a person's, by
    hand, its body naming no origin, its repo's messages BLANK; the credit's records aren't read"""

    read: list[str] = field(default_factory=list)

    def credit_pull(self, number: int) -> Pull:
        self.read.append(f"pull {number}")
        return Pull(number, Actor("mona", False), "Add the thing", "", "User")

    def credit_messages(self) -> Messages:
        return Messages(Message.BLANK, Message.BLANK)

    def credit_commits(self, number: int) -> list[PullCommit]:
        return []

    def credit_reviews(self, number: int) -> list[Review]:
        raise AssertionError("with credit off no review is read")

    def credit_account(self, login: str) -> Account:
        raise AssertionError("with credit off no account is read")

    def credit_closes(self, number: int) -> list[FiledIssue]:
        raise AssertionError("with credit off no closing issue is read")

    def credit_issue(self, number: int) -> FiledIssue | None:
        raise AssertionError("with credit off no issue is read")

    def credit_comments(self, number: int) -> list[ThreadComment]:
        raise AssertionError("with credit off no comment is read")

    def credit_labelers(self, number: int, label: str) -> list[Actor | None]:
        raise AssertionError("with credit off no label event is read")

    def credit_permission(self, login: str) -> str:
        raise AssertionError("with credit off no permission is read")


def origin_reader(top: Path, binary: Path, env: Mapping[str, str]) -> OriginReads:
    return OriginReads()


def with_origin_body(args: list[str]) -> list[str]:
    """A merge's args as gh gets them once spec 119 writes its origin: a `--squash` or `--merge`
    with one `--body`, HAND (no body is given in these, BLANK has none); any other as given"""
    flags = merge_flags(args) if args[0] == "pr" else None
    origin = flags is not None and flags.method in ("squash", "merge") and not flags.disable_auto
    return with_body(args, HAND) if origin else list(args)


@dataclass
class Runner:
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> int:
        self.calls.append(list(argv))
        return 0


SHORT = "abc1234"
FULL = "0123456789abcdef0123456789abcdef01234567"
OTHER = "f" * 40


def verdict(label: str = "READY", head: str = FULL, number: int = 7) -> str:
    """pr_gate.py's verdict line, as its render prints it"""
    return f"#{number} {label} state=OPEN mergeable=MERGEABLE base=main head={head} checks=3 green=3 pending=0 failed=0"


@dataclass
class FakeGate:
    """`script pr-gate`'s read, as `shipmill gh` asks it in its own process (spec 055, S-171-40): records
    what it is asked and the env, and answers with the verdicts the output a run of it would print gives,
    under the exit code given; with no verdict and that exit's stderr, it refuses as the read does, and it
    raises what it is given to raise"""

    stdout: str = verdict() + "\n"
    returncode: int = 0
    stderr: str = ""
    raises: OSError | None = None
    calls: list[tuple[pr_gate.Asked, dict[str, str]]] = field(default_factory=list)

    def __call__(self, asked: pr_gate.Asked, env: Mapping[str, str]) -> pr_gate.PrGate:
        self.calls.append((asked, dict(env)))
        if self.raises is not None:
            raise self.raises
        try:
            found = json.loads(as_gate_json(self.stdout, self.returncode))
        except ValueError:
            found = {}
        prs = tuple(pull_verdict(entry) for entry in found.get("prs", ()) if "lines" in entry and entry["lines"])
        said = [str(r["message"]) for r in found.get("refusals") or () if isinstance(r, dict) and "message" in r]
        if not prs and (said or self.returncode == 2):  # the refusals its JSON names, else its stderr
            raise ReleaseError("; ".join(said) or self.stderr.strip().removeprefix("pr_gate: ") or "nothing")
        return pr_gate.PrGate(pr_gate.NAME, cast(pr_gate.Exit, self.returncode), prs)


def pull_verdict(entry: dict[str, Any]) -> pr_gate.PullVerdict:
    """One pull request of the gate's --json object, as its read gives it: a refusal of a code this shipmill
    doesn't know is none it can give"""
    known = {code.value for code in Code}
    refusals = tuple(
        Reported(Code(r["code"]), r.get("rule"), r.get("message", ""), r.get("fix"), Next(r.get("next", "you")))
        for r in entry.get("refusals") or ()
        if r["code"] in known
    )
    state, mergeable, base, head = (str(entry.get(key) or "") for key in ("state", "mergeable", "base", "head"))
    number, word, code = entry["number"], entry["verdict"], entry.get("exit", 0)
    return pr_gate.PullVerdict(number, word, code, state, mergeable, base, head, refusals, tuple(entry["lines"]))


def as_gate_json(stdout: str, returncode: int) -> str:
    """S-154-4: the prose pr_gate.py prints, as its --json object with no refusals, for a merge
    that runs it with --json; stdout naming no verdict line, or already an object, as it is"""
    if stdout.lstrip().startswith("{"):
        return stdout
    prs: list[dict[str, object]] = []
    for line in stdout.splitlines():
        words = line.split()
        if len(words) >= 2 and words[0].startswith("#") and words[0][1:].isdigit():
            fields = dict(word.partition("=")[::2] for word in words[2:])
            entry = {k: fields.get(k) for k in ("state", "mergeable", "base", "head")}
            prs.append({"number": int(words[0][1:]), "verdict": words[1], "exit": returncode, **entry})
            prs[-1].update(refusals=[], lines=[line])
        elif prs and line.startswith("  "):
            lines = prs[-1]["lines"]
            assert isinstance(lines, list)
            lines.append(line)
    if not prs:
        return stdout
    return json.dumps({"ok": returncode == 0, "operation": "pr-gate", "exit": returncode, "prs": prs})


def pinned_to(args: list[str], head: str = FULL) -> list[str]:
    """A merge's args as gh gets them once pr_gate.py read READY at head and they pinned none"""
    return [*args, "--match-head-commit", head] if args[0] == "pr" else [*args, "-f", f"sha={head}"]


def sent_to_gh(args: list[str], head: str = FULL) -> list[str]:
    """A merge's args as gh gets them: pinned to head (S-055-2), with its origin (S-119-7)"""
    return with_origin_body(pinned_to(args, head))


def connected(repo: Repo, tmp_path: Path, config: str = POLICY + WITH_APP) -> Path:
    """The config on origin/HEAD, origin named on GitHub, and the App's key"""
    repo.write(CONFIG, config)
    repo.git.run("add", "-A")
    repo.git.run("commit", "-q", "-m", "connect")
    repo.git.run("push", "-q", "origin", "main")
    repo.git.run("remote", "set-head", "origin", "main")
    repo.git.run("remote", "set-url", "origin", f"https://github.com/{REPO}.git")
    return key_file(tmp_path)


def gh(
    repo: Repo,
    tmp_path: Path,
    key: Path | None,
    args: list[str],
    reader: Reader,
    runner: Runner,
    environ: Mapping[str, str] | None = None,
    api: MintApi | None = None,
    gate: FakeGate | None = None,
    capture: GhCapture | None = None,
) -> int:
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    executable(fakes / "gh", FAKE_GH)
    return main(
        ["--repo", str(repo.root), "gh", *([] if key is None else ["--app-key", str(key)]), *args],
        api=MintApi() if api is None else api,
        signer=FakeSigner(),
        environ={"PATH": f"{fakes}:/usr/bin:/bin", **(environ or {})},
        home=guarded_home(tmp_path / "home"),
        gh_runner=runner,
        merge_reader=reader,
        merge_gate=FakeGate() if gate is None else gate,
        gh_capture=capture,
        credit_reader=origin_reader,
    )


MERGES = [
    ["pr", "merge", "7"],
    ["pr", "merge", "--squash", "--delete-branch", "7"],
    ["pr", "merge", "7", "-d", "--subject", "pr 9", "-b", "8"],
    ["pr", "-R", REPO, "merge", "#7", "--auto"],
    ["pr", "merge", f"--repo={REPO}", "-s", "7"],
    ["pr", "merge", URL],
]
# the merge API's PUT, which shipmill gh refuses before any token with app_id (S-119-9)
API_MERGES = [
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/merge"],
    ["api", "--method", "PUT", f"/repos/{REPO}/pulls/7/merge", "-f", "merge_method=squash"],
    ["api", "-XPUT", "repos/{owner}/{repo}/pulls/7/merge"],
    ["api", "--method=put", f"https://api.github.com/repos/{REPO}/pulls/7/merge"],
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/007/merge"],  # GitHub reads 007 as 7
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/%37/merge"],  # and %37 too
]


@pytest.mark.parametrize("args", MERGES)
def test_s030_13_a_merge_of_a_never_zone_pr_exits_2_without_running_gh(
    repo: Repo, tmp_path: Path, args: list[str]
) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((DIRECTION,))), Runner()
    with pytest.raises(ReleaseError) as raised:  # cli.run prints it and exits 2
        gh(repo, tmp_path, key, args, reader, runner)
    message = str(raised.value)
    assert "#7 in romamo/demo has a never zone (direction: docs/product.md edits the product's direction" in message
    assert "only the maintainer merges it, by hand" in message
    assert runner.calls == []
    assert reader.reads.numbers == [7]
    [env] = reader.envs
    assert (env["GH_TOKEN"], env["GH_REPO"]) == ("token-1", REPO)  # read as the App, in the checkout's repo


@pytest.mark.parametrize("args", MERGES)
def test_s030_13_a_merge_of_a_pr_without_a_never_zone_runs_gh_as_before(
    repo: Repo, tmp_path: Path, args: list[str]
) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((CODE,))), Runner()
    assert gh(repo, tmp_path, key, args, reader, runner) == 0
    [argv] = runner.calls
    assert argv[1:] == sent_to_gh(args)  # pinned to the head pr_gate.py read READY (S-055-2)
    assert reader.reads.numbers == [7]


@pytest.mark.parametrize(("args", "selector"), [(["pr", "merge", "feat/x", "-m"], "feat/x"), (["pr", "merge"], None)])
def test_s030_13_a_branch_or_the_current_branch_is_resolved_by_gh(
    repo: Repo, tmp_path: Path, args: list[str], selector: str | None
) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((DIRECTION,))), Runner()
    with pytest.raises(ReleaseError, match="has a never zone"):
        gh(repo, tmp_path, key, args, reader, runner)
    assert (reader.reads.selectors, reader.reads.numbers, runner.calls) == ([selector], [7], [])


def test_s030_13_the_levels_come_from_origin_head_not_the_working_tree(repo: Repo, tmp_path: Path) -> None:
    key = connected(repo, tmp_path, POLICY + WITH_APP + '\n[decisions]\ndirection = "ask"\n')
    reader, runner = Reader(FakeReads((DIRECTION,))), Runner()
    assert gh(repo, tmp_path, key, ["pr", "merge", "7"], reader, runner) == 0  # direction at ask: no hold here
    repo.write(CONFIG, POLICY + WITH_APP)  # the working tree's own levels don't count
    assert gh(repo, tmp_path, key, ["pr", "merge", "7"], reader, runner) == 0
    assert len(runner.calls) == 2


def test_s030_13_without_origin_head_a_merge_exits_2_naming_the_fix(repo: Repo, tmp_path: Path) -> None:
    key = connected(repo, tmp_path)
    repo.git.run("remote", "set-head", "origin", "--delete")
    reader, runner = Reader(FakeReads((CODE,))), Runner()
    with pytest.raises(ReleaseError) as raised:
        gh(repo, tmp_path, key, ["pr", "merge", "7"], reader, runner)
    assert "origin/HEAD is not set" in str(raised.value)
    assert f"`git -C {repo.root} remote set-head origin --auto`" in str(raised.value)
    assert runner.calls == []


def test_s030_13_a_base_without_the_config_exits_2_naming_the_fix(repo: Repo, tmp_path: Path) -> None:
    key = connected(repo, tmp_path)
    repo.git.run("rm", "-q", CONFIG)
    repo.git.run("commit", "-q", "-m", "drop the config")
    repo.git.run("update-ref", "refs/remotes/origin/main", "HEAD")  # as a fetch would; origin is on GitHub now
    repo.write(CONFIG, POLICY + WITH_APP)  # app_id is read from the working tree, the levels from the base
    reader, runner = Reader(FakeReads((CODE,))), Runner()
    with pytest.raises(ReleaseError) as raised:
        gh(repo, tmp_path, key, ["pr", "merge", "7"], reader, runner)
    message = str(raised.value)
    assert f"origin/HEAD has no {CONFIG}" in message
    assert "land the config on the default branch" in message
    assert f"`git -C {repo.root} fetch origin`" in message
    assert runner.calls == []


@pytest.mark.parametrize("args", [["pr", "merge", "7"]])
def test_s030_13_gh_repo_in_host_form_names_the_checkouts_repo(repo: Repo, tmp_path: Path, args: list[str]) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((CODE,))), Runner()
    assert gh(repo, tmp_path, key, args, reader, runner, {"GH_REPO": f"github.com/{REPO}"}) == 0
    assert [env["GH_REPO"] for env in reader.envs] == [REPO]
    assert len(runner.calls) == 1


def test_s030_13_a_merge_in_another_repo_is_refused(repo: Repo, tmp_path: Path) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((CODE,))), Runner()
    with pytest.raises(ReleaseError, match="merge it from a checkout of other/repo"):
        gh(repo, tmp_path, key, ["pr", "merge", "https://github.com/other/repo/pull/7"], reader, runner)
    assert (runner.calls, reader.reads.numbers) == ([], [])


@pytest.mark.parametrize(
    "args",
    [
        ["pr", "view", "7"],
        ["pr", "comment", "7", "--body", "pr merge 7"],
        ["pr", "create", "--title", "merge", "--body", f"x\n\n{HAND}"],
        ["api", f"repos/{REPO}/pulls/7/merge"],
        ["api", "-X", "GET", f"repos/{REPO}/pulls/7/merge"],
        ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/requested_reviewers"],
        ["issue", "comment", "7", "--body", "merge"],
    ],
)
def test_s030_13_other_gh_calls_read_nothing(repo: Repo, tmp_path: Path, args: list[str]) -> None:
    key = connected(repo, tmp_path)
    reader, runner, gate = Reader(FakeReads((DIRECTION,))), Runner(), FakeGate()
    assert gh(repo, tmp_path, key, args, reader, runner, gate=gate) == 0
    assert (reader.envs, gate.calls) == ([], [])
    # a create gets its body marked (spec 050), and nothing else changes
    assert [argv[1:] for argv in runner.calls] == [sent(args) if "--body" in args else args]


@pytest.mark.parametrize(
    ("args", "merge"),
    [
        (["pr", "merge", "-t", "merge", "12"], Merge("gh pr merge", 12, None, None)),
        (["pr", "merge", "-tmerge", "12"], Merge("gh pr merge", 12, None, None)),
        (["pr", "merge", "--", "12"], Merge("gh pr merge", 12, None, None)),
        (["pr", "merge", "--body-file", "b.md", "x"], Merge("gh pr merge", None, "x", None)),
        (["pr", "merge", "-R", "a/b"], Merge("gh pr merge", None, None, "a/b")),
        (["api", "-X", "PUT", "repos/{owner}/b/pulls/3/merge"], Merge("gh api -X PUT .../merge", 3, None, "{owner}/b")),
        (["api", "-X", "PUT", "-X", "GET", "repos/a/b/pulls/3/merge"], None),  # the last method counts
        (["api", "-H", "-X", "PUT", "repos/a/b/pulls/3/merge"], None),  # -X is -H's value; the method is PUT's
        (["pr", "-R", "merge", "view", "3"], None),  # -R's value is `merge`
        ([], None),
    ],
)
def test_s030_13_merge_of_reads_the_arguments_as_gh_does(args: list[str], merge: Merge | None) -> None:
    assert merge_of(args) == merge


def test_s030_13_a_placeholder_is_filled_from_the_default_repo() -> None:
    merge = merge_of(["api", "-X", "PUT", "repos/{owner}/{repo}/pulls/3/merge"])
    assert merge is not None and merge.target("a/b") == "a/b"
    assert Merge("x", 3, None, "{owner}/c").target("a/b") == "a/c"
    assert Merge("x", 3, None, None).target("a/b") == "a/b"


@pytest.mark.parametrize("args", MERGES)
@pytest.mark.parametrize("label", ["needs-decision", "Needs-Decision"])
def test_s030_23_a_merge_of_a_pr_labelled_needs_decision_exits_2_without_running_gh(
    repo: Repo, tmp_path: Path, args: list[str], label: str
) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((CODE,), labels=("bug", label))), Runner()
    with pytest.raises(ReleaseError) as raised:  # cli.run prints it and exits 2
        gh(repo, tmp_path, key, args, reader, runner)
    message = str(raised.value)
    assert "is refused: #7 in romamo/demo is labelled needs-decision" in message
    assert "answer its question and remove the label first" in message
    assert runner.calls == []
    assert reader.reads.numbers == [7]


@pytest.mark.parametrize("args", MERGES)
def test_s030_23_a_merge_of_a_pr_with_other_labels_runs_gh_as_before(
    repo: Repo, tmp_path: Path, args: list[str]
) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((CODE,), labels=("bug", "decided", "needs-decision-later"))), Runner()
    assert gh(repo, tmp_path, key, args, reader, runner) == 0
    [argv] = runner.calls
    assert argv[1:] == sent_to_gh(args)


SHORT_HEADS = [
    ["pr", "merge", "7", "--squash", "--match-head-commit", SHORT],
    ["pr", "merge", "7", f"--match-head-commit={SHORT}"],
    ["pr", "merge", "--match-head-commit", FULL, "--match-head-commit", SHORT, "7"],  # each value is checked
    ["pr", "merge", "7", "--match-head-commit", FULL + "0"],
    ["pr", "merge", "7", "--match-head-commit", "g" * 40],
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/merge", "-f", f"sha={SHORT}"],
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/merge", f"--raw-field=sha={SHORT}"],
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/merge", "-F", f"sha={SHORT}"],
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/merge", "--field", f"sha={SHORT}"],
]


@pytest.mark.parametrize("args", SHORT_HEADS)
def test_s030_24_a_merge_with_a_short_head_sha_exits_2_before_any_token(
    repo: Repo, tmp_path: Path, args: list[str]
) -> None:
    key = connected(repo, tmp_path)
    reader, runner, api = Reader(FakeReads((CODE,))), Runner(), MintApi()
    with pytest.raises(ReleaseError) as raised:  # cli.run prints it and exits 2
        gh(repo, tmp_path, key, args, reader, runner, api=api)
    message = str(raised.value)
    assert "is refused: GitHub matches the head commit only by its full 40-character SHA, got " in message
    assert "`gh pr view 7 --json headRefOid -q .headRefOid` prints it" in message
    assert (runner.calls, reader.envs, api.posts) == ([], [], [])  # no read, no token, no gh


def test_s030_24_the_refusal_names_the_value_and_the_branch(repo: Repo, tmp_path: Path) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((CODE,))), Runner()
    with pytest.raises(ReleaseError) as raised:
        gh(repo, tmp_path, key, ["pr", "merge", "feat/x", "--match-head-commit", SHORT], reader, runner)
    assert f"got '{SHORT}'" in str(raised.value)
    assert "`gh pr view feat/x --json headRefOid -q .headRefOid`" in str(raised.value)


def test_s030_24_a_short_head_sha_is_refused_as_the_host_too(repo: Repo, tmp_path: Path) -> None:
    connected(repo, tmp_path, POLICY + HOST_IDENTITY)
    reader, runner = Reader(FakeReads((CODE,))), Runner()
    with pytest.raises(ReleaseError, match="full 40-character SHA"):
        gh(repo, tmp_path, None, ["pr", "merge", "7", "--match-head-commit", SHORT], reader, runner)
    assert runner.calls == []
    assert gh(repo, tmp_path, None, ["pr", "merge", "7", "--match-head-commit", FULL], reader, runner) == 0
    assert [argv[1:] for argv in runner.calls] == [["pr", "merge", "7", "--match-head-commit", FULL]]


@pytest.mark.parametrize(
    "args",
    [
        ["pr", "merge", "7", "--squash", "--match-head-commit", FULL],
        ["pr", "merge", "7", f"--match-head-commit={FULL.upper()}"],
        ["pr", "view", "7", "--json", "headRefOid"],
    ],
)
def test_s030_24_a_full_head_sha_or_none_runs_gh_as_before(repo: Repo, tmp_path: Path, args: list[str]) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((CODE,))), Runner()
    assert gh(repo, tmp_path, key, args, reader, runner) == 0
    [argv] = runner.calls
    assert argv[1:] == with_origin_body(args)  # a squash gets its origin (S-119-7)
