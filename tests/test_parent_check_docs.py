"""Spec 042, #719: the instructions a session follows on a parent's ## Check: the rubric's and
comments.md's A parent's check, github-issue-triage's Chains and Reports from other repos, the
spec gate's check on a feature issue, and the upstream report's optional ## Check"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIAGE = ROOT / "skills" / "github-issue-triage"
SCRIPTS = TRIAGE / "scripts"


def doc(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    """The body of a ``## heading`` section, up to the next heading of its level outside a
    code fence"""
    assert f"\n{heading}\n" in text, heading
    lines, fenced = [], False
    for line in text.split(f"\n{heading}\n", 1)[1].splitlines():
        if line.startswith("```"):
            fenced = not fenced
        if line.startswith("## ") and not fenced:
            break
        lines.append(line)
    return "\n" + "\n".join(lines) + "\n"


def flat(text: str) -> str:
    return " ".join(text.split())


def marker(script: str, name: str) -> str:
    """A marker constant as the script defines it, so the docs can't drift from the code"""
    # triage_state.py's logic is the package's since S-148-5, the script a guard and a shim
    path = (
        ROOT / "src" / "shipmill" / "commands" / "state_triage.py" if script == "triage_state.py" else SCRIPTS / script
    )
    found = re.search(rf'^{name} = "([^"]+)"$', doc(path), re.MULTILINE)
    assert found is not None, name
    return found.group(1)


# Spec 160 part 3d: each comment opens with its pair, which `shipmill marker render` prints; the
# templates show it by its kind and keys, the docs name the pair
VERIFIED = "{verified pair}"
CHECK_FAILED = "{check pair: state=failed}"
VERIFIED_PAIR = "the `verified` pair"
FAILED_PAIR = "check state=failed`"
WAITING_PAIR = "the `check state=waiting who=<login>` pair"
OPTIONS = ("leave it open: I check it and close it by hand", "close it unchecked")


def test_s042_9_the_rubric_describes_a_parent_s_check() -> None:
    rubric = doc(TRIAGE / "references" / "triage-rubric.md")
    check = flat(section(rubric, "## A parent's check"))
    for state in ("| VERIFY_DUE |", "| CHECK_FAILED |", "| VERIFY_CLOSED |"):
        assert state in check, state
    assert "`children K/N closed`" in check and "`run its ## Check`" in check and "`check failed <date>`" in check
    assert VERIFIED_PAIR in check and FAILED_PAIR in check
    # it holds: the close first, then the verified comment with the check and what came back
    holds = check.split("**It holds:**", 1)[1].split("- **", 1)[0]
    assert holds.index("gh issue close <n> --reason completed") < holds.index("then post the verified comment")
    assert "the check that ran, what came back" in holds
    # it fails: the check-failed comment, and the fix filed as a child
    assert "post the check-failed comment" in check.split("**It fails:**", 1)[1]
    assert "chains.py link <owner/repo#parent> --child <owner/repo#fix>" in check
    # not in production yet: no comment
    assert "**The change hasn't reached production yet**" in check
    assert "no comment and no close" in check.split("**The change hasn't reached production yet**", 1)[1]
    # can't run it: the needs-decision question with its two options
    cant = check.split("**The session can't run it**", 1)[1].split("- **", 1)[0]
    assert "needs-decision protocol" in cant and "(D-21)" in cant
    for option in OPTIONS:
        assert f'"{option}"' in cant, option
    # never writes to production
    assert "**Never a write to production.** A check only reads" in check
    # the flag table and UNBLOCKED name it
    flags = section(rubric, "## Flags from `triage_state.py`")
    assert "| CHECK_FAILED |" in flags and "A parent with a `## Check` never reads UNBLOCKED" in flags
    assert flags.count("[A parent's check](#a-parents-check)") >= 3


def test_s042_9_comments_has_a_parent_s_check_templates() -> None:
    comments = doc(TRIAGE / "references" / "comments.md")
    check = section(comments, "## A parent's check")
    blocks = re.findall(r"```markdown\n(.*?)```", check, re.DOTALL)
    first_lines = [b.splitlines()[0] for b in blocks]
    # the verified comment, the check-failed comment, the fix issue, and the question
    assert first_lines[0] == VERIFIED and "`{the check}` returned {what came back}" in blocks[0]
    assert first_lines[1] == CHECK_FAILED and "`{the check}` returned {what came back}" in blocks[1]
    assert "## Check of #{parent} fails in production" in blocks[2]
    assert first_lines[3] == "Asks @{maintainer} to decide in zone triage-verdict."  # the pair (spec 160)
    question = blocks[3].splitlines()
    # #1922: the zone of closing an issue as done, in the needs-decision marker
    assert question[1] == "<!-- shipmill:needs-decision zone=triage-verdict to={maintainer} -->"
    assert question[2].startswith("@{maintainer} Decision needed:")
    numbered = [line for line in question if re.match(r"\d\. ", line)]
    assert numbered[0].startswith("1. Leave it open: I check it and close it by hand (recommended):")
    assert numbered[1].startswith("2. Close it unchecked:")
    text = flat(check)
    # the close comes before the verified comment, never through close --comment
    assert (
        "close the parent as completed (`gh issue close <n> --reason completed`), then post the verified comment"
        in text
    )
    assert "Never post it with `gh issue close --comment`" in text
    assert "`chains.py link <owner/repo#parent> --child <owner/repo#fix>`" in text
    assert "**The change hasn't reached production yet**" in text and "no comment and no close" in text
    assert "never writes to production" in text
    # A parent's close points a parent with a check here
    assert "A parent with a `## Check` never takes this comment" in section(comments, "## A parent's close")


