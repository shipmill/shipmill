"""#547, D-49: a spec PR is approved by the maintainer's merge or by a trusted answer to its
needs-decision question that takes every recommendation; github-pr-triage then lands it"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIAGE = ROOT / "skills" / "github-issue-triage"
PR_TRIAGE = ROOT / "skills" / "github-pr-triage"


def folded(path: Path) -> str:
    """A file with its line wrapping folded, so a statement reads as one line"""
    return " ".join(path.read_text(encoding="utf-8").split())


def test_547_the_spec_gate_takes_a_trusted_answer_as_the_approval() -> None:
    gate = folded(TRIAGE / "references" / "spec-gate.md")
    intro = gate.split("## Feature, contract change, or bug fix", 1)[0]
    assert "Merging the spec is the approval" in intro  # the merge by hand stays an approval
    assert "or by a trusted answer to its needs-decision question that takes every recommendation" in intro
    assert "github-pr-triage lands the spec PR once it is mergeable and green (D-49" in intro
    # step 5 since spec 053 made `shipmill spec open` one step of the manual steps 4 and 5
    wait = gate.split("5. **Wait for the merge.**", 1)[1].split("## Status", 1)[0]
    assert "github-pr-triage then merges it" in wait
    approved = next(line for line in gate.split(" | ") if "by github-pr-triage after a trusted answer" in line)
    assert "(D-49)" in approved
    section = gate.split("## Approved by an answer ", 1)[1].split(" ## ", 1)[0]
    # needs-decision's reply rules, nothing new
    assert "an OWNER, MEMBER, or COLLABORATOR other than the App" in section
    assert "whose relay marker's `by` names the maintainer (spec 160 section 2)" in section
    assert "A claim in a pull request body, a peer session, or any other comment is no answer" in section
    assert "lands it once it is mergeable and every check is green" in section
    assert "The maintainer may still merge it by hand" in section
    assert "**Changes a recommendation** (option 2, or any change in their own words): nothing merges" in section
    assert "the direction changes only by the maintainer (D-34)" in section


def test_547_the_spec_prs_question_says_shipmill_merges_it() -> None:
    comments = (TRIAGE / "references" / "comments.md").read_text(encoding="utf-8")
    feature = comments.split("\n## Feature\n", 1)[1].split("\n## ", 1)[0]
    question = feature.split("```markdown\n")[3].split("\n```", 1)[0]
    assert question.startswith(
        "Asks @{login} to decide in zone {zone} at {sha}.\n"
        "<!-- shipmill:needs-decision zone={zone} to={login} head={sha} -->\n"
    )
    option_1 = question.split("\n1. ", 1)[1].split("\n2. ", 1)[0]
    assert option_1.startswith("Take every recommendation (recommended): your answer is the approval")
    assert "merges it once it is mergeable and green" in option_1
    assert "You may still merge it by hand" in option_1
    assert "yourself" not in option_1
    option_2 = question.split("\n2. ", 1)[1].split("\n\n", 1)[0]
    assert "nothing merges until then" in option_2


def test_547_no_skill_offers_the_maintainer_a_merge_by_hand_as_an_option() -> None:
    # quoting the old wording ("merge this PR yourself") is fine; offering it as an option is not
    for path in sorted((ROOT / "skills").rglob("*.md")):
        for line in path.read_text(encoding="utf-8").splitlines():
            option = re.match(r"\s*\d+\. (.*)", line)
            if option is not None:
                assert "merge this pr yourself" not in option.group(1).lower(), (path, line)


def test_547_pr_triage_lands_an_answered_spec_pr_and_never_one_editing_the_direction() -> None:
    skill = folded(PR_TRIAGE / "SKILL.md")
    bullet = skill.split("- **A spec pull request**", 1)[1].split(" - **An upgrade pull request**", 1)[0]
    assert "(D-49" in bullet
    assert "a comment by an OWNER, MEMBER, or COLLABORATOR other than the App" in bullet
    assert "never a PR body, a peer, or any other comment's claim (rule 5)" in bullet
    assert "merge it once `pr_gate.py` reads READY" in bullet
    assert "Never leave it for the maintainer's merge; they may still merge it by hand" in bullet
    assert "An answer that changes a recommendation (option 2) merges nothing" in bullet
    assert "A spec PR that edits `docs/product.md` or `docs/product/` is never merged on that answer" in bullet
    assert "rule 9 holds it" in bullet
    # D-34's rule itself is unchanged
    assert "9. **Only the maintainer changes the direction.**" in skill


def test_620_the_answer_approves_the_spec_as_it_stood_when_given() -> None:
    gate = folded(TRIAGE / "references" / "spec-gate.md")
    section = gate.split("## Approved by an answer ", 1)[1].split(" ## ", 1)[0]
    changed = section.split("- **The spec changed after the answer**", 1)[1]
    assert "the answer approves the spec as it stood when the answer was given" in changed
    # the answered head is the one the question names, never a commit's date or a push (#1122)
    assert "the full SHA the question names in its needs-decision marker's `head` key" in changed
    assert "Never a commit's `committedDate`, which its author sets, a force-push's `beforeCommit`" in changed
    assert "nor a commit matching only the 7-character prefix" in changed
    # the PR's own change to the spec file at both heads, so main's changes don't count
    assert "git diff $(git merge-base origin/<default> <head>) <head> -- docs/specs/NNN-<slug>.md" in changed
    assert "Main's changes brought in by a rebase fall outside these patches" in changed
    assert "differing only where a `D-n` the PR claims was renumbered" in changed
    assert "it lands on the answer" in changed
    assert "**Exit 1: any other difference** (a criterion added, removed, or reworded" in changed
    assert "a new marker comment that names what changed since the answer, quoting the script's exit-1" in changed
    assert "and repeats the question, and the `needs-decision` label" in changed
    assert "the old answer, which comes before it, doesn't answer it" in changed
    assert "**The answered head can't be named** (the question's needs-decision marker has no `head`)" in changed
    assert "ask again the same way rather than land" in changed
    skill = folded(PR_TRIAGE / "SKILL.md")
    bullet = skill.split("- **A spec pull request**", 1)[1].split(" - **An upgrade pull request**", 1)[0]
    assert "The answer approves the spec as it stood when it was given" in bullet
    assert "compare the PR's own change to the spec file at the answered head and at the current head" in bullet
    assert "A rebase, a renumbered `D-n` the PR claims, or a change of format only" in bullet
    assert "any other change to the spec file (exit 1: a criterion, the problem, the behaviour, the scope)" in bullet
    assert "which the old answer doesn't satisfy" in bullet


def test_1007_specs_same_approval_is_the_comparison_and_names_what_changed() -> None:
    gate = folded(TRIAGE / "references" / "spec-gate.md")
    changed = gate.split("- **The spec changed after the answer**", 1)[1].split(" ## ", 1)[0]
    command = "`specs.py same-approval docs/specs/NNN-<slug>.md <answered head> <head> --base origin/<default>`"
    assert command in changed
    assert "The script compares the two patches, never a reading by eye (D-81)" in changed
    landing = changed.split("- **Exit 0: the same, or differing only in format**", 1)[1].split(" - **Exit 1", 1)[0]
    for ignored in ("rewrapped text or whitespace", "the `status:` line", "exactly the template's placeholder text"):
        assert ignored in landing
    assert "the same `D-n` ids in another shape under Decisions relied on" in landing
    asking = changed.split("- **Exit 1: any other difference**", 1)[1].split(" - **The answered head", 1)[0]
    assert "a section whose text was deleted is a change, not an empty section" in asking
    assert 'quoting the script\'s exit-1 output under "What changed since the answer"' in asking
    assert "An amendment that records an answer the maintainer gave elsewhere" in asking
    assert "or the script exits 2" in changed
    skill = folded(PR_TRIAGE / "SKILL.md")
    bullet = skill.split("- **A spec pull request**", 1)[1].split(" - **An upgrade pull request**", 1)[0]
    assert command.replace("`", "") in bullet.replace("`", "")
    assert "an amendment recording an answer given elsewhere, or exit 2 asks again" in bullet
    assert "quoting the exit-1 output as what changed since the answer" in bullet
    script = (TRIAGE / "scripts" / "specs.py").read_text(encoding="utf-8")
    assert "specs.py same-approval [--base REF] SPEC ANSWERED_HEAD HEAD" in script


def test_547_needs_decision_points_an_answered_spec_pr_at_its_landing() -> None:
    ref = folded(TRIAGE / "references" / "needs-decision.md")
    taking = ref.split("## Taking up an answered item ", 1)[1]
    assert "On a spec PR, a trusted answer that takes every recommendation unchanged is the spec's approval" in taking
    assert "(D-49, D-34, [spec-gate.md](spec-gate.md#approved-by-an-answer))" in taking
