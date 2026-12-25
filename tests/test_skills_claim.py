"""Spec 102 in the skills (#1704): github-issue-resolve claims before any code, github-issue-triage
dispatches only what its claim took, and setup and the install guide document the claims"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
RESOLVE = SKILLS / "github-issue-resolve" / "SKILL.md"
TRIAGE = SKILLS / "github-issue-triage" / "SKILL.md"
BRIEF = SKILLS / "github-issue-triage" / "references" / "implementer-brief.md"
SETUP = SKILLS / "shipmill-setup" / "SKILL.md"
INSTALL = ROOT / "docs" / "install.md"


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def section(text: str, start: str, end: str) -> str:
    return text[text.index(start) : text.index(end, text.index(start))]


def test_s102_17_resolve_claims_before_any_code_and_renews_and_releases() -> None:
    text = folded(RESOLVE)
    phase3 = section(text, "## Phase 3:", "## Phase 4:")
    claim = section(phase3, "**Claim the issue before any code (spec 102).**", "```")
    assert phase3.index("**Claim the issue before any code") < phase3.index("git worktree add")
    assert "`shipmill claim <n>` (the pinned CLI, as `shipmill gh` runs" in claim
    # exit 1 stops the session on the issue, naming the holder, with no comment
    assert "Exit 1 with `outcome` `held` names the `holder` whose claim is live" in claim
    assert "stop the session on it, name that holder in the report, and post no comment" in claim
    assert "`shipmill claim <n> --holder <holder>` before each push" in claim
    assert "`shipmill claim <n> --release --holder <holder>` once the pull request is open" in claim
    assert "(IN_PROGRESS) covers the issue from then on, or when the session ends without one" in claim
    phase6 = section(text, "## Phase 6:", "## Phase 7:")
    assert "`git push -u origin <branch>`, after renewing the claim with `shipmill claim <n> --holder" in phase6
    assert "Once the pull request is open, release the claim with `shipmill claim <n> --release --holder" in phase6


def test_s102_17_triage_dispatches_only_what_its_claim_took() -> None:
    text = folded(TRIAGE)
    dispatch = section(text, "### 4. Dispatch implementers", "### 5.")
    assert "Dispatch an implementer only for an issue its `shipmill claim` took" in dispatch
    assert "dispatch nothing for it, and list it as claimed, with its holder, in the pass's report" in dispatch
    report = section(text, "## Report", "Mention newly filed issues")
    assert "List the issues another holder claims as claimed" in report
    brief = folded(BRIEF)
    assert "Brief an agent only for an issue the pass's `shipmill claim` took (spec 102)" in brief
    assert "An issue another holder claims gets no agent: list it as claimed in the pass's report" in brief
    assert "all pass `--holder {holder}`" in brief


IDENTITY_REFUSAL = (
    "An exit 2 that is the identity refusal, its message naming the missing `[agents] app_id`, "
    'the identity choice, or `identity = "none"`, or saying the App isn\'t available here '
    "(`app_id` set and no App private key), means claims can't be written here"
)


def test_s102_17_an_identity_refusal_goes_on_without_a_claim_and_another_exit_2_stops() -> None:
    """Without the App, `shipmill claim` exits 2 as `shipmill gh` would: resolve still does the
    local work it hands over (D-54), and triage still dispatches, without the Claim line"""
    resolve = section(folded(RESOLVE), "**Claim the issue before any code", "```")
    assert IDENTITY_REFUSAL in resolve
    assert "go on without a claim (no renewal, no release), do the local work, and stop at the first write" in resolve
    triage = section(folded(TRIAGE), "### 4. Dispatch implementers", "### 5.")
    assert IDENTITY_REFUSAL in triage
    assert "dispatch without a claim, leaving the brief's Claim line out" in triage
    brief = folded(BRIEF)
    assert "says the App isn't available here: `app_id` set and no App private key)" in brief
    assert "claims can't be written here: brief the agent without the Claim line" in brief
    for text in (resolve, triage):
        assert "Any other exit 2 is a stop like `shipmill gh`'s" in text
        assert "`outcome` `held`" in text and "null when" in text  # a winner whose claim can't be read


def test_s102_17_setup_and_install_document_claim_minutes_and_shared_claims() -> None:
    gate = section(folded(SETUP), "## The gate", "1. **Autonomy.**")
    install = folded(INSTALL)
    assert "claim_minutes = 60 # a session's claim on an issue or pull request lapses after this; 15..1440" in install
    for text in (gate, install):
        assert "`claim_minutes`" in text
        assert "two gates on one repo, or a gate and a session" in text
        assert "share them" in text
        assert "claim --list`" in text
    assert "`[agents] claim_minutes` (default 60, 15 to 1440)" in gate
