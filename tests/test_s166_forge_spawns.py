"""Spec 166 build 10 (#3276): forge's routed spawns and marked writes. The spawns spec 155 names
and `app_gh.tee_gh` run gh through `forge.call`, which records each in the call ledger, and no
other gh process starts outside gh_call's spawn and the exceptions spec 155 names (F-7, S-155-2);
each place that puts an App token in gh's environment names its bucket beside it (S-155-3); and a
marked write carries the `call` pair `domain.codec` renders, read back before it runs again
(S-155-8 as spec 166 section 8 amends it). A stand-in gh on disk answers `[]`, as
test_s155_gh_call_path's does, under a state folder of the test's own"""

import ast
import datetime as dt
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill import agent_marker, forge, gate
from shipmill.app_gh import as_app, as_person, capture_gh, feed_gh, probe_gh, run_routed, tee_gh
from shipmill.cli import _GhReaders, main
from shipmill.domain import codec
from shipmill.forge import marked
from shipmill.forge.budget import Priority, Ran, call_ran
from shipmill.forge.call_ledger import CallLedger, CallLine, Result
from shipmill.forge.call_path import BUCKET_ENV
from shipmill.github_budget import Bucket, ledger_dir
from shipmill.scripts import pr_gate, precheck
from shipmill.state import watch
from shipmill.tick_read import AS_APP, WITHOUT_APP, TickReads

from .test_app import APP_ID, FakeSigner, key_file
from .test_app_gh import Host, Runner, checkout
from .test_app_token import FAKE_GH, executable
from .test_component_read import COMPONENT, ReadApi
from .test_github_budget import APP, FakeClock
from .test_read_as_app import Reads, api, argv, home, repo
from .test_s155_gh_call_path import BAD_GATEWAY, SECONDARY, Gh, calls_env, fake_gh, lines, seeded
from .test_status_picture import host as person

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "shipmill"
ID = "0123456789abcdef"
VISIBLE, LINE = codec.render(codec.Marker.of(codec.CALL_KIND, "shipmill/shipmill", id=ID))
COMMENT_URL = "https://github.com/o/r/issues/7#issuecomment-1"


def no_terminal() -> bool:
    return False


def ledger_lines(env: Mapping[str, str]) -> list[CallLine]:
    """The call ledger's lines under env's state folder, as gh_call.run writes them"""
    folder = ledger_dir(env, Path(env["HOME"])) / "calls"
    return list(CallLedger(folder).lines(dt.datetime.now(dt.UTC) - dt.timedelta(minutes=5)))


# -- S-166-28: each spawn spec 155 names, and tee_gh, runs gh through forge.call --------------


def test_s166_28_capture_and_probe_run_gh_through_forge_call(tmp_path: Path) -> None:
    gh = fake_gh(tmp_path / "bin")
    env = calls_env(tmp_path, gh)
    assert capture_gh([str(gh), "issue", "view", "7"], env) == (0, "[]\n")
    assert probe_gh([str(gh), "api", "repos/o/r"], env) == (0, "[]\n", "")
    found = ledger_lines(env)
    assert [(line.command, line.result, line.runs) for line in found] == [
        ("gh issue view 7", Result.OK, 1),
        ("gh api repos/o/r", Result.OK, 1),
    ]


