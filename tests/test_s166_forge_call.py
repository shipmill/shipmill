"""Spec 166 build 9 (#3275): the gh call path is `forge/`'s. `forge.call` owns the one loop of
attempts and `gh_call.run` is its shim (F-2); gh_call.py's rules are `forge.gh_call` and the
scripts are a guard and a call (F-6); forge imports nothing of `store.credential_pauses` (F-4,
F-5); the budget's types are `BudgetRecord` and `BudgetHold`, and `RelationFailed` is named (F-3,
O-8, O-9)"""

import ast
import datetime as dt
import inspect
import sys
import textwrap
from collections.abc import Callable, Mapping
from pathlib import Path

from shipmill import forge, github_budget
from shipmill import gh_call as bridge
from shipmill.forge import budget, call_path
from shipmill.forge import gh_call as rules
from shipmill.forge.call_ledger import CallLedger, Result
from shipmill.scripts import gh_call as package_script

from .test_s155_gh_call_path import calls_env, fake_gh
from .test_v2_imports import imports, under

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "shipmill"
FORGE = SRC / "forge"
SKILL_SCRIPT = ROOT / "skills" / "github-ship-watch" / "scripts" / "gh_call.py"


def calls_named(function: Callable[..., object], owner: str, name: str) -> list[ast.Call]:
    """The calls of `owner.name(...)` in function's source"""
    tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == name
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == owner
    ]


def test_s166_25_gh_call_run_is_a_shim_over_forge_call() -> None:
    """F-2: `gh_call.run` hands every call to `forge.call` once, and runs no gh of its own"""
    assert len(calls_named(bridge.run, "forge", "call")) == 1
    source = inspect.getsource(bridge.run)
    assert "subprocess.run(" not in source and "spawn(" not in source and "call_ran" not in source
    assert forge.call is call_path.call


def test_s166_25_forge_call_runs_the_budget_once_per_attempt(tmp_path: Path) -> None:
    """F-2, S-155-1: a gh call through `forge.call` runs gh once and writes one call ledger line,
    on the folder the caller passed in (F-5), as `gh_call.run` writes it"""
    gh = fake_gh(tmp_path / "bin")
    env = calls_env(tmp_path, gh)
    folder = tmp_path / "budget"
    seen: list[Mapping[str, str]] = []

    def given(environ: Mapping[str, str]) -> Path:
        seen.append(environ)
        return folder

    done = forge.call(["gh", "issue", "list"], env=env, caller="test", folder=given)
    assert (done.returncode, done.stdout.strip()) == (0, "[]")
    assert (tmp_path / "calls").read_text(encoding="utf-8") == "issue list\n"  # one run, no probe
    assert seen and seen[0]["XDG_STATE_HOME"] == env["XDG_STATE_HOME"]  # the call's env over this process's
    since = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
    (line,) = CallLedger(folder / "calls").lines(since)
    assert (line.bucket, line.priority, line.caller) == ("host", "session", "test")
    assert (line.result, line.runs) == (Result.OK, 1)
    again = bridge.run(["gh", "issue", "list"], env=env, caller="test", ledger=tmp_path / "shim")
    assert again.returncode == 0
    (shimmed,) = CallLedger(tmp_path / "shim" / "calls").lines(since)
    assert (shimmed.command, shimmed.runs) == (line.command, 1)


def test_s166_25_the_loop_of_attempts_is_forges_alone() -> None:
    """F-2: `_attempts`, the one loop, and `call_ran`, which runs it, are defined in forge.budget
    and called nowhere outside forge; the old module declares none of the budget's functions"""
    for path in sorted(SRC.rglob("*.py")):
        if path.is_relative_to(FORGE):
            continue
        text = path.read_text(encoding="utf-8")
        assert "_attempts(" not in text and "call_ran(" not in text, path
    tree = ast.parse((SRC / "github_budget.py").read_text(encoding="utf-8"))
    defined = {node.name for node in tree.body if isinstance(node, ast.FunctionDef | ast.ClassDef)}
    assert defined == {"ledger_dir", "main"}  # the state folder's reader and the entry point (F-5)
    assert github_budget.call_ran is budget.call_ran and github_budget.SESSION_WAIT is budget.SESSION_WAIT


