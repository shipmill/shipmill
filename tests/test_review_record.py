"""Spec 055: `shipmill review record` posts, as the App, the review record pr_gate.py reads, and the
skills record the reviewed head with it. GitHub is a recording fake or `shipmill gh`'s own path with
the App faked (MintApi, FakeSigner), and nothing reaches the network"""

import datetime as dt
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from shipmill.agent_marker import MARKER
from shipmill.classify import Pulls
from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.github import PullChange
from shipmill.gitrepo import Git
from shipmill.review_record import Commit, Findings, Head, Request, Verdict, landing_section, record

from .conftest import POLICY, guarded_home
from .test_app import REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_area_record import FakeReads
from .test_earned_landing import BOUNDS, FILES, LEVELS, Pull, Rules, one
from .test_gh_refuses_without_app import AGENTS_NO_APP, HOST_IDENTITY
from .test_pr_gate import gate

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
HEAD = "abcdef0123456789abcdef0123456789abcdef01"
OTHER = "0123456789abcdef0123456789abcdef01234567"
PULL = 41
WRITER = "reviewer-2"  # the recording session, which pushed no commit to the pull request
PUSHER = "implementer-1"  # the session whose trailer the pull request's commit carries
WRITER_LINE = f"<!-- shipmill:writer {WRITER} -->"
PUSHED = (Commit(OTHER, f"Fix the thing\n\nFixes #7\n\nShipmill-Session: {PUSHER}\n"),)


@dataclass
class FakeHub:
    """A pull request whose head is current and whose one commit another session pushed; every
    read and write recorded, the commits read as `commits`"""

    current: str = HEAD
    pushed: Sequence[Commit] | ReleaseError = PUSHED
    reads: list[int | str] = field(default_factory=list)
    posts: list[tuple[int, str, str]] = field(default_factory=list)

    def head(self, number: int) -> str:
        self.reads.append(number)
        return self.current

    def commits(self, number: int) -> Sequence[Commit]:
        self.reads.append("commits")
        if isinstance(self.pushed, ReleaseError):
            raise self.pushed
        return self.pushed

    def post(self, number: int, head: Head, body: str) -> None:
        self.posts.append((number, str(head), body))


def report(tmp_path: Path, text: str = "Verdict: MERGE\n\nNo findings.\n") -> Path:
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")
    return path


def available() -> None:
    """The App is available"""


def missing() -> None:
    raise ReleaseError("no App private key at /k.pem")


def clean(report: str) -> None:
    """The report holds nothing the leak check refuses"""


# --- S-055-16: the record, and every refusal before a write ----------------------------------------


@pytest.mark.parametrize("verdict", list(Verdict))
def test_s055_16_the_record_is_the_verdicts_marker_then_the_report_at_the_head(
    tmp_path: Path, verdict: Verdict
) -> None:
    hub = FakeHub()
    said = record(Request(PULL, HEAD.upper(), verdict, report(tmp_path), WRITER), hub, available, clean)
    body = f"<!-- shipmill:review {verdict} -->\n{WRITER_LINE}\n\nVerdict: MERGE\n\nNo findings."
    assert hub.posts == [(PULL, HEAD, body)]
    assert said == f"recorded {verdict} for #{PULL} at {HEAD}"


@pytest.mark.parametrize("head", ["abcdef0", HEAD[:39], HEAD + "0", "g" * 40, f" {HEAD}", ""])
def test_s055_16_a_head_that_isnt_40_hex_characters_exits_2_before_any_read(tmp_path: Path, head: str) -> None:
    hub = FakeHub()
    with pytest.raises(ReleaseError, match="40 hex characters"):
        record(Request(PULL, head, Verdict.MERGE, report(tmp_path), WRITER), hub, available, clean)
    assert (hub.reads, hub.posts) == ([], [])


def test_s055_16_a_head_that_isnt_the_prs_current_one_writes_nothing(tmp_path: Path) -> None:
    hub = FakeHub(current=OTHER)
    with pytest.raises(ReleaseError, match=f"--head {HEAD} is not #{PULL}'s current head, {OTHER}"):
        record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER), hub, available, clean)
    assert (hub.reads, hub.posts) == ([PULL], [])


def test_s055_16_without_the_app_nothing_is_read_or_written(tmp_path: Path) -> None:
    hub = FakeHub()
    with pytest.raises(ReleaseError, match="no App private key"):
        record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER), hub, missing, clean)
    assert (hub.reads, hub.posts) == ([], [])


def test_s055_16_a_report_that_cant_be_read_writes_nothing(tmp_path: Path) -> None:
    hub = FakeHub()
    with pytest.raises(ReleaseError, match="--body-file .* can't be read"):
        record(Request(PULL, HEAD, Verdict.MERGE, tmp_path / "none.md", WRITER), hub, available, clean)
    assert (hub.reads, hub.posts) == ([], [])


# --- S-055-16 through the CLI: `shipmill gh`'s path, as the App -------------------------------------


