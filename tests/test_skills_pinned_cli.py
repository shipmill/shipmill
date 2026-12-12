"""#2530 (D-160): no skill's fenced command block runs a bare `shipmill <command>`, which the
delivery hook refuses in every repo; a skill writes the pinned `uvx shipmill==<version>` form"""

import re
from pathlib import Path

from tests.test_cli_docs import fenced_lines, subcommands

ROOT = Path(__file__).resolve().parents[1]


def fenced_bare(text: str, subs: set[str]) -> list[str]:
    """Each fenced line that runs a bare `shipmill <subcommand>`: at the line's start, after a
    `$ ` prompt, or after `;`, `&&`, `|`, or `$(`, as test_cli_docs.bare_commands reads a block;
    a code span inside a block (a comment template's text) is not a command"""
    names = "|".join(sorted(map(re.escape, subs), key=len, reverse=True))
    start = re.compile(rf"(?:^|[;&|]|\$\()\s*(?:\$\s+)?shipmill(?:\s+--repo\s+\S+)?\s+(?:{names})\b")
    return [line.strip() for line in fenced_lines(text) if start.search(line)]


def test_2530_no_skill_runs_a_bare_shipmill_in_a_command_block() -> None:
    subs = subcommands()
    offenders = {
        str(path.relative_to(ROOT)): hits
        for path in sorted((ROOT / "skills").rglob("*.md"))
        if (hits := fenced_bare(path.read_text(encoding="utf-8"), subs))
    }
    assert offenders == {}


def test_2530_the_scan_flags_a_bare_block_and_spares_the_pinned_form_and_prose() -> None:
    subs = subcommands()
    assert fenced_bare("```bash\nshipmill gh issue close 1\n```", subs)
    assert fenced_bare("```bash\ncd x && shipmill product show\n```", subs)
    assert not fenced_bare("```bash\nuvx shipmill==<version> gh issue close 1\n```", subs)
    assert not fenced_bare("```bash\nuvx shipmill==1.2.3 product show\n```", subs)
    assert not fenced_bare("```markdown\nSee `shipmill status --item 3`.\n```", subs)
    assert not fenced_bare("Then run `shipmill gh issue close 1`.", subs)
