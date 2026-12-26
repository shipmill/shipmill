"""`shipmill script specs coverage` (spec 013): each criterion of every built spec with the tests that prove it.
A test proves S-007-2 by its name, `test_s007_2_...`, or by a comment line that names the id after `proves:`.
CI runs it"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.spec_format import spec_number
from shipmill.domain.gate.spec_proofs import CoveredSpec, covered
from shipmill.host.spec_folder import DEFAULT_DIR, SpecFolder, proofs

NAME = "script specs coverage"
HELP = "each criterion of every built spec with the tests that prove it; exits 1 when one has none"


class Outcome(StrEnum):
    """NO_SPECS: no specs folder. NONE_BUILT: no spec to cover"""

    COVERED = "covered"
    NO_SPECS = "no_specs"
    NONE_BUILT = "none_built"
    MISSING = "missing"


@dataclass(frozen=True, slots=True)
class Coverage(ops.Result):
    """Each spec with its criteria's proofs"""

    outcome: Outcome
    specs: tuple[CoveredSpec, ...]


def read(root: Path, directory: Path, under: Path, wanted: Sequence[str]) -> Coverage:
    """The built specs of the checkout at root, or those wanted whatever their status, against the tests in
    its folder under"""
    if not (root / under).is_dir():
        raise ShipmillError(f"no folder {under} to look for tests in")
    folder = SpecFolder(root, directory)
    if not wanted and not folder.exists():
        return Coverage(NAME, Outcome.NO_SPECS, ())
    specs, problems = folder.load()
    numbers = {spec_number(name) for name in wanted}
    missing = sorted(numbers - {s.number for s in specs})
    if missing:
        raise ShipmillError(f"no spec {', '.join(f'S-{n:03d}' for n in missing)} in {directory}")
    chosen = [s for s in specs if (s.number in numbers if numbers else s.status == "built")]
    if not chosen:
        return Coverage(NAME, Outcome.NONE_BUILT, ())
    found = proofs(root, under)
    rows = tuple(covered(spec, problems, found) for spec in chosen)
    return Coverage(NAME, Outcome.COVERED if all(row.proven for row in rows) else Outcome.MISSING, rows)


def run(argv: Sequence[str]) -> Coverage:
    parser = arguments(NAME, f"Print {HELP}, or when a test names a criterion its spec lacks.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="the specs folder (default: docs/specs)")
    parser.add_argument("--root", type=Path, default=Path("."), help="where the tests are (default: .)")
    parser.add_argument("--spec", action="append", default=[], metavar="NNN", help="check this spec, built or not")
    args = parser.parse_args(argv)
    return read(args.repo, args.dir, args.root, args.spec)
