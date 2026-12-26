"""The cases the pre-check and the tick's read token are held to when they leave the old gate (spec 173, slice
12; S-173-16): state files, GitHub's answers, and what the published 0.415.1 read and decided on them, kept in
`fixtures/precheck/0.415.1.json`. The golden files count no read, so the count stands here

Record again with the published wheel alone, never this checkout:

    uvx --from shipmill==0.415.1 python tests/precheck_cases.py
"""

import base64
import dataclasses
import datetime as dt
import hashlib
import importlib
import json
import sys
import tempfile
from collections.abc import Callable, Mapping
from importlib import metadata
from pathlib import Path
from typing import Any

RECORD = Path(__file__).parent / "fixtures" / "precheck" / "0.415.1.json"
REPO = "romamo/demo"
NOW = dt.datetime(2026, 10, 27, 12, tzinfo=dt.UTC)
WORKFLOWS = ("release.yml", "operate.yml")
ISSUES, HEAD, LATEST = "/issues?", "/git/ref/heads/", "/releases/latest"
WORKFLOW, RUNS = "/actions/workflows/", "/actions/runs?"

type Answered = tuple[int, str | None, str]
type Transport = Callable[[str, str | None], Answered]


def iso(minutes: float) -> str:
    return (NOW + dt.timedelta(minutes=minutes)).isoformat()


def run(number: int, status: str = "completed", conclusion: str | None = "success") -> dict[str, Any]:
    return {"id": number, "status": status, "conclusion": conclusion, "name": "x"}


BODIES: Mapping[str, Any] = {
    ISSUES: [{"number": 1, "updated_at": "2026-10-27T11:00:00Z", "title": "t"}],
    HEAD: {"ref": "refs/heads/main", "object": {"sha": "h1"}},
    LATEST: {"tag_name": "v1.0.0"},
    WORKFLOW: {"total_count": 9, "workflow_runs": [run(10)]},
    RUNS: {"total_count": 1, "workflow_runs": [run(11)]},
}


def of(path: str) -> str:
    return next(part for part in BODIES if part in path)


def github(changed: Mapping[str, Any], salt: str = "") -> Transport:
    """GitHub's answers: an ETag over each body, 304 when the read names it. changed: a read's other body, or its
    status and text; salt: a new ETag over the same body"""

    def answer(path: str, etag: str | None) -> Answered:
        body = changed.get(of(path), BODIES[of(path)])
        if isinstance(body, tuple):
            return body[0], None, body[1]
        text = json.dumps(body)
        tag = f'W/"{hashlib.sha256(text.encode()).hexdigest()[:12]}{salt}"'
        return (304, tag, "") if etag == tag else (200, tag, text)

    return answer


SWEPT: Mapping[str, Any] = {"at": iso(-30), "rows": [], "tag": None}
CURSOR: Mapping[str, Any] = {"at": iso(-20), "signature": "sig", "base_red": False}


@dataclasses.dataclass(frozen=True)
class Case:
    """changed: GitHub's answers that differ from the ones kept; files: the state files beside precheck.json, None
    for one that is gone; kept: precheck.json's keys that differ; forced: the flags given"""

    name: str
    changed: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    files: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    kept: Mapping[str, Any] | None = dataclasses.field(default_factory=dict)
    salt: str = ""
    queued: bool = False
    forced: tuple[str, ...] = ()
    working: bool = False


def hand(minutes: float, **more: Any) -> dict[str, Any]:
    return {"session": "s0", "at": iso(minutes), **more}


