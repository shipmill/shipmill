"""Spec 156: `shipmill pr open`, an agent's pull request opened as an operation of spec 143's
shape. The operation runs against a Hub that answers the reads and records the write; the CLI
runs through `shipmill gh`'s composed route with gh stood in for, so no test reaches the network"""

import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from shipmill import cli_command, operations, pr_open
from shipmill.agent_marker import BODY_LIMIT, MARKER, PAIR, VISIBLE
from shipmill.cli import main
from shipmill.domain.items.pull_plan import plan_problems
from shipmill.errors import ReleaseError
from shipmill.gitrepo import Git
from shipmill.leaks import PRIVATE_FILE
from shipmill.operations import Code, Refused
from shipmill.pr_open import DefaultBranch, Leak, OpenRequest, PlanKind
from shipmill.store.merge_base import direction_ids

from .conftest import Repo, guarded_home
from .test_app import REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, checkout, default_branch
from .test_app_gh_merge import connected
from .test_app_token import FAKE_GH, MintApi, executable
from .test_credit import CreditReader, FakeCredit
from .test_decider_token import ACCESS, APP_TOKEN, ASSISTED, FakeWeb, UserApi, filed, store
from .test_pr_gate import DIRECTION

SESSION = "18b73906-e537-48d3-a24c-06bd0c9f8302"
GATE_SESSION = "0f0e0d0c-0b0a-4908-8706-050403020100"
BODY = "Adds the thing.\n\nFixes #9\n"
URL = f"https://github.com/{REPO}/pull/77"
PRODUCT = {"docs/product.md": DIRECTION}
PLAN = {"serves": "G-1", "files": ("src/a.py",), "order": "o", "proof": "p"}
HOST_CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'
UNCHOSEN = '[agents]\nprompt = "/t"\n'


@dataclass
class Hub:
    """pr open's reads and its write: the default branch main (None: it can't be resolved) and
    its files, the current branch, whether app_id is set, the leaks the check finds, and each
    pull request opened"""

    branch: str | None = "main"
    files: dict[str, str] = field(default_factory=lambda: dict(PRODUCT))
    current: str = "feat/x"
    app_set: bool = True
    found: list[Leak] = field(default_factory=list)
    vetted: list[list[tuple[str, str]]] = field(default_factory=list)
    writes: list[dict[str, object]] = field(default_factory=list)

    def default_branch(self) -> DefaultBranch:
        if self.branch is None:
            raise ReleaseError("shipmill pr open is refused: origin/HEAD is not set, and origin can't be read")
        return DefaultBranch(self.branch, self.files.get)

    def current_branch(self) -> str:
        return self.current

    def app(self) -> bool:
        return self.app_set

    def leaks(self, texts: Sequence[tuple[str, str]]) -> list[Leak]:
        self.vetted.append(list(texts))
        return self.found

    def open_pull(
        self, title: str, body: str, head: str, base: str, labels: Sequence[str], draft: bool, as_host: bool
    ) -> str:
        self.writes.append(
            {"title": title, "body": body, "head": head, "base": base, "labels": list(labels), "draft": draft}
        )
        return URL


def request(**given: object) -> OpenRequest:
    fields: dict[str, object] = {"title": "Add the thing", "body": BODY, "session": SESSION, **PLAN}
    fields.update(given)
    return OpenRequest(**fields)  # type: ignore[arg-type]


def opened(hub: Hub, req: OpenRequest, environ: Mapping[str, str] | None = None) -> operations.Done:
    return pr_open.run(req, hub, environ or {}, lambda _line: None)


def refused(hub: Hub, req: OpenRequest, environ: Mapping[str, str] | None = None) -> list[operations.Refusal]:
    with pytest.raises(Refused) as raised:
        opened(hub, req, environ)
    assert hub.writes == []  # each refusal comes before any write
    return list(raised.value.refusals)


def codes(refusals: Sequence[operations.Refusal]) -> list[Code]:
    return [r.code for r in refusals]


