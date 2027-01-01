"""Spec 122, points (a) and (e): an accepting answer carries over main's change and pins moved to
the base's plugin version (S-122-1 to S-122-3), and a spec's asks lift while the spec's change is
the same (S-122-10, S-122-11), end to end through pr_gate.py with test_pr_gate.py's stand-in gh
and uvx on PATH"""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.gate.patch import pin_pair
from shipmill.host.child import child
from shipmill.host.same_change import pins_moved
from shipmill.ops.gate_answer import NO_HEAD

from . import gate_command as gate
from . import questions
from .test_allowed_files import answered as answer_gate
from .test_allowed_files import verdict
from .test_pr_gate import (
    APPROVED_SPEC,
    CHANGES_BEHAVIOUR,
    DIRECTION,
    ISSUE_BODIES,
    REVIEW,
    SPEC,
    asked,
    at,
    checkout,
    classify_as,
    comment,
    committed,
    git,
    headed,
    protected,
    thread,
)

CONFIG = ".github/shipmill.toml"
AGENTS = '[agents]\nprompt = "/t"\n'
OLD, NEW = "0.240.0", "0.241.0"
PIN_LINE = 'command = "uvx shipmill=={version} status"\n'
OURS = AGENTS + '\n[[version_lines]]\nname = "status"\n' + PIN_LINE  # the pull request's change to the config
SECURITY = {"zone": "security", "level": "ask", "reason": f"{CONFIG} changes [[version_lines]]"}
SECURITY_ASK = f"  needs-decision: security: {SECURITY['reason']}"
SHARED = "src/shared.py"


def plugin(version: str | None) -> str:
    """.claude-plugin/plugin.json naming version, or none"""
    return json.dumps({"name": "shipmill"} | ({"version": version} if version is not None else {})) + "\n"


def drifted(
    tmp_path: Path,
    ours: dict[str, str],
    later: dict[str, str],
    mains: dict[str, str] | None = None,
    base: dict[str, str] | None = None,
) -> tuple[Path, str, str]:
    """A checkout whose main holds the direction, a REVIEW.md protecting src/land.py, [agents],
    and the plugin at OLD; the pull request's commit of ours, the answered head; a release on main
    after it moving the plugin to NEW (mains instead when given) with a note; and the pull request
    rebased onto main with later's files, the judged head"""
    files = {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, CONFIG: AGENTS, SHARED: "x = 1\n"}
    work = checkout(tmp_path, files | {".claude-plugin/plugin.json": plugin(OLD)} | (base or {}))
    for where in (work, tmp_path / "origin"):
        git(where, "config", "user.email", "t@example.com")
        git(where, "config", "user.name", "t")
    git(work, "switch", "-q", "-c", "feat", "origin/main")
    answered = committed(work, ours, "Change")
    release = {".claude-plugin/plugin.json": plugin(NEW)} if mains is None else mains
    committed(tmp_path / "origin", {**release, "NOTES.txt": "released\n"}, "Release")
    git(work, "fetch", "-q", "origin")
    git(work, "switch", "-q", "-c", "rebased", "origin/main")
    head = committed(work, {**ours, **later}, "Change")
    return work, answered, head


def zoned(answered: str, zone: str | None) -> dict[str, Any]:
    """The App's question asked at answered, its needs-decision marker naming zone"""
    question = asked(head=answered)
    if zone is None:
        return question
    return {**question, "body": questions.question(zone=zone, head=answered)}


def judged(
    tmp_path: Path,
    work: Path,
    answered: str,
    head: str,
    zones: list[dict[str, str]] | None = None,
    zone: str | None = None,
    **kw: Any,
) -> tuple[int, list[str]]:
    """The gate on #7 at head, the agent's pull request, its question asked at answered in zone
    and answered 1; classify gives zones (default: the security ask)"""
    classify_as(tmp_path, {7: [SECURITY] if zones is None else zones})
    files = tuple(git(work, "diff", "--name-only", "origin/main...HEAD").split())
    data = headed(head, ((head, at(13)),), files=files, **kw)
    proc = protected(tmp_path, work, data, thread(zoned(answered, zone), comment("1", at(12))))
    assert f" head={head} " in proc.stdout.splitlines()[0], proc.stdout + proc.stderr
    return proc.returncode, proc.stdout.splitlines()[1:]


def pins(answered: str, version: str = NEW) -> str:
    return f"  accepted: answer carried over from {answered[:7]}: only main's changes and pins moved to {version} since"


def differs(answered: str) -> str:
    return f"  needs-decision: answered at {answered[:7]}, and the change differs since"


