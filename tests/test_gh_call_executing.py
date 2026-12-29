"""#3141: gh_call.executing runs every gh_call.run given no execute of its own through the one it
places, on any thread, and spawns again once the block ends"""

import subprocess
import threading

from shipmill.forge import gh_call as forge_gh_call


def answering(calls: list[list[str]]) -> forge_gh_call.Execute:
    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "placed\n", "")

    return execute


def test_3141_a_run_in_the_block_goes_through_the_placed_execute_on_any_thread() -> None:
    calls: list[list[str]] = []
    found: list[str] = []
    with forge_gh_call.executing(answering(calls)):
        found.append(forge_gh_call.run(["gh", "api", "user"]).stdout)
        other = threading.Thread(target=lambda: found.append(forge_gh_call.run(["gh", "api", "users/o"]).stdout))
        other.start()
        other.join()
    assert found == ["placed\n", "placed\n"]
    assert calls == [["gh", "api", "user"], ["gh", "api", "users/o"]]


def test_3141_a_runs_own_execute_wins_over_the_placed_one() -> None:
    placed: list[list[str]] = []
    own: list[list[str]] = []
    with forge_gh_call.executing(answering(placed)):
        forge_gh_call.run(["gh", "api", "user"], execute=answering(own))
    assert (placed, own) == ([], [["gh", "api", "user"]])


def test_3141_after_the_block_a_run_spawns_again() -> None:
    calls: list[list[str]] = []
    with forge_gh_call.executing(answering(calls)), forge_gh_call.executing(None):
        inner = forge_gh_call.run(["true"])
    after = forge_gh_call.run(["true"])
    assert calls == []  # None in the block spawns, as outside it
    assert (inner.returncode, inner.stdout, after.returncode, after.stdout) == (0, "", 0, "")
