"""Spec 158, part 3: every operation's `Done` names the items it wrote on (`touched`), and the
shared path, `operations.settle`, drops their rows from the item cache after the writes. The
operations run through the CLI against a real item cache in the test checkout's state folder;
gh is stood in for, so no test reaches the network"""

import ast
import dataclasses
import datetime as dt
import functools
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import cli, item_cache, moves, operations
from shipmill.agent_marker import marked
from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.model import Change, ItemFacts, ItemRef, Kind, Known, Unread

from . import questions
from . import writes as wt
from .conftest import POLICY
from .test_answer import QUESTION, at
from .test_app import REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, checkout, default_branch, host
from .test_app_token import MintApi
from .test_moves import intake
from .test_plans import POSTED as PLAN
from .test_progress_wait import Chains, Item, shipmill

__all__ = ["host"]  # the fixture, shared with test_app_gh

BOT = "shipmill-demo[bot]"
HOST_CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'
READ_AT = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)
CONTROL = ItemRef(REPO, 99)  # an item no operation here writes on: its row stays
DECIDED = questions.decided("contract-change", dt.datetime(2026, 12, 2, 14, tzinfo=dt.UTC), "x", to="amy")
GOALS = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-6: Buyers can track a widget. Check: `track` names its van. By: 2026-12-31\n\n"
    "## Non-goals\n\n- N-1: Vans\n\n## Quality bar\n\n- Q-1: Tests pass\n"
)


@dataclass
class Gh:
    """gh as `shipmill gh` runs it, its output captured: the viewer, open item 7 with these
    labels and body, its comments (login, association, body), the repo's labels, and the URL of
    each write. rows records, at each call, whether the cache in folder still holds item 7's row"""

    labels: tuple[str, ...] = ()
    body: str = ""
    thread: tuple[tuple[str, str, str], ...] = ()
    folder: Path | None = None
    calls: list[list[str]] = field(default_factory=list)
    rows: list[bool] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        if self.folder is not None:
            self.rows.append(ItemRef(REPO, 7) in cached(self.folder, [ItemRef(REPO, 7)]))
        if args[:2] == ["api", "graphql"]:
            return 0, f"{BOT}\n"
        if args[:2] == ["api", "--paginate"] and args[2].endswith("/labels"):
            return 0, "project\nfocus\nheld\nplanned\nneeds-decision\ndecided\n"
        if args[:2] == ["api", "--paginate"]:
            jq = args[args.index("--jq") + 1]
            if "html_url" in jq:  # spec 150's rows: login, association, body, url
                return 0, "".join(
                    json.dumps([a, s, b, f"https://x/{i}"]) + "\n" for i, (a, s, b) in enumerate(self.thread)
                )
            rows = (json.dumps([a, s, b, at(i + 1), str(100 + i)]) for i, (a, s, b) in enumerate(self.thread))
            return 0, "".join(f"{row}\n" for row in rows)
        if args[:2] == ["label", "create"]:
            return 0, ""
        if args[0] == "api" and args[1].endswith("/comments"):  # spec 158 section 11: a comment's create
            number = int(args[1].split("/")[-2])
            return 0, wt.comment_answer(REPO, number, wt.body_of(args), BOT)
        if args[0] == "api":
            issue = {
                "state": "open",
                "title": "Head",
                "labels": [{"name": n} for n in self.labels],
                "body": self.body,
                "created_at": at(0),
                "user": {"login": BOT},  # #3067: the App opened it, so a plan's pair counts (D-62)
                "author_association": "NONE",
            }
            return 0, json.dumps(issue)
        if args[:2] == ["issue", "create"]:
            return 0, f"https://github.com/{REPO}/issues/51\n"
        if args[1] == "edit":
            return 0, ""
        return 0, f"https://github.com/{REPO}/issues/7#issuecomment-1\n"

    def writes(self) -> list[int]:
        """The index of each call that writes"""
        return [i for i, c in enumerate(self.calls) if c[0] in ("issue", "pr", "label") or "-X" in c]


