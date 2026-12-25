"""#3589: every form of a merge but `gh pr merge`, and every direct write to a branch that takes changes only
by a merge, is refused before any token; a read and any other write goes to gh as given. No test reaches the
network: gh is a stand-in, GitHub MintApi"""

import io
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill.app_gh import body_reader
from shipmill.errors import ReleaseError
from shipmill.forge import gh_landing

from .conftest import POLICY, Repo
from .test_app import REPO
from .test_app_gh_merge import CODE, WITH_APP, FakeReads, Reader, Runner, connected, gh
from .test_app_token import MintApi

R = f"repos/{REPO}"
MERGE = "mutation { mergePullRequest(input: {pullRequestId: $id}) { clientMutationId } }"


def held(args: Sequence[str], default: str | None = REPO, main: str | None = "main") -> str:
    """What `hold` refuses args with; "" when it lets them through"""
    try:
        gh_landing.hold(
            args, default, lambda repo: main if repo == REPO else None, body_reader(io.StringIO('{"base": "dev"}'))
        )
    except ReleaseError as exc:
        assert "gh pr merge <number>`" in str(exc)  # every refusal names the way to merge
        return str(exc)
    return ""


def graphql(query: str) -> list[str]:
    return ["api", "graphql", "-f", f"query={query}"]


MERGES = {
    "in capitals": ["api", "-X", "PUT", f"REPOS/{REPO}/Pulls/7/MERGE"],
    "by the repo's id": ["api", "-X", "PUT", "repositories/1/pulls/7/merge"],
    "by post": ["api", "-X", "POST", f"{R}/pulls/7/merge"],
    "by a field alone": ["api", f"{R}/pulls/7/merge", "-f", "merge_method=squash"],
    "by a body alone": ["api", f"{R}/pulls/7/merge", "--input", "x.json"],
    "encoded twice": ["api", "-X", "PUT", f"{R}/pulls/7/%256Derge"],
    "an encoded word": ["api", "-X", "PUT", f"{R}/pulls/7/%6Derge"],
    "an encoded slash": ["api", "-X", "PUT", f"{R}/pulls%2F7%2Fmerge"],
    "empty parts": ["api", "-X", "PUT", f"//{R}//pulls/7//merge//"],
    "dot parts": ["api", "-X", "PUT", f"{R}/pulls/8/../7/./merge"],
    "another host form": ["api", "-X", "PUT", f"https://api.github.com:443/{R}/pulls/7/merge"],
    "a format": ["api", "-X", "PUT", f"{R}/pulls/7/merge.json"],
    "a query": ["api", "-X", "PUT", f"{R}/pulls/7/merge?merge_method=squash"],
    "graphql": graphql(MERGE),
    "graphql, an alias": graphql(MERGE.replace("merge", "viewer: merge", 1)),
    "graphql, a named operation": graphql(
        MERGE.replace("mutation", "query A { viewer { login } } mutation B($id: ID!)")
    ),
    "graphql, a fragment": graphql(
        "mutation { ...F } fragment F on Mutation { mergePullRequest(input: {}) { clientMutationId } }"
    ),
    "graphql, a comment before it": graphql('# "\n' + MERGE),
    "graphql, a string before it": graphql('mutation { a: addStar(input: {clientMutationId: "#"}) { x } ' + MERGE[11:]),
    "graphql, a block string before it": graphql(
        'mutation { a: addStar(input: {clientMutationId: """ " """}) { x } ' + MERGE[11:].replace("$id", '"m"')
    ),
    "graphql, auto-merge": graphql("mutation { enablePullRequestAutoMerge(input: {}) { clientMutationId } }"),
    "graphql, the queue": graphql("mutation { enqueuePullRequest(input: {}) { clientMutationId } }"),
    "graphql, by its url": ["api", "https://api.github.com/graphql", "-f", f"query={MERGE}"],
    "graphql, in capitals": ["api", "/GraphQL/", "-f", f"query={MERGE}"],
}


@pytest.mark.parametrize("args", MERGES.values(), ids=MERGES)
def test_3589_a_merge_in_any_other_form_is_refused_naming_gh_pr_merge(args: list[str]) -> None:
    assert "an agent's merge passes the merge's checks; run" in held(args)


