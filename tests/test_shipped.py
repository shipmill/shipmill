"""`shipmill script shipped`: which closed issues a release fixed, read and reported, never commented on
(D-69, #921, S-169-20), without gh"""

import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import script_shipped
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.closing import Commit, named_issues, pull_closes
from shipmill.domain.release.shipped import own_range, stage_of
from shipmill.forge import shipped_reads as reads
from shipmill.host.git import Git

from .moved_commands import Run, help_of, moved, refusal

WORDS = ("script", "shipped")
DEMO = RepoName("me/demo")


def closed(number: int = 5) -> dict[str, Any]:
    """A closed issue as the command reads it"""
    return {"state": "CLOSED", "title": "a fix", "url": f"https://github.com/me/demo/issues/{number}"}


def variables(cmd: list[str]) -> dict[str, str]:
    """A gh api graphql call's -f and -F fields but the query"""
    pairs = (cmd[i + 1].partition("=") for i, a in enumerate(cmd) if a in ("-f", "-F"))
    return {k: v for k, _, v in pairs if k != "query"}


class Forge:
    """A fake gh answering the command's aliased GraphQL reads as GitHub does, recording each call:
    prs by commit, issues by number (a number not among them resolves to nothing, as GitHub
    answers: null data and a NOT_FOUND error)"""

    def __init__(
        self, prs: dict[str, list[dict[str, Any]]] | None = None, issues: dict[int, dict[str, Any]] | None = None
    ) -> None:
        self.prs = prs or {}
        self.issues = issues or {}
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        assert cmd[:3] == ["gh", "api", "graphql"], cmd  # reads only: nothing is written
        repository: dict[str, Any] = {}
        errors = []
        for key, value in variables(cmd).items():
            if re.fullmatch(r"o\d+", key):
                repository[f"c{key[1:]}"] = {"associatedPullRequests": {"nodes": self.prs.get(value, [])}}
            elif re.fullmatch(r"n\d+", key):
                alias, number = f"i{key[1:]}", int(value)
                if number not in self.issues:
                    repository[alias] = None
                    errors.append({"type": "NOT_FOUND", "path": ["repository", alias], "message": f"no {number}"})
                elif "/pull/" in self.issues[number]["url"]:
                    repository[alias] = {"url": self.issues[number]["url"]}
                else:
                    repository[alias] = self.issues[number]
        out: dict[str, Any] = {"data": {"repository": repository}}
        said = json.dumps({**out, "errors": errors} if errors else out)
        return subprocess.CompletedProcess(cmd, 1 if errors else 0, said, "gh: not found" if errors else "")


def collect(commits: list[Commit], gh: Forge) -> dict[int, tuple[str, ...]]:
    """The issues the commits close, their pull requests read from the forge"""
    return named_issues(DEMO.value, commits, reads.pulls_of(DEMO, [c.sha for c in commits], gh))


def pr(
    body: str, title: str = "a change", links: tuple[tuple[int, str], ...] = (), merged: bool = True
) -> dict[str, Any]:
    nodes = [{"number": n, "repository": {"nameWithOwner": r}} for n, r in links]
    return {
        "number": 9,
        "title": title,
        "body": body,
        "mergedAt": "2026-10-01T00:00:00Z" if merged else None,
        "closingIssuesReferences": {"nodes": nodes},
    }


def test_s160_23_a_bodys_keyword_names_nothing_and_the_titles_does() -> None:
    """spec 160 E5: a merged PR closes by GitHub's closing references and its title, the squash
    commit's subject (D-96); a body's keyword counts only as GitHub links it"""
    body = "\n".join(
        [
            'It quotes the bug ("... Closes #424.") mid-line, and `Fixes #425` too',
            "`Closes #426` in backticks at the start of a line",
            "> Closes #427, a quote",
            "```",
            "Fixes #428",
            "```",
            "Fixes #5",
            "- Closes #6",
            "resolves: #7",
        ]
    )
    found = pull_closes("me/demo", pr(body, "Fix the thing (fixes #11, not `fixes #12`)"))
    assert found == {11}
    linked = pr(body, "Fix the thing", links=((5, "me/demo"), (6, "me/demo")))
    assert pull_closes("me/demo", linked) == {5, 6}


def test_368_github_s_closing_links_count_only_in_the_repo() -> None:
    links = ((13, "me/demo"), (14, "Me/Demo"), (15, "other/repo"))
    assert pull_closes("me/demo", pr("no keyword here", links=links)) == {13, 14}