def ids() -> frozenset[str]:
    found: frozenset[str] = direction_ids(PRODUCT.get)
    return found


# -- S-156-1: the body, its plan, its origin lines, and the result ---------------------------------


def test_s156_1_the_body_is_the_text_then_the_plan_then_the_origin_lines() -> None:
    hub = Hub()
    done = opened(hub, request())
    [write] = hub.writes
    body = str(write["body"])
    assert body == (
        "Adds the thing.\n\nFixes #9\n\n## Plan\n\n- Serves: G-1\n- Files: `src/a.py`\n- Order: o\n- Proof: p\n\n"
        f"Shipmill-Session: {SESSION}\nShipmill-Origin: steered"
    )
    assert plan_problems(body, ids()) == []
    assert (write["head"], write["base"], write["title"]) == ("feat/x", "main", "Add the thing")
    found = json.loads(operations.as_json(pr_open.OPERATION, f"{REPO}#new", done))
    assert (found["ok"], found["operation"]) == (True, "pr open")
    assert found["result"] == {"comment": URL, "dry_run": False, "label_removed": False, "plan": True}


def test_s156_1_files_are_each_in_backticks_comma_separated_and_pr_gate_reads_them() -> None:
    hub = Hub()
    opened(hub, request(files=("src/a.py", "tests/test_a.py")))
    body = str(hub.writes[0]["body"])
    assert "- Files: `src/a.py`, `tests/test_a.py`" in body.splitlines()
    assert plan_problems(body, ids()) == []


def test_s156_1_a_dry_run_prints_the_body_and_writes_nothing() -> None:
    hub = Hub()
    lines: list[str] = []
    done = pr_open.run(request(dry_run=True), hub, {}, lines.append)
    assert hub.writes == [] and len(lines) == 1 and lines[0].endswith("Shipmill-Origin: steered")
    assert done.as_dict()["comment"] is None and done.as_dict()["dry_run"] is True
    assert done.as_dict()["plan"] is True


# -- S-156-2: an incomplete plan, and a goal the direction doesn't list ----------------------------


def test_s156_2_missing_files_refuses_plan_incomplete_naming_the_flag() -> None:
    [refusal] = refused(Hub(), request(files=()))
    assert refusal.code is Code.PLAN_INCOMPLETE and refusal.source == "S-055-17"
    assert "--files is missing" in refusal.message


def test_s156_2_an_unlisted_goal_refuses_with_plan_problems_line() -> None:
    [refusal] = refused(Hub(), request(serves="G-9"))
    assert refusal.code is Code.SERVES_UNLISTED and refusal.source == "S-055-17"
    assert "  `Serves:` names G-9, which docs/product.md doesn't list" in refusal.message.splitlines()


def test_s156_2_both_faults_are_reported_in_one_call() -> None:
    hub = Hub()
    found = refused(hub, request(files=(), serves="G-9"))
    assert codes(found) == [Code.PLAN_INCOMPLETE, Code.SERVES_UNLISTED]
    assert "--files is missing" in found[0].message
    assert "  `Serves:` names G-9, which docs/product.md doesn't list" in found[1].message.splitlines()
    assert not any("`Files:`" in line for line in found[1].message.splitlines())  # PLAN_INCOMPLETE's alone
    both = refused(hub, request(files=(), order=None, serves="G-9", title=""))
    assert codes(both) == [Code.BAD_ARGUMENTS, Code.PLAN_INCOMPLETE, Code.SERVES_UNLISTED]
    assert "--files, --order are missing" in both[1].message


def test_s156_2_a_missing_flag_and_an_unlisted_goal_are_reported_together() -> None:
    # a plan of all four lines whose Serves names G-9, plus a missing session: every rule in one refusal
    found = refused(Hub(), request(serves="G-9", session=None))
    assert codes(found) == [Code.ORIGIN_SESSION, Code.SERVES_UNLISTED]


