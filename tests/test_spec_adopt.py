"""#3441: `shipmill spec adopt` names the feature issue of a spec pull request the App opened before the
`item spec_for=` pair, so the fix the merge gate prints for it works. Each test runs the command in a scratch
checkout whose origin is a bare repo on this machine, GitHub answered by `write_world`"""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from shipmill import UVX
from shipmill.domain.gate import merge_verdict
from shipmill.domain.items import item_marks
from shipmill.domain.marks.agent_marker import marked
from shipmill.ops import gate_specs
from shipmill.ops.gate_reason import Reason

from .conftest import POLICY
from .test_app import key_file
from .test_app_gh import WITH_APP
from .test_decider_token import APP_TOKEN
from .test_forge_writer import reach
from .test_pr_gate import (
    AGENTS,
    BOT,
    DIRECTION,
    ISSUES,
    PLAN,
    SCOPE_ZONE,
    asked,
    at,
    checkout,
    classify_as,
    comment,
    run_gate,
    spec_pr,
    thread,
)
from .test_spec_open import LOG, SPEC, git, spec_text
from .test_specs import DECISIONS
from .write_world import BOT as APP
from .write_world import CONFIG, REPO, Answered, World, item, pull_head, with_origin

PULL = 41
ISSUE = 12
REST = PLAN.replace("Fixes #7\n\n", "")
# as `spec open` wrote a body before spec 160: the line, no pair, the agent marker
OLD_BODY = marked(f"Spec for #{ISSUE}\n\n{REST}")


def pull_world(
    tmp_path: Path,
    body: str = OLD_BODY,
    files: dict[str, str] | None = None,
    author: str = APP,
    config: str = POLICY + WITH_APP,
    **issue: Any,
) -> World:
    """The pull request #41 of the App, its head one commit on main that adds the spec, served at
    refs/pull/41/head alone, and the issue #12"""
    world = World.at(tmp_path, files={LOG: DECISIONS}, config=config)
    with_origin(world.root)
    if config != CONFIG:
        world.environ, world.reach = {"SHIPMILL_APP_KEY": str(key_file(tmp_path))}, reach()
    head = pull_head(world.root, PULL, {SPEC: spec_text()} if files is None else files)
    pull = item(pull=True, body=body) | {"number": PULL, "user": {"login": author, "type": "User"}}
    pull["pull_request"] = {"head": "spec/001-dry-run", "base": "main", "sha": head}
    world.replay.state["items"] = {
        str(PULL): {"issue": pull, "comments": []},
        str(ISSUE): {"issue": item(**issue) | {"number": ISSUE}, "comments": []},
    }
    return world


def adopted(world: World, *flags: str, tty: bool = False) -> Answered:
    return world.run("spec", "adopt", str(PULL), *flags, tty=tty)


def written(world: World) -> str:
    found = world.replay.state["items"][str(PULL)]["issue"]["body"]
    assert isinstance(found, str)
    return found


def said(world: World) -> str:
    """The one refusal, as its code, message and fix; nothing was written, and no worktree is left"""
    done = adopted(world)
    assert (done.code, world.steps, done.err) == (2, [], "")
    assert len(git(world.root, "worktree", "list").splitlines()) == 1
    [refusal] = done.json["refusals"]
    return f"{refusal['code']}: {refusal['message']} {refusal['fix']}"


def gate(tmp_path: Path, work: Path, body: str, *words: str) -> subprocess.CompletedProcess[str]:
    """pr_gate.py on the App's spec pull request #7 for #12, in a zone that asks, the maintainer's
    answer taking the recommendation at its head"""
    classify_as(tmp_path, {7: [SCOPE_ZONE]})
    answer = thread(asked(), comment("1", at(12)))
    return run_gate(
        tmp_path, work, {7: spec_pr(body=body)}, "--bot-login", BOT, *words, issues=ISSUES, threads={7: answer}
    )


# --- the issue's check: the fix SPEC_NO_ISSUE prints lands the approved pull request ---------------