@dataclass
class FakeGh:
    """gh as `shipmill gh` runs it, its output captured: pull request #41 at head, its commits
    pushed as `--paginate --jq` prints them, one object a line, or the commits read exiting
    commits_code; every argv and env recorded"""

    head: str = HEAD
    pushed: Sequence[Commit] = PUSHED
    commits_code: int = 0
    calls: list[tuple[list[str], dict[str, str]]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append((args, dict(env)))
        if "POST" in args:
            return 0, '{"id": 1, "state": "COMMENTED"}'
        if "--paginate" in args:
            lines = (json.dumps({"sha": c.sha, "message": c.message}) for c in self.pushed)
            return self.commits_code, "".join(f"{line}\n" for line in lines) if self.commits_code == 0 else ""
        return 0, json.dumps({"number": PULL, "head": {"sha": self.head}})


COMMITS_READ = [
    "api",
    "--paginate",
    f"repos/{REPO}/pulls/{PULL}/commits?per_page=100",
    "--jq",
    ".[] | {sha: .sha, message: .commit.message}",
]


@dataclass
class AtHead(Pull):
    """Pull request #41 as `decide classify --pr` reads it, at head; failure raised instead"""

    head: str = HEAD
    failure: ReleaseError | None = None

    def pull_change(self, number: int) -> PullChange:
        if self.failure is not None:
            raise self.failure
        return replace(super().pull_change(number), head=self.head)


def based(root: Path, **files: str) -> Path:
    """Commit the checkout's config, under a release policy, and files, and point origin/HEAD at
    them: the base whose levels `decide classify` reads"""
    config = root / ".github" / "shipmill.toml"
    config.write_text(POLICY + "\n" + config.read_text(encoding="utf-8"), encoding="utf-8")
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    git = Git(root, "bot", "bot@example.com")
    git.run("add", "-A")
    git.run("commit", "-q", "-m", "base")
    git.run("update-ref", "refs/remotes/origin/HEAD", "HEAD")
    return root


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record_dir = tmp_path / "record"
    record_dir.mkdir()
    return Host(fakes, record_dir, guarded_home(tmp_path / "home"))


def cli(root: Path, host: Host, gh: FakeGh, api: MintApi, *extra: str, pulls: Pulls | None = None, **env: str) -> int:
    args = ["--repo", str(root), "review", "record", str(PULL), "--head", HEAD, "--verdict", "merge"]
    return main(
        [*args, "--body-file", str(report(root)), "--writer", WRITER, *extra],
        api=api,
        signer=FakeSigner(),
        environ=host.env(**env),
        home=host.home,
        gh_capture=gh,
        pulls=pulls or AtHead(),
        record_reads=FakeReads(),
        rules_reader=Rules(),
    )


def field_of(args: list[str], name: str) -> str:
    return next(
        args[i + 1][len(name) + 1 :] for i, a in enumerate(args) if a == "-f" and args[i + 1].startswith(f"{name}=")
    )


def test_s055_16_the_cli_posts_a_comment_review_at_the_head_as_the_app(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = based(checkout(tmp_path, WITH_APP))
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    assert cli(root, host, gh, api, SHIPMILL_APP_KEY=str(key_file(tmp_path))) == 0
    assert capsys.readouterr().out == f"recorded merge for #{PULL} at {HEAD}\n"
    (read, _), (commits, _), (post, _) = gh.calls
    assert read == ["api", f"repos/{REPO}/pulls/{PULL}"]
    assert commits == COMMITS_READ
    assert post[:4] == ["api", "-X", "POST", f"repos/{REPO}/pulls/{PULL}/reviews"]
    assert (field_of(post, "event"), field_of(post, "commit_id")) == ("COMMENT", HEAD)
    body = field_of(post, "body")
    assert body.splitlines()[:2] == ["<!-- shipmill:review merge -->", WRITER_LINE]
    assert body.endswith(f"\n\n{MARKER}")  # D-62: shipmill gh marks the body it writes
    assert all(env["GH_TOKEN"].startswith("token-") for _, env in gh.calls)  # the App's, never the host's


def test_s055_16_the_cli_refuses_a_moved_head_after_one_read(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    gh, api = FakeGh(head=OTHER), MintApi(expires_from=dt.datetime.now(dt.UTC))
    with pytest.raises(ReleaseError, match="is not #41's current head"):
        cli(root, host, gh, api, SHIPMILL_APP_KEY=str(key_file(tmp_path)))
    assert [args[:2] for args, _ in gh.calls] == [["api", f"repos/{REPO}/pulls/{PULL}"]]


def test_s055_16_without_the_apps_key_it_exits_2_before_any_gh_call(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    gh, api = FakeGh(), MintApi()
    with pytest.raises(ReleaseError, match="no App private key at"):
        cli(root, host, gh, api)
    assert (gh.calls, api.posts) == ([], [])


@pytest.mark.parametrize("config", [AGENTS_NO_APP, HOST_IDENTITY, None])
def test_s055_16_without_app_id_it_exits_2_even_with_identity_host(
    tmp_path: Path, host: Host, config: str | None
) -> None:
    root = checkout(tmp_path, config)
    gh, api = FakeGh(), MintApi()
    with pytest.raises(ReleaseError, match=r"review record posts as the App, and .* sets no \[agents\] app_id"):
        cli(root, host, gh, api, GH_TOKEN="")
    assert (gh.calls, api.posts) == ([], [])


def test_s055_16_a_verdict_other_than_merge_or_refuse_is_refused_by_the_parser(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    gh = FakeGh()
    with pytest.raises(SystemExit) as raised:
        main(
            [
                *["--repo", str(root), "review", "record", "41", "--head", HEAD, "--verdict", "approve"],
                *["--body-file", "x", "--writer", WRITER],
            ],
            environ=host.env(),
            home=host.home,
            gh_capture=gh,
        )
    assert raised.value.code == 2 and gh.calls == []


# --- S-075-4, S-075-5, S-075-6: the second look's finding counts ------------------------------------

REFUSE_LINE = "<!-- shipmill:findings confirmed=2 rejected=1 minor=0 -->"


@pytest.mark.parametrize(
    "findings", ["confirmed=2,rejected=1,minor=0", "minor=0,confirmed=2,rejected=1", "rejected=1,minor=0,confirmed=2"]
)
def test_s075_4_a_refusal_carries_the_findings_line_after_its_marker_keys_in_one_order(
    tmp_path: Path, findings: str
) -> None:
    hub = FakeHub()
    record(Request(PULL, HEAD, Verdict.REFUSE, report(tmp_path), WRITER, findings), hub, available, clean)
    (_, _, body), *rest = hub.posts
    assert rest == []
    assert body == f"<!-- shipmill:review refuse -->\n{REFUSE_LINE}\n{WRITER_LINE}\n\nVerdict: MERGE\n\nNo findings."


def test_s075_4_without_a_report_the_body_ends_at_the_findings_line(tmp_path: Path) -> None:
    hub = FakeHub()
    record(
        Request(PULL, HEAD, Verdict.REFUSE, report(tmp_path, "\n"), WRITER, "confirmed=2,rejected=1,minor=0"),
        hub,
        available,
        clean,
    )
    assert hub.posts == [(PULL, HEAD, f"<!-- shipmill:review refuse -->\n{REFUSE_LINE}\n{WRITER_LINE}")]


def test_s075_4_the_cli_posts_the_findings_line_after_the_refuse_marker(tmp_path: Path, host: Host) -> None:
    root = based(checkout(tmp_path, WITH_APP))
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    args = ["--repo", str(root), "review", "record", str(PULL), "--head", HEAD, "--verdict", "refuse"]
    findings = ["--findings", "rejected=1,confirmed=2,minor=0", "--body-file", str(report(root)), "--writer", WRITER]
    code = main(
        [*args, *findings],
        api=api,
        signer=FakeSigner(),
        environ=host.env(SHIPMILL_APP_KEY=str(key_file(tmp_path))),
        home=host.home,
        gh_capture=gh,
        pulls=AtHead(),
        record_reads=FakeReads(),
        rules_reader=Rules(),
    )
    assert code == 0
    (_, _), (_, _), (post, _) = gh.calls
    assert field_of(post, "body").splitlines()[:5] == [
        "<!-- shipmill:review refuse -->",
        REFUSE_LINE,
        WRITER_LINE,
        "",
        "Verdict: MERGE",
    ]


@pytest.mark.parametrize(
    ("findings", "says"),
    [
        ("confirmed=2,rejected=1", "lacks minor"),
        ("confirmed=2", "lacks rejected, minor"),
        ("", "'' in '' is not key=N"),
        ("confirmed=2,rejected=1,minor=0,confirmed=1", "confirmed is given twice"),
        ("confirmed=2,rejected=1,minor=0,major=1", "'major' .* is not one of confirmed, rejected, minor"),
        ("confirmed=2,rejected=1,Minor=0", "'Minor' .* is not one of"),
        ("confirmed=2,rejected=-1,minor=0", "rejected='-1' .* is not a whole number of 0 or more"),
        ("confirmed=2,rejected=one,minor=0", "rejected='one' .* is not a whole number"),
        ("confirmed=2,rejected=1.5,minor=0", "rejected='1.5' .* is not a whole number"),
        ("confirmed=2,rejected=,minor=0", "rejected='' .* is not a whole number"),
        ("confirmed=2,rejected=1,minor= 0", "minor=' 0' .* is not a whole number"),
        ("confirmed=2 rejected=1 minor=0", "confirmed='2 rejected=1 minor=0' .* is not a whole number"),
        ("confirmed=2,rejected=1,minor=0,", "'' in .* is not key=N"),
        ("confirmed:2,rejected=1,minor=0", "'confirmed:2' in .* is not key=N"),
    ],
)
def test_s075_5_a_malformed_findings_value_exits_2_naming_the_form_before_any_read(
    tmp_path: Path, findings: str, says: str
) -> None:
    hub = FakeHub()
    with pytest.raises(ReleaseError, match="--findings is confirmed=N,rejected=N,minor=N, each key once") as raised:
        record(Request(PULL, HEAD, Verdict.REFUSE, report(tmp_path), WRITER, findings), hub, available, clean)
    assert re.search(says, str(raised.value)), str(raised.value)
    assert (hub.reads, hub.posts) == ([], [])


def test_s075_5_a_negative_count_is_refused_when_built_directly() -> None:
    with pytest.raises(ReleaseError, match="minor is -1"):
        Findings(1, 0, -1)


@pytest.mark.parametrize(
    ("verdict", "findings", "says"),
    [
        (Verdict.REFUSE, "confirmed=0,rejected=2,minor=1", "confirmed no finding, so record --verdict merge"),
        (Verdict.MERGE, "confirmed=1,rejected=0,minor=0", "a confirmed finding refuses, so record --verdict refuse"),
    ],
)
def test_s075_5_a_verdict_the_counts_contradict_exits_2_before_any_read(
    tmp_path: Path, verdict: Verdict, findings: str, says: str
) -> None:
    hub = FakeHub()
    with pytest.raises(ReleaseError, match=says):
        record(Request(PULL, HEAD, verdict, report(tmp_path), WRITER, findings), hub, available, clean)
    assert (hub.reads, hub.posts) == ([], [])


def test_s075_5_the_cli_exits_2_on_bad_findings_before_any_gh_call(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    with pytest.raises(ReleaseError, match="a confirmed finding refuses"):
        cli(
            root,
            host,
            gh,
            api,
            "--findings",
            "confirmed=1,rejected=0,minor=0",
            SHIPMILL_APP_KEY=str(key_file(tmp_path)),
        )
    assert (gh.calls, api.posts) == ([], [])


@pytest.mark.parametrize("verdict", list(Verdict))
def test_s075_6_without_findings_the_body_is_as_before(tmp_path: Path, verdict: Verdict) -> None:
    hub = FakeHub()
    record(Request(PULL, HEAD, verdict, report(tmp_path), WRITER), hub, available, clean)
    body = f"<!-- shipmill:review {verdict} -->\n{WRITER_LINE}\n\nVerdict: MERGE\n\nNo findings."
    assert hub.posts == [(PULL, HEAD, body)]
    empty = FakeHub()
    record(Request(PULL, HEAD, verdict, report(tmp_path, ""), WRITER), empty, available, clean)
    assert empty.posts == [(PULL, HEAD, f"<!-- shipmill:review {verdict} -->\n{WRITER_LINE}")]


def test_s075_6_an_overturned_refusal_records_merge_with_its_findings_line(tmp_path: Path) -> None:
    hub = FakeHub()
    record(
        Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER, "confirmed=0,rejected=2,minor=1"),
        hub,
        available,
        clean,
    )
    assert hub.posts == [
        (
            PULL,
            HEAD,
            "<!-- shipmill:review merge -->\n<!-- shipmill:findings confirmed=0 rejected=2 minor=1 -->"
            f"\n{WRITER_LINE}\n\nVerdict: MERGE\n\nNo findings.",
        )
    ]


def test_s075_6_a_parsed_findings_value_is_taken_as_it_is(tmp_path: Path) -> None:
    hub = FakeHub()
    record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER, Findings(0, 2, 1)), hub, available, clean)
    assert hub.posts[0][2].splitlines()[1] == "<!-- shipmill:findings confirmed=0 rejected=2 minor=1 -->"


# --- S-083-11: the review holds the landing level and evidence of decide classify at the head -------

LANDING = [
    "landing: act",
    "checks: holds: check",
    "size: holds: 40 of at most 200 lines",
    "record: holds: no raised area",
    "kind: holds: no ceiling path",
]
SECTION = "## Landing\n\n" + "\n".join(f"- {line}" for line in LANDING)


def test_s083_11_the_landing_section_ends_the_body_and_the_marker_stays_first(tmp_path: Path) -> None:
    hub = FakeHub()
    asked: list[str] = []

    def landing(head: Head) -> list[str]:
        asked.append(str(head))
        return LANDING

    request = Request(PULL, HEAD, Verdict.REFUSE, report(tmp_path), WRITER, "confirmed=2,rejected=1,minor=0")
    record(request, hub, available, clean, landing)
    (_, _, body), *rest = hub.posts
    assert rest == [] and asked == [HEAD]
    assert body == (
        f"<!-- shipmill:review refuse -->\n{REFUSE_LINE}\n{WRITER_LINE}\n\nVerdict: MERGE\n\nNo findings.\n\n{SECTION}"
    )
    # pr_gate.py reads the verdict off the first line and the counts off the second, as before
    review = {"state": "COMMENTED", "body": body, "user": {"login": "shipmill[bot]"}}
    assert gate.record_of(review, "shipmill[bot]", gate) == "refuse"
    assert gate.confirmed_of(review) == 2
    empty = FakeHub()
    record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path, ""), WRITER), empty, available, clean, landing)
    assert empty.posts == [(PULL, HEAD, f"<!-- shipmill:review merge -->\n{WRITER_LINE}\n\n{SECTION}")]


