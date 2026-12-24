"""#2287: base_red.py, intake_state.py, and triage_state.py start their independent gh reads
together and take each answer where the serial run read it, so the output is the serial run's,
byte for byte, and a failed read stops the run with the message and exit code the serial run
gave it. Run against a stand-in gh on PATH that logs when each call started and ended"""

import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.forge.triage_ahead import RevisitsAhead
from shipmill.state import intake

from . import tag_reads
from .test_base_red import API, BOT, HEAD, SHAS, GitHubAnswers, at, in_process, job, red_head, run_url
from .test_intake_state import issue, opportunity
from .test_triage_state_ahead import postponed

TRIAGE = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
DELAY = 0.3  # each stand-in read's time: two reads one after another take twice it

Span = tuple[str, float, float]


def spans(log: Path) -> list[Span]:
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return [(str(r), float(s), float(e)) for r, s, e in (json.loads(line) for line in lines)]


def beside(found: list[Span], one: str, other: str) -> bool:
    """Whether a read of one ran while a read of the other did"""
    return any(
        a[0] == one and b[0] == other and a[1] < b[2] and b[1] < a[2] for a in found for b in found if a is not b
    )


# -- base_red.py -------------------------------------------------------------------------------

BASE_GH = """#!{python}
import json, os, sys, time
fake = json.loads(open(os.environ["FAKE_GH_DATA"]).read())
args = sys.argv[1:]
endpoint = [a for a in args[1:] if a.startswith("repos/") or a == "graphql"][0]
start = time.time()
time.sleep(float(os.environ["FAKE_GH_DELAY"]))
with open(os.environ["FAKE_GH_CALLS"], "a") as calls:
    calls.write(json.dumps([endpoint, start, time.time()]) + "\\n")
answer = fake.get(endpoint)
if answer is None:
    sys.exit("gh: Not Found (HTTP 404)")
if "fail" in answer:
    sys.exit(answer["fail"])
if "lines" in answer:
    for item in answer["lines"]:
        print(json.dumps(item))
else:
    print(json.dumps(answer["json"]))
"""
STATUS = f"{API}/commits/main/status?per_page=100"
CHECKS = f"{API}/commits/{HEAD}/check-runs?per_page=100&filter=all"
ITEMS = f"{API}/issues?state=open&per_page=100"


def base_red(tmp_path: Path, github: GitHubAnswers, *args: str) -> tuple[subprocess.CompletedProcess[str], list[Span]]:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    (fakes / "gh").write_text(BASE_GH.format(python=sys.executable), encoding="utf-8")
    (fakes / "gh").chmod(0o700)
    data = tmp_path / "gh.json"
    data.write_text(json.dumps({ITEMS: {"lines": []}, **github.answers}), encoding="utf-8")
    log = tmp_path / "gh-calls"
    env = {
        **os.environ,
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),  # the test's own host state (spec 155)
        "FAKE_GH_DATA": str(data),
        "FAKE_GH_CALLS": str(log),
        "FAKE_GH_DELAY": str(DELAY),
    }
    proc = in_process(env, "demo/app", "--branch", "main", *args)  # #3136: base_red.py's main, in this process
    return proc, spans(log)


def failure(path: str, message: str) -> str:
    """base_red.py's one stderr line for a read that failed"""
    return f"base_red: gh api {path} failed: {message}\n"


def test_2287_base_red_reads_the_open_items_beside_the_head(tmp_path: Path) -> None:
    github = GitHubAnswers()
    github.head([job("success")])
    proc, found = base_red(tmp_path, github, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, f"GREEN main@{at(0)}\n", "")
    assert sorted(r for r, _, _ in found) == sorted([STATUS, CHECKS, ITEMS])  # each once, as the serial run
    assert beside(found, ITEMS, STATUS)


