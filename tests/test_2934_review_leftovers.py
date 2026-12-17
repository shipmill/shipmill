"""#2934: the leftovers of spec 158's build reviews. Every login check reads a login as GitHub
serves it (a legacy login's trailing hyphen or `--`, a managed user's `_shortcode`, #2926); the
facts take an unfilled placeholder only in the `{Bk}` form specs.py split writes, and a revert
marker only naming pull requests from #1; and an operation that wrote, then failed, or whose
cache didn't open after its write, still drops its items' rows and reports its own result"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill import agents, app_gh, app_login, asking, gate, item_cache, model, question_family, status, walk
from shipmill.agent_marker import marked
from shipmill.errors import ReleaseError
from shipmill.model import ItemRef
from shipmill.state import intake as ist
from shipmill.state import triage
from shipmill.state import watch as ws

from . import threads
from .test_app import REPO
from .test_app_gh import checkout, host
from .test_s158_settle import ASK, BY, CONTROL, HOST_CONFIG, Gh, cached, run, seed
from .test_s158_triage_facts import REPO as FACTS_REPO
from .test_s158_triage_facts import issue, said

__all__ = ["host"]  # the fixture, shared with test_app_gh

# Logins GitHub serves that today's sign-up grammar refuses (#2926)
SERVED = ("amy-", "amy--b", "amy_ab12")


# -- 1. every login check reads a login as GitHub serves it ------------------------------------


@pytest.mark.parametrize("login", SERVED)
def test_a_role_holder_may_be_any_login_github_serves(login: str) -> None:
    assert str(agents.Login(login)) == login


@pytest.mark.parametrize("login", ("amy[bot]", "@org/team", "amy b", ""))
def test_a_role_holder_is_still_no_bot_team_or_text(login: str) -> None:
    with pytest.raises(ReleaseError):
        agents.Login(login)


@pytest.mark.parametrize("login", SERVED)
def test_ask_to_takes_any_login_github_serves(login: str) -> None:
    assert asking._login("decision ask", f"@{login}") is None
    assert asking._login("decision ask", "amy b") is not None


@pytest.mark.parametrize("login", SERVED)
def test_a_bare_mention_of_any_login_github_serves_is_caught(login: str) -> None:
    assert app_gh.bare_mention(f"Thanks @{login} for the report") == login
    assert app_gh.bare_mention(f"Thanks `@{login}` for the report") is None


@pytest.mark.parametrize("login", SERVED)
def test_the_hosts_status_login_may_be_any_login_github_serves(login: str) -> None:
    write = app_gh.StatusWrite("gh issue comment", None, 7, "Rebased")
    assert app_gh.status_login(lambda argv, env: (0, f"{login}\n"), Path("gh"), {}, write) == login


@pytest.mark.parametrize("login", SERVED)
def test_a_decision_note_by_any_login_github_serves_counts(login: str) -> None:
    body = f"{triage.DECISION_NOTE_MARKER}\nDecided by `@{login}`, recorded by shipmill\n\nChoice: keep it"
    assert triage.legacy_decision_note(body) == {"by": login, "choice": "keep it", "until": None}


@pytest.mark.parametrize("login", SERVED)
def test_the_gates_host_may_be_any_login_github_serves(login: str, tmp_path: Path) -> None:
    assert gate.host_login(tmp_path, lambda cmd, cwd: f"{login}\n") == login


@pytest.mark.parametrize("login", SERVED)
def test_the_walk_reads_an_assignee_of_any_login_github_serves(login: str) -> None:
    assert walk.assignee_logins({"number": 3, "assignees": {"nodes": [{"login": login}]}}) == [login]


# -- 2. an unfilled placeholder is the {Bk} split writes ---------------------------------------


@pytest.mark.parametrize("key", ("foo", "B0", "b1", "B01", "Bx"))
def test_a_placeholder_key_is_the_form_the_split_writes(key: str) -> None:
    with pytest.raises(ReleaseError, match="placeholder"):
        model.DependsLines(unfilled=(key,))
    assert model.DependsLines(unfilled=("B1", "B12")).unfilled == ("B1", "B12")


def test_a_brace_word_on_a_depends_on_line_is_malformed_not_unfilled() -> None:
    # the parser, left for spec 160 part 3e-3; the read extracts nothing from the lines (#2960)
    assert triage.unfilled_dependencies({"body": "Depends on #{foo}\n\nDepends on #{B2}"}) == ["B2"]
    facts = triage.issue_facts(issue(body="Depends on #{foo}\n\nDepends on #{B2}"), FACTS_REPO)
    assert (facts.depends.unfilled, facts.depends.malformed) == ((), ())


# -- 3. a revert marker names pull requests from #1 --------------------------------------------


def test_a_revert_marker_naming_pull_request_0_is_no_revert() -> None:
    marker = marked("#0 was reverted by #5.\n<!-- shipmill:reverted pull=#0 by=#5 -->")
    assert triage.revert_mark(marker) is None
    facts = triage.issue_facts(issue(said(marker)), FACTS_REPO)
    assert [c.reverted for c in facts.comments] == [None, None]  # the marker's and the body's reading
    assert triage.revert_mark(marked("#4 was reverted by #05.\n<!-- shipmill:reverted pull=#4 by=#05 -->")) is None
    assert triage.revert_mark(threads.reverted(4, 5)) == model.RevertMark(4, 5)


# -- 4. a write that failed after it wrote, and a cache that doesn't open after a write --------


@dataclass
class EditFails(Gh):
    """gh whose `issue edit` fails: a label step after the comment"""

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        if list(argv[1:3]) == ["issue", "edit"]:
            self.calls.append(list(argv[1:]))
            return 1, "HTTP 502"
        return super().__call__(argv, env)


@pytest.mark.parametrize(
    ("operation", "args"),
    (
        ("decision ask", ("decision", "ask", "7", *ASK)),  # operations.Written
        ("project hold", ("project", "hold", "7", *BY)),  # moves.StepFailed
    ),
)
def test_an_operation_that_wrote_then_failed_drops_its_items_row(
    tmp_path: Path, host: object, capsys: pytest.CaptureFixture[str], operation: str, args: tuple[str, ...]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    folder = seed(root, [ItemRef(REPO, 7)])
    code = run(root, host, EditFails(labels=("project",)), [*args, "--json"])  # type: ignore[arg-type]
    found = json.loads(capsys.readouterr().out)
    assert code != 0 and found["ok"] is False and found["operation"] == operation
    assert found["written"] == f"https://github.com/{REPO}/issues/7#issuecomment-1"
    assert cached(folder, [ItemRef(REPO, 7), CONTROL]) == {CONTROL}


def test_a_cache_that_doesnt_open_after_a_write_leaves_the_writes_result(
    tmp_path: Path, host: object, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    folder = item_cache.state_folder(root)
    assert folder is not None
    (folder / item_cache.NAME).mkdir(parents=True)  # sqlite can't open a folder
    code = run(root, host, Gh(), ["decision", "note", "7", "--text", "keep it", *BY, "--json"])  # type: ignore[arg-type]
    out, err = capsys.readouterr()
    found = json.loads(out)
    assert code == 0 and found["ok"] is True
    assert found["result"]["comment"] == f"https://github.com/{REPO}/issues/7#issuecomment-1"
    assert "item cache" in err and str(ItemRef(REPO, 7)) in err


# -- 1, F-1 of the review: the relays' DECISION_BY, the mentions and the remaining login checks --


@pytest.mark.parametrize("login", SERVED)
@pytest.mark.parametrize("form", ("`@{}`, relayed by shipmill", "@{}, relayed by shipmill", "@{}"))
def test_a_relay_by_any_login_github_serves_names_it(login: str, form: str) -> None:
    line = "Decision by " + form.format(login)
    found = question_family.DECISION_BY.match(line)  # the legacy relay's header, part 4's migration reads it
    assert found is not None and login in (found[1], found[2])
    credited = question_family.DECISION_BY_NAMED.match(line)
    assert credited is not None and login in (credited["bare"], credited["span"])


@pytest.mark.parametrize("login", SERVED)
def test_a_mention_of_any_login_github_serves_is_read(login: str) -> None:
    # a check-waiting's login is its pair's `who` now, no mention read from prose (spec 160 part 3d)
    assert triage.USER.fullmatch(login) is not None and ist.USER.fullmatch(login) is not None


@pytest.mark.parametrize("login", SERVED)
def test_the_remaining_login_checks_take_any_login_github_serves(login: str) -> None:
    assert str(app_login.UserLogin(login)) == login
    assert ws.LOGIN.fullmatch(login) is not None and status.LOGIN.fullmatch(login) is not None


def test_a_user_login_is_still_no_bot() -> None:
    with pytest.raises(ReleaseError):
        app_login.UserLogin("amy[bot]")
