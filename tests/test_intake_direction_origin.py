"""#2270: intake_state.py reads the direction as the default branch has it, at the checkout's
origin/HEAD, not the checkout's working tree. A main copy whose working tree lags a fetch
another worktree made read an older docs/product.md: a goal plan of a goal only the newer one
lists (G-9, added after that copy's last pull) read PLAN_MALFORMED, so the watch's PLAN_STATE
row left it out and `shipmill status --item` read it with triage's bare plan verdict, before
and after the maintainer's accept, while a plan of an older goal (G-3) read its answer date and
then accepted"""

import datetime as dt
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import question_family
from shipmill.agent_marker import marked

from . import plans, verdicts
from .test_intake_plans import BOT, PLANS_NOW, comment, issue
from .test_intake_plans import ist as ist  # noqa: F401  (the fixture)
from .test_intake_reads_parallel import FAKE_GH, SCRIPT
from .test_product_kinds import direction

MAINTAINERS = frozenset({"maintainer"})
G3 = "- G-3: The person who asked for a change can find it. Check: `status --item` names it. By: 2026-12-31\n"
G9 = "- G-9: The maintainer can read what each gate spends. Check: `gate --json` gives the spend. By: 2027-03-31\n"
OLDER = direction(G3)  # the working tree's, last pulled before G-9 was added
NEWER = direction(G3 + G9)  # the default branch's
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def plan_body(goal: str, check: str, by: str, work: str) -> str:
    """A plan body shaped like the App's of 2026-12-04: #2175 (G-3) and #2177 (G-9)"""
    lines = ("Trigger: opportunity #934 accepted", f"Check: {check}", f"By: {by}")
    body = plans.body(
        goal,
        text="the goal's outcome",
        goal_lines=lines,
        work=(work.removeprefix("- "),),
        order="The one order.",
        notes="- A note",
    )
    return f"{body}\n<!-- shipmill:agent -->"


SHAPES = {
    2175: plan_body("G-3", "`status --item` names it", "2026-12-31", "- W-1 feature: #934 release notes say it"),
    2177: plan_body(
        "G-9",
        "`gate --json` gives the spend",
        "2027-03-31",
        "- W-1 existing: #1882\n- W-2 feature: #1445 see every write a gate session made",
    ),
}


def relay(hour: int) -> dict[str, Any]:
    """The App's relay of the maintainer's accept, as `shipmill goal-plan answer N accept` posts it"""
    pair = question_family.relay_pair("o/r", by="maintainer", answer="accept")
    body = marked(f"{pair}\n\nRelayed by Claude Code.\nNote: accepted in chat")
    return comment(body, hour, author="shipmill-app", bot=True)


def plan_issue(number: int, *comments: dict[str, Any]) -> dict[str, Any]:
    triage = comment(
        verdicts.verdict("plan", ". It waits for the maintainer's answer."), 9, author="shipmill-app", bot=True
    )
    body = SHAPES[number]
    return issue(number, triage, *comments, body=body, labels=("goal-plan",), author="shipmill-app", bot=True)