def test_2287_base_red_without_a_bot_login_reads_no_open_items_for_a_green_head(tmp_path: Path) -> None:
    github = GitHubAnswers()
    github.head([job("success")])
    proc, found = base_red(tmp_path, github)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, f"GREEN main@{at(0)}\n", "")
    assert [r for r, _, _ in found] == [STATUS, CHECKS]


def test_2287_base_red_a_failed_head_read_keeps_its_message_over_the_open_items(tmp_path: Path) -> None:
    github = GitHubAnswers()
    github.head([job("success")])
    github.answers[STATUS] = {"fail": "gh: boom status (HTTP 404)"}
    github.answers[ITEMS] = {"fail": "gh: boom items (HTTP 404)"}
    proc, _ = base_red(tmp_path, github, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout, proc.stderr) == (2, "", failure(STATUS, "gh: boom status (HTTP 404)"))


def test_2287_base_red_reads_each_failed_jobs_run_beside_the_others(tmp_path: Path) -> None:
    github = GitHubAnswers()
    github.head([job("failure"), job("failure", name="lint", run=910, job_id=912)])
    github.attempt(900, 1)
    github.attempt(910, 1)
    proc, found = base_red(tmp_path, github)
    assert (proc.returncode, proc.stdout, proc.stderr) == (
        0,
        f"RERUN_DUE main@{at(0)}\nrerun: {run_url(900)}\nrerun: {run_url(910)}\n",
        "",
    )
    assert beside(found, f"{API}/actions/runs/900", f"{API}/actions/runs/910")


def test_2287_base_red_the_first_failed_jobs_read_keeps_its_message(tmp_path: Path) -> None:
    github = GitHubAnswers()
    github.head([job("failure"), job("failure", name="lint", run=910, job_id=912)])
    github.answers[f"{API}/actions/runs/900"] = {"fail": "gh: boom 900 (HTTP 404)"}
    github.answers[f"{API}/actions/runs/910"] = {"fail": "gh: boom 910 (HTTP 404)"}
    proc, _ = base_red(tmp_path, github)
    assert (proc.returncode, proc.stdout) == (2, "")
    assert proc.stderr == failure(f"{API}/actions/runs/900", "gh: boom 900 (HTTP 404)")


def culprit(github: GitHubAnswers) -> None:
    """main red since SHAS[1], green on SHAS[2], SHAS[3] the root: SHAS[1] is the one candidate"""
    red_head(github, 4)
    github.commit_runs(1, [job("failure", run=800, job_id=801)])
    github.commit_runs(2, [job("success", run=700, job_id=701)])
    github.pull(1, 12)


RUNS = f"{API}/commits/{SHAS[1]}/check-runs?check_name=test&filter=all&per_page=100"
WORKFLOWS = f"{API}/actions/runs?head_sha={SHAS[1]}&per_page=100"


def test_2287_base_red_walks_a_commits_two_reads_beside_each_other(tmp_path: Path) -> None:
    github = GitHubAnswers()
    culprit(github)
    proc, found = base_red(tmp_path, github, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout, proc.stderr) == (
        0,
        f"CULPRIT main@{at(0)}\ncandidate: {at(1)} #12; revertable\n",
        "",
    )
    assert beside(found, RUNS, WORKFLOWS)
    assert not any(SHAS[3] in r for r, _, _ in found)  # the walk still stops at the last green


def test_2287_base_red_a_walked_commits_failed_read_keeps_its_message(tmp_path: Path) -> None:
    github = GitHubAnswers()
    culprit(github)
    github.answers[RUNS] = {"fail": "gh: boom runs (HTTP 404)"}
    github.answers[WORKFLOWS] = {"fail": "gh: boom workflows (HTTP 404)"}
    proc, _ = base_red(tmp_path, github, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout) == (2, "")
    assert proc.stderr == failure(f"--paginate {RUNS} --jq .check_runs[]", "gh: boom runs (HTTP 404)")


# -- intake_state.py ---------------------------------------------------------------------------

