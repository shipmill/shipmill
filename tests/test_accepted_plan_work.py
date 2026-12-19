"""Spec 122 (c): the issue a spec pull request's `item spec_for=` pair names, filed by the App or
with the agent marker, under an accepted opportunity or an accepted plan is accepted work, so its
spec reads accepted-spec"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill import question_family
from shipmill.agent_marker import MARKER, marked
from shipmill.errors import ReleaseError
from shipmill.github import GhCli, IssueParent, Missing, SpecIssue, issue_parent_of, read_plan_state
from shipmill.model import Labels

from . import items, plans, threads
from .conftest import POLICY, Repo
from .gh_fakes import SH_DROP
from .test_decide_cli import SPEC, FakePulls, approving, commit, issue, run, zones_of

NOTIFY = POLICY + '\n[decisions]\naccepted-spec = "notify"\n'
APP = "shipmill-romamo"
ACCEPTED = f"{SPEC}'s status line becomes approved, and its work is accepted: "
SCOPE = f"{SPEC}'s status line becomes approved; its work is not accepted: "


def filed(**kwargs: Any) -> SpecIssue:
    """The issue product intake files for an item: by the App, with the agent marker"""
    fields: dict[str, Any] = {"login": APP, "bot": True, "association": "NONE", "body": f"x\n\n{MARKER}"}
    return issue(12, **(fields | kwargs))


def parent(*labels: str, state: str | None = "open", repo: str | None = "o/demo") -> IssueParent:
    return IssueParent(5, repo, state, Labels.of(labels))


OPPORTUNITY = parent("opportunity", "Planned")
PLAN = parent("goal-plan")


def classify(repo: Repo, capsys: pytest.CaptureFixture[str], pulls: FakePulls) -> tuple[dict[str, str], str]:
    commit(repo, NOTIFY)
    found = run(repo, capsys, "classify", "--pr", "8", pulls=pulls)
    return zones_of(found), found["zones"][0]["reason"]


def under(spec_issue: SpecIssue, above: IssueParent | None, plan: str | None = None) -> FakePulls:
    pulls = approving(items.spec_pull("#12"), spec_issue)
    if above is not None:
        pulls.parents[12] = above
    pulls.plans[5] = plan
    return pulls


@pytest.mark.parametrize(
    ("spec_issue", "above", "plan", "why"),
    [
        pytest.param(filed(), OPPORTUNITY, None, f"was filed by {APP} under the accepted opportunity #5", id="opp"),
        pytest.param(filed(), PLAN, "PLAN_ACCEPTED", f"was filed by {APP} under the accepted plan #5 (PLAN_ACCEPTED)"),
        pytest.param(filed(), PLAN, "PLAN_FILED", f"was filed by {APP} under the accepted plan #5 (PLAN_FILED)"),
        pytest.param(
            issue(12, body=f"Build it\n\n{MARKER}"),
            OPPORTUNITY,
            None,
            "was filed by maintainer with the agent marker under the accepted opportunity #5",
            id="marker-by-the-owner",
        ),
    ],
)
def test_s122_5_an_apps_issue_under_an_accepted_opportunity_or_plan_is_accepted_spec(
    repo: Repo,
    capsys: pytest.CaptureFixture[str],
    spec_issue: SpecIssue,
    above: IssueParent,
    plan: str | None,
    why: str,
) -> None:
    zones, reason = classify(repo, capsys, under(spec_issue, above, plan))
    assert zones == {"accepted-spec": "notify"}
    assert reason == f"{ACCEPTED}#12 {why}"


BOT = f"#12 was filed by {APP}, a bot"


@pytest.mark.parametrize(
    ("spec_issue", "above", "plan", "why"),
    [
        pytest.param(filed(), None, None, BOT, id="no-parent"),
        pytest.param(filed(), IssueParent(5, "o/demo", "open", None), None, f"{BOT}, and its parent #5 can't be read"),
        pytest.param(filed(), parent("opportunity", "planned", state=None), None, None, id="parent-state-unread"),
        pytest.param(filed(), parent("opportunity", "planned", repo=None), None, None, id="parent-repo-unread"),
        pytest.param(
            filed(),
            parent("opportunity", "planned", repo="other/repo"),
            None,
            f"{BOT}, and its parent other/repo#5 is not an issue of o/demo",
            id="another-repo",
        ),
        pytest.param(
            filed(),
            parent("opportunity", "planned", state="closed"),
            None,
            f"{BOT}, and its parent #5 is an accepted opportunity that is not open",
            id="closed-opportunity",
        ),
        pytest.param(
            filed(), parent("opportunity"), None, f"{BOT}, and its parent #5 is an opportunity without planned"
        ),
        pytest.param(filed(), parent("bug"), None, f"{BOT}, and its parent #5 is no accepted opportunity or plan"),
        *(
            pytest.param(filed(), PLAN, state, f"{BOT}, and its parent #5 is a goal-plan intake_state.py reads {state}")
            for state in ("PLAN_OPEN", "PLAN_ANSWERED", "PLAN_HELD", "PLAN_DONE", "PLAN_DECLINED")
        ),
        pytest.param(filed(), PLAN, None, f"{BOT}, and its parent #5 is a goal-plan intake_state.py reads as no plan"),
        pytest.param(
            issue(12, login="someone", association="CONTRIBUTOR", body=f"x\n\n{MARKER}"),
            OPPORTUNITY,
            None,
            "#12 was filed by someone (CONTRIBUTOR), not an OWNER, MEMBER, or COLLABORATOR",
            id="outside-contributor",
        ),
        pytest.param(
            filed(login="github-actions", body="Filed by a workflow"),
            OPPORTUNITY,
            None,
            "#12 was filed by github-actions, a bot",
            id="a-bots-issue-without-the-agent-marker",
        ),
        pytest.param(filed(state="closed"), OPPORTUNITY, None, "#12 is not open", id="closed-issue"),
        pytest.param(filed(labels=None), OPPORTUNITY, None, "#12 has labels that can't be read", id="labels-unread"),
        pytest.param(filed(association=None), OPPORTUNITY, None, None, id="association-unread"),
    ],
)
def test_s122_6_any_other_parent_or_author_stays_scope(
    repo: Repo,
    capsys: pytest.CaptureFixture[str],
    spec_issue: SpecIssue,
    above: IssueParent | None,
    plan: str | None,
    why: str | None,
) -> None:
    zones, reason = classify(repo, capsys, under(spec_issue, above, plan))
    assert zones == {"scope": "ask"}
    if why is not None:
        assert reason == f"{SCOPE}{why}"


def test_s122_6_an_outside_contributors_issue_never_reads_its_parent(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    @dataclass
    class Outsider(FakePulls):
        def issue_parent(self, number: int) -> IssueParent | None:
            raise AssertionError(f"an outsider's #{number} has its parent read")

    base = approving(items.spec_pull("#12"), issue(12, login="someone", association="NONE", body=f"x\n\n{MARKER}"))
    pulls = Outsider(base.files, base.texts, body=items.spec_pull("#12"), issues=base.issues)
    assert classify(repo, capsys, pulls)[0] == {"scope": "ask"}


@pytest.mark.parametrize("missing", ["parent", "plan"])
def test_s122_6_a_parent_or_plan_github_has_none_of_stays_scope(
    repo: Repo, capsys: pytest.CaptureFixture[str], missing: str
) -> None:
    @dataclass
    class Gone(FakePulls):
        def issue_parent(self, number: int) -> IssueParent | None:
            if missing == "parent":
                raise Missing(f"no #{number}")
            return PLAN

        def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
            raise Missing(f"no {repo}#{number}")

    base = approving(items.spec_pull("#12"), filed())
    pulls = Gone(base.files, base.texts, body=items.spec_pull("#12"), issues=base.issues)
    zones, reason = classify(repo, capsys, pulls)
    assert zones == {"scope": "ask"}
    what = "its parent" if missing == "parent" else "its parent plan #5"
    assert reason == f"{SCOPE}{BOT}, and {what} can't be read"


# -- the reads: GitHub's sub-issues parent, and the plan's state by intake_state.py's rules


def test_s122_5_gh_reads_an_issues_parent_through_graphql(tmp_path: Path) -> None:
    found = {
        "data": {
            "repository": {
                "issue": {
                    "parent": {
                        "number": 5,
                        "state": "OPEN",
                        "repository": {"nameWithOwner": "o/demo"},
                        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "goal-plan"}]},
                    }
                }
            }
        }
    }
    script = tmp_path / "gh"
    script.write_text(
        f'#!/bin/sh\n{SH_DROP}printf "%s\\n" "$*" >> "{tmp_path / "args"}"\necho \'{json.dumps(found)}\'\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    assert GhCli(tmp_path, gh=str(script), ledger=tmp_path / "host-ledger").issue_parent(12) == IssueParent(
        5, "o/demo", "open", Labels.of(["goal-plan"])
    )
    (args,) = (tmp_path / "args").read_text(encoding="utf-8").splitlines()
    assert args.startswith("api graphql -f query=") and "parent {" in args
    assert args.endswith("-F owner={owner} -F name={repo} -F number=12")


def test_s122_6_a_parent_field_github_gives_no_readable_value_for_reads_as_none() -> None:
    def answer(parent: object) -> dict[str, Any]:
        return {"data": {"repository": {"issue": {"parent": parent}}}}

    assert issue_parent_of(answer(None), 12) is None
    more = {"pageInfo": {"hasNextPage": True}, "nodes": [{"name": "opportunity"}]}
    assert issue_parent_of(answer({"number": 5, "labels": more}), 12) == IssueParent(5, None, None, None)
    with pytest.raises(ReleaseError, match="no number"):
        issue_parent_of(answer({"state": "OPEN"}), 12)
    with pytest.raises(ReleaseError, match="no issue"):
        issue_parent_of({"data": {"repository": {"issue": None}}}, 12)


PLAN_BODY = plans.body()
APP_AUTHOR = {"__typename": "Bot", "login": "shipmill-app"}


def note(body: str, hour: int, author: dict[str, str], association: str) -> dict[str, Any]:
    return {
        "body": body,
        "createdAt": f"2026-10-01T{hour:02d}:00:00Z",
        "author": author,
        "authorAssociation": association,
    }


def typed(comment: dict[str, Any]) -> dict[str, Any]:
    """A person's comment as a session read it (spec 160 section 3, plans.typed)"""
    return {**comment, threads.READ: plans.typed(comment["body"])}