def cases() -> list[Case]:
    odd: list[tuple[str, Any]] = [
        ("a list for an object", []),
        ("an object for a list", {}),
        ("no JSON", (200, "<html>")),
        ("an empty body", (200, "")),
        ("a server error", (500, "{}")),
        ("not found", (404, "{}")),
        ("no answer", (0, "gh: not logged in")),
        ("a 304 with no ETag", (304, "")),
    ]
    moves: list[tuple[str, str, Any]] = [
        ("a newer issue", ISSUES, [{"number": 2, "updated_at": "2026-10-27T11:59:00Z"}]),
        ("no issue left", ISSUES, []),
        ("an issue numbered by text", ISSUES, [{"number": "2", "updated_at": "2026-10-27T11:59:00Z"}]),
        ("an issue with no time", ISSUES, [{"number": 2, "updated_at": None}]),
        ("a moved head", HEAD, {"object": {"sha": "h2"}}),
        ("a new release", LATEST, {"tag_name": "v1.0.1"}),
        ("a run started", WORKFLOW, {"workflow_runs": [run(12, "in_progress", None), run(10)]}),
        ("a run of the repo's", RUNS, {"total_count": 2, "workflow_runs": [run(12), run(11)]}),
        ("runs that are no list", RUNS, {"total_count": 2, "workflow_runs": {}}),
    ]
    return [
        Case("nothing moved"),
        Case("a new ETag over the same content", salt="x"),
        *(Case(name, {part: body}) for name, part, body in moves),
        *(Case(f"{name}: {part}", {part: body}) for name, body in odd for part in BODIES),
        Case("two moves", {HEAD: {"object": {"sha": "h2"}}, LATEST: {"tag_name": "v1.0.1"}}),
        Case("no precheck.json", kept=None),
        Case("no change check yet", kept={"checked": None}),
        Case("no read kept", kept={"reads": []}),
        Case("a 304 with no read kept", {HEAD: (304, "")}, kept={"reads": []}),
        Case("another default branch kept", kept={"default": "trunk"}),
        Case("no default branch kept", kept={"default": None}),
        Case("a wait outside, 59 minutes", kept={"outside": True, "checked": iso(-59)}),
        Case("a wait outside, 60 minutes", kept={"outside": True, "checked": iso(-60)}),
        Case("a file from before the wait outside", kept={"outside": "absent", "checked": iso(-60)}),
        Case("a file from before spec 138", kept={"tried": iso(-5), "pending": None, "writer": None}),
        Case("no cursor", files={"cursor.json": None}),
        Case("a claim lapsed", files={"cursor.json": {**CURSOR, "claims_until": iso(-1)}}),
        Case("a claim that stands", files={"cursor.json": {**CURSOR, "claims_until": iso(1)}}),
        Case("a hand past its retry", files={"handed.json": {"INCIDENT 1": hand(-25 * 60)}}),
        Case("an idle hand due", files={"handed.json": {"PRS_OPEN #5": hand(-60 * 24 * 40, idle=True)}}),
        Case("a sweep due", files={"sweep.json": {**SWEPT, "at": iso(-7 * 60)}}),
        Case("no sweep yet", files={"sweep.json": None}),
        Case("queued for an open window", queued=True),
        Case("a session working", {HEAD: {"object": {"sha": "h2"}}}, working=True),
        Case("--walk", forced=("--walk",)),
        Case("--sweep while a session works", forced=("--sweep",), working=True),
        Case("a move, a sweep due and --walk", {HEAD: {"object": {"sha": "h2"}}}, {"sweep.json": None}, None, "",
             forced=("--walk",)),
    ]  # fmt: skip


def plain(value: Any) -> Any:
    """The answer as JSON reads it: a dataclass by its fields, a time by its ISO form"""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value.isoformat() if isinstance(value, dt.datetime) else value


@dataclasses.dataclass(frozen=True)
class Asked:
    """One tick's pre-check, as the old gate and the new one are both called"""

    transport: Transport
    state: Path
    working: bool
    queued: bool
    forced: tuple[str, ...]


KEPT = ("reads", "checked", "hold", "flight", "default", "outside")