@dataclass
class ReadingsGh(Gh):
    """Gh, answering spec 160's read of item 7's texts: its body and comment 101, both amy's"""

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        if args[:2] == ["api", "graphql"] and any("issueOrPullRequest" in arg for arg in args):
            self.calls.append(args)
            text = {
                "body": "Fix it.",
                "createdAt": at(0),
                "lastEditedAt": None,
                "author": {"__typename": "User", "login": "amy"},
                "authorAssociation": "OWNER",
            }
            page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [{**text, "databaseId": 101}]}
            return 0, json.dumps({"data": {"repository": {"issueOrPullRequest": {**text, "comments": page}}}})
        return super().__call__(argv, env)


def facts(ref: ItemRef) -> ItemFacts:
    return ItemFacts(ref, Kind.ISSUE, title=f"issue {ref.number}", updated_at="2026-12-15T08:00:00Z")


EARLIER = "an-earlier-reader"  # the login the seeded rows were extracted with, which no settle here opens with


def seed(root: Path, refs: Iterable[ItemRef], login: str | None = EARLIER) -> Path:
    """The checkout's item cache holding a row of each ref and of CONTROL, extracted with login;
    its folder. Spec 158 section 11 (S-158-34): no write applies to a row of another login, so a
    settle drops each touched one; test_s158_write_through.py covers the rows a write updates"""
    folder = item_cache.state_folder(root)
    assert folder is not None
    cache = item_cache.Cache(folder, item_cache.NoReads(), login=lambda: login)
    try:
        for ref in (*refs, CONTROL):
            assert cache.write(facts(ref), READ_AT)
    finally:
        cache.close()
    return folder


def cached(folder: Path, refs: Iterable[ItemRef]) -> set[ItemRef]:
    """Which of refs the cache in folder holds a row of"""
    cache = item_cache.Cache(folder, item_cache.NoReads())
    try:
        return {ref for ref in refs if cache.known(ref) is not None}
    finally:
        cache.close()


def run(root: Path, host: Host, gh: Gh, args: Sequence[str], chains: Chains | None = None) -> int:
    return main(
        ["--repo", str(root), *args],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        gh_runner=lambda argv, env: gh(argv, env)[0],
        gh_feed=lambda argv, env, fed: gh(argv, env)[0],
        login=lambda: "amy",
        state=intake(),
        chains=chains or Chains(),
    )


def plan_file(root: Path) -> str:
    path = root.parent / "plan.md"
    path.write_text("Fix the parser.\n", encoding="utf-8")
    return str(path)


def goals(root: Path) -> None:
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "product.md").write_text(GOALS, encoding="utf-8")


def notify(root: Path) -> None:
    """The default branch's config letting agents decide an interpretation and tell (S-150-8)"""
    config = POLICY + HOST_CONFIG + '\n[decisions]\ninterpretation = "notify"\n'
    default_branch(root, {".github/shipmill.toml": config})


@dataclass(frozen=True)
class Case:
    """One registered operation, run for real: its args, gh's item, and what it touches"""

    args: tuple[str, ...]
    gh: Callable[[], Gh] = Gh
    touched: tuple[int, ...] = (7,)
    chains: tuple[Mapping[str, object], ...] = ()
    setup: Callable[[Path], None] = lambda root: None
    app: bool = False  # run as the App, through spec 147's harness: gh an Item


def _asked() -> tuple[tuple[str, str, str], ...]:
    return ((BOT, "NONE", marked(QUESTION)),)