def test_s083_11_a_classify_that_fails_writes_nothing_and_runs_after_the_head_check(tmp_path: Path) -> None:
    def failing(head: Head) -> list[str]:
        raise ReleaseError("gh api repos/o/demo/pulls/41 failed: HTTP 502")

    hub = FakeHub()
    with pytest.raises(ReleaseError, match="HTTP 502"):
        record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER), hub, available, clean, failing)
    assert (hub.reads, hub.posts) == ([PULL, "commits"], [])
    moved = FakeHub(current=OTHER)
    with pytest.raises(ReleaseError, match="is not #41's current head"):
        record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER), moved, available, clean, failing)
    with pytest.raises(ReleaseError, match="gave no landing level"):
        landing_section([])


EARNED_APP = WITH_APP + LEVELS + BOUNDS


def test_s083_11_the_cli_posts_the_landing_of_decide_classify_at_the_recorded_head(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = based(checkout(tmp_path, EARNED_APP), **FILES)
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    assert cli(root, host, gh, api, pulls=AtHead((one(),)), SHIPMILL_APP_KEY=str(key_file(tmp_path))) == 0
    assert capsys.readouterr().out == f"recorded merge for #{PULL} at {HEAD}\n"
    (_, _), (_, _), (post, _) = gh.calls
    body = field_of(post, "body")
    assert body.splitlines()[0] == "<!-- shipmill:review merge -->"
    assert body.endswith(f"\n\n{SECTION}\n\n{MARKER}")
    # the same lines `decide classify --pr 41` prints after its zones, read the same way
    capsys.readouterr()
    argv = ["--repo", str(root), "decide", "classify", "--pr", str(PULL)]
    assert main(argv, pulls=AtHead((one(),)), record_reads=FakeReads(), rules_reader=Rules()) == 0
    assert capsys.readouterr().out.splitlines()[-len(LANDING) :] == LANDING


@pytest.mark.parametrize(
    ("pulls", "says"),
    [
        (AtHead(head=OTHER), f"decide classify read #41 at {OTHER}, not the recorded head {HEAD}"),
        (AtHead(failure=ReleaseError("gh api repos/o/demo/pulls/41 failed: HTTP 502")), "HTTP 502"),
    ],
)
def test_s083_11_when_classify_exits_2_review_record_exits_2_and_posts_nothing(
    tmp_path: Path, host: Host, pulls: AtHead, says: str
) -> None:
    root = based(checkout(tmp_path, EARNED_APP), **FILES)
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    with pytest.raises(ReleaseError, match=says):
        cli(root, host, gh, api, pulls=pulls, SHIPMILL_APP_KEY=str(key_file(tmp_path)))
    assert [args for args, _ in gh.calls] == [["api", f"repos/{REPO}/pulls/{PULL}"], COMMITS_READ]  # no POST


def test_s083_11_a_base_classify_cant_read_exits_2_and_posts_nothing(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, EARNED_APP)  # no origin/HEAD: the levels can't be read
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    with pytest.raises(ReleaseError, match="origin/HEAD is not in"):
        cli(root, host, gh, api, SHIPMILL_APP_KEY=str(key_file(tmp_path)))
    assert [args for args, _ in gh.calls] == [["api", f"repos/{REPO}/pulls/{PULL}"], COMMITS_READ]


# --- S-118-6, S-118-7, S-118-8: the record names its writer, which pushed no commit ----------------


def test_s118_6_without_writer_the_parser_exits_2_before_any_gh_call(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    argv = ["--repo", str(root), "review", "record", str(PULL), "--head", HEAD, "--verdict", "merge"]
    with pytest.raises(SystemExit) as raised:
        main(
            [*argv, "--body-file", str(report(root))],
            api=api,
            signer=FakeSigner(),
            environ=host.env(SHIPMILL_APP_KEY=str(key_file(tmp_path))),
            home=host.home,
            gh_capture=gh,
            pulls=AtHead(),
            record_reads=FakeReads(),
            rules_reader=Rules(),
        )
    assert raised.value.code == 2
    assert (gh.calls, api.posts) == ([], [])


MALFORMED = ["", "a" * 65, "has space", "under_score", "dot.ted", "ümlaut", " reviewer-2", "reviewer-2\n"]


@pytest.mark.parametrize("writer", MALFORMED)
def test_s118_6_a_writer_that_isnt_a_session_id_exits_2_before_any_gh_call(
    tmp_path: Path, host: Host, writer: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, WITH_APP)
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    argv = ["--repo", str(root), "review", "record", str(PULL), "--head", HEAD, "--verdict", "merge"]
    with pytest.raises(SystemExit) as raised:
        main(
            [*argv, "--body-file", str(report(root)), f"--writer={writer}"],
            api=api,
            signer=FakeSigner(),
            environ=host.env(SHIPMILL_APP_KEY=str(key_file(tmp_path))),
            home=host.home,
            gh_capture=gh,
            pulls=AtHead(),
            record_reads=FakeReads(),
            rules_reader=Rules(),
        )
    assert raised.value.code == 2
    assert "--writer is the recording session's id, letters, digits, and dashes of 1 to 64" in capsys.readouterr().err
    assert (gh.calls, api.posts) == ([], [])


@pytest.mark.parametrize("writer", MALFORMED)
def test_s118_6_record_refuses_a_malformed_writer_before_any_read(tmp_path: Path, writer: str) -> None:
    hub = FakeHub()
    with pytest.raises(ReleaseError, match="--writer is the recording session's id"):
        record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), writer), hub, available, clean)
    assert (hub.reads, hub.posts) == ([], [])


