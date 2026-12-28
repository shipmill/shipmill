"""Spec 030 (#613): needs-decision.md opens with "Who decides", and the
skills point to it"""

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.commands import script_decisions_add
from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.measures import thread_answers
from shipmill.policy.decide import ZONES, Level, ReleaseZone

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
REFERENCE = SKILLS / "github-issue-triage" / "references" / "needs-decision.md"
LINK = "needs-decision.md#who-decides"


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def folded(text: str) -> str:
    return " ".join(text.split())


def section(text: str, heading: str) -> str:
    """The text under a `## ` or `### ` heading, up to the next heading of its level or above"""
    level = heading.split(" ", 1)[0]
    body = text.split(f"\n{heading}\n", 1)[1]
    stop = re.search(rf"^#{{2,{len(level)}}} ", body, re.MULTILINE)
    return body if stop is None else body[: stop.start()]


def fences(text: str) -> list[str]:
    return re.findall(r"```markdown\n(.*?)\n```", text, re.DOTALL)


def slug(heading: str) -> str:
    """GitHub's anchor for a heading"""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


# -- S-030-21: "Who decides" and the pointers to it


def test_s030_21_the_reference_opens_with_who_decides() -> None:
    text = REFERENCE.read_text(encoding="utf-8")
    headings = re.findall(r"^## (.+)$", text, re.MULTILINE)
    assert headings[0] == "Who decides"
    # the protocol's own sections stay, under the names other files link to
    for kept in ("Gate sessions", "Asking", "Answered in the session", "A denied tool call is a decision"):
        assert kept in headings, kept
    assert "Taking up an answered item" in headings and "While it waits" in headings


def test_s030_21_code_first_then_the_model_then_the_strictest_level() -> None:
    who = folded(section(REFERENCE.read_text(encoding="utf-8"), "## Who decides"))
    assert "a gate session or not, places each decision before it takes it (spec 030, D-48)" in who
    code = who.index("**Code first.**")
    model = who.index("**Then the model.**")
    strictest = who.index("**The strictest level wins.**")
    assert code < model < strictest
    assert "ask `shipmill decide classify` through the CLI the skill pins, with `--pr <n> --json`, or `--files" in who
    assert "The zones it prints hold, whatever the session thinks of them" in who
    assert "never zones" in who and "call the change `rule-departure`" in who
    assert "When two zones could fit, pick the one with the stricter level; when none fits, it is `unknown`" in who
    assert "takes the strictest of their levels, in the order `act`, `notify`, `ask`, `never`" in who


def test_s030_21_the_zone_table_names_every_zone_of_the_policy() -> None:
    who = section(REFERENCE.read_text(encoding="utf-8"), "## Who decides")
    listed = re.findall(r"^\| `([a-z-]+)` \| ", who, re.MULTILINE)
    levels, zones = listed[:4], listed[4:]
    assert levels == list(Level)
    assert zones == list(ZONES)
    assert zones[-1] == "unknown"
    for zone in ReleaseZone:
        assert f"`{zone}`" in who, zone


def test_the_flow_zone_table_names_every_zone_with_its_default_and_floor() -> None:
    """docs/flow.md's Who decides table lists the policy's zones, in order, with their defaults
    and floors, so a new zone (spec 083's area-record) can't miss the maintainer's docs"""
    who = section((ROOT / "docs" / "flow.md").read_text(encoding="utf-8"), "## Who decides")
    rows = re.findall(r"^\| `([a-z-]+)` \| .+ \| `([a-z]+)` \| (?:`([a-z]+)`|none) \|$", who, re.MULTILINE)
    assert [(zone, default, floor or None) for zone, default, floor in rows] == [
        (zone, rule.default, rule.floor) for zone, rule in ZONES.items()
    ]


def test_s040_12_decisions_add_refuses_the_agent_stages_in_decisions_as_the_package_does(tmp_path: Path) -> None:
    config = tmp_path / "shipmill.toml"
    config.write_text('[decisions]\nland = "ask"\n', encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"land is set in \[autonomy\] land"):
        script_decisions_add.policy(config, config)


def test_s030_21_the_four_paths() -> None:
    who = folded(section(REFERENCE.read_text(encoding="utf-8"), "## Who decides"))
    assert "**`act`:** go on. No question, no decided comment" in who
    assert (
        "**`notify`:** write the [decided comment](#a-decided-comment) with `shipmill decision decide`, "
        "which adds the `decided` label, and go on"
    ) in who
    assert (
        "**`ask`:** ask the needs-decision question with `shipmill decision ask` ([Asking](#asking)), "
        "which writes its [needs-decision marker](#the-needs-decision-marker) with the zone"
    ) in who
    never = who.split("**`never`:**", 1)[1]
    assert "assign it to the maintainer, label it `role:maintainer`" in never  # spec 036: `human` is read, not written
    assert "say in one comment what the maintainer does by hand, and leave it" in never
    assert "no answer in the session or on GitHub lets the agent take the step" in never
    assert "MAINTAINER_ONLY (exit 7), which no answer lifts" in never
    assert "`never` holds there too, even when the person says yes" in who


def test_s030_21_the_needs_decision_marker_names_the_zone_and_the_retro_reads_it() -> None:
    zone = section(REFERENCE.read_text(encoding="utf-8"), "### The needs-decision marker")
    question = fences(zone)[0].replace("<login>", "amy")
    assert thread_answers.marker(marked(question)) == ("asks", "contract-change", False)
    assert question.splitlines()[0] == "Asks @amy to decide in zone contract-change."  # its visible line
    # a stated answer= is the migration's alone (spec 160 section 4): no session edits a posted question
    for answer, recommended in (("recommended", True), ("other", False)):
        pair = question_family.pair(question_family.QUESTION_KIND, zone="contract-change", to="amy", answer=answer)
        answered = marked(f"{pair}\n@amy Decision needed: x")
        assert thread_answers.marker(answered) == ("asks", "contract-change", recommended)
    assert "never write or edit it by hand" in folded(zone)
    assert "answer=recommended" not in REFERENCE.read_text(encoding="utf-8")
    asking = folded(section(REFERENCE.read_text(encoding="utf-8"), "## Asking"))
    assert "The needs-decision pair opens the comment" in asking