ASK = ("--to", "amy", "--question", "keep it?", "--option", "Keep: x", "--option", "Drop: y", "--zone", "scope")
BY = ("--by", "amy")
LABELS = {"add": (), "resume": ("project", "held"), "unfocus": ("project", "focus")}
# S-158-23: each operation cli.OPERATIONS registers, run so that it writes
CASES: dict[str, Case] = {
    "decision answer": Case(
        ("decision", "answer", "7", "1", *BY), lambda: Gh(labels=("needs-decision",), thread=_asked())
    ),
    "decision note": Case(("decision", "note", "7", "--text", "keep it", *BY)),
    "decision veto": Case(
        ("decision", "veto", "7", "--text", "keep it", *BY), lambda: Gh(thread=((BOT, "NONE", DECIDED),))
    ),
    "decision ask": Case(("decision", "ask", "7", *ASK)),
    "decision decide": Case(
        (
            "decision",
            "decide",
            "7",
            "--to",
            "amy",
            "--zone",
            "interpretation",
            "--text",
            "rename",
            "--why",
            "clear",
            "--not-taken",
            "keep: nothing changes",
        ),
        setup=notify,
    ),
    "goal-plan answer": Case(("goal-plan", "answer", "7", "accept", *BY), lambda: Gh(labels=("goal-plan",), body=PLAN)),
    "opportunity accept": Case(
        ("opportunity", "accept", "7", "G-6", *BY), lambda: Gh(labels=("opportunity",)), setup=goals
    ),
    "opportunity decline": Case(
        ("opportunity", "decline", "7", "--reason", "no", *BY), lambda: Gh(labels=("opportunity",))
    ),
    **{
        f"project {verb}": Case(
            ("project", verb, "7", *BY, *(("--reason", "done") if verb == "stop" else ())),
            functools.partial(Gh, labels=LABELS.get(verb, ("project",))),
        )
        for verb in ("add", "focus", "unfocus", "continue", "hold", "resume", "stop")
    },
    "triage verdict": Case(("triage", "verdict", "7", "implement")),
    "readings record": Case(("readings", "record", "7", "--of", "101", "--edited", at(0), "veto=yes"), ReadingsGh),
    "progress": Case(("progress", "5", "--text", "Rebased"), touched=(5,), app=True),
    "wait": Case(
        ("wait", "5", "--on", f"{REPO}#7", "--why", "the parser lands first"),
        touched=(5, 7),
        chains=({"ok": True, "link": "linked"},),
        app=True,
    ),
    "link": Case(("link", "#7", "--blocked-by", "#8"), touched=(7, 8), chains=({"ok": True, "link": "linked"},)),
    "unlink": Case(
        ("unlink", "#7", "--blocked-by", "#8"), touched=(7, 8), chains=({"ok": True, "link": "not linked"},)
    ),
}


# proves: S-158-23
def test_s158_23_the_cases_cover_every_operation_the_cli_registers() -> None:
    assert set(CASES) == cli.OPERATIONS


# proves: S-158-23
@pytest.mark.parametrize("operation", sorted(cli.OPERATIONS))
def test_s158_23_each_operations_run_deletes_the_rows_of_the_items_it_touched(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], operation: str
) -> None:
    case = CASES[operation]
    root = checkout(tmp_path, WITH_APP if case.app else HOST_CONFIG)
    case.setup(root)
    touched = [ItemRef(REPO, n) for n in case.touched]
    folder = seed(root, touched)
    args = list(case.args)
    if operation == "triage verdict":
        args += ["--plan-file", plan_file(root)]
    if case.app:
        item = Item(items={(REPO, 5): (True, False), (REPO, 7): (True, False)})
        code = shipmill(root, host, item, [*args, "--json"], key_file(tmp_path), Chains(*case.chains))
    else:
        code = run(root, host, case.gh(), [*args, "--json"], Chains(*case.chains))
    assert code == 0, capsys.readouterr()
    found = json.loads(capsys.readouterr().out)
    assert (found["ok"], found["operation"]) == (True, operation)
    assert cached(folder, [*touched, CONTROL]) == {CONTROL}


