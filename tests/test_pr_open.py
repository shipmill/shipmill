"""`shipmill pr open` (specs 156 and 171): what it writes, what it refuses, and what a second run does.
Each test runs the command in a scratch checkout, GitHub answered by `write_world`"""

import json
import re
import shlex
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_marks
from shipmill.domain.items.pull_plan import plan_problems
from shipmill.domain.marks.agent_marker import BODY_LIMIT, MARKER, PAIR, decided_by
from shipmill.domain.measures.weekly import plan_paths
from shipmill.forge.credit_reads import GitHubCredit
from shipmill.host.git import Git
from shipmill.host.pull_branch import PullBranch
from shipmill.ops import Code
from shipmill.policy.private_file import PRIVATE_FILE

from .conftest import POLICY
from .test_app import key_file
from .test_app_gh import WITH_APP
from .test_decider_token import ACCESS, APP_TOKEN, ASSISTED, store
from .test_forge_writer import reach
from .test_pr_gate import DIRECTION
from .write_world import BOT, NUMBER, REPO, Answered, World

SESSION = "18b73906-e537-48d3-a24c-06bd0c9f8302"
GATE_SESSION = "0f0e0d0c-0b0a-4908-8706-050403020100"
GATE = {"SHIPMILL_GATE": "1", "SHIPMILL_SESSION": GATE_SESSION}
PRODUCT = {"docs/product.md": DIRECTION}
IDS = frozenset({"G-1", "G-3", "Q-1"})  # what it lists
BODY = f"Adds the thing.\n\nFixes #{NUMBER}\n"
RUN = f"https://github.com/{REPO}/actions/runs/77"
URL = f"https://github.com/{REPO}/pull/{NUMBER + 1}"
PLAN = {"serves": "G-1", "files": "src/a.py", "order": "o", "proof": "p"}
NO_PLAN: dict[str, Any] = dict.fromkeys(PLAN)
WHOLE = (
    f"{BODY}\n## Plan\n\n- Serves: G-1\n- Files: `src/a.py`\n- Order: o\n- Proof: p\n\n"
    f"Shipmill-Session: {SESSION}\nShipmill-Origin: steered\n\n{PAIR}"
)
SPEC = "docs/specs/012-a-thing.md"
UNCHOSEN = f'{POLICY}\n[agents]\nprompt = "/t"\n'


@pytest.fixture
def world(tmp_path: Path) -> World:
    return directed(tmp_path)


def directed(tmp_path: Path, files: dict[str, str] | None = None, **kw: Any) -> World:
    """A checkout on branch feat/x whose default branch holds files, the direction by default"""
    held = World.at(tmp_path, files=PRODUCT if files is None else files, **kw)
    Git(held.root).run("switch", "-q", "-c", "feat/x")
    return held


def as_app(tmp_path: Path, config: str = POLICY + WITH_APP) -> World:
    held = directed(tmp_path, config=config)
    held.environ, held.reach = {"SHIPMILL_APP_KEY": str(key_file(tmp_path))}, reach()
    return held


def opened(held: World, *flags: str, body: str = BODY, tty: bool = False, **given: str | None) -> Answered:
    """`pr open` with a title, a plan and a session, and given over them, None for a flag left out"""
    path = held.home / "body.md"
    path.write_text(body, encoding="utf-8")
    every = {"title": "Add the thing", "session": SESSION, **PLAN, **given}
    named = [(f"--{name.replace('_', '-')}", value) for name, value in every.items() if value is not None]
    words = [word for pair in named for word in pair]
    return held.run("pr", "open", "--body-file", str(path), *words, *flags, tty=tty)


def refused(held: World, *flags: str, **given: Any) -> list[dict[str, Any]]:
    """The refusals of a run, which wrote nothing"""
    done = opened(held, *flags, **given)
    assert (done.code, held.steps, done.err) == (2, [], "")
    found = done.json["refusals"]
    assert isinstance(found, list)
    return found


def codes(refusals: Sequence[dict[str, Any]]) -> list[str]:
    return [refusal["code"] for refusal in refusals]


def sent(held: World) -> dict[str, Any]:
    """The one pull request that was opened"""
    [write] = held.replay.sent()
    assert (write["method"], write["target"]) == ("CREATE", "pulls")
    found = write["body"]
    assert isinstance(found, dict)
    return found


