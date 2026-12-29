"""The base of a change, read from the checkout's git at a ref (spec 030)"""

from pathlib import PurePosixPath

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision_log import log_files
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.protected import REVIEW, Protected, protected_areas
from shipmill.domain.release.workflow_file import is_workflow
from shipmill.host.decision_file import blobs
from shipmill.host.git import Git
from shipmill.policy import rubric
from shipmill.policy.change_base import ChangeBase
from shipmill.policy.settings import Settings


def read(git: Git, ref: str, settings: Settings) -> ChangeBase:
    """The base at ref, whose settings are given; a REVIEW.md that doesn't parse there stops it.
    `policy.rubric` says whether it does, and the merge gate's reader which areas it lists"""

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
        _, problems = rubric.parse(text(name), name)
        if problems:
            fix = f"fix it on the default branch (`{cli_command()} review check`)"
            raise ShipmillError(f"{problems[0]} (at {ref}); {fix}")
        try:
            protected[name] = tuple(protected_areas(text(name), name))
        except GateError as error:
            raise ShipmillError(f"{error} (at {ref})") from error
    files = log_files(names)
    texts = blobs(git.root, [f"{ref}:{name}" for name in files])
    log = "\n".join((found or b"").decode("utf-8") for found in texts) if files else None
    return ChangeBase(settings, protected, log, {name: text(name) for name in filter(is_workflow, names)})
