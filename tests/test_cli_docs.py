"""#215, #223, #236: the docs and skills recommend `uv tool install shipmill` and a bare
`shipmill <command>`, with the uvx form beside it for when that isn't installed, and the CLI's
own output names the form it runs as, never a hard-coded bare `shipmill`"""

import argparse
import ast
import os
import re
import subprocess
import sys
import sysconfig
from pathlib import Path

from shipmill import UVX, cli_command
from shipmill.cli import _parser

ROOT = Path(__file__).resolve().parents[1]
LONG = UVX  # `uvx shipmill==<the running release>`, the form the skills write out (spec 031)
# the docs' form for a reader without the install: the latest release from PyPI (S-031-30)
LATEST = "uvx shipmill"
LATEST_FORM = re.compile(r"uvx shipmill(?![=\w-])")  # never the pinned form's `uvx shipmill==`
GIT_FORM = "git+https://github.com/shipmill/shipmill@v0"  # the form S-031-30 drops for a person's CLI
PLUGIN_FORM = "uvx shipmill==<plugin version>"  # the docs' form for a person's CLI with the plugin (#2498)


def subcommands() -> set[str]:
    actions = [a for a in _parser()._actions if isinstance(a, argparse._SubParsersAction)]
    assert len(actions) == 1
    return set(actions[0].choices)


def scanned() -> list[Path]:
    """What a reader copies commands from: the README, the top-level docs, and the skills.

    docs/decisions.md is a log that names subcommands in prose; docs/specs, docs/design, and
    docs/postmortems are design records, some of them about commands that don't exist yet.
    """
    docs = [p for p in sorted((ROOT / "docs").glob("*.md")) if p.name != "decisions.md"]
    return [ROOT / "README.md", *docs, *sorted((ROOT / "skills").rglob("*.md"))]


def fenced_lines(text: str) -> list[str]:
    lines: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            inside = not inside
        elif inside:
            lines.append(line)
    return lines


def bare_commands(text: str, subs: set[str]) -> list[str]:
    """Bare `shipmill <subcommand>` shown as a command to run.

    In a fenced block: `shipmill` (optionally with `--repo <path>`) at a command's start, that
    is at the line's start, after a `$ ` prompt, or after `;`, `&&`, `|`, or `$(`.
    In an inline code span: one that follows an imperative "run", or one that carries a flag,
    unless it follows "runs" (prose about what another part runs, such as the gate).
    """
    names = "|".join(sorted(map(re.escape, subs), key=len, reverse=True))
    start = re.compile(rf"(?:^|[;&|]|\$\()\s*(?:\$\s+)?shipmill(?:\s+--repo\s+\S+)?\s+(?:{names})\b")
    found = [line.strip() for line in fenced_lines(text) if start.search(line)]
    folded = " ".join(text.split())
    for m in re.finditer(rf"`(shipmill (?:{names})\b[^`]*)`", folded):
        before = folded[: m.start()]
        if re.search(r"\bruns\s*\(?$", before):
            continue
        if re.search(r"\b[Rr]un\s*\(?$", before) or " --" in m.group(1):
            found.append(m.group(1))
    return found


def bare_hints(text: str, subs: set[str]) -> list[str]:
    """Bare `shipmill <subcommand>` that a string in the package hands a person to run.

    Stricter than bare_commands: in output, a code span is something to type, so any
    `shipmill <subcommand>` span counts, as does a plain one after a colon whose rest is only
    arguments (`<...>`, `{}`, a flag, a path or an owner/repo) up to the clause's end, such as
    "then prove it: shipmill gate <owner/repo>"; "PATH: shipmill worktrees needs ..." is prose.
    """
    names = "|".join(sorted(map(re.escape, subs), key=len, reverse=True))
    folded = " ".join(text.split())
    found = re.findall(rf"`(shipmill (?:{names})\b[^`]*)`", folded)
    plain = re.compile(rf":\s+(shipmill(?:\s+--repo\s+(?:<[^>]*>|\S+))?\s+(?:{names})\b([^;`]*))")
    arg = re.compile(r"<>|\{\}|--\S+|\S*[/.]\S*")
    for m in plain.finditer(folded):
        rest = re.sub(r"<[^>]*>", "<>", m.group(2)).rstrip(" .")
        if all(arg.fullmatch(token) for token in rest.split()):
            found.append(m.group(1).strip())
    return found