def committed(held: World, *paths: str) -> None:
    git = Git(held.root, "t", "t@example.com")
    for path in paths:
        (held.root / path).parent.mkdir(parents=True, exist_ok=True)
        (held.root / path).write_text("text\n", encoding="utf-8")
    git.run("add", "-A")
    git.run("commit", "-q", "-m", "work")


# -- what it writes ------------------------------------------------------------------------------


# proves: S-171-32, S-156-1
def test_s156_1_the_body_is_the_text_then_the_plan_then_the_origin_lines(world: World) -> None:
    done = opened(world)
    written = {"head": "feat/x", "base": "main", "labels": [], "draft": False}
    assert sent(world) == {"title": "Add the thing", "body": WHOLE, **written}
    assert (done.code, done.err) == (0, "")
    result = {"dry_run": False, "label_removed": False, "plan": True, "already": False, "lines": []}
    assert done.json == {"ok": True, "command": "pr open", "item": f"{REPO}#new", "comment": URL, **result}


# proves: S-171-32, S-160-23
def test_s171_32_the_merge_gate_reads_the_plan_and_the_pair_that_pr_open_writes(world: World) -> None:
    more = ["--files", "tests/test_a.py", "docs/a b.md", "--part-of", "12", "--repairs", RUN]
    opened(world, *more, kind="fix", tests_changed="`tests/test_a.py`: renamed")
    body = sent(world)["body"]
    assert plan_problems(body, IDS) == []
    assert plan_paths(body) == ("src/a.py", "tests/test_a.py", "docs/a b.md")
    assert "- Files: `src/a.py`, `tests/test_a.py`, `docs/a b.md`" in body.splitlines()
    read = item_marks.read(body, REPO)
    assert read is not None and (str(read.part_of), read.repairs) == (f"{REPO}#12", RUN)
    assert body.startswith(item_marks.pair(item_marks.HOME, repairs=RUN, part_of="#12"))


# proves: S-171-32
def test_3021_repairs_opens_the_body_with_the_pair_that_names_the_failed_run(world: World) -> None:
    opened(world, repairs=RUN)
    assert sent(world)["body"] == f"{item_marks.pair(item_marks.HOME, repairs=RUN)}\n\n{WHOLE}"


@pytest.mark.parametrize("url", ["77", "http://ci.test/1", "https://ci.test/a b", "https://ci.test/<!--", ""])
def test_3021_repairs_takes_an_https_url_alone(world: World, url: str) -> None:
    [refusal] = refused(world, repairs=url)
    assert refusal["code"] == "BAD_ARGUMENTS" and "--repairs" in refusal["message"]


def test_s156_1_a_dry_run_shows_the_body_and_writes_nothing(world: World) -> None:
    done, shown = opened(world, "--dry-run"), WHOLE.removesuffix(f"\n\n{PAIR}")
    assert done.json["lines"] == [shown]
    assert (done.json["comment"], done.json["dry_run"], done.json["plan"]) == (None, True, True)
    assert opened(world, "--dry-run", tty=True).out == f"{shown}\n"
    assert world.steps == []


def test_s156_1_a_terminal_gets_the_url(world: World) -> None:
    assert opened(world, tty=True).out == f"{URL}\n"


def test_s156_7_kind_labels_draft_head_and_base_reach_the_write(world: World) -> None:
    flags = ("--label", "full-ci", "--label", "x", "--draft")
    opened(world, *flags, kind="fix", tests_changed="none", head="feat/y", base="release")
    write = sent(world)
    assert "- Proof: p\n- Kind: fix\n- Tests changed: none\n\nShipmill-Session:" in write["body"]
    assert (write["labels"], write["draft"]) == (["full-ci", "x"], True)
    assert (write["head"], write["base"]) == ("feat/y", "release")


