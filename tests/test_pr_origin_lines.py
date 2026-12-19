"""Spec 119: a pull request's body carries its origin as `Shipmill-Session:` and
`Shipmill-Origin:` lines, which `shipmill gh` reads from the body it would send before any token
(S-119-1, S-119-2), writes in a gate session (S-119-4), and keeps on a body edit (S-119-6); the
gate names its session in the env it starts it with (S-119-3). No test reaches the network:
GitHub is MintApi, openssl FakeSigner, and gh Runner"""

import io
import json
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill.agent_marker import PAIR
from shipmill.app_gh import carries_origin, read_origin
from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.gate import GATE_SESSION, SESSION_ENV, ClaudeCli

from .conftest import TEMPLATES, guarded_home, no_auto_maintenance
from .test_agent_marker import Current
from .test_app import REPO, FakeSigner, key_file
from .test_app_gh import HAND, WITH_APP, Host, Runner, checkout, default_branch
from .test_app_token import FAKE_GH, MintApi, executable
from .test_gate_headless import Spawned

SESSION = "0b8f3c52-6a3e-4d55-9a8e-6d1f3f0b2a11"
OTHER = "5d0c1e2f-3a4b-4c5d-8e6f-7a8b9c0d1e2f"
STEERED = f"Shipmill-Session: {SESSION}\nShipmill-Origin: steered"
GATE_LINES = f"Shipmill-Session: {SESSION}\nShipmill-Origin: gate"
PULLS = f"repos/{REPO}/pulls"
Gate = dict[str, str] | None  # the session env shipmill gh runs in, past PATH
Command = Callable[[str], list[str]]  # a body in, shipmill gh's args that open a pull request with it out


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes, record, home = tmp_path / "fakes", tmp_path / "record", tmp_path / "home"
    for folder in (fakes, record, home):
        folder.mkdir()
    executable(fakes / "gh", FAKE_GH)
    return Host(fakes, record, guarded_home(home))


def _connected(tree: Path) -> None:
    root = checkout(tree, WITH_APP)
    no_auto_maintenance(root)  # nothing of git's may change the template while it's copied
    default_branch(root, {})


def connected(tmp_path: Path) -> Path:
    """A checkout with the App and a default branch without docs/product.md, so no plan is read;
    a copy of the session's one (#3137)"""
    TEMPLATES.copy(tmp_path, "test_pr_origin_lines.connected", _connected)
    key_file(tmp_path)
    return tmp_path / "demo"


def run(
    root: Path, host: Host, args: list[str], *, stdin: str = "", current: Current | None = None, env: Gate = None
) -> tuple[Runner, MintApi, int]:
    """gh's runner, the App's token mints, and shipmill gh's exit code for args"""
    runner, api = Runner(), MintApi()
    code = main(
        ["--repo", str(root), "gh", "--app-key", str(root.parent / "app.pem"), *args],
        api=api,
        signer=FakeSigner(),
        stdin=io.StringIO(stdin),
        environ=host.env(**(env or {})),
        home=host.home,
        gh_runner=runner,
        gh_capture=current or Current(),
    )
    return runner, api, code


def refused(root: Path, host: Host, args: list[str], *, stdin: str = "", env: Gate = None) -> str:
    """The refusal's text: exit 2 (cli.run prints a ReleaseError), before any token, gh never run"""
    runner, api = Runner(), MintApi()
    with pytest.raises(ReleaseError) as raised:
        main(
            ["--repo", str(root), "gh", "--app-key", str(root.parent / "app.pem"), *args],
            api=api,
            signer=FakeSigner(),
            stdin=io.StringIO(stdin),
            environ=host.env(**(env or {})),
            home=host.home,
            gh_runner=runner,
        )
    assert runner.calls == [] and api.posts == []  # no token minted, gh never ran
    return str(raised.value)


def create(body: str) -> list[str]:
    return ["pr", "create", "--title", "t", "--body", body]


def api_create(body: str) -> list[str]:
    return ["api", PULLS, "-f", "head=b", "-f", f"body={body}"]


def body_sent(argv: list[str]) -> str:
    """The body gh ran with: its --body, or its `-f body=` field"""
    if "--body" in argv:
        return argv[argv.index("--body") + 1]
    [field] = [arg for arg in argv if arg.startswith("body=")]
    return field.removeprefix("body=")


# -- S-119-1: outside a gate session the body carries both lines, well formed ---------------------