def docstrings(tree: ast.Module) -> set[int]:
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, owners)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }


def strings(source: str) -> list[str]:
    """Every string literal in a module but its docstrings; an f-string's fields read as {}"""
    tree = ast.parse(source)
    skip = docstrings(tree)
    skip |= {id(v) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for v in node.values}
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            found.append("".join(str(v.value) if isinstance(v, ast.Constant) else "{}" for v in node.values))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            found.append(node.value)
    return found


def test_the_cli_output_names_shipmill_through_cli_command() -> None:
    """#223, #236: a hint the package prints, raises, or writes into a file names cli_command()
    or the uvx form, never a bare `shipmill` that may not be on PATH"""
    subs = subcommands()
    offenders = {
        str(path.relative_to(ROOT)): hits
        for path in sorted((ROOT / "src" / "shipmill").rglob("*.py"))
        if (hits := [h for s in strings(path.read_text(encoding="utf-8")) for h in bare_hints(s, subs)])
    }
    assert offenders == MOVED_AS_THEY_WERE


# A skill script moved into the package as it was (spec 148) keeps its hints, which name the
# skill's own form, until a change of its output rewrites them
MOVED_AS_THEY_WERE = {
    "src/shipmill/scripts/chains.py": [
        "shipmill unlink",
        "shipmill gh --product <that repo>",
        "shipmill gh --product <the child's repo>",
        "shipmill gh",
    ],
    "src/shipmill/scripts/plans.py": ["shipmill product check"] * 6,
    "src/shipmill/scripts/pr_gate.py": [
        "shipmill window --json --ref {}",
        "shipmill roles --json",
        "shipmill decide classify --pr {} --json",
        "shipmill product check",
        "shipmill review check",
        "shipmill product check",
        "shipmill product check",
        "shipmill product check",
        "shipmill product check",
        "shipmill decide classify",
        "shipmill window",
    ],
    "src/shipmill/scripts/retro.py": ["shipmill product check --ref origin/HEAD --repo {}", "shipmill roles --flags"],
    "src/shipmill/state/intake.py": ["shipmill roles --flags", "shipmill gh --product", "shipmill product show"],
    "src/shipmill/state/setup.py": ["shipmill app-create", "shipmill gate", "shipmill prepare"],
    "src/shipmill/state/triage.py": ["shipmill gh --product", "shipmill gh --product", "shipmill product show"],
    "src/shipmill/state/watch.py": [
        "shipmill operate --approve {}",
        "shipmill init --operate",
        "shipmill status --item N",
        "shipmill status --summary",
        "shipmill queue",
        "shipmill status",
    ],
}


def test_the_string_scan_flags_the_old_hints_and_spares_prose() -> None:
    subs = subcommands()
    flagged = (
        "next: run `shipmill doctor`",
        "next: review the policy, then run `shipmill doctor`",
        "no {}; `shipmill init` writes one",
        "{}, but no {} runs shipmill operate: `shipmill init --operate` writes it",
        "launchd runs on macOS; on Linux, run `shipmill gate` from a systemd timer or cron",
        "no launchd job runs the gate on this host: shipmill launchd {}",
        "then prove it: shipmill --repo <gate checkout> gate <owner/repo> --dry-run",
        "# GitHub records a deployment for each run. With from or health, run `shipmill init\n# --operate`",
    )
    for text in flagged:
        assert bare_hints(text, subs), text
    spared = (
        f"next: run `{LONG} doctor`",
        f"no {{}}; `{LONG} init` writes one",
        f"no launchd job runs the gate on this host: {LONG} launchd {{}}",
        "{} is not on PATH: shipmill worktrees needs `claude agents --json` to see live sessions",
        "{}, but no {} runs shipmill operate",
        "### shipmill operate{}",
        "The shipmill gate found this at {} (from code):",
    )
    for text in spared:
        assert not bare_hints(text, subs), text


