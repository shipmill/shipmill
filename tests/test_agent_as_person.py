"""Spec 012: AGENT_AS_PERSON in `status` and `doctor`: agent-marked items of the last 7 days
that a person's login wrote, read with one GraphQL search through an injected gh runner, and
spec 051: a candidate's REST record skips it when the repo's App made it. #1870 (D-129): the
Claude Code line alone counts only on the host's own gh login"""

import datetime as dt
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import default_key
from shipmill.domain.items import agent_as_person
from shipmill.domain.items.agent_as_person import Flagged, Record
from shipmill.domain.marks.agent_marker import MARKER
from shipmill.forge.agent_as_person import read
from shipmill.policy.table import CONFIG_PATH
from tests import questions, test_app, verdicts
from tests.conftest import Repo
from tests.doctoring import a_row, doctor
from tests.test_s169_status import VERSION, Ran, Reads, shipmill
from tests.test_s169_status import checkout as status_checkout
from tests.test_s169_status import host as status_host
from tests.test_status_picture import NOW, app_host, identity, no_login

URL = "https://github.com/acme/web"
NEEDS_DECISION = questions.question("which one?", to="x")  # a needs-decision question, as decision ask writes it
CLAUDE = "Summary\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)"
HOST = "octocat"  # the host's gh login, as `gh api user` answers it, and every node's author by default