INTAKE_GH = """#!{python}
import json, os, re, sys, time
from pathlib import Path

here = Path(__file__).parent
data = json.loads((here / "gh.json").read_text())
query = next(a[len("query="):] for a in sys.argv if a.startswith("query="))
values = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a and not a.startswith("query="))
cursor = values.get("cursor", "")
if "issueOrPullRequest" in query:
    numbers = re.findall(r"m([0-9]+): issueOrPullRequest", query)
    read, repo = "thumbs " + numbers[0], {{f"m{{n}}": {{"reactions": {{"totalCount": 1}}}} for n in numbers}}
elif values.get("label") == "opportunity":
    read, repo = "opportunities " + cursor, {{"issues": data["opportunities"][cursor]}}
elif "issues(states: OPEN" in query:
    read, repo = "open " + cursor, {{"hasDiscussionsEnabled": False, "issues": data["open"][cursor]}}
else:
    sys.exit("unexpected query: " + query)
start = time.time()
time.sleep(data["delay"])
with (here / "calls.log").open("a") as out:
    out.write(json.dumps([read, start, time.time()]) + "\\n")
if read in data["fail"]:
    sys.exit(data["fail"][read])
print(json.dumps({{"data": {{"repository": repo}}}}))
"""
MEMBERS = list(range(100, 160))  # closed issues the second opportunity names: two thumbs queries of 50


def page(nodes: list[dict[str, Any]], after: str | None) -> dict[str, Any]:
    return {"pageInfo": {"hasNextPage": after is not None, "endCursor": after}, "nodes": nodes}


def run_intake(
    tmp_path: Path, fail: dict[str, str] | None = None, delay: float = DELAY
) -> tuple[subprocess.CompletedProcess[str], list[Span]]:
    """intake_state.py's feedback read: two pages of open issues, two of opportunities"""
    checkout = tmp_path / "checkout"
    checkout.mkdir(parents=True)
    fakes = tmp_path / "bin"
    fakes.mkdir()
    members = "\n".join(f"- #{n}" for n in MEMBERS)
    gh = {
        "open": {"": page([issue(1)], "o1"), "o1": page([issue(2)], None)},
        "opportunities": {
            "": page([opportunity(10, "- #1")], "p1"),
            "p1": page([opportunity(11, f"- #2\n{members}", labels=("planned",))], None),
        },
        "fail": fail or {},
        "delay": delay,
    }
    (fakes / "gh.json").write_text(json.dumps(gh), encoding="utf-8")
    (fakes / "gh").write_text(INTAKE_GH.format(python=sys.executable), encoding="utf-8")
    (fakes / "gh").chmod(0o755)
    # the test's own host state (spec 155): the call ledger goes under it, never the host's
    env = {"PATH": f"{fakes}:/usr/bin:/bin", "XDG_STATE_HOME": str(tmp_path / "host-state")}
    # #3136: intake_state.py's run in this process (S-148-6), reading checkout, its gh started with env
    proc = intake.in_process(["o/r", "--bot-login", BOT, "--json"], checkout, env)
    assert (tmp_path / "host-state" / "shipmill" / "host" / "github" / "calls").is_dir()  # not the host's ledger
    return proc, spans(fakes / "calls.log")


# As intake_state.py printed them when it read one query after another, for the same data
INTAKE_SERIAL = (
    '{"autonomy": "propose"}\n'
    '{"association": null, "author": null, "handed": null, "kind": "opportunity", '
    '"members": [2, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, '
    "118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130, 131, 132, 133, 134, 135, 136, 137, 138, "
    "139, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149, 150, 151, 152, 153, 154, 155, 156, 157, 158, 159], "
    '"note": "hand it to triage\'s spec gate", "number": 11, "state": "ACCEPTED", "thumbs": 60, "title": "Issue 11"}\n'
    '{"kind": "opportunity", "members": [1], "note": "", "number": 10, "state": "OPPORTUNITY_OPEN", "thumbs": 0, '
    '"title": "Issue 10"}\n'
)
INTAKE_READS = ["open ", "open o1", "opportunities ", "opportunities p1", "thumbs 100", "thumbs 150"]