BRANCHES = ["main", "Main", "release/1.4", "refs/heads/main", "heads/main"]


@pytest.mark.parametrize("branch", BRANCHES)
@pytest.mark.parametrize(
    "args",
    [
        ["api", f"{R}/merges", "-f", "base={}", "-f", "head=x"],
        ["api", f"{R}/merges?base={{}}", "-f", "head=x"],
        ["api", f"{R}/merge-upstream", "-f", "branch={}"],
        ["api", "-X", "PUT", f"{R}/contents/a.md", "-f", "message=m", "-f", "branch={}"],
        ["api", "-X", "DELETE", f"{R}/contents/a.md", "-f", "sha=1", "-f", "branch={}"],
        ["api", "-X", "PUT", f"{R}/contents/a.md", "-f", "branch=x", "-f", "branch={}"],
        ["api", f"{R}/branches/x/rename", "-f", "new_name={}"],
        ["repo", "sync", REPO, "--branch", "{}"],
        ["repo", "sync", REPO, "-b={}", "--force"],
    ],
    ids=["merges", "a query", "upstream", "a file", "a deleted file", "the last one", "a rename", "sync", "sync -b"],
)
def test_3589_a_direct_write_to_a_branch_that_takes_merges_is_refused(args: list[str], branch: str) -> None:
    assert "which takes changes only by a merge" in held([arg.replace("{}", branch) for arg in args])
    assert held([arg.replace("{}", "feat/x") for arg in args]) == ""  # and any other branch is written


@pytest.mark.parametrize("branch", ["main", "release/1.4"])
@pytest.mark.parametrize("path", ["git/refs/heads/{}", "git/ref/heads/{}", "GIT/refs/Heads/{}"])
def test_3589_a_moved_ref_is_held_by_its_branch(path: str, branch: str) -> None:
    move = ["api", "-X", "PATCH", f"{R}/{path}", "-f", "sha=1"]
    assert "which takes changes only by a merge" in held([arg.replace("{}", branch) for arg in move])
    assert held([arg.replace("{}", "feat/x") for arg in move]) == ""
    assert "which takes changes only by a merge" in held(["api", "-X", "DELETE", f"{R}/{path.replace('{}', branch)}"])
    made = ["api", f"{R}/git/refs", "-f", "sha=1", "-f"]
    assert "which takes changes only by a merge" in held([*made, f"ref=refs/heads/{branch}"])
    assert held([*made, "ref=refs/heads/feat/x"]) == held([*made, "ref=refs/tags/v1"]) == ""


@pytest.mark.parametrize("path", ["contents/a.md", "merge-upstream"])
def test_3589_a_write_naming_no_branch_goes_to_the_default_one(path: str) -> None:
    assert "it writes to the default branch" in held(["api", "-X", "PUT", f"{R}/{path}", "-f", "message=m"])


def test_3589_a_body_from_a_file_is_read(tmp_path: Path) -> None:
    body = tmp_path / "body.json"
    put = ["api", "-X", "PUT", f"{R}/contents/a.md", "--input", str(body)]
    for text, said in {
        '{"branch": "main"}': "which takes changes only by a merge",
        '{"br\\u0061nch": "main"}': "which takes changes only by a merge",
        "{}": "it writes to the default branch",
        '{"branch": ["main"]}': "can't tell the branch it writes",
        "branch=main": "can't tell the JSON object",
        '["main"]': "can't tell the JSON object",
    }.items():
        body.write_text(text, encoding="utf-8")
        assert said in held(put), text
    body.write_text('{"branch": "feat/x"}', encoding="utf-8")
    assert held(put) == ""
    query = ["api", "graphql", "--input", str(body)]
    escaped = json.dumps({"query": MERGE}).replace("mergePull", "m\\u0065rgePull")
    for text in (json.dumps({"query": MERGE}), escaped, escaped[:-1] + ', "query": "{ viewer { login } }"}'):
        body.write_text(text, encoding="utf-8")
        assert "with mergePullRequest is refused" in held(query), text
    body.write_text(json.dumps([{"query": MERGE}]), encoding="utf-8")
    with pytest.raises(ReleaseError, match="holds no JSON object"):
        gh_landing.hold(query, REPO, lambda _: "main", body_reader(io.StringIO()))
    saved = tmp_path / "q.graphql"
    saved.write_text(MERGE, encoding="utf-8")
    assert "with mergePullRequest is refused" in held(["api", "graphql", "-F", f"query=@{saved}"])


