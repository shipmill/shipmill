"""What `script specs check` holds a repo's specs to, read from the working tree: each spec's format, the
decisions it names against the log, and the goals it serves against the direction (specs 013, 024 and 106)"""

from pathlib import Path

from shipmill.domain.gate import spec_format
from shipmill.domain.gate.spec_format import Spec
from shipmill.host.checkout import working_tree
from shipmill.host.spec_code import log_states
from shipmill.host.spec_folder import DEFAULT_DIR, SpecFolder
from shipmill.policy import direction
from shipmill.policy.direction import DIRECTION, GoalForm


def problems(root: Path, directory: Path = DEFAULT_DIR, decisions: Path | None = None) -> tuple[str, ...] | None:
    """Every problem of the checkout's specs, a line each; None when it has no specs folder"""
    folder = SpecFolder(root, directory)
    if not folder.exists():
        return None
    specs, found = folder.load()
    log = log_states(root, decisions)
    found += spec_format.check_decisions(specs, None if log is None else log[1])
    return (*found, *_serves(root, specs))


def _serves(root: Path, specs: list[Spec]) -> list[str]:
    """The specs' serves lines against the direction, or each rule the direction breaks, since no goal of a
    broken one can be told; nothing in a repo without one"""
    if not (root / DIRECTION).is_file():
        return []
    reading = direction.read(working_tree(root))
    if reading.direction is None:
        return [str(problem) for problem in reading.problems]
    ended = (goal.id for goal in reading.direction.goals if isinstance(form := goal.form, GoalForm) and form.end)
    ids = (item.id for item in reading.direction.all_items())
    return spec_format.check_serves(specs, frozenset(map(str, ids)), frozenset(map(str, ended)))
