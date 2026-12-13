"""Spec 132: every command form a skill prescribes to a headless gate session passes the gate's
allowlist and the delivery hook. The forms go through this repo's own hooks/hooks.json, run
through a shell as Claude Code runs it, in a temporary checkout; none is ever run"""

import os
import shutil
from pathlib import Path

import pytest

from shipmill.command_forms import (
    EXEMPT,
    LEAKS,
    Form,
    check,
    check_forms,
    checkout,
    forms,
    gate_env,
    read,
    session_runner,
    version,
)
from shipmill.verify import DeliveryHook

ROOT = Path(__file__).resolve().parents[1]  # this repo is a plugin install's folder: hooks/ and .claude-plugin/
VERSION = version(ROOT)

SKILL = """\
# A skill

Run `gh issue view <n> --json title` and `uvx shipmill==1.2.3 gh pr view 7`, then `shipmill
status --item 4`. Not forms: `gh`, `ls -la`, `python x.py`, `git`.

```bash
# a comment line
$ git fetch origin

gh pr list \\
  --state open
```

```sh
uv run pytest -q
```

````markdown
```bash
git push origin main
```
Run `gh pr merge 1` here.
````

```text
gh issue close 1
```

A span with an escaped tick \\`gh x\\` and ``git log -1``.
"""


@pytest.fixture(autouse=True)
def needs_uv() -> None:
    if shutil.which("uv") is None:
        pytest.fail("uv runs the delivery hook")


def judged(*texts: str, file: str = "skills/a/SKILL.md") -> list[str]:
    """The failures of the forms, each on line 1, 2, ... of file, as their strings"""
    found = [Form(file, k, text) for k, text in enumerate(texts, start=1)]
    return [str(f) for f in check_forms(found, VERSION, ROOT, os.environ)]


# --- S-132-1: the prescribed forms ----------------------------------------------------------------


def test_s132_1_fenced_shell_lines_and_program_code_spans_are_forms_with_their_lines() -> None:
    assert read(SKILL, "skills/a/SKILL.md") == [
        Form("skills/a/SKILL.md", 3, "gh issue view <n> --json title"),
        Form("skills/a/SKILL.md", 3, "uvx shipmill==1.2.3 gh pr view 7"),
        Form("skills/a/SKILL.md", 3, "shipmill status --item 4"),
        Form("skills/a/SKILL.md", 8, "git fetch origin"),
        Form("skills/a/SKILL.md", 10, "gh pr list --state open"),
        Form("skills/a/SKILL.md", 15, "uv run pytest -q"),
        Form("skills/a/SKILL.md", 29, "git log -1"),
    ]


def test_s132_1_a_comment_line_ending_in_a_backslash_continues_nothing() -> None:
    text = "```bash\n# a note \\\ngh pr merge <n> --rebase\n```\n"
    assert read(text, "skills/a/SKILL.md") == [Form("skills/a/SKILL.md", 3, "gh pr merge <n> --rebase")]