def test_368_collect_reads_commit_trailers_and_merged_prs_once() -> None:
    prs = [
        pr('quotes ("Closes #424.")\nFixes #5', links=((5, "me/demo"),)),
        {**pr("Fixes #8", merged=False), "number": 10},
    ]
    gh = Forge(prs={"a" * 40: prs, "b" * 40: prs})
    pairs = [Commit("a" * 40, "a change\n\nFixes #3\nsee Fixes #4 mid-line"), Commit("b" * 40, "a second")]
    assert collect(pairs, gh) == {3: ("aaaaaaa",), 5: ("PR #9",)}
    (call,) = gh.calls
    assert call[:3] == ["gh", "api", "graphql"]
    assert f"o1={'b' * 40}" in call


def test_368_an_unresolvable_number_is_skipped_and_the_rest_still_reported() -> None:
    gh = Forge(issues={500: closed(500)})  # 424 resolves to nothing: null, and GitHub's NOT_FOUND
    found = script_shipped.report(DEMO, {424: ("PR #365",), 500: ("abc1234",)}, "v1.2.0", "stable", gh)
    assert found.notes == ("#424 [PR #365] is no issue or pull request of me/demo, skipped",)
    assert [(i.number, i.title, i.source) for i in found.fixed] == [(500, "a fix", ("abc1234",))]


def answer(errors: list[dict[str, Any]], data: dict[str, Any] | None = None) -> str:
    return json.dumps({"data": {"repository": {"i0": None}} if data is None else data, "errors": errors})


MISSING_I0 = {"type": "NOT_FOUND", "path": ["repository", "i0"], "message": "Could not resolve to an issue"}


@pytest.mark.parametrize(
    ("stdout", "skipped"),
    [
        (answer([MISSING_I0]), True),
        (answer([MISSING_I0, {"type": "RATE_LIMITED", "message": "slow down"}]), False),
        (json.dumps({"data": None, "errors": [MISSING_I0]}), False),  # no data at all
        (json.dumps({"message": "Bad credentials"}), False),
        ("", False),  # no answer at all: a network failure
    ],
)
def test_368_only_graphql_s_not_found_answer_passes_a_failed_gh(stdout: str, skipped: bool) -> None:
    def gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, stdout, "gh: it failed")

    if skipped:
        assert reads.issues_of(DEMO, [424], gh) == {424: None}
    else:
        with pytest.raises(ShipmillError, match="gh api graphql...: gh: it failed"):
            reads.issues_of(DEMO, [424], gh)


@pytest.mark.parametrize(
    "error",
    [
        {**MISSING_I0, "path": ["repository"]},  # the repository itself: never a skip
        {**MISSING_I0, "path": ["repository", "i7"]},  # an alias the query didn't ask for
        {**MISSING_I0, "type": "FORBIDDEN"},
        {"message": "Something went wrong"},
    ],
)
def test_368_any_other_graphql_error_stops_the_whole_batch(error: dict[str, Any]) -> None:
    def gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, answer([error]), "")

    with pytest.raises(ShipmillError, match="^gh api graphql..."):
        reads.issues_of(DEMO, [424], gh)


def test_368_a_numeric_repo_name_reaches_graphql_as_a_string() -> None:
    # gh's -F turns "2048" into a number, and GraphQL refuses it for String!; -f keeps it a string
    gh = Forge()
    reads.pulls_of(RepoName("1984/2048"), ["1" * 40], gh)
    reads.issues_of(RepoName("1984/2048"), [5], gh)
    flags = [{c[i + 1].partition("=")[0]: a for i, a in enumerate(c) if a in ("-f", "-F")} for c in gh.calls]
    assert flags == [
        {"query": "-f", "owner": "-f", "name": "-f", "o0": "-f"},
        {"query": "-f", "owner": "-f", "name": "-f", "n0": "-F"},  # an issue number is GraphQL's Int!
    ]


# -- #754: the reads batched in aliased GraphQL queries


