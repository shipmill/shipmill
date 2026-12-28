"""`shipmill spec open` (specs 053 and 171): what it pushes and writes, what it refuses, and what a second
run does. Each test runs the command in a scratch checkout whose origin is a bare repo on this machine,
GitHub answered by `write_world`"""

from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items import command_marks, item_marks, triage_text
from shipmill.domain.marks.agent_marker import BODY_LIMIT, PAIR
from shipmill.domain.reference import ItemRef
from shipmill.host.git import Git
from shipmill.ops.spec_open import PUSH_FIX, lowered
from shipmill.policy.private_file import PRIVATE_FILE

from . import items, triage_rules
from .conftest import POLICY
from .test_app import key_file
from .test_app_gh import WITH_APP
from .test_decider_token import APP_TOKEN
from .test_forge_writer import reach
from .test_specs import DECISIONS
from .write_world import BOT, NUMBER, REPO, Answered, World, with_origin

SPEC = "docs/specs/001-dry-run.md"
BRANCH = "spec/001-dry-run"
PULL = NUMBER + 1
URL = f"https://github.com/{REPO}/pull/{PULL}"
HOLD = f"On hold: the build waits on {REPO}#{PULL}, the spec PR."
SPEC_PAIR = items.pair(spec_for=f"#{NUMBER}")  # the `item spec_for=` pair that opens the body (spec 160)
SESSION = "0b9e6a52-3c1f-4d8e-9a7b-2f5c8d1e4a60"
GATE = {"SHIPMILL_GATE": "1", "SHIPMILL_SESSION": SESSION}
HAND = "Shipmill-Session: none\nShipmill-Origin: hand"
COMMENT = f"POST repos/{REPO}/issues/{NUMBER}/comments"
EVERY = ["CREATE pulls", COMMENT, COMMENT]  # the pull request, the verdict, the hold
LOG = "docs/decisions.md"
UNCHOSEN = f'{POLICY}\n[agents]\nprompt = "/t"\n'


def spec_text(status: str = "approved", serves: str | None = "G-1", title: str = "Dry run for the tool") -> str:
    head = [f"# S-001: {title}", "", f"status: {status}"]
    if serves is not None:
        head.append(f"serves: {serves}")
    body = [
        "## Problem",
        "",
        "Runs write files.",
        "",
        "## Behaviour",
        "",
        "Adds the `--dry-run` flag.",
        "",
        "## Acceptance criteria",
        "",
        "- S-001-1: tool run --dry-run writes nothing",
        "",
        "## Out of scope",
        "",
        "- Undo",
        "",
        "## Decisions relied on",
        "",
        "- D-2",
        "",
        "## Issues",
        "",
        "## Verification",
        "",
    ]
    return "\n".join([*head, "", *body])


def git(root: Path, *args: str) -> str:
    return Git(root).run(*args)


def on_origin(tmp_path: Path, spec: str | None = None, **kw: Any) -> World:
    """A checkout whose origin's main holds the decisions log; the spec is written but not committed, as
    `specs.py new` leaves it"""
    held = World.at(tmp_path, files={LOG: DECISIONS}, **kw)
    with_origin(held.root)
    write(held, SPEC, spec or spec_text())
    return held


def as_app(tmp_path: Path) -> World:
    held = on_origin(tmp_path, config=POLICY + WITH_APP)
    held.environ, held.reach = {"SHIPMILL_APP_KEY": str(key_file(tmp_path))}, reach()
    return held


@pytest.fixture
def world(tmp_path: Path) -> World:
    return on_origin(tmp_path)


def write(held: World, name: str, text: str) -> None:
    (held.root / name).parent.mkdir(parents=True, exist_ok=True)
    (held.root / name).write_text(text, encoding="utf-8")


def opened(
    held: World, *flags: str, path: str = SPEC, issue: str | None = "7", session: str | None = "none", **kw: Any
) -> Answered:
    """`spec open`, with --issue 7 and --session none unless given otherwise, None for a flag left out"""
    body, tty = kw.get("body"), kw.get("tty", False)
    words = [*flags]
    words += [] if issue is None else ["--issue", issue]
    words += [] if session is None else ["--session", session]
    if body is not None:
        (held.home / "body.md").write_text(body, encoding="utf-8")
        words += ["--body-file", str(held.home / "body.md")]
    return held.run("spec", "open", path, *words, tty=tty)