def test_s118_6_a_session_id_of_64_characters_in_any_case_is_kept_in_lowercase(tmp_path: Path) -> None:
    hub = FakeHub()
    writer = "AB-" + "c" * 61
    record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), writer), hub, available, clean)
    assert hub.posts[0][2].splitlines()[1] == f"<!-- shipmill:writer {writer.lower()} -->"


@pytest.mark.parametrize("verdict", list(Verdict))
@pytest.mark.parametrize(
    ("writer", "trailer"),
    [
        (WRITER, f"Shipmill-Session: {WRITER}"),
        (WRITER.upper(), f"Shipmill-Session: {WRITER}"),
        (WRITER, f"shipmill-session: {WRITER.upper()}"),
        (WRITER, f"  Shipmill-Session:{WRITER}  "),
    ],
)
def test_s118_7_a_writer_a_commit_names_exits_2_and_writes_nothing(
    tmp_path: Path, verdict: Verdict, writer: str, trailer: str
) -> None:
    own = Commit(HEAD, f"Fix the review\n\nShipmill-Session: {PUSHER}\n{trailer}\n")
    hub = FakeHub(pushed=(*PUSHED, own))
    findings = "confirmed=1,rejected=0,minor=0" if verdict is Verdict.REFUSE else None
    with pytest.raises(ReleaseError) as raised:
        record(Request(PULL, HEAD, verdict, report(tmp_path), writer, findings), hub, available, clean)
    assert str(raised.value) == (
        f"session {WRITER} pushed commit {HEAD[:7]} to #{PULL}, so its review is another session's; nothing was written"
    )
    assert (hub.reads, hub.posts) == ([PULL, "commits"], [])