def test_754_120_commits_are_read_in_ceil_120_over_the_batch_queries() -> None:
    shas = [f"{i:040x}" for i in range(120)]
    linked = pr("Fixes #5", links=((5, "me/demo"),))
    gh = Forge(prs={shas[77]: [linked]})
    assert collect([Commit(sha, "a change") for sha in shas], gh) == {5: ("PR #9",)}
    assert len(gh.calls) == math.ceil(120 / reads.COMMITS_PER_QUERY) > 1
    asked = [v for call in gh.calls for k, v in variables(call).items() if re.fullmatch(r"o\d+", k)]
    assert asked == shas  # each commit once, in order
    assert all("$o0: GitObjectID!" in call[4] for call in gh.calls)


def test_754_the_issues_are_read_in_one_query() -> None:
    issues = {
        5: closed(5),
        6: closed(6),
        7: {**closed(7), "state": "OPEN"},
        8: {**closed(8), "url": "https://github.com/me/demo/pull/8"},  # a pull request: skipped silently
    }
    gh = Forge(issues=issues)
    named = {5: ("a",), 6: ("PR #3", "b"), 7: ("c",), 8: ("d",), 9: ("e",)}
    found = script_shipped.report(DEMO, named, "v1.2.0", "stable", gh)
    assert [(i.number, i.source) for i in found.fixed] == [(5, ("a",)), (6, ("PR #3", "b"))]
    assert [(i.number, i.source) for i in found.open] == [(7, ("c",))]
    assert found.notes == ("#9 [e] is no issue or pull request of me/demo, skipped",)
    assert len(gh.calls) == 1


def test_754_more_issues_than_a_query_takes_are_read_in_batches() -> None:
    numbers = list(range(1, 2 * reads.ISSUES_PER_QUERY + 2))
    gh = Forge(issues={n: closed(n) for n in numbers})
    found = reads.issues_of(DEMO, numbers, gh)
    assert sorted(found) == numbers and all(v is not None and v["state"] == "CLOSED" for v in found.values())
    assert len(gh.calls) == 3


def test_754_an_empty_range_makes_no_call() -> None:
    gh = Forge()
    assert collect([], gh) == {}
    assert script_shipped.report(DEMO, {}, "v1.2.0", "stable", gh).fixed == ()
    assert gh.calls == []


def test_754_each_query_stays_well_under_github_s_node_limit() -> None:
    per_commit = reads.PRS_READ + reads.PRS_READ * reads.CLOSERS_READ
    assert reads.COMMITS_PER_QUERY * per_commit <= 500_000 // 5  # GitHub's node limit
    assert f"associatedPullRequests(first: {reads.PRS_READ})" in reads.PULL_FIELDS
    assert f"closingIssuesReferences(first: {reads.CLOSERS_READ})" in reads.PULL_FIELDS
    assert "comments" not in reads.ISSUE_FIELDS  # D-69: no notice is looked for, so no comment is read


def test_754_a_commit_github_does_not_have_stops_the_run() -> None:
    def gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        data: dict[str, Any] = {"repository": {"c0": {"associatedPullRequests": {"nodes": []}}, "c1": None}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"data": data}), "")

    with pytest.raises(ShipmillError, match=f"^me/demo has no commit {'b' * 40}$"):
        reads.pulls_of(DEMO, ["a" * 40, "b" * 40], gh)


# -- S-021-9 (D-69, #921): the link from an issue to its release, as machine output


def records(repo: Path, tag: str, *args: str) -> list[dict[str, Any]]:
    """The fixed issues `--json` lists for v1.0.0..tag, whose commit closes #5 (closed, named by its
    commit and a pull request), #6 (open) and #7 (a pull request)"""
    git(repo, "commit", "-q", "--allow-empty", "-m", "Fix them\n\nFixes #5\nFixes #6\nFixes #7")
    sha = git(repo, "rev-parse", "HEAD")
    git(repo, "tag", tag)
    git(repo, "push", "-q", "--tags", "origin", "HEAD")
    issues = {
        5: closed(5),
        6: {**closed(6), "state": "OPEN"},
        7: {**closed(7), "url": "https://github.com/me/demo/pull/7"},
    }
    gh = Forge(prs={sha: [{**pr("", links=((5, "me/demo"),)), "number": 12}]}, issues=issues)
    command: dict[tuple[str, ...], Run] = {WORDS: lambda argv: script_shipped.run(argv, gh)}
    done = moved(command, ["--repo", str(repo), *WORDS, "me/demo", "v1.0.0", tag, "--json", *args])
    answer = json.loads(done.out)
    assert (done.code, answer["ok"], answer["tag"]) == (0, True, tag)
    assert [(i["number"], i["source"]) for i in answer["open"]] == [(6, [sha[:7]])] and answer["notes"] == []
    assert [i["source"] for i in answer["fixed"]] == [sorted(["PR #12", sha[:7]])]
    return [{k: v for k, v in i.items() if k != "source"} for i in answer["fixed"]]


