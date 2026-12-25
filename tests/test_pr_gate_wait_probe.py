"""#2790: pr_gate.py --wait polls with conditional reads between its judgments, and runs the full
judgment again only once one of them moved, or at the timeout"""

import io
import json
import subprocess
from pathlib import Path
from typing import Any

from shipmill.forge import gh_call

from . import gate_command as gate
from .test_pr_gate import BOT, HEAD_SHA, environ, in_process, pr, thread

WAITING = {**pr(), "statusCheckRollup": [{"name": "test", "status": "IN_PROGRESS", "conclusion": None}]}
PULL = "repos/{owner}/{repo}/pulls/7"
PROBED = (
    PULL,
    f"repos/{{owner}}/{{repo}}/commits/{HEAD_SHA}/check-runs?per_page=100",
    f"repos/{{owner}}/{{repo}}/commits/{HEAD_SHA}/status?per_page=100",
    "repos/{owner}/{repo}/commits/main/check-runs?per_page=100",
    "repos/{owner}/{repo}/commits/main/status?per_page=100",
)


class Probed:
    """The gate's gh: each probe answered as GitHub answers a conditional read, 304 to the ETag it
    gave unless moves names that read's poll; every other call as test_pr_gate's fake answers it"""

    def __init__(self, tmp_path: Path, moves: frozenset[int] = frozenset()) -> None:
        fake: dict[str, Any] = {
            "7": WAITING,
            "repo": "demo/app",
            "issues": {},
            "base": {"sha": "ba5e0123456789", "statuses": [], "check_runs": []},
            "threads": {"7": thread()},
            "permissions": {},
            "reviews": {"7": []},
            "holds": [],
            "deployments": {},
            "incidents": {},
            "behind": {},
            "gained": {},
        }
        self.cwd = tmp_path / "outside"  # outside any checkout, as test_pr_gate's run_gate runs it
        self.cwd.mkdir()
        self.env = {"PATH": "/usr/bin:/bin", "GIT_CEILING_DIRECTORIES": str(tmp_path)}
        self.rest = in_process(fake, tmp_path / "gh-calls", self.env, self.cwd)
        self.moves = moves
        self.polls = 0  # the probe rounds: the first one is before the first judgment
        self.probes: list[tuple[str, int]] = []
        self.judged = 0

    def __call__(self, cmd: list[str], env: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        path = cmd[-1]
        if cmd[:2] == ["gh", "api"] and path in PROBED:
            if path == PULL:
                self.polls += 1
            etag = f'"{path}@{sum(1 for m in self.moves if m < self.polls)}"'  # each move a new ETag
            asked = cmd[cmd.index("-H") + 1].removeprefix("If-None-Match: ") if "-H" in cmd else None
            status = 304 if asked == etag else 200
            self.probes.append((path, status if asked is not None else 0))
            body: dict[str, Any] = {"total_count": 0, "check_runs": []}
            if path == PULL:
                body = {"head": {"sha": HEAD_SHA}, "base": {"ref": "main"}}
            elif "/status?" in path:  # the judgment reads the base head's statuses by this path too (D-75)
                body = {"sha": HEAD_SHA if HEAD_SHA in path else "ba5e0123456789", "total_count": 0, "statuses": []}
            out = "" if status == 304 else json.dumps(body)
            answer: subprocess.CompletedProcess[str] = gh_call.Response(
                cmd, 0 if status == 200 else 1, out, "", status, {"etag": etag}
            )
            return answer
        if cmd[:3] == ["gh", "pr", "view"]:
            self.judged += 1
        return self.rest(cmd, env)


def waited(gh: Probed, timeout: int) -> int:
    argv = ["7", "--bot-login", BOT, "--wait", "--interval", "1", "--timeout", str(timeout)]
    with environ(gh.env):
        return int(gate.main(argv, execute=gh, cwd=str(gh.cwd), out=io.StringIO(), err=io.StringIO()))


def test_2790_a_wait_judges_once_and_again_at_its_timeout_while_nothing_moved(tmp_path: Path) -> None:
    gh = Probed(tmp_path)
    assert waited(gh, 3) == gate.PENDING
    assert gh.judged == 2  # before: a full judgment every interval, 3 or 4 in 3 s
    assert gh.polls >= 3  # the first round, then one each interval
    first, later = gh.probes[: len(PROBED)], gh.probes[len(PROBED) :]
    assert [p for p, _ in first] == list(PROBED)  # each read whole: no ETag held yet
    conditional = [s for _, s in later if s]
    assert conditional and set(conditional) == {304}  # each 304 spends no rate limit


def test_2790_a_moved_read_runs_the_next_judgment_at_once(tmp_path: Path) -> None:
    gh = Probed(tmp_path, moves=frozenset({1}))  # the first poll after the first judgment finds a change
    assert waited(gh, 3) == gate.PENDING
    assert gh.judged == 3  # the first, the moved one, and the timeout's