def pushed(held: World) -> str | None:
    """The spec branch's commit on origin"""
    return next(iter(git(held.root, "ls-remote", "--heads", "origin", BRANCH).split()), None)


def refused(held: World, *flags: str, **kw: Any) -> list[dict[str, Any]]:
    """The refusals of a run, which pushed nothing and wrote nothing"""
    before = git(held.root, "ls-remote", "origin")
    done = opened(held, *flags, **kw)
    assert (done.code, held.steps, done.err) == (2, [], "")
    assert git(held.root, "ls-remote", "origin") == before
    found = done.json["refusals"]
    assert isinstance(found, list)
    return found


def said(held: World, *flags: str, **kw: Any) -> str:
    """The one refusal's code and message"""
    [refusal] = refused(held, *flags, **kw)
    return f"{refusal['code']}: {refusal['message']}"


def body_of(held: World) -> str:
    found = held.replay.sent()[0]["body"]["body"]
    assert isinstance(found, str)
    return found


# --- S-053-1: a branch from origin's default branch, the pull request, the verdict, the URL ------


# proves: S-053-1, S-171-34, S-156-9
def test_s053_1_one_commit_on_origins_default_branch_a_pull_request_and_the_verdict(world: World) -> None:
    root = world.root
    base = git(root, "rev-parse", "origin/main").strip()
    before = git(root, "branch", "--show-current"), git(root, "status", "--porcelain")
    done = opened(world)
    pull = {"item": f"{REPO}#{NUMBER}", "pull": f"{REPO}#{PULL}", "url": URL, "already": False}
    assert done.json == {"ok": True, "command": "spec open", **pull}
    head = pushed(world)
    assert head is not None
    assert git(root, "rev-list", "--parents", "-n", "1", head).split() == [head, base]  # one commit on main
    changed = git(root, "diff-tree", "--no-commit-id", "--name-status", "-r", base, head).splitlines()
    assert changed == [f"A\t{SPEC}"]
    assert git(root, "log", "-1", "--format=%s", head).strip() == "Spec 001: dry run for the tool"
    assert world.steps == EVERY
    sent = world.replay.sent()[0]["body"]
    assert (sent["title"], sent["head"], sent["base"]) == ("Spec 001: Dry run for the tool", BRANCH, "main")
    assert sent["body"] == f"{SPEC_PAIR}\nSpec for #7\n\n{HAND}\n\n{PAIR}"
    assert item_marks.spec_for(sent["body"]) == (None, 7)  # the pair the readers read (spec 160)
    verdict, wait = world.bodies
    assert verdict.splitlines()[1].startswith("<!-- shipmill:verdict word=feature")  # spec 160: the pair opens it
    assert verdict.splitlines()[2].startswith("Triage: **feature**.")
    assert HOLD in verdict.splitlines()
    assert "implement" not in verdict.lower()  # triage_state.py reads the verdict from it
    # S-160-23: the hold is `shipmill wait`'s comment, its waits-on pair naming the spec pull request
    assert command_marks.waits_on(wait, REPO) == command_marks.WaitMark(ItemRef.parse(f"{REPO}#{PULL}"))
    # the working tree, the index, and the current branch stay as they were
    assert (git(root, "branch", "--show-current"), git(root, "status", "--porcelain")) == before


def test_s053_1_on_a_terminal_it_prints_the_url(world: World) -> None:
    assert opened(world, tty=True).out == f"{URL}\n"
    assert opened(world, tty=True).out == f"already open: {URL}\n"


def test_s053_1_the_commit_subject_lowercases_the_first_letter_but_not_an_acronym() -> None:
    assert lowered("Dry run for the tool") == "dry run for the tool"
    assert lowered("GitHub writes as the App") == "GitHub writes as the App"
    assert lowered("CLI flags") == "CLI flags"


