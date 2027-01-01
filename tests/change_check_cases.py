"""The change check's cases (S-173-15), run by the last release's published wheel and by this checkout alike:
what GitHub answers, what the gate's state read is asked, and each `gh` command it runs with what it gives

The wheel's record is `tests/fixtures/change_check/0.415.1.json`, written by

    uvx --from shipmill==0.415.1 python tests/change_check_cases.py

so nothing here imports shipmill but `main`, which meets the wheel's names alone"""

import dataclasses
import datetime as dt
import importlib
import json
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

RECORD = Path(__file__).parent / "fixtures" / "change_check" / "0.415.1.json"
REPO = "romamo/demo"
SIGNED = "\n\nWritten by shipmill.\n<!-- shipmill:agent -->"
BOT = "shipmill-demo[bot]"
APP = {"__typename": "Bot", "login": "shipmill-demo"}
AMY = {"__typename": "User", "login": "amy"}
NOW = dt.datetime(2026, 11, 16, 9, 20, tzinfo=dt.UTC)
SINCE = dt.datetime(2026, 11, 16, 9, 5, tzinfo=dt.UTC)
BEFORE, AFTER = "2026-11-16T08:00:00Z", "2026-11-16T09:10:00Z"  # either side of SINCE
WINDOW = """
[land.window]
timezone = "Asia/Nicosia"
open = ["Mon-Thu 10:00-18:00"]
labels = ["rollout:normal", "rollout:high"]
queued_label = "rollout:queued"
spacing_minutes = 30
"""
RELEASE = "jobs:\n  release:\n    uses: shipmill/shipmill/.github/workflows/release.yml@v0\n"
OPERATE = "jobs:\n  operate:\n    uses: shipmill/shipmill/.github/workflows/operate.yml@v0\n"

type Gh = Callable[[list[str], Path], str]


@dataclasses.dataclass(frozen=True)
class Case:
    """ask: the read's method and what it is given; graphql: GitHub's answers in order; runs: each
    watched workflow's newest runs; bot: whether the read has an App's bot"""

    name: str
    ask: str
    given: tuple[Any, ...]
    graphql: tuple[Any, ...] = ()
    runs: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    bot: bool = False
    trusted: bool = False
    window: bool = False


def page(nodes: Sequence[Any], after: str | None = None) -> dict[str, Any]:
    return {"pageInfo": {"hasNextPage": after is not None, "endCursor": after}, "nodes": list(nodes)}


def names(*labels: str) -> dict[str, Any]:
    return {"nodes": [{"name": label} for label in labels]}


def pull(number: int, rollup: str | None = "SUCCESS", labels: Sequence[str] = (), **more: Any) -> dict[str, Any]:
    commit = {"statusCheckRollup": None if rollup is None else {"state": rollup}}
    return {
        "number": number,
        "updatedAt": BEFORE,
        "isDraft": False,
        "isCrossRepository": False,
        "mergeable": "MERGEABLE",
        "headRefOid": f"{number:040x}",
        "headRefName": f"fix/{number}",
        "labels": names(*labels),
        "assignees": {"nodes": []},
        "unlabelled": {"nodes": []},
        "author": AMY,
        "authorAssociation": "MEMBER",
        "body": "",
        "createdAt": BEFORE,
        "lastEditedAt": None,
        "comments": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []},
        "commits": {"nodes": [{"commit": commit}]},
        **more,
    }


def issue(number: int, *labels: str, updated: str = AFTER) -> dict[str, Any]:
    return {"number": number, "updatedAt": updated, "labels": names(*labels)}


def incident(number: int, author: Any = AMY, closing: Sequence[int] = ()) -> dict[str, Any]:
    return {
        "number": number,
        "title": "demo is down",
        "createdAt": BEFORE,
        "author": author,
        "labels": names("incident", "bug"),
        "closedByPullRequestsReferences": {"nodes": [{"number": n} for n in closing]},
    }


def comment(body: str, author: Any, association: str) -> dict[str, Any]:
    return {
        "id": "C1",
        "author": author,
        "authorAssociation": association,
        "body": body,
        "createdAt": BEFORE,
        "updatedAt": BEFORE,
        "lastEditedAt": None,
        "url": f"https://github.com/{REPO}/pull/1#issuecomment-1",
    }


