"""#3069: a repeated `--files` collects every path instead of keeping only the last list"""

from .conftest import Repo
from .test_decide_cli import commit, run, zones_of


def test_decide_classify_collects_every_repeated_files_flag(repo: Repo) -> None:
    commit(repo)
    found = run(repo, "--files", "docs/product.md", "--files", ".github/a.yml", "src/x.py")
    assert zones_of(found) == {"direction": "never", "security": "ask"}
