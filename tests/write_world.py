"""A checkout and a GitHub for the tests of commands that write (spec 171): `World` holds one item of
a repo and answers gh in process through `replay.Replay`; `World.run` gives argv to a command module
through the runner, as the console script does"""

import datetime as dt
import functools
import importlib
import inspect
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shipmill import commands
from shipmill.commands import entry, frame
from shipmill.domain.items.intake_shown import Active, HeadShown
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.writer import AppReach, Gh, OneCall, Writer
from shipmill.host.git import Git
from shipmill.host.origin_head import state_folder
from shipmill.ops.project_moves import Heads
from shipmill.store.cache import Cache, NoReads
from shipmill.store.token_files import TokenFiles

from .conftest import POLICY, TEMPLATES, guarded_home
from .replay import Replay
from .test_s166_store import LOCAL

REPO = "romamo/demo"
BOT = "shipmill-demo[bot]"
NUMBER = 7
CONFIG = f'{POLICY}\n[agents]\nprompt = "/t"\nidentity = "host"\n\n[agents.roles]\nmaintainer = ["amy"]\n'
ASKED_AT = "2026-12-20T10:01:00Z"
QUESTION_ID = 101
CACHED_AT = dt.datetime(2026, 12, 20, 11, tzinfo=dt.UTC)


REPO_LABELS = ("project", "focus", "held", "planned")


def heads_in(state: str, check: int | None = 50, room: int | None = None) -> Heads:
    """Item 7 as a head in this state, with its check issue, and the free slots under a limit of 2"""
    head = HeadShown(NUMBER, state, "Which way?", "", None, check, {})
    return Heads({NUMBER: head}, None if room is None else Active(REPO, 2, 2 - room, room))


def comment(id_: int, login: str, body: str, at: str = ASKED_AT, association: str = "NONE") -> dict[str, Any]:
    """A comment as REST gives it"""
    return {
        "id": id_,
        "user": {"login": login, "type": "Bot" if login.endswith("[bot]") else "User"},
        "author_association": association,
        "body": body,
        "created_at": at,
        "updated_at": at,
        "html_url": f"https://github.com/{REPO}/issues/{NUMBER}#issuecomment-{id_}",
    }


def item(
    labels: Sequence[str] = (), *, state: str = "open", pull: bool = False, body: str = "", title: str = "Which way?"
) -> dict[str, Any]:
    """An issue, or a pull request, as REST's issues route gives it"""
    found = {
        "number": NUMBER,
        "state": state,
        "title": title,
        "body": body,
        "labels": [{"name": name} for name in labels],
        "user": {"login": BOT, "type": "Bot"},
        "author_association": "NONE",
        "created_at": "2026-12-20T10:00:00Z",
    }
    return found | ({"pull_request": {}} if pull else {})


def scratch(tree: Path, config: str, repo: str = REPO, files: Mapping[str, str] | None = None) -> None:
    """A checkout of repo at tree, whose `origin/HEAD` holds config and files"""
    git = Git(tree, "t", "t@example.com")
    tree.mkdir(exist_ok=True)
    git.run("init", "-q", "-b", "main")
    git.run("remote", "add", "origin", f"https://github.com/{repo}.git")
    for name, text in (files or {}).items():
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(text, encoding="utf-8")
    landed(tree, config)


def landed(root: Path, config: str | None) -> None:
    """`.github/shipmill.toml` committed as config, or gone with None, on `origin/HEAD` and in the work tree"""
    git = Git(root, "t", "t@example.com")
    path = root / ".github" / "shipmill.toml"
    path.parent.mkdir(exist_ok=True)
    if config is None:
        path.unlink()
    else:
        path.write_text(config, encoding="utf-8")
    git.run("add", "-A")
    git.run("commit", "-q", "--allow-empty", "-m", "config")
    git.run("update-ref", "refs/remotes/origin/main", "HEAD")
    git.run("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")