@pytest.mark.parametrize(
    ("body", "keys"),
    [
        ("x", ["Shipmill-Session: missing", "Shipmill-Origin: missing"]),
        ("x\n\nShipmill-Origin: hand", ["Shipmill-Session: missing"]),
        ("x\n\nShipmill-Session: none", ["Shipmill-Origin: missing"]),
        (f"x\n\n{HAND}\nShipmill-Session: none", ["Shipmill-Session: given 2 times"]),
        (f"x\n\n{HAND}\nShipmill-Origin: hand", ["Shipmill-Origin: given 2 times"]),
        ("Shipmill-Session: none\nShipmill-Origin: robot", ["Shipmill-Origin: 'robot' is out of form"]),
        ("Shipmill-Session: none\nShipmill-Origin: unknown", ["Shipmill-Origin: 'unknown' is out of form"]),
        (f"Shipmill-Session: {SESSION.upper()}\nShipmill-Origin: steered", ["Shipmill-Session: '0B8F3C52"]),
        ("Shipmill-Session: abc\nShipmill-Origin: steered", ["Shipmill-Session: 'abc' is out of form"]),
        ("Shipmill-Session: none\nShipmill-Origin: steered", ["Shipmill-Session: none with Shipmill-Origin: steered"]),
        (f"Shipmill-Session: {SESSION}\nShipmill-Origin: hand", ["Shipmill-Session: a session's id with"]),
    ],
)
@pytest.mark.parametrize("command", [create, api_create])
def test_s119_1_a_body_whose_lines_dont_hold_exits_2_naming_each_key_before_any_token(
    tmp_path: Path, host: Host, body: str, keys: list[str], command: Command
) -> None:
    said = refused(connected(tmp_path), host, command(body))
    assert "is refused: the body's origin lines don't hold (spec 119)" in said
    problems = said.splitlines()[1:]
    assert len(problems) == len(keys)
    for problem, key in zip(problems, keys, strict=True):
        assert problem.startswith(f"  {key}")


@pytest.mark.parametrize("lines", [HAND, STEERED, "  Shipmill-Session: none\n  Shipmill-Origin:hand"])
def test_s119_1_a_body_with_both_lines_well_formed_runs_gh_with_the_body_as_given(
    tmp_path: Path, host: Host, lines: str
) -> None:
    body = f"Fixes #7\n\n{lines}"
    runner, _, code = run(connected(tmp_path), host, create(body))
    assert code == 7
    [(argv, _)] = runner.calls
    assert body_sent(argv) == f"{body}\n\n{PAIR}"  # only marked (spec 050)


def test_s119_1_a_rest_create_with_both_lines_runs_gh(tmp_path: Path, host: Host) -> None:
    runner, _, code = run(connected(tmp_path), host, api_create(f"x\n\n{STEERED}"))
    assert code == 7
    [(argv, _)] = runner.calls
    assert body_sent(argv) == f"x\n\n{STEERED}\n\n{PAIR}"


@pytest.mark.parametrize("flag", ["--body-file", "-F"])
def test_s119_1_a_body_file_and_stdin_are_read_as_gh_would_send_them(tmp_path: Path, host: Host, flag: str) -> None:
    root = connected(tmp_path)
    bad, good = tmp_path / "bad.md", tmp_path / "good.md"
    bad.write_text("x\n", encoding="utf-8")
    good.write_text(f"x\n\n{HAND}\n", encoding="utf-8")
    pr = ["pr", "create", "--title", "t", flag]
    assert "Shipmill-Origin: missing" in refused(root, host, [*pr, str(bad)])
    assert "Shipmill-Origin: missing" in refused(root, host, [*pr, "-"], stdin="x\n")
    assert "Shipmill-Origin: missing" in refused(root, host, ["api", PULLS, "-F", f"body=@{bad}"])
    assert "Shipmill-Origin: missing" in refused(root, host, ["api", PULLS, "-F", "body=@-"], stdin="x\n")
    for args, stdin in (([*pr, str(good)], ""), ([*pr, "-"], f"x\n\n{HAND}\n")):
        runner, _, code = run(root, host, args, stdin=stdin)
        assert code == 7 and body_sent(runner.calls[0][0]) == f"x\n\n{HAND}\n\n{PAIR}"