def test_s042_9_triage_skill_says_the_same_in_chains_and_reports() -> None:
    chains = flat(doc(TRIAGE / "references" / "chains.md"))
    parent = chains.split("**A parent's check.**", 1)[1].split("- **", 1)[0]
    assert VERIFIED_PAIR in parent and FAILED_PAIR in parent
    assert "close the parent as completed, then post the verified comment with the check and what came back" in parent
    assert "`chains.py link <owner/repo#parent> --child <owner/repo#fix>`" in parent
    assert "The change hasn't reached production yet: no comment and no close" in parent
    assert "never writes to production" in parent
    for option in OPTIONS:
        assert f'"{option}"' in parent, option
    reports = flat(doc(TRIAGE / "references" / "upstream.md"))
    upstream = reports.split("**VERIFY_DUE, CHECK_FAILED:**", 1)[1].split("- **", 1)[0]
    assert "never writes to production" in upstream
    assert "the summary comment as CLOSE_DUE says, with the check and what came back, then close" in upstream
    assert FAILED_PAIR in upstream
    assert "`chains.py link --product <owner/repo#report> --child <owner/repo#fix>`" in upstream
    assert "The change hasn't reached production yet: nothing" in upstream
    assert "needs-decision question on the report" in upstream and "shipmill gh --product" in upstream
    # a report without a check still closes as CLOSE_DUE says
    assert "one without a check reads CLOSE_DUE as before" in upstream


def test_s042_9_the_coordinator_takes_up_a_check_question_s_answer_without_routing() -> None:
    # upstream_state.py reads the question ASKED, then ANSWERED, before the check; the only
    # other ANSWERED line says "route it by the answer", which a check question's answer isn't
    reports = flat(doc(TRIAGE / "references" / "upstream.md"))
    upstream = reports.split("**VERIFY_DUE, CHECK_FAILED:**", 1)[1].split("- **", 1)[0]
    asked = upstream.split("The coordinator can't run it:", 1)[1]
    assert "It reads ASKED until a trusted reply, then ANSWERED: remove the label, never route it" in asked
    unchecked = asked.split('on "close it unchecked",', 1)[1]
    assert unchecked.index("the summary comment as CLOSE_DUE says") < unchecked.index(
        "then close the report as completed"
    )
    assert "no check ran." in unchecked
    # comments.md says the same for a report: its summary, not the verified comment alone
    comments = flat(section(doc(TRIAGE / "references" / "comments.md"), "## A parent's check"))
    report = comments.split('On "close it unchecked"', 1)[1]
    assert "On a report, the coordinator posts the summary comment" in report


CHECK_WAITING = "{check pair: state=waiting who={login}}"


def test_s042_13_leave_it_open_posts_the_check_waiting_comment() -> None:
    comments = section(doc(TRIAGE / "references" / "comments.md"), "## A parent's check")
    blocks = re.findall(r"```markdown\n(.*?)```", comments, re.DOTALL)
    [waiting] = [b for b in blocks if b.splitlines()[0] == CHECK_WAITING]
    # the login in a code span, which triage_state.py reads as it reads a bare one (D-61, #771)
    assert waiting.splitlines()[1].startswith('`@{login}` answered "leave it open":')
    assert 'On "leave it open", post the check-waiting comment' in flat(comments)
    rubric = flat(section(doc(TRIAGE / "references" / "triage-rubric.md"), "## A parent's check"))
    assert "`check state=waiting [who=<login>]`" in rubric and "| WITH_PERSON |" in rubric
    assert 'on "leave it open", post the check-waiting comment naming who answered' in rubric
    parent = flat(doc(TRIAGE / "references" / "chains.md")).split("**A parent's check.**", 1)[1].split("- **", 1)[0]
    assert f'on "leave it open", post the check-waiting comment ({WAITING_PAIR}) naming who answered' in parent
    reports = flat(doc(TRIAGE / "references" / "upstream.md"))
    upstream = reports.split("**VERIFY_DUE, CHECK_FAILED:**", 1)[1].split("- **", 1)[0]
    assert f'on "leave it open", the check-waiting comment ({WAITING_PAIR}) naming who answered' in upstream
    assert "nothing more" not in upstream and "nothing more" not in parent