def with_origin(root: Path, repo: str = REPO) -> Path:
    """The checkout's origin a bare repo on this machine, at a path that reads as repo's, holding its main
    branch, so a command can fetch and push; its path"""
    git, origin = Git(root), root.parent / "github.com" / f"{repo}.git"
    origin.mkdir(parents=True)
    Git(origin).run("init", "-q", "--bare", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        git.run("config", key, value)
    git.run("remote", "set-url", "origin", str(origin))
    git.run("push", "-q", "origin", "main")
    return origin


def pull_head(root: Path, number: int, files: Mapping[str, str]) -> str:
    """One commit on main that holds files, which origin serves as the pull request's head alone; its SHA"""
    git = Git(root)
    git.run("switch", "-q", "--detach", "main")
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)  # git drops a folder with its last file
        (root / name).write_text(text, encoding="utf-8")
    git.run("add", "-A")
    git.run("commit", "-q", "-m", "Spec 001")
    head = git.sha()
    git.run("push", "-q", "origin", f"+{head}:refs/pull/{number}/head")
    git.run("switch", "-q", "main")
    return head


def app_env(root: Path, home: Path, app_id: int, repo: str = REPO) -> dict[str, str]:
    """The environment in which the App writes from the checkout at root: a key that is there, and a
    token kept from an earlier call, so nothing is signed or minted"""
    key = home / "app.pem"
    key.write_text("stand-in", encoding="utf-8")
    kept = root / ".git" / "shipmill" / "app-token.json"
    kept.parent.mkdir(exist_ok=True)
    until = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=55)
    token = {"token": "stand-in", "repository": repo, "app_id": app_id, "expires_at": until.isoformat()}
    kept.write_text(json.dumps(token), encoding="utf-8")
    for path in (key, kept):
        path.chmod(0o600)
    return {"SHIPMILL_APP_KEY": str(key)}


@dataclass(frozen=True)
class Answered:
    code: int
    out: str
    err: str

    @property
    def json(self) -> dict[str, Any]:
        found = json.loads(self.out)
        assert isinstance(found, dict)
        return found

    @property
    def codes(self) -> list[str]:
        """The codes of a refusal's object"""
        return [refusal["code"] for refusal in self.json["refusals"]]