@pytest.mark.parametrize("flag", [["--fill"], ["--fill-first"], ["--fill-verbose"], ["--recover", "r.json"]])
def test_s119_1_a_flag_by_which_gh_may_send_another_body_is_refused(
    tmp_path: Path, host: Host, flag: list[str]
) -> None:
    said = refused(connected(tmp_path), host, [*create(f"x\n\n{HAND}"), *flag])
    assert f"gh pr create {flag[0]} is refused: gh may send a body from it" in said


def test_s119_1_other_writes_need_no_origin_lines(tmp_path: Path, host: Host) -> None:
    root = connected(tmp_path)
    for args in (["pr", "comment", "7", "--body", "x"], ["issue", "create", "--title", "t", "--body", "x"]):
        runner, _, code = run(root, host, args)
        assert code == 7 and len(runner.calls) == 1


def test_s119_1_lines_are_read_one_to_a_line_and_well_formed() -> None:
    assert read_origin(f"text\n\n{STEERED}\n")[0] is not None
    assert read_origin(f"text Shipmill-Session: {SESSION}\nShipmill-Origin: steered")[1] == [
        "Shipmill-Session: missing"
    ]


def test_s119_1_a_key_is_read_without_case_as_the_merge_reads_it() -> None:
    """A body read alike at create and at merge (credit.carried_origin reads keys without case)"""
    assert read_origin(f"shipmill-session: {SESSION}\nSHIPMILL-ORIGIN: steered")[0] is not None
    assert read_origin(f"shipmill-session: none\n\n{HAND}")[1] == ["Shipmill-Session: given 2 times; write it once"]


def test_s119_4_a_lowercase_key_in_a_gate_session_is_read_not_added_to(tmp_path: Path, host: Host) -> None:
    """A lowercase line is one the merge counts, so the gate refuses it rather than add a second pair"""
    assert carries_origin("shipmill-origin: steered")
    said = refused(connected(tmp_path), host, create("x\n\nshipmill-origin: steered"), env={GATE_SESSION: "1"})
    assert "  Shipmill-Session: missing" in said.splitlines()


# -- S-119-2: origin gate only from a session the gate started ------------------------------------


@pytest.mark.parametrize("gate", [None, "0", "true"])
@pytest.mark.parametrize("command", [create, api_create])
def test_s119_2_origin_gate_outside_a_gate_session_exits_2(
    tmp_path: Path, host: Host, gate: str | None, command: Command
) -> None:
    env = {} if gate is None else {GATE_SESSION: gate}
    said = refused(connected(tmp_path), host, command(f"x\n\n{GATE_LINES}"), env=env)
    assert "`Shipmill-Origin: gate` is written only by a session shipmill gate started" in said


# -- S-119-3: the gate names its session in the session's env -------------------------------------


def test_s119_3_a_headless_session_carries_its_id_beside_the_gate_signal(tmp_path: Path) -> None:
    spawned = Spawned()
    session = uuid.UUID(SESSION)
    claude = ClaudeCli([], run=spawned.runner, spawn=spawned, environ={"PATH": "/usr/bin"})
    claude.start(tmp_path, "n", "prompt", session, tmp_path / "log", maintainer="octocat")
    [(cmd, _, _)] = spawned.commands
    env = json.loads(cmd[cmd.index("--settings") + 1])["env"]
    assert (env[GATE_SESSION], env[SESSION_ENV]) == ("1", SESSION)
    assert cmd[cmd.index("--session-id") + 1] == env[SESSION_ENV]
    assert SESSION_ENV not in spawned.envs[0]  # the session's tools get it, not claude's own process env


# -- S-119-4: in a gate session shipmill gh writes both lines --------------------------------------


@pytest.mark.parametrize(
    ("env", "session"),
    [
        ({SESSION_ENV: SESSION}, SESSION),
        ({SESSION_ENV: SESSION.upper()}, SESSION),  # the same id, written lowercase
        ({}, "none"),  # a session of an older gate
    ],
)
@pytest.mark.parametrize("command", [create, api_create])
def test_s119_4_a_body_with_neither_line_gets_both_above_the_marker(
    tmp_path: Path, host: Host, env: dict[str, str], session: str, command: Command
) -> None:
    runner, _, code = run(connected(tmp_path), host, command("Fixes #7\n"), env={GATE_SESSION: "1", **env})
    assert code == 7
    [(argv, _)] = runner.calls
    assert body_sent(argv) == f"Fixes #7\n\nShipmill-Session: {session}\nShipmill-Origin: gate\n\n{PAIR}"