@pytest.mark.parametrize(
    "message",
    [
        f"Mention Shipmill-Session: {WRITER} inside a line",
        f"Shipmill-Session: {WRITER}2",
        f"Shipmill-Session: x{WRITER}",
        f"Shipmill-Session-Old: {WRITER}",
        f"Reviewed-by: {WRITER}",
    ],
)
def test_s118_7_only_a_whole_trailer_line_naming_the_writer_refuses(tmp_path: Path, message: str) -> None:
    hub = FakeHub(pushed=(*PUSHED, Commit(HEAD, f"Subject\n\n{message}\n")))
    record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER), hub, available, clean)
    assert len(hub.posts) == 1


def test_s118_7_a_commits_read_that_fails_writes_nothing(tmp_path: Path) -> None:
    hub = FakeHub(pushed=ReleaseError("gh api repos/o/demo/pulls/41/commits exited 1"))
    with pytest.raises(ReleaseError, match="commits exited 1"):
        record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER), hub, available, clean)
    assert (hub.reads, hub.posts) == ([PULL, "commits"], [])


def test_s118_7_a_list_of_250_commits_may_be_cut_so_nothing_is_written(tmp_path: Path) -> None:
    many = tuple(Commit(f"{n:040x}", f"Step {n}\n\nShipmill-Session: {PUSHER}") for n in range(250))
    hub = FakeHub(pushed=many)
    with pytest.raises(ReleaseError, match=f"#{PULL} lists 250 commits, GitHub's cap, so the list may be cut"):
        record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER), hub, available, clean)
    assert hub.posts == []
    fewer = FakeHub(pushed=many[:249])
    record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER), fewer, available, clean)
    assert len(fewer.posts) == 1