def test_2474_a_check_run_that_waits_states_its_holds_from_status_item() -> None:
    # #2474: a check run that neither passed nor failed listed three closed holds as still open,
    # read from the issue's prose; its status comment names a hold's state only as
    # `shipmill status --item <n>` prints it in the same pass, or names none
    comments = section(doc(TRIAGE / "references" / "comments.md"), "## A parent's check")
    waits = comments.split("**A check run that waits**", 1)
    assert len(waits) == 2, "comments.md has no template for a check run that waits"
    rule = flat(waits[1].split("```markdown\n", 1)[0])
    # spec 147; D-217: `--holds` writes the holds from its own live read at the write
    assert "`shipmill progress <n> --body-file <file> --holds`" in rule
    assert "the `dst` of each blocking edge out of the root and each direct member over `part_of`" in rule
    assert "names no hold's state in its own words" in rule
    assert "never from the issue's prose" in rule and "an earlier comment" in rule
    template = waits[1].split("```markdown\n", 1)[1].split("```", 1)[0]
    # the status comment's marker is shipmill gh's: the template starts with no marker of its own,
    # so it reads as no verified, check-failed, or check-waiting comment and changes no state
    first = template.splitlines()[0]
    assert not first.startswith("<!--")
    for reader_marker in (VERIFIED, CHECK_FAILED, CHECK_WAITING):
        assert reader_marker not in template
    assert "items show" not in template and "Still open" not in template  # `--holds` appends it
    # not in production yet stays no new comment; the status comment is the only write
    assert "no comment and no close" in flat(comments)
    # the rubric's VERIFY_DUE row points at it
    rubric = section(doc(TRIAGE / "references" / "triage-rubric.md"), "## A parent's check")
    [row] = [line for line in rubric.splitlines() if line.startswith("| VERIFY_DUE |")]
    assert "[comments.md](comments.md), A check run that waits" in row
    assert "`shipmill progress <n> --body-file <file> --holds`" in row


def test_2474_a_check_run_that_waits_writes_status_items_logins_in_code_spans() -> None:
    # #2474 review: `shipmill status --item` prints a person's hold bare ("waits on @amy"), and
    # `--status` refuses a bare @login (D-61), so the template's copied condition puts each login
    # in a code span rather than as status prints it
    comments = section(doc(TRIAGE / "references" / "comments.md"), "## A parent's check")
    # D-217: the list is the one `progress --holds` appends, its holder a login in a code span
    appended = comments.split("**A check run that waits**", 1)[1].split("```markdown\n", 3)[2].split("```", 1)[0]
    [condition] = [line for line in appended.splitlines() if line.startswith("- ")]
    assert "its `holder` in a code span" in condition


def test_s042_10_the_spec_gate_asks_for_a_check_and_drops_fixes_feature() -> None:
    gate = doc(TRIAGE / "references" / "spec-gate.md")
    split = flat(gate.split("### Split it into build issues", 1)[1].split("### Dispatch the build", 1)[0])
    ask = split.split("**Before the split, ask for a `## Check` on the feature issue when its build deploys**", 1)
    assert len(ask) == 2 and ask[1].index("add a `## Check` section to the feature issue's body") < ask[1].index(
        "1. **Propose the graph.**"
    )
    assert "A feature issue whose build doesn't deploy gets none" in ask[1]
    dispatch = flat(gate.split("### Dispatch the build", 1)[1].split("## Tests name the criteria", 1)[0])
    last = dispatch.split("**The last build issue:**", 1)[1].split("- **", 1)[0]
    assert (
        "For a feature issue with a `## Check`, the PR that closes the last build issue doesn't say `Fixes #<feature>`"
        in last
    )
    assert "reads VERIFY_DUE once that PR merges, and closes on its check" in last


def test_s042_11_the_upstream_report_has_an_optional_check() -> None:
    comments = doc(TRIAGE / "references" / "comments.md")
    report = section(comments, "## Upstream report")
    template = report.split("```markdown\n", 1)[1].split("```", 1)[0]
    assert "\n## Check\n" in template
    assert template.index("## Suspected code") < template.index("## Check")
    assert "{Optional, for a fault that shows in production:" in template
    assert "The `## Check` section is optional: add it when the fault shows in production" in flat(report)
    resolve = doc(ROOT / "skills" / "github-issue-resolve" / "SKILL.md")
    phase = section(resolve, "## Phase 2: Triage")
    [row] = [line for line in phase.splitlines() if line.startswith("| The cause is in a module another repo owns")]
    assert "an optional `## Check` for a fault that shows in production" in row