def ran(case: Case, state: Path, tick: Callable[[Asked], Mapping[str, Any]]) -> dict[str, Any]:
    """The reads of a tick on the case's state, sorted since they run at once, with the ETag each sent, and what the
    tick decided. The state is what the same tick kept when GitHub answered as BODIES says"""
    state.mkdir(parents=True, exist_ok=True)
    files = {"cursor.json": CURSOR, "sweep.json": SWEPT, "handed.json": {}, **case.files}
    for name, data in files.items():
        if data is not None:
            (state / name).write_text(json.dumps(data), encoding="utf-8")
    if case.kept is not None:
        first = tick(Asked(github({}), state, False, False, ()))
        kept = {"reads": first["reads"], "checked": iso(-20), "hold": [], "flight": None, "default": "main"}
        kept = {**kept, "outside": False, **case.kept}
        kept = {k: v for k, v in kept.items() if v != "absent"}
        (state / "precheck.json").write_text(json.dumps(kept), encoding="utf-8")
    asked: list[list[str | None]] = []
    answer = github(case.changed, case.salt)

    def transport(path: str, etag: str | None) -> Answered:
        asked.append([path, etag])
        return answer(path, etag)

    found = tick(Asked(transport, state, case.working, case.queued, case.forced))
    return {"case": case.name, "asked": sorted(asked, key=str), **plain(found)}


# -- the tick's read token


HOME = "romamo/product"
CONFIG = f'[agents]\nprompt = "/t"\napp_id = 123456\n\n[product]\nrepos = ["{REPO}", "romamo/web"]\n'
READS = ("actions", "checks", "contents", "discussions", "issues", "pull_requests", "statuses", "metadata")


@dataclasses.dataclass(frozen=True)
class TokenCase:
    """cached: the repos and minutes left of the token kept, None for none; home: a component's home; repos: a
    home's own; config: the home's config on GitHub; again: GitHub refused the token, so it is minted anew"""

    name: str
    cached: tuple[tuple[str, ...], int] | None = None
    home: str | None = None
    repos: tuple[str, ...] = ()
    config: str | None = CONFIG
    again: bool = False
    margin: int = 30
    write: bool = True
    app: int = 123456


def token_cases() -> list[TokenCase]:
    all_three = (REPO, HOME, "romamo/web")
    return [
        TokenCase("none kept"),
        TokenCase("a kept one with 30 minutes", ((REPO,), 30)),
        TokenCase("a kept one with 29 minutes", ((REPO,), 29)),
        TokenCase("a kept one with 29 minutes, a person's command", ((REPO,), 29), margin=10),
        TokenCase("a kept one with 9 minutes, a person's command", ((REPO,), 9), margin=10),
        TokenCase("a kept one GitHub refused", ((REPO,), 50), again=True),
        TokenCase("a kept one of another App", ((REPO,), 50), app=1),
        TokenCase("a kept one of other repos", ((REPO, "romamo/x"), 50)),
        TokenCase("a home", repos=("romamo/web",)),
        TokenCase("a component", home=HOME),
        TokenCase("a component, a kept one over all", (all_three, 50), HOME),
        TokenCase("a component, a kept one over two", ((REPO, HOME), 50), HOME),
        TokenCase("a component its home doesn't list", home=HOME, config=CONFIG.replace(REPO, "romamo/api")),
        TokenCase("a component whose home has no config", home=HOME, config=None),
        TokenCase("a dry run", write=False),
        TokenCase("a home of another owner", home="other/home"),
    ]


class Api:
    """GitHub's App: one installation over every repo, tokens token-1, token-2 and so on, and the home's config"""

    def __init__(self, case: TokenCase, answer: Callable[[int, str], Any]) -> None:
        self._case, self._answer, self.asked = case, answer, list[Any]()

    def get(self, path: str, token: str | None) -> Any:
        self.asked.append(["GET", path, None if token is None or not token.startswith("token-") else token])
        if path == "/app":
            return self._answer(200, json.dumps({"slug": "demo", "id": 123456}))
        if path.endswith("/installation"):
            granted = dict.fromkeys(READS, "write") | {"metadata": "read", "actions": "read"}
            return self._answer(200, json.dumps({"id": 55, "permissions": granted}))
        if self._case.config is None:
            return self._answer(404, '{"message": "Not Found"}')
        text = base64.b64encode(self._case.config.encode()).decode()
        return self._answer(200, json.dumps({"type": "file", "encoding": "base64", "content": text}))

    def post(self, path: str, token: str, body: Mapping[str, Any]) -> Any:
        self.asked.append(["POST", path, dict(body)])
        minted = {
            "token": f"token-{sum(1 for a in self.asked if a[0] == 'POST')}",
            "expires_at": iso(60).replace("+00:00", "Z"),
            "repositories": [{"full_name": f"romamo/{name}"} for name in body["repositories"]],
            "repository_selection": "selected",
            "permissions": body["permissions"],
        }
        return self._answer(201, json.dumps(minted))