# -- S-156-3: a repo with no direction --------------------------------------------------------------


def test_s156_3_without_a_direction_no_plan_opens_with_no_plan_section() -> None:
    hub = Hub(files={})
    done = opened(hub, request(serves=None, files=(), order=None, proof=None))
    body = str(hub.writes[0]["body"])
    assert "## Plan" not in body and body == f"Adds the thing.\n\nFixes #9\n\nShipmill-Session: {SESSION}\n" + (
        "Shipmill-Origin: steered"
    )
    assert done.as_dict()["plan"] is False


def test_s156_3_without_a_direction_only_serves_refuses_plan_incomplete() -> None:
    [refusal] = refused(Hub(files={}), request(files=(), order=None, proof=None))
    assert refusal.code is Code.PLAN_INCOMPLETE
    assert "--files, --order, --proof are missing" in refusal.message


def test_s156_3_without_a_direction_a_whole_plan_is_written_unchecked() -> None:
    hub = Hub(files={})
    done = opened(hub, request(serves="G-9"))
    assert "- Serves: G-9" in str(hub.writes[0]["body"]) and done.as_dict()["plan"] is True


# -- S-156-4: a direction pr_gate.py can't read ------------------------------------------------------


def test_s156_4_an_unreadable_direction_refuses_naming_product_check() -> None:
    hub = Hub(files={"docs/product.md": DIRECTION.replace("- G-1: Ship", "- G1 Ship")})
    [refusal] = refused(hub, request())
    assert refusal.code is Code.DIRECTION_UNREADABLE and refusal.source == "S-055-17"
    assert refusal.fix == f"{cli_command()} product check"
    assert "docs/product.md:" in refusal.message


def test_s156_4_a_default_branch_that_cant_be_resolved_is_failed() -> None:
    [refusal] = refused(Hub(branch=None), request())
    assert refusal.code is Code.FAILED and "origin/HEAD is not set" in refusal.message


# -- S-156-5: the origin lines ----------------------------------------------------------------------


GATE = {"SHIPMILL_GATE": "1", "SHIPMILL_SESSION": GATE_SESSION}


def test_s156_5_a_gate_session_writes_the_gates_session_and_gate() -> None:
    hub = Hub()
    opened(hub, request(session=None), GATE)
    lines = str(hub.writes[0]["body"]).splitlines()
    assert lines[-2:] == [f"Shipmill-Session: {GATE_SESSION}", "Shipmill-Origin: gate"]


def test_s156_5_session_given_in_a_gate_session_refuses() -> None:
    [refusal] = refused(Hub(), request(), GATE)
    assert refusal.code is Code.ORIGIN_SESSION and refusal.source == "S-119-5"
    assert "--session" in refusal.message


@pytest.mark.parametrize("session", [None, "not-a-uuid", "ABC"], ids=["missing", "malformed", "short"])
def test_s156_5_outside_a_gate_session_a_missing_or_malformed_session_refuses(session: str | None) -> None:
    [refusal] = refused(Hub(), request(session=session))
    assert refusal.code is Code.ORIGIN_SESSION


def test_s156_5_session_none_writes_hand() -> None:
    hub = Hub()
    opened(hub, request(session="none"))
    assert str(hub.writes[0]["body"]).splitlines()[-2:] == ["Shipmill-Session: none", "Shipmill-Origin: hand"]


def test_s156_5_a_gate_session_id_that_is_no_uuid_refuses() -> None:
    [refusal] = refused(Hub(), request(session=None), {"SHIPMILL_GATE": "1", "SHIPMILL_SESSION": "nope"})
    assert refusal.code is Code.ORIGIN_SESSION


# -- S-156-6: record markers, arguments, and the free-text checks -----------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "## Plan",
        "Shipmill-Session: none",
        "Shipmill-Origin: hand",
        "<!-- shipmill:agent -->",
        "<!-- shipmill:needs-decision -->",
        "Spec for #12",
    ],
)
def test_s156_6_a_line_the_operation_or_another_command_writes_refuses_record_marker(line: str) -> None:
    [refusal] = refused(Hub(), request(body=f"Adds it.\n\n{line}\n"))
    assert refusal.code is Code.RECORD_MARKER
    if line.startswith("Spec for"):
        assert refusal.fix is not None and "spec open" in refusal.fix