UNREAD = {
    "a method in a header": ["api", f"{R}/pulls/7/merge", "-H", "X-HTTP-Method-Override: PUT"],
    "a branch from a file": ["api", "-X", "PUT", f"{R}/contents/a.md", "-F", "branch=@b"],
    "a branch gh fills in": ["api", "-X", "PUT", f"{R}/contents/a.md", "-F", "branch={branch}"],
    "a ref gh fills in": ["api", "-X", "PATCH", f"{R}/git/refs/heads/{{branch}}", "-f", "sha=1"],
    "no ref named": ["api", f"{R}/git/refs", "-f", "sha=1"],
    "a branch in a list": ["api", "-X", "PUT", f"{R}/contents/a.md", "-f", "branch[]=main"],
    "a body on stdin": ["api", f"{R}/merges", "--input", "-"],
    "another repo's branch": ["api", "-X", "PUT", "repos/other/repo/contents/a.md", "-f", "branch=dev"],
    "a repo by its id": ["api", "-X", "PUT", "repositories/1/contents/a.md", "-f", "branch=dev"],
    "a commit by graphql": graphql("mutation { createCommitOnBranch(input: {}) { clientMutationId } }"),
    "a merged branch by graphql": graphql("mutation { mergeBranch(input: {}) { clientMutationId } }"),
    "a ref by graphql": graphql("mutation { updateRef(input: {}) { clientMutationId } }"),
    "refs by graphql": graphql("mutation { updateRefs(input: {}) { clientMutationId } }"),
    "a new ref by graphql": graphql("mutation { createRef(input: {}) { clientMutationId } }"),
    "a query in graphql's endpoint": ["api", "graphql?query=mutation", "-f", "x=y"],
    "an alias": ["land", "7"],
    "an alias of a group": ["pr", "land", "7"],
    "an extension": ["extension", "exec", "land", "7"],
    "a flag before the command": ["-R", REPO, "pr", "merge", "7"],
    "a flag before the subcommand": ["pr", "-sb", "merge", "view", "7"],
}


@pytest.mark.parametrize("args", UNREAD.values(), ids=UNREAD)
def test_3589_what_cant_be_read_for_certain_is_refused(args: list[str]) -> None:
    assert "shipmill gh can't tell" in held(args)


def test_3589_an_unset_origin_head_holds_every_branch() -> None:
    assert "is that repo's default branch" in held(["api", f"{R}/merges", "-f", "base=dev"], main=None)