def test_s118_7_the_cli_refuses_a_writer_that_pushed_and_posts_nothing(tmp_path: Path, host: Host) -> None:
    root = based(checkout(tmp_path, WITH_APP))
    gh = FakeGh(pushed=(*PUSHED, Commit(HEAD, f"Fix it\n\nShipmill-Session: {WRITER}\n")))
    api = MintApi(expires_from=dt.datetime.now(dt.UTC))
    with pytest.raises(ReleaseError, match=f"session {WRITER} pushed commit {HEAD[:7]} to #{PULL}"):
        cli(root, host, gh, api, SHIPMILL_APP_KEY=str(key_file(tmp_path)))
    assert [args for args, _ in gh.calls] == [["api", f"repos/{REPO}/pulls/{PULL}"], COMMITS_READ]


def test_s118_7_the_cli_posts_nothing_when_the_commits_read_fails(tmp_path: Path, host: Host) -> None:
    root = based(checkout(tmp_path, WITH_APP))
    gh, api = FakeGh(commits_code=1), MintApi(expires_from=dt.datetime.now(dt.UTC))
    with pytest.raises(ReleaseError, match=f"#{PULL}'s commits can't be read"):
        cli(root, host, gh, api, SHIPMILL_APP_KEY=str(key_file(tmp_path)))
    assert [args for args, _ in gh.calls] == [["api", f"repos/{REPO}/pulls/{PULL}"], COMMITS_READ]


@pytest.mark.parametrize(
    ("verdict", "findings"),
    [(Verdict.REFUSE, "confirmed=2,rejected=1,minor=0"), (Verdict.MERGE, "confirmed=0,rejected=2,minor=1")],
)
def test_s118_8_the_writer_line_follows_the_findings_line_and_pr_gate_still_reads_the_counts(
    tmp_path: Path, verdict: Verdict, findings: str
) -> None:
    hub = FakeHub()
    record(Request(PULL, HEAD, verdict, report(tmp_path), WRITER, findings), hub, available, clean)
    (_, _, body), *_ = hub.posts
    parsed = Findings.parse(findings)
    assert body.splitlines()[:5] == [verdict.marker, parsed.line, WRITER_LINE, "", "Verdict: MERGE"]
    review = {"state": "COMMENTED", "body": body, "user": {"login": "shipmill[bot]"}}
    assert gate.record_of(review, "shipmill[bot]", gate) == verdict.value
    assert gate.confirmed_of(review) == parsed.confirmed


@pytest.mark.parametrize("verdict", list(Verdict))
def test_s118_8_without_findings_the_writer_line_follows_the_marker(tmp_path: Path, verdict: Verdict) -> None:
    hub = FakeHub()
    record(Request(PULL, HEAD, verdict, report(tmp_path), WRITER), hub, available, clean)
    (_, _, body), *_ = hub.posts
    assert body.splitlines()[:3] == [verdict.marker, WRITER_LINE, ""]
    review = {"state": "COMMENTED", "body": body, "user": {"login": "shipmill[bot]"}}
    assert gate.record_of(review, "shipmill[bot]", gate) == verdict.value
    assert gate.confirmed_of(review) is None


# --- #2346, D-155: --test-proof writes test_proof.py's verdict among the header lines ----------------

FIRST = "1234567890abcdef1234567890abcdef12345678"
CHECK = {"name": "fails-before", "ok": True, "detail": "1234567 (tests/test_a.py): exits 1", "output": []}


def proof(
    tmp_path: Path, verdict: object = "PROVEN", kind: object = "fix", drop: tuple[str, ...] = (), **changed: object
) -> Path:
    """A file holding `test_proof.py --json`'s object, its keys as changed says, without drop's"""
    shown: dict[str, object] = {
        "verdict": verdict,
        "kind": kind,
        "first_commit": FIRST if kind == "fix" else None,
        "test_files": ["tests/test_a.py"],
        "checks": [] if verdict == "NO_TEST" else [{**CHECK, "ok": verdict != "UNPROVEN"}],
    }
    shown.update(changed)
    path = tmp_path / "proof.json"
    path.write_text(json.dumps({k: v for k, v in shown.items() if k not in drop}, indent=2) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("verdict", "kind"),
    [("PROVEN", "fix"), ("UNPROVEN", "fix"), ("NO_TEST", "fix"), ("PROVEN", "refactor"), ("BASELINE_RED", "refactor")],
)
def test_2346_the_test_proof_line_follows_the_writer_line(tmp_path: Path, verdict: str, kind: str) -> None:
    hub = FakeHub()
    request = Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER, test_proof=proof(tmp_path, verdict, kind))
    record(request, hub, available, clean)
    (_, _, body), *rest = hub.posts
    line = f"<!-- shipmill:test-proof {verdict} {kind} -->"
    assert rest == [] and body.splitlines()[:5] == [Verdict.MERGE.marker, WRITER_LINE, line, "", "Verdict: MERGE"]
    review = {"state": "COMMENTED", "body": body, "user": {"login": "shipmill[bot]"}}
    assert gate.record_of(review, "shipmill[bot]", gate) == "merge"
    assert gate.writer_of(review) == WRITER


def test_2346_with_findings_the_order_is_marker_findings_writer_proof(tmp_path: Path) -> None:
    hub = FakeHub()
    findings = "confirmed=0,rejected=2,minor=1"
    record(
        Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER, findings, proof(tmp_path)), hub, available, clean
    )
    assert hub.posts[0][2].splitlines()[:4] == [
        Verdict.MERGE.marker,
        Findings.parse(findings).line,
        WRITER_LINE,
        "<!-- shipmill:test-proof PROVEN fix -->",
    ]


