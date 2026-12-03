"""#1922, D-130: in a repo whose config has [agents], `shipmill gh` posts no needs-decision
question without a zone line naming a known zone id among its marker lines at the top, and every
needs-decision template in the skills carries one"""

import io
import re
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.decide import ReleaseZone, Zone
from shipmill.errors import ReleaseError

from .conftest import guarded_home
from .test_app import REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, Runner, checkout, default_branch
from .test_app_token import FAKE_GH, MintApi, executable


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


HOST_IDENTITY = '[agents]\nprompt = "/t"\nidentity = "host"\n'
MARKER = "<!-- shipmill:needs-decision -->"
QUESTION = "@romamo Decision needed: rename the flag?\n\n1. Rename it (recommended): clearer\n2. Keep it: no churn\n"
NO_ZONE = f"{MARKER}\n{QUESTION}"
UNKNOWN_ID = f"{MARKER}\n<!-- shipmill:zone nowhere -->\n{QUESTION}"
ZONE_UNKNOWN = f"{MARKER}\n<!-- shipmill:zone unknown -->\n{QUESTION}"
ZONE_SCOPE = f"{MARKER}\n<!-- shipmill:zone scope -->\n{QUESTION}"
ZONE_AFTER_MARKER = f"{MARKER}\n<!-- shipmill:direction-recheck G-2 -->\n<!-- shipmill:zone scope -->\n{QUESTION}"
ZONE_BELOW_TEXT = f"{MARKER}\n@romamo Decision needed: rename it?\n<!-- shipmill:zone scope -->\n"  # not at the top
RELAY_REFUSED = (
    f"{MARKER}\n<!-- shipmill:zone rule-departure -->\n<!-- shipmill:relay-refused format -->\n"
    f"Relay not counted: format\n{QUESTION}"
)
RELEASE_STAGE = f"{MARKER}\n<!-- shipmill:zone upgrade -->\n{QUESTION}"


def _how(tmp_path: Path, how: str, body: str) -> tuple[list[str], str]:
    """args writing body as how says, and the stdin they read"""
    path = tmp_path / "body.md"
    path.write_text(body, encoding="utf-8")
    given: dict[str, tuple[list[str], str]] = {
        "issue-comment": (["issue", "comment", "5", "--body-file", str(path)], ""),
        "issue-comment-inline": (["issue", "comment", "5", "--body", body], ""),
        "stdin": (["issue", "comment", "5", "--body-file", "-"], body),
        "issue-create": (["issue", "create", "--title", "t", "--body-file", str(path)], ""),
        "pr-review": (["pr", "review", "5", "--comment", "--body-file", str(path)], ""),
        "close": (["issue", "close", "5", "--comment", body], ""),
        "api-comment": (["api", f"repos/{REPO}/issues/5/comments", "-F", f"body=@{path}"], ""),
        "api-issue": (["api", f"repos/{REPO}/issues", "-f", "title=t", "-f", f"body={body}"], ""),
    }
    return given[how]


HOWS = [
    "issue-comment",
    "issue-comment-inline",
    "stdin",
    "issue-create",
    "pr-review",
    "close",
    "api-comment",
    "api-issue",
]


