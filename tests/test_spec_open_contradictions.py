"""Spec 099, #1699: `shipmill spec open` runs `specs.py contradictions` on the spec against
origin's default branch before its first write, and stops on a finding with nothing written"""

import datetime as dt
from pathlib import Path, PurePosixPath

import pytest

from shipmill.errors import ReleaseError
from shipmill.spec_open import GitCheckout, open_spec

from .test_app import key_file
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import MintApi
from .test_spec_open import (
    BRANCH,
    NO_LEAKS,
    REPO,
    SPEC,
    FakeCheckout,
    FakeGh,
    FakeHub,
    available,
    cli,
    clone,
    git,
    host,
    repo_files,
    request,
    spec_text,
)
from .test_specs import DECISIONS

__all__ = ["clone", "host"]  # the fixtures this module uses

ORIGINAL = "Adds the `--dry-run` flag."


def line_of(root: Path, text: str) -> int:
    lines = (root / SPEC).read_text(encoding="utf-8").splitlines()
    return next(n for n, line in enumerate(lines, 1) if text in line)


def test_s099_9_a_finding_stops_spec_open_before_any_write(clone: Path) -> None:
    text = spec_text().replace(ORIGINAL, "Writes `src/tool/gone.py`, as D-9 says.")
    (clone / SPEC).write_text(text, encoding="utf-8")
    before = git(clone, "ls-remote", "origin").splitlines()
    hub = FakeHub()
    with pytest.raises(ReleaseError) as raised:
        open_spec(clone, REPO, request(), GitCheckout(clone), hub, available, NO_LEAKS)
    at = line_of(clone, "gone.py")
    message = str(raised.value)
    assert "nothing was written" in message
    assert message.splitlines()[-2:] == [
        f"{SPEC}:{at}: missing decision: D-9: not in docs/decisions.md",
        f"{SPEC}:{at}: missing path: src/tool/gone.py: not in origin/main",
    ]
    assert hub.writes == []  # no pull request, no comment
    assert git(clone, "ls-remote", "origin").splitlines() == before  # no branch pushed


def test_s099_9_a_decision_the_with_file_adds_counts_and_the_spec_opens(clone: Path) -> None:
    text = spec_text().replace(ORIGINAL, "Adds the `--dry-run` flag, as D-3 says.")
    (clone / SPEC).write_text(text, encoding="utf-8")
    decision = "\n## D-3: Dry runs\n\n- Decided: 2026-10-03, in o/r#3\n- Rule: r\n- Why: w\n- Applies to: x\n"
    (clone / "docs" / "decisions.md").write_text(DECISIONS + decision + "- Enforced by: review\n", encoding="utf-8")
    hub = FakeHub()
    open_spec(clone, REPO, request(with_paths=("docs/decisions.md",)), GitCheckout(clone), hub, available, NO_LEAKS)
    assert [write[0] for write in hub.writes] == ["pull", "comment", "hold"]
    assert git(clone, "ls-remote", "--heads", "origin", BRANCH).strip()


CARRIED = "Writes `src/tool/state.json` and the `--dry-run` flag, as D-9 says."


def on_origin(clone: Path) -> None:
    """The spec, with CARRIED's two findings, merged on origin's main"""
    (clone / SPEC).write_text(spec_text().replace(ORIGINAL, CARRIED), encoding="utf-8")
    git(clone, "add", SPEC)
    git(clone, "commit", "-q", "-m", "Spec 1")
    git(clone, "push", "-q", "origin", "main")


def test_s099_15_an_amendment_whose_every_finding_the_default_branch_has_opens(clone: Path) -> None:
    on_origin(clone)
    amended = spec_text().replace(ORIGINAL, f"Moved down.\n\n{CARRIED}").replace("writes nothing", "writes no file")
    (clone / SPEC).write_text(amended, encoding="utf-8")
    hub = FakeHub()
    open_spec(clone, REPO, request(), GitCheckout(clone), hub, available, NO_LEAKS)
    assert [write[0] for write in hub.writes] == ["pull", "comment", "hold"]  # the pull request and the verdict
    assert git(clone, "ls-remote", "--heads", "origin", BRANCH).strip()


def test_s099_15_a_finding_the_amendment_adds_exits_2_printing_only_it(clone: Path) -> None:
    on_origin(clone)
    amended = spec_text().replace(ORIGINAL, f"Moved down.\n\n{CARRIED}\n\nAnd `src/tool/gone.py`.")
    (clone / SPEC).write_text(amended, encoding="utf-8")
    before = git(clone, "ls-remote", "origin").splitlines()
    hub = FakeHub()
    with pytest.raises(ReleaseError) as raised:
        open_spec(clone, REPO, request(), GitCheckout(clone), hub, available, NO_LEAKS)
    message = str(raised.value)
    assert "nothing was written" in message
    assert (
        message.splitlines()[-1]
        == f"{SPEC}:{line_of(clone, 'gone.py')}: missing path: src/tool/gone.py: not in origin/main"
    )
    assert "state.json" not in message and "D-9" not in message
    assert hub.writes == []
    assert git(clone, "ls-remote", "origin").splitlines() == before


def test_contradictions_that_cant_run_raise_rather_than_read_as_none(clone: Path) -> None:
    with pytest.raises(ReleaseError, match="no spec file docs/specs/002-gone.md"):
        GitCheckout(clone).contradictions("main", PurePosixPath("docs/specs/002-gone.md"))
    assert GitCheckout(clone).contradictions("main", PurePosixPath(SPEC)) == ()


def test_contradictions_that_crash_with_exit_1_raise_rather_than_read_as_none(clone: Path) -> None:
    (clone / "pyproject.toml").write_bytes(b"# caf\xe9\n[project]\nname = 'tool'\n")  # not UTF-8: specs.py crashes
    git(clone, "add", "pyproject.toml")
    git(clone, "commit", "-q", "-m", "Latin-1")
    git(clone, "push", "-q", "origin", "main")
    with pytest.raises(ReleaseError, match="UnicodeDecodeError"):
        GitCheckout(clone).contradictions("main", PurePosixPath(SPEC))


def test_s099_9_through_the_cli_a_finding_exits_2_printing_each_and_writes_nothing(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    repo_files(root, spec_text())
    findings = (f"{SPEC}:12: missing path: src/tool/gone.py: not in origin/trunk", f"{SPEC}:20: missing flag: --wet: x")
    gh, fake, api = FakeGh(), FakeCheckout(findings=findings), MintApi(expires_from=dt.datetime.now(dt.UTC))
    with pytest.raises(ReleaseError) as raised:  # the CLI's entry prints it and exits 2, as for every refusal
        cli(root, host, gh, fake, api, "--session", "none", SHIPMILL_APP_KEY=str(key_file(tmp_path)))
    assert str(raised.value).splitlines()[-2:] == list(findings)
    assert [args[0] for args, _ in gh.calls] == ["api"]  # the issue's read, and no write
    assert fake.published == []