def git(where: Path, *args: str) -> str:
    cmd = ["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@example.com", *args]
    return subprocess.run(cmd, capture_output=True, text=True, check=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """A checkout whose origin/HEAD's direction lists G-3 and G-9, and whose working tree is
    still at the commit before G-9 was added"""
    root = tmp_path / "checkout"
    root.mkdir()
    git(root, "init", "-q")
    product = root / "docs" / "product.md"
    product.parent.mkdir()
    product.write_text(OLDER, encoding="utf-8")
    git(root, "add", "docs/product.md")
    git(root, "commit", "-q", "-m", "direction with G-3")
    older = git(root, "rev-parse", "HEAD")
    product.write_text(NEWER, encoding="utf-8")
    git(root, "commit", "-q", "-am", "add G-9")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    git(root, "checkout", "-q", "--detach", older)
    assert "G-9" not in product.read_text(encoding="utf-8")
    return root


def shipmill_here(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """uvx's run of `shipmill product show ...`, run by this checkout's shipmill instead"""
    rest = cmd[cmd.index("product") :]
    return subprocess.run([sys.executable, "-m", "shipmill", *rest], capture_output=True, text=True, check=False)


def origin_goals(ist: ModuleType, root: Path, folder: Path) -> frozenset[str]:
    at_origin = ist.direction_at_origin(root, folder)
    read = ist.uvx_direction(None, shipmill_here, at_origin)
    return frozenset(g.id for g in ist.uvx_goals(None, shipmill_here, direction=read)())


def test_2270_the_goals_are_the_default_branchs_not_the_working_trees(
    ist: ModuleType, checkout: Path, tmp_path: Path
) -> None:
    assert origin_goals(ist, checkout, tmp_path / "at") == {"G-3", "G-9"}


def test_2270_a_components_serves_lines_read_at_origin_head(ist: ModuleType, tmp_path: Path) -> None:
    """A component's goal carries a serves line (spec 071), which product show reads well only
    beside the config naming its [product] home: the copy takes .github/shipmill.toml too"""
    root = tmp_path / "component"
    (root / "docs").mkdir(parents=True)
    (root / ".github").mkdir()
    (root / "docs" / "product.md").write_text(direction("- G-1: Ship\n  serves: G-4\n"), encoding="utf-8")
    (root / ".github" / "shipmill.toml").write_text(
        'name = "api"\nmode = "off"\n\n[product]\nhome = "acme/product"\n', encoding="utf-8"
    )
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "a component")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    assert origin_goals(ist, root, tmp_path / "at") == {"G-1"}


def test_2270_a_symlinked_moved_section_reads_at_origin_head(ist: ModuleType, tmp_path: Path) -> None:
    """A moved section's file under docs/product/ may be a symlink to another file there, which
    product show follows in the working tree and at a ref (spec 034): the copy keeps it a
    symlink, not a file holding the link's target"""
    root = tmp_path / "linked"
    (root / "docs" / "product").mkdir(parents=True)
    moved = direction("See [Goals](product/goals.md).\n")
    (root / "docs" / "product.md").write_text(moved, encoding="utf-8")
    (root / "docs" / "product" / "real.md").write_text("## Goals\n\n- G-1: Ship it\n", encoding="utf-8")
    (root / "docs" / "product" / "goals.md").symlink_to("real.md")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "a moved, linked section")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    assert origin_goals(ist, root, tmp_path / "at") == {"G-1"}


def mktree(where: Path, *entries: str) -> str:
    """git mktree of entries, each "<mode> <type> <object>\t<name>": a tree built without a
    checkout, so it may hold what a working tree can't (a folder named ..)"""
    cmd = ["git", "-C", str(where), "mktree"]
    lines = "".join(f"{e}\n" for e in entries)
    return subprocess.run(cmd, input=lines, capture_output=True, text=True, check=True).stdout.strip()


def blob(where: Path, scratch: Path, text: str) -> str:
    scratch.write_text(text, encoding="utf-8")
    return git(where, "hash-object", "-w", str(scratch))


def case_insensitive(where: Path) -> bool:
    (where / "case-probe").write_text("", encoding="utf-8")
    return (where / "CASE-PROBE").exists()


def origin_head_with(tmp_path: Path, link: str, file: str, outside: Path) -> Path:
    """A checkout whose origin/HEAD, never checked out, holds docs/product/<link> as a symlink
    to outside and a regular file docs/product/<file> beside it"""
    root = tmp_path / "escape"
    root.mkdir()
    git(root, "init", "-q")
    scratch = tmp_path / "blob"
    product = blob(root, scratch, direction("- G-1: Ship it\n"))
    target = blob(root, scratch, str(outside))
    *folders, name = file.split("/")
    entry = f"100644 blob {blob(root, scratch, '## Goals')}\t{name}"
    for folder in reversed(folders):
        entry = f"040000 tree {mktree(root, entry)}\t{folder}"
    section = mktree(root, f"120000 blob {target}\t{link}", entry)
    docs = mktree(root, f"100644 blob {product}\tproduct.md", f"040000 tree {section}\tproduct")
    commit = git(root, "commit-tree", "-m", "an escaping link", mktree(root, f"040000 tree {docs}\tdocs"))
    git(root, "update-ref", "refs/remotes/origin/HEAD", commit)
    return root


@pytest.mark.parametrize(
    ("link", "file", "escapes"),
    [("l.md", "x/../l.md/y.md", lambda at: True), ("X.md", "x.md/y.md", case_insensitive)],
    ids=["a folder named .. on any file system", "a folder whose name differs from the link's in case alone"],
)
def test_2270_a_file_under_a_linked_folder_is_never_written_outside_the_copy(
    ist: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    link: str,
    file: str,
    escapes: Callable[[Path], bool],
) -> None:
    """A link the copy made never takes a later file out of the copy's folder: a tree with a
    link docs/product/<link> to a folder outside and a file docs/product/<file> that reaches
    the link exits 2 naming the file, and nothing is written outside. A tree entry named ..
    reaches it on any file system; a name differing in case alone on a case-insensitive one
    (macOS's default), where on a case-sensitive one the two never meet and the copy reads"""
    outside = tmp_path / "outside"
    outside.mkdir()
    root = origin_head_with(tmp_path, link, file, outside)
    if escapes(tmp_path):
        with pytest.raises(SystemExit) as exited:
            ist.direction_at_origin(root, tmp_path / "at")
        assert exited.value.code == 2
        assert f"docs/product/{file}" in capsys.readouterr().err
    else:
        assert ist.direction_at_origin(root, tmp_path / "at") == tmp_path / "at"
    assert list(outside.iterdir()) == []


