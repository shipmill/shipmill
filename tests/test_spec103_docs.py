"""Spec 103's Docs list and The read: each named doc says what the gate's fast change check and
the session's snapshot do (S-103-22)"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def folded(*parts: str) -> str:
    """A file's text with its whitespace folded to single spaces, so a wrapped line still matches"""
    return " ".join(ROOT.joinpath(*parts).read_text(encoding="utf-8").split())


def test_s103_22_the_docs_say_what_spec_103s_docs_list_and_the_read_say() -> None:
    # setup and install: the pre-check every --check-every, the change check at most every
    # --every, and an existing job speeds up once shipmill launchd writes it again
    setup = folded("skills", "shipmill-setup", "SKILL.md")
    assert "A tick pre-checks first (spec 103)" in setup
    assert "a tick every `--interval` minutes (default 5)" in setup  # #2571: --check-every's new name
    assert "runs at most once in any `--every` minutes (default 15)" in setup
    assert "speeds up only once `$CR launchd` writes it again" in setup
    assert "which is how a job written before spec 103 speeds up" in setup
    assert "so `--interval` is it divided by 60" in setup
    assert "so `--every` is it divided by 60" not in setup
    # D-156: the sweep is the change check's floor, the hour only while it waits on another repo
    assert "60 minutes passed since the last one" not in setup
    assert "when the pre-check moved, a move is pending, or a gate-side change is due" in setup
    assert (
        "The sweep is the floor, every `[agents] sweep_hours` (default 6), save while the last change"
        " check found a pull request or an idle hand waiting on another repo's item, whose close no"
        " pre-check read sees: then it also runs 60 minutes after the last one (D-156)"
    ) in setup
    install = folded("docs", "install.md")
    assert "The job runs a tick every `--interval` minutes (1 to `--every`, default 5;" in install
    assert "runs at most once in any `--every` minutes (5 to 1440, default 15)" in install
    assert "it speeds up once you run the `launchd` command above again" in install
    # ship-watch: --snapshot, --patch, and precheck.py, with The read's freshness and fallback
    watch = folded("skills", "github-ship-watch", "SKILL.md")
    assert "Each tick first runs `scripts/precheck.py`" in watch
    assert "`--tier 6 --patch <snapshot.json>` is the walk's tier 6 read" in watch
    assert "`tier 6 patch drift: #<N> <patched> != <read>`" in watch
    assert "the prompt names `watch_state.py <owner/repo> --snapshot <path> <flags>`" in watch
    assert "Run that line as written, its flags included" in watch
    assert "under 15 minutes old, read with this run's flags" in watch
    assert "`read from the gate's snapshot of <at> (tiers <span>)`" in watch
    assert "`snapshot not used: <why>` and reads the state fresh by itself" in watch
    assert "`pr_gate.py`, `triage_state.py`, and the other state scripts take no `--snapshot`" in watch
    # the skills that tell a gate session to read the state first: run the line as written
    for skill in ("github-issue-triage", "github-pr-triage"):
        text = folded("skills", skill, "SKILL.md")
        assert "`watch_state.py <owner/repo> --snapshot <path> <flags>` line its prompt names (spec 103)" in text, skill
        assert "run it as written, its flags included" in text, skill
        assert "reads the state fresh by itself after a `snapshot not used: <why>` line" in text, skill
    assert "`triage_state.py` takes no `--snapshot`" in folded("skills", "github-issue-triage", "SKILL.md")
    assert "`pr_gate.py` takes no `--snapshot`" in folded("skills", "github-pr-triage", "SKILL.md")
    # specs 046 and 061: a pre-check before the change check, the hold read reused between
    spec046 = folded("docs", "specs", "046-gate-work-queue.md")
    assert spec046.count("Amended by spec 103 (#1952)") == 2
    assert "reuses the hold read the last one made" in spec046
    spec061 = folded("docs", "specs", "061-gate-starts-on-change.md")
    assert "Spec 103 runs a pre-check before the hold check and the change check, and reuses the hold read" in spec061
