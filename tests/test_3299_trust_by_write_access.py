"""#3299, D-223: an author's trust reads alike whichever token asks. GitHub computes
`authorAssociation` for the token that reads it: an organization member whose membership is
private reads MEMBER to an owner's token and NONE to the App's. Where the association reads NONE
or CONTRIBUTOR, the repo's permission read decides (write, maintain or admin trusts), once per
author per run, failing closed"""

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import state_upstream
from shipmill.commands._doctor.agent_rows import TRUST_ROW, trust_row
from shipmill.domain import author
from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import TrustRead
from shipmill.domain.items import item_text
from shipmill.domain.items.state import trusts
from shipmill.domain.release import veto
from shipmill.domain.release.hub_items import IssueComment
from shipmill.forge import permission
from shipmill.forge.graphql_pages import Runner, Variables
from shipmill.forge.upstream_reads import Product

from . import watch_out as watch
from .test_pr_gate import asked, at, comment, directed, headed, permission_reads, protected, thread
from .test_sweep_reads import BOT, UPGRADE_GH, opener, upgrade_host

__all__ = ["directed"]  # the fixture test_pr_gate's gate reads its checkout from

AT = dt.datetime(2026, 12, 22, tzinfo=dt.UTC)


class Repo:
    """A stand-in gh for the permission read: each login's answer, and every command it ran"""

    def __init__(self, answers: dict[str, subprocess.CompletedProcess[str]]) -> None:
        self.answers = answers
        self.ran: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.ran.append(cmd)
        login = cmd[2].split("/")[-2]
        return self.answers.get(login.casefold(), refused(cmd, 404))


def granted(level: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], 0, json.dumps({"permission": level, "role_name": level}), "")


def refused(cmd: list[str], status: int) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(cmd, 1, "", f"gh: Forbidden (HTTP {status})")


def test_3299_one_author_read_member_by_one_token_and_none_by_another_is_trusted_alike() -> None:
    """The owner's token reads amy as MEMBER, the App's as NONE; with write access on the repo,
    every reader trusts her alike: the domain rule, the triage read's, and the prose rule's"""
    repo = Repo({"amy": granted("admin")})
    with permission.reading("o/r", repo):
        assert author.trusted("MEMBER", "amy")
        assert author.trusted("NONE", "amy")
        assert item_text.trusted("amy", "MEMBER", None) == item_text.trusted("amy", "NONE", None) is True
        assert trusts(Author("amy", Association.MEMBER), None) == trusts(Author("amy", Association.NONE), None)
        assert trusts(Author("amy", Association.NONE), None)
        member = IssueComment("amy", False, "MEMBER", AT, "veto")
        assert veto.by_person(member) == veto.by_person(IssueComment("amy", False, "NONE", AT, "veto")) is True
    assert repo.ran == [["gh", "api", "repos/o/r/collaborators/amy/permission"]]


def test_3299_write_and_maintain_trust_and_a_contributor_is_asked_too() -> None:
    repo = Repo({"wes": granted("write"), "mia": granted("maintain")})
    with permission.reading("o/r", repo):
        assert author.trusted("NONE", "wes")
        assert author.trusted("CONTRIBUTOR", "mia")


def test_3299_an_outsider_with_read_or_none_stays_untrusted() -> None:
    repo = Repo({"rita": granted("read"), "nora": granted("none"), "tess": granted("triage")})
    with permission.reading("o/r", repo):
        assert not author.trusted("NONE", "rita")
        assert not author.trusted("CONTRIBUTOR", "nora")
        assert not author.trusted("NONE", "tess")
        assert not item_text.trusted("rita", "NONE", None)
        assert not trusts(Author("nora", Association.NONE), None)


