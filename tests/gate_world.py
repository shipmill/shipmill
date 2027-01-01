"""A machine of its own for `shipmill gate` run as a command (S-173-25): a home, a state
folder, a checkout whose origin is a folder here though its URL is GitHub's, and a `gh` and a `claude` on `PATH`.

`gh` answers from `answers.json` by its arguments, a call the file lacks fails and is noted in `unknown`, and
nothing reaches GitHub. `claude agents` lists the sessions of `sessions.json`; a headless session is a process
that sleeps until the test ends it or its deadline passes. Standard library alone: both stand-ins run this file by
itself"""

import fcntl
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = "acme/web"
LOGIN = "amy"
NEW = 9
AT = "2026-12-20T00:00:00Z"
DEADLINE = 600.0  # seconds a headless session runs at most, well past any test, so a killed run leaves none for long
HOME = Path(__file__).resolve().parent.parent  # this checkout, whose plugin and hooks a tick reads
HERE = (sys.executable, "-c", "from shipmill.commands.entry import run; run()")
CONFIG = """name = "web"
mode = "release"
branch = "main"
version_files = "pyproject"

[changelog]
style = "keep-a-changelog"

[bump]
from = "headings"
major = ["Breaking"]
minor = ["Added", "Changed"]
patch = ["Fixed"]

[lanes.stable]
schedule = ["Mon 07:00 UTC"]
github_release = true

[agents]
identity = "host"
mode = "headless"
prompt = "/t"
"""
RELEASE = "on: push\njobs:\n  release:\n    uses: shipmill/shipmill/.github/workflows/release.yml@v0\n"


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