def test_s030_21_the_decided_comment_is_the_one_the_scripts_read() -> None:
    decided = section(REFERENCE.read_text(encoding="utf-8"), "### A decided comment")
    comment = fences(decided)[0].replace("<login>", "amy")
    found = question_family.decided(marked(comment))
    assert found is not None and found.zone == "interpretation"
    assert thread_answers.marker(marked(comment)) == ("decided", "interpretation", False)
    assert comment.splitlines()[2].startswith("@amy Decided without waiting: ")
    for line in ("Why: <", "Not taken: <", "Reply with a comment starting with `veto` before"):
        assert line in comment, line
    text = folded(decided)
    assert "Write both with `shipmill decision decide <n> --to <login> --zone <id>" in text  # spec 150
    assert "adds the label, creating it when missing" in text
    assert "`until` the post time plus `veto_hours`, in UTC" in text
    assert "**The work doesn't wait.**" in text and "a `notify: <zone>: <reason>` line" in text
    assert "`decisions.py add --zone <id>`" in text and "- Zone: <id> (notify, veto until <until>)" in text


def test_s030_21_the_veto_take_up_steps() -> None:
    veto = folded(section(REFERENCE.read_text(encoding="utf-8"), "### Taking up a veto"))
    assert "by an OWNER, MEMBER, or COLLABORATOR other than the App, whose first word is `veto` in any case" in veto
    assert "(D-16)" in veto and "VETOED" in veto
    steps = re.findall(r"(\d)\. (\S+ \S+)", veto)
    assert [n for n, _ in steps] == ["1", "2", "3", "4"]
    assert "the decision moves to `ask`: ask with `shipmill decision ask`, the vetoed option last" in veto
    assert "open a revert pull request for a merged change" in veto and "never unpublished" in veto
    assert "`decisions.py add --supersedes`, the veto's comment as the source" in veto
    assert "Posts a comment opening with the pair `shipmill marker render veto-handled zone=<id>` prints" in veto
    assert "removes the `decided` label" in veto


POINTERS = {
    "github-issue-triage/references/design-gate.md": f"]({LINK})",
    "github-issue-triage/references/spec-gate.md": f"]({LINK})",
    "github-issue-triage/references/comments.md": f"]({LINK})",
    "github-issue-resolve/SKILL.md": f"](../github-issue-triage/references/{LINK})",
    "github-pr-triage/SKILL.md": f"](../github-issue-triage/references/{LINK})",
    "product-intake/SKILL.md": f"](../github-issue-triage/references/{LINK})",
}


@pytest.mark.parametrize(("path", "link"), POINTERS.items())
def test_s030_21_each_skill_points_to_who_decides_without_a_copy(path: str, link: str) -> None:
    text = (SKILLS / path).read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if link in line]
    assert len(lines) == 1, (path, lines)  # one pointer
    # a pointer, not a second copy of the formats (a question template's zone is its needs-decision
    # marker's key since spec 160, so no zone line stands in any template)
    assert "shipmill:decided" not in text and "shipmill:zone" not in text and "veto-handled" not in text


def test_s030_21_each_pointer_names_what_it_hands_over() -> None:
    def line(path: str) -> str:
        return next(x for x in (SKILLS / path).read_text(encoding="utf-8").splitlines() if POINTERS[path] in x)

    assert "**Decide who decides.**" in line("github-issue-triage/references/design-gate.md")
    assert "A spec's approval is the `scope` zone" in line("github-issue-triage/references/spec-gate.md")
    assert "the `triage-verdict` zone" in line("github-issue-triage/references/comments.md")
    assert "a product decision, a spec departure" in line("github-issue-resolve/SKILL.md")
    assert "`never` is the maintainer's merge by hand" in line("github-pr-triage/SKILL.md")
    assert "Accepting or declining is the `scope` zone" in line("product-intake/SKILL.md")
    brief = (SKILLS / "github-issue-triage" / "references" / "implementer-brief.md").read_text(encoding="utf-8")
    assert "each item with its zone (github-issue-triage's needs-decision.md, Who decides)" in brief


def test_s030_21_every_link_into_the_reference_names_one_of_its_headings() -> None:
    anchors = {slug(h) for h in re.findall(r"^#{2,3} (.+)$", REFERENCE.read_text(encoding="utf-8"), re.MULTILINE)}
    for path in sorted(SKILLS.rglob("*.md")):
        for anchor in re.findall(r"needs-decision\.md#([\w-]+)\)", path.read_text(encoding="utf-8")):
            assert anchor in anchors, (path, anchor)
        if path == REFERENCE:
            for anchor in re.findall(r"\]\(#([\w-]+)\)", path.read_text(encoding="utf-8")):
                assert anchor in anchors, anchor


# proves: S-057-12
@pytest.mark.parametrize("path", [ROOT / "docs" / "flow.md", REFERENCE], ids=["flow", "needs-decision"])
def test_who_decides_names_the_parts_their_zones_and_the_strictest_path(path: Path) -> None:
    text = folded(section(path.read_text(encoding="utf-8"), "## Who decides"))
    assert "[decisions.paths.<zone>]" in text
    assert "`direction`, `security`, and `protected`" in text  # the three zones that take parts
    assert "the strictest level among a change's paths wins" in text
