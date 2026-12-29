"""Spec 038, #589 (S-038-26): one product, a home repo and two components, driven from a fault
in component A to its fix in component B and back, over one scripted forge with no network.

Every write goes through the real `shipmill gh` (in process, its gh replaced by the forge):
A's session's as `shipmill gh` in A's checkout, the coordinator's as `shipmill gh --product`
in the home repo's checkout, chains.py link's and upstream_state.py's included, so the token
each write carries is the one GitHub minted for it. A's triage is the real triage_state.py,
run as the watch runs it, its main in this process (#3136), over a stand-in gh answering from
the same forge"""

import contextlib
import datetime as dt
import functools
import importlib.util
import io
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.commands import state_upstream
from shipmill.domain.items.link import LinkKind
from shipmill.domain.items.origin import Origin
from shipmill.domain.marks.agent_marker import MARKER, PAIR, carries
from shipmill.forge import upstream_reads
from shipmill.forge.chain_reads import items_query
from shipmill.forge.gh_merge import named_repo
from shipmill.forge.gh_product import product_refusal
from shipmill.forge.item_hub import VIEWER
from shipmill.forge.person_login import UrllibWeb
from shipmill.forge.writer import AppReach
from shipmill.ops.text_write import filed as filed_body
from shipmill.store.token_files import TokenFiles
from shipmill.views import View

from . import verdicts, watch_out
from . import writes as wt
from .conftest import at_origin_head, guarded_home
from .gh_main import main
from .in_process import gh_answering, triage_run
from .linking import ADD, BLOCKERS, ITEM, PARENT, Linked, asked
from .replay import Replay
from .test_app import APP_ID, GRANTED, REPO, FakeSigner
from .test_app_gh import WITH_APP, checkout
from .test_app_token import FAKE_GH as RECORDING_GH
from .test_app_token import executable
from .test_chains_e2e import gh_answer
from .test_component_read import READ
from .test_product_token import ASKED, ProductApi
from .write_world import Answered, landed

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "github-issue-triage" / "scripts"
WATCH = ROOT / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
COMMENTS = ROOT / "skills" / "github-issue-triage" / "references" / "comments.md"
HOME = REPO  # romamo/demo: the product's home repo, whose gate is the coordinator
A, B = "romamo/api", "romamo/web"  # the two components, under the App's one romamo installation
PIN = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
UVX = ["uvx", f"shipmill=={PIN}"]
SLUG = "demo-agent"  # the App's bot, as GraphQL spells its login
BOT = f"{SLUG}[bot]"
TOP = 'name = "demo"\nmode = "off"\n\n'  # what every config names (spec 166, R-2)
COMPONENT = TOP + WITH_APP + f'\n[product]\nhome = "{HOME}"\n'
COORDINATOR = TOP + WITH_APP + f'\n[product]\nrepos = ["{A}", "{B}"]\n'
CONFIGS = {HOME: COORDINATOR, A: COMPONENT, B: COMPONENT}
SESSION = dict(GRANTED)  # a session's one-repo token asks these


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# -- the forge ------------------------------------------------------------------------------


@dataclass
class Note:
    body: str
    at: str
    login: str
    bot: bool
    association: str

    def node(self) -> dict[str, Any]:
        author = {"__typename": "Bot" if self.bot else "User", "login": self.login}
        return {"body": self.body, "createdAt": self.at, "author": author, "authorAssociation": self.association}


@dataclass
class Ticket:
    repo: str
    number: int
    title: str
    body: str
    labels: list[str]
    login: str
    bot: bool
    association: str
    comments: list[Note] = field(default_factory=list)
    blocked_by: list[str] = field(default_factory=list)
    subs: list[str] = field(default_factory=list)
    state: str = "OPEN"
    reason: str | None = None
    closed_at: str | None = None
    closer: tuple[str, bool] | None = None
    pr: int | None = None

    @property
    def ref(self) -> str:
        return f"{self.repo}#{self.number}"

    @property
    def id(self) -> str:
        return f"I_{self.ref}"


@dataclass(frozen=True)
class Call:
    """One gh command `shipmill gh` ran: the token it carried, GH_REPO, and its arguments"""

    token: str
    target: str | None
    args: tuple[str, ...]