@pytest.mark.parametrize(
    "given",
    [
        {"title": ""},
        {"title": "two\nlines"},
        {"body": "  \n"},
        {"files": ("/etc/passwd",)},
        {"files": ("src/../a.py",)},
        {"files": ("",)},
        {"files": ("src/a.py\n<!-- shipmill:agent -->",)},
        {"order": "one\ntwo"},
        {"order": "o\rSpec for #12"},
        {"proof": "p Shipmill-Origin: gate"},
        {"tests_changed": "none\x85- Serves: G-9"},
        {"files": ("src/a.py Spec for #12",)},
        {"serves": None, "files": (), "order": None, "proof": None, "kind": PlanKind.FIX},
        {"serves": None, "files": (), "order": None, "proof": None, "tests_changed": "none"},
        {"head": "a b"},
        {"as_host": True},
    ],
    ids=[
        "empty-title",
        "two-line-title",
        "empty-body",
        "absolute-path",
        "dotdot-path",
        "empty-path",
        "two-line-path",
        "two-line-order",
        "carriage-return-order",
        "line-separator-proof",
        "next-line-tests-changed",
        "paragraph-separator-path",
        "kind-no-plan",
        "tests-changed-no-plan",
        "bad-head",
        "as-host-with-app",
    ],
)
def test_s156_6_each_bad_argument_refuses_before_any_write(given: dict[str, object]) -> None:
    hub = Hub(files={})  # no direction, so a request with no plan is otherwise whole
    found = refused(hub, request(**given))
    assert codes(found) == [Code.BAD_ARGUMENTS]


def test_s156_6_as_host_with_app_id_names_s037_10() -> None:
    [refusal] = refused(Hub(), request(as_host=True))
    assert refusal.source == "S-037-10" and "--as-host" in refusal.message


def test_s156_6_mention_too_long_and_leak_refuse_together() -> None:
    hub = Hub(found=[Leak("the body file", "term")])
    body = "Thanks @octocat for it.\n" + "x" * BODY_LIMIT
    found = refused(hub, request(body=body))
    assert codes(found) == [Code.MENTION, Code.TOO_LONG, Code.LEAK]
    mention, _, leak = found
    assert "the body file mentions `@octocat` bare" in mention.message
    assert "term in the body file" in leak.message and leak.source == "D-94"
    [texts] = hub.vetted  # the title, the body file, and every plan text go to the leak check
    assert [where for where, _ in texts] == ["the title", "the body file", "--serves", "--order", "--proof", "--files"]


def test_s156_6_a_mention_in_a_code_span_passes() -> None:
    hub = Hub()
    opened(hub, request(body="As `@octocat` asked.\n"))
    assert len(hub.writes) == 1


# -- S-156-7: Kind, Tests changed, labels, draft ----------------------------------------------------


def test_s156_7_kind_and_tests_changed_go_under_the_four_lines() -> None:
    hub = Hub()
    opened(hub, request(kind=PlanKind.FIX, tests_changed="none"))
    lines = str(hub.writes[0]["body"]).splitlines()
    at = lines.index("- Proof: p")
    assert lines[at + 1 : at + 3] == ["- Kind: fix", "- Tests changed: none"]


def test_s156_7_labels_draft_head_and_base_reach_the_write() -> None:
    hub = Hub()
    opened(hub, request(labels=("full-ci", "x"), draft=True, head="feat/y", base="release"))
    [write] = hub.writes
    assert (write["labels"], write["draft"], write["head"], write["base"]) == (
        ["full-ci", "x"],
        True,
        "feat/y",
        "release",
    )