# proves: S-158-23
def test_s158_23_a_dry_run_touches_nothing_and_drops_no_row(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    folder = seed(root, [ItemRef(REPO, 7)])
    assert run(root, host, Gh(), ["decision", "note", "7", "--text", "keep it", *BY, "--dry-run", "--json"]) == 0
    assert cached(folder, [ItemRef(REPO, 7), CONTROL]) == {ItemRef(REPO, 7), CONTROL}


# proves: S-158-23
def test_s158_23_the_status_route_of_shipmill_gh_drops_its_items_row(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    folder = seed(root, [ItemRef(REPO, 7)])
    gh = StatusGh()
    assert run(root, host, gh, ["gh", "issue", "comment", "7", "--status", "--body", "Rebased"]) == 0
    assert gh.wrote and cached(folder, [ItemRef(REPO, 7), CONTROL]) == {CONTROL}


@dataclass
class StatusGh(Gh):
    """gh for a host's status write: the viewer by REST, no comments yet, then the create"""

    wrote: bool = False

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        if args[:2] == ["api", "user"]:
            return 0, "amy\n"
        if args[0] == "api" and "-f" in args:
            self.wrote = True
            return 0, json.dumps({"html_url": f"https://github.com/{REPO}/issues/7#issuecomment-1"})
        if args[-2:] == ["--jq", ".visibility"]:
            return 0, "public\n"
        return super().__call__(argv, env)


# -- S-158-23: Done.touched is required, and settle is the one path that drops a row --------


@dataclass
class Source:
    """A model.ItemSource that records what it was asked to forget"""

    forgotten: list[tuple[ItemRef, ...]] = field(default_factory=list)
    applied: list[tuple[Change, ...]] = field(default_factory=list)

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        raise AssertionError("settle reads nothing")

    def listed_at(self, repo: str) -> dt.datetime | None:
        raise AssertionError("settle reads nothing")

    def forget(self, refs: Iterable[ItemRef]) -> None:
        self.forgotten.append(tuple(refs))

    def apply(self, changes: Sequence[Change]) -> frozenset[ItemRef]:
        self.applied.append(tuple(changes))
        return frozenset()


# proves: S-158-23
def test_s158_23_done_requires_touched_and_settle_forgets_exactly_those() -> None:
    with pytest.raises(TypeError, match="touched"):
        operations.Done("u", False, False)  # type: ignore[call-arg]
    with pytest.raises(ReleaseError, match="ItemRefs alone"):
        operations.Done("u", False, False, touched=("o/r#7",))  # type: ignore[arg-type]
    with pytest.raises(ReleaseError, match="a dry run writes nothing"):
        operations.Done(None, True, False, touched=(ItemRef("o/r", 7),))
    source = Source()
    done = operations.Done("u", False, False, touched=(ItemRef("o/r", 7), ItemRef("o/r", 8)))
    assert operations.settle(done, source) is done
    assert operations.settle(dataclasses.replace(done, touched=()), source).touched == ()
    assert source.forgotten == [(ItemRef("o/r", 7), ItemRef("o/r", 8))]
    assert "touched" not in done.as_dict()


# proves: S-158-23
def test_s158_23_an_unregistered_operation_is_refused_by_the_shared_path(tmp_path: Path) -> None:
    with pytest.raises(ReleaseError, match="no operation the CLI registers"):
        cli._settled(tmp_path, "pool take", operations.Done("u", False, False, touched=()), lambda root, cache: None)


OPERATION_MODULES = ("answer", "moves", "decision_note", "decision_veto", "asking", "progress", "wait", "link")


# proves: S-158-23
@pytest.mark.parametrize("module", OPERATION_MODULES)
def test_s158_23_no_operation_deletes_a_row_itself(module: str) -> None:
    source = Path(__file__).resolve().parents[1] / "src" / "shipmill" / f"{module}.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    imported = {
        alias.name for node in ast.walk(tree) if isinstance(node, ast.Import | ast.ImportFrom) for alias in node.names
    } | {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
    assert not imported & {"item_cache", "shipmill.item_cache", "sqlite3"}
    calls = {
        node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    assert not calls & {"forget", "settle"}


# -- S-158-7: a lifecycle move ----------------------------------------------------------------


# proves: S-158-7
def test_s158_7_a_lifecycle_moves_done_names_its_item() -> None:
    from .test_moves import FakeHub, issue

    hub = FakeHub(issue())
    done = moves.run(moves.Request(moves.Verb.HOLD, 7, "amy"), hub, frozenset({"amy"}), lambda _line: None)
    assert done.touched == (ItemRef("o/r", 7),)


# proves: S-158-7
@pytest.mark.parametrize("verb", ["hold", "focus"])
def test_s158_7_the_row_goes_after_the_moves_writes_and_the_move_reads_nothing_after_them(
    tmp_path: Path, host: Host, verb: str
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    folder = seed(root, [ItemRef(REPO, 7)])
    gh = Gh(labels=("project",), folder=folder)
    assert run(root, host, gh, ["project", verb, "7", *BY]) == 0
    writes = gh.writes()
    assert writes and writes == list(range(writes[0], len(gh.calls)))  # nothing read after the first write
    assert all(gh.rows)  # the row held through every call, the writes included
    assert cached(folder, [ItemRef(REPO, 7), CONTROL]) == {CONTROL}  # and is gone once they are done