def malformed(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "proof.json"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("make", "says"),
    [
        (lambda p: malformed(p, "test_proof: PROVEN (fix)\n"), "is not JSON"),
        (lambda p: malformed(p, "[]"), "is not one JSON object"),
        (lambda p: malformed(p, ""), "is not JSON"),
        (lambda p: p / "none.json", "can't be read"),
        (
            lambda p: proof(p, verdict="PASSED"),
            "verdict 'PASSED' is not one of PROVEN, UNPROVEN, NO_TEST, BASELINE_RED",
        ),
        (lambda p: proof(p, verdict="proven"), "verdict 'proven' is not one of"),
        (lambda p: proof(p, kind="feature"), "kind 'feature' is not one of fix, refactor"),
        (lambda p: proof(p, verdict="NO_TEST", kind="refactor"), "test_proof.py gives no NO_TEST for refactor"),
        (lambda p: proof(p, verdict="BASELINE_RED", kind="fix"), "test_proof.py gives no BASELINE_RED for fix"),
        (lambda p: proof(p, drop=("verdict",)), "lacks verdict"),
        (lambda p: proof(p, drop=("kind",)), "lacks kind"),
        (lambda p: proof(p, kind="refactor", drop=("first_commit",)), "lacks first_commit"),
        (lambda p: proof(p, drop=("checks", "test_files")), "lacks test_files, checks"),
        (lambda p: proof(p, verdict=["PROVEN"]), "verdict ['PROVEN'] is not one of"),
        (lambda p: proof(p, first_commit="abc1234"), "first_commit is a full commit SHA"),
        (lambda p: proof(p, kind="refactor", first_commit=FIRST), "first_commit is null for refactor"),
        (lambda p: proof(p, test_files="tests/test_a.py"), "test_files is a list of paths"),
        (lambda p: proof(p, checks=[{"name": "x"}]), "each check is {name, ok, detail, output}"),
        (lambda p: proof(p, checks=[]), "PROVEN with a check that failed or no check"),
        (lambda p: proof(p, checks=[{**CHECK, "ok": False}]), "PROVEN with a check that failed or no check"),
    ],
)
def test_2346_a_test_proof_that_isnt_test_proof_json_writes_nothing(
    tmp_path: Path, make: Callable[[Path], Path], says: str
) -> None:
    hub = FakeHub()
    request = Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER, test_proof=make(tmp_path))
    with pytest.raises(ReleaseError, match="--test-proof") as raised:
        record(request, hub, available, clean)
    assert says in str(raised.value) and str(raised.value).endswith("nothing was written"), str(raised.value)
    assert (hub.reads, hub.posts) == ([], [])


def test_2346_without_test_proof_the_body_is_as_before(tmp_path: Path) -> None:
    hub = FakeHub()
    record(Request(PULL, HEAD, Verdict.MERGE, report(tmp_path), WRITER), hub, available, clean)
    assert "shipmill:test-proof" not in hub.posts[0][2]


def test_2346_the_cli_posts_the_test_proof_line(tmp_path: Path, host: Host) -> None:
    root = based(checkout(tmp_path, WITH_APP))
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    file = proof(tmp_path)
    assert cli(root, host, gh, api, "--test-proof", str(file), SHIPMILL_APP_KEY=str(key_file(tmp_path))) == 0
    (_, _), (_, _), (post, _) = gh.calls
    assert field_of(post, "body").splitlines()[:3] == [
        "<!-- shipmill:review merge -->",
        WRITER_LINE,
        "<!-- shipmill:test-proof PROVEN fix -->",
    ]


def test_2346_the_cli_refuses_a_malformed_test_proof_before_any_gh_call(tmp_path: Path, host: Host) -> None:
    root = based(checkout(tmp_path, WITH_APP))
    gh, api = FakeGh(), MintApi(expires_from=dt.datetime.now(dt.UTC))
    file = proof(tmp_path, verdict="PASSED")
    with pytest.raises(ReleaseError, match="--test-proof .* verdict 'PASSED'"):
        cli(root, host, gh, api, "--test-proof", str(file), SHIPMILL_APP_KEY=str(key_file(tmp_path)))
    assert (gh.calls, api.posts) == ([], [])


# --- S-055-18: the skills read the answer and record the reviewed head ------------------------------


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_s055_18_the_landing_skills_name_no_maintainer_accepted() -> None:
    for path in (
        SKILLS / "github-pr-triage" / "SKILL.md",
        SKILLS / "github-pr-triage" / "references" / "landing.md",
        SKILLS / "github-issue-triage" / "references" / "needs-decision.md",
    ):
        assert "--maintainer-accepted" not in path.read_text(encoding="utf-8"), path


def test_s055_18_the_reviewer_reports_its_head_and_landing_records_it() -> None:
    brief = folded(SKILLS / "github-pr-triage" / "references" / "reviewer-brief.md")
    assert "the HEAD SHA of review-{N}, the head you reviewed" in brief
    assert "shipmill review record" in brief
    landing = folded(SKILLS / "github-pr-triage" / "references" / "landing.md")
    # S-118: the command names its writer
    assert (
        "review record <n> --head <reviewed head> --verdict merge|refuse --writer <session id> --body-file" in landing
    )
    assert "UNREVIEWED" in landing and "exit 9" in landing
    skill = folded(SKILLS / "github-pr-triage" / "SKILL.md")
    assert "Exit 9 (UNREVIEWED)" in skill and "the pinned CLI's `review record --writer <session id>`" in skill
    assert "Record the reviewed head." in skill and "(references/landing.md#recording-the-review)" in skill