def test_s119_4_an_empty_body_gets_the_lines_and_the_marker(tmp_path: Path, host: Host) -> None:
    runner, _, _ = run(connected(tmp_path), host, create(""), env={GATE_SESSION: "1", SESSION_ENV: SESSION})
    assert body_sent(runner.calls[0][0]) == f"{GATE_LINES}\n\n{PAIR}"


def test_s119_4_a_body_naming_its_own_lines_runs_as_given(tmp_path: Path, host: Host) -> None:
    runner, _, _ = run(
        connected(tmp_path), host, create(f"x\n\n{GATE_LINES}"), env={GATE_SESSION: "1", SESSION_ENV: SESSION}
    )
    assert body_sent(runner.calls[0][0]) == f"x\n\n{GATE_LINES}\n\n{PAIR}"


@pytest.mark.parametrize(
    ("lines", "named"),
    [
        (STEERED, f"`Shipmill-Session: {SESSION}` and `Shipmill-Origin: steered`"),
        (HAND, "`Shipmill-Session: none` and `Shipmill-Origin: hand`"),
        (
            f"Shipmill-Session: {OTHER}\nShipmill-Origin: gate",
            f"`Shipmill-Session: {OTHER}` and `Shipmill-Origin: gate`",
        ),
    ],
)
@pytest.mark.parametrize("command", [create, api_create])
def test_s119_4_lines_naming_another_origin_or_session_exit_2_naming_both_values(
    tmp_path: Path, host: Host, lines: str, named: str, command: Command
) -> None:
    said = refused(connected(tmp_path), host, command(f"x\n\n{lines}"), env={GATE_SESSION: "1", SESSION_ENV: SESSION})
    assert f"the body names {named}" in said
    assert f"this session shipmill gate started is `Shipmill-Session: {SESSION}` and `Shipmill-Origin: gate`" in said


def test_s119_4_a_single_line_in_a_gate_session_is_refused_naming_the_other(tmp_path: Path, host: Host) -> None:
    said = refused(connected(tmp_path), host, create("x\n\nShipmill-Origin: gate"), env={GATE_SESSION: "1"})
    assert "  Shipmill-Session: missing" in said.splitlines()


def test_s119_4_a_malformed_session_env_exits_2(tmp_path: Path, host: Host) -> None:
    said = refused(connected(tmp_path), host, create("x"), env={GATE_SESSION: "1", SESSION_ENV: "s-1"})
    assert "SHIPMILL_SESSION is 's-1', no session id" in said


# -- S-119-6: a pull request's body edit keeps its origin lines -------------------------------------


@pytest.mark.parametrize(
    "edit",
    [
        ["pr", "edit", "7", "--body", "new"],
        ["pr", "edit", "7", "--body-file", "-"],
        ["api", "-X", "PATCH", f"{PULLS}/7", "-f", "body=new"],
    ],
)
def test_s119_6_an_edit_without_the_lines_gets_the_current_ones_back_above_the_marker(
    tmp_path: Path, host: Host, edit: list[str]
) -> None:
    current = Current(body=f"old\n\n{STEERED}\n\n{PAIR}")
    runner, _, code = run(connected(tmp_path), host, edit, stdin="new", current=current)
    assert code == 7
    [(argv, _)] = runner.calls
    assert body_sent(argv) == f"new\n\n{STEERED}\n\n{PAIR}"


def test_s119_6_an_edit_keeping_the_same_lines_runs_as_given(tmp_path: Path, host: Host) -> None:
    current = Current(body=f"old\n\n{STEERED}\n\n{PAIR}")
    body = f"new\n\n{STEERED}\n\n{PAIR}"
    runner, _, code = run(connected(tmp_path), host, ["pr", "edit", "7", "--body", body], current=current)
    assert code == 7 and body_sent(runner.calls[0][0]) == body


@pytest.mark.parametrize(
    "lines", [HAND, f"Shipmill-Session: {OTHER}\nShipmill-Origin: steered", "Shipmill-Origin: steered"]
)
@pytest.mark.parametrize("api", [False, True])
def test_s119_6_an_edit_naming_another_origin_or_session_exits_2_without_running_gh(
    tmp_path: Path, host: Host, lines: str, api: bool
) -> None:
    current = Current(body=f"old\n\n{STEERED}\n\n{PAIR}")
    edit = (
        ["api", "-X", "PATCH", f"{PULLS}/7", "-f", f"body=new\n\n{lines}"]
        if api
        else ["pr", "edit", "7", "--body", f"new\n\n{lines}"]
    )
    runner = Runner()
    with pytest.raises(ReleaseError, match="is refused"):
        main(
            ["--repo", str(connected(tmp_path)), "gh", "--app-key", str(tmp_path / "app.pem"), *edit],
            api=MintApi(),
            signer=FakeSigner(),
            stdin=io.StringIO(""),
            environ=host.env(),
            home=host.home,
            gh_runner=runner,
            gh_capture=current,
        )
    assert runner.calls == []  # the edit never ran; only its current body was read
    assert len(current.calls) == 1