@dataclass
class World:
    root: Path
    home: Path
    replay: Replay
    environ: dict[str, str] = field(default_factory=dict)
    reach: AppReach = field(default_factory=lambda: AppReach.real(TokenFiles()))
    given: dict[str, dict[str, Any]] = field(default_factory=dict)  # what a command's `run` takes, by module
    heads: Heads = field(default_factory=lambda: heads_in("PROJECT_ACTIVE"))  # what a project move reads
    now: dt.datetime = dt.datetime(2026, 12, 24, 12, 0, 30, tzinfo=dt.UTC)  # just after replay.NOW

    @classmethod
    def at(
        cls, tmp_path: Path, *, labels: Sequence[str] = (), comments: Sequence[dict[str, Any]] = (), **kw: Any
    ) -> World:
        """A world whose item 7 has these labels and comments; config is `origin/HEAD`'s, and the rest
        is `item`'s"""
        root = tmp_path / "demo"
        config, files = kw.pop("config", CONFIG), kw.pop("files", {})
        TEMPLATES.copy(root, ("write_world", config, *files.items()), lambda tree: scratch(tree, config, files=files))
        held = {str(NUMBER): {"issue": item(labels, **kw), "comments": list(comments)}}
        state = {"repo": REPO, "viewer": BOT, "items": held, "labels": list(REPO_LABELS)}
        return cls(root, guarded_home(tmp_path / "home"), Replay(state))

    @property
    def item(self) -> dict[str, Any]:
        found = self.replay.state["items"][str(NUMBER)]
        assert isinstance(found, dict)
        return found

    @property
    def bodies(self) -> list[str]:
        """The text of each comment on the item"""
        return [c["body"] for c in self.item["comments"]]

    @property
    def labels(self) -> list[str]:
        return [label["name"] for label in self.item["issue"]["labels"]]

    @property
    def steps(self) -> list[str]:
        """Each write asked for, in order: its method and target"""
        return [f"{w['method']} {w['target']}" for w in self.replay.writes]

    def node(self) -> dict[str, Any]:
        """The item as intake reads an issue from GraphQL"""

        def author(user: dict[str, Any]) -> dict[str, str]:
            return {"login": user["login"].removesuffix("[bot]"), "__typename": user["type"]}

        issue = self.item["issue"]
        closed = {"stateReason": "NOT_PLANNED", "closedAt": "2026-12-24T12:05:00Z"}
        return {
            "number": NUMBER,
            "url": f"https://github.com/{REPO}/issues/{NUMBER}",
            "title": issue["title"],
            "body": issue["body"],
            "createdAt": issue["created_at"],
            "state": issue["state"].upper(),
            **(closed if issue["state"] == "closed" else {"stateReason": None, "closedAt": None}),
            "reactions": {"totalCount": 0},
            "author": author(issue["user"]),
            "authorAssociation": issue["author_association"],
            "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": name} for name in self.labels]},
            "comments": {
                "nodes": [
                    {
                        "author": author(found["user"]),
                        "authorAssociation": found["author_association"],
                        "body": found["body"],
                        "createdAt": found["created_at"],
                        "databaseId": found["id"],
                    }
                    for found in self.item["comments"]
                ]
            },
        }

    def fail(self, write: int, stderr: str = "gh: HTTP 422", *, landed: bool = False) -> None:
        """Break the write at this place, from 0; landed for one that went through all the same"""
        self.replay.state["fail"][str(write)] = {"stderr": stderr, "landed": landed}

    @property
    def gh(self) -> Gh:
        """The gh its writers call"""
        return self.replay.gh

    def writer(self, top: Path, repo: str, command: str, *, once: OneCall | None = None) -> Writer:
        given: dict[str, Any] = {"environ": self.environ, "home": self.home, "reach": self.reach, "gh": self.gh}
        return Writer(top, repo, command, once=once, **given)

    def desk(
        self, root: Path, command: str, *, write: bool, repo: str | None = None, once: OneCall | None = None
    ) -> frame.Desk[ItemHub]:
        given: dict[str, Any] = {"environ": self.environ, "login": lambda: "amy", "writer": self.writer}
        return frame.desk(root, command, write=write, repo=repo, once=once, **given)

    def run(self, *argv: str, repo: Path | None = None, tty: bool = False, out: io.StringIO | None = None) -> Answered:
        """argv, its command's words first, through the runner"""
        found = commands.find(("--repo", str(repo or self.root), *argv))
        assert found is not None, argv
        printed, err = out or (_Terminal() if tty else io.StringIO()), io.StringIO()
        code = entry.execute(found, printed, err, self.load)
        return Answered(code, "" if printed.closed else printed.getvalue(), err.getvalue())

    def load(self, name: str) -> commands.Command:
        module = importlib.import_module(f"shipmill.commands.{name}")
        asked = inspect.signature(module.run).parameters
        ours = {"at": self.desk, "heads": lambda desk, viewer: self.heads, "now": self.now}
        run = functools.partial(
            module.run, **{key: value for key, value in ours.items() if key in asked}, **self.given.get(name, {})
        )
        return _Placed(module.HELP, run, getattr(module, "OWN_TEXT", False), getattr(module, "PASSES_THROUGH", False))

    def cache(self) -> Cache:
        folder = state_folder(self.root)
        assert folder is not None
        app = "SHIPMILL_APP_KEY" in self.environ  # the App's rows are kept apart, under its login
        return Cache(folder, NoReads(), lambda: CACHED_AT, login=lambda: BOT if app else None, listed_mounts=LOCAL)

    def seed(self) -> None:
        """The item's row in the checkout's cache, as a read before the write left it"""
        cache = self.cache()
        try:
            at = CACHED_AT - dt.timedelta(minutes=30)
            assert cache.write(ItemFacts(ItemRef(REPO, NUMBER), Kind.ISSUE, labels=Labels.of(self.labels)), at)
        finally:
            cache.close()

    def row(self) -> ItemFacts | None:
        cache = self.cache()
        try:
            known = cache.known(ItemRef(REPO, NUMBER))
        finally:
            cache.close()
        return None if known is None else known.facts


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@dataclass
class _Placed:
    HELP: str
    run: Any
    OWN_TEXT: bool
    PASSES_THROUGH: bool