def same_asked(answered: str) -> str:
    return f"  accepted: answer carried over from {answered[:7]}: the asked files' own change is the same"


# S-122-1


def test_s122_1_a_security_answer_carries_over_a_pin_moved_to_the_plugin_version(tmp_path: Path) -> None:
    """#2011, #2257: the rebase after a release moved the pull request's own pin to the release"""
    work, answered, head = drifted(tmp_path, {CONFIG: OURS.format(version=OLD)}, {CONFIG: OURS.format(version=NEW)})
    assert judged(tmp_path, work, answered, head) == (0, [pins(answered)])


def test_s122_1_a_pin_moved_beside_main_resolving_a_conflict_carries_too(tmp_path: Path) -> None:
    """main changed the same file the pull request changes, and its own pin moved with the release"""
    base = {SHARED: "x = 1\n"}
    mains = {".claude-plugin/plugin.json": plugin(NEW), SHARED: "x = 1\nw = 4\n"}
    ours = {CONFIG: OURS.format(version=OLD), SHARED: "x = 1\nz = 3\n"}
    later = {CONFIG: OURS.format(version=NEW), SHARED: "x = 1\nw = 4\nz = 3\n"}
    work, answered, head = drifted(tmp_path, ours, later, mains, base)
    assert judged(tmp_path, work, answered, head) == (0, [pins(answered)])


# S-122-2


TABLES = OURS.format(version=OLD) + '\n[land]\nqueue = "ci"\n'


@pytest.mark.parametrize(
    ("ours", "later"),
    [
        pytest.param(OURS.format(version=OLD), OURS.format(version="0.239.0"), id="a pin moved to another version"),
        pytest.param(
            OURS.format(version=OLD),
            OURS.format(version=NEW).replace(" status", " status --json"),
            id="the pinned line differs in another character",
        ),
        pytest.param(
            OURS.format(version=OLD),
            OURS.format(version=NEW) + 'note = "more"\n',
            id="another line of its own in the config",
        ),
        pytest.param(
            TABLES,
            TABLES.replace(PIN_LINE.format(version=OLD), "") + PIN_LINE.format(version=NEW),
            id="the pinned line moved under another table",
        ),
        pytest.param(
            OURS.format(version=OLD) + "a = 1\nb = 2\n",
            OURS.format(version=NEW) + "b = 2\na = 1\n",
            id="a line moved within its file",
        ),
    ],
)
def test_s122_2_any_other_change_since_the_answer_asks_again(tmp_path: Path, ours: str, later: str) -> None:
    work, answered, head = drifted(tmp_path, {CONFIG: ours}, {CONFIG: later})
    assert judged(tmp_path, work, answered, head) == (5, [SECURITY_ASK, differs(answered)])


@pytest.mark.parametrize(
    "release",
    [
        pytest.param(plugin(None), id="a plugin.json that names no version"),
        pytest.param("not json\n", id="a plugin.json that doesn't parse"),
    ],
)
def test_s122_2_a_base_with_no_plugin_version_carries_nothing(tmp_path: Path, release: str) -> None:
    mains = {".claude-plugin/plugin.json": release}
    work, answered, head = drifted(
        tmp_path, {CONFIG: OURS.format(version=OLD)}, {CONFIG: OURS.format(version=NEW)}, mains
    )
    assert judged(tmp_path, work, answered, head) == (5, [SECURITY_ASK, differs(answered)])


def test_s122_2_a_base_without_plugin_json_carries_nothing(tmp_path: Path) -> None:
    work, answered, head = drifted(
        tmp_path, {CONFIG: OURS.format(version=OLD)}, {CONFIG: OURS.format(version=NEW)}, {"NOTES.txt": "x\n"}
    )
    git(tmp_path / "origin", "rm", "-q", ".claude-plugin/plugin.json")
    git(tmp_path / "origin", "commit", "-q", "-m", "Drop the plugin")
    git(work, "fetch", "-q", "origin")
    git(work, "switch", "-q", "-c", "again", "origin/main")
    head = committed(work, {CONFIG: OURS.format(version=NEW)}, "Change")
    assert judged(tmp_path, work, answered, head) == (5, [SECURITY_ASK, differs(answered)])