@dataclass
class PlanReads:
    """GitHub's GraphQL answers for plan #5 of o/demo and its items, as intake_state.py asks"""

    comments: tuple[dict[str, Any], ...]
    carriers: tuple[dict[str, Any], ...] = ()
    labels: tuple[str, ...] = ("goal-plan",)
    author: dict[str, str] = field(default_factory=lambda: dict(APP_AUTHOR))  # the plan's opener
    association: str = "NONE"

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        assert (variables["owner"], variables["name"]) == ("o", "demo")
        if "filedItems: issues" in query:  # plans.py's FILED_QUERY: none filed and left unlinked
            listed = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
            return {"data": {"repository": {"filedItems": listed}}}
        if "planItems: subIssues" in query:  # plans.py's ITEMS_QUERY: the plan's sub-issues alone
            subs = {"pageInfo": {"hasNextPage": False}, "nodes": list(self.carriers)}
            return {"data": {"repository": {"issue": {"number": 5, "body": PLAN_BODY, "planItems": subs}}}}
        if "stateReason" in query and "lastEditedAt" not in query:  # closed_states
            return {
                "data": {
                    "repository": {f"s{c['number']}": {"state": "OPEN", "stateReason": None} for c in self.carriers}
                }
            }
        assert variables["number"] == 5 and "lastEditedAt" in query
        comments = {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": list(self.comments)}
        labels = {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in self.labels]}
        plan = {
            "number": 5, "title": "Plan for G-1", "url": "u", "state": "OPEN", "stateReason": None, "closedAt": None,
            "createdAt": "2026-10-01T08:00:00Z", "lastEditedAt": None, "body": PLAN_BODY, "author": self.author,
            "authorAssociation": self.association, "labels": labels, "comments": comments,
        }  # fmt: skip
        read = threads.with_readings(plan, "shipmill-app[bot]", repo="o/demo")  # spec 160 section 3
        return {"data": {"repository": {"issue": read}}}


