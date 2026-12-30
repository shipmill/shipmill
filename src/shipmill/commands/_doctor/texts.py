"""The texts `doctor` reads by pattern, each a file of the repository or a program's own line: workflow files,
the plugin's versions row, gitleaks' version, an [agents] prompt's words"""

import re
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.session_launch import HEADLESS_TOOLS
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.downstream import INPUTS, RUN_NAME_RULE, declares_sha
from shipmill.domain.release.workflow_file import Job, grants, jobs
from shipmill.domain.release.workflow_file import calls as called_by

BOT_WORKFLOWS = ("prepare.yml", "land.yml")


LOCAL_USES = re.compile(r"uses:\s*\./\.github/workflows/(?P<file>[\w.-]+\.ya?ml)")


# SHIPMILL_VERSION's latest release and the install a session in the gate's folder loads
LATEST = re.compile(r"^latest (v\d+\.\d+\.\d+);")


SESSION_LOADS = re.compile(r"; a session loads (\w+) (\d+\.\d+\.\d+\S*) \(")


_DOWNSTREAM_USES = "shipmill/shipmill/.github/workflows/downstream.yml"  # the reusable workflow the caller calls


_RUN_NAME = re.compile(r"^run-name:.*\binputs\.shipmill-id\b", re.MULTILINE)


def uncommented(text: str) -> str:
    """The text with each line's comment cut: a # at the line's start or after a space"""
    return "\n".join(re.sub(r"(?:^|\s)#.*$", "", line) for line in text.splitlines())


def takes_input(text: str, event: str, name: str) -> bool:
    """Whether a workflow's event block declares the input; a text check, not a YAML parse"""
    # the block runs to the first line indented no deeper than the event; a blank line doesn't end it
    m = re.search(
        rf"^(?P<indent>[ \t]*){event}:[ \t]*(?:#.*)?$(?P<body>(?:\n(?:(?P=indent)[ \t]+.*|[ \t]*$))*)", text, re.M
    )
    return m is not None and re.search(rf"^\s+{name}:", m["body"], re.MULTILINE) is not None