def test_s122_2_a_binary_file_or_a_failing_git_read_carries_nothing(tmp_path: Path) -> None:
    work, answered, head = drifted(tmp_path, {CONFIG: OURS.format(version=OLD)}, {CONFIG: OURS.format(version=NEW)})
    assert pins_moved(str(work), "origin/main", answered, head, ()) == NEW
    assert pins_moved(str(work), "origin/main", "0" * 40, head, ()) is None
    assert pins_moved(str(work), "origin/nowhere", answered, head, ()) is None
    (work / "logo.bin").write_bytes(b"\x00\x01\x02")
    git(work, "add", "logo.bin")
    git(work, "commit", "-q", "-m", "Logo")
    binary = git(work, "rev-parse", "HEAD").strip()
    assert pins_moved(str(work), "origin/main", answered, binary, ()) is None
    assert judged(tmp_path, work, answered, binary) == (5, [SECURITY_ASK, differs(answered)])


def test_s122_2_a_question_naming_no_head_carries_nothing(tmp_path: Path) -> None:
    work, answered, head = drifted(tmp_path, {CONFIG: OURS.format(version=OLD)}, {CONFIG: OURS.format(version=NEW)})
    classify_as(tmp_path, {7: [SECURITY]})
    data = headed(head, ((head, at(13)),), files=(CONFIG,))
    proc = protected(tmp_path, work, data, thread(asked(head=None), comment("1", at(12))))
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [SECURITY_ASK, f"  needs-decision: {NO_HEAD}"]


@pytest.mark.parametrize(
    ("old", "new", "pair"),
    [
        pytest.param(b"run uvx shipmill==0.240.0 x", b"run uvx shipmill==0.241.0 x", True, id="a pin moved"),
        pytest.param(b"run uvx shipmill==0.241.0 x", b"run uvx shipmill==0.241.0 x", False, id="no version moved"),
        pytest.param(b"uvx shipmill==0.240.0 uvx shipmill==0.1", b"uvx shipmill==0.241.0", False, id="fewer pins"),
        pytest.param(b"a uvx shipmill==0.240.0", b"b uvx shipmill==0.241.0", False, id="another character"),
        pytest.param(b"x = 1", b"x = 2", False, id="no pin"),
        pytest.param(
            b"uvx shipmill==0.240.0 && uvx shipmill==0.240.0",
            b"uvx shipmill==0.241.0 && uvx shipmill==0.240.0",
            False,
            id="a pin left at another version",
        ),
    ],
)
def test_s122_2_a_pin_pair_moves_only_pins_and_only_to_the_plugin_version(old: bytes, new: bytes, pair: bool) -> None:
    assert pin_pair(old, new, NEW.encode()) is pair


# S-122-3


def test_s122_3_a_protected_ask_and_a_files_line_carry_over_the_moved_pin(tmp_path: Path) -> None:
    """without [agents], a REVIEW.md Protected areas glob asks; the pin is in the protected file,
    and the file outside the issue's allowance changed by its pin alone"""
    ours = {"src/land.py": 'TOOL = "uvx shipmill==0.240.0"\n', "src/b.py": "# uvx shipmill==0.240.0\n"}
    later = {"src/land.py": 'TOOL = "uvx shipmill==0.241.0"\n', "src/b.py": "# uvx shipmill==0.241.0\n"}
    work, answered, head = drifted(tmp_path, ours, later, base={CONFIG: ""})
    data = headed(head, ((head, at(13)),), body=ISSUE_BODIES[1], files=("src/land.py", "src/b.py"))
    pr_thread = thread(asked(head=answered), comment("1", at(12)))
    proc = answer_gate(tmp_path, data, pr_thread, thread(verdict("src/land.py")), work)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [pins(answered)], proc.stdout


@pytest.mark.parametrize(
    "zone", ["protected", "direction", "decision-policy", "contract-change", "deploy-step", "area-record", "unknown"]
)
def test_s122_3_every_ask_zone_carries_over(tmp_path: Path, zone: str) -> None:
    work, answered, head = drifted(tmp_path, {CONFIG: OURS.format(version=OLD)}, {CONFIG: OURS.format(version=NEW)})
    asks = [SECURITY, {"zone": zone, "level": "ask", "reason": "x"}]
    assert judged(tmp_path, work, answered, head, asks) == (0, [pins(answered)])


def test_s122_3_a_never_zone_stays_maintainer_only(tmp_path: Path) -> None:
    work, answered, head = drifted(tmp_path, {CONFIG: OURS.format(version=OLD)}, {CONFIG: OURS.format(version=NEW)})
    never = {"zone": "direction", "level": "never", "reason": "only the maintainer"}
    code, lines = judged(tmp_path, work, answered, head, [SECURITY, never])
    assert code == gate.MAINTAINER_ONLY
    assert "  maintainer-only: direction: only the maintainer" in lines


