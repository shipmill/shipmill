"""Spec 030: `shipmill decide levels` and `shipmill decide classify`"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.agent_marker import MARKER
from shipmill.classify import Pulls, RepoPath
from shipmill.cli import main
from shipmill.config import CONFIG_PATH
from shipmill.errors import ReleaseError
from shipmill.github import (
    FileChange,
    GhCli,
    IssueParent,
    PullChange,
    RunAttempt,
    RunJob,
    SpecIssue,
    spec_issue_of,
)
from shipmill.model import Kind, Labels

from . import items
from .conftest import POLICY, Repo
from .gh_fakes import SH_DROP

CONFIG = CONFIG_PATH.as_posix()
BASE = "b" * 40
HEAD = "h" * 40
FRAGMENTS = POLICY.replace("[changelog]\n", '[changelog]\nfragments = "changelog.d"\n')
LOG = """\
# Decisions

## D-1: Settings live in one file

- Decided: 2026-10-01, in o/demo#1
- Rule: every setting lives in .github/shipmill.toml
- Why: one place to read
- Applies to: .github/shipmill.toml, src/shipmill/config.py
- Enforced by: review

## D-2: The direction is the maintainer's

- Decided: 2026-10-02, in o/demo#2
- Rule: only the maintainer edits docs/product.md
- Why: others plan against it
- Applies to: docs/product.md, docs/product/
- Enforced by: review
- Superseded by: D-3

## D-3: The direction is the maintainer's, docs/product/ too

- Decided: 2026-10-03, in o/demo#3
- Rule: only the maintainer edits docs/product.md and docs/product/
- Why: others plan against it
- Applies to: docs/product.md, docs/product/
- Enforced by: review
- Supersedes: D-2
"""
REVIEW = """\
# Review

## Protected areas

- `src/release/**`: a release users install
"""


@dataclass
class FakePulls:
    """A pull request as GhCli.pull_change and text_at read it, and the runs its Proof: lines
    name as run_attempt, attempt_jobs, and blob_at read them, with no network"""

    files: tuple[FileChange, ...] = ()
    texts: dict[tuple[str, str], str] = field(default_factory=dict)
    reads: list[tuple[str, str]] = field(default_factory=list)
    body: str = ""
    attempts: dict[tuple[int, int | None], RunAttempt] = field(default_factory=dict)
    jobs: dict[tuple[int, int], tuple[RunJob, ...]] = field(default_factory=dict)
    blobs: dict[tuple[str, str], str] = field(default_factory=dict)
    run_reads: list[tuple[str, object]] = field(default_factory=list)
    issues: dict[int, SpecIssue] = field(default_factory=dict)
    issue_reads: list[int] = field(default_factory=list)
    parents: dict[int, IssueParent] = field(default_factory=dict)  # spec 122: none unless given
    plans: dict[int, str | None] = field(default_factory=dict)  # each plan's state, as intake_state.py reads it

    def pull_change(self, number: int) -> PullChange:
        return PullChange(number, BASE, HEAD, self.files, (), self.body, "o/demo")

    def text_at(self, sha: str, path: str) -> str:
        self.reads.append((sha, path))
        return self.texts[(sha, path)]

    def run_attempt(self, run: int, attempt: int | None) -> RunAttempt:
        self.run_reads.append(("run", (run, attempt)))
        return self.attempts[(run, attempt)]

    def attempt_jobs(self, run: int, attempt: int) -> tuple[RunJob, ...]:
        self.run_reads.append(("jobs", (run, attempt)))
        return self.jobs[(run, attempt)]

    def blob_at(self, sha: str, path: str) -> str:
        self.run_reads.append(("blob", (sha, path)))
        return self.blobs[(sha, path)]

    def spec_issue(self, number: int) -> SpecIssue:
        self.issue_reads.append(number)
        return self.issues[number]

    def issue_parent(self, number: int) -> IssueParent | None:
        return self.parents.get(number)

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        return self.plans[number]


def commit(repo: Repo, config: str = POLICY, **files: str) -> None:
    """Commit the config and files on main, push, and point origin/HEAD at it"""
    repo.write(CONFIG, config)
    for path, text in files.items():
        repo.write(path, text)
    repo.git.run("add", "-A")
    repo.git.run("commit", "-q", "--allow-empty", "-m", "base")
    repo.git.run("push", "-q", "origin", "main")
    repo.git.run("remote", "set-head", "origin", "main")


def run(repo: Repo, capsys: pytest.CaptureFixture[str], *args: str, pulls: Pulls | None = None) -> dict[str, Any]:
    assert main(["--repo", str(repo.root), "decide", *args, "--json"], pulls=pulls or FakePulls()) == 0
    found: dict[str, Any] = json.loads(capsys.readouterr().out)
    return found


def zones_of(found: dict[str, Any]) -> dict[str, str]:
    return {z["zone"]: z["level"] for z in found["zones"]}


SPEC = "docs/specs/031-x.md"
DRAFT_REASON = f"{SPEC} is a draft spec, which lands on the maintainer's approval (D-49)"


def spec_text(status: str, *body: str) -> str:
    """A spec as specs.py reads it: the title, the header's status line, then its sections"""
    return "\n".join(["# S-031: X", "", f"status: {status}", "", "## Intent", "", *body]) + "\n"


def patch(*added: str, removed: tuple[str, ...] = (), start: int = 1) -> str:
    lines = [f"@@ -{start},{len(removed)} +{start},{len(added)} @@", *(f"-{r}" for r in removed)]
    return "\n".join(lines + [f"+{a}" for a in added])


# -- levels -----------------------------------------------------------------------------------