# proves: S-119-1, S-119-4
@pytest.mark.parametrize(
    ("environ", "session", "lines"),
    [
        (GATE, None, [f"Shipmill-Session: {GATE_SESSION}", "Shipmill-Origin: gate"]),
        ({}, "none", ["Shipmill-Session: none", "Shipmill-Origin: hand"]),
        ({}, SESSION.upper(), [f"Shipmill-Session: {SESSION}", "Shipmill-Origin: steered"]),
    ],
    ids=["gate", "hand", "steered"],
)
def test_s156_5_the_origin_is_the_gates_or_the_one_session_names(
    world: World, environ: dict[str, str], session: str | None, lines: list[str]
) -> None:
    world.environ = environ
    opened(world, session=session)
    assert sent(world)["body"].removesuffix(f"\n\n{PAIR}").splitlines()[-2:] == lines


# -- its plan ------------------------------------------------------------------------------------


# proves: S-055-17
def test_s156_2_a_missing_line_and_an_unlisted_goal_are_named_in_one_call(world: World) -> None:
    [missing] = refused(world, files=None)
    assert (missing["code"], missing["rule"]) == ("PLAN_INCOMPLETE", "S-055-17")
    assert "--files is missing, and the default branch has docs/product.md" in missing["message"]
    [unlisted] = refused(world, serves="G-9")
    assert (unlisted["code"], unlisted["rule"]) == ("SERVES_UNLISTED", "S-055-17")
    said = "  `Serves:` names G-9, which docs/product.md doesn't list"
    assert unlisted["message"].splitlines()[1:] == [said]
    both = refused(world, files=None, order=None, serves="G-9", title="", session=None)
    assert codes(both) == ["BAD_ARGUMENTS", "ORIGIN_SESSION", "PLAN_INCOMPLETE", "SERVES_UNLISTED"]
    assert "--files, --order are missing" in both[2]["message"]
    assert both[3]["message"].splitlines()[1:] == [said]


def test_s156_3_without_a_direction_a_plan_is_optional_but_never_partial(tmp_path: Path) -> None:
    held = directed(tmp_path, {})
    [refusal] = refused(held, files=None, order=None, proof=None)
    assert refusal["code"] == "PLAN_INCOMPLETE" and "--files, --order, --proof are missing" in refusal["message"]
    assert opened(held, **NO_PLAN).json["plan"] is False
    assert "## Plan" not in sent(held)["body"]


def test_s156_3_without_a_direction_a_whole_plan_is_written_unchecked(tmp_path: Path) -> None:
    held = directed(tmp_path, {})
    assert opened(held, serves="G-9").json["plan"] is True
    assert "- Serves: G-9" in sent(held)["body"]


def test_s156_4_an_unreadable_direction_names_product_check(tmp_path: Path) -> None:
    held = directed(tmp_path, {"docs/product.md": DIRECTION.replace("- G-1: Ship", "- G1 Ship")})
    [refusal] = refused(held)
    assert (refusal["code"], refusal["rule"]) == ("DIRECTION_UNREADABLE", "S-055-17")
    assert refusal["fix"] == f"{cli_command()} product check" and "docs/product.md:" in refusal["message"]