def test_s122_3_an_approved_spec_that_fails_same_approval_asks_again(tmp_path: Path) -> None:
    """the pull request edits the approved spec and carries a pin in another file: the pin moved
    alone carries the answer, and the spec's edit changed too asks again"""
    edit = APPROVED_SPEC.replace("each release.\n", "each release, archived repos aside.\n")
    pinned = {"src/b.py": "# uvx shipmill==0.240.0\n"}
    moved = {"src/b.py": "# uvx shipmill==0.241.0\n"}
    work, answered, head = drifted(tmp_path, {SPEC: edit, **pinned}, {SPEC: edit, **moved}, base={SPEC: APPROVED_SPEC})
    assert judged(tmp_path, work, answered, head, []) == (0, [pins(answered)])
    git(work, "switch", "-q", "-c", "edited", "origin/main")
    other = committed(work, {SPEC: edit.replace("archived repos", "forks"), **moved}, "Change")
    assert judged(tmp_path, work, answered, other, []) == (5, [CHANGES_BEHAVIOUR, differs(answered)])


# S-122-10


DRAFT = APPROVED_SPEC.replace("status: approved", "status: draft")
APPROVAL = {"zone": "scope", "level": "ask", "reason": f"{SPEC}'s status line becomes approved"}
APPROVAL_ASK = f"  needs-decision: scope: {APPROVAL['reason']}"


def spec_moved(tmp_path: Path, base_spec: str, ours: str, later: str) -> tuple[Path, str, str]:
    """The answered head changes the spec to ours; the judged head, a commit after it, changes the
    spec to later and adds a file of its own, so no other rule carries the answer"""
    work = checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, CONFIG: AGENTS, SPEC: base_spec})
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "t")
    git(work, "switch", "-q", "-c", "feat", "origin/main")
    answered = committed(work, {SPEC: ours}, "Spec")
    head = committed(work, {SPEC: later, "src/other.py": "o = 1\n"}, "More")
    return work, answered, head


@pytest.mark.parametrize(
    "later",
    [
        pytest.param(APPROVED_SPEC, id="the same spec"),
        pytest.param(APPROVED_SPEC.replace("A digest is posted", "A digest is\nposted"), id="rewrapped"),
    ],
)
def test_s122_10_a_spec_approval_lifts_while_the_spec_is_the_same(tmp_path: Path, later: str) -> None:
    work, answered, head = spec_moved(tmp_path, DRAFT, APPROVED_SPEC, later)
    assert judged(tmp_path, work, answered, head, [APPROVAL], "scope") == (0, [same_asked(answered)])


def test_s122_10_a_spec_approval_whose_spec_changed_asks_again(tmp_path: Path) -> None:
    later = APPROVED_SPEC.replace("each release.\n", "each tagged release.\n")
    work, answered, head = spec_moved(tmp_path, DRAFT, APPROVED_SPEC, later)
    assert judged(tmp_path, work, answered, head, [APPROVAL], "scope") == (5, [APPROVAL_ASK, differs(answered)])


def test_s122_10_an_approval_the_answered_head_didnt_hold_asks_again(tmp_path: Path) -> None:
    """the answer was to another question: the spec read draft at the answered head"""
    work, answered, head = spec_moved(tmp_path, DRAFT.replace("each release", "each run"), DRAFT, APPROVED_SPEC)
    assert judged(tmp_path, work, answered, head, [APPROVAL], "scope") == (5, [APPROVAL_ASK, differs(answered)])


@pytest.mark.parametrize("zone", [None, "security"])
def test_s122_10_an_answer_to_another_question_approves_no_spec(tmp_path: Path, zone: str | None) -> None:
    """the question at the answered head asked in another zone, or named none: the scope ask at
    the judged head, such as one whose work is no longer accepted, was never answered"""
    work, answered, head = spec_moved(tmp_path, DRAFT, APPROVED_SPEC, APPROVED_SPEC)
    assert judged(tmp_path, work, answered, head, [APPROVAL], zone) == (5, [APPROVAL_ASK, differs(answered)])


def test_s122_10_a_departure_from_an_approved_spec_lifts_while_it_is_the_same(tmp_path: Path) -> None:
    edit = APPROVED_SPEC.replace("each release.\n", "each release, archived repos aside.\n")
    work, answered, head = spec_moved(tmp_path, APPROVED_SPEC, edit, edit)
    assert judged(tmp_path, work, answered, head, []) == (0, [same_asked(answered)])
    again = edit.replace("archived repos aside", "forks aside")
    head = committed(work, {SPEC: again}, "Again")
    assert judged(tmp_path, work, answered, head, []) == (5, [CHANGES_BEHAVIOUR, differs(answered)])


