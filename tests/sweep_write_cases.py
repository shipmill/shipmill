"""S-173-18: the cases of a sweep's two writes, each run on a hub that records every call and reaches no
GitHub. `tests/fixtures/sweep_writes/release.json` is what release 0.415.1 did on them, recorded from its
published wheel, whose modules `Parts` then named:

    uvx --from shipmill==0.415.1 python tests/sweep_write_cases.py > tests/fixtures/sweep_writes/release.json
"""

import datetime as dt
import json
import sys
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

POLICY = """\
name = "demo"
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

[lanes.dev]
quiet_minutes = 30

[lanes.rc]
schedule = ["daily 07:00 UTC"]
github_release = true

[lanes.stable]
promote_from = "rc"
schedule = ["Mon 07:00 UTC"]
github_release = true
dispatch = ["publish.yml"]

[lanes.hotfix]
github_release = true

[[version_lines]]
file = "README.md"
pattern = 'demo \\S+$'
replace = "demo {version}"
"""
PENDING = '[changelog]\nstyle = "keep-a-changelog"\n'
DECIDED = '[changelog]\nfragments = ""\n'
RETIRING = '[agents]\nprs = true\ntriage = "x"\n\n[autonomy]\nland = "act"\n\n[roadmap]\nwip = 3\n'
GATE = POLICY + '\n[agents]\nprompt = "/t"\napp_id = 7\n'
NEEDING = GATE + '\n[environments.production]\nlane = "stable"\nworkflow = "deploy.yml"\n'
HOME = NEEDING + '\n[product]\nrepos = ["acme/alpha"]\n'
HERE = "acme/demo"
OWN = "\n<!-- shipmill:agent -->"


@dataclass(frozen=True)
class Parts:
    """The names of one release that the cases call"""

    propose: Callable[..., Any]
    notice: Callable[..., Any]
    issue: Callable[..., Any]
    labels: Callable[..., Any]
    filed: Callable[..., Any]
    listed: Callable[..., Any]
    app: Callable[..., Any]
    installation: Callable[..., Any]
    level: Callable[[str], Any]
    access: Callable[[str], Any]
    permission_mark: Callable[..., Any]
    refusal: type[Exception]


@dataclass
class Hub:
    """The issues of one repo: it answers from `issues`, and keeps each write in `calls`"""

    issues: list[Any] = field(default_factory=list)
    refuses: type[Exception] | None = None
    calls: list[list[object]] = field(default_factory=list)

    def _wrote(self, *call: object) -> None:
        if self.refuses is not None:
            raise self.refuses("Resource not accessible by integration (HTTP 403)")
        self.calls.append(list(call))

    def labelled_issues(self, label: str) -> list[Any]:
        self.calls.append(["read", label])
        return self.issues

    def create_issue(self, title: str, body: str, labels: Sequence[str] = (), assignees: Sequence[str] = ()) -> int:
        self._wrote("create", title, body, list(labels), list(assignees))
        return 100 + len(self.calls)

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None:
        self._wrote("update", number, title, body, list(labels))

    def close_issue(self, number: int, comment: str) -> None:
        self._wrote("close", number, comment)

    def remove_label(self, number: int, label: str) -> None:
        self._wrote("unlabel", number, label)


@dataclass
class Reads:
    """The App's installation, whose repos have these configs and issues"""

    app: Any
    installation: Any
    listed: tuple[Any, ...]
    configs: Mapping[str, str]
    filed: Mapping[str, tuple[Any, ...]]

    def repos(self) -> tuple[Any, ...]:
        return self.listed

    def issues(self, repo: str) -> tuple[Any, ...]:
        return self.filed.get(repo, ())

    def config(self, repo: str) -> str | None:
        return self.configs.get(repo)


def pair(upgrade: str, version: str) -> str:
    return f"Upgrade {upgrade} from {version}.\n<!-- shipmill:upgrade id={upgrade} version={version} -->\n{OWN}"