def test_s030_5_levels_json_names_every_zone_with_its_level_floor_and_source(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    config = POLICY + (
        '\n[autonomy]\nrelease = "propose"\nrollback = "observe"\nupgrade = "act"\n'
        '\n[decisions]\nveto_hours = 48\ncontract-addition = "act"\ndirection = "ask"\n'
    )
    commit(repo, config)
    found = run(repo, capsys, "levels")
    assert found["veto_hours"] == 48
    rows = {r["zone"]: r for r in found["zones"]}
    assert list(rows) == [
        "direction", "decision-policy", "scope", "accepted-spec", "rule-departure", "contract-change",
        "contract-addition", "security", "deploy-step", "protected", "area-record", "interpretation",
        "triage-verdict", "implementation", "unknown",
        "release", "breaking-release", "deploy", "rollback", "intake", "upgrade", "triage", "fix", "land",
    ]  # fmt: skip
    keys = {"zone", "level", "floor", "source", "paths", "earned"}  # S-057-1, S-083-1
    assert all(set(r) == keys for r in found["zones"])
    rows = {zone: {k: v for k, v in r.items() if k not in ("paths", "earned")} for zone, r in rows.items()}
    assert rows["direction"] == {"zone": "direction", "level": "ask", "floor": "ask", "source": "config"}
    assert rows["contract-addition"] == {"zone": "contract-addition", "level": "act", "floor": None, "source": "config"}
    assert rows["scope"] == {"zone": "scope", "level": "ask", "floor": "ask", "source": "default"}
    assert rows["security"]["floor"] == "notify"
    assert rows["decision-policy"] == {"zone": "decision-policy", "level": "never", "floor": "never", "source": "fixed"}
    assert rows["breaking-release"]["source"] == "fixed"
    assert rows["breaking-release"]["level"] == "ask"
    assert (rows["release"]["level"], rows["release"]["source"]) == ("ask", "autonomy")  # propose
    assert (rows["rollback"]["level"], rows["rollback"]["source"]) == (None, "autonomy")  # observe
    assert (rows["upgrade"]["level"], rows["upgrade"]["source"]) == ("act", "autonomy")  # act
    assert (rows["deploy"]["level"], rows["deploy"]["source"]) == ("act", "autonomy")  # D-7: unlisted acts
    assert (rows["intake"]["level"], rows["intake"]["source"]) == ("ask", "autonomy")  # propose by default


def test_s030_5_levels_read_the_working_tree_or_the_ref(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo)
    repo.write(CONFIG, POLICY + '\n[decisions]\ntriage-verdict = "ask"\n')  # not committed
    tree = {r["zone"]: r for r in run(repo, capsys, "levels")["zones"]}
    assert (tree["triage-verdict"]["level"], tree["triage-verdict"]["source"]) == ("ask", "config")
    at_ref = {r["zone"]: r for r in run(repo, capsys, "levels", "--ref", "origin/HEAD")["zones"]}
    assert (at_ref["triage-verdict"]["level"], at_ref["triage-verdict"]["source"]) == ("notify", "default")
    assert run(repo, capsys, "levels")["veto_hours"] == 24


def test_s030_5_the_deploy_row_shows_its_most_held_back_environment(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    environments = (
        '\n[environments.staging]\nlane = "rc"\nworkflow = "deploy.yml"\n'
        '\n[environments.production]\nlane = "stable"\nworkflow = "deploy.yml"\n'
        '\n[autonomy.deploy]\nstaging = "act"\nproduction = "propose"\n'
    )
    commit(repo, POLICY + environments)
    rows = {r["zone"]: r for r in run(repo, capsys, "levels")["zones"]}
    assert rows["deploy"]["level"] == "ask"


def test_s030_5_levels_text_form(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo)
    assert main(["--repo", str(repo.root), "decide", "levels"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "veto_hours: 24"
    assert out[1].split() == ["direction", "never", "floor", "ask", "default"]
    assert len(out) == 1 + 24
    assert out[4].split() == ["accepted-spec", "ask", "floor", "notify", "default"]
    assert out[-1].split() == ["land", "ask", "floor", "none", "autonomy"]


def test_s083_1_levels_json_gives_each_zone_its_earned_bound_or_null(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    config = POLICY + '\n[decisions]\nclean_releases = 2\n\n[decisions.earned]\nprotected = "act"\nmax_lines = 200\n'
    commit(repo, config)
    found = run(repo, capsys, "levels")
    assert set(found) == {"veto_hours", "zones", "refused"}  # only the rows gain a key
    earned = {r["zone"]: r["earned"] for r in found["zones"]}
    assert earned["protected"] == "act"
    assert all(bound is None for zone, bound in earned.items() if zone != "protected")
    rows = {r["zone"]: r for r in found["zones"]}
    assert (rows["protected"]["level"], rows["protected"]["source"]) == ("ask", "default")  # the level stays
    commit(repo)  # no [decisions.earned]: every row null
    assert all(r["earned"] is None for r in run(repo, capsys, "levels")["zones"])


def test_s083_1_levels_text_shows_a_bound_under_its_zone(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo, POLICY + '\n[decisions.earned]\nprotected = "act"\nsecurity = "notify"\n')
    assert main(["--repo", str(repo.root), "decide", "levels"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 + 24 + 2
    security = out.index(next(line for line in out if line.startswith("security ")))
    assert out[security + 1] == "  earned notify  config [decisions.earned]"
    protected = out.index(next(line for line in out if line.startswith("protected ")))
    assert out[protected + 1] == "  earned act  config [decisions.earned]"


def test_s083_3_levels_list_area_record_after_protected_at_act(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo)
    names = [r["zone"] for r in run(repo, capsys, "levels")["zones"]]
    assert names[names.index("protected") + 1] == "area-record"
    row = {r["zone"]: r for r in run(repo, capsys, "levels")["zones"]}["area-record"]
    assert (row["level"], row["floor"], row["source"], row["earned"]) == ("act", None, "default", None)
    commit(repo, POLICY + '\n[decisions]\narea-record = "ask"\n')
    row = {r["zone"]: r for r in run(repo, capsys, "levels")["zones"]}["area-record"]
    assert (row["level"], row["source"]) == ("ask", "config")


def test_s067_1_levels_json_lists_accepted_spec_right_after_scope_at_ask_with_floor_notify(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)  # a config without accepted-spec
    zones = [{k: v for k, v in r.items() if k != "paths"} for r in run(repo, capsys, "levels")["zones"]]
    names = [z["zone"] for z in zones]
    assert names[names.index("scope") + 1] == "accepted-spec"
    assert zones[names.index("accepted-spec")] == {
        "zone": "accepted-spec",
        "level": "ask",
        "floor": "notify",
        "source": "default",
        "earned": None,
    }


def test_s040_12_levels_list_triage_fix_and_land_from_autonomy_mapped_as_release_is(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)  # no [autonomy]: act, act, propose
    rows = {r["zone"]: r for r in run(repo, capsys, "levels")["zones"]}
    assert [rows[z] for z in ("triage", "fix", "land")] == [
        {"zone": "triage", "level": "act", "floor": None, "source": "autonomy", "paths": [], "earned": None},
        {"zone": "fix", "level": "act", "floor": None, "source": "autonomy", "paths": [], "earned": None},
        {"zone": "land", "level": "ask", "floor": None, "source": "autonomy", "paths": [], "earned": None},
    ]
    commit(repo, POLICY + '\n[autonomy]\ntriage = "observe"\nfix = "propose"\nland = "act"\nrelease = "propose"\n')
    rows = {r["zone"]: r for r in run(repo, capsys, "levels")["zones"]}
    levels = {z: (rows[z]["level"], rows[z]["source"]) for z in ("triage", "fix", "land", "release")}
    assert levels == {
        "triage": (None, "autonomy"),  # observe: no level, as release under observe
        "fix": ("ask", "autonomy"),  # propose: ask, as release under propose
        "land": ("act", "autonomy"),
        "release": ("ask", "autonomy"),
    }


# -- classify --files -------------------------------------------------------------------------


def test_s030_6_classify_files_detects_direction_and_security_and_nothing_for_code(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    for path in ("docs/product.md", "docs/product/goals.md"):
        found = run(repo, capsys, "classify", "--files", path)
        assert zones_of(found) == {"direction": "never"}
        assert found["level"] == "never"
    found = run(repo, capsys, "classify", "--files", ".github/workflows/ci.yml")
    assert zones_of(found) == {"security": "ask"}
    assert found["level"] == "ask"
    found = run(repo, capsys, "classify", "--files", "src/x.py")
    assert found == {"level": None, "zones": [], "candidates": [], "refused": []}


def test_s030_6_the_strictest_level_wins_and_each_zone_has_its_reason(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    found = run(repo, capsys, "classify", "--files", "./.github/workflows/ci.yml", "docs/product.md")
    assert found["level"] == "never"
    assert [z["zone"] for z in found["zones"]] == ["direction", "security"]  # the zone table's order
    assert all(z["reason"] for z in found["zones"])


def test_s030_6_paths_alone_count_the_config_as_both_of_its_zones(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    assert zones_of(run(repo, capsys, "classify", "--files", CONFIG)) == {"decision-policy": "never", "security": "ask"}


def test_s030_6_classify_text_form(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo)
    assert main(["--repo", str(repo.root), "decide", "classify", "--files", "src/x.py"]) == 0
    assert capsys.readouterr().out == "level: none, no zone detected\n"
    assert main(["--repo", str(repo.root), "decide", "classify", "--files", "docs/product.md"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "level: never"
    assert out[1].startswith("zone: direction at never: docs/product.md edits")


def test_s030_6_a_path_outside_the_repo_is_refused() -> None:
    for bad in ("/etc/passwd", "../x.py", "", "a//b"):
        with pytest.raises(ReleaseError):
            RepoPath.given(bad)


# -- classify --pr ----------------------------------------------------------------------------


def config_change(before: str, after: str) -> FakePulls:
    return FakePulls(
        (FileChange(CONFIG, "modified", patch("x")),),
        {(BASE, CONFIG): before, (HEAD, CONFIG): after},
    )


def test_s030_7_a_changed_key_under_decisions_is_decision_policy(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    pulls = config_change(POLICY, POLICY + '\n[decisions]\ntriage-verdict = "ask"\n')
    found = run(repo, capsys, "classify", "--pr", "7", pulls=pulls)
    assert zones_of(found) == {"decision-policy": "never"}
    assert found["level"] == "never"


def test_s030_7_another_section_of_the_config_is_security_and_not_decision_policy(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    decisions = '\n[decisions]\ntriage-verdict = "ask"\n'
    pulls = config_change(POLICY + decisions, POLICY.replace('name = "demo"', 'name = "other"') + decisions)
    assert zones_of(run(repo, capsys, "classify", "--pr", "7", pulls=pulls)) == {"security": "ask"}


def test_s030_7_a_comment_in_decisions_is_neither(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo)
    before = POLICY + '\n[decisions]\ntriage-verdict = "ask"\n'
    after = POLICY + '\n[decisions]\n# the maintainer wants to see each verdict\ntriage-verdict = "ask"  # for now\n'
    found = run(repo, capsys, "classify", "--pr", "7", pulls=config_change(before, after))
    assert found.pop("landing")["level"] is None  # spec 083: a pull request's landing, no zone detected
    assert found == {"level": None, "zones": [], "candidates": [], "refused": []}


def test_s030_7_an_added_or_unparseable_config_counts_as_both(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo)
    added = FakePulls((FileChange(CONFIG, "added", patch("x")),), {(HEAD, CONFIG): POLICY + "\n[decisions]\n"})
    assert zones_of(run(repo, capsys, "classify", "--pr", "7", pulls=added)) == {"security": "ask"}  # empty table
    broken = config_change(POLICY, POLICY + "\n[decisions\n")
    assert zones_of(run(repo, capsys, "classify", "--pr", "7", pulls=broken)) == {
        "decision-policy": "never",
        "security": "ask",
    }


def test_s030_8_a_spec_whose_status_line_becomes_approved_is_scope(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    approved = FakePulls(
        (FileChange(SPEC, "modified", patch("status: approved", removed=("status: draft",), start=3)),),
        {(BASE, SPEC): spec_text("draft"), (HEAD, SPEC): spec_text("approved")},
    )
    found = run(repo, capsys, "classify", "--pr", "8", pulls=approved)
    assert zones_of(found) == {"scope": "ask"}
    assert found["zones"][0]["reason"] == f"{SPEC}'s status line becomes approved"
    new = FakePulls((FileChange(SPEC, "added", patch("x")),), {(HEAD, SPEC): spec_text("approved")})
    assert zones_of(run(repo, capsys, "classify", "--pr", "8", pulls=new)) == {"scope": "ask"}
    still = FakePulls(
        (FileChange(SPEC, "modified", patch("x")),),
        {(BASE, SPEC): spec_text("approved"), (HEAD, SPEC): spec_text("approved", "more")},
    )
    assert zones_of(run(repo, capsys, "classify", "--pr", "8", pulls=still)) == {}
    draft = FakePulls((FileChange(SPEC, "added", patch("x")),), {(HEAD, SPEC): spec_text("draft")})
    assert zones_of(run(repo, capsys, "classify", "--pr", "8", pulls=draft)) == {"scope": "ask"}  # #2479
    old = "docs/specs/030-x.md"
    renamed = FakePulls(
        (FileChange(SPEC, "renamed", "", previous=old),),
        {(BASE, old): spec_text("approved"), (HEAD, SPEC): spec_text("approved")},
    )
    assert zones_of(run(repo, capsys, "classify", "--pr", "8", pulls=renamed)) == {}


def test_s030_8_a_body_line_reading_status_approved_in_a_draft_spec_is_no_approval(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    body = spec_text("draft", "```", "status: approved", "```")
    pulls = FakePulls(
        (FileChange(SPEC, "modified", patch("```", "status: approved", "```", start=8)),),
        {(BASE, SPEC): spec_text("draft"), (HEAD, SPEC): body},
    )
    found = run(repo, capsys, "classify", "--pr", "8", pulls=pulls)
    assert [z["reason"] for z in found["zones"]] == [DRAFT_REASON]  # a draft still (#2479), never approved


def test_s030_8_a_header_going_from_draft_to_approved_is_scope_whatever_else_the_diff_removes(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    """The approval and the removal of a body example reading `status: approved`, in one diff"""
    commit(repo)
    pulls = FakePulls(
        (FileChange(SPEC, "modified", patch("status: approved", removed=("status: draft", "status: approved"))),),
        {(BASE, SPEC): spec_text("draft", "status: approved"), (HEAD, SPEC): spec_text("approved")},
    )
    assert zones_of(run(repo, capsys, "classify", "--pr", "8", pulls=pulls)) == {"scope": "ask"}


# -- accepted-spec (spec 067) -----------------------------------------------------------------

APPROVES = FileChange(SPEC, "modified", patch("status: approved", removed=("status: draft",), start=3))


def issue(
    number: int = 12,
    *,
    state: str | None = "open",
    labels: tuple[str, ...] | None = (),
    login: str | None = "maintainer",
    bot: bool | None = False,
    association: str | None = "OWNER",
    body: str | None = "Build the thing",
    pull: bool = False,
) -> SpecIssue:
    kind = Kind.PULL if pull else Kind.ISSUE
    return SpecIssue(number, state, None if labels is None else Labels.of(labels), login, bot, association, body, kind)


def opportunity(number: int = 12, *labels: str) -> SpecIssue:
    """An opportunity as product intake files it: by the App, with the agent marker"""
    found = labels or ("opportunity", "planned")
    return issue(number, labels=found, login="shipmill-romamo", bot=True, association="NONE", body=f"x\n\n{MARKER}")


def approving(body: str, *issues: SpecIssue, files: tuple[FileChange, ...] = ()) -> FakePulls:
    """A pull request that approves SPEC, with the body and the issue its `item spec_for=` pair names"""
    texts = {(BASE, SPEC): spec_text("draft"), (HEAD, SPEC): spec_text("approved")}
    return FakePulls((APPROVES, *files), texts, body=body, issues={i.number: i for i in issues})


@pytest.mark.parametrize(
    ("body", "issues", "why"),
    [
        pytest.param(
            items.spec_pull("#12"), (opportunity(),), "#12 is an accepted opportunity", id="opportunity-planned"
        ),
        pytest.param(items.spec_pull("#12"), (opportunity(12, "Opportunity", "Planned"),), None, id="labels-any-case"),
        pytest.param(items.spec_pull("#12"), (issue(),), "#12 was filed by maintainer (OWNER)", id="owner"),
        pytest.param(items.spec_pull("#12"), (issue(association="MEMBER"),), None, id="member"),
        pytest.param(items.spec_pull("#12"), (issue(association="COLLABORATOR", body=""),), None, id="collaborator"),
        pytest.param(items.spec_pull("o/demo#12"), (issue(),), None, id="owner-repo-of-its-own-repo"),
    ],
)
def test_s067_4_a_spec_of_accepted_work_is_accepted_spec_not_scope(
    repo: Repo, capsys: pytest.CaptureFixture[str], body: str, issues: tuple[SpecIssue, ...], why: str | None
) -> None:
    commit(repo)
    pulls = approving(f"{body}\n\n## Plan\n", *issues)
    found = run(repo, capsys, "classify", "--pr", "8", pulls=pulls)
    assert zones_of(found) == {"accepted-spec": "ask"}  # the default level (D-63)
    assert found["level"] == "ask"
    if why is not None:
        assert found["zones"][0]["reason"] == f"{SPEC}'s status line becomes approved, and its work is accepted: {why}"
    assert sorted(pulls.issue_reads) == sorted({i.number for i in issues})  # each read once


def test_s067_4_accepted_spec_takes_the_bases_level_and_the_issues_are_read_once_per_pull_request(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, POLICY + '\n[decisions]\naccepted-spec = "notify"\n')
    other = "docs/specs/032-y.md"
    pulls = approving(items.spec_pull("#12"), opportunity(), files=(FileChange(other, "added", patch("x")),))
    pulls.texts[(HEAD, other)] = spec_text("approved")
    found = run(repo, capsys, "classify", "--pr", "8", pulls=pulls)
    assert zones_of(found) == {"accepted-spec": "notify"}
    assert found["level"] == "notify"
    assert pulls.issue_reads == [12]


@pytest.mark.parametrize(
    ("body", "issues", "why"),
    [
        pytest.param(
            items.spec_pull("#12"),
            (opportunity(12, "opportunity"),),
            "#12 is an opportunity without planned, and was filed by shipmill-romamo, a bot",
            id="opportunity-without-planned",
        ),
        pytest.param(
            items.spec_pull("#12"),
            (issue(labels=("planned",), association="CONTRIBUTOR", login="someone"),),
            "#12 was filed by someone (CONTRIBUTOR), not an OWNER, MEMBER, or COLLABORATOR",
            id="outside-contributor",
        ),
        pytest.param(
            items.spec_pull("#12"),
            (issue(login="shipmill-romamo", bot=True, association="NONE"),),
            "#12 was filed by shipmill-romamo, a bot",
            id="filed-by-the-app",
        ),
        pytest.param(
            items.spec_pull("#12"),
            (issue(login="shipmill-romamo", bot=True, association="MEMBER"),),
            None,
            id="a-trusted-bot-is-not-the-maintainer",
        ),
        pytest.param(
            items.spec_pull("#12"),
            (issue(body=f"Build it\n\n{MARKER}"),),
            "#12 carries the agent marker",
            id="agent-marker-by-the-owner",
        ),
        pytest.param(items.spec_pull("#12"), (issue(association="NONE"),), None, id="no-association"),
        pytest.param(items.spec_pull("#12"), (issue(state="closed"),), "#12 is not open", id="closed"),
        pytest.param(
            items.spec_pull("#12"), (issue(pull=True),), "#12 is a pull request, not an issue", id="a-pull-request"
        ),
        pytest.param(
            items.spec_pull("#12"), (issue(labels=None),), "#12 has labels that can't be read", id="labels-unread"
        ),
        pytest.param(
            items.spec_pull("#12"), (issue(login=None),), "#12 has an author that can't be read", id="author-gone"
        ),
        pytest.param(items.spec_pull("#12"), (issue(bot=None),), None, id="author-kind-unread"),
        pytest.param(items.spec_pull("#12"), (issue(association=None),), None, id="association-unread"),
        pytest.param(
            items.spec_pull("#12"), (issue(state=None),), "#12 has a state that can't be read", id="state-unread"
        ),
        pytest.param(
            items.spec_pull("#12"), (issue(body=None),), "#12 has a body that can't be read", id="body-unread"
        ),
        pytest.param(
            items.spec_pull("other/repo#12"), (), "other/repo#12 is not an issue of o/demo", id="another-repos-issue"
        ),
    ],
)
def test_s067_5_a_spec_whose_work_is_not_accepted_stays_scope(
    repo: Repo, capsys: pytest.CaptureFixture[str], body: str, issues: tuple[SpecIssue, ...], why: str | None
) -> None:
    commit(repo, POLICY + '\n[decisions]\naccepted-spec = "notify"\n')
    found = run(repo, capsys, "classify", "--pr", "8", pulls=approving(body, *issues))
    assert zones_of(found) == {"scope": "ask"}
    if why is not None:
        assert found["zones"][0]["reason"] == f"{SPEC}'s status line becomes approved; its work is not accepted: {why}"


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("", id="no-body"),
        pytest.param("Adds the spec. Spec for #12", id="mid-line"),
        pytest.param("```\nSpec for #12\n```", id="in-a-code-fence"),
        pytest.param("Spec for #12", id="a-persons-line"),  # spec 160: their reading, never the line
    ],
)
def test_s067_5_a_body_naming_no_spec_for_issue_stays_scope_and_reads_none(
    repo: Repo, capsys: pytest.CaptureFixture[str], body: str
) -> None:
    commit(repo, POLICY + '\n[decisions]\naccepted-spec = "notify"\n')
    pulls = approving(body, issue())
    found = run(repo, capsys, "classify", "--pr", "8", pulls=pulls)
    assert zones_of(found) == {"scope": "ask"}
    assert found["zones"][0]["reason"] == f"{SPEC}'s status line becomes approved"
    assert pulls.issue_reads == []


def test_s067_6_direction_and_decision_policy_are_reported_beside_accepted_spec(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, POLICY + '\n[decisions]\naccepted-spec = "notify"\n')
    direction = approving(
        items.spec_pull("#12"), opportunity(), files=(FileChange("docs/product.md", "modified", patch("x")),)
    )
    found = run(repo, capsys, "classify", "--pr", "8", pulls=direction)
    assert zones_of(found) == {"direction": "never", "accepted-spec": "notify"}
    assert found["level"] == "never"  # the strictest wins
    policy = approving(items.spec_pull("#12"), opportunity(), files=(FileChange(CONFIG, "modified", patch("x")),))
    policy.texts[(BASE, CONFIG)] = POLICY + '\n[decisions]\naccepted-spec = "notify"\n'
    policy.texts[(HEAD, CONFIG)] = POLICY + '\n[decisions]\naccepted-spec = "ask"\n'
    found = run(repo, capsys, "classify", "--pr", "8", pulls=policy)
    assert zones_of(found) == {"decision-policy": "never", "accepted-spec": "notify"}
    assert found["level"] == "never"


# -- #2479: a draft spec waits for the maintainer's approval ----------------------------------

NOTIFY = POLICY + '\n[decisions]\naccepted-spec = "notify"\n'
APPS_ISSUE = issue(login="shipmill-romamo", bot=True, association="NONE", body=f"x\n\n{MARKER}")


def drafting(status: str, *issues: SpecIssue, file: FileChange | None = None, base: str | None = None) -> FakePulls:
    """A pull request adding SPEC at status (changing it from base's status when base is given),
    its body naming #12 as `shipmill spec open` writes it"""
    texts = {(HEAD, SPEC): spec_text(status)} if status else {(HEAD, SPEC): "# S-031: X\n\n## Intent\n"}
    if base is not None:
        texts[(BASE, SPEC)] = spec_text(base)
    change = file or FileChange(SPEC, "added" if base is None else "modified", patch("x"))
    return FakePulls((change,), texts, body=items.spec_pull("#12", "## Plan\n"), issues={i.number: i for i in issues})


def test_2479_a_pull_request_adding_or_changing_a_draft_spec_is_scope(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    """#2375's and #2381's shape: a draft spec for an issue the App filed, which is no accepted work"""
    commit(repo, NOTIFY)
    found = run(repo, capsys, "classify", "--pr", "8", pulls=drafting("draft", APPS_ISSUE))
    assert zones_of(found) == {"scope": "ask"}
    assert found["level"] == "ask"
    why = "#12 was filed by shipmill-romamo, a bot"
    assert found["zones"][0]["reason"] == f"{DRAFT_REASON}; its work is not accepted: {why}"
    changed = run(repo, capsys, "classify", "--pr", "8", pulls=drafting("draft", APPS_ISSUE, base="draft"))
    assert zones_of(changed) == {"scope": "ask"}
    unread = run(repo, capsys, "classify", "--pr", "8", pulls=drafting("", APPS_ISSUE))
    assert zones_of(unread) == {"scope": "ask"}
    reason = f"{SPEC} is a spec with no status line, which lands on the maintainer's approval (D-49)"
    assert unread["zones"][0]["reason"] == f"{reason}; its work is not accepted: {why}"


def test_2479_a_draft_spec_of_accepted_work_is_accepted_spec_at_the_bases_level(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, NOTIFY)
    found = run(repo, capsys, "classify", "--pr", "8", pulls=drafting("draft", issue()))
    assert zones_of(found) == {"accepted-spec": "notify"}
    why = "#12 was filed by maintainer (OWNER)"
    assert found["zones"][0]["reason"] == f"{DRAFT_REASON}, and its work is accepted: {why}"


@pytest.mark.parametrize(
    ("status", "base", "file"),
    [
        pytest.param("built", "approved", None, id="verify-the-whole-spec-sets-built"),
        pytest.param("approved", "approved", None, id="the-split-fills-issues"),
        pytest.param("stopped", "approved", None, id="a-project-stop"),
        pytest.param("draft", "draft", FileChange("docs/specs/TEMPLATE.md", "modified", patch("x")), id="template"),
        pytest.param("draft", None, FileChange("docs/specs/README.md", "added", patch("x")), id="not-a-spec-name"),
        pytest.param("draft", "draft", FileChange(SPEC, "removed", patch(removed=("x",))), id="removed"),
    ],
)
def test_2479_a_spec_already_approved_and_a_file_that_is_no_spec_are_no_zone(
    repo: Repo, capsys: pytest.CaptureFixture[str], status: str, base: str | None, file: FileChange | None
) -> None:
    commit(repo, NOTIFY)
    pulls = drafting(status, APPS_ISSUE, file=file, base=base)
    if file is not None:
        pulls.texts |= {(sha, file.path): text for (sha, _), text in pulls.texts.items()}
    found = run(repo, capsys, "classify", "--pr", "8", pulls=pulls)
    assert zones_of(found) == {}
    assert pulls.issue_reads == []


@pytest.mark.parametrize(
    ("status", "base"),
    [
        pytest.param("stopped", None, id="a-new-spec-written-as-stopped"),
        pytest.param("built", None, id="a-new-spec-written-as-built"),
        pytest.param("built", "draft", id="a-draft-flipped-to-built"),
        pytest.param("stopped", "draft", id="a-draft-flipped-to-stopped"),
    ],
)
def test_2479_a_built_or_stopped_spec_never_approved_at_the_base_is_scope(
    repo: Repo, capsys: pytest.CaptureFixture[str], status: str, base: str | None
) -> None:
    """A spec pull request can't skip the approval by writing a settled status"""
    commit(repo, NOTIFY)
    found = run(repo, capsys, "classify", "--pr", "8", pulls=drafting(status, APPS_ISSUE, base=base))
    assert zones_of(found) == {"scope": "ask"}
    spec = f"a {status} spec never approved at the merge base"
    reason = f"{SPEC} is {spec}, which lands on the maintainer's approval (D-49)"
    assert found["zones"][0]["reason"] == f"{reason}; its work is not accepted: #12 was filed by shipmill-romamo, a bot"


def test_s067_4_gh_reads_a_spec_for_issue_with_its_state_labels_author_and_body(tmp_path: Path) -> None:
    """GhCli.spec_issue, against a gh that answers from a script"""
    found = {
        "number": 12,
        "state": "open",
        "labels": [{"name": "opportunity"}, {"name": "planned"}],
        "user": {"login": "shipmill-romamo[bot]", "type": "Bot"},
        "author_association": "NONE",
        "body": None,
    }
    script = tmp_path / "gh"
    script.write_text(
        "#!/bin/sh\n"
        f"{SH_DROP}"
        f'printf "%s\\n" "$*" >> "{tmp_path / "args"}"\n'
        'case "$*" in\n'
        f"  *issues/12) echo '{json.dumps(found)}' ;;\n"
        "  *) exit 2 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    read = GhCli(tmp_path, gh=str(script), ledger=tmp_path / "host-ledger").spec_issue(12)
    assert read == SpecIssue(
        12, "open", Labels.of(["opportunity", "planned"]), "shipmill-romamo[bot]", True, "NONE", ""
    )
    assert (tmp_path / "args").read_text(encoding="utf-8").splitlines() == ["api -X GET repos/{owner}/{repo}/issues/12"]


@pytest.mark.parametrize("status", [404, 410])
def test_s067_5_a_spec_for_issue_github_has_not_stays_scope_rather_than_exiting_2(
    repo: Repo, capsys: pytest.CaptureFixture[str], tmp_path: Path, status: int
) -> None:
    """A body anyone can write names a number GitHub has no issue for (never filed, or deleted):
    the work is not accepted, so it asks in scope; exiting 2 would stop pr_gate for every PR"""
    commit(repo, POLICY + '\n[decisions]\naccepted-spec = "notify"\n')
    script = tmp_path / "gh"
    script.write_text(f'#!/bin/sh\necho "gh: Not Found (HTTP {status})" >&2\nexit 1\n', encoding="utf-8")
    script.chmod(0o755)
    cli = GhCli(tmp_path, gh=str(script), ledger=tmp_path / "host-ledger")

    @dataclass
    class Unfiled(FakePulls):
        def spec_issue(self, number: int) -> SpecIssue:
            self.issue_reads.append(number)
            return cli.spec_issue(number)

    texts = {(BASE, SPEC): spec_text("draft"), (HEAD, SPEC): spec_text("approved")}
    pulls = Unfiled((APPROVES,), texts, body=items.spec_pull("#12"))
    found = run(repo, capsys, "classify", "--pr", "8", pulls=pulls)
    assert zones_of(found) == {"scope": "ask"}
    reason = f"{SPEC}'s status line becomes approved; its work is not accepted: #12 is no issue GitHub has"
    assert found["zones"][0]["reason"] == reason
    assert pulls.issue_reads == [12]


def test_s067_5_a_field_gh_gives_no_readable_value_for_reads_as_none() -> None:
    assert spec_issue_of({"pull_request": {}, "user": None, "labels": [{"color": "x"}]}, 14) == SpecIssue(
        14, None, None, None, None, None, None, Kind.PULL
    )
    with pytest.raises(ReleaseError, match="not an issue"):
        spec_issue_of([], 14)


def test_s030_8_a_changelog_line_under_a_major_heading_is_contract_change(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    head = "# Changelog\n\n## [Unreleased]\n\n### Breaking\n\n- Drop --old (#9)\n\n### Added\n\n- A flag (#9)\n"
    breaking = FakePulls(
        (FileChange("CHANGELOG.md", "modified", patch("### Breaking", "", "- Drop --old (#9)", "", start=5)),),
        {(HEAD, "CHANGELOG.md"): head},
    )
    found = run(repo, capsys, "classify", "--pr", "9", pulls=breaking)
    assert zones_of(found) == {"contract-change": "ask"}
    assert found["zones"][0]["reason"] == "CHANGELOG.md:7 adds an entry under ### Breaking, a [bump] major heading"
    added = FakePulls(
        (FileChange("CHANGELOG.md", "modified", patch("- A flag (#9)", start=11)),),
        {(HEAD, "CHANGELOG.md"): head},
    )
    assert zones_of(run(repo, capsys, "classify", "--pr", "9", pulls=added)) == {}


def test_s030_8_a_fragment_under_a_major_heading_is_contract_change(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, FRAGMENTS)
    fragment = "changelog.d/9-drop-old.md"
    text = "### Breaking\n\n- Drop --old (#9)\n"
    pulls = FakePulls((FileChange(fragment, "added", patch(*text.splitlines())),), {(HEAD, fragment): text})
    assert zones_of(run(repo, capsys, "classify", "--pr", "9", pulls=pulls)) == {"contract-change": "ask"}
    minor = "### Added\n\n- A flag (#9)\n"
    pulls = FakePulls((FileChange(fragment, "added", patch(*minor.splitlines())),), {(HEAD, fragment): minor})
    assert zones_of(run(repo, capsys, "classify", "--pr", "9", pulls=pulls)) == {}


def test_s030_8_a_path_a_base_review_glob_covers_is_protected(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo, **{"REVIEW.md": REVIEW, "skills/REVIEW.md": "## Protected areas\n\n- `scripts/*.py`: the gate\n"})
    pulls = FakePulls(
        (
            FileChange("src/release/land.py", "modified", patch("x")),
            FileChange("skills/scripts/gate.py", "modified", patch("x")),
            FileChange("src/other.py", "modified", patch("x")),
        )
    )
    found = run(repo, capsys, "classify", "--pr", "10", pulls=pulls)
    assert zones_of(found) == {"protected": "ask"}
    reason = found["zones"][0]["reason"]
    assert "src/release/land.py matches `src/release/**` (REVIEW.md): a release users install" in reason
    assert "skills/scripts/gate.py matches `scripts/*.py` (skills/REVIEW.md): the gate" in reason
    assert "src/other.py" not in reason


def test_s030_8_a_review_glob_only_the_pull_request_adds_protects_nothing(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    repo.write("REVIEW.md", REVIEW)  # in the working tree only, as a pull request's would be
    pulls = FakePulls((FileChange("src/release/land.py", "modified", patch("x")),))
    assert zones_of(run(repo, capsys, "classify", "--pr", "10", pulls=pulls)) == {}


def test_s030_9_the_levels_come_from_the_ref_never_from_the_change(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    relaxed = POLICY + '\n[decisions]\ndirection = "ask"\n'
    repo.write(CONFIG, relaxed)  # the pull request's checkout sets it
    pulls = FakePulls(
        (
            FileChange(CONFIG, "modified", patch('direction = "ask"')),
            FileChange("docs/product.md", "modified", patch("- G-9: more")),
        ),
        {(BASE, CONFIG): POLICY, (HEAD, CONFIG): relaxed},
    )
    found = run(repo, capsys, "classify", "--pr", "11", pulls=pulls)
    assert zones_of(found) == {"direction": "never", "decision-policy": "never"}
    assert zones_of(run(repo, capsys, "classify", "--files", "docs/product.md")) == {"direction": "never"}
    repo.git.run("add", "-A")
    repo.git.run("commit", "-q", "-m", "relax")
    branch = repo.git.sha()
    # --ref names the base explicitly; at a ref that holds the relaxed config, it is what counts
    relaxed_base = run(repo, capsys, "classify", "--ref", branch, "--files", "docs/product.md")
    assert zones_of(relaxed_base) == {"direction": "ask"}
    assert zones_of(run(repo, capsys, "classify", "--files", "docs/product.md")) == {"direction": "never"}


def test_s030_9_a_ref_the_checkout_lacks_exits_2(repo: Repo) -> None:
    commit(repo)
    with pytest.raises(ReleaseError, match="nope is not in"):
        main(["--repo", str(repo.root), "decide", "classify", "--ref", "nope", "--files", "src/x.py"])


def test_s030_10_candidates_list_active_decisions_covering_a_changed_path_and_never_as_zones(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, **{"docs/decisions.md": LOG})
    pulls = FakePulls(
        (
            FileChange("src/shipmill/config.py", "modified", patch("x")),
            FileChange("docs/product/goals.md", "renamed", patch("x"), previous="docs/goals.md"),
        )
    )
    found = run(repo, capsys, "classify", "--pr", "12", pulls=pulls)
    assert found["candidates"] == [
        {"decision": "D-1", "title": "Settings live in one file"},
        {"decision": "D-3", "title": "The direction is the maintainer's, docs/product/ too"},
    ]  # D-2 is superseded
    assert zones_of(found) == {"direction": "never"}
    assert not any(z["zone"].startswith("D-") or z["zone"] == "rule-departure" for z in found["zones"])
    code = run(repo, capsys, "classify", "--pr", "12", pulls=FakePulls((FileChange("src/x.py", "modified", "x"),)))
    assert code.pop("landing")["level"] is None  # spec 083: a pull request's landing, no zone detected
    assert code == {"level": None, "zones": [], "candidates": [], "refused": []}


def test_s030_10_without_a_log_there_are_no_candidates(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo)
    assert run(repo, capsys, "classify", "--files", CONFIG)["candidates"] == []


def test_s030_8_gh_reads_the_merge_base_the_head_and_every_file_with_its_patch(tmp_path: Path) -> None:
    """GhCli.pull_change and text_at, against a gh that answers from a script"""
    merge_base = "a" * 40
    labels = [{"name": "needs-decision", "color": "d93f0b"}, {"name": "bug"}]
    base = {"sha": "t" * 40, "repo": {"full_name": "o/demo"}}
    pull = json.dumps({"head": {"sha": HEAD}, "base": base, "labels": labels, "body": "- Proof: tests"})
    files = (
        json.dumps(
            {"filename": "docs/specs/031-x.md", "status": "modified", "patch": "@@ -3 +3 @@\n+status: approved"}
        ),
        json.dumps({"filename": "docs/product/goals.md", "status": "renamed", "previous_filename": "docs/goals.md"}),
    )
    script = tmp_path / "gh"
    script.write_text(
        "#!/bin/sh\n"
        f"{SH_DROP}"
        f'printf "%s\\n" "$*" >> "{tmp_path / "args"}"\n'
        'case "$*" in\n'
        f"  *compare/*) echo {merge_base} ;;\n"
        f"  *pulls/5/files*) printf '%s\\n' '{files[0]}' '{files[1]}' ;;\n"
        f"  *pulls/5) echo '{pull}' ;;\n"
        "  *contents/*) printf 'status: approved\\n' ;;\n"
        "  *) exit 2 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    hub = GhCli(tmp_path, gh=str(script), ledger=tmp_path / "host-ledger")
    change = hub.pull_change(5)
    assert (change.number, change.base, change.head) == (5, merge_base, HEAD)
    assert change.labels == ("needs-decision", "bug")  # S-030-23: read in the same call
    assert (change.body, change.repo) == ("- Proof: tests", "o/demo")  # spec 063: read in the same call
    assert change.files == (
        FileChange("docs/specs/031-x.md", "modified", "@@ -3 +3 @@\n+status: approved"),
        FileChange("docs/product/goals.md", "renamed", None, "docs/goals.md"),
    )
    assert change.files[1].paths == ("docs/product/goals.md", "docs/goals.md")
    assert hub.text_at(HEAD, "docs/specs/031 x.md") == "status: approved\n"
    calls = (tmp_path / "args").read_text(encoding="utf-8").splitlines()
    assert calls[1] == f"api repos/{{owner}}/{{repo}}/compare/{'t' * 40}...{HEAD} --jq .merge_base_commit.sha"
    assert calls[2] == "api --paginate repos/{owner}/{repo}/pulls/5/files?per_page=100 --jq .[]"
    assert calls[3].endswith(f"contents/docs/specs/031%20x.md?ref={HEAD}")


def test_s030_8_a_pure_rename_has_an_empty_diff_and_classifies(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    """GitHub gives no patch for a rename without changes; that is an empty diff, not a missing one"""
    fragment = "changelog.d/9-x.md"
    renamed = FakePulls(
        (FileChange(fragment, "renamed", "", previous="changelog.d/8-x.md"),),
        {(HEAD, fragment): "### Breaking\n\n- Drop --old (#9)\n"},
    )
    commit(repo, FRAGMENTS)
    assert zones_of(run(repo, capsys, "classify", "--pr", "14", pulls=renamed)) == {}


def test_s030_8_gh_reads_a_pure_rename_as_an_empty_patch(tmp_path: Path) -> None:
    pull = json.dumps({"head": {"sha": HEAD}, "base": {"sha": "t" * 40, "repo": {"full_name": "o/demo"}}, "labels": []})
    renamed = {"filename": "docs/specs/032-x.md", "status": "renamed", "changes": 0}
    large = {"filename": "docs/specs/033-x.md", "status": "modified", "changes": 9000}
    files = (json.dumps({**renamed, "previous_filename": "docs/specs/031-x.md"}), json.dumps(large))
    script = tmp_path / "gh"
    script.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        f"  *compare/*) echo {'a' * 40} ;;\n"
        f"  *pulls/5/files*) printf '%s\\n' '{files[0]}' '{files[1]}' ;;\n"
        f"  *pulls/5) echo '{pull}' ;;\n"
        "  *) exit 2 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    change = GhCli(tmp_path, gh=str(script), ledger=tmp_path / "host-ledger").pull_change(5)
    assert change.files == (
        FileChange("docs/specs/032-x.md", "renamed", "", "docs/specs/031-x.md"),
        FileChange("docs/specs/033-x.md", "modified", None),  # too large a diff stays missing
    )


def test_s030_8_a_missing_diff_for_a_file_a_rule_reads_exits_2(repo: Repo) -> None:
    commit(repo)
    pulls = FakePulls((FileChange("CHANGELOG.md", "modified", None),), {(HEAD, "CHANGELOG.md"): "# Changelog\n"})
    with pytest.raises(ReleaseError, match="no diff for CHANGELOG.md"):
        main(["--repo", str(repo.root), "decide", "classify", "--pr", "13"], pulls=pulls)


# -- spec 057: a part of a zone sets its paths' level -----------------------------------------

WORKFLOWS_PART = '\n[decisions.paths.security]\n".github/workflows/**" = "notify"\n'
CI = ".github/workflows/ci.yml"
CODEOWNERS = ".github/CODEOWNERS"


def security_of(found: dict[str, Any]) -> dict[str, Any]:
    zone: dict[str, Any]
    [zone] = [z for z in found["zones"] if z["zone"] == "security"]
    return zone


def test_s057_5_a_part_sets_its_paths_level_and_classify_names_where_it_came_from(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, POLICY + WORKFLOWS_PART)
    found = run(repo, capsys, "classify", "--files", CI)
    assert zones_of(found) == {"security": "notify"}
    assert found["level"] == "notify"
    assert security_of(found)["paths"] == [
        {"path": CI, "level": "notify", "source": "part", "glob": ".github/workflows/**"}
    ]
    found = run(repo, capsys, "classify", "--files", CODEOWNERS)
    assert zones_of(found) == {"security": "ask"}
    assert security_of(found)["paths"] == [{"path": CODEOWNERS, "level": "ask", "source": "default", "glob": None}]


def test_s057_5_the_text_reason_ends_with_the_part_that_set_the_level(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, POLICY + WORKFLOWS_PART)
    assert main(["--repo", str(repo.root), "decide", "classify", "--files", CI, CODEOWNERS]) == 0
    assert capsys.readouterr().out.splitlines()[1] == (
        f"zone: security at ask: {CI} is under .github/"
        ' (notify by [decisions.paths.security] ".github/workflows/**"); '
        f"{CODEOWNERS} is under .github/"
    )


def test_s057_5_a_zone_level_the_config_sets_reads_source_config_and_a_pathless_zone_lists_no_paths(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, POLICY + '\n[decisions]\nsecurity = "notify"\n')
    found = run(repo, capsys, "classify", "--files", CODEOWNERS, CONFIG)
    assert security_of(found)["paths"] == [
        {"path": CODEOWNERS, "level": "notify", "source": "config", "glob": None},
        {"path": CONFIG, "level": "notify", "source": "config", "glob": None},
    ]
    [policy] = [z for z in found["zones"] if z["zone"] == "decision-policy"]
    assert (policy["level"], policy["paths"]) == ("never", [])


def test_s057_6_the_strictest_level_among_the_paths_and_the_matching_parts_wins(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, POLICY + WORKFLOWS_PART)
    found = run(repo, capsys, "classify", "--files", CI, CODEOWNERS)
    assert zones_of(found) == {"security": "ask"}
    assert [p["level"] for p in security_of(found)["paths"]] == ["notify", "ask"]
    commit(repo, POLICY + WORKFLOWS_PART + '".github/workflows/ci.yml" = "ask"\n')
    found = run(repo, capsys, "classify", "--files", CI)
    assert zones_of(found) == {"security": "ask"}
    assert security_of(found)["paths"] == [
        {"path": CI, "level": "ask", "source": "part", "glob": ".github/workflows/ci.yml"}
    ]


def test_s057_6_a_protected_part_raises_its_paths_above_the_zone_level(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    review = "# Review\n\n## Protected areas\n\n- `src/**`: the product\n"
    config = POLICY + '\n[decisions]\nprotected = "notify"\n\n[decisions.paths.protected]\n"src/settings/**" = "ask"\n'
    commit(repo, config, **{"REVIEW.md": review})
    found = run(repo, capsys, "classify", "--files", "src/settings/prod.py")
    assert zones_of(found) == {"protected": "ask"}
    assert found["zones"][0]["paths"] == [
        {"path": "src/settings/prod.py", "level": "ask", "source": "part", "glob": "src/settings/**"}
    ]
    assert zones_of(run(repo, capsys, "classify", "--files", "src/app.py")) == {"protected": "notify"}


def test_s057_7_a_part_never_adds_a_zone(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo, POLICY + '\n[decisions.paths.protected]\n"src/**" = "ask"\n')
    found = run(repo, capsys, "classify", "--files", "src/x.py")
    assert found == {"level": None, "zones": [], "candidates": [], "refused": []}


def test_s057_8_a_pull_request_that_adds_a_part_is_judged_by_the_bases_parts(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    pulls = FakePulls(
        (
            FileChange(CONFIG, "modified", patch(*WORKFLOWS_PART.splitlines())),
            FileChange(CI, "modified", patch("x")),
        ),
        {(BASE, CONFIG): POLICY, (HEAD, CONFIG): POLICY + WORKFLOWS_PART, (BASE, CI): "on: push\n", (HEAD, CI): "x"},
    )
    repo.write(CONFIG, POLICY + WORKFLOWS_PART)  # the pull request's checkout holds the part
    found = run(repo, capsys, "classify", "--pr", "15", pulls=pulls)
    assert zones_of(found) == {"decision-policy": "never", "security": "ask"}
    assert security_of(found)["paths"] == [{"path": CI, "level": "ask", "source": "default", "glob": None}]
    assert found["level"] == "never"