def test_s156_4_a_default_branch_that_cant_be_resolved_is_failed(world: World) -> None:
    git = Git(world.root)
    git.run("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    git.run("config", "protocol.allow", "never")  # no network: git refuses before it connects
    [refusal] = refused(world)
    assert refusal["code"] == "FAILED" and "origin/HEAD is not set" in refusal["message"]


# proves: S-055-17
def test_s156_4_without_origin_head_the_default_branch_is_asked_of_origin_and_fetched(tmp_path: Path) -> None:
    held = directed(tmp_path)
    git = Git(held.root)
    origin = tmp_path / "origin.git"
    git.run("init", "-q", "--bare", "-b", "trunk", str(origin))
    git.run("push", "-q", str(origin), "refs/remotes/origin/HEAD:refs/heads/trunk")
    git.run("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    git.run("remote", "set-url", "origin", str(origin))
    branch = PullBranch(held.root, "pr open")
    assert (branch.default_branch(), branch.direction_ids()) == ("trunk", IDS | {"U-1"})


def test_s156_1_a_detached_head_needs_a_named_one(world: World) -> None:
    Git(world.root).run("switch", "-q", "--detach")
    [refusal] = refused(world)
    assert refusal["code"] == "FAILED" and "pass --head" in refusal["message"]
    assert opened(world, head="feat/x").code == 0


# -- #3124: a spec's pull request is `spec open`'s -----------------------------------------------


# proves: S-171-32
def test_3124_a_branch_that_adds_a_spec_is_sent_to_spec_open(world: World) -> None:
    committed(world, SPEC, "src/a.py")
    [refusal] = refused(world)
    assert (refusal["code"], refusal["rule"]) == ("SPEC_NO_ISSUE", "S-053-9")
    assert SPEC in refusal["message"]
    assert refusal["fix"] == f"{cli_command()} spec open {SPEC} --issue N"


def test_3124_a_spec_on_a_branch_not_checked_out_is_found_too(world: World) -> None:
    committed(world, SPEC)
    Git(world.root).run("switch", "-q", "main")
    assert codes(refused(world, head="feat/x")) == ["SPEC_NO_ISSUE"]


def test_3124_an_edited_spec_or_another_file_beside_the_specs_opens(tmp_path: Path) -> None:
    held = directed(tmp_path, {**PRODUCT, SPEC: "the approved text\n"})
    committed(held, SPEC, "docs/specs/README.md")
    assert opened(held).code == 0


def test_3124_a_head_this_checkout_cant_read_is_left_to_the_merge_gate(world: World) -> None:
    assert opened(world, head="someone:feat/z").code == 0
    assert sent(world)["head"] == "someone:feat/z"


# -- its other rules -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "## Plan",
        "Shipmill-Session: none",
        "Shipmill-Origin: hand",
        "<!-- shipmill:agent -->",
        "<!-- shipmill:item repairs=https://ci.test/1 -->",
        "Spec for #12",
        "Part of #12",
    ],
)
def test_s156_6_a_line_an_operation_writes_is_refused(world: World, line: str) -> None:
    [refusal] = refused(world, body=f"Adds it.\n\n{line}\n")
    assert (refusal["code"], refusal["rule"]) == ("RECORD_MARKER", "S-150-11")
    assert line != "Spec for #12" or "spec open" in refusal["fix"]
    assert line != "Part of #12" or "--part-of" in refusal["message"]


BAD: dict[str, dict[str, Any]] = {
    "empty title": {"title": ""},
    "two-line title": {"title": "two\nlines"},
    "empty body": {"body": "  \n"},
    "absolute path": {"files": "/etc/passwd"},
    "dotdot path": {"files": "src/../a.py"},
    "empty path": {"files": ""},
    "two-line path": {"files": "src/a.py\n<!-- shipmill:agent -->"},
    "paragraph separator in a path": {"files": "src/a.py\u2029Spec for #12"},
    "two-line order": {"order": "one\ntwo"},
    "carriage return": {"order": "o\rSpec for #12"},
    "line separator": {"proof": "p\u2028Shipmill-Origin: gate"},
    "next line": {"tests_changed": "none\x85- Serves: G-9"},
    "form feed": {"serves": "G-1\x0cx"},
    "kind and no plan": {**NO_PLAN, "kind": "fix"},
    "tests changed and no plan": {**NO_PLAN, "tests_changed": "none"},
    "a head of two words": {"head": "a b"},
    "an empty base": {"base": ""},
    "an empty label": {"label": " "},
}


@pytest.mark.parametrize("name", BAD)
def test_s156_6_each_bad_argument_is_refused(tmp_path: Path, name: str) -> None:
    held = directed(tmp_path, {})  # with no direction, a request with no plan is otherwise whole
    assert codes(refused(held, **BAD[name])) == ["BAD_ARGUMENTS"]


def test_s156_6_a_body_file_that_cant_be_read_is_refused(world: World) -> None:
    done = world.run("pr", "open", "--title", "t", "--body-file", str(world.root / "none.md"))
    assert done.codes == ["BAD_ARGUMENTS"] and "none.md can't be read" in done.json["refusals"][0]["message"]


# proves: S-119-1, S-119-2
@pytest.mark.parametrize(
    ("environ", "session"),
    [({}, None), ({}, "not-a-uuid"), (GATE, SESSION), ({**GATE, "SHIPMILL_SESSION": "nope"}, None)],
    ids=["missing", "malformed", "given in the gate's", "the gate's own malformed"],
)
def test_s156_5_a_session_that_names_no_origin_is_refused(
    world: World, environ: dict[str, str], session: str | None
) -> None:
    world.environ = environ
    [refusal] = refused(world, session=session)
    assert (refusal["code"], refusal["rule"]) == ("ORIGIN_SESSION", "S-119-5")