# --- S-053-2: Serves, --body-file, and --with ----------------------------------------------------


@pytest.mark.parametrize(
    ("serves", "goals"),
    [("G-1", " Serves: G-1. "), ("G-1, G-3", " Serves: G-1, G-3. "), ("quality bar", " "), (None, " ")],
)
def test_s053_2_the_verdict_names_the_goals_the_spec_serves(tmp_path: Path, serves: str | None, goals: str) -> None:
    world = on_origin(tmp_path, spec_text(serves=serves))
    assert opened(world).code == 0
    assert world.bodies[0].splitlines()[2].startswith(f"Triage: **feature**.{goals}The behaviour")


def test_s053_2_a_serves_line_naming_no_goal_id_is_refused(tmp_path: Path) -> None:
    world = on_origin(tmp_path, spec_text(serves="the parser"))
    assert said(world).startswith("SPEC_UNREADY: ") and "'the parser'" in said(world)


def test_s053_2_body_file_follows_the_spec_for_line_and_with_paths_share_the_commit(world: World) -> None:
    write(world, LOG, DECISIONS + "\n## D-3: Dry runs\n")
    write(world, "run.sh", "true\n")
    (world.root / "run.sh").chmod(0o755)
    notes = "\n## Decisions for you\n\n- None\n"
    assert opened(world, "--with", LOG, "--with", "run.sh", body=notes).code == 0
    assert body_of(world) == f"{SPEC_PAIR}\nSpec for #7\n\n## Decisions for you\n\n- None\n\n{HAND}\n\n{PAIR}"
    changed = git(world.root, "diff", "--name-only", "origin/main", str(pushed(world))).split()
    assert sorted(changed) == [LOG, SPEC, "run.sh"]
    assert git(world.root, "rev-list", "--count", f"origin/main..{pushed(world)}").strip() == "1"
    assert git(world.root, "ls-tree", str(pushed(world)), "run.sh").startswith("100755 ")


def gain_on_origin(world: World, line: str) -> str:
    """origin's main gains a line in the decisions log after the working tree was made: the commit is
    pushed, and the checkout goes back to where it started; the new head"""
    root = world.root
    write(world, LOG, (root / LOG).read_text(encoding="utf-8") + line)
    git(root, "commit", "-q", "-am", "Gain a decision")
    git(root, "push", "-q", "origin", "main")
    head = git(root, "rev-parse", "HEAD").strip()
    git(root, "reset", "-q", "--hard", "HEAD~1")
    return head


def test_1623_a_file_main_changed_since_the_working_tree_was_made_is_refused(world: World) -> None:
    gain_on_origin(world, "\n## D-9: Landed since\n")
    write(world, LOG, DECISIONS + "\n## D-3: Dry runs\n")
    [refusal] = refused(world, "--with", LOG)
    assert refusal["code"] == "SPEC_UNREADY" and refusal["message"].startswith(f"{LOG} changed on main since")
    assert refusal["fix"] == "rebase onto main first"


def test_1623_a_spec_main_changed_since_the_working_tree_was_made_is_refused(world: World) -> None:
    root = world.root
    write(world, SPEC, spec_text(title="Another title"))
    git(root, "add", SPEC)
    git(root, "commit", "-q", "-m", "Spec")
    git(root, "push", "-q", "origin", "main")
    git(root, "reset", "-q", "--hard", "HEAD~1")
    write(world, SPEC, spec_text())
    assert said(world).startswith(f"SPEC_UNREADY: {SPEC} changed on main since the working tree's base")


def test_1623_a_working_tree_on_mains_head_opens_with_the_file_as_before(world: World) -> None:
    head = gain_on_origin(world, "\n## D-9: Landed since\n")
    git(world.root, "merge", "-q", "--ff-only", "origin/main")
    text = (world.root / LOG).read_text(encoding="utf-8") + "\n## D-3: Dry runs\n"
    write(world, LOG, text)
    assert opened(world, "--with", LOG).code == 0
    assert git(world.root, "rev-parse", f"{pushed(world)}^").strip() == head
    assert git(world.root, "show", f"{pushed(world)}:{LOG}") == text