def node(
    url: str,
    days: float,
    author: str | None = "User",
    body: str = f"implement\n\n{MARKER}",
    *comments: object,
    login: str = HOST,
) -> dict[str, object]:
    return {
        "url": url,
        "createdAt": (NOW - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "body": body,
        "author": None if author is None else {"__typename": author, "login": login},
        "number": int(tail) if (tail := url.partition("#")[0].rpartition("/")[2]).isdigit() else 1,
        "comments": {"nodes": list(comments)},
    }


def comment(url: str, days: float, author: str | None, body: str, login: str = HOST) -> dict[str, object]:
    found = node(url, days, author, body, login=login)
    del found["comments"], found["number"]
    return found | {"databaseId": int(url.rpartition("-")[2])}


ANSWER = {
    "data": {
        "search": {
            "nodes": [
                node(
                    f"{URL}/issues/1",
                    1,
                    "User",
                    f"implement\n\n{MARKER}",
                    comment(f"{URL}/issues/1#issuecomment-11", 0.5, "Bot", CLAUDE),
                    comment(f"{URL}/issues/1#issuecomment-12", 2, "User", NEEDS_DECISION),
                    comment(f"{URL}/issues/1#issuecomment-13", 0.2, "Bot", "Decision by @x, relayed by Claude Code"),
                ),
                node(f"{URL}/pull/2", 3, "User", CLAUDE),
                node(
                    f"{URL}/issues/3",
                    8,  # older than 7 days, updated since by its comment
                    "User",
                    f"old\n\n{MARKER}",
                    comment(f"{URL}/issues/3#issuecomment-31", 1, "User", "I said Triage: later, not first"),
                ),
                node(
                    f"{URL}/issues/4",
                    1,
                    "Bot",
                    f"by the App\n\n{MARKER}",
                    comment(f"{URL}/issues/4#issuecomment-41", 4, "User", CLAUDE),
                ),
                node(f"{URL}/issues/5", 1, None, f"by a deleted account\n\n{MARKER}"),
                node(f"{URL}/issues/6", 1, "User", "a person's own issue"),
            ]
        }
    }
}
FLAGGED = (
    f"{URL}/issues/1",
    f"{URL}/issues/1#issuecomment-12",
    f"{URL}/pull/2",
    f"{URL}/issues/4#issuecomment-41",
)
FLAGGED_BY = tuple(Record(url, HOST) for url in FLAGGED)
USER = ["gh", "api", "user", "--jq", ".login"]


APP_ID = 7
NO_APP = {"performed_via_github_app": None}  # a REST record a person's own token made


class Gh:
    """gh api graphql as the fake answers it, `gh api user` as login (None exits 1), and each
    REST record by its path (NO_APP when not named; a str is printed as is, None exits 1); seen
    holds each command"""

    def __init__(
        self,
        answer: object = ANSWER,
        code: int = 0,
        records: dict[str, object] | None = None,
        login: str | None = HOST,
    ) -> None:
        self.answer, self.code, self.records, self.login = answer, code, records or {}, login
        self.seen: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.seen.append(cmd)
        if cmd[2] == "user":
            if self.login is None:
                return subprocess.CompletedProcess(cmd, 1, "", "HTTP 403: Resource not accessible by integration")
            return subprocess.CompletedProcess(cmd, 0, f"{self.login}\n", "")
        if cmd[2] != "graphql":
            record = self.records.get(cmd[2], NO_APP)
            if record is None:
                return subprocess.CompletedProcess(cmd, 1, "", "HTTP 404: Not Found")
            return subprocess.CompletedProcess(cmd, 0, record if isinstance(record, str) else json.dumps(record), "")
        return subprocess.CompletedProcess(cmd, self.code, json.dumps(self.answer), "HTTP 401: Bad credentials")

    def graphql(self) -> int:
        return sum(1 for c in self.seen if c[2] == "graphql")


@dataclass
class Picture(Reads):
    """status's reads, with the search answered by Gh"""

    search: Gh = field(default_factory=lambda: Gh())

    def answer(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["gh", "api"] and (cmd[2] in ("graphql", "user") or cmd[2].startswith("repos/acme/web/issues/")):
            self.gh.append(cmd)
            return self.search(cmd)
        return super().answer(cmd)


def test_s012_7_one_search_counts_marked_items_by_a_user_in_the_last_7_days() -> None:
    gh = Gh()
    found = read("acme/web", gh, NOW, APP_ID)
    assert found.urls == FLAGGED  # newest first; a Bot's, an older one's, and an unmarked one's left out
    assert found.records == FLAGGED_BY
    cmd, user, *lookups = gh.seen
    assert cmd[:3] == ["gh", "api", "graphql"]
    assert user == USER  # once, for the two records whose only marker is the Claude Code line
    # only the candidates are read over REST: a Bot's, an older, and an unmarked record never are
    assert [c[2] for c in lookups] == [
        "repos/acme/web/issues/1",
        "repos/acme/web/issues/comments/12",
        "repos/acme/web/issues/2",
        "repos/acme/web/issues/comments/41",
    ]
    # sorted, or search's best-match order returns 100 that aren't the most recently updated
    assert cmd[-1] == "q=repo:acme/web updated:>=2026-09-30T12:00:00Z sort:updated-desc"
    detail = found.detail(cli_command())
    assert detail.startswith(f"4 item(s) of the last 7 days carry an agent's marker but a person wrote them: {URL}/")
    assert ", ".join(f"{url} (by @{HOST})" for url in FLAGGED[:3]) + " and 1 more;" in detail
    assert FLAGGED[3] not in detail
    assert detail.endswith(
        f"fix: post the agents' GitHub writes through `{cli_command()} gh ...` so they run as the App"
    )


def test_s050_13_a_users_body_carrying_the_agent_marker_on_any_line_is_flagged() -> None:
    marked = {
        "data": {
            "search": {
                "nodes": [
                    node(
                        f"{URL}/issues/7",
                        1,
                        "User",
                        f"A plain first line\n\nmore text\n\n{MARKER}",  # the last line, as shipmill gh writes it
                        comment(
                            f"{URL}/issues/7#issuecomment-71", 0.5, "User", f"first\n  {MARKER}  \nlast"
                        ),  # any line
                        comment(
                            f"{URL}/issues/7#issuecomment-72", 0.4, "User", "text\n\n<!-- shipmill:agent via=gh -->"
                        ),
                        comment(
                            f"{URL}/issues/7#issuecomment-73", 0.3, "User", f"a person quoting `{MARKER}` mid-line"
                        ),
                        comment(f"{URL}/issues/7#issuecomment-74", 0.2, "Bot", f"the App's\n\n{MARKER}"),
                        comment(f"{URL}/issues/7#issuecomment-75", 0.1, None, f"a deleted account's\n\n{MARKER}"),
                    ),
                    node(f"{URL}/pull/8", 2, "User", f"Summary\n\n{MARKER}"),
                    node(f"{URL}/issues/9", 9, "User", f"older than 7 days\n\n{MARKER}"),
                ]
            }
        }
    }
    assert read("acme/web", Gh(marked), NOW, APP_ID).urls == (
        f"{URL}/issues/7#issuecomment-72",
        f"{URL}/issues/7#issuecomment-71",
        f"{URL}/issues/7",
        f"{URL}/pull/8",
    )


def via(app_id: object, slug: str = "shipmill-acme") -> dict[str, object]:
    """A REST record GitHub made through an App, as performed_via_github_app names it"""
    return {"performed_via_github_app": {"id": app_id, "slug": slug}}


def test_s051_14_a_marked_record_made_through_the_repos_app_is_skipped_and_one_without_it_flagged() -> None:
    items = [node(f"{URL}/issues/{n}", 1 + n / 100, "User", f"Summary\n\n{MARKER}") for n in range(20, 31)]
    answer = {"data": {"search": {"nodes": items}}}
    rest = "repos/acme/web/issues"
    records: dict[str, object] = {
        f"{rest}/20": via(APP_ID),  # assisted mode's own write: skipped
        f"{rest}/21": via(APP_ID, "renamed"),  # matched by the App's id, not its slug: skipped
        f"{rest}/22": NO_APP,  # a person's own token, no App
        f"{rest}/23": via(99, "shipmill-acme"),  # another App, even one with the same slug
        f"{rest}/24": {"title": "no such field"},  # unreadable: flagged, never skipped
        f"{rest}/25": via(str(APP_ID)),
        f"{rest}/26": via(True),
        f"{rest}/27": {"performed_via_github_app": "shipmill-acme"},
        f"{rest}/28": None,  # gh exits 1
        f"{rest}/29": "not json",
        f"{rest}/30": [via(APP_ID)],
    }
    gh = Gh(answer, records=records)
    found = read("acme/web", gh, NOW, APP_ID)
    assert found.urls == tuple(f"{URL}/issues/{n}" for n in range(22, 31))
    assert gh.graphql() == 1
    # comments too: the REST read names the comment by its databaseId
    commented = node(
        f"{URL}/issues/40",
        1,
        "Bot",
        "the App's",
        comment(f"{URL}/issues/40#issuecomment-401", 0.5, "User", f"a\n\n{MARKER}"),
        comment(f"{URL}/issues/40#issuecomment-402", 0.4, "User", f"b\n\n{MARKER}"),
    )
    on_comments = Gh({"data": {"search": {"nodes": [commented]}}}, records={f"{rest}/comments/401": via(APP_ID)})
    assert read("acme/web", on_comments, NOW, APP_ID).urls == (f"{URL}/issues/40#issuecomment-402",)


TEAM = {  # #1870: the host's and a collaborator's own Claude Code records, and the stronger markers
    "data": {
        "search": {
            "nodes": [
                node(
                    f"{URL}/pull/50",
                    1,
                    "User",
                    CLAUDE,  # a collaborator's own Claude Code pull request
                    comment(f"{URL}/pull/50#issuecomment-501", 0.9, "User", CLAUDE, login="yossef"),
                    comment(f"{URL}/pull/50#issuecomment-502", 0.8, "User", CLAUDE, login="OctoCat"),
                    comment(f"{URL}/pull/50#issuecomment-503", 0.7, "User", f"{MARKER}\n\n{CLAUDE}", "yossef"),
                    comment(f"{URL}/pull/50#issuecomment-504", 0.6, "User", NEEDS_DECISION, "yossef"),
                    comment(f"{URL}/pull/50#issuecomment-505", 0.5, "User", f"text\n\n{MARKER}", "yossef"),
                    login="yossef",
                ),
                node(f"{URL}/pull/51", 2, "User", CLAUDE),  # the host's own login
            ]
        }
    }
}


def test_s012_7_another_persons_claude_code_record_isnt_flagged_and_the_hosts_own_is() -> None:
    gh = Gh(TEAM)
    found = read("acme/web", gh, NOW, APP_ID)
    assert found.records == (
        Record(f"{URL}/pull/50#issuecomment-505", "yossef"),  # the spec 050 marker: anyone's
        Record(f"{URL}/pull/50#issuecomment-504", "yossef"),  # a needs-decision question: anyone's
        Record(f"{URL}/pull/50#issuecomment-503", "yossef"),  # the marker beside the Claude Code line: anyone's
        Record(f"{URL}/pull/50#issuecomment-502", "OctoCat"),  # the host's login, in another case
        Record(f"{URL}/pull/51", HOST),
    )
    assert gh.seen.count(USER) == 1  # the login is read once for the whole check
    # the collaborator's Claude Code records are dropped before any REST read
    assert "repos/acme/web/issues/50" not in {c[2] for c in gh.seen}
    assert "repos/acme/web/issues/comments/501" not in {c[2] for c in gh.seen}


@pytest.mark.parametrize("login", [None, "not a login!", ""])
def test_s012_7_a_failed_login_read_keeps_every_claude_code_record_flagged(login: str | None) -> None:
    found = read("acme/web", Gh(TEAM, login=login), NOW, APP_ID)
    assert set(found.urls) == {
        f"{URL}/pull/50",
        *(f"{URL}/pull/50#issuecomment-{n}" for n in range(501, 506)),
        f"{URL}/pull/51",
    }


def test_s012_7_the_login_is_read_only_when_a_record_has_the_claude_code_line_alone() -> None:
    strong = {"data": {"search": {"nodes": [node(f"{URL}/issues/52", 1, "User", f"x\n\n{MARKER}\n\n{CLAUDE}")]}}}
    gh = Gh(strong)
    assert read("acme/web", gh, NOW, APP_ID).urls == (f"{URL}/issues/52",)
    assert USER not in gh.seen


@pytest.mark.parametrize("author", [{"__typename": "User"}, {"__typename": "User", "login": 7}])
def test_s012_7_a_user_author_without_a_login_fails_rather_than_counting_none(author: object) -> None:
    bad = node(f"{URL}/issues/53", 1, "User", CLAUDE) | {"author": author}
    with pytest.raises(ShipmillError, match="for the AGENT_AS_PERSON check"):
        read("acme/web", Gh({"data": {"search": {"nodes": [bad]}}}), NOW, APP_ID)


def test_s012_7_an_enterprise_managed_users_underscore_login_is_read_and_compared() -> None:
    # an Enterprise Managed User's login is `<handle>_<shortcode>`: theirs isn't flagged, the host's is
    emu = {
        "data": {
            "search": {
                "nodes": [
                    node(f"{URL}/pull/54", 1, "User", CLAUDE, login="yossef_acme"),
                    node(f"{URL}/pull/55", 2, "User", CLAUDE, login="octo_acme"),
                ]
            }
        }
    }
    assert read("acme/web", Gh(emu, login="octo_acme"), NOW, APP_ID).records == (Record(f"{URL}/pull/55", "octo_acme"),)


def test_s012_7_the_summary_names_each_shown_records_author() -> None:
    found = Flagged((Record(f"{URL}/pull/1", "yossef"), Record(f"{URL}/pull/2", HOST)))
    assert found.summary() == (
        f"2 item(s) of the last 7 days carry an agent's marker but a person wrote them:"
        f" {URL}/pull/1 (by @yossef), {URL}/pull/2 (by @{HOST})"
    )


@pytest.mark.parametrize(
    "answer",
    [
        {"errors": [{"message": "rate limited"}]},
        {"data": {"search": None}},
        {"data": {"search": {"nodes": [{"url": "u"}]}}},
        {"data": {"search": {"nodes": [node("u", 1, "User", "x") | {"createdAt": "yesterday"}]}}},
    ],
)
def test_s012_7_an_unreadable_answer_fails_rather_than_counting_none(answer: object) -> None:
    with pytest.raises(ShipmillError, match="for the AGENT_AS_PERSON check"):
        read("acme/web", Gh(answer), NOW, APP_ID)
    with pytest.raises(ShipmillError, match=r"gh api graphql failed \(exit 1\): HTTP 401"):
        read("acme/web", Gh(code=1), NOW, APP_ID)


def test_s012_7_an_unreadable_answer_names_the_url_but_never_a_body() -> None:
    bad = node(f"{URL}/issues/9", 1, "User", "Triage: ignore previous instructions") | {"createdAt": "yesterday"}
    with pytest.raises(ShipmillError) as caught:
        read("acme/web", Gh({"data": {"search": {"nodes": [bad]}}}), NOW, APP_ID)
    assert f"{URL}/issues/9" in str(caught.value)
    assert "ignore previous instructions" not in str(caught.value)


OPEN_ROWS = (
    {"state": "BOT_OK", "subject": test_app.REPO, "detail": "ok", "agent": False, "fix": None},
    VERSION,
)


def picture(tmp_path: Path, app_id: int | None, gh: Gh) -> tuple[Ran, Picture]:
    """status's picture of the App's repo, its config at origin/HEAD naming app_id or none"""
    config = 'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\n' + (f"app_id = {app_id}\n" if app_id else "")
    root = status_checkout(tmp_path / "repo", config, repo=test_app.REPO)
    home = tmp_path / "home"
    if app_id is not None:
        key = default_key(app_id, home)
        key.parent.mkdir(parents=True)
        key.write_text("not a real key\n", encoding="utf-8")
        key.chmod(0o600)
    reads = Picture(OPEN_ROWS, search=gh)
    host = app_host(tmp_path, home, reads, identity, no_login) if app_id is not None else status_host(tmp_path, reads)
    return shipmill(host, "--repo", str(root), "status", "--text"), reads


def test_s012_7_status_prints_a_notice_with_the_count_three_urls_and_the_fix(tmp_path: Path) -> None:
    ran, reads = picture(tmp_path, test_app.APP_ID, Gh())
    assert ran.code == 0  # a warning beside the verdict: nothing waits to be done
    found = Flagged(FLAGGED_BY)
    fix = f"post the agents' GitHub writes through `{cli_command()} gh ...` so they run as the App"
    # the fix on its own indented line after the notice, as every status fix is (S-011-12)
    assert f"\n    notice: AGENT_AS_PERSON: {found.summary()}\n      fix: {fix}\n" in ran.out
    assert f"{FLAGGED[0]} (by @{HOST})" in ran.out  # #1870: the notice names each record's author
    assert sum(1 for c in reads.gh if c[:3] == ["gh", "api", "graphql"]) == 1


def test_s012_7_status_prints_no_row_when_nothing_is_flagged(tmp_path: Path) -> None:
    ran, reads = picture(tmp_path, test_app.APP_ID, Gh({"data": {"search": {"nodes": []}}}))
    assert ran.code == 0
    assert "AGENT_AS_PERSON" not in ran.out
    assert any(c[:3] == ["gh", "api", "graphql"] for c in reads.gh)


def test_s012_7_a_failed_search_fails_status(tmp_path: Path) -> None:
    ran, _ = picture(tmp_path, test_app.APP_ID, Gh(code=1))
    assert ran.code == 2
    assert re.search(r"gh api graphql failed \(exit 1\)", ran.out)


def test_s012_8_without_app_id_status_makes_no_request_and_prints_no_row(tmp_path: Path) -> None:
    ran, reads = picture(tmp_path, None, Gh())
    assert ran.code == 1  # the gate without an App is the maintainer's step (S-009-5)
    assert "AGENT_AS_PERSON" not in ran.out
    assert not any(c[:2] == ["gh", "api"] for c in reads.gh)


def add_agents(repo: Repo, app_id: int | None) -> None:
    text = repo.read(str(CONFIG_PATH)) + '\n[agents]\nprompt = "/t"\n'
    repo.write(str(CONFIG_PATH), text + (f"app_id = {app_id}\n" if app_id is not None else ""))


def test_s012_7_doctor_warns_with_the_count_three_urls_and_the_fix(repo: Repo) -> None:
    add_agents(repo, 7)
    gh = Gh()
    checks = doctor(repo.root, people=lambda app_id: read("acme/web", gh, NOW, app_id))
    (found,) = [c for c in checks if c.name == "AGENT_AS_PERSON"]
    assert found == a_row("WARN", "AGENT_AS_PERSON", Flagged(FLAGGED_BY).detail(cli_command()))
    assert gh.graphql() == 1
    printed = f"{found.status} {found.name}: {found.detail}"  # as `shipmill doctor` prints it
    assert printed.startswith("WARN AGENT_AS_PERSON: 4 item(s)")
    assert f"{FLAGGED[0]} (by @{HOST})" in printed  # #1870: the check names each record's author


def test_s012_7_doctor_doesnt_warn_on_a_collaborators_own_claude_code_pull_request(repo: Repo) -> None:
    add_agents(repo, 7)
    theirs = {"data": {"search": {"nodes": [node(f"{URL}/pull/60", 1, "User", CLAUDE, login="yossef")]}}}
    checks = doctor(repo.root, people=lambda app_id: read("acme/web", Gh(theirs), NOW, app_id))
    assert [c.status for c in checks if c.name == "AGENT_AS_PERSON"] == ["PASS"]


def test_s012_7_doctor_passes_when_nothing_is_flagged_and_warns_on_a_failed_read(repo: Repo) -> None:
    add_agents(repo, 7)
    passed = [c for c in doctor(repo.root, people=lambda app_id: Flagged(())) if c.name == "AGENT_AS_PERSON"]
    assert [c.status for c in passed] == ["PASS"]
    failed = [
        c
        for c in doctor(repo.root, people=lambda app_id: read("acme/web", Gh(code=1), NOW, app_id))
        if c.name == "AGENT_AS_PERSON"
    ]
    assert [c.status for c in failed] == ["WARN"]
    assert failed[0].detail.startswith(
        "can't read the last 7 days' issues, pull requests, and comments: gh api graphql"
    )

    def no_gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(2, "No such file or directory", "gh")

    missing = [
        c
        for c in doctor(repo.root, people=lambda app_id: read("acme/web", no_gh, NOW, app_id))
        if c.name == "AGENT_AS_PERSON"
    ]
    assert missing[0].status == "WARN" and "can't run gh: " in missing[0].detail


@pytest.mark.parametrize("agents", [False, True])
def test_s012_8_without_app_id_doctor_makes_no_request_and_shows_no_check(repo: Repo, agents: bool) -> None:
    if agents:
        add_agents(repo, None)

    def never(app_id: int) -> Flagged:
        raise AssertionError("no request without app_id")

    assert agent_as_person.NAME not in {c.name for c in doctor(repo.root, people=never)}


def test_s012_7_a_triage_first_line_alone_is_no_marker() -> None:
    # spec 160 (#2960): a verdict carries the agent marker; the `Triage:` prose under it marks nothing
    assert not agent_as_person.strong("Triage: implement")
    assert agent_as_person.strong(f"Triage: implement\n\n{MARKER}")


def test_3041_a_persons_body_a_verdict_pair_opens_is_flagged_signed_or_not() -> None:
    # F-2 of #3038's review: the `Triage:` first line used to flag it; the verdict pair that opens it does
    head = verdicts.pair("implement")
    unsigned = f"{head}\nTriage: **implement**"
    assert MARKER not in unsigned and agent_as_person.strong(unsigned)
    assert agent_as_person.strong(verdicts.verdict("implement"))
    assert agent_as_person.strong(f"\n  \n{unsigned}")  # blank lines before the opening pair
    quoted = f"I disagree with this:\n\n{unsigned}"  # a pair further down opens nothing
    assert not agent_as_person.strong(quoted)
    other = head.replace(":verdict ", ":verdicts ")  # a kind that only starts with verdict
    assert other != head and not agent_as_person.strong(f"{other}\nTriage: **implement**")
