"""product-intake's skill files an accepted goal plan, and the spec gate takes its features
(spec 028, #517): the skill text, its template, and the commands it names"""

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import plan_marks
from shipmill.agent_marker import marked

from . import items, verdicts
from . import plans as plan_texts

ROOT = Path(__file__).resolve().parents[1]
INTAKE = ROOT / "skills" / "product-intake"
SKILL = INTAKE / "SKILL.md"
PLAN = INTAKE / "references" / "plan.md"
GATE = ROOT / "skills" / "github-issue-triage" / "references" / "spec-gate.md"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def flat(text: str) -> str:
    """Prose with its line breaks folded, so a phrase may wrap"""
    return re.sub(r"\s+", " ", text)


def between(text: str, start: str, end: str) -> str:
    head = text.index(start)
    tail = text.find(end, head + len(start))
    return text[head : tail if tail != -1 else len(text)]


def fenced(text: str, language: str = "markdown") -> list[str]:
    return re.findall(rf"```{language}\n(.*?)```", text, re.S)


@pytest.fixture(scope="module")
def plans() -> ModuleType:
    spec = importlib.util.spec_from_file_location("plans_skill", INTAKE / "scripts" / "plans.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def plan_step() -> str:
    return flat(between(read(SKILL), "### 6. Plan a goal", "\n## "))


def test_s028_15_the_skill_files_each_feature_and_fix_item_in_work_order() -> None:
    step = plan_step()
    accepted = between(step, "**PLAN_ACCEPTED: file the work.**", "Filing starts no work")
    assert "for each `feature` and `fix` item still `null`, in Work order" in accepted
    assert "`plans.py items <owner/repo>#P --bot-login '<slug>[bot]' --json`" in accepted
    assert "never files one twice" in accepted
    # the marker, the goal, and the plan's link
    assert "right under it the `plan-item plan=#P work=W-n` pair" in accepted  # spec 160
    assert "`Serves: G-n`" in accepted
    # a sub-issue of the plan, without an edit to the plan's body
    assert "sub-issue of the plan" in accepted
    assert "`chains.py link <owner/repo>#P --child <owner/repo>#<item> --no-text`" in accepted
    assert "`--no-text` writes GitHub's relation alone" in accepted
    assert "sub_issues" not in accepted  # no direct API call
    assert "exits 2" in accepted and "stop filing" in accepted
    # (after W-k): GitHub's relation alone, through chains.py link (spec 160: no Depends on line)
    assert "with no `Depends on` line: an `(after W-k)` is the blocked-by relation step 3 links" in accepted
    assert "`chains.py link <owner/repo>#<item> --blocked-by <owner/repo>#M --no-text`" in accepted
    assert "GitHub's relation" in accepted
    # the milestone the plan names (D-38), and none for `none`
    assert "creating the milestone first" in accepted and "D-38" in accepted
    assert "A plan naming `none` touches no milestone" in accepted
    # no implementer, no spec
    assert "Filing starts no work: dispatch no implementer and write no spec" in step


def test_s028_15_the_filed_item_template_carries_the_marker_plans_py_reads(plans: ModuleType) -> None:
    text = read(PLAN)
    item = between(text, "## A filed item", "\n## Intake's line")
    body = fenced(item)[0]
    lines = body.splitlines()
    assert lines[0] == f"{items.TEMPLATE_PAIR}serves=G-{{n}}}}"  # spec 160: the item pair opens it
    assert lines[1] == "{plan-item pair: plan=#{plan} work=W-{n}}"  # the plan-item pair right under it
    # the pair plans.py and intake_state.py read, once filled in and rendered
    filled = plan_texts.rendered(lines[1].replace("{plan}", "41").replace("{n}", "2"))
    assert filled == plan_texts.item_marker(41, "W-2")
    found = plan_marks.item(marked(f"{items.pair(serves=['G-2'])}\n{filled}\nThe item."), plan_texts.REPO)
    assert found is not None and (found.plan.number, found.work) == (41, "W-2")
    assert "Serves: G-{n}" in body and "#{plan}" in body
    assert "Depends on" not in body  # spec 160: an after is the blocked-by relation
    assert "No `Depends on` line: an `(after W-k)` is the blocked-by relation" in item
    # linked under the plan with the relation alone, the plan's body untouched
    assert "`chains.py link {owner/repo}#{plan} --child {owner/repo}#{item} --no-text`" in item


def test_s028_15_the_commands_the_skill_names_exist() -> None:
    plans_doc = read(ROOT / "src" / "shipmill" / "scripts" / "plans.py")  # plans.py's logic (S-148-6)
    assert "plans.py items <owner/repo>#N [--bot-login LOGIN] [--json]" in plans_doc
    assert "plans.py check FILE [--root DIR]" in plans_doc
    chains = read(ROOT / "src" / "shipmill" / "scripts" / "chains.py")  # chains.py's logic (spec 148)
    assert "chains.py link <owner/repo#N> --blocked-by <owner/repo#M>" in chains
    assert "chains.py link <owner/repo#P> --child <owner/repo#C> [--no-text]" in chains
    assert '"--no-text"' in chains
    intake = read(ROOT / "src" / "shipmill" / "state" / "intake.py")  # intake_state.py's logic (S-148-6)
    for flag in ("--plans", "--wip N", "--bot-login LOGIN"):
        assert flag in intake, flag
    # every plan state the skill's table lists is one the script prints, and the reverse
    skill = read(SKILL)
    table = between(skill, "| PLAN_DUE |", "\n\n")
    listed = re.findall(r"^\| (PLAN_[A-Z]+) \|", table, re.M)
    printed = re.findall(r'^    "(PLAN_[A-Z]+)",$', intake, re.M)
    assert listed and sorted(listed) == sorted(printed)


def filled_plan(body: str) -> str:
    """The plan template filled in: its plan pair rendered, every other placeholder text"""
    head, rest = body.replace("{n}", "3").replace("{k}", "1").replace("#N", "#7").split("\n", 1)
    return plan_texts.rendered(head) + "\n" + re.sub(r"\{[^}]*\}", "text", rest)


def test_s028_15_the_plan_template_passes_plans_py_check(plans: ModuleType) -> None:
    body = fenced(between(read(PLAN), "## The plan issue", "\n## Intake's triage"))[0]
    assert body.startswith("{plan pair: goal=G-{n} rev={k} work=W-1,W-2,W-3}\n")  # spec 160
    filled = filled_plan(body)
    plan, problems = plans.parse(filled, frozenset({"G-3"}))
    assert problems == [] and plan is not None
    assert [(i.id, i.kind, i.after) for i in plan.items] == [
        ("W-1", "existing", ()),
        ("W-2", "feature", ()),
        ("W-3", "fix", ("W-2",)),
    ]


def test_s028_16_the_spec_gate_lists_an_accepted_plan_s_feature_item() -> None:
    sources = flat(between(read(GATE), "## Where features come from", "\n## "))
    item = between(sources, "**A feature item of an accepted plan:**", " - **")
    assert "the `plan-item plan=#P work=W-n` pair" in item
    assert "PLAN_ACCEPTED or PLAN_FILED" in item
    assert "chose the work, not its design" in item
    assert "it still needs its own spec, merged with `status: approved` before its build" in item
    # the source sits with the other chosen work, ahead of the opportunity hand-off
    assert sources.index("**A feature item of an accepted plan:**") < sources.index("Any other request")


def test_s028_17_the_skill_never_decides_a_plan_without_a_trusted_answer() -> None:
    skill = flat(read(SKILL))
    rule = between(skill, "9. **A plan changes only on the maintainer's answer", "## The script")
    assert "Never accept, decline, or edit a plan without a trusted answer" in rule
    assert "OWNER, MEMBER, or COLLABORATOR other than the `--bot-login`" in rule
    assert "A reaction, a label, an untrusted comment, or your own judgment is no answer" in rule
    assert "Never add a goal or edit `docs/product.md` for a plan" in rule
    answered = between(plan_step(), "**PLAN_ANSWERED: do what the answer says**", "**PLAN_ACCEPTED")
    assert "and only that (rule 9)" in answered
    assert "is reported, not done" in answered
    # every comment intake writes on a plan is a session's own, never read as an answer
    for block in fenced(read(PLAN)):
        if block.startswith(("{plan pair: ", items.TEMPLATE_PAIR)):
            continue  # an issue body, not a comment
        assert block.startswith((f"{verdicts.TEMPLATE_PAIR}plan", "{plan-revised pair: ")), block
        assert "implement" not in block.lower(), block


def test_s028_17_observe_reports_a_due_plan_s_text_and_opens_nothing() -> None:
    skill = flat(read(SKILL))
    autonomy = between(skill, "| `observe` |", "| `propose`")
    assert "each PLAN_DUE goal with the plan's proposed text" in autonomy
    assert "no plan issue, no comment, no filed item" in autonomy
    due = between(plan_step(), "**PLAN_DUE: propose.**", "**PLAN_ANSWERED")
    assert "Under `observe`, open nothing and comment nothing" in due
    assert "put the goal, its trigger, and the plan's full proposed body in the report" in due
    assert "Under `propose`, open it as the plan issue" in due
    assert "under `observe` each due plan's proposed text" in between(skill, "## Report", "## Improve the skill")


def test_s105_11_the_skill_gives_the_goal_sections_lines_for_each_kind(plans: ModuleType) -> None:
    step = between(plan_step(), "**The Goal section follows the goal's kind (spec 105).**", "**A row with")
    assert (
        "| goal | `<outcome>. Check: <check>. By: <date or release>` | `Check: <check>`, then `By: <horizon>` |" in step
    )
    measure = "| measure | `Held: <statement>. Threshold: <threshold>. Source: <source>` |"
    assert (
        measure + " `Threshold: <threshold>`, `Source: <source>`, then `Measure: <the measure line, or none>` |" in step
    )
    assert (
        "| none | neither form, a goal written before spec 105 | `Measure: <the measure line, or none yet>` |" in step
    )
    assert "it is planned only on request: `intake_state.py --plans` reads no `no-work` row for it" in step
    assert "a measure's only `requested in #N` (spec 105)" in flat(read(SKILL))
    rule = flat(between(read(PLAN), "- The Goal section's lines after `Trigger:`", "\n- The body opens"))
    assert "a goal, `<outcome>. Check: <check>. By: <horizon>`: `Check: {check}`, then `By: {horizon}`" in rule
    assert '`Threshold: {threshold}`, `Source: {source}`, then `Measure: {the measure line, or "none"}`' in rule
    assert 'a goal of kind none: `Measure: {the measure line, or "none yet"}`' in rule
    assert "it gets a plan only when the maintainer asks for one (`requested in #N`), never on `no-work`" in rule
    flow = flat(read(ROOT / "docs" / "flow.md"))
    assert "A goal is written `<outcome>. Check: <check>. By: <date or release>` and ends when its check passes" in flow
    assert "a standing measure is written `Held: <statement>. Threshold: <threshold>. Source: <source>`" in flow
    assert "a measure is planned only on request" in flow
    # the plan template with each kind's lines, as the reference gives them, passes plans.py check
    template = fenced(between(read(PLAN), "## The plan issue", "\n## Intake's"))[0]
    body = filled_plan(template)
    lines = {
        "goal": "Check: text\nBy: 2026-12-31\n",
        "measure": "Threshold: text\nSource: text\nMeasure: none\n",
        None: "Measure: text\n",
    }
    for kind, written in lines.items():
        kinded = re.sub(r"Measure: text\n", written, body)
        assert plans.parse(kinded, frozenset({"G-3"}), {"G-3": kind}) == (plans.parse(kinded, None)[0], []), kind
        for other, wrong in lines.items():
            if other != kind:
                assert plans.parse(re.sub(r"Measure: text\n", wrong, body), None, {"G-3": kind})[1], (kind, other)