@pytest.mark.parametrize("given", ["/etc/hosts", "../outside.md", ".git/config", "docs/missing.md", SPEC, "docs"])
def test_s053_2_a_with_path_that_isnt_a_file_of_the_repo_is_refused(world: World, given: str) -> None:
    assert said(world, "--with", given).startswith(f"BAD_ARGUMENTS: shipmill spec open is refused: --with {given}: ")


def test_s053_2_a_with_path_through_a_symlinked_folder_or_named_twice_is_refused(world: World) -> None:
    outside = world.home / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("not the repo's\n", encoding="utf-8")
    (world.root / "linked").symlink_to(outside)
    linked, twice = refused(world, "--with", "linked/secret.md", "--with", LOG, "--with", LOG)
    assert "--with linked/secret.md: there is no such file" in linked["message"]
    assert "in the commit already" in twice["message"]


def test_a_spec_that_reads_the_same_on_the_default_branch_opens_nothing(world: World) -> None:
    git(world.root, "add", SPEC)
    git(world.root, "commit", "-q", "-m", "Spec")
    git(world.root, "push", "-q", "origin", "main")
    assert "the pull request would change nothing" in said(world)
    noted, unchanged = refused(world, session=None)  # git's failure hides no rule broken before it
    assert (noted["code"], unchanged["code"]) == ("ORIGIN_SESSION", "FAILED")


def test_a_body_file_with_a_marker_or_too_long_is_refused(world: World) -> None:
    assert said(world, body=f"Text\n\n{PAIR}\n").startswith("RECORD_MARKER: ")
    assert said(world, body="x" * BODY_LIMIT).startswith("TOO_LONG: ")


# --- S-053-3 and S-053-4: the feature issue ------------------------------------------------------


def test_s053_3_without_issue_it_exits_2_naming_issue_and_reads_no_github(world: World) -> None:
    message = said(world, issue=None)
    assert message.startswith("SPEC_NO_ISSUE: ") and "--issue" in message and "feature issue" in message
    assert world.replay.state["calls"] == []


@pytest.mark.parametrize(
    ("state", "pull", "why"),
    [
        ("closed", False, f"ITEM_CLOSED: {REPO}#7 is closed"),
        ("open", True, f"NOT_THIS_KIND: {REPO}#7 is a pull request"),
        ("closed", True, f"NOT_THIS_KIND: {REPO}#7 is a pull request"),
    ],
)
def test_s053_4_issue_must_be_an_open_issue_of_the_repo(tmp_path: Path, state: str, pull: bool, why: str) -> None:
    assert said(on_origin(tmp_path, state=state, pull=pull)).startswith(why)


def test_s053_4_an_issue_that_cant_be_read_is_refused(world: World) -> None:
    assert said(world, issue="99").startswith("FAILED: #99, the spec's feature issue, can't be read")


# --- S-053-5: the path, specs.py check, and the status --------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "docs/specs/01-dry-run.md",
        "docs/specs/001-Dry-run.md",
        "docs/specs/001_dry_run.md",
        "specs/001-dry-run.md",
        "./docs/specs/001-dry-run.md",
        "/docs/specs/001-dry-run.md",
        "docs/specs/001-dry-run.txt",
    ],
)
def test_s053_5_a_path_not_shaped_docs_specs_nnn_slug_is_refused(world: World, path: str) -> None:
    assert "docs/specs/NNN-<slug>.md" in said(world, path=path)


def test_s053_5_a_missing_or_symlinked_spec_file_is_refused(world: World) -> None:
    assert "no spec file at docs/specs/002-gone.md" in said(world, path="docs/specs/002-gone.md")
    (world.root / SPEC).rename(world.home / "spec.md")
    (world.root / SPEC).symlink_to(world.home / "spec.md")
    assert f"no spec file at {SPEC}" in said(world)


