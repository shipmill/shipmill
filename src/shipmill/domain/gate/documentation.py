"""Which changed files are documentation, so a pull request of them needs no review (spec 055) and one
behind them alone needs no rebase (D-151)"""

from shipmill.domain.gate.spec_text import SPEC_PATH

SUFFIXES = (".md", ".mdx", ".rst")
"""Outside `docs/`: a .txt there is code (#2406)"""
TEST_FOLDERS = frozenset({"tests", "test", "fixtures", "fixture"})
"""Their markdown is what a test reads (#2406)"""
INSTRUCTION_DIRS = ("skills/", ".claude/", ".claude-plugin/")
"""The agents' instructions: code to review"""
INSTRUCTION_NAMES = frozenset({"CLAUDE.md", "AGENTS.md", "REVIEW.md"})
SPEC_BUILT = "+status: built"
"""A patch's added line that sets a spec built, as a spec's status is read"""


def documentation(path: str) -> bool:
    """Whether a changed file is documentation: a path under `docs/`, or, outside it, a name ending .md,
    .mdx or .rst with no folder of a test's on its path; never the agents' instructions"""
    folders, _, name = path.rpartition("/")
    if path.startswith(INSTRUCTION_DIRS) or name in INSTRUCTION_NAMES:
        return False
    if path.startswith("docs/"):
        return True
    return name.endswith(SUFFIXES) and TEST_FOLDERS.isdisjoint(folders.split("/"))


def builds_spec(path: str, patch: str | None) -> bool:
    """Whether a changed file is a spec its patch sets to built (#1486), which needs a review. A patch
    GitHub omitted (None) reads as one"""
    if SPEC_PATH.fullmatch(path) is None:
        return False
    return patch is None or SPEC_BUILT in patch.splitlines()
