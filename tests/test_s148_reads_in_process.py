"""Spec 148, the gate reads in process (#2879): a pool thread's lines land in the capture of the
thread that submitted its work, intake's in-process run takes its own thread's output alone, and
the watch reads intake, upstream and chains in this process, in the folder each was given"""

import json
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill import thread_output
from shipmill.forge import gh_call
from shipmill.state import intake, watch

from .intake_out import intake_run
from .test_intake_plans_in_package import fakes
from .test_intake_reads_parallel import BOT, FLAGS
from .test_s148_gate_reads_in_process import a_watch_child, started


def failing_read() -> None:
    """A watch read on a pool thread whose command failed: its error line, then exit 2"""
    watch.checked(["gh", "repo", "view", "o/r"], subprocess.CompletedProcess(["gh"], 1, "", "auth"))


def test_a_pool_threads_error_line_lands_in_its_submitters_capture(capsys: pytest.CaptureFixture[str]) -> None:
    """The watch's --item and --open-items reads fail on a pool thread: called in process, the
    error line is the read's, as its child process's stderr held it"""

    def main(words: list[str]) -> int:
        with thread_output.Pool(max_workers=2) as pool:
            pool.submit(failing_read).result()
        return 0

    proc = watch.main_in_process("watch_state.py", main, [])
    assert (proc.returncode, proc.stdout, proc.stderr) == (2, "", "error: gh repo view o/r: auth\n")
    assert capsys.readouterr() == ("", "")


def test_outside_a_capture_a_pool_thread_writes_to_the_process_streams(capsys: pytest.CaptureFixture[str]) -> None:
    with thread_output.Pool(max_workers=1) as pool:
        pool.submit(print, "printed").result()
        pool.submit(sys.stderr.write, "said\n").result()
    assert capsys.readouterr() == ("printed\n", "said\n")


def test_concurrent_captures_keep_their_own_pool_threads_lines(capsys: pytest.CaptureFixture[str]) -> None:
    """Captures on several threads at once, each with pool threads writing, and a thread writing
    outside any capture: every line lands where its thread's capture, or the process, takes it"""
    lines = 200
    taken: dict[int, tuple[str, str]] = {}
    go = threading.Barrier(5)

    def capturing(n: int) -> None:
        go.wait()
        with thread_output.captured() as (out, err), thread_output.Pool(max_workers=3) as pool:
            for i in range(lines):
                pool.submit(print, f"{n} out {i}")
                pool.submit(sys.stderr.write, f"{n} err {i}\n")
        taken[n] = (out.getvalue(), err.getvalue())

    def outside() -> None:
        go.wait()
        for i in range(lines):
            print(f"free {i}")

    threads = [threading.Thread(target=capturing, args=(n,)) for n in range(4)]
    threads.append(threading.Thread(target=outside))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for n in range(4):
        out, err = taken[n]
        assert sorted(out.splitlines()) == sorted(f"{n} out {i}" for i in range(lines))
        assert sorted(err.splitlines()) == sorted(f"{n} err {i}" for i in range(lines))
    printed = capsys.readouterr()
    assert sorted(printed.out.splitlines()) == sorted(f"free {i}" for i in range(lines))
    assert printed.err == ""


def test_a_capture_inside_a_pool_thread_takes_its_own_lines_and_gives_the_rest_back() -> None:
    """The triage read inside the watch's pool thread captures its own run; the thread's lines
    before and after it are the watch's"""

    def work() -> str:
        print("before")
        with thread_output.captured() as (inner, _):
            print("inner")
        print("after")
        return inner.getvalue()

    with thread_output.captured() as (out, _), thread_output.Pool(max_workers=1) as pool:
        inner = pool.submit(work).result()
    assert (inner, out.getvalue()) == ("inner\n", "before\nafter\n")


def intake_command(*args: str) -> list[str]:
    return [sys.executable, str(watch.INTAKE_STATE), *args]


def writing_beside(run: Callable[[], subprocess.CompletedProcess[str]]) -> subprocess.CompletedProcess[str]:
    """run's result, while another thread prints to stdout until it ends"""
    done = threading.Event()

    def other() -> None:
        while not done.is_set():
            print("the other thread's line")
            done.wait(0.005)

    thread = threading.Thread(target=other)
    thread.start()
    try:
        return run()
    finally:
        done.set()
        thread.join()


