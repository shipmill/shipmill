"""Spec 175, slice 2: the `spec` commands, `script decisions`, `script test-proof`, `script failed-tests` and
`script suite-lock` run from commands/, and what else reads a spec or the log calls v2's modules"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath

import pytest

from shipmill import commands
from shipmill.commands import script_failed__tests as failed_tests
from shipmill.commands import script_suite__lock as suite_lock_command
from shipmill.commands import state_watch
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import decision_log, proof
from shipmill.host import suite_lock
from shipmill.host.spec_tree import SpecTree
from shipmill.views import script_failed__tests as failed_tests_view

from .repo_scripts import cli, script
from .test_specs import DECISIONS, commit, git, on_main, repo, spec
from .test_specs_contradictions import SPEC, code_repo

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
MOVED = {
    "specs": "github-issue-triage/scripts/specs.py",
    "decisions": "github-issue-triage/scripts/decisions.py",
    "suite-lock": "github-issue-triage/scripts/suite_lock.py",
    "test-proof": "github-pr-triage/scripts/test_proof.py",
    "failed-tests": "github-pr-triage/scripts/failed_tests.py",
}


def run_script(name: str, *args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    """The skill's script run as a program, as a session runs it"""
    return subprocess.run(
        [sys.executable, str(SKILLS / MOVED[name]), *args], cwd=cwd, capture_output=True, text=True, timeout=60
    )


# -- S-175-4 and S-175-6: the commands ---------------------------------------------------------------


@pytest.mark.parametrize("name", MOVED)
def test_s175_4_s175_6_each_script_is_the_guard_and_the_command(name: str) -> None:
    # proves: S-175-4, S-175-6
    text = (SKILLS / MOVED[name]).read_text(encoding="utf-8")
    group = ("spec",) if name == "specs" else ("script", name)  # #3825
    assert text.endswith(f"_shipmill_guard.command(globals(), {group})\n".replace("'", '"'))
    words = {"specs": ["check"], "decisions": ["check"]}.get(name, [])
    assert commands.find([*group, *words]) is not None


def test_s175_4_specs_and_decisions_exit_by_their_answer_as_a_program(tmp_path: Path) -> None:
    root = repo(tmp_path, **{"001-dry-run.md": spec("001")})
    assert run_script("specs", "check", cwd=root).returncode == 0
    assert run_script("decisions", "check", cwd=root).returncode == 0
    (root / "docs/specs/001-dry-run.md").write_text(spec("001", decisions="- D-9: None"))
    (root / "docs/decisions.md").write_text(DECISIONS.replace("- Supersedes: D-1\n", ""))
    for name in ("specs", "decisions"):
        done = run_script(name, "check", cwd=root)
        told = json.loads(done.stdout)
        assert (done.returncode, told["ok"], told["outcome"]) == (1, True, "problems"), done.stderr
        assert told["problems"]
    refused = run_script("specs", "criteria", "9", cwd=root)
    assert (refused.returncode, json.loads(refused.stdout)["ok"]) == (2, False)


def test_s175_4_spec_open_reads_the_checks_in_this_process(tmp_path: Path) -> None:
    root = repo(tmp_path, **{"001-dry-run.md": spec("001", decisions="- D-9: None")})
    said = SpecTree(root).problems()
    assert said is not None and said + "\n" == cli(root, "spec", "check").stdout
    assert "names D-9" in said
    (root / "docs/specs/001-dry-run.md").write_text(spec("001"))
    assert SpecTree(root).problems() is None


def test_s175_4_state_watch_reads_the_specs_of_the_default_branch(tmp_path: Path) -> None:
    """The road every gate tick takes: an approved spec with no build issue is a row, one with an issue is
    none, and neither are the template and a file that is no spec"""
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True, capture_output=True)
    git(work, "checkout", "-q", "-B", "main")
    (work / "docs/specs").mkdir(parents=True)
    commit(
        work,
        {
            "docs/specs/001-unsplit.md": spec("001", issues=""),
            "docs/specs/002-split.md": spec("002"),
            "docs/specs/003-draft.md": spec("003", issues="", status="draft"),
            "docs/specs/TEMPLATE.md": spec("004", issues=""),
            "docs/specs/notes.md": spec("005", issues=""),
        },
    )
    git(work, "push", "-q", "origin", "main")
    git(work, "fetch", "-q", "origin")
    (work / "docs/specs/006-local.md").write_text(spec("006", issues=""))  # never read from the working tree
    rows = state_watch.spec_rows("o/r", work, "main", (), lambda *_args, **_kwargs: "[]")
    assert [row.subject for row in rows] == ["docs/specs/001-unsplit.md"]


# -- S-175-5: the findings ---------------------------------------------------------------------------


@pytest.mark.parametrize("marker", ["<<<<<<< HEAD", "=======", ">>>>>>> origin/main"])
def test_s175_5_decisions_check_fails_on_a_conflict_marker(tmp_path: Path, marker: str) -> None:
    root = repo(tmp_path)  # 2916
    (root / "docs/decisions.md").write_text(DECISIONS.replace("\n## D-2", f"\n{marker}\n\n## D-2"))
    done = script(root, "decisions", "check")
    assert done.returncode == 1
    assert f"a git conflict marker, {marker[:7]}" in done.stdout