def test_2287_intake_reads_each_connections_pages_beside_the_others(tmp_path: Path) -> None:
    proc, found = run_intake(tmp_path)
    assert (proc.returncode, proc.stdout, proc.stderr) == (1, INTAKE_SERIAL, "")
    assert sorted(r for r, _, _ in found) == INTAKE_READS  # each once, none the serial run didn't make
    # the opportunities' second page starts once their first is in hand, not after the open issues' pages
    assert beside(found, "opportunities p1", "open o1")
    assert beside(found, "thumbs 100", "thumbs 150")


@pytest.mark.parametrize(
    ("fail", "message"),
    [
        ({"open o1": "boom: open o1", "opportunities p1": "boom: opportunities p1"}, "boom: open o1\n"),
        ({"opportunities p1": "boom: opportunities p1", "thumbs 100": "boom: thumbs"}, "boom: opportunities p1\n"),
        ({"thumbs 100": "boom: thumbs 100", "thumbs 150": "boom: thumbs 150"}, "boom: thumbs 100\n"),
    ],
    ids=["open issues' page", "opportunities' page", "first thumbs"],
)
def test_2287_intake_a_failed_read_stops_the_run_with_the_serial_runs_message(
    tmp_path: Path, fail: dict[str, str], message: str
) -> None:
    proc, _ = run_intake(tmp_path, fail=fail, delay=0.05)
    assert (proc.returncode, proc.stdout, proc.stderr) == (2, "", message)


# -- triage_state.py ---------------------------------------------------------------------------