@pytest.fixture
def released(tmp_path: Path) -> Path:
    """A clone whose origin has v1.0.0"""
    git(tmp_path, "init", "-q", "--bare", "origin.git")
    git(tmp_path, "clone", "-q", "origin.git", "demo")
    git(tmp_path / "demo", "commit", "-q", "--allow-empty", "-m", "start")
    git(tmp_path / "demo", "tag", "v1.0.0")
    return tmp_path / "demo"


@pytest.mark.parametrize(
    ("tag", "stage"),
    [("v1.2.0", "stable"), ("v1.2.0rc1", "pre-release"), ("v1.3.0.dev2", "pre-release"), ("nightly", "stable")],
)
def test_s021_9_json_prints_one_record_per_closed_issue_with_its_stage(released: Path, tag: str, stage: str) -> None:
    assert stage_of(tag) == stage
    assert records(released, tag) == [{"number": 5, "tag": tag, "stage": stage, "title": "a fix"}]


def test_s021_9_a_deployment_s_records_carry_the_environment_as_their_stage(released: Path) -> None:
    found = records(released, "v1.2.0", "--environment", "staging")
    assert found == [{"number": 5, "tag": "v1.2.0", "stage": "staging", "title": "a fix"}]


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def stamp(repo: Path, base: str, tag: str) -> None:
    """A release as shipmill cuts it: a stamp commit off main whose first parent is base"""
    git(repo, "checkout", "-q", "--detach", base)
    git(repo, "commit", "-q", "--allow-empty", "-m", f"Release {tag[1:]}")
    git(repo, "tag", tag)
    git(repo, "checkout", "-q", "main")


def test_s021_9_a_stable_promotion_reports_every_fix_its_rc_held(tmp_path: Path) -> None:
    # v1.0.0 promotes rc1 after rc2 was cut: v1.0.0rc2..v1.0.0 holds only the stamp commit
    repo = tmp_path / "demo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "start")
    stamp(repo, "main", "v0.9.0")
    git(repo, "commit", "-q", "--allow-empty", "-m", "Fix the thing\n\nFixes #5")
    rc1_base = git(repo, "rev-parse", "HEAD")
    stamp(repo, "main", "v1.0.0rc1")
    git(repo, "commit", "-q", "--allow-empty", "-m", "Fix another\n\nFixes #6")
    stamp(repo, "main", "v1.0.0rc2")
    stamp(repo, rc1_base, "v1.0.0")
    assert [c.message for c in reads.commits(Git(repo), "v1.0.0rc2..v1.0.0")] == ["Release 1.0.0"]
    pairs = reads.release_commits(Git(repo), "v1.0.0rc2", "v1.0.0")
    assert collect(pairs, Forge()) == {5: (rc1_base[:7],)}  # not #6: rc2's fix isn't held
    # a pre-release reads only its own range, as before
    own = reads.commits(Git(repo), "v1.0.0rc1..v1.0.0rc2")
    assert reads.release_commits(Git(repo), "v1.0.0rc1", "v1.0.0rc2") == own


def test_s021_9_a_first_stable_reads_its_whole_history(tmp_path: Path) -> None:
    repo = tmp_path / "demo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "start")
    stamp(repo, "main", "v1.0.0rc1")
    stamp(repo, "main", "v1.0.0rc2")
    stamp(repo, "main", "v1.0.0")
    git(repo, "tag", "nightly")  # not a version tag: never a floor
    assert own_range("v1.0.0", git(repo, "tag", "--list").split()) == "v1.0.0"  # only rcs below: its whole history
    assert own_range("v1.0.0rc2", git(repo, "tag", "--list").split()) is None
    assert own_range("v1.0.0rc1", git(repo, "tag", "--list").split()) is None
    assert own_range("nightly", git(repo, "tag", "--list").split()) is None
    stamp(repo, "main", "v1.1.0")
    assert own_range("v1.1.0", git(repo, "tag", "--list").split()) == "v1.0.0..v1.1.0"