def test_s119_6_a_pull_request_opened_before_the_lines_is_edited_as_before(tmp_path: Path, host: Host) -> None:
    current = Current(body=f"old\n\n{PAIR}")
    runner, _, code = run(connected(tmp_path), host, ["pr", "edit", "7", "--body", "new"], current=current)
    assert code == 7 and body_sent(runner.calls[0][0]) == f"new\n\n{PAIR}"


def test_s119_6_an_issue_edit_keeps_no_lines(tmp_path: Path, host: Host) -> None:
    current = Current(body=f"old\n\n{STEERED}\n\n{PAIR}")
    runner, _, code = run(connected(tmp_path), host, ["issue", "edit", "7", "--body", "new"], current=current)
    assert code == 7 and body_sent(runner.calls[0][0]) == f"new\n\n{PAIR}"


# #2744: the issues path edits a pull request's body too, so its edit keeps the lines as well
ISSUES = f"repos/{REPO}/issues"


def pull_record(body: str) -> Current:
    """The current record of issue 7 that is a pull request, as GitHub's issues endpoint gives it"""
    pull = {"url": f"https://api.github.com/{PULLS}/7"}
    return Current(out=json.dumps({"id": 1, "body": body, "pull_request": pull}))


def test_s119_6_an_issues_path_edit_of_a_pull_request_gets_the_current_lines_back(tmp_path: Path, host: Host) -> None:
    current = pull_record(f"old\n\n{STEERED}\n\n{PAIR}")
    edit = ["api", "-X", "PATCH", f"{ISSUES}/7", "-f", "body=new"]
    runner, _, code = run(connected(tmp_path), host, edit, current=current)
    assert code == 7
    [(argv, _)] = runner.calls
    assert body_sent(argv) == f"new\n\n{STEERED}\n\n{PAIR}"


def test_s119_6_an_issues_path_edit_naming_another_session_exits_2_without_running_gh(
    tmp_path: Path, host: Host
) -> None:
    current = pull_record(f"old\n\n{STEERED}\n\n{PAIR}")
    lines = f"Shipmill-Session: {OTHER}\nShipmill-Origin: steered"
    edit = ["api", "-X", "PATCH", f"{ISSUES}/7", "-f", f"body=new\n\n{lines}"]
    runner = Runner()
    with pytest.raises(ReleaseError, match="an edit keeps its origin"):
        main(
            ["--repo", str(connected(tmp_path)), "gh", "--app-key", str(tmp_path / "app.pem"), *edit],
            api=MintApi(),
            signer=FakeSigner(),
            stdin=io.StringIO(""),
            environ=host.env(),
            home=host.home,
            gh_runner=runner,
            gh_capture=current,
        )
    assert runner.calls == [] and len(current.calls) == 1


def test_s119_6_an_issues_path_edit_of_an_issue_keeps_no_lines(tmp_path: Path, host: Host) -> None:
    current = Current(body=f"old\n\n{STEERED}\n\n{PAIR}")  # no pull_request key: a plain issue
    edit = ["api", "-X", "PATCH", f"{ISSUES}/7", "-f", "body=new"]
    runner, _, code = run(connected(tmp_path), host, edit, current=current)
    assert code == 7 and body_sent(runner.calls[0][0]) == f"new\n\n{PAIR}"


@pytest.mark.parametrize("path", [f"repos/{REPO}/ISSUES/7", f"repos/{REPO}/Pulls/7"])
def test_s119_6_the_edit_path_is_read_without_case(tmp_path: Path, host: Host, path: str) -> None:
    # gh api's endpoints match without case (_API_EDITS), so the pull request's path does too
    current = pull_record(f"old\n\n{STEERED}\n\n{PAIR}")
    runner, _, code = run(connected(tmp_path), host, ["api", "-X", "PATCH", path, "-f", "body=new"], current=current)
    assert code == 7 and body_sent(runner.calls[0][0]) == f"new\n\n{STEERED}\n\n{PAIR}"