class Signs:
    def sign(self, key: Path, data: bytes) -> bytes:
        return b"signature"


def minted(case: TokenCase, root: Path, token_module: Any, app: Any, agents: Any, refusal: type[Exception]) -> Any:
    """Each request of a case, in order, and the token it gave and kept"""
    key = root / "app.pem"
    key.write_text("not a real key\n", encoding="utf-8")
    key.chmod(0o600)
    state = root / "state"
    state.mkdir()
    if case.cached is not None:
        repos, left = case.cached
        app.save_product_token(
            state / app.TICK_CACHE, app.ProductToken("kept", NOW + dt.timedelta(minutes=left), repos, case.app)
        )
    product = agents.ProductConfig(home=case.home, repos=case.repos) if case.home or case.repos else None
    api = Api(case, app.Answer)
    given = (state, REPO, product, 123456, key, NOW, Signs(), api, case.write)
    margin = dt.timedelta(minutes=case.margin)
    try:
        found = token_module.tick_token(*given, reuse=not case.again, margin=margin)
        gave: Any = [found.value, list(found.repos)]
    except refusal as refused:
        gave = str(refused)
    cache = app.load_product_token(state / app.TICK_CACHE)
    return {"case": case.name, "asked": api.asked, "gave": gave, "kept": None if cache is None else cache.value}


def main() -> None:
    gate, agents, errors, app, tick_read = (
        importlib.import_module(f"shipmill.{name}") for name in ("gate", "agents", "errors", "app", "tick_read")
    )
    if "site-packages" not in Path(str(gate.__file__)).parts or metadata.version("shipmill") != RECORD.stem:
        sys.exit(f"{gate.__file__} is not the published {RECORD.stem} wheel")

    def tick(asked: Asked) -> dict[str, Any]:
        prechecker = gate.Prechecker(asked.transport, lambda: WORKFLOWS, lambda: "main", lambda now: asked.queued)
        sessions = [gate.Session("s1", f"shipmill gate {REPO}", "busy", "working")] if asked.working else []
        config = agents.AgentsConfig(prompt="/t", prs=False, retry_hours=24)
        found = gate.prechecked(
            prechecker, REPO, asked.state, lambda: config, sessions, lambda pid: None, NOW, asked.forced
        )
        return answered(found)

    kept = []
    for case in cases():
        with tempfile.TemporaryDirectory() as folder:
            kept.append(ran(case, Path(folder) / "state", tick))
    tokens = []
    for token in token_cases():
        with tempfile.TemporaryDirectory() as folder:
            tokens.append(minted(token, Path(folder), tick_read, app, agents, errors.ReleaseError))
    RECORD.parent.mkdir(exist_ok=True)
    lines = [",\n".join(json.dumps(found) for found in part) for part in (kept, tokens)]  # a case a line
    RECORD.write_text(f'{{"ticks": [\n{lines[0]}\n], "tokens": [\n{lines[1]}\n]}}\n', encoding="utf-8")
    sys.stdout.write(f"{len(kept)} ticks, {len(tokens)} tokens\n")


def answered(found: Any) -> dict[str, Any]:
    """What a tick decides of its pre-check"""
    return {
        "runs": found.runs,
        "wanted": found.wanted,
        "moved": list(found.run.moved),
        "requests": found.run.requests,
        "not_modified": found.run.not_modified,
        "why": list(found.run.why),
        "head": found.head,
        "reads": [r.record() for r in found.reads],
        "kept_reads": [r.record() for r in found.kept.reads],
        "default": found.kept.default,
        "checked": found.kept.checked,
        "outside": found.kept.outside,
    }


if __name__ == "__main__":
    main()