def test_3299_only_none_and_contributor_are_asked() -> None:
    """A first-time contributor, a first timer and a mannequin are never asked: only an
    association GitHub gives a hidden member is lifted"""
    repo = Repo({"fay": granted("admin")})
    with permission.reading("o/r", repo):
        for association in ("FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "MANNEQUIN"):
            assert not author.trusted(association, "fay")
    assert repo.ran == []


def test_3299_the_permission_is_read_once_per_author_per_run() -> None:
    repo = Repo({"amy": granted("admin"), "rita": granted("read")})
    with permission.reading("o/r", repo) as read:
        for _ in range(3):
            assert author.trusted("NONE", "amy")
            assert author.trusted("NONE", "AMY")  # GitHub logins ignore case
            assert not author.trusted("NONE", "rita")
        assert read.asked() == 2
    assert len(repo.ran) == 2
    with permission.reading("o/r", repo):  # the next run reads again
        assert author.trusted("NONE", "amy")
    assert len(repo.ran) == 3


def test_3299_a_bot_a_deleted_account_and_no_login_are_never_asked() -> None:
    repo = Repo({"dependabot[bot]": granted("admin"), "ghost": granted("admin"), "app": granted("admin")})
    with permission.reading("o/r", repo):
        assert not author.trusted("NONE", "dependabot[bot]")
        assert not author.trusted("CONTRIBUTOR", "app", bot=True)
        assert not author.trusted("NONE", "ghost")
        assert not author.trusted("NONE", None)
        assert not author.trusted("NONE", "not a login")
        assert not veto.by_person(IssueComment("app", True, "NONE", AT, "veto"))
    assert repo.ran == []


def test_3299_a_refused_permission_read_falls_back_to_untrusted() -> None:
    """403, 404, an error running gh, an answer that isn't JSON, and a value GitHub doesn't
    document: each is untrusted, never trusted, and a refusal is named for doctor"""

    def broken(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise OSError("gh: not found")

    answers = {
        "fay": refused([], 403),
        "gus": subprocess.CompletedProcess([], 0, "<html>", ""),
        "hal": subprocess.CompletedProcess([], 0, json.dumps({"permission": "superuser"}), ""),
        "ida": subprocess.CompletedProcess([], 0, json.dumps(["admin"]), ""),
    }
    repo = Repo(answers)
    with permission.reading("o/r", repo) as read:
        for login in ("fay", "gus", "hal", "ida", "jon"):  # jon: 404
            assert not author.trusted("NONE", login)
        assert set(read.refused) == {"fay", "jon"}
    with permission.reading("o/r", broken) as read:
        assert not author.trusted("NONE", "amy")
        assert read.refused == {"amy": None}


def test_3492_a_defect_in_the_read_is_raised_and_reads_as_no_refusal() -> None:
    def defective(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise TypeError("a defect of shipmill's own")

    with permission.reading("o/r", defective) as read, pytest.raises(TypeError, match="defect"):
        author.trusted("NONE", "amy")
    assert read.refused == {}


def test_3299_a_reader_with_no_run_reads_the_association_alone() -> None:
    """Where no run entered a permission read (a test, a read from the cache alone), nothing is
    asked and an outsider by association stays untrusted, as before"""
    assert author.trusted("OWNER", "amy")
    assert not author.trusted("NONE", "amy")
    assert not item_text.trusted("amy", "NONE", None)
    assert author.trusted("NONE", "amy", permission=lambda login: "admin")


def test_3299_the_app_and_the_bot_login_keep_their_rule() -> None:
    """The --bot-login is trusted by its login, never by the permission read (D-62)"""
    repo = Repo({})
    with permission.reading("o/r", repo):
        assert item_text.trusted("shipmill-app[bot]", "NONE", "shipmill-app[bot]")
        assert not item_text.trusted("other-app[bot]", "NONE", "shipmill-app[bot]")
    assert repo.ran == []


def test_3299_doctor_names_a_writer_the_apps_token_cant_read_with_the_workaround() -> None:
    def refusing(app_id: int, repo: str) -> TrustRead:
        return TrustRead("amy", 403)

    found = trust_row(7, "o/r", refusing)
    assert found is not None and found.status == "WARN" and found.name == TRUST_ROW
    assert "@amy" in found.detail and "o/r" in found.detail and "403" in found.detail
    assert "direct collaborator" in found.detail and "membership public" in found.detail

    passed = trust_row(7, "o/r", lambda app_id, repo: TrustRead("amy", 200))
    assert passed is not None and passed.status == "PASS"
    assert trust_row(7, "o/r", lambda app_id, repo: None) is None

    def failing(app_id: int, repo: str) -> TrustRead:
        raise ShipmillError("GitHub is out of reach")

    unchecked = trust_row(7, "o/r", failing)
    assert unchecked is not None and unchecked.status == "WARN" and "out of reach" in unchecked.detail


def test_3299_pr_gate_takes_the_answer_of_a_contributor_with_write_access(tmp_path: Path, directed: Path) -> None:
    """The gate's token reads romamo as CONTRIBUTOR; his admin access makes his recommended answer
    count, as it does read as OWNER, and with read access alone the question still waits"""
    answered = thread(asked(), comment("1", at(12), association="CONTRIBUTOR"))
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), answered, permissions={"romamo": "admin"})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "romamo" in permission_reads(tmp_path)


def test_3299_pr_gate_keeps_the_question_for_a_contributor_with_read_access(tmp_path: Path, directed: Path) -> None:
    answered = thread(asked(), comment("1", at(12), association="CONTRIBUTOR"))
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), answered, permissions={"romamo": "read"})
    assert proc.returncode == 5, proc.stdout + proc.stderr