def test_s122_10_another_ask_left_keeps_the_answered_at_line(tmp_path: Path) -> None:
    work, answered, head = spec_moved(tmp_path, DRAFT, APPROVED_SPEC, APPROVED_SPEC)
    assert judged(tmp_path, work, answered, head, [APPROVAL, SECURITY], "scope") == (
        5,
        [SECURITY_ASK, differs(answered)],
    )


# S-122-11


CRITERION = "- S-054-1: a digest is posted with each release\n"


def same_approval(work: Path, answered: str, head: str) -> subprocess.CompletedProcess[str]:
    cmd = [*child("spec", "same-approval"), "--base", "origin/main", SPEC, answered, head]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=work)


def renumbered(tmp_path: Path, mains: str, ours: str, later: str) -> tuple[Path, str, str]:
    """The answered head adds ours's criterion; main adds mains's since; the judged head is the
    pull request redone on main with later"""
    work = checkout(tmp_path, {SPEC: DRAFT})
    for where in (work, tmp_path / "origin"):
        git(where, "config", "user.email", "t@example.com")
        git(where, "config", "user.name", "t")
    git(work, "switch", "-q", "-c", "feat", "origin/main")
    answered = committed(work, {SPEC: DRAFT.replace(CRITERION, CRITERION + ours)}, "Spec")
    committed(tmp_path / "origin", {SPEC: DRAFT.replace(CRITERION, CRITERION + mains), "NOTES.txt": "x\n"}, "Main")
    git(work, "fetch", "-q", "origin")
    git(work, "switch", "-q", "-c", "rebased", "origin/main")
    head = committed(work, {SPEC: DRAFT.replace(CRITERION, CRITERION + mains + later)}, "Spec")
    return work, answered, head


# proves: S-177-20
def test_s122_11_a_criterion_the_base_forced_to_the_next_id_reads_as_format(tmp_path: Path) -> None:
    """#2113: S-091-13 was taken on main, and the pull request's criterion became S-091-14"""
    work, answered, head = renumbered(
        tmp_path,
        "- S-054-2: main's own\n",
        "- S-054-2: archived repos get none\n",
        "- S-054-3: archived repos get none\n",
    )
    proc = same_approval(work, answered, head)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_s122_11_a_renumbered_criterion_whose_text_differs_asks(tmp_path: Path) -> None:
    work, answered, head = renumbered(
        tmp_path, "- S-054-2: main's own\n", "- S-054-2: archived repos get none\n", "- S-054-3: forks get none\n"
    )
    assert same_approval(work, answered, head).returncode == 1


def test_s122_11_a_renumbering_the_base_didnt_force_asks(tmp_path: Path) -> None:
    """main added no S-054-2: the pull request moved its own criterion"""
    work, answered, head = renumbered(
        tmp_path, "", "- S-054-2: archived repos get none\n", "- S-054-3: archived repos get none\n"
    )
    assert same_approval(work, answered, head).returncode == 1


PAIR = "- S-054-2: archived repos get none\n- S-054-3: forks get none\n"


def test_s122_11_a_pair_moved_with_only_the_first_forced_reads_as_format(tmp_path: Path) -> None:
    """#3963: main took S-054-2 alone, and sibling pull requests the next ids, so the pair moved to 4 and 5"""
    work, answered, head = renumbered(
        tmp_path,
        "- S-054-2: main's own\n",
        PAIR,
        "- S-054-4: archived repos get none\n- S-054-5: forks get none\n",
    )
    proc = same_approval(work, answered, head)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_s122_11_a_pair_moved_with_none_forced_asks(tmp_path: Path) -> None:
    work, answered, head = renumbered(
        tmp_path, "", PAIR, "- S-054-4: archived repos get none\n- S-054-5: forks get none\n"
    )
    assert same_approval(work, answered, head).returncode == 1


def test_s122_11_a_sibling_moved_with_other_text_asks(tmp_path: Path) -> None:
    work, answered, head = renumbered(
        tmp_path,
        "- S-054-2: main's own\n",
        PAIR,
        "- S-054-3: archived repos get none\n- S-054-4: forks get one\n",
    )
    assert same_approval(work, answered, head).returncode == 1


def test_s122_11_a_sibling_whose_text_appears_twice_asks(tmp_path: Path) -> None:
    """the sibling's text is S-054-1's too, so which criterion moved is not one of a kind"""
    work, answered, head = renumbered(
        tmp_path,
        "- S-054-2: main's own\n",
        "- S-054-2: archived repos get none\n- S-054-3: a digest is posted with each release\n",
        "- S-054-3: archived repos get none\n- S-054-4: a digest is posted with each release\n",
    )
    assert same_approval(work, answered, head).returncode == 1