# the maintainer's typed accept, as a session read it (spec 160 section 3)
ACCEPT = {
    **note("accept", 10, {"__typename": "User", "login": "maintainer"}, "OWNER"),
    threads.READ: {"answer": "accept"},
}
CARRIER = {
    "number": 30,
    "body": plans.item(5),
    "milestone": None,
    "author": APP_AUTHOR,
    "authorAssociation": "NONE",
    "repository": {"nameWithOwner": "o/demo"},
}


@pytest.mark.parametrize(
    ("reads", "state"),
    [
        pytest.param(PlanReads((ACCEPT,)), "PLAN_ACCEPTED", id="accepted-not-filed"),
        pytest.param(PlanReads((ACCEPT,), (CARRIER,)), "PLAN_FILED", id="filed"),
    ],
)
def test_s122_5_a_plans_state_is_read_by_intake_states_rules(reads: PlanReads, state: str) -> None:
    assert read_plan_state(reads, "o/demo", 5) == state


@pytest.mark.parametrize(
    ("reads", "state"),
    [
        pytest.param(PlanReads(()), "PLAN_OPEN", id="unanswered"),
        pytest.param(PlanReads((typed(note("decline: not now", 10, ACCEPT["author"], "OWNER")),)), "PLAN_ANSWERED"),
        pytest.param(PlanReads((note("accept", 10, ACCEPT["author"], "CONTRIBUTOR"),)), "PLAN_OPEN", id="outsider"),
        pytest.param(PlanReads((note("accept", 10, APP_AUTHOR, "NONE"),)), "PLAN_OPEN", id="the-apps-own-accept"),
        pytest.param(PlanReads((typed(note("hold until 2027-01-01", 10, ACCEPT["author"], "OWNER")),)), "PLAN_HELD"),
        pytest.param(PlanReads((note("accept", 10, ACCEPT["author"], "OWNER"),)), "PLAN_OPEN", id="unread"),
        pytest.param(PlanReads((ACCEPT,), labels=("bug",)), None, id="no-plan"),
    ],
)
def test_s122_6_a_plan_in_any_other_state_reads_as_intake_state_reads_it(reads: PlanReads, state: str | None) -> None:
    assert read_plan_state(reads, "o/demo", 5) == state


RELAYED = note(
    marked(question_family.relay_pair("o/demo", by="romamo", answer="accept") + "\n\nRelayed by Claude Code."),
    10,
    APP_AUTHOR,
    "NONE",
)


@pytest.mark.parametrize(
    ("maintainers", "state"),
    [
        pytest.param(frozenset({"romamo"}), "PLAN_ACCEPTED", id="naming-a-role-maintainer"),
        pytest.param(frozenset(), "PLAN_OPEN", id="no-roles"),
        pytest.param(frozenset({"amy"}), "PLAN_OPEN", id="naming-another"),
    ],
)
def test_s122_5_a_relayed_accept_counts_for_the_bases_role_maintainer(maintainers: frozenset[str], state: str) -> None:
    """the App relays the maintainer's accept: it counts when the base's [agents.roles] maintainer
    names who answered, as the gate's intake_state.py --role reads it"""
    assert read_plan_state(PlanReads((RELAYED,)), "o/demo", 5, maintainers) == state