def on_push(text: str) -> bool:
    """Whether a workflow runs on `push`: `on: push`, `on: [push, ...]`, or a `push` key (or
    list item) directly under `on:`; a text check, not a YAML parse. The block runs to the first
    line at column 0 that is neither a comment nor a list item (`on:\n- push` is valid YAML)"""
    m = re.search(
        r"""^["']?on["']?:[ \t]*(?P<inline>[^#\n]*)(?:#.*)?$(?P<body>(?:\n(?:[ \t#].*|-(?:[ \t].*)?|[ \t]*)$)*)""",
        text,
        re.M,
    )
    if m is None:
        return False
    if m["inline"].strip():
        return re.search(r"(?<![\w-])push(?![\w-])", m["inline"]) is not None
    keys = [line for line in m["body"].splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if not keys:
        return False
    indent = len(keys[0]) - len(keys[0].lstrip())
    return any(
        len(line) - len(line.lstrip()) == indent and re.match(r"(?:-[ \t]*)?push(?::|[ \t]*$|[ \t]+#)", line.strip())
        for line in keys
    )


# the guard a deploy workflow runs: a line that compares the run's ref (github.ref or
# GITHUB_REF; ref_name doesn't tell a branch from a tag) with refs/tags/<tag>, in either order
REF_GUARD = re.compile(r"^(?=.*(?:\bgithub\.ref|\bGITHUB_REF)\b)(?=.*refs/tags/).*$", re.MULTILINE)


def starts(text: str, workflow: str) -> bool | None:
    """Whether a deploy workflow starts the workflow with -f dry-run=false: False when it
    starts it only as a dry run, None when it doesn't start it. A text check that reads a
    command's backslash-continued lines as one"""
    command = re.compile(rf"\bgh\s+workflow\s+run\s+(?:\S*/)?{re.escape(workflow)}(?![\w.-])")
    lines = [line for line in text.replace("\\\n", " ").splitlines() if command.search(line)]
    if not lines:
        return None
    return any(re.search(r"\bdry-run=false\b", line) for line in lines)


def sets_environment(path: Path, seen: set[Path]) -> bool:
    """Whether a job sets environment: as one of its own keys (not a step's `with:` or an
    `env:` entry), directly or in a local reusable workflow the job calls; a text check"""
    if path in seen or not path.is_file():
        return False
    seen.add(path)
    # the body runs to the first line that starts at column 0; a blank line doesn't end it
    jobs = re.search(r"^jobs:[ \t]*(?:#.*)?$(?P<body>(?:\n(?:[ \t#].*)?)*)", path.read_text(encoding="utf-8"), re.M)
    job_indent: int | None = None
    key_indent: int | None = None
    for line in jobs["body"].splitlines() if jobs else ():
        key = line.strip()
        if not key or key.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if job_indent is None or indent <= job_indent:
            job_indent, key_indent = indent, None  # a job's id
            continue
        if key_indent is None:
            key_indent = indent
        if indent != key_indent:
            continue
        if key.startswith("environment:"):
            return True
        if (local := LOCAL_USES.match(key)) and sets_environment(path.parent / local["file"], seen):
            return True
    return False


LOCAL_OPERATE = re.compile(rf"^\s+uses:\s*\./\.github/workflows/{re.escape(OPERATE_CALLER.name)}\b", re.MULTILINE)


def _calling(text: str, workflow: str) -> list[Job]:
    """The jobs whose own `uses:` key calls the workflow, read from the workflow's jobs, so a
    commented-out call or a `uses:` inside a step's string is no call"""
    called = re.compile(rf"\S*/\.github/workflows/{re.escape(workflow)}(?:@\S*)?")
    return [job for job in jobs(text) if called.fullmatch(called_by(text, job) or "")]


def job_grants(text: str, workflow: str, permission: str) -> bool | None:
    """Whether the caller's job that calls shipmill's workflow grants `<permission>: write`, in
    its own `permissions` or else the file's top-level one; None when no job calls it"""
    found = _calling(text, workflow)
    return grants(text, found[0], permission) if found else None


def downstream_lacks(text: str) -> list[str]:
    """What a downstream's workflow lacks of the interface `downstream start` and `collect`
    need: the workflow_dispatch trigger, its three inputs, and a run-name carrying
    inputs.shipmill-id. A text check, not a YAML parse"""
    body = uncommented(text)
    missing = []
    if not re.search(r"\bworkflow_dispatch\b", body):
        missing.append("the workflow_dispatch trigger")
    absent = [name for name in INPUTS if not takes_input(body, "workflow_dispatch", re.escape(name))]
    if absent:
        missing.append(f"the workflow_dispatch input{'' if len(absent) == 1 else 's'} {', '.join(absent)}")
    if not _RUN_NAME.search(body):
        missing.append(f"a run-name containing inputs.shipmill-id ({RUN_NAME_RULE.removeprefix('its ')})")
    return missing


# the words an [agents] prompt once set land = "act" with: "merge when green", or "land" as a word (D-232)
_LANDS = re.compile(r"\b(?:merge\s+when\s+green|land)\b", re.IGNORECASE)


def says_land(prompt: str) -> bool:
    """Whether an [agents] prompt holds the words that set land's level before D-232"""
    return _LANDS.search(prompt) is not None


GITLEAKS_FLOOR = (8, 19)  # the least gitleaks the check runs


GITLEAKS_VERSION = re.compile(r"v?(\d+)\.(\d+)(?:\.\d+)?")


# The programs a headless session runs as a Bash call of their own, its allowlist's Bash rules: a
# test_proof.py command led by one needs no [hooks] uv_run entry, but uv's own `uv run`
RUNS_ITSELF = frozenset(re.findall(r"Bash\((\S+) \*\)", HEADLESS_TOOLS))


def calls(text: str, workflow: str) -> bool:
    """Whether a workflow's job calls shipmill's reusable workflow with its own `uses:` key"""
    return bool(_calling(text, workflow))


@dataclass(frozen=True, slots=True)
class CallerFaults:
    """What a library's downstream caller lacks, and whether it declares the sha input"""

    missing: tuple[str, ...]
    sha: bool


def caller_faults(written: str) -> CallerFaults:
    """The triggers, the call and the permissions the caller of downstream.yml needs. A text check, not a YAML
    parse. A person's start is pinned to the head they read: a caller with neither half of the sha input is one
    written before it, which still starts unpinned (S-032-20); one half is broken"""
    text = uncommented(written)
    missing = [
        f"the {t} trigger" for t in ("pull_request_target", "workflow_dispatch") if not re.search(rf"\b{t}\b", text)
    ]
    if not re.search(rf"^\s+uses:\s*{re.escape(_DOWNSTREAM_USES)}@", text, re.MULTILINE):
        missing.append(f"the call to {_DOWNSTREAM_USES}")
    for permission in ("actions", "checks"):
        if not re.search(rf"^\s*(?:{permission}:\s*write|permissions:\s*write-all)\b", text, re.MULTILINE):
            missing.append(f"{permission}: write")
    declared = declares_sha(text)
    passed = re.search(r"^\s+sha:\s*\$\{\{\s*inputs\.sha\s*\}\}\s*$", text, re.MULTILINE) is not None
    if declared != passed or missing:
        if not declared and "the workflow_dispatch trigger" not in missing:
            missing.append("the workflow_dispatch input sha")
        if not passed:
            missing.append("sha: ${{ inputs.sha }} passed to the reusable workflow")
    return CallerFaults(tuple(missing), declared)