def test_s021_9_a_first_stable_reports_the_fixes_its_oldest_rc_held(tmp_path: Path) -> None:
    # the first stable promotes rc1, the oldest tag: rc1..v1.0.0 holds only the stamp commit
    repo = tmp_path / "demo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "Fix the thing\n\nFixes #5")
    rc1_base = git(repo, "rev-parse", "HEAD")
    stamp(repo, "main", "v1.0.0rc1")
    git(repo, "commit", "-q", "--allow-empty", "-m", "Fix another\n\nFixes #6")
    stamp(repo, "main", "v1.0.0rc2")
    stamp(repo, rc1_base, "v1.0.0")
    for prev in ("v1.0.0rc1", "v1.0.0rc2"):
        assert collect(reads.release_commits(Git(repo), prev, "v1.0.0"), Forge()) == {5: (rc1_base[:7],)}


@pytest.mark.parametrize("name", ["stable", "pre-release", "", "-x", "a b", "prod/eu"])
def test_s021_9_environment_must_be_an_environment_s_name(name: str) -> None:
    assert "not an environment's name" in refusal(*WORDS, "me/demo", "v1.0.0", "v1.1.0", f"--environment={name}")


@pytest.mark.parametrize("flag", [["--post"], ["--install", "uv add demo"]])
def test_s021_9_the_flags_that_posted_a_notice_are_gone(flag: list[str]) -> None:
    # D-69: a caller still asking to post fails on the flag, before any read
    assert "unrecognized arguments" in refusal(*WORDS, "me/demo", "v1.0.0", "v1.1.0", *flag)


# -- S-169-20: the command in commands/ ------------------------------------------------------------


def test_s169_20_script_shipped_reads_a_commits_keyword_at_a_lines_start_alone() -> None:
    """domain.items.closing's line-start reading: mid-line it names nothing, and neither does #0"""
    said = "Trim it and fixes #3\n\nFixes #0\n  - Resolves: #4\nsee `fixes #5`"
    assert collect([Commit("a" * 40, said)], Forge()) == {4: ("aaaaaaa",)}


def test_s169_20_script_shipped_prints_a_line_per_fixed_issue_and_takes_repo_dir(released: Path) -> None:
    git(released, "commit", "-q", "--allow-empty", "-m", "Fix it\n\nFixes #5\nFixes #9")
    sha = git(released, "rev-parse", "HEAD")
    git(released, "tag", "v1.1.0")
    git(released, "push", "-q", "--tags", "origin", "HEAD")
    gh = Forge(issues={5: closed(5)})
    command: dict[tuple[str, ...], Run] = {WORDS: lambda argv: script_shipped.run(argv, gh)}
    words = ["me/demo", "v1.0.0", "v1.1.0", "--repo-dir", str(released), "--text"]
    done = moved(command, [*WORDS, *words])
    assert (done.code, done.out.splitlines()) == (
        0,
        [
            "tag: v1.1.0",
            "stage: stable",
            "open: none",
            f'notes: ["#9 [{sha[:7]}] is no issue or pull request of me/demo, skipped"]',
            f"number: 5  title: a fix  source: {sha[:7]}",
        ],
    )


def test_s169_20_script_shipped_refuses_its_arguments_and_a_tag_git_lacks(released: Path) -> None:
    assert "a repo is owner/name" in refusal(*WORDS, "demo", "v1.0.0", "v1.1.0")
    git(released, "push", "-q", "--tags", "origin", "HEAD")
    assert "v9.9.9" in refusal("--repo", str(released), *WORDS, "me/demo", "v1.0.0", "v9.9.9")
    assert "never comments on them" in help_of(*WORDS)


def test_s169_20_script_shipped_fetches_a_moved_major_tag(released: Path) -> None:
    """A bot moves v0 to each release: a fetch that kept the checkout's own v0 would refuse it"""
    git(released, "tag", "v0")
    git(released, "push", "-q", "--tags", "origin", "HEAD")
    git(released, "commit", "-q", "--allow-empty", "-m", "Fix it\n\nFixes #5")
    git(released, "tag", "v1.1.0")
    git(released, "push", "-q", "origin", "v1.1.0", "+HEAD:refs/tags/v0")
    moved_to = git(released, "rev-parse", "HEAD")
    assert git(released, "rev-parse", "v0") != moved_to
    found = script_shipped.read(DEMO, "v1.0.0", "v1.1.0", released, gh=Forge(issues={5: closed(5)}))
    assert [issue.number for issue in found.fixed] == [5]
    assert git(released, "rev-parse", "v0") == moved_to