class Forge:
    """GitHub across the product's three repos: issues, comments, labels, both link forms, and
    closes, each event a minute after the last. It answers the GraphQL of chains.py and
    upstream_state.py, the gh commands `shipmill gh` runs (recorded with their token), and
    triage_state.py through the stand-in gh"""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.tickets: dict[str, Ticket] = {}
        self.minute = 0
        self.calls: list[Call] = []  # every gh command `shipmill gh` ran
        self.files = {f"{B}:src/orders.ts": "export const PAGE = 100\n"}

    def now(self) -> str:
        self.minute += 1
        return f"2026-10-24T{10 + self.minute // 60:02d}:{self.minute % 60:02d}:00Z"

    def find(self, owner: str, name: str, number: int) -> Ticket:
        return next(
            t for t in self.tickets.values() if t.repo.lower() == f"{owner}/{name}".lower() and t.number == number
        )

    def by_id(self, node: str) -> Ticket:
        return next(t for t in self.tickets.values() if t.id == node)

    def open(
        self, repo: str, title: str, body: str, labels: list[str], login: str, bot: bool, association: str
    ) -> Ticket:
        number = 1 + max((t.number for t in self.tickets.values() if t.repo == repo), default=0)
        ticket = Ticket(repo, number, title, body, labels, login, bot, association)
        self.tickets[ticket.ref] = ticket
        return ticket

    def close(self, ref: str, login: str, bot: bool, reason: str = "COMPLETED", pr: int | None = None) -> None:
        ticket = self.tickets[ref]
        ticket.state, ticket.reason, ticket.closed_at = "CLOSED", reason, self.now()
        ticket.closer, ticket.pr = (login, bot), pr

    # -- `shipmill gh`'s gh, as a GhRunner

    def gh(self, default: str) -> Any:
        """The gh `shipmill gh` runs in a checkout whose origin is default: it records the
        command and its token, then does what gh would, printing gh's output"""

        def run(argv: Sequence[str], env: Mapping[str, str]) -> int:
            args = list(argv[1:])
            target = env.get("GH_REPO")
            self.calls.append(Call(env["GH_TOKEN"], target, tuple(args)))
            repo = named_repo(args) or target or default
            return self.command(repo, args)

        return run

    def capture(self) -> Any:
        """The gh `shipmill gh` reads an edit's current body with (spec 050), as a GhCapture:
        recorded with its token like every other gh command, answering GitHub's REST issue"""

        def read(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
            args = list(argv[1:])
            self.calls.append(Call(env["GH_TOKEN"], env.get("GH_REPO"), tuple(args)))
            if args[2:] == ["--jq", ".visibility"]:  # the leak check's read of a repo a body names (S-081-18)
                return 0, "public\n"
            if args == list(VIEWER):
                return 0, f"{SLUG}[bot]\n"
            if args[:2] == ["api", "--paginate"]:  # the thread a close reads its verdict from (#3229)
                owner, name, _, at, _ = args[2].removeprefix("repos/").split("/")
                notes = self.find(owner, name, int(at)).comments
                rows = [
                    [f"{n.login}[bot]" if n.bot else n.login, n.association, n.body, n.at, str(i), n.at]
                    for i, n in enumerate(notes, start=1)
                ]
                return 0, "".join(f"{json.dumps(row)}\n" for row in rows)
            if args[:2] == ["issue", "comment"]:  # an operation's own write, whose URL it reads (spec 150)
                flags = dict(zip(args[3::2], args[4::2], strict=False))
                owner, name = flags["-R"].split("/")
                self.find(owner, name, int(args[2])).comments.append(
                    Note(flags["--body"], self.now(), SLUG, True, "NONE")
                )
                return 0, f"https://github.com/{flags['-R']}/issues/{args[2]}#issuecomment-1\n"
            if args[0] == "api" and args[1].endswith("/comments"):  # spec 158 section 11: the write's answer
                owner, name, _, at, _ = args[1].removeprefix("repos/").split("/")
                body = wt.body_of(args)
                self.find(owner, name, int(at)).comments.append(Note(body, self.now(), SLUG, True, "NONE"))
                return 0, wt.comment_answer(f"{owner}/{name}", int(at), body, SLUG)
            assert len(args) == 2 and args[0] == "api", args
            owner, name, kind, number = args[1].removeprefix("repos/").split("/")
            assert kind == "issues", args
            ticket = self.find(owner, name, int(number))  # `triage verdict` reads its state too (spec 150)
            found = {"number": int(number), "body": ticket.body or None, "state": ticket.state.lower()}
            return 0, json.dumps({**found, "created_at": self.now()})

        return read

    def answered(self, argv: list[str], env: Mapping[str, str]) -> tuple[int, str]:
        """A GraphQL call of `link` with the App's token, recorded like every other"""
        self.calls.append(Call(env["GH_TOKEN"], env.get("GH_REPO"), tuple(argv[1:])))
        response = self.graphql(*asked(argv[1:]))
        return 1 if response.get("errors") else 0, json.dumps(response)

    def command(self, repo: str, args: list[str]) -> int:
        if args[:2] == ["api", "graphql"]:
            response = self.graphql(*asked(args))
            print(json.dumps(response))
            return 1 if response.get("errors") else 0
        if args[:3] == ["api", "-X", "PATCH"]:  # a body edit (spec 050)
            owner, name, _, at = args[3].removeprefix("repos/").split("/")  # shipmill gh hands the body inline, marked
            assert len(args) == 6 and args[4] == "-f" and args[5].startswith("body="), args
            self.find(owner, name, int(at)).body = args[5].removeprefix("body=")
            print("{}")
            return 0
        if args[0] == "api":  # a REST read, such as a file's contents
            owner, name, rest = args[1].removeprefix("repos/").split("/", 2)
            path = rest.removeprefix("contents/")
            print(json.dumps({"path": path, "content": self.files[f"{owner}/{name}:{path}"]}))
            return 0
        flags = dict(zip(args[2::2], args[3::2], strict=False))
        if args[:2] == ["issue", "create"]:
            body = flags["--body"]  # shipmill gh hands gh the body file's text, marked (spec 050)
            labels = [flags["--label"]] if "--label" in flags else []
            ticket = self.open(repo, flags["--title"], body, labels, SLUG, True, "NONE")
            print(f"https://github.com/{repo}/issues/{ticket.number}")
            return 0
        number = int(args[2])
        owner, _, name = repo.partition("/")
        ticket = self.find(owner, name, number)
        flags = dict(zip(args[3::2], args[4::2], strict=False))
        if args[:2] == ["issue", "comment"]:
            body = flags["--body"]  # shipmill gh hands gh the body file's text, marked (spec 050)
            ticket.comments.append(Note(body, self.now(), SLUG, True, "NONE"))
            return 0
        if args[:2] == ["issue", "close"]:
            self.close(
                ticket.ref, SLUG, True, {"completed": "COMPLETED", "not planned": "NOT_PLANNED"}[flags["--reason"]]
            )
            return 0
        raise AssertionError(f"gh {' '.join(args)}: not a command this forge knows")

    # -- GraphQL: chains.py link's and upstream_state.py's queries

    def native(self, ref: str) -> dict[str, Any]:
        t = self.tickets[ref]
        return {
            "number": t.number,
            "state": t.state,
            "stateReason": t.reason,
            "closedAt": t.closed_at,
            "repository": {"nameWithOwner": t.repo},
        }

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}}
        if query == ITEM:
            t = self.find(variables["owner"], variables["name"], variables["number"])
            node = {
                "__typename": "Issue",
                "id": t.id,
                "number": t.number,
                "state": t.state,
                "body": t.body,
                "createdAt": "2026-01-01T00:00:00Z",
                "lastEditedAt": None,
                "author": self.author(t),
                "authorAssociation": t.association,
                "labels": {"nodes": [{"name": n} for n in t.labels]},
                "comments": {"nodes": [c.node() for c in t.comments]},  # its waits (S-160-23)
            }
            return {"data": {"repository": {"nameWithOwner": t.repo, "issueOrPullRequest": node}}}
        if query == BLOCKERS:
            nodes = [self.native(r) for r in self.by_id(variables["id"]).blocked_by]
            return {"data": {"node": {"blockedBy": {**page, "nodes": nodes}}}}
        if query == PARENT:
            child = self.by_id(variables["id"])
            parent = next((t for t in self.tickets.values() if child.ref in t.subs), None)
            return {"data": {"node": {"parent": None if parent is None else self.native(parent.ref)}}}
        if query == ADD[LinkKind.WAITS_ON]:
            self.by_id(variables["one"]).blocked_by.append(self.by_id(variables["other"]).ref)
            return {"data": {"addBlockedBy": {"issue": {"id": variables["one"]}}}}
        if query == ADD[LinkKind.CHILD]:
            self.by_id(variables["one"]).subs.append(self.by_id(variables["other"]).ref)
            return {"data": {"addSubIssue": {"issue": {"id": variables["one"]}}}}
        if query == upstream_reads.REPORTS:
            repo = f"{variables['owner']}/{variables['name']}".lower()
            found: list[dict[str, Any]] = [
                {"number": t.number, "author": self.author(t), "authorAssociation": t.association}
                for t in self.tickets.values()
                if t.repo.lower() == repo and t.state == "OPEN" and "upstream" in t.labels
            ]
            return {"data": {"repository": {"issues": {**page, "nodes": found}}}}
        if query == upstream_reads.REPORT:
            t = self.find(variables["owner"], variables["name"], variables["number"])
            issue = {
                "number": t.number,
                "body": t.body,
                "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in t.labels]},
                "comments": {
                    "pageInfo": {"hasPreviousPage": False, "startCursor": None},
                    "nodes": [c.node() for c in t.comments],
                },
                "subIssues": {"pageInfo": {"hasNextPage": False}, "nodes": [self.native(s) for s in t.subs]},
                "blockedBy": {"pageInfo": {"hasNextPage": False}, "nodes": [self.native(b) for b in t.blocked_by]},
            }
            return {"data": {"repository": {"issue": issue}}}
        count = sum(1 for key in variables if key.startswith("o"))
        if query == items_query(count):  # chains.py link's cycle walk (spec 041)
            return {"data": {f"i{i}": {"issueOrPullRequest": self.item(variables, i)} for i in range(count)}}
        assert query == upstream_reads.children_query(count), f"an unexpected query: {query[:80]}"
        data = {}
        for i in range(count):
            t = self.find(variables[f"o{i}"], variables[f"n{i}"], variables[f"k{i}"])
            data[f"c{i}"] = {"issueOrPullRequest": {"__typename": "Issue", "state": t.state, "stateReason": t.reason}}
        return {"data": data}

    def item(self, variables: dict[str, Any], i: int) -> dict[str, Any]:
        """The i-th item of chains.py's item query, as GitHub answers it"""
        t = self.find(variables[f"o{i}"], variables[f"n{i}"], variables[f"k{i}"])

        def linked(refs: list[str]) -> dict[str, Any]:
            return {"pageInfo": {"hasNextPage": False}, "nodes": [self.native(r) for r in refs]}

        parent = next((p for p in self.tickets.values() if t.ref in p.subs), None)
        return {
            "__typename": "Issue",
            "number": t.number,
            "title": t.title,
            "state": t.state,
            "stateReason": t.reason,
            "body": t.body,
            "author": self.author(t),
            "authorAssociation": t.association,
            "createdAt": "2026-01-01T00:00:00Z",
            "lastEditedAt": None,
            "comments": {"nodes": [c.node() for c in t.comments]},  # its waits (S-160-23)
            "repository": {"nameWithOwner": t.repo},
            "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in t.labels]},
            "assignees": {"pageInfo": {"hasNextPage": False}, "nodes": []},
            "updatedAt": "2026-01-01T00:00:00Z",
            "milestone": None,
            "closedByPullRequestsReferences": linked([]),
            "blockedBy": linked(t.blocked_by),
            "subIssues": linked(t.subs),
            "blocking": linked([b.ref for b in self.tickets.values() if t.ref in b.blocked_by]),
            "parent": None if parent is None else self.native(parent.ref),
        }

    @staticmethod
    def author(t: Ticket) -> dict[str, Any]:
        return {"__typename": "Bot" if t.bot else "User", "login": t.login}

    # -- triage_state.py, through the stand-in gh

    def answers(self) -> dict[str, Any]:
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}}
        first = {}
        for repo in sorted({t.repo for t in self.tickets.values()}):
            mine = sorted((t for t in self.tickets.values() if t.repo == repo), key=lambda t: -t.number)
            first[repo] = {
                "open": {**page, "nodes": [self.open_node(t) for t in mine if t.state == "OPEN"]},
                "tags": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []},
                "closed": {"nodes": [self.closed_node(t) for t in mine if t.state == "CLOSED"]},
                "vetoable": {**page, "nodes": []},
            }
        items = {ref: {"__typename": "Issue", **self.native(ref)} for ref in self.tickets}
        comments = {
            ref: {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": [c.node() for c in t.comments]}
            for ref, t in self.tickets.items()
        }
        return {"first": first, "items": items, "comments": comments}

    def open_node(self, t: Ticket) -> dict[str, Any]:
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}}
        return {
            "number": t.number,
            "title": t.title,
            "body": t.body,
            "author": self.author(t),
            "authorAssociation": t.association,
            "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in t.labels]},
            "assignees": {"nodes": []},
            "comments": {"nodes": [c.node() for c in t.comments]},
            "timelineItems": {**page, "nodes": []},
            "blockedBy": {**page, "nodes": [self.native(r) for r in t.blocked_by]},
            "subIssues": {**page, "nodes": [self.native(r) for r in t.subs]},
        }

    def closed_node(self, t: Ticket) -> dict[str, Any]:
        assert t.closer is not None
        who, bot = t.closer
        closer = None if t.pr is None else {"__typename": "PullRequest", "number": t.pr, "merged": True}
        return {
            "number": t.number,
            "title": t.title,
            "stateReason": t.reason,
            "body": t.body,
            "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in t.labels]},
            "comments": {"nodes": [c.node() for c in t.comments[-5:]]},
            "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
            "timelineItems": {
                "nodes": [
                    {
                        "createdAt": t.closed_at,
                        "actor": {"__typename": "Bot" if bot else "User", "login": who},
                        "closer": closer,
                    }
                ]
            },
        }


