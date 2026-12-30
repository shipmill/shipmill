"""A spec file's text (spec 030) and the tests that prove it, as the `spec` commands and the merge gate read
them: its status, its criteria, the files its Behaviour names, and the criterion ids a test names"""

import re
from pathlib import PurePosixPath

from shipmill.domain.items.allowed_files import files_problem

SPEC_PATH = re.compile(r"docs/specs/[0-9]{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
STATUS = re.compile(r"^status: (\S+)$")
CRITERION = re.compile(r"^- S-(\d{3,})-(\d+): (\S.*)$")
APPROVED_STATUSES = ("approved", "built")  # a spec whose Behaviour a change asks about (D-81, #1311)
CHECKED_SECTIONS = ("Behaviour", "Acceptance criteria")
"""The sections whose code spans name what the build changes (spec 099, D-139)"""

PY_NAME = re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+(test_s(\d{3,})_(\d+)(?!\d)\w*)[ \t]*\(", re.MULTILINE)
JS_NAME = re.compile(
    r"^[ \t]*(?:(?:it|test)(?:\.\w+)*[ \t]*\([ \t]*['\"`]((?:test_)?s(\d{3,})_(\d+)(?!\d)[^'\"`\n]*)"
    r"|(?:export[ \t]+)?(?:async[ \t]+)?function[ \t]+(test_s(\d{3,})_(\d+)(?!\d)\w*)[ \t]*\()",
    re.MULTILINE,
)
GO_NAME = re.compile(r"^[ \t]*func[ \t]+(Test_?[Ss](\d{3,})_(\d+)(?!\d)\w*)[ \t]*\(", re.MULTILINE)
RS_NAME = re.compile(
    r"^[ \t]*(?:pub[ \t]+)?(?:async[ \t]+)?fn[ \t]+(test_s(\d{3,})_(\d+)(?!\d)\w*)[ \t]*\(", re.MULTILINE
)
HASH_PROVES = re.compile(r"^[ \t]*#[ \t]*proves:[ \t]*(.+)$", re.MULTILINE)
SLASH_PROVES = re.compile(r"^[ \t]*//[ \t]*proves:[ \t]*(.+)$", re.MULTILINE)
PROVEN_ID = re.compile(r"S-(\d{3,})-(\d+)(?!\d)")

SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL)
# A name, a dot, and a file's extension, so that a code name (`Policy.parse`), a host
# (`github.com`), or a version (`0.19.0`, `X.Y.Z`) reads as no path
EXTENSION = re.compile(
    r"^.+\.(?:md|mdx|rst|txt|py|pyi|json|jsonl|toml|ya?ml|lock|cfg|ini|conf|env|sh|bash|zsh|ps1|[cm]?js|jsx|"
    r"[cm]?ts|tsx|vue|svelte|html|s?css|svg|png|jpe?g|gif|ico|pdf|xml|plist|[ct]sv|sql|log|t?gz|tar|zip|whl|"
    r"rs|go|mod|sum|rb|pl|php|lua|java|kt|swift|[ch]|cc|[ch]pp|cs|tf|hcl|pem|crt|patch|diff|tmpl|j2|ipynb|"
    r"service|timer)$",
    re.IGNORECASE,
)
_HEADING = re.compile(r"^## (.+?)\s*$")
_GLOB = frozenset("*?[{")
_PROOF_SCRIPT = re.compile(r"(?:.*/)?skills/github-pr-triage/scripts/test_proof\.py")  # matched, never loaded (S-148-9)
_NOT_TESTS = frozenset({"conftest.py", "__init__.py"})  # fixtures and package setup every test runs


def spec_status(text: str) -> str | None:
    """The spec's first `status: <word>` line; None without one"""
    return next((found[1] for line in text.splitlines() if (found := STATUS.match(line)) is not None), None)


def spec_criteria(text: str, path: str) -> frozenset[str]:
    """The ids of the criteria the spec at path gives under its own number"""
    own = int(path.rsplit("/", 1)[-1].split("-")[0])
    found = (CRITERION.match(line) for line in text.splitlines())
    return frozenset(_id(m[1], m[2]) for m in found if m is not None and int(m[1]) == own)


def spec_paths(text: str) -> list[str]:
    """The relative paths the spec writes in code spans in its Behaviour or Acceptance criteria (S-122-7): a
    span with no white space or glob character that a `Files:` line could name, and that holds a `/` or
    ends in a file's extension; a folder, ending in `/`, is none"""
    section, lines = "", []
    for line in text.splitlines():
        heading = _HEADING.match(line)
        if heading is not None:
            section = heading[1]
        elif section in CHECKED_SECTIONS:
            lines.append(line)
    spans = (span.strip() for _, span in SPAN.findall("\n".join(lines)))
    return [span for span in spans if _names_file(span)]


def _names_file(span: str) -> bool:
    if not span or any(c.isspace() or c in _GLOB for c in span) or span.startswith("-") or span.endswith("/"):
        return False
    return not files_problem([span]) and ("/" in span or EXTENSION.match(span) is not None)


def proof_script(path: str) -> bool:
    """Whether a path is shipmill's own skill script test_proof.py, a program its name makes look like a test
    (#3795), in any folder a repo keeps the skills in. That one file alone: another repo may keep its tests
    beside its scripts, a skill's too"""
    return _PROOF_SCRIPT.fullmatch(path) is not None


def is_test_file(path: str) -> bool:
    """A test file (S-122-8): under a tests/ directory, or named test_* or *_test.*; never one
    under .github/ (a workflow), nor a conftest.py or __init__.py, which other tests import, nor
    the skill's script named test_proof.py (proof_script)"""
    pure = PurePosixPath(path)
    if pure.parts[0] == ".github" or pure.name in _NOT_TESTS:
        return False
    if "tests" in pure.parts[:-1]:
        return True
    return not proof_script(path) and (pure.name.startswith("test_") or pure.stem.endswith("_test"))


def proven_ids(text: str) -> frozenset[str]:
    """The criterion ids a text names by a test's name or a `proves:` line"""
    ids = {_id(m[2], m[3]) for pattern in (PY_NAME, GO_NAME, RS_NAME) for m in pattern.finditer(text)}
    ids |= {_id(m[2] or m[5], m[3] or m[6]) for m in JS_NAME.finditer(text)}
    lines = (line[1] for pattern in (HASH_PROVES, SLASH_PROVES) for line in pattern.finditer(text))
    return frozenset(ids | {_id(*pair) for line in lines for pair in PROVEN_ID.findall(line)})


def _id(spec: str, criterion: str) -> str:
    return f"S-{int(spec):03d}-{int(criterion)}"