def test_the_string_scan_skips_docstrings_and_reads_f_strings() -> None:
    source = 'def f(x):\n    """Run `shipmill doctor` first"""\n    return f"next: run `shipmill {x}`"\n'
    assert strings(source) == ["next: run `shipmill {}`"]


def test_a_doc_that_runs_a_bare_shipmill_gives_the_uvx_form_too() -> None:
    """#236: a bare `shipmill <command>` needs `uv tool install shipmill`; the page or skill that
    shows one also names the uvx form, or defines $CR, for a reader without the install. A
    skill names the pinned form (spec 031); a doc may name the plugin's form (#2498) or `uvx
    shipmill` instead (S-031-30)"""
    subs = subcommands()
    skills = ROOT / "skills"

    def named(text: str, skill: bool) -> bool:
        folded = " ".join(text.split())
        unpinned = LATEST_FORM.search(folded) is not None
        return LONG in folded or (not skill and (PLUGIN_FORM in folded or unpinned))

    offenders = {
        str(path.relative_to(ROOT)): hits
        for path in scanned()
        if (hits := bare_commands(text := path.read_text(encoding="utf-8"), subs))
        and not named(text, skills in path.parents)
    }
    assert offenders == {}


def test_the_scan_flags_a_bare_command_and_spares_prose() -> None:
    subs = subcommands()
    flagged = (
        "```bash\nshipmill status\n```",
        "```bash\nshipmill --repo tmp/gate gate acme/web\n```",
        "```\ncd x && shipmill plan --dry-run\n```",
        "```\n$ shipmill doctor\n```",
        "Then run `shipmill init --operate`.",
        "The summary shows the same; `shipmill operate --dry-run` changes nothing.",
    )
    for text in flagged:
        assert bare_commands(text, subs), text
    spared = (
        f"```bash\n{LONG} status\n$CR app-create --dry-run\n```",
        f"Then run `{LONG} init --operate`.",
        "`shipmill gate` runs `shipmill worktrees --prune` on each tick.",
        "From then on, `shipmill status` answers whether anything is stuck.",
        "```toml\n# shipmill never tags\n```",
    )
    for text in spared:
        assert not bare_commands(text, subs), text


def test_cli_command_is_bare_only_when_path_finds_the_running_install(tmp_path: Path) -> None:
    """#236: a uv tool install (a link on PATH into the running environment) reads bare"""
    env = tmp_path / "tools" / "shipmill"
    (env / "bin").mkdir(parents=True)
    (env / "bin" / "shipmill").touch(mode=0o755)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "shipmill").symlink_to(env / "bin" / "shipmill")
    linked = str(tmp_path / "bin")
    assert cli_command(linked, str(env)) == "shipmill"
    uvx_env = tmp_path / "cache" / "archive-v0" / "abc"
    uvx_env.mkdir(parents=True)
    assert cli_command(linked, str(uvx_env)) == LONG  # another install is on PATH
    assert cli_command("", str(env)) == LONG  # nothing on PATH
    assert cli_command(str(env / "bin"), str(env)) == LONG  # only the environment's own bin
    (tmp_path / "tools" / "shipmill2" / "bin").mkdir(parents=True)
    (tmp_path / "tools" / "shipmill2" / "bin" / "shipmill").touch(mode=0o755)
    assert cli_command(str(tmp_path / "tools" / "shipmill2" / "bin"), str(env)) == LONG  # a sibling, not inside