@dataclass(frozen=True)
class World:
    root: Path

    @classmethod
    def made(cls, root: Path, config: str = CONFIG, deadline: float = DEADLINE) -> World:
        """A World whose headless sessions each end on `end()` or `deadline` seconds after they start"""
        found = cls(root)
        for folder in ("home", "bin", "state"):
            (root / folder).mkdir(parents=True)
        (root / "deadline").write_text(str(deadline), encoding="utf-8")
        origin, seed = root / "origin.git", root / "seed"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
        for name, value in (("user.name", "amy"), ("user.email", "amy@example.com"), ("commit.gpgsign", "false")):
            git(seed, "config", name, value)
        (seed / ".github" / "workflows").mkdir(parents=True)
        (seed / ".github" / "workflows" / "release.yml").write_text(RELEASE, encoding="utf-8")
        (seed / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
        (seed / "pyproject.toml").write_text('[project]\nname = "web"\nversion = "1.0.0"\n', encoding="utf-8")
        (seed / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n", encoding="utf-8")
        git(seed, "add", ".")
        git(seed, "commit", "-qm", "seed")
        git(seed, "push", "-q", str(origin), "main")
        subprocess.run(["git", "clone", "-q", str(origin), str(found.checkout)], check=True)
        git(found.checkout, "remote", "set-url", "origin", f"https://github.com/{REPO}.git")
        git(found.checkout, "config", "remote.origin.vcs", "scratch")
        found.program("git-remote-scratch", f'exec git remote-ext origin "git %s {shlex.quote(str(origin))}"')
        for name in ("gh", "claude"):
            found.program(
                name, shlex.join([sys.executable, "-I", str(Path(__file__).resolve()), name, str(root)]) + ' "$@"'
            )
        # `uvx shipmill==<version> <arguments>`, as a launch probes the plugin's release: this checkout, and no download
        found.program("uvx", f'shift\nexec {shlex.join(HERE)} "$@"')
        found.answer(answers(git(seed, "rev-parse", "HEAD")))
        found.live([])
        return found

    @property
    def checkout(self) -> Path:
        return self.root / "checkout"

    @property
    def state(self) -> Path:
        return self.checkout / ".git" / "shipmill"

    @property
    def env(self) -> dict[str, str]:
        kept = {k: v for k, v in os.environ.items() if k in ("LANG", "TMPDIR", "UV_CACHE_DIR", "USER")}
        path = os.pathsep.join([str(self.root / "bin"), os.environ["PATH"]])
        return kept | {
            "HOME": str(self.root / "home"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "PATH": path,
            "SHIPMILL_GATE_SWITCHED": "0.0.1",  # already switched, so the version the test names runs
        }

    def program(self, name: str, line: str) -> None:
        path = self.root / "bin" / name
        path.write_text(f"#!/bin/sh\n{line}\n", encoding="utf-8")
        path.chmod(0o755)

    def answer(self, reads: Mapping[str, Any]) -> None:
        """What `gh` answers, by its arguments joined"""
        (self.root / "answers.json").write_text(json.dumps(dict(reads)), encoding="utf-8")

    def live(self, sessions: Sequence[Mapping[str, Any]]) -> None:
        """What `claude agents` lists"""
        (self.root / "sessions.json").write_text(json.dumps(list(sessions)), encoding="utf-8")

    def gate(
        self, *args: str, by: Sequence[str] = HERE, repo: str = REPO, more: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        cmd = [*by, "--repo", str(self.checkout), "gate", repo, *args]
        return subprocess.run(cmd, capture_output=True, text=True, env=self.env | dict(more or {}), cwd=self.root)

    def calls(self, name: str) -> list[list[str]]:
        """Every call of `gh` or `claude` so far, or with `unknown` those of `gh` it had no answer to"""
        path = self.root / f"{name}.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []

    def end(self) -> None:
        """Lets every headless session finish, those of now and later; a second call changes nothing"""
        (self.root / "end").touch()

    def ended(self, seconds: float = 20) -> None:
        """Waits until no headless session this World started runs, and stops and names those still running then"""
        pids = [int(pid) for [pid] in self.calls("started")]
        end = time.monotonic() + seconds
        while (left := [pid for pid in pids if stand_in(pid, self.root)]) and time.monotonic() < end:
            time.sleep(0.05)
        for pid in left:
            os.kill(pid, signal.SIGTERM)
        assert not left, f"the stand-in sessions {left} of {self.root} were still running {seconds} s after end()"

    def until(self, holds: Callable[[], bool], seconds: float = 20) -> None:
        end = time.monotonic() + seconds
        while not holds():
            assert time.monotonic() < end, "it never held"
            time.sleep(0.05)

    def claim(self, number: int) -> str:
        """The text of the newest commit of an issue's claim"""
        kept = json.loads((self.root / "refs.json").read_text(encoding="utf-8"))
        return str(kept["commits"][kept["refs"][f"refs/shipmill/claims/{number}"]]["message"])

    def journal(self) -> list[str]:
        return (self.state / "ticks.jsonl").read_text(encoding="utf-8").splitlines()

    def files(self) -> dict[str, bytes]:
        """Every file the gate may write: its state folder, the host's, the home and the checkout's git refs"""
        folders = (self.state, self.root / "state", self.root / "home", self.checkout / ".git" / "refs")
        return {
            str(path.relative_to(self.root)): path.read_bytes()
            for folder in folders
            for path in sorted(folder.rglob("*"))
            if path.is_file()
        }


def stand_in(pid: int, root: Path) -> bool:
    """Whether a pid is still a running stand-in session of root's, a zombie not counted: once the stand-in exits,
    its pid may be any other process's"""
    cmd = ["ps", "-ww", "-o", "stat=,args=", "-p", str(pid)]
    ran = subprocess.run(cmd, capture_output=True, text=True, check=False)
    stat, _, args = ran.stdout.strip().partition(" ")
    return ran.returncode == 0 and not stat.startswith("Z") and f"{Path(__file__).name} claude {root} " in args


@dataclass
class Worlds:
    """Makes a test's Worlds under its folder and, as it leaves, ends each and waits for their sessions to exit,
    whatever the test's outcome: a session starts detached and would otherwise outlive its test (#4018)"""

    root: Path
    kept: list[World] = field(default_factory=list)

    def made(self, config: str = CONFIG, *, under: str = "", deadline: float = DEADLINE) -> World:
        world = World.made(self.root / under, config, deadline)
        self.kept.append(world)
        return world

    def __enter__(self) -> Worlds:
        return self

    def __exit__(self, *raised: object) -> None:
        for world in self.kept:
            world.end()
        for world in self.kept:
            world.ended()


def page(*nodes: Any) -> dict[str, Any]:
    return {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": list(nodes)}


def of_repo(**fields: Any) -> dict[str, Any]:
    return {"data": {"repository": fields}}


def answers(head: str, held: bool = False) -> dict[str, Any]:
    """What GitHub answers each read of a tick on a repo whose main is green at `head`, with one new issue, #9, and,
    held, an open `shipmill-hold`. A key ending in `*` answers every call that starts so"""
    query, two = "api graphql -f 'query=", "$owner: String!, $name: String!"
    sized = f"{two}, $size: Int!, $closed: Int!, $since: DateTime!"
    selected = "\n  repository(owner: $owner, name: $name) {\n    "
    none, runs = page(), {"total_count": 0, "workflow_runs": []}
    release = f"'repos/{REPO}/actions/workflows/release.yml/runs?*"
    tags = {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []}
    amy = {"author": {"__typename": "User", "login": LOGIN}, "authorAssociation": "OWNER"}
    new = {"number": NEW, "title": "The page is slow", "body": "It takes 9 s", "createdAt": AT, "updatedAt": AT}
    new |= amy | {"lastEditedAt": None, "milestone": None, "parent": None, "assignees": {"nodes": []}}
    new |= {"labels": page(), "timelineItems": none, "blockedBy": none, "subIssues": none, "url": "u"}
    new |= {"state": "OPEN", "stateReason": None, "closedAt": None, "reactions": {"totalCount": 0}}
    new |= {"comments": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []}}
    more = {"pageInfo": {"hasNextPage": False}, "nodes": []}
    item = new | {"__typename": "Issue", "repository": {"nameWithOwner": REPO}, "closedByPullRequestsReferences": more}
    item |= {"assignees": more, "blocking": more}
    target = {"oid": head, "statusCheckRollup": {"state": "SUCCESS"}, "history": {"nodes": []}}
    branch = {"defaultBranchRef": {"name": "main", "target": target}, "latestRelease": {"tagName": "v1.0.0"}}
    check = {"id": 1, "name": "ci", "status": "completed", "conclusion": "success", "head_sha": head, "html_url": "u"}
    check |= {"started_at": AT, "completed_at": AT, "app": {"slug": "github-actions"}, "details_url": "u"}
    changes = of_repo(**branch, updated=page(new), pulls=none, incidents=none, closed=none)
    marketplace = HOME.joinpath(".claude-plugin", "marketplace.json").read_text(encoding="utf-8")
    raw = "-H 'Accept: application/vnd.github.raw+json' repos/shipmill/shipmill/contents"
    return {
        f"api -i 'repos/{REPO}/actions/runs?*": runs,
        f"api -i 'repos/{REPO}/issues?*": [{"number": NEW, "updated_at": AT}],
        f"api -i repos/{REPO}/releases/latest": {"tag_name": "v1.0.0"},
        f"api -i repos/{REPO}/git/ref/heads/main": {"object": {"sha": head}},
        f"api -i {release}": runs,
        f"api --include {release}": runs,
        f"api --include repos/{REPO}/contents/.github/shipmill.toml": CONFIG,
        f"api --include repos/{REPO}": {"full_name": REPO, "permissions": {"push": True}, "private": False},
        f"api --include {raw}/.claude-plugin/marketplace.json": marketplace,
        "api --include user -q .login": LOGIN,
        f"api --include 'repos/{{owner}}/{{repo}}/issues/{NEW}'": {"number": NEW, "labels": []},
        "api user -q .login": LOGIN,
        "issue list --label shipmill-hold*": [{"number": 3, "title": "Hold"}] if held else [],
        f"issue list -R {REPO} --state open --label shipmill-upgrade*": [],
        f"issue list -R {REPO} --state open --label opportunity*": [],
        f"{query}query($o0: String!, $n0: String!, $k0: Int!)*": {"data": {"i0": {"issueOrPullRequest": item}}},
        f"repo view {REPO} --json defaultBranchRef": {"defaultBranchRef": {"name": "main"}},
        f"run list -R {REPO} -w release.yml*": [],
        "pr list --state open --json number,headRefName --limit 1000": [],
        f"pr list -R {REPO} --state closed --label decided*": [],
        f"api --paginate 'repos/{REPO}/issues?labels=shipmill-direction*": "",
        "api --include 'repos/{owner}/{repo}/commits/main/status*": {"state": "success", "sha": head}
        | {"total_count": 0, "statuses": []},
        "api --include 'repos/{owner}/{repo}/commits/main/check-runs*": {"total_count": 1}
        | {"check_runs": [check | {"check_suite": {"id": 1}}]},
        "api --paginate 'repos/{owner}/{repo}/commits/*": "",
        f"{query}query({two}, $since: DateTime!, $label: String!)*": changes,
        f"{query}query({two}, $label: String!)*": changes,
        f"{query}query({two}) {{ repository(owner: $owner, name: $name) {{ defaultBranchRef*": of_repo(
            defaultBranchRef={"name": "main", "target": target}, issues=page(new), pulls=none
        ),
        f"{query}\nquery({two}, $cursor: String) {{{selected}hasDiscussionsEnabled*": of_repo(
            hasDiscussionsEnabled=False, issues=page(new)
        ),
        f"{query}\nquery({two}, $label: String!, $cursor: String) {{{selected}issues(labels:*": of_repo(issues=none),
        f"{query}\nquery({sized}) {{{selected}open: issues(states: OPEN, l*": of_repo(
            open=none, closed=none, vetoable=none, tags=tags
        ),
        f"{query}\nquery({sized})*": of_repo(open=page(new), closed=none, vetoable=none, tags=tags),
        f"{query}\nquery({two}, $since: DateTime!) {{{selected}tags:*": of_repo(
            tags=tags, milestones=none, changed=none, pulls=none
        ),
        f"{query}\nquery({two}, $closed: Int!, $since: DateTime!) {{{selected}tags:*": of_repo(
            tags=tags, closed=none, vetoable=none
        ),
        f"{query}\nquery({two}) {{{selected}tags:*": of_repo(tags=tags, milestones=none),
    }


def noted(root: Path, name: str, words: Sequence[str]) -> None:
    with (root / f"{name}.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps(list(words)) + "\n")


def version() -> dict[str, str]:
    named = json.loads((HOME / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    return {"version": named["version"]}


def gh(root: Path, words: list[str]) -> int:
    noted(root, "gh", words)
    noted(root, "given", ["gh", *(name for name in SECRETS if name in os.environ)])
    line = " ".join(words)
    of_claims = line.startswith("api graphql --input -") or "object(oid:" in line or "{ id } }" in line
    if of_claims or ("/git/" in line and "/git/ref/heads" not in line):
        return refs(root, words)
    answers = json.loads((root / "answers.json").read_text(encoding="utf-8"))
    asked = shlex.join(words)
    found = next((v for k, v in answers.items() if asked == k or (k.endswith("*") and asked.startswith(k[:-1]))), None)
    if found is None:
        noted(root, "unknown", words)
        print(f"gh: no answer is recorded to: {asked}", file=sys.stderr)
        return 1
    included = "-i" in words or "--include" in words
    print(("HTTP/2.0 200 OK\r\n\r\n" if included else "") + (found if isinstance(found, str) else json.dumps(found)))
    return 0


def refs(root: Path, words: list[str]) -> int:
    """The claims' refs and commits, which a tick reads and writes: `replay.py` keeps them, one call at a time"""
    sys.path.insert(0, str(Path(__file__).resolve().parent))  # `-I` leaves this folder out
    from replay import Replay  # type: ignore[import-not-found]

    with (root / "refs.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        kept = root / "refs.json"
        replay = Replay(
            json.loads(kept.read_text(encoding="utf-8")) if kept.is_file() else {"repo": REPO, "viewer": LOGIN}
        )
        code, out, err = replay.answer(words, sys.stdin.read() if "-" in words else None)
        kept.write_text(json.dumps(replay.state), encoding="utf-8")
    sys.stdout.write(out)
    sys.stderr.write(err)
    return int(code)


SECRETS = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "GH_TOKEN")


def claude(root: Path, words: list[str]) -> int:
    noted(root, "claude", words)
    noted(root, "given", [" ".join(words[:2]), *(name for name in SECRETS if name in os.environ)])
    if words[:1] == ["agents"]:
        print((root / "sessions.json").read_text(encoding="utf-8"))
    elif words[:2] == ["auth", "status"]:
        print(json.dumps({"loggedIn": True}))
    elif words[:1] == ["--version"]:
        print("2.1.200 (Claude Code)")
    elif words[:1] == ["plugin"] and (root / "no-plugin").exists():
        print("[]")
    elif words[:1] == ["plugin"]:
        print(
            json.dumps(
                [{"id": "shipmill@shipmill", "scope": "user", "enabled": True, "installPath": str(HOME)} | version()]
            )
        )
    elif words[:1] == ["--bg"]:
        print("backgrounded\n  claude attach s9")
    elif words[:1] == ["stop"]:
        print("stopped")
    elif "-p" in words:
        noted(root, "started", [str(os.getpid())])
        until = time.monotonic() + float((root / "deadline").read_text(encoding="utf-8"))
        while root.exists() and not (root / "end").exists():
            if time.monotonic() >= until:
                print("claude: the stand-in session's deadline passed before the test ended it", file=sys.stderr)
                return 1
            time.sleep(0.1)
        print(
            json.dumps(
                {"type": "result", "subtype": "success", "is_error": False, "result": "Triaged #9", "num_turns": 3}
            )
        )
    else:
        print(f"claude: not recorded: {shlex.join(words)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit({"gh": gh, "claude": claude}[sys.argv[1]](Path(sys.argv[2]), sys.argv[3:]))
