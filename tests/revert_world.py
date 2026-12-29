"""`revert open`'s checkout, origin and GitHub (specs 079 and 171): two merges of the App on a red default
branch. The commits have fixed dates, so every text that names one reads the same on each machine.

`tests/fixtures/replay/revert_open.json` keeps what the last release with the old code wrote here. A
developer has it answer again, which reads no GitHub, with

    uvx --from shipmill==0.411.0 python -m tests.revert_world

The command writes as the App alone, which `tests.replay_runs` can't give a release: `gh` and the App's API
are passed to the release's own `main`. Standard library alone, but for that `main`"""

import contextlib
import copy
import datetime as dt
import importlib
import io
import json
import os
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .replay import Replay

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "replay" / "revert_open.json"
REPO = "demo/app"
BOT = "shipmill-demo[bot]"
APP_ID = 12345
RUN = f"https://github.com/{REPO}/actions/runs/900"
SESSION = "0b9e6a52-3c1f-4d8e-9a7b-2f5c8d1e4a60"
ROUTE = f"repos/{REPO}"
CLOSED_AT = "2026-11-18T10:00:00Z"
PRODUCT = (
    "# Demo\n\n## Mission\n\nOne.\n\n## Users\n\n- U-1: a user\n\n## Goals\n\n- G-1: one\n- G-2: two\n\n"
    "## Non-goals\n\n## Quality bar\n\n- Q-1: fail fast\n"
)
A_BODY = "Adds more.\n\n## Plan\n\n- Serves: G-2\n- Files: `a.txt`\n- Order: one\n- Proof: tests\n\nFixes #5\n"
B_BODY = "Changes b.\n\n## Plan\n\n- Serves: quality bar (Q-1)\n- Files: `b.txt`\n- Order: one\n- Proof: tests\n"


def git(root: Path, *args: str) -> str:
    dated = {f"GIT_{who}_DATE": "2026-11-18T09:00:00Z" for who in ("AUTHOR", "COMMITTER")}
    ran = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env={**os.environ, **dated}
    )
    return ran.stdout.strip()


def write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def pushed(root: Path, message: str) -> str:
    """The work tree committed and pushed to main"""
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    git(root, "push", "-q", "origin", "main")
    return git(root, "rev-parse", "HEAD")


@dataclass
class Repo:
    """origin, its clone, and main's first-parent history: start, then #11 merged with a merge commit (its
    feature commit beside), then #12 squashed onto it, the red head"""

    root: Path
    start: str
    feature: str
    merge_a: str
    squash_b: str

    @property
    def head(self) -> str:
        return git(self.root, "rev-parse", "origin/main")

    def branches(self) -> list[str]:
        named = git(self.root, "ls-remote", "--heads", "origin").split()[1::2]
        return [name.removeprefix("refs/heads/") for name in named]


def build(folder: Path, config: str) -> Repo:
    """origin at a path GitHub's URL pattern reads as demo/app, so the command takes it for one"""
    origin, root = folder / "github.com" / "demo" / "app.git", folder / "clone"
    origin.parent.mkdir(parents=True)
    root.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    git(root, "init", "-q", "-b", "main")
    for key, value in (("user.name", "Dev"), ("user.email", "dev@example.com"), ("commit.gpgsign", "false")):
        git(root, "config", key, value)
    git(root, "remote", "add", "origin", str(origin))
    files = {"a.txt": "one\n", "b.txt": "two\n", "docs/product.md": PRODUCT, ".github/shipmill.toml": config}
    for path, text in files.items():
        write(root, path, text)
    start = pushed(root, "Start")
    git(root, "remote", "set-head", "origin", "main")
    git(root, "switch", "-q", "-c", "feature-a")
    write(root, "a.txt", "one\nmore\n")
    git(root, "commit", "-q", "-am", "Add more to a")
    feature = git(root, "rev-parse", "HEAD")
    git(root, "switch", "-q", "main")
    git(root, "merge", "-q", "--no-ff", "feature-a", "-m", "Merge pull request #11 from demo/feature-a")
    merge_a = git(root, "rev-parse", "HEAD")
    write(root, "b.txt", "two\nchanged\n")
    return Repo(root, start, feature, merge_a, pushed(root, "Change b (#12)"))