def _gh(root: Path, tmp_path: Path, host: Host, args: list[str], stdin: str, runner: Runner, read: str = "") -> int:
    """args through shipmill gh, as the App when the config sets app_id; gh's reads answer read"""
    leading = (
        ["--app-key", str(key_file(tmp_path))]
        if "app_id" in (root / ".github" / "shipmill.toml").read_text(encoding="utf-8")
        else []
    )
    return main(
        ["--repo", str(root), "gh", *leading, *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
        gh_feed=lambda argv, env, fed: runner(argv, env),
        gh_capture=lambda argv, env: (0, read),
        stdin=io.StringIO(stdin),
    )


@pytest.mark.parametrize("config", [WITH_APP, HOST_IDENTITY], ids=["app", "host"])
@pytest.mark.parametrize("how", HOWS)
@pytest.mark.parametrize(
    ("body", "found"),
    [
        (NO_ZONE, "carries no zone line"),
        (UNKNOWN_ID, "names nowhere, no zone id"),
        (ZONE_BELOW_TEXT, "carries no zone line"),
    ],
    ids=["no-zone", "unknown-id", "below-the-text"],
)
def test_1922_a_question_without_a_known_zone_exits_2_before_gh(
    tmp_path: Path, host: Host, config: str, how: str, body: str, found: str
) -> None:
    root = checkout(tmp_path, config)
    args, stdin = _how(tmp_path, how, body)
    runner = Runner()
    api = MintApi()
    with pytest.raises(ReleaseError, match=rf"{found}.*D-130.*<!-- shipmill:zone <id> -->.*The zone line") as raised:
        main(
            ["--repo", str(root), "gh", *(["--app-key", str(key_file(tmp_path))] if config == WITH_APP else []), *args],
            api=api,
            signer=FakeSigner(),
            environ=host.env(),
            home=host.home,
            gh_runner=runner,
            stdin=io.StringIO(stdin),
        )
    assert "scope" in str(raised.value) and "upgrade" in str(raised.value)  # the zone ids it may name
    assert (runner.calls, api.posts) == ([], [])  # no token minted, gh never ran


@pytest.mark.parametrize("config", [WITH_APP, HOST_IDENTITY], ids=["app", "host"])
@pytest.mark.parametrize("how", HOWS)
@pytest.mark.parametrize(
    "body",
    [ZONE_UNKNOWN, ZONE_SCOPE, ZONE_AFTER_MARKER, RELAY_REFUSED, RELEASE_STAGE],
    ids=["zone-unknown", "zone-scope", "after-another-marker", "relay-refused", "release-stage"],
)
def test_1922_a_question_naming_a_known_zone_posts(
    tmp_path: Path, host: Host, config: str, how: str, body: str
) -> None:
    root = checkout(tmp_path, config)
    args, stdin = _how(tmp_path, how, body)
    runner = Runner(code=0)
    assert _gh(root, tmp_path, host, args, stdin, runner) == 0
    assert len(runner.calls) == 1


def test_1922_a_pull_request_body_is_held_too(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    default_branch(root)
    args = ["pr", "create", "--title", "t", "--head", "fix/x", "--body", NO_ZONE]
    runner = Runner()
    with pytest.raises(ReleaseError, match=r"gh pr create is refused.*carries no zone line"):
        _gh(root, tmp_path, host, args, "", runner)
    assert runner.calls == []


@pytest.mark.parametrize("how", HOWS)
def test_1922_a_repo_without_agents_has_no_zones_and_posts(tmp_path: Path, host: Host, how: str) -> None:
    root = checkout(tmp_path, None)
    args, stdin = _how(tmp_path, how, NO_ZONE)
    runner = Runner(code=0)
    code = main(
        ["--repo", str(root), "gh", "--as-host", *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
        gh_feed=lambda argv, env, fed: runner(argv, env),
        gh_capture=lambda argv, env: (0, ""),
        stdin=io.StringIO(stdin),
    )
    assert code == 0
    assert len(runner.calls) == 1


@pytest.mark.parametrize(
    "args",
    [
        ["issue", "edit", "5", "--body", NO_ZONE],  # an edit of an existing record
        ["issue", "comment", "5", "--body", f"Triage: **implement**.\n\n{MARKER}"],  # a quote further down
    ],
    ids=["edit", "not-first-line"],
)
def test_1922_an_edit_and_a_body_not_starting_with_the_marker_pass(tmp_path: Path, host: Host, args: list[str]) -> None:
    root = checkout(tmp_path, WITH_APP)
    runner = Runner(code=0)
    assert _gh(root, tmp_path, host, args, "", runner, read='{"body": "an issue"}') == 0
    assert len(runner.calls) == 1


# Every needs-decision template in the skills carries its zone line


SKILLS = Path(__file__).resolve().parents[1] / "skills"
MARKER_LINE = re.compile(r"<!-- shipmill[:-].*-->")
ZONE_LINE = re.compile(r"<!-- shipmill:zone (\S+)(?: .*)? -->")
PLACEHOLDER = re.compile(r"<[a-z-]+>|\{[a-z-]+\}")  # such as <id> or {zone}
KNOWN = {zone.value for zone in Zone} | {zone.value for zone in ReleaseZone}
# Templates outside #1922's files that still lack a zone line, each a decision for the maintainer;
# an entry is removed once its template gets the line (the test below fails while one is stale)
PENDING = {("github-ship-watch/SKILL.md", "@<login> Decision needed: turn on <id>")}


def _templates() -> list[tuple[str, int, list[str], str]]:
    """Each template block in the skills whose first line is the needs-decision marker: its file
    under skills/, its line, its marker lines at the top, and the line under them"""
    found = []
    for path in sorted(SKILLS.rglob("*.md")):
        lines = path.read_text(encoding="utf-8").split("\n")
        for at, line in enumerate(lines):
            if line.strip() != MARKER:
                continue
            top = [MARKER]
            rest = [part.strip() for part in lines[at + 1 :]]
            while rest and MARKER_LINE.fullmatch(rest[0]) is not None:
                top.append(rest.pop(0))
            found.append((path.relative_to(SKILLS).as_posix(), at + 1, top, rest[0] if rest else ""))
    return found


def test_1922_the_skills_hold_needs_decision_templates() -> None:
    assert len(_templates()) >= 10


def test_1922_every_needs_decision_template_in_the_skills_carries_its_zone_line() -> None:
    missing = []
    for name, line, top, under in _templates():
        zones = [found.group(1) for found in map(ZONE_LINE.fullmatch, top[1:]) if found is not None]
        named = [zone for zone in zones if zone in KNOWN or PLACEHOLDER.fullmatch(zone) is not None]
        if named or any(name == file and under.startswith(start) for file, start in PENDING):
            continue
        missing.append(f"{name}:{line}: {top}")
    assert missing == []


def test_1922_each_pending_template_still_lacks_its_zone_line() -> None:
    lacking = {
        (name, start)
        for name, _, top, under in _templates()
        for file, start in PENDING
        if name == file and under.startswith(start) and not any(ZONE_LINE.fullmatch(t) for t in top[1:])
    }
    assert lacking == PENDING