def test_s156_6_mention_too_long_and_leak_are_refused_together(world: World) -> None:
    (world.home / PRIVATE_FILE).write_text('terms = ["Acme Rocket"]\n', encoding="utf-8")
    found = refused(world, body="Thanks @octocat for it.\n" + "x" * BODY_LIMIT, title="Ship acme rocket")
    assert codes(found) == ["MENTION", "TOO_LONG", "LEAK"]
    mention, _, leak = (refusal["message"] for refusal in found)
    assert "the body file mentions `@octocat` bare" in mention
    assert "term in the title" in leak and "acme" not in leak.lower()


@pytest.mark.parametrize("field", ["serves", "order", "proof", "tests_changed", "files", "body"])
def test_s156_6_a_leak_in_any_field_names_the_field(world: World, field: str) -> None:
    (world.home / PRIVATE_FILE).write_text('terms = ["Acme Rocket"]\n', encoding="utf-8")
    [leak] = [r for r in refused(world, **{field: "acme rocket"}) if r["code"] == "LEAK"]
    where = "the body file" if field == "body" else f"--{field.replace('_', '-')}"
    assert f"term in {where} (D-94)" in leak["message"]


def test_s156_6_a_mention_in_a_code_span_passes(world: World) -> None:
    assert opened(world, body="As `@octocat` asked.\n").code == 0


# -- who writes ----------------------------------------------------------------------------------


def test_s156_14_as_host_writes_one_pull_request_where_no_identity_is_chosen(tmp_path: Path) -> None:
    held = directed(tmp_path, config=UNCHOSEN)
    [refusal] = refused(held)
    assert refusal["code"] == "FAILED" and "refusing a write" in refusal["message"]
    assert re.search(r"^allow this one call: .* pr open --as-host .*--body-file ", refusal["message"], re.M)
    assert held.replay.state["calls"] == []
    assert opened(held, "--as-host").code == 0
    assert sent(held)["body"].endswith(MARKER)


def test_s156_14_a_dry_run_needs_no_identity(tmp_path: Path) -> None:
    assert opened(directed(tmp_path, config=UNCHOSEN), "--dry-run").code == 0