def job(conclusion: str, run: int = 900, job_id: int = 901, name: str = "test") -> dict[str, Any]:
    url = f"https://github.com/{REPO}/actions/runs/{run}/job/{job_id}"
    return {
        "id": job_id,
        "name": name,
        "status": "completed",
        "conclusion": conclusion,
        "started_at": "2026-11-19T08:00:00Z",
        "html_url": url,
        "details_url": url,
        "check_suite": {"id": run + 7},
        "app": {"id": 15368},
    }


def issue(number: int, state: str = "closed", **kw: Any) -> dict[str, Any]:
    found = {
        "number": number,
        "state": state,
        "title": f"Issue {number}",
        "body": "",
        "labels": [],
        "user": {"login": "amy", "type": "User"},
        "author_association": "NONE",
        "created_at": "2026-11-01T10:00:00Z",
    }
    return {"issue": found | kw, "comments": []}


class GitHub(Replay):
    """main's head failed `test` on its second attempt; #11 and #12 are the App's merges, in no tag. #11 closed
    #5, #6 (open again) and #8 (not planned); #12 closed #5 and #7. A test changes `pulls`, `tags`, `checks` or
    `closes` before it runs the command"""

    def __init__(self, repo: Repo) -> None:
        issues = {str(n): issue(n, state) for n, state in ((5, "closed"), (6, "open"), (7, "closed"), (8, "closed"))}
        numbered = {**issues, "19": issue(19)}  # the next item opened is #20
        super().__init__({"repo": REPO, "viewer": BOT, "items": numbered, "labels": ["bug"]})
        self.repo, self.head = repo, repo.head
        self.checks = [job("failure"), job("success", 910, 911, "lint")]
        self.pulls = {
            11: self._merged(11, repo.merge_a, "Add more to a", A_BODY),
            12: self._merged(12, repo.squash_b, "Change b", B_BODY),
        }
        self.tags: list[dict[str, Any]] = []
        self.closes = {11: [5, 6, 8], 12: [5, 7]}
        self.not_planned = {8}
        self.attempt = 2

    @staticmethod
    def _merged(number: int, sha: str, title: str, body: str) -> dict[str, Any]:
        merged = {"merged_at": CLOSED_AT, "merge_commit_sha": sha, "base": {"ref": "main"}, "merged_by": {"login": BOT}}
        return {"number": number, "title": title, "body": body, **merged}

    def _recorded(self, words: list[str]) -> tuple[int, str, str]:
        """The reads the recording's items don't answer, by their route"""
        query = next((word for word in words if word.startswith("query=")), "")
        if "refs/tags/" in query:
            return 0, json.dumps({"data": {"repository": {"refs": {"nodes": self.tags}}}}), ""
        if "closingIssuesReferences" in query:
            number = next(int(word.partition("=")[2]) for word in words if word.startswith("number="))
            refs = {"closingIssuesReferences": {"nodes": [self._closing(n) for n in self.closes[number]]}}
            return 0, json.dumps({"data": {"repository": {"pullRequest": refs}}}), ""
        route = next((word for word in words if word.startswith(ROUTE)), "").removeprefix(f"{ROUTE}/")
        found: Any = None
        if route == "commits/main/status?per_page=100":
            found = {"sha": self.head, "total_count": 0, "statuses": []}
        elif route == f"commits/{self.head}/check-runs?per_page=100&filter=all":
            return 0, "".join(json.dumps(check) + "\n" for check in self.checks), ""
        elif route in (f"commits?sha={self.head}&per_page={many}" for many in (30, 100)):
            found = self._history()
        elif route == "actions/runs/900":
            found = {"id": 900, "workflow_id": 7, "run_attempt": self.attempt, "html_url": RUN, "event": "push"}
        elif "/check-runs?check_name=test" in route:  # `test` passed on start, and didn't run on #11's merge
            passed = self.repo.start in route
            return 0, json.dumps(job("success", 800, 801)) if passed else "", ""
        elif route.startswith("actions/runs?head_sha="):
            passed = self.repo.start in route
            return 0, json.dumps({"id": 800, "workflow_id": 7, "check_suite_id": 807}) if passed else "", ""
        elif route.startswith("pulls/"):
            found = self.pulls.get(int(route.removeprefix("pulls/")))
        elif route.startswith("commits/") and route.endswith("/pulls"):
            sha = route.split("/")[1]
            found = [pull for pull in self.pulls.values() if pull["merge_commit_sha"] == sha]
        return super()._recorded(words) if found is None else (0, json.dumps(found), "")

    def _closing(self, number: int) -> dict[str, Any]:
        held = self.state["items"][str(number)]["issue"]
        shut = held["state"] == "closed"
        reason = ("NOT_PLANNED" if number in self.not_planned else "COMPLETED") if shut else None
        at = (held.get("closed_at") or CLOSED_AT) if shut else None
        there = {"nameWithOwner": REPO}
        return {
            "number": number,
            "state": held["state"].upper(),
            "stateReason": reason,
            "closedAt": at,
            "repository": there,
        }

    def _history(self) -> list[dict[str, Any]]:
        rows = git(self.repo.root, "rev-list", "--first-parent", "--parents", "origin/main").splitlines()
        return [
            {
                "sha": sha,
                "parents": [{"sha": parent} for parent in parents],
                "commit": {"committer": {"date": f"2026-11-{19 - at:02d}T07:00:00Z"}},
            }
            for at, (sha, *parents) in enumerate(row.split() for row in rows)
        ]