def test_s166_28_feed_and_tee_run_a_write_through_forge_call_on_the_apps_bucket(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """S-155-3 beside S-166-28: as_app names the App's bucket, so the write's line is the App's"""
    gh = fake_gh(tmp_path / "bin")
    env = as_app(calls_env(tmp_path, gh), "ghs_the-apps-token", APP.name)
    args = [str(gh), "issue", "edit", "7", "--add-label", "x"]
    assert feed_gh([*args, "--body-file", "-"], env, b"text", terminal=no_terminal) == 0
    assert tee_gh(args, env, None, terminal=no_terminal) == (0, "[]\n")
    assert capfd.readouterr().out == "[]\n[]\n"  # gh's stdout, written once each is done
    assert [(line.bucket, line.kind, line.command) for line in ledger_lines(env)] == [
        (APP.name, "idempotent", "gh issue edit 7"),
        (APP.name, "idempotent", "gh issue edit 7"),
    ]


def test_s166_28_from_a_terminal_feed_and_tee_run_once_with_the_terminals_streams(tmp_path: Path) -> None:
    """Spec 155's exception: `shipmill gh` from a terminal, whose output can't be captured"""
    gh = fake_gh(tmp_path / "bin")
    env = calls_env(tmp_path, gh)
    assert tee_gh([str(gh), "issue", "edit", "7"], env, None, terminal=lambda: True) == (0, "")
    assert ledger_lines(env) == []


def test_s166_28_the_gates_login_read_and_the_component_read_go_through_forge_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = fake_gh(tmp_path / "bin")
    env = calls_env(tmp_path, gh)
    assert gate.run_command(["gh", "api", "user", "-q", ".login"], tmp_path, env) == "[]\n"
    read = as_app(env, "ghs_read-token", APP.name)
    assert run_routed([str(gh), "issue", "view", "4"], read, terminal=no_terminal) == 0
    assert capsys.readouterr().out == "[]\n"
    assert {(line.bucket, line.command) for line in ledger_lines(env)} == {
        ("host", "gh api user"),
        (APP.name, "gh issue view 4"),  # the read token's bucket (S-155-3)
    }
    readers = _GhReaders(*([None] * 8))  # type: ignore[arg-type]
    assert readers.read is run_routed  # `shipmill gh --product`'s read in a component, unless a runner stands in


# proves: S-155-2
def test_s166_28_the_skill_scripts_calls_name_the_script_as_caller(tmp_path: Path) -> None:
    """S-155-2: pr_gate.py's gh_run, watch_state.py's runner and precheck.py's gh_transport, run
    with the package importable and a fake gh, each write one ledger line naming the script"""
    gh = fake_gh(tmp_path / "bin")
    env = calls_env(tmp_path, gh)
    assert pr_gate.gh_run(["gh", "pr", "view", "5"], env).returncode == 0
    assert watch.run(["gh", "issue", "list"], None, env) == "[]\n"
    assert precheck.gh_transport(None, env)("repos/o/r/issues", '"etag"') == (0, None, "[]\n")
    found = [(line.caller, line.command) for line in ledger_lines(env)]
    assert found == [
        ("pr_gate.py", "gh pr view 5"),
        ("watch_state.py", "gh issue list"),
        ("precheck.py", "gh api repos/o/r/issues"),
    ]
    named = calls_env(tmp_path / "named", fake_gh(tmp_path / "named" / "bin"), SHIPMILL_GH_CALLER="skill:triage")
    pr_gate.gh_run(["gh", "pr", "view", "5"], named)
    assert [line.caller for line in ledger_lines(named)] == ["skill:triage"]  # the env names it first


# -- S-155-2: no gh process starts outside gh_call's spawn and the exceptions spec 155 names -----

SPAWNS = ("run", "Popen", "check_output", "check_call", "call")
# Each subprocess call whose program the AST can't read as a plain word, by its module and the
# function it stands in, and why it may stay: gh_call's spawn, an exception spec 155 names, a
# `shipmill gh` run F-8 leaves to its command's move, or a program that is never gh. The list
# only shrinks: an entry no call matches fails, and so does a call it doesn't name
SITES = {
    ("forge/gh_call.py", "spawn"): "gh_call's spawn, for a caller's own runner",
    ("forge/budget.py", "spawn"): "gh_call's spawn under the budget: _attempts' one runner",
    ("forge/budget.py", "gh_probe.probe"): "exception: the rate probe, `gh api rate_limit`",
    ("forge/budget.py", "graphql_probe.probe"): "exception: the rate probe, GraphQL's rateLimit",
    ("host_pause.py", "rate_probe.probe"): "exception: the host pause's rate probe",
    ("app_create.py", "host_token.gh"): "exception: `gh auth token`, which asks GitHub nothing",
    ("state/watch.py", "answer_version"): "`<program> --version`, gh's too, which asks GitHub nothing",
    ("app_gh.py", "run_gh"): "exception: `shipmill gh` from a terminal, or streaming (`--paginate`, `--watch`, stdin)",
    ("app_gh.py", "feed_gh"): "exception: `shipmill gh` from a terminal",
    ("app_gh.py", "tee_gh"): "exception: `shipmill gh` from a terminal",
    ("forge/budget.py", "run_relayed"): "F-8: `shipmill gh`'s write and the session helper's, admitted first; 4.2",
    ("app_gh.py", "_spawn"): "F-8: `shipmill gh`'s read, admitted by `cli._run_checked`; 4.2",
    ("gate.py", "run_command"): "gh goes to gh_call.run first; the rest is claude and git",
    ("gate.py", "spawn_detached"): "a headless claude session",
    ("app.py", "Openssl.sign"): "openssl",
    ("claude_auth.py", "run_auth"): "claude",
    ("claude_auth.py", "run_auth_in"): "claude",
    ("worktrees.py", "ClaudeSessions.live"): "claude",
    ("cli.py", "_intake_runner.run"): "intake_state.py, whose gh calls go through gh_call",
    ("doctor.py", "gitleaks_version"): "gitleaks",
    ("forge/gitleaks.py", "Gitleaks.find"): "gitleaks",
    ("forge/gitleaks.py", "Gitleaks._report"): "gitleaks",
    ("hooks.py", "run_hook"): "the repo's own hook command",
    ("stamp.py", "run_after_stamp"): "the repo's own after_stamp command",
    ("verify.py", "run_shell"): "the repo's own check command",
    ("merge_gate.py", "run_gate"): "pr_gate.py, whose gh calls go through gh_call",
    ("sandbox.py", "_probe"): "the sandbox's bwrap and socat probes",
    ("store/files.py", "mounts"): "mount",
    ("spec_open.py", "check_specs"): "specs.py",
    ("spec_open.py", "GitCheckout.contradictions"): "specs.py",
    ("scripts/pr_gate.py", "tool_run"): "uvx shipmill",
    ("scripts/pr_gate.py", "same_approval"): "specs.py",
    ("scripts/pr_gate.py", "approved_edits"): "specs.py",
    ("scripts/pr_gate.py", "own_merge"): "git",
    ("scripts/retro.py", "run_metrics"): "metrics.py, whose gh calls go through gh_call",
    ("scripts/suite_lock.py", "run"): "the test suite",
    ("scripts/test_proof.py", "run_on"): "the test command",
    ("state/intake.py", "run_uvx"): "uvx shipmill",
    ("state/intake.py", "triage_room.read"): "triage_state.py, whose gh calls go through gh_call",
    ("state/intake.py", "retro_report.read"): "retro.py, whose gh calls go through gh_call",
    ("state/watch.py", "spawn"): "a child script, whose gh calls go through gh_call",
    ("state/watch.py", "git_bytes"): "git",
}


def _assigned(function: ast.AST, name: str) -> ast.expr | None:
    """The list a plain assignment in function gives name, as `cmd = ["git", ...]` does"""
    for node in ast.walk(function):
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
            and isinstance(node.value, ast.List)
        ):
            return node.value
    return None


