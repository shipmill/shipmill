"""The texts `state setup` reads by pattern: a workflow file's jobs, an [agents] prompt's skill calls and a
rules file's lines. A workflow is read without a YAML library: the block mappings one is written in, by their
indentation, which is all a job's `runs-on` needs"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from shipmill.domain.errors import ShipmillError

RELEASE_JOB = re.compile(r"(?:^|/)\.github/workflows/(?:prepare|land)\.ya?ml(?:@\S*)?$")
"""What a job that calls shipmill's prepare or land workflow uses, from a repo or a local copy"""
KEY = re.compile(r"^\s*(\"[^\"]*\"|'[^']*'|[^\s#'\"-][^:#]*?)\s*:(?:\s+(.*))?$")
SINGLE = re.compile(r"^'((?:[^']|'')*)'\s*(?:#.*)?$")
DOUBLE = re.compile(r'^("(?:[^"\\]|\\.)*")\s*(?:#.*)?$')
COMMENT = re.compile(r"\s+#")
FLOW = re.compile(r"^\[(.*)\]\s*(?:#.*)?$")
ITEM = re.compile(r"^\s*-\s+(.*)$")
UNRELEASED = re.compile(r"\bUnreleased\b")
EXPRESSION = "${{"  # a value only the run resolves
DEFAULT_RUNNER = frozenset({"ubuntu-latest"})  # what prepare.yml and land.yml run on unless given

type Runner = frozenset[str]
"""The labels a job's `runs-on` asks for, in lower case, as GitHub compares them"""


@dataclass(slots=True)
class Value:
    """A key's value: what stands on its line, and the lines under it"""

    inline: str
    under: list[str] = field(default_factory=list)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _keys(lines: Sequence[str]) -> dict[str, Value]:
    """The keys of a block mapping at its own indent. A sequence's item at the key's indent is the key's"""
    held = [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
    found: dict[str, Value] = {}
    if not held:
        return found
    depth, key = _indent(held[0]), None
    for line in held:
        if _indent(line) < depth:
            break
        if _indent(line) > depth or line.lstrip().startswith("- "):
            if key is not None:
                found[key].under.append(line)
            continue
        pair = KEY.match(line)
        key = None if pair is None else pair[1].strip("\"'")
        if key is not None and pair is not None:
            found[key] = Value((pair[2] or "").strip())
    return found


def _scalar(text: str) -> str:
    """A value on one line: a quoted one unquoted, a plain one without its comment"""
    if single := SINGLE.match(text):
        return single[1].replace("''", "'")
    if double := DOUBLE.match(text):
        return str(json.loads(double[1]))
    return COMMENT.split(text, maxsplit=1)[0].strip()


def jobs(text: str) -> dict[str, dict[str, Value]]:
    """Each job of a workflow, as its keys"""
    top = _keys(text.splitlines())
    return {name: _keys(job.under) for name, job in _keys(top["jobs"].under).items()} if "jobs" in top else {}


def job_runner(value: Value) -> Runner | None:
    """What a job's `runs-on` asks for: a label, or a list of them; None for an expression or a runner
    group's mapping, which can't be compared"""
    if flow := FLOW.match(value.inline):
        labels = [_scalar(item.strip()) for item in flow[1].split(",") if item.strip()]
    elif value.inline and not value.inline.startswith("#"):
        labels = [_scalar(value.inline)]
    else:
        items = [ITEM.match(line) for line in value.under]
        labels = [_scalar(item[1].strip()) for item in items if item is not None]
        if len(labels) != len(items):
            return None
    if not labels or any(not label or EXPRESSION in label for label in labels):
        return None
    return frozenset(label.casefold() for label in labels)


def release_runners(text: str, where: str) -> tuple[Runner, ...]:
    """The runners a release workflow gives shipmill's jobs, but the default: the `runs-on` input takes a
    label or a quoted JSON list of them, and anything else is refused. An expression is left out"""
    found: list[Runner] = []
    for name, keys in jobs(text).items():
        if "uses" not in keys or "with" not in keys or not RELEASE_JOB.search(_scalar(keys["uses"].inline)):
            continue
        given = _keys(keys["with"].under).get("runs-on")
        if given is None:
            continue
        if given.inline.startswith("[") or not given.inline or given.under:
            raise ShipmillError(
                f"{where}: job {name} passes runs-on as a YAML list; the input takes a label or a quoted JSON list"
            )
        value = _scalar(given.inline)
        if EXPRESSION in value:
            continue
        runner = _runner(value, f"{where}: job {name}'s runs-on {value!r}")
        if runner != DEFAULT_RUNNER and runner not in found:
            found.append(runner)
    return tuple(found)


def _runner(value: str, what: str) -> Runner:
    labels: object = [value]
    if value.startswith("["):
        try:
            labels = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ShipmillError(f"{what} starts with '[' but isn't JSON: {exc.msg}") from None
    if not isinstance(labels, list) or not labels or not all(isinstance(label, str) and label for label in labels):
        raise ShipmillError(f"{what} is not a label or a non-empty JSON list of labels")
    return frozenset(label.casefold() for label in labels)


def bare_calls(prompt: str, skills: Sequence[str]) -> tuple[str, ...]:
    """The skills a prompt calls as /<name>, each once in order. /shipmill:<name>, a path such as
    skills/<name>/ and a longer name are no such call"""
    if not skills:
        return ()
    names = "|".join(re.escape(name) for name in skills)
    return tuple(dict.fromkeys(re.findall(rf"(?<![\w/:.-])/({names})(?![\w/-])", prompt)))


def unreleased_lines(text: str) -> tuple[int, ...]:
    """The numbers of the lines that mention Unreleased"""
    return tuple(number for number, line in enumerate(text.splitlines(), start=1) if UNRELEASED.search(line))