def app_env(root: Path, home: Path) -> dict[str, str]:
    """The App's key, and its token as an earlier call kept it, so nothing is minted"""
    key, kept = home / "app.pem", root / ".git" / "shipmill" / "app-token.json"
    key.write_text("stand-in", encoding="utf-8")
    kept.parent.mkdir(exist_ok=True)
    until = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=55)
    token = {"token": "stand-in", "repository": REPO, "app_id": APP_ID, "expires_at": until.isoformat()}
    kept.write_text(json.dumps(token), encoding="utf-8")
    for path in (key, kept):
        path.chmod(0o600)
    return {"SHIPMILL_APP_KEY": str(key), "PATH": os.environ["PATH"]}


@dataclass
class _Api:
    """api.github.com for the App's login"""

    asked: list[str] = field(default_factory=list)

    def get(self, path: str, token: str | None) -> SimpleNamespace:
        self.asked.append(path)
        return SimpleNamespace(status=200, body=json.dumps({"slug": BOT.removesuffix("[bot]"), "id": APP_ID}))


def reverts(repo: Repo) -> list[dict[str, str]]:
    """Each branch the command pushed, with its commits' trees and messages, newest first"""
    found = []
    for branch in (name for name in repo.branches() if name != "main"):
        git(repo.root, "fetch", "-q", "origin", branch)
        found.append({"branch": branch, "log": git(repo.root, "log", "--format=%T %B", f"{repo.head}..FETCH_HEAD")})
    return found


def released(run: Mapping[str, Any], config: str, folder: Path) -> dict[str, Any]:
    """What the installed release does with the run's arguments"""
    main = importlib.import_module("shipmill.cli").main  # the installed release's, a module this tree no longer has

    from shipmill.domain.errors import ShipmillError

    repo, home = build(folder, config), folder / "home"
    (home / ".config" / "shipmill").mkdir(parents=True)
    (home / ".config" / "shipmill" / "private.toml").touch()
    github = GitHub(repo)
    github.state["fail"] = copy.deepcopy(run.get("fail", {}))

    def gh(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        code, out, _ = github.answer(list(argv)[1:])
        return code, out

    printed, said = io.StringIO(), None
    signer = SimpleNamespace(sign=lambda key, data: b"signature")
    given: dict[str, Any] = {"api": _Api(), "signer": signer, "environ": app_env(repo.root, home), "home": home}
    given["gh_capture"] = gh  # of a release whose old CLI still ran `shipmill gh`
    with contextlib.redirect_stdout(printed):
        try:
            code = main(["--repo", str(repo.root), *run["args"]], **given)
        except ShipmillError as error:
            code, said = 2, str(error)
    if github.state["unknown"]:
        raise RuntimeError(github.state["unknown"])
    answer = {"lines": printed.getvalue().splitlines(), "refused": said}
    return {"code": code, "answer": answer, "writes": github.sent(), "pushed": reverts(repo)}


if __name__ == "__main__":
    held = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for one in held["runs"]:
        with tempfile.TemporaryDirectory() as tmp:
            one |= released(one, held["config"], Path(tmp))
    FIXTURE.write_text(json.dumps(held, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