# -- the checkouts and their sessions ----------------------------------------------------


@dataclass
class Product:
    """The forge, GitHub's App API, the host, and a checkout per repo; each session runs its
    `shipmill gh` and scripts from its own checkout"""

    forge: Forge
    api: ProductApi
    home: Path  # the host's home, with the App's key at its default path
    fakes: Path
    checkouts: dict[str, Path]

    def environ(self) -> dict[str, str]:
        return {
            "XDG_STATE_HOME": str(self.forge.tmp / "host-state"),
            "PATH": os.pathsep.join([str(self.fakes), "/usr/bin", "/bin"]),
            "RECORD": str(self.fakes),
        }

    def shipmill(self, repo: str, *argv: str) -> int:
        """`shipmill --repo <repo's checkout> <argv>`, in process"""
        code: int = main(
            ["--repo", str(self.checkouts[repo]), *argv],
            api=self.api,
            signer=FakeSigner(),
            environ=self.environ(),
            home=self.home,
            gh_runner=self.forge.gh(repo),
            gh_capture=self.forge.capture(),
        )
        return code

    def execute(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        """The commands chains.py and upstream_state.py run: git, plain gh (the host's login,
        for reads), and the plugin's pinned `shipmill gh`"""
        if cmd[0] == "git":
            return subprocess.run(cmd, capture_output=True, text=True, check=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            if cmd[0] == "gh":
                response = self.forge.graphql(*asked(cmd[1:]))
                print(json.dumps(response))
                code = 1 if response.get("errors") else 0
            else:
                assert cmd[:2] == UVX and cmd[2] == "--repo", cmd
                repo = next(r for r, top in self.checkouts.items() if str(top.resolve()) == cmd[3])
                code = self.shipmill(repo, *cmd[4:])
        return subprocess.CompletedProcess(cmd, code, out.getvalue(), "")

    def body(self, name: str, text: str) -> str:
        path = self.forge.tmp / "bodies" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def linking(self, repo: str, *argv: str) -> Answered:
        """`script chains link` in repo's checkout: a call with a token is the forge's to record"""
        landed(self.checkouts[repo], CONFIGS[repo])
        reach = AppReach(self.api, FakeSigner(), UrllibWeb(), TokenFiles())
        here = Linked(self.checkouts[repo], self.home, Replay({"repo": repo, "viewer": BOT}), self.environ(), reach)
        here.graphql, here.app = self.forge.graphql, self.forge.answered
        return here.run("script", "chains", "link", *argv, "--json")

    def link(self, repo: str, *argv: str) -> list[str]:
        done = self.linking(repo, *argv)
        assert done.code == 0, done.out
        lines: list[str] = done.json["lines"]
        return lines

    def upstream(self) -> tuple[int, dict[str, tuple[str, str]]]:
        """upstream_state.py in the home repo's checkout, as the coordinator's watch runs it"""
        found = state_upstream.read(HOME, self.checkouts[HOME], BOT, execute=self.execute)
        return View.of(found).exit_code(found), {row.ref: (row.state.value, row.note) for row in found.rows}

    def triage(self, repo: str) -> tuple[int, dict[str, tuple[str, str]]]:
        """triage_state.py on repo as its watch reads it: what `state watch` asks by the
        checkout's config, its [product] home as --home"""
        root = self.checkouts[repo]
        w = watch_out.watch(root, repo=repo, bot_login=BOT, trusted_only=True)
        asked = watch_out.triage_asked(w)
        flags = ["--bot-login", BOT, "--trusted-only", "--no-cache"]
        flags += [] if asked.setup.home is None else ["--home", asked.setup.home]
        fake = json.loads(json.dumps(self.forge.answers()))
        # its main in this process (#3136), in its checkout, which has no docs/product.md: spec
        # 111's reads stay off
        proc = triage_run(self.checkouts[repo], gh_answering(functools.partial(gh_answer, fake)), repo, *flags)
        assert proc.returncode in (0, 1), proc.stderr
        rows = [json.loads(line) for line in proc.stdout.splitlines()]
        return proc.returncode, {f"{repo}#{r['number']}": (r["state"], r["note"]) for r in rows}


@pytest.fixture
def product(tmp_path: Path) -> Product:
    fakes, home = tmp_path / "fakes", tmp_path / "home"
    fakes.mkdir()
    executable(fakes / "gh", RECORDING_GH)  # on PATH for `shipmill gh` to find; the forge runs instead
    key = guarded_home(home) / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    key.write_text("not a real key\n", encoding="utf-8")
    key.chmod(0o600)
    checkouts = {}
    for repo, config in ((HOME, COORDINATOR), (A, COMPONENT), (B, COMPONENT)):
        folder = tmp_path / repo.replace("/", "-")
        folder.mkdir()
        checkouts[repo] = at_origin_head(checkout(folder, config, origin=f"https://github.com/{repo}.git"))
    # the App on the home repo and both components, a session's permissions on each
    granted = {A: dict(GRANTED), B: dict(GRANTED)}
    api = ProductApi(granted=granted, configs={HOME: COORDINATOR}, now=dt.datetime.now(dt.UTC))
    return Product(Forge(tmp_path), api, home, fakes, checkouts)


def template(heading: str, start: str) -> str:
    """The first comments.md line after heading that starts with start"""
    after = COMMENTS.read_text(encoding="utf-8").split(f"\n## {heading}\n", 1)[1]
    return next(line for line in after.splitlines() if line.startswith(start))


def minted(api: ProductApi) -> dict[str, dict[str, Any]]:
    """Each token GitHub minted, by value: the repositories and permissions it was asked for"""
    return {f"token-{i}": dict(body) for i, (_, body) in enumerate(api.posts, start=1)}


# -- the run ------------------------------------------------------------------------------------

REPORT = """Checkout fails for an order of more than 100 lines. It holds #1.

## Reproduce

POST /orders with 101 lines returns 502; with 100 lines it returns 201

## Touches

The orders page of the web app, which pages the order's lines

## Suspected code

Guess: the page size the web app caps an order's lines at
"""


def test_s038_26_a_fault_in_one_component_is_routed_to_another_and_closed_back(product: Product) -> None:
    forge = product.forge
    issue = forge.open(A, "Checkout fails on a big order", "", [], "maria", False, "OWNER")
    waiting = issue.ref
    said = verdicts.implement("The plan:\n\n- read the order's lines in pages", repo=A)  # by `triage verdict`
    issue.comments.append(Note(said, forge.now(), SLUG, True, "NONE"))

    # 1. A's session traces it to B's code and reports it in its own repo (resolve, Phase 2)
    filed = ["issue", "create", "--label", "upstream", "--title", "Orders over 100 lines fail"]
    assert product.shipmill(A, "gh", *filed, "--body-file", product.body("report", REPORT)) == 0
    report = f"{A}#2"
    assert forge.tickets[report].labels == ["upstream"]
    assert product.link(A, waiting, "--blocked-by", report) == [f"linked: {waiting} is blocked by {report}"]
    hold = f"On hold: waits on {report}, the upstream report of orders over 100 lines"
    assert product.shipmill(A, "gh", "issue", "comment", "1", "--body-file", product.body("hold", hold)) == 0
    routed = template("Upstream report", "Triage: **upstream**. Routed by").replace("{owner/home}", HOME)
    assert product.shipmill(A, "gh", "issue", "comment", "2", "--body-file", product.body("t2", routed)) == 0
    # A's session can't link to B's repo, nor write there (S-038-10, S-038-11)
    calls = len(forge.calls)
    refused = product.linking(A, waiting, "--blocked-by", f"{B}#9")
    assert (refused.code, refused.codes, len(forge.calls)) == (2, ["CROSS_REPO"], calls)

    code, rows = product.triage(A)
    assert code == 0  # nothing for A's gate to start: it waits outside
    assert rows[report] == ("UPSTREAM", f"routed by {HOME}")
    assert rows[waiting][0] == "BLOCKED" and report in rows[waiting][1]

    # 2. The coordinator routes it: reads B's code, files the fix in B, links it under the report
    assert product.upstream() == (1, {report: ("ROUTE_DUE", "no children")})
    assert product.shipmill(HOME, "gh", "--product", B, "api", f"repos/{B}/contents/src/orders.ts") == 0
    quoted = REPORT.split("\n", 1)[1]
    routed_body = f"Routed from {report}, an upstream report of the product's {A}:\n\n{quoted}"
    filed = ["issue", "create", "-R", B, "--title", "Page an order's lines past 100"]
    assert product.shipmill(HOME, "gh", "--product", B, *filed, "--body-file", product.body("routed", routed_body)) == 0
    fix = f"{B}#1"
    assert product.link(HOME, "--product", report, "--child", fix) == [f"linked: {fix} is a sub-issue of {report}"]
    assert product.upstream() == (0, {report: ("ROUTED", f"children 0/1 closed {fix}:open")})
    # B's own session takes the routed issue up, in its own repo, like any other
    assert product.triage(B) == (1, {fix: ("NEW", "")})
    assert product.triage(A)[1][waiting][0] == "BLOCKED"

    # 3. B's pull request merges and closes it
    forge.close(fix, SLUG, True, pr=12)
    assert product.upstream() == (1, {report: ("CLOSE_DUE", f"completed, children 1/1 closed {fix}:closed")})

    # 4. The coordinator closes the report as completed, with its summary (comments.md)
    line = template("Upstream report", "- {owner/repo#C}:")
    item = line.replace("{owner/repo#C}", fix).replace("{completed | not planned}", "completed")
    item = item.replace("{by owner/repo#PR | with no pull request}", f"by {B}#12")
    summary = f"Every issue this was routed to is closed:\n\n{item}\n\nThe orders page now pages an order's lines.\n"
    posted = ["issue", "comment", "2", "-R", A, "--body-file", product.body("summary", summary)]
    assert product.shipmill(HOME, "gh", "--product", A, *posted) == 0
    assert product.shipmill(HOME, "gh", "--product", A, "issue", "close", "2", "-R", A, "--reason", "completed") == 0
    closed = forge.tickets[report]
    assert (closed.state, closed.reason) == ("CLOSED", "COMPLETED")
    assert closed.comments[-1].body.startswith(
        f"Every issue this was routed to is closed:\n\n- {fix}: completed, by {B}#12"
    )
    assert product.upstream() == (0, {})

    # A's issue reads UNBLOCKED in its own repo: its session reads the summary and resumes
    code, rows = product.triage(A)
    assert code == 1
    assert rows[waiting][0] == "UNBLOCKED" and f"{report}:closed" in rows[waiting][1]
    assert report not in rows  # a report the coordinator closed is never a SUSPECT_CLOSE

    # Along the way: every write carried a token GitHub minted for it, and named only its scope
    tokens = minted(product.api)
    session = {t for t, asked in tokens.items() if asked["permissions"] == SESSION}
    coordinator = {t for t, asked in tokens.items() if asked["permissions"] == ASKED}
    # A's refused link asked the home's list, with the read token over the home alone (S-038-11)
    reader = {t for t, asked in tokens.items() if asked["permissions"] == READ}
    assert [tokens[t]["repositories"] for t in reader] == [["demo"]]
    assert not any(c.token in reader for c in forge.calls)
    assert session | coordinator | reader == set(tokens) and session and coordinator
    # A's session: romamo/api alone; the home's reads its own login, to tell whose text is shipmill's
    at_home = {t for t in session if tokens[t]["repositories"] == ["demo"]}
    assert not any(c.token in at_home for c in forge.calls)
    assert all(tokens[t]["repositories"] == ["api"] for t in session - at_home)
    # the coordinator's: the listed repos and the home of the same owner (S-038-8, #1032)
    assert all(tokens[t]["repositories"] == ["api", "web", "demo"] for t in coordinator)
    a_calls = [c for c in forge.calls if c.token in session]
    product_calls = [c for c in forge.calls if c.token in coordinator]
    assert len(a_calls) + len(product_calls) == len(forge.calls)
    # A's session: no -R and no GH_REPO but its own repo, and every mutation on its own issues
    assert a_calls and all(c.target is None and named_repo(list(c.args)) in (None, A) for c in a_calls)
    for c in a_calls:
        if c.args[:2] == ("api", "graphql"):
            query, variables = asked(list(c.args))
            ids = [v for k, v in variables.items() if k in ("id", "one", "other")]
            assert all(forge.by_id(str(i)).repo == A for i in ids), c
            assert ids or f"{variables['owner']}/{variables['name']}" == A, c  # an item read by its number
        elif c.args[:3] == ("api", "-X", "PATCH"):
            assert c.args[3].startswith(f"repos/{A}/issues/"), c
    # the product token: issues and reads only, never contents or a pull request
    assert {c.args[0] for c in product_calls} == {"issue", "api"}
    for c in product_calls:
        assert product_refusal(list(c.args)) is None
        assert c.target in (A, B) or (c.target is None and c.args[:2] == ("api", "graphql"))  # its query names the repo
        if c.args[:2] == ("api", "graphql"):
            query, _ = asked(list(c.args))
            assert query == ADD[LinkKind.CHILD] or not query.lstrip().startswith("mutation"), c
        elif c.args[:3] == ("api", "-X", "PATCH"):  # the body edit, through REST (spec 050)
            assert c.args[3].startswith(f"repos/{A}/issues/"), c
        elif c.args[2:] == ("--jq", ".visibility"):  # the leak check's read of a repo a body names (S-081-18)
            assert c.args[1] in {f"repos/{repo}" for repo in (A, B)}, c
        elif c.args[:2] == ("api", "--paginate"):  # the thread a close reads its verdict from (#3229)
            assert c.args[2].startswith(f"repos/{A}/issues/"), c
        elif c.args[0] == "api":  # a GET: no -X, -f, or --input; a file, or the body an edit reads first
            assert len(c.args) == 2 and ("/contents/" in c.args[1] or c.args[1].startswith(f"repos/{A}/issues/")), c
        else:
            assert c.args[1] in ("create", "comment", "close"), c

    def mutations(calls: list[Call]) -> list[str]:
        queries = [asked(list(c.args))[0] for c in calls if c.args[:2] == ("api", "graphql")]
        mutated = [q for q in queries if q.lstrip().startswith("mutation")]
        return mutated + ["PATCH" for c in calls if c.args[:3] == ("api", "-X", "PATCH")]

    # S-160-23: each link is its relation alone, no line written beside it
    assert mutations(a_calls) == [ADD[LinkKind.WAITS_ON]]  # A's link, in A
    assert mutations(product_calls) == [ADD[LinkKind.CHILD]]  # the coordinator's link, on A's report
    # no body edit here any more (S-160-23), so S-050-3's read before an edit is test_agent_marker.py's
    assert not [c for c in forge.calls if c.args[:3] == ("api", "-X", "PATCH")]
    # and kept its origin: maria's issue stays hers, the report A's session filed stays an agent's
    assert not carries(forge.tickets[waiting].body)
    assert forge.tickets[waiting].body == ""
    edited_report = forge.tickets[report].body
    # S-165-2: the report a session filed opens with its filed pair, its text right under it
    assert edited_report.startswith(f"{filed_body('', Origin.STEERED)}\n\n{REPORT.rstrip()}")
    assert edited_report.endswith(PAIR)
    assert "Depends on" not in edited_report and edited_report.count(MARKER) == 1
    issue_writes = [c.args[:2] for c in product_calls if c.args[0] == "issue"]
    assert issue_writes == [("issue", "create"), ("issue", "comment"), ("issue", "close")]
    # upstream_state.py read each component's reports with the product token, the home repo's with plain gh
    read = {c.target for c in product_calls if c.args[:2] == ("api", "graphql") and upstream_reads.REPORTS in c.args[3]}
    assert read == {A, B}
    assert all(tokens[t]["permissions"]["contents"] == "read" for t in coordinator)
    assert all(tokens[t]["permissions"]["pull_requests"] == "read" for t in coordinator)
    assert not any(c.args[0] == "pr" for c in forge.calls)