def slowed(folder: Path, delay: float) -> None:
    data = json.loads((folder / "gh.json").read_text(encoding="utf-8"))
    (folder / "gh.json").write_text(json.dumps({**data, "delay": delay}), encoding="utf-8")


def test_intake_in_process_takes_its_own_threads_output_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Another thread's prints during the run stay that thread's, never the intake read's, and
    the run prints and exits as the script's own process did, as its old readers take it"""
    checkout, folder, env = fakes(tmp_path)
    args = ["o/r", "--bot-login", BOT, *FLAGS]
    alone = subprocess.run(intake_command(*args), cwd=checkout, env=env, capture_output=True, text=True, check=False)
    assert alone.returncode == 1, alone.stderr
    alone = intake.answered(alone)
    slowed(folder, 0.2)  # long enough for the other thread to print while the run reads
    capsys.readouterr()
    proc = writing_beside(lambda: intake_run(checkout, env, *args))
    assert (proc.returncode, proc.stdout, proc.stderr) == (alone.returncode, alone.stdout, alone.stderr)
    assert "the other thread's line" in capsys.readouterr().out


def test_the_watch_reads_intake_in_process_in_its_checkout(tmp_path: Path) -> None:
    """spawn, as intake_run runs it: no child, each gh the read runs a child of this process, with
    the env the child would have had"""
    checkout, folder, env = fakes(tmp_path)
    args = ["o/r", "--bot-login", BOT, *FLAGS]
    alone = subprocess.run(intake_command(*args), cwd=checkout, env=env, capture_output=True, text=True, check=False)
    alone = intake.answered(alone)
    (folder / "ran.log").unlink()
    cwd, environ = os.getcwd(), dict(os.environ)
    with started() as commands, gh_call.environment(env):
        proc = watch.spawn(intake_command(*args), checkout)
    assert (proc.returncode, proc.stdout, proc.stderr) == (alone.returncode, alone.stdout, alone.stderr)
    assert not [c for c in commands if a_watch_child(c)]
    ran = [json.loads(line) for line in (folder / "ran.log").read_text(encoding="utf-8").splitlines()]
    assert ran and all(row[1:] == [os.getpid(), "the tick's"] for row in ran), ran
    assert (os.getcwd(), dict(os.environ)) == (cwd, environ)


@pytest.mark.parametrize(
    ("script", "words"),
    [
        (watch.CHAINS, ["show", "not-a-ref", "--json", "--trusted-only"]),
    ],
    ids=["chains"],
)
def test_the_watch_reads_chains_in_process(script: Path, words: list[str], tmp_path: Path) -> None:
    """Each prints and exits as its child did in the folder it was given, which it reads rather
    than this process's own; no child starts for it"""
    cmd = [sys.executable, str(script), *words]
    alone = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True, check=False)
    assert alone.returncode == 2, alone.stderr
    with started() as commands:
        proc = watch.spawn(cmd, tmp_path)
    assert (proc.returncode, proc.stdout, proc.stderr) == (alone.returncode, alone.stdout, alone.stderr)
    assert proc.args[0] == script.name  # main_in_process's run, not a child's
    assert not [c for c in commands if a_watch_child(c)]


def test_the_watch_reads_upstream_in_process(tmp_path: Path) -> None:
    """The command answers and exits as its process does in the folder it was given; no child starts"""
    cmd = [sys.executable, str(watch.UPSTREAM_STATE), "o/home", "--json"]
    alone = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True, check=False)
    assert alone.returncode == 2 and json.loads(alone.stdout)["refusals"], alone.stderr
    with started() as commands:
        proc = watch.spawn(cmd, tmp_path)
    assert (proc.returncode, proc.stdout, proc.stderr) == (alone.returncode, alone.stdout, alone.stderr)
    assert proc.args[:3] == ["shipmill", "state", "upstream"]
    assert not [c for c in commands if a_watch_child(c)]


def test_upstream_reads_the_rows_of_the_folder_it_was_given(tmp_path: Path) -> None:
    """upstream_rows' read in a checkout without the config names that checkout's top, as the
    child run in it did"""
    (tmp_path / ".git").mkdir()
    rows = watch.upstream_rows("o/home", tmp_path)
    assert [(r.state, r.detail) for r in rows] == [
        (
            "UPSTREAM_UNREADABLE",
            f"error: no .github/shipmill.toml in {tmp_path.resolve()}: run `state upstream` in the home "
            "repo's checkout, whose [product] repos lists them",
        )
    ]