def test_3441_the_fix_the_gate_prints_lands_the_approved_pull_request_on_the_same_answer(
    tmp_path: Path,
) -> None:
    work = checkout(tmp_path, {"docs/product.md": DIRECTION, ".github/shipmill.toml": AGENTS})
    before = gate(tmp_path, work, OLD_BODY, "--json")
    assert before.returncode == merge_verdict.REFUSED, before.stdout + before.stderr
    found = json.loads(before.stdout)["prs"][0]["refusals"]
    [refusal] = [one for one in found if one["code"] == "SPEC_NO_ISSUE"]
    assert refusal["fix"] == f"{UVX} spec adopt 7"
    assert "readings record" not in refusal["message"]

    world = pull_world(tmp_path)
    head = world.replay.state["items"][str(PULL)]["issue"]["pull_request"]["sha"]
    assert adopted(world, tty=True).out == f"{REPO}#{PULL} names #{ISSUE} as its feature issue\n"
    assert world.steps == [f"PATCH repos/{REPO}/pulls/{PULL}"]
    body = written(world)
    assert item_marks.spec_for(body) == (None, ISSUE)
    assert body.endswith(OLD_BODY)  # the rest byte for byte
    assert git(world.root, "ls-remote", "origin", f"refs/pull/{PULL}/head").split()[0] == head  # nothing pushed

    # the same head and the same thread: the answer given before the edit still accepts it
    after = gate(tmp_path, work, body)
    assert after.returncode == merge_verdict.READY, after.stdout + after.stderr


@pytest.mark.parametrize(
    ("body", "author", "message", "fix"),
    [
        ("Spec for #12", APP, gate_specs.ADOPT, "spec adopt 7"),
        ("Adds the spec", APP, gate_specs.ADOPT, "spec adopt 7"),  # adopt says which line to add
        ("Spec for #12", "amy", gate_specs.NOT_THE_APPS, None),
        ("Spec for #12", "other-app[bot]", gate_specs.NOT_THE_APPS, None),
        (f"{item_marks.pair(REPO, spec_for='#13')}\nSpec for #13", APP, gate_specs.NOT_OPEN, None),
    ],
)
def test_3441_the_gate_prints_adopt_only_where_adopt_can_work(
    body: str, author: str, message: str, fix: str | None
) -> None:
    reason = gate_specs.own_refusal(marked(body), author, 7, APP, UVX)
    assert isinstance(reason, Reason)
    assert (str(reason), reason.fix) == (message, "" if fix is None else f"{UVX} {fix}")


# #3875: a first pair `spec adopt` can't write the `item spec_for=` pair into
WAITS_ON_FIRST = "Waits on #5.\n<!-- shipmill:waits-on item=#5 -->\n\nSpec for #12"
MALFORMED_ITEM = "Item.\n<!-- shipmill:item spec_for=nope -->\n\nSpec for #12"


@pytest.mark.parametrize("body", [WAITS_ON_FIRST, MALFORMED_ITEM])
def test_3875_the_gate_offers_no_adopt_where_adopt_cant_write_the_pair(body: str) -> None:
    assert item_marks.with_spec_for(marked(body), REPO, ISSUE) is None  # what `spec adopt` asks
    reason = gate_specs.own_refusal(marked(body), APP, 7, APP, UVX)
    assert isinstance(reason, Reason)
    assert reason.fix == ""
    assert "first marker pair" in str(reason) and "`spec open`" in str(reason)


@pytest.mark.parametrize(
    "body",
    [
        "Spec for #12",
        f"{item_marks.pair(REPO, depends=['#5'])}\n\nSpec for #12",
        WAITS_ON_FIRST,
        MALFORMED_ITEM,
    ],
)
def test_3875_the_gate_offers_adopt_exactly_where_adopt_can_write_the_pair(body: str) -> None:
    writes = item_marks.with_spec_for(marked(body), REPO, ISSUE) is not None
    reason = gate_specs.own_refusal(marked(body), APP, 7, APP, UVX)
    assert isinstance(reason, Reason)
    assert (reason.fix == f"{UVX} spec adopt 7") is writes


@pytest.mark.parametrize("first", [WAITS_ON_FIRST, MALFORMED_ITEM])
def test_3875_adopts_malformed_pair_refusal_names_its_fix(tmp_path: Path, first: str) -> None:
    done = adopted(pull_world(tmp_path, body=marked(f"{first}\n\n{REST}")))
    assert (done.code, done.codes) == (2, ["MARKER_MALFORMED"])
    [refusal] = done.json["refusals"]
    assert refusal["fix"] and "first marker pair" in refusal["fix"] and "`spec open`" in refusal["fix"]


def test_3441_a_refusal_no_command_clears_prints_no_fix(tmp_path: Path) -> None:
    closed = item_marks.with_spec_for(OLD_BODY, REPO, 13)
    assert closed is not None
    proc = run_gate(tmp_path, None, {7: spec_pr(body=closed)}, "--bot-login", BOT, "--json", issues=ISSUES)
    [refusal] = [r for r in json.loads(proc.stdout)["prs"][0]["refusals"] if r["code"] == "SPEC_NO_ISSUE"]
    assert (refusal["message"], refusal["fix"]) == (gate_specs.NOT_OPEN, None)


# --- whose body it writes into ----------------------------------------------------------------------


