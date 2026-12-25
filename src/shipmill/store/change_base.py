"""The base of a change, read from the checkout's git at a ref (spec 030)"""

from pathlib import PurePosixPath

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.gitrepo import Git
from shipmill.policy.change_base import ChangeBase
from shipmill.policy.settings import Settings
from shipmill.review import REVIEW, Protected, parse
from shipmill.workflows import is_workflow

LOGS = ("DECISIONS.md", "docs/decisions.md")  # the decisions log, the first that exists


def read(git: Git, ref: str, settings: Settings) -> ChangeBase:
    """The base at ref, whose settings are given; a REVIEW.md that doesn't parse there stops it"""

    def text(name: str) -> str:
        found = git.show(ref, name)
        if found is None:
            raise ShipmillError(f"can't read {name} at {ref}")
        return found

    names = [n for n in git.run("ls-tree", "-r", "-z", "--name-only", ref).split("\0") if n]
    protected: dict[str, tuple[Protected, ...]] = {}
    for name in names:
        if PurePosixPath(name).name != REVIEW:
            continue
        rubric, problems = parse(text(name), PurePosixPath(name))
        if problems:
            fix = f"fix it on the default branch (`{cli_command()} review check`)"
            raise ShipmillError(f"{problems[0]} (at {ref}); {fix}")
        protected[name] = rubric.protected
    log = next((text(name) for name in LOGS if name in names), None)
    return ChangeBase(settings, protected, log, {name: text(name) for name in filter(is_workflow, names)})