def wait(named: str) -> str:
    """The waits-on pair shipmill posts, signed"""
    return f"Waits on {named}.\n<!-- shipmill:waits-on item={named} -->\nWaits for: the answer there.{SIGNED}"


def answer(
    pulls: Any = (), base: Any = "SUCCESS", landed: Sequence[Any] = (), tag: str | None = "v1.0.0", **others: Any
) -> dict[str, Any]:
    """The change check's first answer; others: the `updated`, `incidents` and `closed` pages"""
    commits = [{"associatedPullRequests": {"nodes": [{"number": n, "mergedAt": at}]}} for n, at in landed]
    target = {
        "oid": "h1",
        "statusCheckRollup": None if base is None else {"state": base},
        "history": {"nodes": commits},
    }
    pages = {"updated": page([]), "pulls": pulls if isinstance(pulls, dict) else page(pulls)}
    pages |= {"incidents": page([]), "closed": page([])}
    head = {
        "defaultBranchRef": {"name": "main", "target": target},
        "latestRelease": None if tag is None else {"tagName": tag},
    }
    return {"data": {"repository": head | pages | others}}


def of(**repository: Any) -> dict[str, Any]:
    return {"data": {"repository": repository}}


def run(number: int, status: str = "completed", conclusion: str | None = "success") -> dict[str, Any]:
    return {
        "id": number,
        "path": ".github/workflows/release.yml@refs/heads/main",
        "status": status,
        "conclusion": conclusion,
        "created_at": BEFORE,
        "html_url": f"https://github.com/{REPO}/actions/runs/{number}",
    }


def held(merged: str) -> dict[str, Any]:
    """The land window's last held merge: one label's merge, none of the other's"""
    node = {"mergedAt": merged, "updatedAt": merged, "baseRefName": "main"}
    return of(defaultBranchRef={"name": "main"}, l0=page([node]), l1=page([]))