@pytest.mark.parametrize("author", ["amy", "other-app[bot]"])
def test_3441_a_pull_request_the_app_didnt_open_gains_no_pair(tmp_path: Path, author: str) -> None:
    assert f"was opened by {author}, not by shipmill's App" in said(pull_world(tmp_path, author=author))


def test_3441_where_no_app_writes_no_author_is_the_apps(tmp_path: Path) -> None:
    assert "not by shipmill's App" in said(pull_world(tmp_path, config=CONFIG))


def test_3441_a_body_without_the_agent_marker_is_a_persons(tmp_path: Path) -> None:
    refusal = said(pull_world(tmp_path, body=f"Spec for #{ISSUE}\n"))
    assert "carries no agent marker" in refusal and "readings record 41 --of body" in refusal


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ("Adds the spec for #12", "has no `Spec for #N` line"),
        ("```\nSpec for #12\n```", "has no `Spec for #N` line"),
        ("Spec for x/y#12", f"name x/y#12, not one issue of {REPO}"),
        ("Spec for #12\nSpec for #13", f"name {REPO}#12, {REPO}#13, not one issue of {REPO}"),
    ],
)
def test_3441_the_line_must_name_one_issue_of_the_repo_alone(tmp_path: Path, body: str, why: str) -> None:
    refusal = said(pull_world(tmp_path, body=marked(body)))
    assert refusal.startswith("SPEC_NO_ISSUE: ") and why in refusal


def test_3441_a_closed_or_missing_pull_request_is_refused(tmp_path: Path) -> None:
    world = pull_world(tmp_path)
    world.replay.state["items"][str(PULL)]["issue"]["state"] = "closed"
    assert said(world).startswith(f"ITEM_CLOSED: {REPO}#{PULL} is not open")
    del world.replay.state["items"][str(PULL)]
    assert said(world).startswith("FAILED: ")


# --- the pair the body opens with -------------------------------------------------------------------


def test_3441_a_body_that_names_the_issue_already_is_left_alone(tmp_path: Path) -> None:
    world = pull_world(tmp_path)
    assert adopted(world).json["already"] is False
    body = written(world)
    again = adopted(world)
    assert (again.code, again.json["already"], again.json["issue"]) == (0, True, f"{REPO}#{ISSUE}")
    assert (len(world.steps), written(world)) == (1, body)
    assert "already; nothing was written" in adopted(world, tty=True).out


def test_3441_an_item_pair_keeps_its_other_keys_and_another_kind_is_refused(tmp_path: Path) -> None:
    world = pull_world(tmp_path, body=f"{item_marks.pair(REPO, depends=['#5'])}\n\n{OLD_BODY}")
    assert adopted(world).code == 0
    body = written(world)
    assert item_marks.spec_for(body) == (None, ISSUE)
    assert [ref.number for ref in item_marks.depends(body, REPO)] == [5]
    assert body.endswith(OLD_BODY) and body.count("shipmill:item") == 1


def test_3441_a_body_that_opens_with_another_kinds_pair_is_refused(tmp_path: Path) -> None:
    other = f"Waits on #5.\n<!-- shipmill:waits-on item=#5 -->\n\n{OLD_BODY}"
    assert "opens with a marker pair" in said(pull_world(tmp_path, body=other))


# --- spec open's checks, at the pull request's head -------------------------------------------------


@pytest.mark.parametrize(
    ("issue", "why"),
    [
        ({"state": "closed"}, f"ITEM_CLOSED: {REPO}#12 is closed"),
        ({"pull": True}, f"NOT_THIS_KIND: {REPO}#12 is a pull request"),
    ],
)
def test_3441_the_issue_must_be_an_open_issue_of_the_repo(tmp_path: Path, issue: dict[str, Any], why: str) -> None:
    assert said(pull_world(tmp_path, **issue)).startswith(why)


def test_3441_an_issue_that_cant_be_read_is_refused(tmp_path: Path) -> None:
    world = pull_world(tmp_path)
    del world.replay.state["items"][str(ISSUE)]
    assert said(world).startswith("FAILED: #12, the spec's feature issue, can't be read")


def test_3441_the_spec_at_the_head_must_be_approved(tmp_path: Path) -> None:
    world = pull_world(tmp_path, files={SPEC: spec_text("draft")})
    assert said(world).startswith(f"SPEC_UNREADY: {SPEC} is draft")
    assert adopted(world, "--dry-run").codes == ["SPEC_UNREADY"]


def test_3441_the_spec_at_the_head_must_pass_check(tmp_path: Path) -> None:
    broken = spec_text().replace("## Out of scope", "## Other")
    assert "don't pass specs.py check" in said(pull_world(tmp_path, files={SPEC: broken}))