def test_s053_5_a_spec_failing_specs_py_check_is_refused_with_its_messages(tmp_path: Path) -> None:
    message = said(on_origin(tmp_path, spec_text().replace("## Out of scope\n\n- Undo\n\n", "")))
    assert message.startswith("SPEC_UNREADY: the specs don't pass specs.py check:\n")
    assert f"{SPEC}:1: missing the section 'Out of scope'" in message


@pytest.mark.parametrize("status", ["draft", "built"])
def test_s053_5_a_spec_not_approved_is_refused(tmp_path: Path, status: str) -> None:
    text = spec_text(status=status)
    if status == "built":
        text = text.replace("## Issues\n", "## Issues\n\n- o/r#12: S-001-1\n").replace(
            "## Verification\n", "## Verification\n\n- S-001-1: ran it, nothing written\n"
        )
    assert said(on_origin(tmp_path, text)).startswith(f"SPEC_UNREADY: {SPEC} is {status}, and a spec pull request")


# proves: S-171-2, S-171-34
def test_s171_34_every_broken_rule_is_in_one_refusal(tmp_path: Path) -> None:
    world = on_origin(tmp_path, spec_text(status="draft"), state="closed")
    found = refused(world, "--with", "gone.md", session=None, body="Shipmill-Origin: hand\n")
    codes = ["ORIGIN_SESSION", "RECORD_MARKER", "ITEM_CLOSED", "BAD_ARGUMENTS", "SPEC_UNREADY"]
    assert [refusal["code"] for refusal in found] == codes


# --- S-053-6: the branch exists on origin --------------------------------------------------------


def test_s053_6_a_spec_branch_on_origin_is_refused_and_left_alone(world: World) -> None:
    git(world.root, "push", "-q", "origin", f"main:refs/heads/{BRANCH}")
    assert said(world).startswith(f"BRANCH_TAKEN: origin already has the branch {BRANCH}")