def test_s166_25_the_scripts_hold_a_guard_and_a_call_alone() -> None:
    """F-6: the skill's gh_call.py is the guard and the shim; shipmill.scripts.gh_call declares
    nothing and is forge.gh_call itself, so every name and every rebinding is shared"""
    text = SKILL_SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(text, feature_version=(3, 10))
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.ClassDef | ast.Assign)]
    *_, check, shim = tree.body
    assert ast.unparse(check).startswith("_shipmill_guard.check(__file__, ('script', 'gh-call')")
    assert ast.unparse(shim) == "_shipmill_guard.shim(globals(), 'shipmill.scripts.gh_call')"
    source = ast.parse((SRC / "scripts" / "gh_call.py").read_text(encoding="utf-8"))
    assert not [node for node in ast.walk(source) if isinstance(node, ast.FunctionDef | ast.ClassDef)]
    assert package_script is rules and sys.modules["shipmill.scripts.gh_call"] is rules
    assert Path(inspect.getfile(rules.run)) == FORGE / "gh_call.py"
    assert bridge.module() is rules


def test_s166_26_forge_imports_nothing_of_the_credential_pauses() -> None:
    """F-4, F-5: no forge module imports `store.credential_pauses`, at any depth"""
    for path in sorted(FORGE.rglob("*.py")):
        for found in imports(SRC, path):
            assert not under(found.target, ("shipmill.store.credential_pauses",)), (path, found)


def test_s166_26_the_state_folder_is_passed_in(tmp_path: Path) -> None:
    """F-5: forge.budget's entry point keeps its records in the folder its caller gives for the
    call's environment; `github_budget` passes the host's, under XDG_STATE_HOME"""
    gh = fake_gh(tmp_path / "bin")
    env = {**calls_env(tmp_path, gh), "SHIPMILL_GH_PRIORITY": "tick"}
    folder = tmp_path / "given"
    argv = ["run", "--bucket", "host", "--priority", "session", "--", str(gh), "issue", "list"]
    assert budget.main(argv, env, terminal=lambda: False, folder=lambda _: folder) == 0
    since = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
    (line,) = CallLedger(folder / "calls").lines(since)
    assert (line.priority, line.result) == ("tick", Result.OK)
    host = github_budget.ledger_dir({"XDG_STATE_HOME": str(tmp_path / "state")}, Path("/home/u"))
    assert host == tmp_path / "state" / "shipmill" / "host" / "github"
    for function in (call_path.call, budget.main):
        source = inspect.getsource(function)
        assert "ledger_dir" not in source and "Path.home" not in source, function


def test_s166_27_the_budgets_types_are_named_for_what_they_are(tmp_path: Path) -> None:
    """F-3, O-9: `forge.BudgetRecord` is the per-bucket record folder (`host/github/<bucket>.json`)
    and `forge.BudgetHold` a call the budget holds back (exit 75); the old tree's `Ledger` and
    `Refusal` name the same classes"""
    assert forge.BudgetRecord is budget.BudgetRecord is github_budget.Ledger
    assert forge.BudgetHold is budget.BudgetHold is github_budget.Refusal
    records = forge.BudgetRecord(tmp_path)
    app = budget.Bucket.app(7, "Owner")
    assert (records.path(app), records.lock_path(app)) == (tmp_path / "app-7-owner.json", tmp_path / "app-7-owner.lock")
    reset = dt.datetime(2026, 12, 21, 12, 0, tzinfo=dt.UTC)
    now = reset - dt.timedelta(hours=1)
    spent = budget.Record(budget.HOST, {"core": budget.Budget(0, 5000, reset, now)})
    held = spent.refusal(("core",), budget.Priority.SESSION, now)
    assert isinstance(held, forge.BudgetHold)
    said = "shipmill: GitHub's core budget of host is at its session reserve until 2026-12-21T12:00:00+00:00"
    assert held.line() == said
    assert (budget.REFUSED_EXIT, budget.SESSION_WAIT.total_seconds()) == (75, 90)
    assert call_path.BUCKET_ENV == bridge.BUCKET_ENV == "SHIPMILL_GH_BUCKET"


def test_s166_27_relation_failed_is_named_and_no_forge_type_is_a_refusal() -> None:
    """O-8, O-9, F-3: `forge.RelationFailed` names a native relation's failure, and no forge type
    is named `Refusal`, `Refused` or `Ledger`"""
    assert issubclass(forge.RelationFailed, Exception)
    assert str(forge.RelationFailed("gh: Not Found")) == "gh: Not Found"
    for path in sorted(FORGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        named = {node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
        named |= {
            target.id
            for node in tree.body
            if isinstance(node, ast.Assign)
            for target in node.targets
            if isinstance(target, ast.Name)
        }
        assert not {"Refusal", "Refused", "Ledger"} & named, path