NEWEST = {"name": "v1.3.0", "target": {"tagger": {"date": "2026-10-01T10:00:00Z"}}}
OLDER = [
    {"name": "v1.1.0", "target": {"tagger": {"date": "2026-08-01T10:00:00Z"}}},
    {"name": "v1.2.0", "target": {"tagger": {"date": "2026-09-01T10:00:00Z"}}},
]
PAGE = "?per_page=100&page=1"


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    spec = importlib.util.spec_from_file_location("triage_state_2287", TRIAGE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Gh:
    """An Execute: each read's answer from ``data`` by its kind, after ``delay``, its call
    logged with when it started and ended"""

    def __init__(self, data: dict[str, Any], delay: float = DELAY) -> None:
        self.data = data
        self.delay = delay
        self.lock = threading.Lock()
        self.calls: list[Span] = []

    @staticmethod
    def kind(cmd: list[str]) -> str:
        if cmd[1:3] != ["api", "graphql"]:
            return cmd[2]
        query = next(a for a in cmd if a.startswith("query="))
        values = dict(a.split("=", 1) for a in cmd[3:] if "=" in a and not a.startswith("query="))
        if "last: $size, before: $cursor" in query:
            return "tags " + values["cursor"]
        if "history(first: 1" in query:
            return "direction"
        return "unknown"

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        key = self.kind(cmd)
        start = time.time()
        time.sleep(self.delay)
        with self.lock:
            self.calls.append((key, start, time.time()))
        code, out = self.data.get(key, [3, {}])
        return subprocess.CompletedProcess(cmd, code, json.dumps(out), f"gh: refused {key}\n" if code else "")

    def reads(self) -> list[str]:
        with self.lock:
            return sorted(r for r, _, _ in self.calls)


def answers() -> dict[str, Any]:
    tags = {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": OLDER}
    history = {"nodes": [{"oid": "abcdef1234", "committedDate": "2026-11-01T10:00:00Z"}]}
    target = {"file": history, "folder": {"nodes": []}}
    return {
        "tags c0": [0, {"data": {"repository": {"tags": tags}}}],
        f"repos/o/r/compare/v1.1.0...v1.3.0{PAGE}": [0, {"files": [{"filename": "src/a/x.py"}]}],
        "direction": [0, {"data": {"repository": {"defaultBranchRef": {"target": target}}}}],
    }


def in_hand() -> dict[str, Any]:
    """The first query's tags: the newest stable one, and older ones past its cursor"""
    return {"pageInfo": {"hasPreviousPage": True, "startCursor": "c0"}, "nodes": [dict(NEWEST)]}


def start_ahead(ahead: Any, item: dict[str, Any], steered: bool) -> None:
    """What the triage read starts for one postponed issue once its first query is in hand"""
    started = RevisitsAhead(ahead, "o/r", in_hand(), tag_reads.stable_tag, steered)
    started.start([item], "postponed", None, history_read=False)


def classify(
    ts: ModuleType, gh: Gh, item: dict[str, Any], ahead_of: bool, direction: bool = False, started: int = 2
) -> Any:
    """The postponed issue's state, read one call after another, or with the run's reads
    started ahead first (as main starts them), waiting for ``started`` reads to start
    without the run asking"""
    ahead = ts.Ahead(gh)
    run = ahead.graphql if ahead_of else (lambda q, v: ts.gh_graphql(q, v, gh))
    execute = ahead if ahead_of else gh
    revisits = tag_reads.revisits(in_hand(), run, execute, steered=direction)
    if ahead_of:
        start_ahead(ahead, item, direction)
        deadline = time.time() + 5
        while len(gh.reads()) < started and time.time() < deadline:
            time.sleep(0.02)
        assert len(gh.reads()) >= started
    stable = ts.latest_stable(in_hand()["nodes"])
    return ts.classify_open(item, "Triage:", "postponed", {}, stable, ("o", "r"), revisits=revisits)


def test_2287_triage_pages_older_tags_and_their_compare_ahead(ts: ModuleType) -> None:
    item = postponed(12, "2026-08-10T10:00:00Z", "src/a/**")
    alone = Gh(answers(), delay=0.0)
    serial = classify(ts, alone, item, ahead_of=False)
    assert serial == ("REVISIT", "postponed before v1.3.0; src/a/x.py changed")
    together = Gh(answers(), delay=0.0)
    assert classify(ts, together, item, ahead_of=True) == serial
    assert together.reads() == alone.reads() == ["repos/o/r/compare/v1.1.0...v1.3.0" + PAGE, "tags c0"]


def test_2287_triage_reads_the_direction_history_ahead(ts: ModuleType) -> None:
    item = postponed(12, "2026-08-10T10:00:00Z", "docs/product.md", "src/a/**")
    alone = Gh(answers(), delay=0.0)
    serial = classify(ts, alone, item, ahead_of=False, direction=True)
    assert serial == ("REVISIT", "direction changed in abcdef1 after the postpone")
    together = Gh(answers(), delay=0.0)
    assert classify(ts, together, item, ahead_of=True, direction=True) == serial
    assert "direction" in together.reads()
    assert alone.reads() == ["direction"]


def test_2287_triage_starts_no_direction_read_the_run_makes_none_of(ts: ModuleType) -> None:
    item = postponed(12, "2026-08-10T10:00:00Z", "src/a/**")
    gh = Gh(answers(), delay=0.0)
    ahead = ts.Ahead(gh)
    start_ahead(ahead, item, steered=True)
    ahead.pool.shutdown(wait=True)
    assert "direction" not in gh.reads()


def test_2287_triage_a_failed_older_tags_page_fails_where_the_run_reads_it(
    ts: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    item = postponed(12, "2026-08-10T10:00:00Z", "src/a/**")
    data = answers()
    data["tags c0"] = [1, {}]
    for ahead_of in (False, True):
        with pytest.raises(SystemExit) as exc, ts.failing():
            classify(ts, Gh(data, delay=0.0), item, ahead_of=ahead_of, started=1)
        assert exc.value.code == 2
        assert capsys.readouterr().err == "gh: refused tags c0\n"