# calls recorded from the skills, the docs and shipmill's own reads, and other writes
PASS = {
    "a query": graphql("{ viewer { login } }"),
    "a query's own name for a field": graphql("{ mergePullRequest: viewer { login } }"),
    "a query with variables": [
        *graphql("query($n: Int!) { repository { pullRequest(number: $n) { id } } }"),
        "-F",
        "n=7",
    ],
    "the queue read": graphql(
        "{ repository { mergeQueue { id } pullRequest(number: 7) { autoMergeRequest { mergeMethod } } } }"
    ),
    "a search for the words": graphql('{ search(query: "mutation mergePullRequest", type: ISSUE) { issueCount } }'),
    "the schema's words": graphql('{ __type(name: "Mutation") { fields { name } } } # mutation mergePullRequest'),
    "paginated": [*graphql("query($endCursor: String) { viewer { login } }"), "--paginate", "--jq", ".data"],
    "a label by graphql": graphql("mutation { addLabelsToLabelable(input: {}) { clientMutationId } }"),
    "a blocker by graphql": graphql("mutation { addBlockedBy(input: {}) { issue { id } } }"),
    "a note with the words": graphql('mutation { addStar(input: {clientMutationId: "mergePullRequest"}) { x } }'),
    "whether it merged": ["api", f"{R}/pulls/7/merge"],
    "whether it merged, by get": ["api", "-X", "GET", f"{R}/pulls/7/merge", "-f", "x=y"],
    "a branch's file": ["api", f"{R}/contents/a.md?ref=main"],
    "a ref": ["api", f"{R}/git/ref/heads/main"],
    "a deleted branch": ["api", "-X", "DELETE", f"{R}/git/refs/heads/feat/x"],
    "a claim's ref": ["api", "-X", "PATCH", f"{R}/git/refs/shipmill/claims/7", "-f", "sha=1"],
    "a comment": ["api", f"{R}/issues/7/comments", "-f", "body=repos/o/r/pulls/7/merge"],
    "a label with a space": ["api", "-X", "DELETE", f"{R}/issues/7/labels/help%20wanted"],
    "reviewers": ["api", f"{R}/pulls/7/requested_reviewers", "-f", "reviewers[]=x"],
    "the head brought up to date": ["api", "-X", "PUT", f"{R}/pulls/7/update-branch"],
    "an environment's branches": ["api", f"{R}/environments/pypi/deployment-branch-policies", "-f", "name=v*"],
    "a ruleset on stdin": ["api", f"{R}/rulesets", "--input", "-"],
    "a dispatch": ["api", f"{R}/actions/workflows/ci.yml/dispatches", "-f", "ref=main"],
    "a header": ["api", f"{R}/issues", "-H", "Accept: application/vnd.github+json"],
    "a user's endpoint": ["api", "user/starred/o/r", "-X", "PUT"],
    "view": ["pr", "view", "7", "--json", "title"],
    "view, its repo first": ["pr", "-R", REPO, "view", "7"],
    "list": ["issue", "ls"],
    "create": ["pr", "new", "--title", "merge", "--body", "x"],
    "run": ["run", "rerun", "1"],
    "sync the checkout": ["repo", "sync"],
    "help": ["pr", "--help"],
    "version": ["--version"],
    "status": ["status"],
}


@pytest.mark.parametrize("args", PASS.values(), ids=PASS)
def test_3589_a_read_and_any_other_write_is_not_held(args: list[str]) -> None:
    assert held(args) == ""


@pytest.mark.parametrize(
    "args",
    [
        MERGES["graphql"],
        MERGES["in capitals"],
        ["api", f"{R}/merges", "-f", "base=main"],
        UNREAD["an alias"],
        UNREAD["another repo's branch"],
    ],
    ids=["graphql", "api", "a branch", "an alias", "another repo"],
)
def test_3589_as_the_app_it_is_refused_before_any_token(repo: Repo, tmp_path: Path, args: list[str]) -> None:
    key = connected(repo, tmp_path, POLICY + WITH_APP)
    reader, runner, api = Reader(FakeReads((CODE,))), Runner(), MintApi()
    with pytest.raises(ReleaseError, match="gh pr merge"):  # cli.run prints it and exits 2
        gh(repo, tmp_path, key, args, reader, runner, api=api)
    assert (runner.calls, reader.envs, api.posts) == ([], [], [])


@pytest.mark.parametrize(
    "args",
    [PASS["a query"], PASS["whether it merged"], ["api", f"{R}/merges", "-f", "base=dev", "-f", "head=x"]],
    ids=["a query", "a read", "another branch"],
)
def test_3589_as_the_app_every_other_call_reaches_gh_as_given(repo: Repo, tmp_path: Path, args: list[str]) -> None:
    key, runner = connected(repo, tmp_path, POLICY + WITH_APP), Runner()
    assert gh(repo, tmp_path, key, args, Reader(FakeReads((CODE,))), runner) == 0
    assert [argv[1:] for argv in runner.calls] == [args]


@pytest.mark.parametrize(
    "args",
    [MERGES["graphql"], ["api", f"{R}/merges", "-f", "base=main"], UNREAD["an alias"]],
    ids=["graphql", "a branch", "an alias"],
)
def test_3589_a_repo_whose_merges_are_not_held_sees_no_new_refusal(repo: Repo, tmp_path: Path, args: list[str]) -> None:
    connected(repo, tmp_path, POLICY + '\n[agents]\nprompt = "x"\nidentity = "host"\n')  # its merges run no gate
    runner = Runner()
    assert gh(repo, tmp_path, None, args, Reader(FakeReads((CODE,))), runner) == 0
    assert [argv[1:] for argv in runner.calls] == [args]