def test_s108_11_without_the_apps_key_nothing_is_called(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    held.environ = {}
    [refusal] = refused(held)
    assert "no App private key at" in refusal["message"]
    assert held.replay.state["calls"] == []


def test_s156_14_as_host_where_the_app_writes_is_refused_beside_every_other_rule(tmp_path: Path) -> None:
    found = refused(as_app(tmp_path), "--as-host", title="")
    assert [(r["code"], r["rule"]) for r in found] == [("BAD_ARGUMENTS", "S-107-8"), ("BAD_ARGUMENTS", "S-037-10")]


def test_s171_an_unknown_config_key_stops_no_pull_request(tmp_path: Path) -> None:
    held = directed(tmp_path, config=f'unknown = 1\n{POLICY}\n[agents]\nprompt = "/t"\nidentity = "host"\n')
    assert opened(held).code == 0  # spec 171 choice 4: the config's fix can be sent


def credit(held: World, login: str) -> None:
    """Record GitHub's answer to who filed the issue the pull request closes"""
    asked: list[str] = []

    def gh(*args: str) -> str:
        owner, _, name = REPO.partition("/")
        asked.extend(word.replace("{owner}", owner).replace("{repo}", name) for word in args)
        return "{}"

    with pytest.raises(ShipmillError):
        GitHubCredit(gh).credit_issue(NUMBER)
    home = {"nameWithOwner": REPO}
    labels = {"pageInfo": {"hasNextPage": False}, "nodes": []}
    filed = {"__typename": "Issue", "number": NUMBER, "repository": home, "authorAssociation": "OWNER"}
    filed |= {"body": "It breaks.", "labels": labels, "parent": None}
    filed["author"] = {"login": login, "__typename": "Bot" if login == BOT else "User"}
    answer = {"data": {"repository": {**home, "issueOrPullRequest": filed}}}
    held.replay.state["reads"][shlex.join(asked)] = json.dumps(answer)


def test_s156_14_author_decider_writes_with_the_deciders_token(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    held = as_app(tmp_path, ASSISTED)
    store(tmp_path)
    credit(held, "octocat")
    done = opened(held)
    assert done.code == 0 and [write["token"] for write in held.replay.writes] == [ACCESS]
    assert f"author: `@octocat`, who filed #{NUMBER}" in capsys.readouterr().err
    assert sent(held)["body"] == WHOLE.replace(PAIR, f"{decided_by('octocat')}\n\n{PAIR}")
    assert opened(held).json["already"] is True  # the line it added makes no other text


@pytest.mark.parametrize(
    ("body", "login", "why"),
    [
        ("No reference.\n", None, "the pull request's body closes no issue of the repo"),
        (BODY, BOT, f"no trusted person decided #{NUMBER}"),
        (BODY, None, "its decider can't be read: "),
    ],
    ids=["no issue", "no person", "unreadable"],
)
def test_s156_14_author_decider_with_no_decider_writes_as_the_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str, login: str | None, why: str
) -> None:
    held = as_app(tmp_path, ASSISTED)
    if login is not None:
        credit(held, login)
    done = opened(held, body=body)
    assert done.code == 0 and [write["token"] for write in held.replay.writes] == [APP_TOKEN]
    said = capsys.readouterr().err
    assert said.count("author: the App; ") == 1 and f"author: the App; {why}" in said


# -- a second run, and a write that fails --------------------------------------------------------


def test_s171_32_a_second_run_finds_the_pull_request_the_first_opened(world: World) -> None:
    opened(world)
    again = opened(world, "--label", "full-ci")
    assert (again.json["already"], again.json["comment"]) == (True, URL)
    assert world.steps == ["CREATE pulls", f"EDIT pr {NUMBER + 1}"]  # the label it lacked alone
    assert opened(world, "--label", "FULL-CI", tty=True).out == f"already open: {URL}\n"
    assert len(world.steps) == 2


def test_s171_32_an_open_pull_request_with_another_text_is_named_and_left(world: World) -> None:
    opened(world)
    other = opened(world, title="Add another thing")
    assert other.codes == ["FAILED"] and URL in other.json["refusals"][0]["message"]
    assert world.steps == ["CREATE pulls"]
    assert opened(world, title="Add another thing", base="release").code == 0


def test_s171_32_a_create_whose_answer_was_lost_is_found(world: World) -> None:
    world.fail(0, "gh: HTTP 502", landed=True)
    done = opened(world, "--label", "x")
    assert (done.code, done.json["comment"], done.json["already"]) == (0, URL, False)
    assert world.steps == ["CREATE pulls"]


def test_s171_32_a_create_that_may_have_landed_says_so_and_a_rerun_opens_it(world: World) -> None:
    world.fail(0, "gh: HTTP 502")
    lost = opened(world)
    assert (lost.code, lost.codes, lost.json["written"]) == (2, ["FAILED"], [])
    [refusal] = lost.json["refusals"]
    assert "may have gone through" in refusal["message"]
    assert refusal["fix"].startswith("run the same command again")
    assert opened(world).json["comment"] == URL


def test_s171_32_a_create_github_refuses_wrote_nothing(world: World) -> None:
    world.fail(0, "gh: No commits between main and feat/x (HTTP 422)")
    done = opened(world)
    assert (done.code, done.codes, "written" in done.json) == (2, ["FAILED"], False)
    assert "No commits between main and feat/x" in done.json["refusals"][0]["message"]


def test_s171_32_a_label_that_fails_leaves_the_pull_request_open(world: World) -> None:
    opened(world)
    world.fail(1, "gh: no such label (HTTP 404)")
    done = opened(world, "--label", "nope")
    assert done.code == 2 and "no such label" in done.json["refusals"][0]["message"]


def test_s156_11_the_codes_it_adds_have_their_rules() -> None:
    added = (Code.PLAN_INCOMPLETE, Code.SERVES_UNLISTED, Code.DIRECTION_UNREADABLE, Code.ORIGIN_SESSION)
    assert [code.rule for code in added] == ["S-055-17", "S-055-17", "S-055-17", "S-119-5"]
    assert Code.PULL_REQUEST_BY_OPERATION.rule == "S-156-8"
