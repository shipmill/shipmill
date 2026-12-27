"""Which tests prove a spec's criteria, read from the test files' text: a test named for the criterion
(`test_s007_2_...`), or a comment line naming it after `proves:` (spec 013)"""

import re
import tokenize
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from io import StringIO

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.spec_format import Spec
from shipmill.domain.gate.spec_text import GO_NAME, HASH_PROVES, JS_NAME, PROVEN_ID, PY_NAME, RS_NAME, SLASH_PROVES

JS_SUFFIXES = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")

type Proofs = Mapping[tuple[int, int], Sequence[str]]
"""(spec, criterion) to the places that prove it: `path:line test_name` for a named test, `path:line` for a comment"""


def patterns(path: str) -> tuple[re.Pattern[str], ...]:
    """The patterns that find the proofs of a file by its path in the tree, none for a file that is no test's"""
    name = path.rsplit("/", 1)[-1]
    if name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py")):
        return PY_NAME, HASH_PROVES
    if name.endswith(JS_SUFFIXES) and (".test." in name or ".spec." in name or "__tests__" in path.split("/")):
        return JS_NAME, SLASH_PROVES
    if name.endswith("_test.go"):
        return GO_NAME, SLASH_PROVES
    if name.endswith(".rs"):
        return RS_NAME, SLASH_PROVES
    return ()


def string_lines(path: str, text: str) -> set[int]:
    """The lines of a Python file that sit inside a multi-line string, past its first"""
    inside: set[int] = set()
    opened: list[int] = []
    try:
        for token in tokenize.generate_tokens(StringIO(text).readline):
            kind = tokenize.tok_name[token.type]
            if token.type == tokenize.STRING:
                inside.update(range(token.start[0] + 1, token.end[0] + 1))
            elif kind.endswith("STRING_START"):  # an f-string (3.12+) or t-string (3.14+)
                opened.append(token.start[0])
            elif kind.endswith("STRING_END") and opened:
                inside.update(range(opened.pop() + 1, token.end[0] + 1))
    except (tokenize.TokenError, SyntaxError) as exc:
        raise ShipmillError(f"{path}: not valid Python, so its tests can't be read: {exc}") from exc
    return inside


def proofs_of(path: str, text: str, shown: str) -> list[tuple[tuple[int, int], str]]:
    """Each criterion the test file at path proves, with the place; shown names the file in a refusal"""
    found: list[tuple[tuple[int, int], str]] = []
    quoted = string_lines(shown, text) if path.endswith(".py") else set()
    for pattern in patterns(path):
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            if line in quoted:
                continue  # a fixture inside a multi-line string, not a test
            groups = [g for g in match.groups() if g is not None]
            if pattern in (HASH_PROVES, SLASH_PROVES):
                found += [((int(m[1]), int(m[2])), f"{path}:{line}") for m in PROVEN_ID.finditer(groups[0])]
            else:
                name, spec, criterion = groups[:3]
                found.append(((int(spec), int(criterion)), f"{path}:{line} {name}"))
    return found


@dataclass(frozen=True, slots=True)
class CoveredCriterion:
    """A criterion and the places that prove it; a dropped one needs none"""

    id: str
    text: str
    proofs: tuple[str, ...]
    dropped: bool

    @property
    def missing(self) -> bool:
        return not self.proofs and not self.dropped


@dataclass(frozen=True, slots=True)
class CoveredSpec:
    """A spec's criteria with their proofs, its own format problems, and each criterion a test names that
    the spec lacks"""

    id: str
    title: str
    status: str
    problems: tuple[str, ...]
    criteria: tuple[CoveredCriterion, ...]
    unknown: tuple[CoveredCriterion, ...]

    @property
    def proven(self) -> bool:
        return not self.problems and not self.unknown and not any(c.missing for c in self.criteria)


def covered(spec: Spec, problems: Sequence[str], found: Proofs) -> CoveredSpec:
    """The spec against the tests' proofs; problems are those of every spec read"""
    known = {c.number for c in spec.criteria}
    return CoveredSpec(
        spec.id,
        spec.title,
        spec.status,
        tuple(problem for problem in problems if problem.startswith(f"{spec.path}:")),
        tuple(
            CoveredCriterion(
                f"{spec.id}-{c.number}", c.text, tuple(sorted(found.get((spec.number, c.number), ()))), c.dropped
            )
            for c in spec.criteria
        ),
        tuple(
            CoveredCriterion(f"{spec.id}-{named}", "", tuple(places), False)
            for (number, named), places in sorted(found.items())
            if number == spec.number and named not in known
        ),
    )