def test_2270_a_folder_without_origin_head_reads_its_working_tree(ist: ModuleType, tmp_path: Path) -> None:
    """Outside a git checkout, or in a clone that never set origin/HEAD, the direction is the
    working tree's, as before"""
    plain = tmp_path / "plain"
    plain.mkdir()
    assert ist.direction_at_origin(plain, tmp_path / "at") is None
    git(plain, "init", "-q")
    assert ist.direction_at_origin(plain, tmp_path / "at") is None


@pytest.mark.parametrize("number", [2175, 2177], ids=["G-3 by 2026-12-31", "G-9 by 2027-03-31"])
def test_2270_each_plan_reads_open_then_accepted_whatever_its_goal(
    ist: ModuleType, checkout: Path, tmp_path: Path, number: int
) -> None:
    def row(plan: dict[str, Any]) -> Any:
        (found,) = ist.plan_issue_rows(
            [plan],
            marker="Triage:",
            bot_login=BOT,
            filing=lambda issue, kept: ("PLAN_ACCEPTED", "unfiled"),
            maintainers=MAINTAINERS,
            now=PLANS_NOW,
        )
        return found

    before = row(plan_issue(number))
    assert (before.state, before.answer_by) == ("PLAN_OPEN", "2026-10-08")
    after = row(plan_issue(number, relay(12)))
    assert (after.state, after.note) == ("PLAN_ACCEPTED", "unfiled")


def test_2270_a_run_in_a_lagging_checkout_reads_each_plan_open_with_its_date(checkout: Path, tmp_path: Path) -> None:
    """intake_state.py --plans --projects --no-goal-triggers, as `status --item` runs it through
    the watch, in a checkout whose working tree lags origin/HEAD: both plans read PLAN_OPEN
    with an answer date, none PLAN_MALFORMED"""
    fakes = tmp_path / "bin"
    fakes.mkdir()
    opened = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    plans = [{**plan_issue(n), "createdAt": opened} for n in SHAPES]
    for plan in plans:
        plan["comments"]["nodes"][0]["createdAt"] = opened
    gh = {"opened": [], "opportunities": [], "accepted": [], "plans": plans, "heads": [], "fail": {}, "delay": 0}
    (fakes / "gh.json").write_text(json.dumps(gh), encoding="utf-8")
    uvx = (
        "import subprocess, sys\n"
        "rest = sys.argv[sys.argv.index('product'):]\n"
        f"sys.exit(subprocess.run([{sys.executable!r}, '-m', 'shipmill', *rest]).returncode)\n"
    )
    for name, body in (("gh", FAKE_GH), ("uvx", uvx)):
        (fakes / name).write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
        (fakes / name).chmod(0o755)
    env = {"XDG_STATE_HOME": str(tmp_path / "host-state"), "PATH": f"{fakes}:/usr/bin:/bin"}
    cmd = [sys.executable, str(SCRIPT), "o/r", "--bot-login", BOT, "--plans", "--projects", "--no-goal-triggers"]
    proc = subprocess.run(
        [*cmd, "--json"], cwd=checkout, env=env, capture_output=True, text=True, check=False, encoding="utf-8"
    )
    assert proc.returncode in (0, 1), proc.stderr
    rows = {r["number"]: r for r in map(json.loads, proc.stdout.splitlines()) if r.get("kind") == "plan"}
    assert {n: r["state"] for n, r in rows.items()} == {2175: "PLAN_OPEN", 2177: "PLAN_OPEN"}, proc.stdout
    assert all(DATE.fullmatch(str(r["answer_by"])) for r in rows.values()), rows


def test_2270_a_lagging_working_tree_no_longer_reads_g9s_plan_malformed(ist: ModuleType, checkout: Path) -> None:
    """The cause, read without the fix's origin/HEAD: the working tree's direction lists no G-9,
    and since spec 160 a plan's state reads its pair alone, never checked against the direction
    (PLAN_MALFORMED is retired), so the plan still reads open"""
    (found,) = ist.plan_issue_rows(
        [plan_issue(2177)],
        marker="Triage:",
        bot_login=BOT,
        filing=lambda issue, kept: ("PLAN_ACCEPTED", "unfiled"),
        now=PLANS_NOW,
    )
    assert (found.state, found.goal) == ("PLAN_OPEN", "G-9")