CONFLICTED = "<<<<<<< HEAD\nOne line.\n=======\nAnother line.\n>>>>>>> main\n"


@pytest.mark.parametrize("fence", ["", "```\n"], ids=["in the text", "in a code block"])
def test_3794_specs_check_fails_on_a_conflict_marker_with_its_file_and_line(tmp_path: Path, fence: str) -> None:
    """In a code block too: git leaves a conflict there as anywhere"""
    text = spec("001", behaviour=f"{fence}{CONFLICTED}{fence}", issues="")
    root = repo(tmp_path, **{"001-dry-run.md": text})
    done = cli(root, "spec", "check")
    assert done.returncode == 1
    lines = text.splitlines()
    for marker in ("<<<<<<< HEAD", "=======", ">>>>>>> main"):
        at = lines.index(marker) + 1
        assert f"docs/specs/001-dry-run.md:{at}: a git conflict marker, {marker[:7]}; settle" in done.stdout


def test_3794_an_indented_conflict_marker_is_an_example_and_passes(tmp_path: Path) -> None:
    shown = "".join(f"  {line}\n" for line in CONFLICTED.splitlines())
    text = spec("001", behaviour=f"```\n{shown}```\nA `=======` in a line, and one longer:\n\n==========\n", issues="")
    root = repo(tmp_path, **{"001-dry-run.md": text})
    assert "conflict marker" not in cli(root, "spec", "check").stdout
    (root / "docs/decisions.md").write_text(DECISIONS.replace("\n## D-2", f"\n{shown}\n## D-2"), encoding="utf-8")
    assert "conflict marker" not in script(root, "decisions", "check").stdout


def test_s175_5_decisions_find_reads_a_path_in_backticks(tmp_path: Path) -> None:
    root = repo(tmp_path)  # 3063
    scopes = "`src/a.py`, `src/b/*` (its readers, too), src/c/, the CLI (flags, names)"
    log = DECISIONS.replace(
        "- Applies to: x\n- Enforced by: review\n- Supersedes",
        f"- Applies to: {scopes}\n- Enforced by: review\n- Supersedes",
    )
    (root / "docs/decisions.md").write_text(log)
    for path in ("src/a.py", "src/b/x.py", "src/c/y.py"):
        assert script(root, "decisions", "find", path).stdout.startswith("D-2: New"), path
    assert script(root, "decisions", "find", "src/d.py").returncode == 1
    entry = decision_log.parse(log)[0][1]
    assert entry.applies() == ["src/a.py", "src/b/*", "src/c/", "the CLI"]


def test_s175_5_decisions_find_with_no_log_exits_0(tmp_path: Path) -> None:
    done = script(tmp_path, "decisions", "find", "src/a.py")  # 3231
    assert (done.returncode, done.stdout.startswith("none: no DECISIONS.md or docs/decisions.md")) == (0, True)
    assert script(tmp_path, "decisions", "find", "--file", "gone.md", "src/a.py").returncode == 2


def found(root: Path, behaviour: str) -> list[str]:
    (root / SPEC).write_text(spec("001", behaviour=behaviour))
    done = cli(root, "spec", "contradictions", "--base", "main", SPEC)
    assert done.returncode in (0, 1), done.stderr
    return [] if done.returncode == 0 else done.stdout.splitlines()


def test_s175_5_a_file_the_command_keeps_on_its_host_is_no_missing_path(tmp_path: Path) -> None:
    root = code_repo(tmp_path)  # 2814
    commit(root, {"src/tool/state.py": 'QUESTIONS = "questions.json"\n'})
    assert found(root, "Keeps `questions.json` on the host.") == []
    (line,) = found(root, "Keeps `answers.json` on the host.")
    assert "missing path: answers.json" in line


def test_s175_5_a_skill_scripts_flags_and_commands_are_its_modules(tmp_path: Path) -> None:
    root = code_repo(tmp_path)  # 2905
    for folder in ("skills/a/scripts", "src/shipmill/commands"):
        (root / folder).mkdir(parents=True)
    commit(
        root,
        {
            "skills/a/scripts/new.py": '_shipmill_guard.command(globals(), ("script", "new"))\n',
            "src/shipmill/commands/__init__.py": "",
            "src/shipmill/commands/script_new_dry__run.py": 'p.add_argument("--fast")\n',
        },
    )
    assert found(root, "Runs `new.py dry-run --fast`.") == []
    lines = found(root, "Runs `new.py wet-run --slow`.")
    assert [" ".join(line.split(": ")[1:3]) for line in lines] == [
        "missing command new.py wet-run",
        "missing flag --slow",
    ]


def test_s175_5_a_word_quoted_elsewhere_is_no_command(tmp_path: Path) -> None:
    root = code_repo(tmp_path)  # 2763
    commit(root, {"src/tool/words.py": 'KINDS = ("frob",)\n'})
    assert found(root, "Adds: `tool frob`") == []
    (line,) = found(root, "Runs `tool frob`.")
    assert "missing command: tool frob" in line