def _upgrades(parts: Parts) -> dict[str, object]:
    closed = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)

    def run(config: str, *given: tuple[Any, ...], level: str = "propose", refuses: bool = False) -> object:
        issues = [parts.issue(n, title, body, at, parts.labels(names)) for n, title, body, at, names in given]
        hub = Hub(issues, parts.refusal if refuses else None)
        try:
            done = parts.propose(tomllib.loads(config), parts.level(level), hub, "FIX")
        except parts.refusal as error:
            return {"calls": hub.calls, "error": str(error)}
        return {"calls": hub.calls, "done": [one.record() for one in done]}

    ours = "changelog-fragments"
    first = run(PENDING)
    assert isinstance(first, dict)
    _, title, body, *_ = first["calls"][1]
    later = ("shipmill-upgrade", "shipmill-upgrade-later")
    return {
        "opens one": first,
        "leaves an equal one": run(PENDING, (4, title, body + OWN, None, ())),
        "updates a stale one": run(PENDING, (4, "old", pair(ours, "0.37.0"), None, ())),
        "asks again at a newer version": run(PENDING, (4, title, pair(ours, "0.36.0"), None, later)),
        "keeps not now at the same version": run(PENDING, (4, title, pair(ours, "0.37.0"), None, later)),
        "leaves a newer shipmill's": run(PENDING, (4, title, pair(ours, "9.0.0"), None, ())),
        "leaves an unknown id's": run(DECIDED, (4, title, pair("not-known", "9.0.0"), None, ())),
        "keeps a decline": run(PENDING, (4, title, pair(ours, "0.37.0"), closed, ())),
        "is held back by an unread one": run(PENDING, (4, title, "shipmill-upgrade: x" + OWN, None, ())),
        "closes a decided one": run(DECIDED, (4, title, pair(ours, "0.37.0"), None, ())),
        "closes a withdrawn one": run(DECIDED, (5, title, pair("plugin-update", "0.50.0"), None, ())),
        "closes under observe": run(DECIDED, (4, title, pair(ours, "0.37.0"), None, ()), level="observe"),
        "opens none under observe": run(PENDING, level="observe"),
        "opens one per retired key": run(RETIRING),
        "closes one whose key is gone": run(DECIDED, (6, title, pair("drop-roadmap", "0.113.0"), None, ())),
        "names a refused write": run(PENDING, refuses=True),
    }


def _permissions(parts: Parts) -> dict[str, object]:
    asks = parts.permission_mark("deployments", "read")

    def run(
        configs: Mapping[str, str],
        filed: Mapping[str, tuple[Any, ...]] | None = None,
        granted: bool = False,
        dry_run: bool = False,
        organization: bool = False,
        archived: Sequence[str] = (),
        refuses: bool = False,
    ) -> object:
        reads = Reads(
            parts.app("demo-agent", "acme", organization),
            parts.installation(
                "demo-agent", 77, {"deployments": parts.access("read")} if granted else {}, "https://github.com/i/77"
            ),
            tuple(parts.listed(name, name in archived) for name in configs),
            configs,
            filed or {},
        )
        hub = Hub(refuses=parts.refusal if refuses else None)
        try:
            done = parts.notice(reads, lambda: hub, HERE, 7, ("amy", "bob"), dry_run)
        except parts.refusal as error:
            return {"calls": hub.calls, "error": str(error)}
        return {"calls": hub.calls, "line": done.line(), "record": done.record()}

    one = {HERE: NEEDING}

    def issue(repo: str, mark: Any = asks, open_: bool = True) -> dict[str, tuple[Any, ...]]:
        return {repo: (parts.filed(repo, 9, mark, open_),)}

    return {
        "files one": run(one),
        "files one for an organization's App": run(one, organization=True),
        "names each repo that needs it": run({HERE: NEEDING, "acme/zeta": NEEDING}),
        "files one from the product's home": run({HERE: HOME, "acme/alpha": NEEDING}),
        "leaves it to the home": run({HERE: NEEDING, "acme/zeta": HOME}),
        "leaves it to the first by name": run({HERE: NEEDING, "acme/alpha": NEEDING}),
        "passes over an archived repo": run({HERE: NEEDING, "acme/alpha": NEEDING}, archived=("acme/alpha",)),
        "files none that no repo needs": run({HERE: GATE}),
        "files none beside an open one": run(one, issue(HERE)),
        "files none beside a closed one": run(one, issue(HERE, open_=False)),
        "files none beside an unread one": run(one, issue(HERE, None)),
        "files none beside another repo's": run({HERE: NEEDING, "acme/zeta": GATE}, issue("acme/zeta")),
        "closes a granted one": run(one, issue(HERE), granted=True),
        "leaves an unread one on a grant": run(one, issue(HERE, None), granted=True),
        "writes nothing on a dry run": run(one, dry_run=True),
        "closes nothing on a dry run": run(one, issue(HERE), granted=True, dry_run=True),
        "gives up on a refused write": run(one, refuses=True),
    }


def record(parts: Parts) -> dict[str, dict[str, object]]:
    found = {"upgrades": _upgrades(parts), "permissions": _permissions(parts)}
    again: dict[str, dict[str, object]] = json.loads(json.dumps(found))
    return again


def released() -> Parts:
    """The names as release 0.415.1 has them"""
    from importlib import import_module as load

    upgrades, notice, app = load("shipmill.upgrades"), load("shipmill.permission_notice"), load("shipmill.app")
    return Parts(
        upgrades.propose,
        notice.notice,
        load("shipmill.github").Issue,
        load("shipmill.model").Labels.of,
        notice.Filed,
        notice.Listed,
        app.AppRecord,
        app.Installation,
        load("shipmill.autonomy").Autonomy,
        app.Access,
        load("shipmill.config_marks").PermissionMark,
        load("shipmill.errors").ReleaseError,
    )


if __name__ == "__main__":
    json.dump(record(released()), sys.stdout, indent=1, sort_keys=True, ensure_ascii=False)
    print()