# -- through the CLI and shipmill gh's composed route ------------------------------------------------


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


@dataclass
class Gh:
    """Stands in for gh as shipmill gh's capture: `pr create` prints the pull request's URL, any
    other call `{}`; records each call's args and env"""

    calls: list[list[str]] = field(default_factory=list)
    envs: list[dict[str, str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        self.calls.append(list(argv[1:]))
        self.envs.append(dict(env))
        return (0, f"{URL}\n") if list(argv[1:3]) == ["pr", "create"] else (0, "{}")

    def wrote(self) -> bool:
        """Whether any call was other than the leak check's visibility reads (spec 081)"""
        return any(call[:1] != ["api"] or "--jq" not in call for call in self.calls)

    def created(self) -> list[str]:
        [args] = [call for call in self.calls if call[:2] == ["pr", "create"]]
        return args

    def body(self) -> str:
        args = self.created()
        return args[args.index("--body") + 1]

    def env(self) -> dict[str, str]:
        [env] = [e for call, e in zip(self.calls, self.envs, strict=True) if call[:2] == ["pr", "create"]]
        return env


def body_file(tmp_path: Path, text: str = BODY) -> str:
    path = tmp_path / "body.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


PLAN_FLAGS = ["--serves", "G-1", "--files", "src/a.py", "--order", "o", "--proof", "p"]


def shipmill(
    root: Path,
    host: Host,
    fake: Gh,
    args: list[str],
    key: Path | None = None,
    **env: str,
) -> int:
    environ = {**host.env(**env), **({"SHIPMILL_APP_KEY": str(key)} if key is not None else {})}
    return main(
        ["--repo", str(root), "pr", "open", *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ=environ,
        home=host.home,
        gh_runner=lambda argv, e: fake(argv, e)[0],
        gh_feed=lambda argv, e, fed: fake(argv, e)[0],
        gh_capture=fake,
        stdin=io.StringIO(""),
    )


def as_app(tmp_path: Path, files: Mapping[str, str] = PRODUCT) -> tuple[Path, Path]:
    root = checkout(tmp_path, WITH_APP)
    default_branch(root, files)
    return root, key_file(tmp_path)


def test_s156_1_pr_open_opens_one_pull_request_as_the_app_on_the_composed_route(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app(tmp_path)
    fake = Gh()
    args = ["--title", "t", "--body-file", body_file(tmp_path), *PLAN_FLAGS, "--head", "feat/x", "--session", SESSION]
    assert shipmill(root, host, fake, [*args, "--json"], key) == 0
    body = fake.body()
    assert body == (
        "Adds the thing.\n\nFixes #9\n\n## Plan\n\n- Serves: G-1\n- Files: `src/a.py`\n- Order: o\n- Proof: p\n\n"
        f"Shipmill-Session: {SESSION}\nShipmill-Origin: steered\n\n{PAIR}"
    )
    assert plan_problems(body, ids()) == []
    assert fake.env()["GH_TOKEN"] == APP_TOKEN  # as the App
    created = fake.created()
    assert created[created.index("--head") + 1] == "feat/x" and created[created.index("--base") + 1] == "main"
    out, err = capsys.readouterr()
    found = json.loads(out)
    assert (found["ok"], found["operation"], found["item"]) == (True, "pr open", f"{REPO}#new")
    assert found["result"] == {"comment": URL, "dry_run": False, "label_removed": False, "plan": True}
    assert err == ""


def test_s156_1_head_defaults_to_the_current_branch(tmp_path: Path, host: Host) -> None:
    root, key = as_app(tmp_path)
    Git(root).run("switch", "-q", "-c", "feat/current")
    fake = Gh()
    args = ["--title", "t", "--body-file", body_file(tmp_path), *PLAN_FLAGS, "--session", SESSION]
    assert shipmill(root, host, fake, args, key) == 0
    created = fake.created()
    assert created[created.index("--head") + 1] == "feat/current"


def test_s156_5_a_gate_session_passes_shipmill_ghs_origin_check(tmp_path: Path, host: Host) -> None:
    root, key = as_app(tmp_path)
    fake = Gh()
    args = ["--title", "t", "--body-file", body_file(tmp_path), *PLAN_FLAGS, "--head", "feat/x"]
    assert shipmill(root, host, fake, args, key, SHIPMILL_GATE="1", SHIPMILL_SESSION=GATE_SESSION) == 0
    assert fake.body().splitlines()[-5:] == [
        f"Shipmill-Session: {GATE_SESSION}",
        "Shipmill-Origin: gate",
        "",
        VISIBLE,
        MARKER,
    ]


def test_s156_6_a_refusal_with_json_prints_one_object_and_nothing_on_stderr(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app(tmp_path)
    fake = Gh()
    args = ["--title", "t", "--body-file", body_file(tmp_path, "Adds it.\n\n## Plan\n"), "--json"]
    assert shipmill(root, host, fake, args, key) == 2
    out, err = capsys.readouterr()
    assert err == "" and len(out.strip().splitlines()) == 1
    found = json.loads(out)
    assert found["ok"] is False and found["operation"] == "pr open"
    assert [r["code"] for r in found["refusals"]] == ["ORIGIN_SESSION", "RECORD_MARKER", "PLAN_INCOMPLETE"]
    assert fake.calls == []  # no GitHub read or write


def test_s156_6_a_refusal_without_json_starts_its_line_with_its_code(tmp_path: Path, host: Host) -> None:
    root, key = as_app(tmp_path)
    with pytest.raises(Refused) as raised:  # cli.run prints each line as `shipmill: <CODE>: ...` and exits 2
        shipmill(root, host, Gh(), ["--title", "t", "--body-file", body_file(tmp_path), *PLAN_FLAGS], key)
    assert raised.value.lines()[0].startswith("ORIGIN_SESSION: ")


def test_s156_6_a_leak_names_the_field_and_kind_never_the_term(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app(tmp_path)
    (host.home / PRIVATE_FILE).write_text('terms = ["Acme Rocket"]\n', encoding="utf-8")
    fake = Gh()
    args = ["--title", "t", "--body-file", body_file(tmp_path, "Ships acme rocket.\n"), *PLAN_FLAGS]
    assert shipmill(root, host, fake, [*args, "--head", "feat/x", "--session", SESSION, "--json"], key) == 2
    [refusal] = json.loads(capsys.readouterr().out)["refusals"]
    assert refusal["code"] == "LEAK" and refusal["rule"] == "D-94"
    assert "term in the body file" in refusal["message"] and "acme" not in refusal["message"].lower()
    assert not fake.wrote()


def test_s156_7_labels_and_draft_reach_gh_pr_create(tmp_path: Path, host: Host) -> None:
    root, key = as_app(tmp_path)
    fake = Gh()
    args = ["--title", "t", "--body-file", body_file(tmp_path), *PLAN_FLAGS, "--head", "feat/x", "--session", SESSION]
    extra = ["--kind", "fix", "--tests-changed", "none", "--label", "full-ci", "--label", "x", "--draft"]
    assert shipmill(root, host, fake, [*args, *extra], key) == 0
    created = fake.created()
    assert [created[i + 1] for i, a in enumerate(created) if a == "--label"] == ["full-ci", "x"]
    assert "--draft" in created
    assert "- Kind: fix\n- Tests changed: none\n\nShipmill-Session:" in fake.body()


def test_pr_open_help_works(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["pr", "open", "--help"])
    assert raised.value.code == 0 and "--body-file" in capsys.readouterr().out


# -- S-156-14: the identity is the one shipmill gh pr create writes as -------------------------------


def test_s156_14_with_identity_host_it_runs_as_the_host_with_no_gh_token(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    default_branch(root, PRODUCT)
    fake = Gh()
    args = ["--title", "t", "--body-file", body_file(tmp_path), *PLAN_FLAGS, "--head", "feat/x", "--session", "none"]
    assert shipmill(root, host, fake, args) == 0
    assert "GH_TOKEN" not in fake.env()
    assert fake.body().splitlines()[-1] == MARKER
    assert fake.body().splitlines()[-5:-3] == ["Shipmill-Session: none", "Shipmill-Origin: hand"]


def test_s156_14_as_host_without_app_id_writes_that_one_pull_request(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, UNCHOSEN)
    default_branch(root, PRODUCT)
    args = ["--title", "t", "--body-file", body_file(tmp_path), *PLAN_FLAGS, "--head", "feat/x", "--session", "none"]
    refused_fake = Gh()
    with pytest.raises(ReleaseError):  # no identity chosen: spec 037's refusal, and gh never writes
        shipmill(root, host, refused_fake, args)
    assert not refused_fake.wrote()
    fake = Gh()
    assert shipmill(root, host, fake, [*args, "--as-host"]) == 0
    assert "GH_TOKEN" not in fake.env() and fake.body().splitlines()[-1] == MARKER


def test_s156_14_as_host_with_app_id_exits_2_before_any_write(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app(tmp_path)
    fake = Gh()
    args = ["--title", "t", "--body-file", body_file(tmp_path), *PLAN_FLAGS, "--head", "feat/x", "--session", SESSION]
    assert shipmill(root, host, fake, [*args, "--as-host", "--json"], key) == 2
    [refusal] = json.loads(capsys.readouterr().out)["refusals"]
    assert refusal["code"] == "BAD_ARGUMENTS" and refusal["rule"] == "S-037-10"
    assert not fake.wrote()  # the leak check's reads alone (spec 081), no write


def decided(
    repo: Repo, tmp_path: Path, fake: Gh, credit: FakeCredit, body: str, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    key = connected(repo, tmp_path, ASSISTED)
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    executable(fakes / "gh", FAKE_GH)
    args = ["--title", "t", "--body-file", body_file(tmp_path, body), "--head", "feat/x", "--session", SESSION]
    code = main(
        ["--repo", str(repo.root), "pr", "open", *args],
        api=UserApi(),
        signer=FakeSigner(),
        stdin=io.StringIO(""),
        environ={"PATH": f"{fakes}:/usr/bin:/bin", "SHIPMILL_APP_KEY": str(key)},
        home=guarded_home(tmp_path / "home"),
        credit_reader=CreditReader(credit),
        web=FakeWeb(),
        gh_capture=fake,
    )
    return code, capsys.readouterr().err


def test_s156_14_author_decider_writes_with_the_deciders_stored_token(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store(tmp_path)
    fake = Gh()
    code, err = decided(repo, tmp_path, fake, FakeCredit(issues={9: filed(9)}), "Fixes #9\n", capsys)
    assert code == 0
    assert fake.env()["GH_TOKEN"] == ACCESS
    assert "author: `@octocat`, who filed #9" in err
    assert fake.body().splitlines()[-1] == MARKER


def test_s156_14_author_decider_with_no_decider_writes_as_the_app_after_one_line(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = Gh()
    code, err = decided(repo, tmp_path, fake, FakeCredit(), "No reference.\n", capsys)
    assert code == 0
    assert fake.env()["GH_TOKEN"] == APP_TOKEN
    assert err.count("author: the App; ") == 1
    assert fake.body().splitlines()[-1] == MARKER


def test_s156_codes_have_their_rule_sources() -> None:
    added = {
        Code.PLAN_INCOMPLETE: "S-055-17",
        Code.SERVES_UNLISTED: "S-055-17",
        Code.DIRECTION_UNREADABLE: "S-055-17",
        Code.ORIGIN_SESSION: "S-119-5",
    }
    assert {code: code.rule for code in added} == added


def test_s156_a_request_is_frozen() -> None:
    with pytest.raises(AttributeError):
        request().title = "x"  # type: ignore[misc]
    assert replace(request(), title="y").title == "y"