def test_s175_5_split_holds_a_spec_against_the_same_findings(tmp_path: Path) -> None:
    root = on_main(repo(tmp_path, **{"001-dry-run.md": spec("001", behaviour="Reads `src/gone.py`.", issues="")}))
    assert "missing path: src/gone.py" in cli(root, "spec", "split", "1").stdout
    path = PurePosixPath(SPEC)
    with pytest.raises(ShipmillError):
        SpecTree(root).contradictions("no-such-branch", path)


# -- S-175-6: the runs -------------------------------------------------------------------------------


def test_s175_6_test_proof_reads_a_package_module_named_test_as_no_test() -> None:
    tests = proof.Tests()  # 3263
    assert not tests("src/shipmill/scripts/test_proof.py")
    assert not tests("src/shipmill/commands/test_plan.py")
    for path in ("tests/test_a.py", "test_a.py", "src/pkg/tests/test_a.py", "src/pkg/a_test.py", "src/conftest.py"):
        assert tests(path), path


LOG = "gate\tRun\t2026-12-26T10:00:00.0Z FAILED tests/test_a.py::test_b - assert 1 == 2\n"


@pytest.mark.parametrize(
    ("status", "log", "outcome", "code"),
    [
        ("completed", LOG, "found", 0),
        ("completed", "gate\tSetup\t2026-12-26T10:00:00.0Z no disk\n", "none", 1),
        ("in_progress", "", "running", 3),
    ],
)
def test_s175_6_failed_tests_exits_by_what_the_run_holds(status: str, log: str, outcome: str, code: int) -> None:
    def gh(command: list[str]) -> subprocess.CompletedProcess[str]:
        assert command[command.index("-R") + 1] == "o/r"
        if "--log-failed" in command and status != "completed":
            return subprocess.CompletedProcess(command, 1, "", "run 12 is still in progress; logs will be available")
        return subprocess.CompletedProcess(command, 0, log if "--log-failed" in command else status, "")

    answer = failed_tests.run(["12", "-R", "o/r"], gh)
    exits = failed_tests_view.VIEWS[0].exits
    assert exits is not None and (answer.outcome, exits.codes[answer.outcome]) == (outcome, code)
    assert [test for job in answer.jobs for test in job.tests] == (["tests/test_a.py::test_b"] if code == 0 else [])


@pytest.mark.parametrize("code", [0, 1, 2, 7])
def test_s175_6_suite_lock_exits_with_its_commands_code(tmp_path: Path, code: int) -> None:
    done = run_script(
        "suite-lock", "--dir", str(tmp_path), "--", sys.executable, "-c", f"print('ran'); raise SystemExit({code})"
    )
    assert (done.returncode, done.stdout, done.stderr) == (code, "ran\n", "")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_s175_6_suite_lock_exits_as_a_shell_does_when_a_signal_ends_the_command(tmp_path: Path) -> None:
    kill = "import os, signal; os.kill(os.getpid(), signal.SIGTERM)"
    assert run_script("suite-lock", "--dir", str(tmp_path), "--", sys.executable, "-c", kill).returncode == 143


@pytest.mark.skipif(sys.platform == "win32", reason="flock")
def test_s175_6_suite_lock_waits_for_a_lock_an_older_release_holds(tmp_path: Path) -> None:
    """The folder, the file and the flock of 0.419.0, written here as that release took them"""
    import fcntl  # noqa: PLC0415 - POSIX alone

    cache, ran = tmp_path / "cache", tmp_path / "ran"
    folder = cache / "shipmill" / "suite-locks"
    folder.mkdir(parents=True)
    assert suite_lock.default_dir({"XDG_CACHE_HOME": str(cache)}) == folder
    command = [sys.executable, str(SKILLS / MOVED["suite-lock"]), "--", sys.executable, "-c"]
    with (folder / "slot-0.lock").open("a+") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.write("pid 1 in /old\n")
        held.flush()
        waiter = subprocess.Popen(
            [*command, f"open({str(ran)!r}, 'w').close()"],
            env={**os.environ, "XDG_CACHE_HOME": str(cache)},
            stderr=subprocess.PIPE,
            text=True,
        )
        assert waiter.stderr is not None
        assert "waiting for a free slot of 1" in (line := waiter.stderr.readline()) and "pid 1 in /old" in line
        time.sleep(1.5)  # past one poll
        assert not ran.exists() and waiter.poll() is None
    waiter.communicate(timeout=20)
    assert waiter.returncode == 0 and ran.exists()


def test_s175_6_suite_lock_takes_its_options_before_the_command_alone(tmp_path: Path) -> None:
    words = [sys.executable, "-c", "import sys; raise SystemExit(sys.argv[1:] != ['--slots', '9', '--json'])"]
    given = ["--dir", str(tmp_path), "--", *words, "--slots", "9", "--json"]
    assert suite_lock_command.run(given).code == 0