def test_3441_a_pull_request_adding_no_spec_is_refused(tmp_path: Path) -> None:
    refusal = said(pull_world(tmp_path, files={"notes.md": "No spec\n"}))
    assert refusal.startswith(f"NOT_THIS_KIND: {REPO}#{PULL} adds no docs/specs/")


# proves: S-171-2, S-171-34
def test_s171_34_adopt_names_every_broken_rule(tmp_path: Path) -> None:
    done = adopted(pull_world(tmp_path, files={SPEC: spec_text("draft")}, state="closed"))
    assert done.codes == ["ITEM_CLOSED", "SPEC_UNREADY"]
    world = pull_world(tmp_path / "other", body="Prose", author="amy")
    world.replay.state["items"][str(PULL)]["issue"]["state"] = "closed"
    assert adopted(world).codes == ["ITEM_CLOSED", "BAD_ARGUMENTS"]


def test_3441_a_symlinked_spec_is_refused(tmp_path: Path) -> None:
    world, outside = pull_world(tmp_path), tmp_path / "outside.md"
    outside.write_text(spec_text(), encoding="utf-8")
    git(world.root, "switch", "-q", "--detach", "main")
    (world.root / SPEC).parent.mkdir(exist_ok=True)
    (world.root / SPEC).symlink_to(outside)
    world.replay.state["items"][str(PULL)]["issue"]["pull_request"]["sha"] = pull_head(world.root, PULL, {})
    assert "is no regular file" in said(world)


def test_3441_a_shallow_clone_is_told_what_to_run(tmp_path: Path) -> None:
    world = pull_world(tmp_path)
    git(world.root, "commit", "-q", "--allow-empty", "-m", "Later")
    git(world.root, "push", "-q", "origin", "main")
    origin = git(world.root, "remote", "get-url", "origin").strip()
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{origin}", str(shallow)], check=True)
    # the head as a shallow fetch leaves it: its commit alone, without the parent it shares with main
    git(shallow, "fetch", "-q", "--depth", "1", "origin", f"refs/pull/{PULL}/head")
    world.root = shallow
    assert "git fetch --unshallow" in said(world)


def test_3441_a_body_edited_while_it_is_checked_is_not_overwritten(tmp_path: Path) -> None:
    world = pull_world(tmp_path)
    pull, answer = world.replay.state["items"][str(PULL)]["issue"], world.replay.answer

    class Edited(type(world.replay)):  # type: ignore[misc]
        """Someone adds a line to the body after the first read of the pull request"""

        def answer(self, args: list[str], stdin: str | None = None) -> tuple[int, str, str]:
            found = answer(args, stdin)
            if f"repos/{REPO}/pulls/{PULL}" in args:
                pull["body"] = f"{OLD_BODY}\n\nOne more line"
            return found

    world.replay = Edited(world.replay.state)
    assert "changed while it was checked" in said(world)


def test_3441_a_contradiction_is_said_and_stops_nothing(tmp_path: Path) -> None:
    """clearing it would edit the spec the maintainer approved, and void the answer"""
    names = spec_text().replace("Adds the `--dry-run` flag.", "Adds the `--dry-run` flag to `src/missing.py`.")
    world = pull_world(tmp_path, files={SPEC: names})
    shown = adopted(world, "--dry-run", tty=True).out
    assert shown.startswith(f"warning: {SPEC} names what origin/main") and "src/missing.py" in shown
    [warning] = adopted(world).json["warnings"]
    assert "src/missing.py" in warning and len(world.steps) == 1


def test_3441_a_dry_run_makes_the_checks_and_writes_nothing(tmp_path: Path) -> None:
    world = pull_world(tmp_path)
    shown = adopted(world, "--dry-run", tty=True).out
    assert shown.startswith(f"would write into {REPO}#{PULL}'s body:\n")
    assert "<!-- shipmill:item spec_for=#12 -->" in shown and world.steps == []
    assert adopted(world, "--dry-run").json["dry_run"] is True


def test_3441_the_body_is_edited_as_the_app(tmp_path: Path) -> None:
    world = pull_world(tmp_path)
    assert adopted(world).code == 0
    [write] = world.replay.writes
    assert write["token"] == APP_TOKEN
    assert write["body"] == {"body": item_marks.with_spec_for(OLD_BODY, REPO, ISSUE)}


# proves: S-171-3, S-171-34
def test_s171_34_an_edit_that_failed_is_made_by_the_next_run(tmp_path: Path) -> None:
    world = pull_world(tmp_path)
    world.fail(0, "gh: Validation Failed (HTTP 422)")
    failed = adopted(world)
    assert (failed.code, failed.codes) == (2, ["FAILED"]) and written(world) == OLD_BODY
    assert adopted(world).json["already"] is False
    assert item_marks.spec_for(written(world)) == (None, ISSUE)