def section(path: Path, heading: str) -> str:
    """The folded text under a heading line, up to the next heading of its level or above, fences skipped"""
    level = len(heading) - len(heading.lstrip("#"))
    lines = path.read_text(encoding="utf-8").splitlines()
    start = lines.index(heading)
    fenced = False
    end = len(lines)
    for at in range(start + 1, len(lines)):
        line = lines[at]
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and re.match(rf"#{{1,{level}}} ", line):
            end = at
            break
    return " ".join(" ".join(lines[start:end]).split())


BRIEF = SKILLS / "github-pr-triage" / "references" / "reviewer-brief.md"


# proves: S-083-13
def test_the_who_decides_docs_name_the_earned_level_and_landing_names_the_section() -> None:
    for path in (ROOT / "docs" / "flow.md", SKILLS / "github-issue-triage" / "references" / "needs-decision.md"):
        who = section(path, "## Who decides")
        assert "`area-record`" in who, path
        assert "`[decisions.earned]`" in who and "`protected` and `security`" in who, path
        for name in ("checks", "size", "record", "kind"):
            assert f"`{name}` (" in who, (path, name)
        assert "three ceiling kinds" in who, path
        for kind in ("controls", "infrastructure", "dependencies"):
            assert f"`{kind}` (" in who, (path, kind)
    landing = section(SKILLS / "github-pr-triage" / "references" / "landing.md", "## Recording the review")
    assert "a `## Landing` section: the landing level and one line per piece of evidence" in landing
    assert "`decide classify --pr <n>` gives at the recorded head" in landing
    assert "that classify fails" in landing


def test_s075_1_the_open_pr_report_lists_each_unfixed_finding_with_an_id() -> None:
    open_pr = section(BRIEF, "## Open PR")
    assert "each finding you did not fix as `F-1`, `F-2`, and so on" in open_pr
    assert "its file and line, the claim in one sentence, and `blocking` when the verdict stands on it or `nit`" in (
        open_pr
    )
    assert "A REFUSE names at least one blocking finding" in open_pr
    assert "a report whose REFUSE names none is sent back to you" in open_pr


def test_s075_2_the_verify_a_refusal_brief_marks_each_finding_by_the_code() -> None:
    verify = section(BRIEF, "## Verify a refusal")
    assert 'a fresh agent (`subagent_type: general-purpose`, `isolation: "worktree"`)' in verify
    assert "never the first reviewer and never the landing session itself" in verify
    assert "the PR, the reviewed head, and each blocking finding's id, file and line, and claim" in verify
    assert "never the first reviewer's verdict or the rest of its report" in verify
    assert "{reviewed_head}" in verify and "{findings:" in verify
    assert "Do NOT push, comment on GitHub, merge, or fix anything." in verify
    assert "`confirmed`, with the failure scenario" in verify
    assert "`rejected`, with the file and line of the code that already handles it" in verify
    assert "`minor`, with one line saying why it is real and doesn't block: a note" in verify
    assert "mark it `minor` with the note starting `unproven:`" in verify
    assert "Save a security finding" in verify and "mark it `confirmed`, with what you could not rule out" in verify
    # The brief the agent receives names no verdict
    fence = verify[verify.index("```text") :]
    assert "REFUSE" not in fence and "verdict" not in fence


def test_s075_3_the_landing_session_verifies_a_refusal_before_recording_it() -> None:
    step = section(SKILLS / "github-pr-triage" / "SKILL.md", "### 3. Verify each reviewer's report")
    assert "A reviewer's REFUSE is verified before it is recorded or handed back" in step
    assert "(references/reviewer-brief.md#verify-a-refusal)" in step
    assert "a fresh agent, neither the first reviewer nor this landing session" in step
    assert "in the foreground in a headless session" in step
    assert "the verdict is REFUSE only when at least one finding is `confirmed`" in step
    assert 'followed by a "Second look" part, one line per `F-n`' in step
    assert "The handback names only confirmed findings, each with its failure scenario" in step


def test_s075_9_landing_records_the_counts_and_the_retro_reads_them() -> None:
    landing = section(SKILLS / "github-pr-triage" / "references" / "landing.md", "## Recording the review")
    assert "--findings confirmed=N,rejected=N,minor=N --body-file <report>" in landing
    assert "A refusal is recorded only after the second look" in landing
    watch = folded(SKILLS / "github-ship-watch" / "SKILL.md")
    gather = watch[watch.index("1. Gather: `scripts/retro.py gather") : watch.index(" 2. Recurring findings")]
    assert "also pass `--reviews`" in gather


def test_the_pr_triage_skill_leaves_no_detached_worktree_for_the_prune() -> None:
    """The prune keeps a detached worktree forever (S-002-4) and finds a landed pull request by a
    branch named for it (D-91), so a worktree the skill may leave behind holds such a branch (#1513)"""
    verify = section(BRIEF, "## Verify a refusal")
    assert "--detach" not in verify
    assert "`git fetch origin pull/{N}/head`, then `git checkout -B review-{N}-verify {reviewed_head}`" in verify
    assert "`git branch --set-upstream-to=origin/{head_branch} review-{N}-verify`" in verify
    landing = folded(SKILLS / "github-pr-triage" / "references" / "landing.md")
    assert "--detach" not in landing
    assert "`git checkout -B land-<child> origin/<default>`" in landing
    assert "`git worktree add -B land-<N> tmp/wt-land-<N> <ref>`" in landing
    step = section(SKILLS / "github-pr-triage" / "SKILL.md", "### 7. Clean up")
    assert "holds a branch named for its pull request" in step and "never a detached HEAD" in step
    three = section(SKILLS / "github-pr-triage" / "SKILL.md", "### 3. Verify each reviewer's report")
    assert "`{head_branch}`" in three


def test_s055_18_the_implementer_opens_the_pr_with_its_plan_in_the_body() -> None:
    brief = folded(SKILLS / "github-issue-triage" / "references" / "implementer-brief.md")
    assert "the body the PR is opened with" in brief