@pytest.mark.parametrize("change", ["content", "message", "another file", "two commits"])
def test_s053_6_a_branch_that_isnt_an_earlier_runs_is_refused(world: World, change: str) -> None:
    """An earlier run pushed one commit with this message that holds these files alone, as they read now"""
    root = world.root
    git(root, "switch", "-q", "-c", "other")
    if change == "content":
        write(world, SPEC, spec_text().replace("- Undo", "- Redo"))
    if change == "another file":
        write(world, "extra.md", "Extra\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "Spec 001: other" if change == "message" else "Spec 001: dry run for the tool")
    if change == "two commits":
        git(root, "commit", "-q", "--allow-empty", "-m", "Spec 001: dry run for the tool")
    git(root, "push", "-q", "origin", f"other:refs/heads/{BRANCH}")
    git(root, "switch", "-q", "main")
    write(world, SPEC, spec_text())
    assert said(world).startswith("BRANCH_TAKEN: ")


# --- a second run, and a write that fails --------------------------------------------------------


# proves: S-171-3, S-171-34
def test_s171_34_a_second_run_writes_nothing_and_says_already(world: World) -> None:
    opened(world)
    head = pushed(world)
    again = opened(world)
    assert (again.code, again.json["already"], again.json["url"]) == (0, True, URL)
    assert (world.steps, pushed(world)) == (EVERY, head)


# proves: S-171-3, S-171-34
@pytest.mark.parametrize("at", [0, 1, 2])
@pytest.mark.parametrize("landed", [False, True])
def test_s171_34_a_run_after_a_write_that_failed_finishes_and_repeats_nothing(
    world: World, at: int, landed: bool
) -> None:
    world.fail(at, "gh: HTTP 502", landed=landed)
    first = opened(world)
    if first.code:
        assert first.codes == ["FAILED"] and "run the same command again" in first.json["refusals"][0]["fix"]
        assert len(first.json["written"]) == at
    assert opened(world).code == 0
    kept = world.replay.state["items"]
    assert (sorted(kept), len(world.bodies)) == (["7", "8"], 2)
    assert HOLD in world.bodies[0] and world.bodies[1].startswith(f"Waits on #{PULL}.")


# proves: S-171-3, S-171-34
def test_s171_34_the_gates_next_session_finishes_the_run_of_one_that_failed(world: World) -> None:
    """The same command under another session's id; the pull request keeps the id of the one that opened it"""
    world.environ = dict(GATE)
    world.fail(1)
    assert opened(world, session=None).codes == ["FAILED"]
    first = body_of(world)
    assert f"Shipmill-Session: {SESSION}" in first
    world.environ = GATE | {"SHIPMILL_SESSION": SESSION.replace("0b9e", "1c8d")}
    assert opened(world, session=None).code == 0
    assert (body_of(world), len(world.bodies), world.steps) == (first, 2, ["CREATE pulls", COMMENT, COMMENT, COMMENT])


def test_s171_34_a_run_with_another_text_is_refused_with_a_fix_that_ends_it(world: World) -> None:
    opened(world, body="One text.")
    done = opened(world, body="Another text.")
    [refusal] = done.json["refusals"]
    assert (done.code, world.steps) == (2, EVERY)
    assert f"already has an open pull request into main with another title or text: {URL}" in refusal["message"]
    assert "carries no verdict" not in refusal["message"]
    assert refusal["fix"] == "edit that pull request, or close it and run this again"


def test_s171_34_a_create_that_fails_says_the_branch_is_pushed(world: World) -> None:
    world.fail(0, "gh: HTTP 502")
    message = opened(world).json["refusals"][0]["message"]
    assert f"the branch {BRANCH} is pushed, and #7 carries no verdict" in message
    assert pushed(world) is not None


def test_s171_34_a_comment_a_person_pasted_is_no_record_of_the_verdict(world: World) -> None:
    opened(world)
    verdict = world.item["comments"][0]
    verdict["user"] = {"login": "amy", "type": "User"}
    assert opened(world).json["already"] is False
    assert world.steps == [*EVERY, COMMENT]


# --- S-053-7: every write through the App, as `shipmill gh` writes ---------------------------------


def test_s053_7_every_write_runs_as_the_app_with_the_marker(tmp_path: Path) -> None:
    world = as_app(tmp_path)
    assert opened(world).code == 0
    assert [write["token"] for write in world.replay.writes] == [APP_TOKEN] * 3
    for body in (body_of(world), *(write["body"]["body"] for write in world.replay.sent()[1:])):
        assert body.endswith(f"\n\n{PAIR}")  # D-62


def test_s053_7_without_the_apps_key_it_exits_2_before_any_push(tmp_path: Path) -> None:
    world = on_origin(tmp_path, config=POLICY + WITH_APP)
    assert "no App private key at" in said(world)
    assert world.replay.state["calls"] == []


def test_s053_7_identity_host_writes_as_the_host(world: World) -> None:
    assert opened(world).code == 0
    assert [write["token"] for write in world.replay.writes] == [None] * 3


def test_s082_5_identity_none_is_the_owners_choice(tmp_path: Path) -> None:
    [refusal] = refused(on_origin(tmp_path, config=UNCHOSEN + 'identity = "none"\n'))
    assert 'identity = "none"' in f"{refusal['message']} {refusal['fix']}"


def test_s082_5_not_chosen_names_the_choices_and_no_one_call(tmp_path: Path) -> None:
    [refusal] = refused(on_origin(tmp_path, config=UNCHOSEN))
    whole = f"{refusal['message']}\n{refusal['fix']}"
    assert "sets no [agents] app_id" in whole and "/shipmill:shipmill-setup" in whole
    assert "--as-host" not in whole


# --- S-081-12: the leak check --------------------------------------------------------------------


def with_term(world: World) -> None:
    path = world.home / PRIVATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('terms = ["Acme Rocket"]\n', encoding="utf-8")
    path.chmod(0o600)


def test_s081_12_a_leak_in_the_body_file_is_refused_and_not_quoted(world: World) -> None:
    with_term(world)
    message = said(world, body="Context.\n\nFor acme rocket.\n")
    assert message.startswith("LEAK: ") and "term in the body file" in message
    assert "acme" not in message.lower()


def test_s081_12_a_leak_in_the_commit_is_refused_before_the_push(world: World) -> None:
    with_term(world)
    write(world, SPEC, spec_text().replace("Runs write files.", "Runs write Acme Rocket files."))
    [refusal] = refused(world)
    assert refusal["code"] == "LEAK" and f"{SPEC}" in refusal["message"]
    assert refusal["fix"] == PUSH_FIX and "Acme" not in refusal["message"]


def test_s081_12_a_clean_body_and_commit_go_on(world: World) -> None:
    with_term(world)
    assert opened(world, body="Context.\n").code == 0


# --- S-119-5: the pull request carries its origin lines ------------------------------------------


@pytest.mark.parametrize(
    ("given", "environ", "lines"),
    [
        (SESSION, {}, f"Shipmill-Session: {SESSION}\nShipmill-Origin: steered"),
        (SESSION.upper(), {}, f"Shipmill-Session: {SESSION}\nShipmill-Origin: steered"),
        ("none", {}, HAND),
        (None, GATE, f"Shipmill-Session: {SESSION}\nShipmill-Origin: gate"),
        (None, {"SHIPMILL_GATE": "1"}, "Shipmill-Session: none\nShipmill-Origin: gate"),
    ],
)
def test_s119_5_the_origin_lines_are_the_bodys_last_paragraph(
    world: World, given: str | None, environ: dict[str, str], lines: str
) -> None:
    world.environ |= environ
    assert opened(world, session=given, body="## Decisions for you\n\n- None\n").code == 0
    whole = [f"{SPEC_PAIR}\nSpec for #7", "## Decisions for you", "- None", lines, PAIR]
    assert body_of(world).split("\n\n") == whole


@pytest.mark.parametrize(
    ("given", "environ", "why"),
    [
        (None, {}, "it needs --session outside a session shipmill gate started"),
        (SESSION, GATE, "--session is given in a session shipmill gate started"),
        ("me", {}, "--session 'me' is no session id"),
        ("None", {}, "--session 'None' is no session id"),
        (None, GATE | {"SHIPMILL_SESSION": "abc"}, "SHIPMILL_SESSION is 'abc', no session id"),
    ],
)
def test_s119_5_a_missing_or_misplaced_session_is_refused(
    world: World, given: str | None, environ: dict[str, str], why: str
) -> None:
    world.environ |= environ
    assert said(world, session=given).startswith(f"ORIGIN_SESSION: shipmill spec open is refused: {why}")


def test_s119_5_a_body_file_carrying_an_origin_line_is_refused(world: World) -> None:
    message = said(world, body="Notes\n\nShipmill-Origin: hand\n")
    assert message.startswith("RECORD_MARKER: ") and "`Shipmill-Origin:` line" in message


# --- S-053-8: triage_state.py holds the feature issue on the spec pull request ---------------------


def test_s053_8_the_feature_issue_reads_blocked_until_the_spec_pull_request_merges(world: World) -> None:
    opened(world)
    verdict, hold = world.bodies
    # as the App writes them: the hold's waits-on pair counts from the --bot-login (#2478, S-160-23)
    app = {"author": {"__typename": "Bot", "login": BOT.removesuffix("[bot]")}, "authorAssociation": "NONE"}
    posts = [("2026-11-02T10:00:00Z", verdict), ("2026-11-02T10:00:01Z", hold)]
    item = {
        "number": 7,
        "body": "Add a dry run.",
        "labels": {"nodes": []},
        "comments": {"nodes": [{"createdAt": at, "body": body, **app} for at, body in posts]},
        "timelineItems": {"nodes": []},
    }
    owner, name = REPO.split("/")
    ref = (owner, name, PULL)
    assert triage_text.upstream_refs(item, (owner, name), None) == [ref]  # the spec pull request alone, never #7 itself
    for state, expected in (("OPEN", "BLOCKED"), ("MERGED", "UNBLOCKED")):
        found = triage_rules.classify_open(item, "Triage:", "postponed", {ref: state}, None, (owner, name), BOT)
        assert found == (expected, f"{REPO}#{PULL}:{state.lower()}")