def test_s132_1_every_skill_file_but_the_setup_skill_is_read(tmp_path: Path) -> None:
    for name in ("skills/a/SKILL.md", "skills/a/references/r.md", "skills/a/agents/brief.md"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("Run `git status --short`.\n", encoding="utf-8")
    (tmp_path / "skills/shipmill-setup").mkdir(parents=True)
    (tmp_path / "skills/shipmill-setup/SKILL.md").write_text("Run `git push origin main`.\n", encoding="utf-8")
    assert [(f.file, f.line, f.text) for f in forms(tmp_path)] == [
        ("skills/a/SKILL.md", 1, "git status --short"),
        ("skills/a/agents/brief.md", 1, "git status --short"),
        ("skills/a/references/r.md", 1, "git status --short"),
    ]


# --- S-132-2: a form made runnable --------------------------------------------------------------


def test_s132_2_placeholders_become_x_and_an_ellipsis_word_is_dropped() -> None:
    form = Form("f", 1, "gh pr view <n> -R {owner/repo} --json state ... --jq .state")
    assert form.runnable("9.9.9") == "gh pr view x -R x --json state --jq .state"
    assert Form("f", 1, 'git log -S"<symbol>" ...').runnable("9.9.9") == 'git log -S"x"'


def test_s132_2_a_shipmill_form_is_checked_as_the_pinned_uvx_call() -> None:
    assert Form("f", 1, "shipmill claim <n> --holder <holder>").runnable(VERSION) == (
        f"uvx shipmill=={VERSION} claim x --holder x"
    )
    assert f'\nversion = "{VERSION}"\n' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    # pinned, the hook's bare-shipmill rule (D-160), which refuses a bare shipmill, passes it
    assert judged("shipmill gh issue view <n>") == []


# --- S-132-3: the allowlist ---------------------------------------------------------------------


def test_s132_3_a_part_no_allow_rule_matches_fails_naming_file_line_form_and_detail() -> None:
    assert judged("git status", "cd <dir> && gh issue view <n>") == [
        "skills/a/SKILL.md:2: `cd <dir> && gh issue view <n>`: no allow rule matches `cd x`"
    ]


# --- S-132-4: the delivery hook -----------------------------------------------------------------


def test_s132_4_a_part_the_hook_refuses_fails_with_its_rule_and_instead_line() -> None:
    found = judged("uv run env x", "gh issue comment <n> --body-file <file>")
    assert len(found) == 2
    assert found[0].startswith(
        "skills/a/SKILL.md:1: `uv run env x`: the hook's uv-run rule refuses `uv run env x`; Instead: "
    )
    assert found[1] == (
        "skills/a/SKILL.md:2: `gh issue comment <n> --body-file <file>`: the hook's app-writes rule refuses"
        f" `gh issue comment x --body-file x`; Instead: uvx shipmill=={VERSION} gh issue comment x --body-file x"
    )


def test_s132_4_the_hook_judges_under_the_strictest_gate_in_a_temporary_checkout() -> None:
    env = gate_env({"PATH": "/usr/bin"})
    assert env["SHIPMILL_GATE"] == "1" and env["SHIPMILL_APP_KEY"]
    with checkout() as where:
        assert (where / ".git").is_dir() and not where.is_relative_to(ROOT)
        assert "app_id = " in (where / ".github" / "shipmill.toml").read_text(encoding="utf-8")
    assert not where.exists()


def test_s132_4_a_commit_naming_the_placeholder_session_passes_and_one_naming_none_fails() -> None:
    named = 'git commit -m "<message>" --trailer "Shipmill-Session: <session id>" -- <paths>'
    found = judged(named, 'git commit -m "<message>"')
    assert len(found) == 1 and found[0].startswith(
        'skills/a/SKILL.md:2: `git commit -m "<message>"`: the hook\'s session-trailer rule'
    )


# --- S-132-5: no form is run --------------------------------------------------------------------


def test_s132_5_a_form_whose_run_would_write_a_file_leaves_no_file(tmp_path: Path) -> None:
    made, written = tmp_path / "made", tmp_path / "written.txt"
    assert judged(f"git init {made}", f"gh issue list > {written}") == []
    assert not made.exists() and not written.exists()


# --- S-132-6: exempt forms ----------------------------------------------------------------------


def skills_root(tmp_path: Path, exempt: str) -> Path:
    (tmp_path / "skills/a").mkdir(parents=True)
    (tmp_path / "skills/a/SKILL.md").write_text(
        "Never `gh issue close --comment`; run `git status --short`.\n", "utf-8"
    )
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "p"\nversion = "1.0.0"\n', "utf-8")
    (tmp_path / EXEMPT).write_text(exempt, encoding="utf-8")
    return tmp_path


def test_s132_6_a_listed_form_is_not_checked(tmp_path: Path) -> None:
    exempt = '[[exempt]]\nfile = "skills/a/SKILL.md"\nform = "gh issue close --comment"\nreason = "forbidden"\n'
    assert check(skills_root(tmp_path, exempt), ROOT) == []
    unlisted = check(skills_root(tmp_path / "bare", ""), ROOT)
    assert [(f.file, f.line, f.form) for f in unlisted] == [("skills/a/SKILL.md", 1, "gh issue close --comment")]


def test_s132_6_an_entry_whose_file_no_longer_holds_its_form_fails_naming_it(tmp_path: Path) -> None:
    exempt = '[[exempt]]\nfile = "skills/a/SKILL.md"\nform = "gh issue close --comment"\nreason = "forbidden"\n'
    exempt += '[[exempt]]\nfile = "skills/a/SKILL.md"\nform = "gh pr merge --rebase"\nreason = "gone"\n'
    assert [str(f) for f in check(skills_root(tmp_path, exempt), ROOT)] == [
        "skills/command-forms.toml: `gh pr merge --rebase`: entry 2: skills/a/SKILL.md no longer holds this form,"
        " so drop the entry"
    ]


def test_s132_6_an_entry_matches_its_form_whatever_version_the_release_pinned(tmp_path: Path) -> None:
    root = skills_root(tmp_path, "")
    pinned = "Record it: `uvx shipmill==1.2.3 review record <n> --verdict merge|refuse`.\n"
    (root / "skills/a/SKILL.md").write_text(pinned, encoding="utf-8")
    form = "uvx shipmill==<version> review record <n> --verdict merge|refuse"
    (root / EXEMPT).write_text(
        f'[[exempt]]\nfile = "skills/a/SKILL.md"\nform = "{form}"\nreason = "a synopsis"\n', "utf-8"
    )
    assert check(root, ROOT) == []
    (root / "skills/a/SKILL.md").write_text(pinned.replace("1.2.3", "1.3.0"), encoding="utf-8")
    assert check(root, ROOT) == []


@pytest.mark.parametrize("missing", ["file", "form", "reason"])
def test_s132_6_an_entry_missing_a_key_fails_naming_it(tmp_path: Path, missing: str) -> None:
    keys = {"file": '"skills/a/SKILL.md"', "form": '"gh issue close --comment"', "reason": '"forbidden"'}
    exempt = "[[exempt]]\n" + "".join(f"{k} = {v}\n" for k, v in keys.items() if k != missing)
    found = [str(f) for f in check(skills_root(tmp_path, exempt), ROOT)]
    assert f"entry 1 has no {missing}: each [[exempt]] names its file, form, and reason" in found[0]


# --- S-132-7: the repository's own skills ---------------------------------------------------------


def test_s132_7_every_form_the_repositorys_skills_prescribe_passes() -> None:
    failures = check(ROOT)
    assert failures == [], "\n".join(str(f) for f in failures)


# --- S-132-8: the leaks rule --------------------------------------------------------------------


def test_s132_8_a_form_whose_only_refusal_is_the_leaks_rule_passes() -> None:
    hook = DeliveryHook(ROOT, run=session_runner)
    with checkout() as where:
        [part] = hook.parts("git push -u origin x", where)
        refused = hook.refusal(part, where, gate_env(os.environ))
    assert refused is not None and refused.rule == LEAKS
    assert judged("git push -u origin <branch>") == []