def open_node(number: int, blocker: int | None = None) -> dict[str, Any]:
    """An open item as the list read asks for it, blocked by blocker"""
    by = {"number": blocker, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": REPO}}
    return {
        "number": number,
        "title": f"item {number}",
        "updatedAt": BEFORE,
        "author": AMY,
        "authorAssociation": "MEMBER",
        "labels": names("bug"),
        "headRefOid": f"{number:040x}",
        "headRefName": f"fix/{number}",
        "isCrossRepository": False,
        "createdAt": BEFORE,
        "mergeable": "MERGEABLE",
        "commits": {"nodes": []},
        "blockedBy": page([] if blocker is None else [by]),
    }


def listed(more: bool, issues: Sequence[Any], pulls: Sequence[Any] | None = None) -> dict[str, Any]:
    """A page of the list read; more: the issues go on"""
    connections = {"issues": page(issues, "c1" if more else None)}
    return of(**connections, **({} if pulls is None else {"pulls": page(pulls)}))


def check(name: str, *graphql: Any, since: dt.datetime | None = SINCE, **more: Any) -> Case:
    return Case(name, "changes", (since,), graphql, **more)


def headless() -> dict[str, Any]:
    return answer(
        [
            pull(1, comments={"pageInfo": {"hasPreviousPage": False}, "nodes": [comment(wait("o/r#7"), APP, "NONE")]}),
            pull(2, comments={"pageInfo": {"hasPreviousPage": False}, "nodes": [comment(wait("o/r#8"), AMY, "NONE")]}),
            pull(3, comments={"pageInfo": {"hasPreviousPage": False}, "nodes": [comment(wait("#9"), AMY, "MEMBER")]}),
        ]
    )


def cases() -> list[Case]:
    """Each kind of change the check names, each answer it refuses, and the subjects' reads"""
    rollups = ["SUCCESS", "PENDING", "EXPECTED", "FAILURE", "ERROR", None]
    label = {"createdAt": AFTER, "label": {"name": "needs-decision"}}
    long = {"pageInfo": {"hasPreviousPage": True, "startCursor": "s1"}, "nodes": []}
    older = {
        "issueOrPullRequest": {
            "comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": [comment(wait("o/r#7"), APP, "NONE")]}
        }
    }
    runs = {"release.yml": [run(5, conclusion="failure"), run(6, conclusion="cancelled"), run(7, "in_progress", None)]}
    marked = {
        "i3": {"comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": [comment(wait("o/r#7"), APP, "NONE")]}},
        "i4": {"comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": [comment(wait("o/r#8"), AMY, "MEMBER")]}},
        "i5": {"comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": [comment(wait("o/r#9"), APP, "NONE")]}},
        "i6": None,
    }
    hundred = {f"i{n}": {"updatedAt": BEFORE} for n in range(1, 101)}
    open_item = {"updatedAt": AFTER, "closed": False, "closedAt": BEFORE}
    waited = [{"o/r": 7}, {"other/lib": 12}, {"o/r": 9}]
    return [
        check("no cursor", answer([pull(1)], updated=page([issue(2)]), closed=page([issue(9)])), since=None),
        check("nothing changed", answer([pull(1)])),
        check("no release yet", answer(tag=None)),
        check("updated items", answer([pull(1, updatedAt=AFTER)], updated=page([issue(4), issue(2)]))),
        check("an updated question", answer(updated=page([issue(4, "needs-decision")]))),
        check("closed issues", answer(closed=page([{"number": 9}, {"number": 8}]))),
        *(check(f"a head's checks {r}", answer([pull(1, r)])) for r in rollups),
        *(check(f"the default head's checks {r}", answer(base=r)) for r in rollups),
        *(check(f"a pull request {m}", answer([pull(1, None, mergeable=m)])) for m in ("CONFLICTING", "UNKNOWN")),
        check("a draft that conflicts", answer([pull(1, "ODD", isDraft=True, mergeable="CONFLICTING")])),
        check("a fork's pull request", answer([pull(1, "ODD", isCrossRepository=True)])),
        check("a person's", answer([pull(1, labels=["Human"], assignees={"nodes": [{"login": "amy"}]})])),
        check("a person's, unassigned", answer([pull(1, labels=["role:legal"])])),
        check("a question", answer([pull(1, "FAILURE", ["needs-decision"], mergeable="CONFLICTING")])),
        check("a question answered", answer([pull(1, unlabelled={"nodes": [{**label, "label": None}, label]})])),
        check("no author", answer([pull(1, author=None)])),
        check("an App's", answer([pull(1, author=APP)])),
        check("landed", answer(landed=[(3, BEFORE), (4, AFTER), (5, None)])),
        check("incidents", answer(incidents=page([incident(7, None, [3]), incident(6)]))),
        check("a failed run", answer(), runs=runs),
        check("a green run", answer(), runs={"release.yml": [run(5)], "operate.yml": []}),
        check(
            "a second page", answer(page([pull(3)], "c1")), of(pulls=page([pull(2)], "c2")), of(pulls=page([pull(1)]))
        ),
        check(
            "two connections with more",
            answer(page([pull(3)], "c1"), updated=page([issue(4)], "u1")),
            of(pulls=page([pull(2)]), updated=page([issue(5)])),
        ),
        check("a cursor that stands", answer(page([pull(3)], "c1")), of(pulls=page([pull(2)], "c1"))),
        check("waits, an interactive gate", headless()),
        check("waits, its App", headless(), bot=True),
        check("waits, headless", headless(), bot=True, trusted=True),
        check("a long thread", answer([pull(1, comments=long)]), of(**older), bot=True),
        check("no repository", {"data": {"repository": None}}),
        check("no connection", answer(updated=None)),
        check("an odd conflict state", answer([pull(1, mergeable="ODD")])),
        check("an odd rollup", answer([pull(1, "ODD")])),
        check("an odd author", answer([pull(1, author={"login": "a b"})])),
        check("an odd assignee", answer([pull(1, assignees={"nodes": [{"login": "a b"}]})])),
        check("an odd branch", answer([pull(1, headRefName="")])),
        check("the default head unread", of(**{**answer()["data"]["repository"], "defaultBranchRef": {"target": {}}})),
        check("runs unread", answer(), runs={"release.yml": None}),
        check("the window, no queue", answer([pull(1)]), window=True),
        check("the window, a queued draft", answer([pull(1, None, ["rollout:queued"], isDraft=True)]), window=True),
        check(
            "the window, the spacing passed",
            answer([pull(1, None, ["rollout:queued"])]),
            held("2026-11-16T08:45:00Z"),
            window=True,
        ),
        check(
            "the window, the spacing stands",
            answer([pull(1, None, ["rollout:queued"])]),
            held("2026-11-16T09:00:00Z"),
            window=True,
        ),
        Case("no subject", "issues", ([],)),
        Case("subjects past a page", "issues", (list(range(1, 102)),), (of(**hundred), of(i101=None))),
        Case("a subject unread", "issues", ([3],), (of(i3={"title": "x"}),)),
        Case("markers without an App", "waited", ([3],)),
        Case(
            "markers",
            "waited",
            ([3, 4, 5, 6],),
            (of(**marked), {"data": {"w0": open_item, "w1": None}}),
            bot=True,
        ),
        Case("no marker", "waited", ([6],), (of(i6=None),), bot=True),
        Case(
            "a long thread's marker",
            "waited",
            ([3],),
            (of(i3={"comments": long}), of(**older), {"data": {"w0": open_item}}),
            bot=True,
        ),
        Case(
            "the open items",
            "listing",
            (),
            (listed(True, [open_node(4, 2)], [open_node(3)]), listed(False, [open_node(5)])),
        ),
        Case("the open items unread", "listing", (), ({"data": {"repository": None}},)),
        Case("no waited item", "waited_items", ([],)),
        Case(
            "waited items",
            "waited_items",
            (waited,),
            ({"data": {"w0": open_item, "w1": None, "w2": {"updatedAt": AFTER, "closed": True, "closedAt": AFTER}}},),
        ),
        Case(
            "a closed one with no time",
            "waited_items",
            (waited[:1],),
            ({"data": {"w0": {"updatedAt": AFTER, "closed": True, "closedAt": None}}},),
        ),
        Case("waited items unread", "waited_items", (waited[:1],), ({"data": None},)),
    ]