def _program(argv: ast.expr | None, function: ast.AST | None) -> str | None:
    """The program a spawn's argv starts with when it is a plain word; None when it can't be read"""
    if isinstance(argv, ast.Name) and function is not None:
        argv = _assigned(function, argv.id) or argv
    if isinstance(argv, ast.List | ast.Tuple) and argv.elts:
        first = argv.elts[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return os.path.basename(first.value)
    return None


def _visit(
    node: ast.AST,
    where: str,
    names: tuple[str, ...],
    function: ast.AST | None,
    found: dict[tuple[str, str], list[str | None]],
) -> None:
    """Each subprocess call under node, by where and the names of the functions around it"""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            inner = child if not isinstance(child, ast.ClassDef) else function
            _visit(child, where, (*names, child.name), inner, found)
            continue
        if (
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and child.func.attr in SPAWNS
            and isinstance(child.func.value, ast.Name)
            and child.func.value.id == "subprocess"
        ):
            given = [k.value for k in child.keywords if k.arg == "args"]
            argv = child.args[0] if child.args else given[0] if given else None
            found.setdefault((where, ".".join(names)), []).append(_program(argv, function))
        _visit(child, where, names, function, found)


def spawns() -> dict[tuple[str, str], list[str | None]]:
    """Each subprocess call in the package and the skill scripts, by module and function, with the
    program its argv names when the AST reads it"""
    found: dict[tuple[str, str], list[str | None]] = {}
    for path in [*sorted(SRC.rglob("*.py")), *sorted(ROOT.glob("skills/*/scripts/*.py"))]:
        where = path.relative_to(SRC).as_posix() if path.is_relative_to(SRC) else path.relative_to(ROOT).as_posix()
        _visit(ast.parse(path.read_text(encoding="utf-8")), where, (), None, found)
    return found


# proves: S-155-2
def test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions() -> None:
    """S-155-2, F-7, F-8: every subprocess call whose program can be gh is gh_call's spawn or one
    SITES names with its reason; a call naming gh as a plain word is never anywhere else"""
    found = spawns()
    unread = {site for site, programs in found.items() if None in programs}
    plain_gh = {site for site, programs in found.items() if "gh" in programs}
    assert not (unread | plain_gh) - set(SITES), sorted((unread | plain_gh) - set(SITES))
    assert not set(SITES) - (unread | plain_gh), f"SITES names calls that are gone: {sorted(set(SITES) - unread)}"
    routed = {("app_gh.py", "capture_gh"), ("app_gh.py", "probe_gh"), ("scripts/precheck.py", "gh_transport.transport")}
    assert not routed & set(found)  # F-7: their spawn is forge.call's now


# -- S-155-3: the App's bucket beside the App's token -------------------------------------------


def test_s155_3_as_app_names_the_apps_bucket_and_a_persons_token_none() -> None:
    env = as_app({"PATH": "/bin"}, "ghs_x", APP.name)
    assert (env["GH_TOKEN"], env[BUCKET_ENV]) == ("ghs_x", APP.name)
    assert BUCKET_ENV not in as_person(env, "ghu_amy")  # a decider's token spends none of shipmill's


def test_s155_3_tick_reads_name_the_bucket_beside_the_apps_read_token() -> None:
    def bucket(found: object) -> str:
        return APP.name

    as_the_app = TickReads(lambda: (AS_APP, "ghs_read"), {"PATH": "/bin"}, bucket=bucket).env()
    assert as_the_app is not None and as_the_app[BUCKET_ENV] == APP.name
    as_the_host = TickReads(lambda: (WITHOUT_APP, None), {"PATH": "/bin"}, lambda _: Path("/shim"), bucket).env()
    assert as_the_host is not None and BUCKET_ENV not in as_the_host


def test_s155_3_a_persons_read_command_names_the_apps_bucket_and_its_lines_are_the_apps(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`status` with [agents] app_id: each gh read's environment names `app-<id>-<owner>` beside the
    read token, so a read forge.call runs in process writes its line on the App's bucket"""
    root = repo(tmp_path)
    reads = Reads()
    main(argv(root, ("status",)), read_runner=reads, api=api(), signer=FakeSigner(), home=home(tmp_path), login=person)
    bucket = Bucket.app(APP_ID, "romamo").name
    found = [env for env in reads.github() if env is not None and "GH_TOKEN" in env]
    assert found and all(env[BUCKET_ENV] == bucket for env in found)
    gh = fake_gh(tmp_path / "bin")
    env = {**found[0], **calls_env(tmp_path, gh)}
    assert forge.call(["gh", "issue", "list"], env=env, folder=lambda _: tmp_path / "ledger").returncode == 0
    (line,) = CallLedger(tmp_path / "ledger" / "calls").lines(dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1))
    assert line.bucket == bucket


@pytest.fixture
def component_host(tmp_path: Path) -> Host:
    fakes, record, home_folder = tmp_path / "fakes", tmp_path / "record", tmp_path / "home"
    for folder in (fakes, record, home_folder):
        folder.mkdir()
    executable(fakes / "gh", FAKE_GH)
    return Host(fakes, record, home_folder)


def test_s155_3_the_component_read_names_the_read_tokens_bucket(tmp_path: Path, component_host: Host) -> None:
    root = checkout(tmp_path, COMPONENT)
    runner = Runner()
    code = main(
        ["--repo", str(root), "gh", "--app-key", str(key_file(tmp_path)), "--product", "romamo/web", "issue", "view"],
        api=ReadApi(),
        signer=FakeSigner(),
        environ=component_host.env(),
        home=component_host.home,
        gh_runner=runner,
    )
    assert code == 7
    [(_, env)] = runner.calls
    assert (env["GH_TOKEN"], env[BUCKET_ENV]) == ("token-2", Bucket.app(APP_ID, "romamo").name)


# -- S-166-29, S-155-8: a marked write carries the codec's call pair and is read back ----------


def ends_with_the_pair(body: str) -> bool:
    lines = body.rstrip().splitlines()
    found = codec.written(body, "shipmill/shipmill")
    return lines[-2:] == [VISIBLE, LINE] and isinstance(found[-1][2], codec.Marker) and found[-1][1] == "call"


def test_s166_29_the_call_pair_is_a_registered_kind_the_codec_renders() -> None:
    kind = codec.MARKS["call"]
    assert [key.name for key in kind.keys] == ["id"]
    assert marked.pair(ID) == (f"Sent as write {ID}.", f"<!-- shipmill:call id={ID} -->")
    assert marked.pair(ID) == (VISIBLE, LINE)
    assert "<!-- shipmill" not in (SRC / "forge" / "marked.py").read_text(encoding="utf-8")  # the codec spells it


# proves: S-155-8
@pytest.mark.parametrize(
    ("args", "stdin", "where"),
    [
        (["issue", "comment", "7", "--body", "done"], None, "arg"),
        (["issue", "comment", "7", "-b", "done"], None, "arg"),
        (["issue", "comment", "7", "--body=done"], None, "arg"),
        (["pr", "create", "--title", "t", "--body-file", "BODY"], None, "stdin"),
        (["issue", "create", "--title", "t", "-F", "BODY"], None, "stdin"),
        (["issue", "comment", "https://github.com/o/r/issues/7", "--body-file", "-"], "done", "stdin"),
        (["api", "repos/o/r/issues/7/comments", "-f", "body=done"], None, "field"),
        (["api", "repos/o/r/issues", "-F", "body=done", "-f", "title=t"], None, "field"),
        (["api", "repos/o/r/issues", "--raw-field", "body=done"], None, "field"),
        (["api", "repos/o/r/issues", "-F", "body=@BODY", "-f", "title=t"], None, "field"),
        (["api", "repos/o/r/pulls", "--input", "JSON"], None, "input"),
    ],
)
def test_s166_29_each_body_form_carries_the_call_pair_last(
    tmp_path: Path, args: list[str], stdin: str | None, where: str
) -> None:
    (tmp_path / "BODY").write_text("done\n", encoding="utf-8")
    (tmp_path / "JSON").write_text(json.dumps({"title": "t", "body": "done"}), encoding="utf-8")
    found = marked.mark(["gh", *args], stdin, marked.reader(tmp_path), lambda: ID)
    assert found is not None and (found.id, found.line) == (ID, LINE)
    words = list(found.argv[1:])
    if where == "arg":
        assert ends_with_the_pair(words[words.index("--body") + 1])
    elif where == "stdin":
        assert words[-2:] == ["--body-file", "-"] or "--body-file" in words
        assert found.stdin is not None and ends_with_the_pair(found.stdin) and found.stdin.startswith("done")
    elif where == "field":
        (body,) = [word for word in words if word.startswith("body=")]
        assert ends_with_the_pair(body.removeprefix("body=")) and "@" not in body
    else:
        assert words[-2:] == ["--input", "-"] and found.stdin is not None
        assert ends_with_the_pair(json.loads(found.stdin)["body"])


# proves: S-155-8
@pytest.mark.parametrize(
    ("args", "stdin"),
    [
        (["issue", "create", "--web"], None),  # a browser writes it
        (["issue", "comment", "7", "--editor"], None),
        (["issue", "comment", "7", "--body-file", "-"], None),  # a stdin shipmill doesn't hold
        (["issue", "comment", "7", "--body", "a", "--body", "b"], None),
        (["api", "repos/o/r/issues/7/comments", "-F", "body=@-"], "done"),
        (["issue", "edit", "7", "--body", "done"], None),  # an idempotent write
    ],
)
def test_s166_29_a_write_with_none_of_the_forms_carries_no_pair(args: list[str], stdin: str | None) -> None:
    assert marked.mark(["gh", *args], stdin, lambda _: None, lambda: ID) is None


@pytest.mark.parametrize(
    "args",
    [
        ["issue", "comment", "7", "--body-file", "-"],
        ["api", "repos/o/r/issues/7/comments", "--input", "-"],
    ],
)
def test_s166_29_a_body_the_pair_would_take_past_githubs_limit_carries_none(args: list[str]) -> None:
    # a body cut to GitHub's limit with the agent marker last (GhCli._marked) is sent as it came
    body = agent_marker.marked("x" * (agent_marker.BODY_LIMIT - agent_marker.ROOM))
    stdin = json.dumps({"body": body}) if args[0] == "api" else body
    assert marked.mark(["gh", *args], stdin, lambda _: None, lambda: ID) is None
    assert marked.mark(["gh", *args], stdin.replace("x" * 100, "", 1), lambda _: None, lambda: ID) is not None


def test_s166_29_a_body_already_ending_with_a_call_pair_keeps_it_and_gets_no_second() -> None:
    body = marked.with_call("done", ID)
    assert marked.with_call(body, "f" * 16) == body
    found = marked.mark(["gh", "issue", "comment", "7", "--body", body], None, lambda _: None, lambda: "f" * 16)
    assert found is not None and found.id == ID
    assert found.argv[-1].count("<!-- shipmill:call") == 1


def comment_write(stdin: str = "done") -> marked.Marked:
    found = marked.mark(
        ["gh", "issue", "comment", "7", "--body-file", "-", "-R", "o/r"], stdin, lambda _: None, lambda: ID
    )
    assert found is not None
    return found


def comments(*bodies: str) -> str:
    return json.dumps([{"html_url": COMMENT_URL, "body": body} for body in bodies])


def run_marked(tmp_path: Path, gh: Gh, mark: marked.Marked | None, argv: list[str] | None = None) -> Ran:
    fake = FakeClock()
    return call_ran(
        seeded(tmp_path),
        APP,
        Priority.SESSION,
        argv if argv is not None else list(mark.argv) if mark is not None else [],
        {"PATH": "/usr/bin"},
        gh.run,
        gh.probe,
        fake.clock(),
        graphql=gh.graphql,
        caller="test",
        mark=mark,
    )


def writes(gh: Gh) -> list[list[str]]:
    return [call for call in gh.calls if call[1] == "issue"]


def test_s166_29_an_ambiguous_write_whose_read_back_finds_its_marker_ends_landed_with_gh_run_once(
    tmp_path: Path,
) -> None:
    mark = comment_write()
    gh = Gh([Ran(1, BAD_GATEWAY, ""), Ran(0, "", comments("other", mark.stdin or ""))])
    ran = run_marked(tmp_path, gh, mark)
    assert (ran.code, ran.stdout) == (0, f"{COMMENT_URL}\n")  # what gh would have printed
    assert len(writes(gh)) == 1
    (read,) = [call for call in gh.calls if call[1] == "api"]
    assert read[2] == "--paginate" and read[3].startswith("repos/o/r/issues/7/comments?since=2026-12-02T03:59:00Z")
    (line,) = lines(seeded(tmp_path))
    assert (line.kind, line.result, line.exit, line.runs) == ("marked", Result.LANDED, 0, 1)


def test_s166_29_a_read_back_finding_no_marker_runs_the_write_once_more_with_the_same_marker(tmp_path: Path) -> None:
    mark = comment_write()
    gh = Gh([Ran(1, "unexpected EOF", ""), Ran(0, "", comments("done")), Ran(0, "", f"{COMMENT_URL}\n")])
    ran = run_marked(tmp_path, gh, mark)
    assert ran.code == 0
    first, second = writes(gh)
    assert first == second == list(mark.argv)  # the same marker, never a second pair
    (line,) = lines(seeded(tmp_path))
    assert (line.result, line.runs) == (Result.OK, 2)


def test_s166_29_a_read_back_that_fails_ends_write_unsure(tmp_path: Path) -> None:
    mark = comment_write()
    gh = Gh([Ran(1, BAD_GATEWAY, ""), Ran(1, "HTTP 500: Internal Server Error", "")])
    ran = run_marked(tmp_path, gh, mark)
    assert ran.code == 1 and "may have gone through" in (ran.stderr or "")
    assert len(writes(gh)) == 1
    (line,) = lines(seeded(tmp_path))
    assert line.result is Result.UNSURE


def test_s166_29_a_write_refused_on_the_limit_waits_then_reads_back_before_it_runs_again(tmp_path: Path) -> None:
    mark = comment_write()
    gh = Gh([Ran(1, SECONDARY, ""), Ran(0, "", "[]"), Ran(0, "", f"{COMMENT_URL}\n")])
    fake = FakeClock()
    ran = call_ran(
        seeded(tmp_path),
        APP,
        Priority.SESSION,
        list(mark.argv),
        {"PATH": "/usr/bin"},
        gh.run,
        gh.probe,
        fake.clock(),
        graphql=gh.graphql,
        mark=mark,
    )
    assert ran.code == 0 and fake.slept == [60.0]  # the secondary limit's first wait, then the read back
    assert [call[1] for call in gh.calls] == ["issue", "api", "issue"]


def test_s166_29_a_marked_write_given_no_marker_runs_once_as_a_once_write(tmp_path: Path) -> None:
    gh = Gh([Ran(1, BAD_GATEWAY, "")])
    ran = run_marked(tmp_path, gh, None, ["gh", "issue", "comment", "7", "--body", "done"])
    assert ran.code == 1 and "may have gone through" in (ran.stderr or "") and len(gh.calls) == 1
    (line,) = lines(seeded(tmp_path))
    assert (line.kind, line.result) == ("once", Result.UNSURE)


ANSWER = 'import json, sys; print(json.dumps([{"html_url": sys.argv[2], "body": open(sys.argv[1]).read()}]))'
LANDING_GH = f"""#!/bin/sh
echo "$1 $2" >> "$CALLS"
if [ "$1" = "issue" ]; then cat > "$BODY"; echo "unexpected EOF" >&2; exit 1; fi
"$PY" -c '{ANSWER}' "$BODY" "$URL"
"""


def test_s166_29_shipmill_gh_s_fed_comment_that_landed_is_read_back_and_never_posted_twice(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(LANDING_GH, encoding="utf-8")
    gh.chmod(0o700)
    env = {
        **calls_env(tmp_path, gh),
        "BODY": str(tmp_path / "body"),
        "PY": sys.executable,
        "URL": COMMENT_URL,
    }
    waits: list[float] = []
    args = [str(gh), "issue", "comment", "7", "--body-file", "-"]
    assert feed_gh(args, env, b"done", terminal=no_terminal, pause=waits.append) == 0
    assert capfd.readouterr().out == f"{COMMENT_URL}\n"
    assert (tmp_path / "calls").read_text(encoding="utf-8").splitlines() == ["issue comment", "api --paginate"]
    sent = (tmp_path / "body").read_text(encoding="utf-8")
    assert sent.startswith("done\n\nSent as write ") and marked.ending(sent) is not None  # a fresh id
    (line,) = ledger_lines(env)
    assert (line.kind, line.result, line.runs, waits) == ("marked", Result.LANDED, 1, [5.0])


def test_s166_29_readers_see_through_the_call_pair() -> None:
    """A stored body compared with the text it was written from reads past the pair"""
    from shipmill.agent_marker import marked as agent_marked
    from shipmill.agent_marker import stripped, unmarked

    written = marked.with_call(agent_marked("The text."), ID)
    assert unmarked(written) == "The text."
    assert stripped(written) == "The text."


def test_s166_28_capture_keeps_spec_155s_exceptions_out_of_the_ledger(tmp_path: Path) -> None:
    """A gh spawned inside a budget call runs as given, once, and writes no line of its own"""
    gh = fake_gh(tmp_path / "bin")
    env = calls_env(tmp_path, gh, SHIPMILL_GH_BUDGET=APP.name)
    assert capture_gh([str(gh), "issue", "view", "7"], env) == (0, "[]\n")
    assert ledger_lines(env) == []