def test_3299_runs_leave_in_any_order_and_none_is_left_behind() -> None:
    """A moved script's main runs in the watch's process, on another thread: its run enters and
    leaves inside the watch's, in whatever order, and every read is gone once both left"""
    outer, inner = Repo({"amy": granted("admin")}), Repo({"amy": granted("read")})
    first, second = permission.reading("o/r", outer), permission.reading("o/r", inner)
    first.__enter__()
    second.__enter__()
    assert not author.trusted("NONE", "amy")  # the newest run answers
    first.__exit__(None, None, None)
    assert not author.trusted("NONE", "amy")
    second.__exit__(None, None, None)
    assert not author.trusted("NONE", "amy")
    assert len(outer.ran) == 0 and len(inner.ran) == 1
    with permission.reading("o/r", outer):
        assert author.trusted("NONE", "amy")


def test_3299_the_gates_in_process_sweep_trusts_an_opener_with_write_access(tmp_path: Path) -> None:
    """The gate reads the watch in its process (watch.gate_read, S-148-10), not through the
    watch's command line: its --trusted-only sweep asks the repo's permission read too, so an
    upgrade issue opened by a writer whose association reads NONE is pending, as it is to an
    owner's token"""
    host = upgrade_host(tmp_path)
    fakes = host.tmp / "fakes"
    granting = UPGRADE_GH.replace(
        "else:\n    sys.exit",
        'elif "repos/o/r/collaborators/amy/permission" in joined:\n'
        '    print(json.dumps({"permission": "write"}))\n'
        "else:\n    sys.exit",
    )
    (fakes / "gh").write_text(granting.replace("{python}", sys.executable), encoding="utf-8")
    host.env["FAKE_OPENERS"] = json.dumps({"50": opener("NONE", "amy")})
    words = ["o/r", "--repo-dir", str(host.work), "--json", "--sweep", "--trusted-only", "--bot-login", BOT]
    read = watch.gate_read(words, host.env)
    assert "UPGRADE_PENDING" in {r.state for r in read.rows}, read


def reporting(number: int, login: str) -> Runner:
    """A repo's runner for `state upstream`: one open upstream report, numbered number, opened by
    login with the association NONE, and that report's own read"""
    who = {"__typename": "User", "login": login}

    def run(query: str, variables: Variables) -> dict[str, Any]:
        if "issues(states: OPEN" in query:
            nodes = [{"number": number, "author": who, "authorAssociation": "NONE"}]
            return {"data": {"repository": {"issues": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}
        issue = {
            "number": number,
            "body": "a report",
            "createdAt": "2026-12-01T00:00:00Z",
            "lastEditedAt": None,
            "author": who,
            "authorAssociation": "NONE",
            "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "upstream"}]},
            "comments": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []},
            "subIssues": {"pageInfo": {"hasNextPage": False}, "nodes": []},
            "blockedBy": {"pageInfo": {"hasNextPage": False}, "nodes": []},
        }
        return {"data": {"repository": {"issue": issue}}}

    return run


def test_3299_an_author_is_never_trusted_by_another_repos_permission() -> None:
    """The watch enters the home repo's read and runs `state upstream` in its process: a listed
    repo's report is judged by that repo's permission, never the home repo's, so alice, who
    can write to home/repo and reads NONE on comp/lib, stays an outsider there; with no read
    of comp/lib's entered, the association alone decides. bob's report on home/repo is still
    trusted by his write access there"""
    repo = Repo({"alice": granted("write"), "bob": granted("write")})
    runners = {"home/repo": reporting(3, "bob"), "comp/lib": reporting(7, "alice")}
    product = Product("home/repo", ["comp/lib"], lambda name: runners[name])
    with permission.reading("home/repo", repo):
        rows = {r.ref: r.state for r in state_upstream.rows_of(product, None)}
    assert rows["comp/lib#7"] == "UNTRUSTED"
    assert rows["home/repo#3"] != "UNTRUSTED"
    assert repo.ran == [["gh", "api", "repos/home/repo/collaborators/bob/permission"]]


def test_3299_a_run_entered_inside_a_run_of_the_same_repo_asks_no_login_again() -> None:
    """The watch enters the repo's read, then runs the triage and intake reads in its process,
    each entering the same repo's read: an author is still asked once in the watch's run (G-15)"""
    repo = Repo({"amy": granted("admin")})
    with permission.reading("o/r", repo) as watch:
        assert author.trusted("NONE", "amy")
        with permission.reading("O/R", repo) as triage:
            assert author.trusted("NONE", "amy")
            assert triage is watch
        with permission.reading("o/other", repo):  # another repo's run reads its own
            assert author.trusted("NONE", "amy")
    assert repo.ran == [
        ["gh", "api", "repos/o/r/collaborators/amy/permission"],
        ["gh", "api", "repos/o/other/collaborators/amy/permission"],
    ]