def plain(value: Any) -> Any:
    """What a read gave, as JSON: a dataclass by its fields, a mapping by its keys' text"""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if value is None or isinstance(value, (bool, int)):
        return value
    return value.isoformat() if isinstance(value, dt.datetime) else str(value)


def checkout(root: Path, case: Case) -> Path:
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    config = 'mode = "off"\n' + (WINDOW if case.window else "")
    (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    for name in case.runs:
        text = RELEASE if name == "release.yml" else OPERATE
        (workflows / name).write_text(text, encoding="utf-8")
    return root


def ran(
    case: Case, root: Path, source: Callable[[Path, Gh], Any], item: Callable[[str, int], Any], refusal: type[Exception]
) -> dict[str, Any]:
    """The case's `gh` commands in their order, and what the read gave or the text it was refused with;
    source: the state read over a checkout and a gh runner; item: an item by its repo and number;
    refusal: shipmill's own error"""
    left, commands = list(case.graphql), []

    def gh(cmd: list[str], cwd: Path) -> str:
        assert cwd == root
        commands.append(cmd)
        if cmd[2] == "graphql":
            return json.dumps(left.pop(0))
        name = cmd[2].split("/workflows/")[1].split("/")[0]
        return json.dumps({"workflow_runs": case.runs[name]})

    given = case.given
    if case.ask == "waited_items":
        given = ([item(repo, number) for named in case.given[0] for repo, number in named.items()],)
    read = getattr(source(checkout(root, case), gh), case.ask)
    try:
        found = {"gave": plain(read(*given))}
    except refusal as refused:
        found = {"refused": str(refused)}
    assert not left, f"{case.name}: {len(left)} answers were never asked for"
    return {"case": case.name, "commands": commands, **found}


def main() -> None:
    gate = importlib.import_module("shipmill.gate")
    model = importlib.import_module("shipmill.model")
    errors = importlib.import_module("shipmill.errors")
    if "site-packages" not in Path(str(gate.__file__)).parts or metadata.version("shipmill") != RECORD.stem:
        sys.exit(f"{gate.__file__} is not the published {RECORD.stem} wheel")

    def source(case: Case) -> Callable[[Path, Gh], Any]:
        read = gate.StateRead(case.trusted, BOT if case.bot else None)
        return lambda root, gh: gate.WatchState(REPO, root, read, root / "state", NOW, gh=gh)

    found = []
    for case in cases():
        with tempfile.TemporaryDirectory() as folder:
            found.append(ran(case, Path(folder), source(case), model.ItemRef, errors.ReleaseError))
    RECORD.parent.mkdir(exist_ok=True)
    RECORD.write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    sys.stdout.write(f"{len(found)} cases\n")


if __name__ == "__main__":
    main()