def test_cli_command_under_uvx_names_the_uvx_form() -> None:
    """#236: uvx puts its cache environment's own bin first on PATH for the run, so that
    `shipmill` resolves into the running environment yet isn't on the user's PATH"""
    scripts = sysconfig.get_path("scripts")
    assert (Path(scripts) / "shipmill").exists() or (Path(scripts) / "shipmill.exe").exists()
    code = "from shipmill import cli_command; print(cli_command())"
    env = {**os.environ, "PATH": scripts}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == LONG


def test_install_md_defines_cr_as_the_plugins_release_and_the_tool_install_after_it() -> None:
    """#2498 (D-160): $CR is the plugin's pinned release; `uv tool install` is for use without
    the plugin, after it"""
    install = (ROOT / "docs" / "install.md").read_text(encoding="utf-8")
    first = install.index("$CR ")
    assert install.index('CR="uvx shipmill==X.Y.Z"') < install.index("uv tool install shipmill") < first
    assert "uv tool upgrade shipmill" in install
    assert "Don't `uv tool install`" not in install and "alias shipmill=" not in install


def test_s031_30_as_d159_amends_it_the_readme_and_install_md_lead_with_the_plugins_release() -> None:
    """#2498 (D-160, superseding S-031-30): the CLI runs as `uvx shipmill==<plugin version>
    <command>` with no global install; `uv tool install shipmill` is for use without the plugin,
    where doctor and status still report a shipmill on PATH that differs from the plugin; never
    the @v0 git form"""
    for name in ("README.md", "docs/install.md"):
        text = " ".join((ROOT / name).read_text(encoding="utf-8").split())
        assert text.index(PLUGIN_FORM) < text.index("uv tool install shipmill"), name
        assert "the one way" not in text and "after each plugin update" not in text, name
        assert "uv tool upgrade shipmill" in text, name
        assert "version differs from the plugin's" in text, name
        assert GIT_FORM not in text, name


def test_install_md_says_how_to_clean_up_old_builds() -> None:
    install = (ROOT / "docs" / "install.md").read_text(encoding="utf-8")
    cleanup = install.split("## Clean up old builds\n", 1)[1]
    assert "`uv cache prune`" in cleanup
    assert "~/.claude/plugins/cache/shipmill/shipmill/<version>/" in cleanup and ".orphaned_at" in cleanup


def test_setup_defines_cr_as_the_pinned_cli() -> None:
    """Spec 031: the pinned form is the one form, in a person's session and a headless one"""
    skill = (ROOT / "skills" / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8")
    first = skill.index("$CR ")
    assert skill.index(f'CR="{LONG}"') < first and "CR=shipmill\n" not in skill
    assert "uv tool install shipmill" in skill and "headless" in skill[:first] and "Bash(uvx *)" in skill[:first]


def test_ship_watch_description_tells_an_agent_how_to_run_the_cli() -> None:
    skill = (ROOT / "skills" / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8")
    front = skill.split("---\n", 2)[1]
    (line,) = [x for x in front.splitlines() if x.startswith("description: ")]
    description = line.removeprefix("description: ")
    assert f"Run the CLI as `{LONG} <command>`" in description
    assert "isn't on PATH" not in description and "headless" in description
    assert ": " not in description, "a colon and a space would break the plain YAML scalar"
    assert len(description) <= 1024, len(description)


def test_ship_watch_description_routes_a_status_question_to_shipmill_status() -> None:
    """#1854: an agent asked "what's the status" sees only the description, so it names the triggers and the command"""
    skill = (ROOT / "skills" / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8")
    front = skill.split("---\n", 2)[1]
    (line,) = [x for x in front.splitlines() if x.startswith("description: ")]
    description = line.removeprefix("description: ")
    for trigger in ('"what\'s the status"', '"what\'s open"', '"who holds what"', '"why is an issue not moving"'):
        assert trigger in description, trigger
    assert " #" not in description, "a space and a hash start a YAML comment, which cuts the plain scalar short"
    assert "`shipmill status`" in description and "`shipmill items show N`" in description
    for kept in ('"watch the repo"', '"babysit releases"', '"watch the fleet"', "Not for triaging a backlog"):
        assert kept in description, kept
