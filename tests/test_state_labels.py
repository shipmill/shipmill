"""Spec 117: an open item's state labels, `shipmill labels`, which sets them behind
`[agents] state_labels`, and `status --item --json`'s `labels`"""

import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import state_labels
from shipmill.agents import AgentsConfig, gh_identity_of
from shipmill.app import default_key
from shipmill.cli import main
from shipmill.config import Table
from shipmill.decision_label import QUESTION_MARKER, Comment, known_zones, question_zone
from shipmill.errors import ReleaseError
from shipmill.item_status import Holder, Kind, Step
from shipmill.queue import Item
from shipmill.state_labels import Open, Plan, Request, change, description, is_state, labels, parse_open
from tests import test_app
from tests.test_app_gh import Host, host
from tests.test_status_picture import REPO, Refused, repo_with_release
from tests.test_status_picture import host as login
from tests.test_status_summary import SummaryFake

__all__ = ["host"]  # the fixture: a home and a PATH whose gh is a fake

BOT = "shipmill-demo[bot]"
OPEN_ROUTE = f"repos/{REPO}/issues?state=open&per_page=100"
LABELS_ROUTE = f"repos/{REPO}/labels?per_page=100"
WRITES = {"POST", "DELETE", "PATCH", "PUT"}
ACT = '\n[autonomy]\nland = "act"\n'  # so the gate lands: pull request #9 is the agent's
ON = '[agents]\nprompt = "/shipmill:github-issue-triage {repo}"\nidentity = "host"\nstate_labels = true\n' + ACT
OFF = '[agents]\nprompt = "/shipmill:github-issue-triage {repo}"\nidentity = "host"\n' + ACT
# the Fake's picture: issue #4 is an opportunity that waits on the maintainer, pull request #9's check failed
WANTED = {4: ["holder:maintainer", "step:accept"], 9: ["holder:agent", "step:land"]}


def record(holder: Holder, step: Step | None = None) -> Item:
    return Item(5, Kind.ISSUE, holder, None, None, "why", "clears", step, (), ())


def asked(zone: str | None, author: str = "amy", association: str = "OWNER") -> Comment:
    lines = [QUESTION_MARKER, *([] if zone is None else [f"<!-- shipmill:zone {zone} -->"]), "Decision needed: which?"]
    return author, association, "\n".join(lines)


class Reads(SummaryFake):
    """SummaryFake's picture, plus the open items' labels, the repo's labels and each item's
    comments, as the labels command reads them"""

    def __init__(
        self,
        carried: Mapping[int, Sequence[str]] | None = None,
        comments: Mapping[int, Sequence[Comment]] | None = None,
        repo: Sequence[str] = (),
        fail: str | None = None,
    ) -> None:
        super().__init__()
        self.carried: dict[int, Sequence[str]] = {4: [], 9: []} | dict(carried or {})
        self.comments = dict(comments or {})
        self.repo = list(repo)
        self.fail = fail

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:3] != ["gh", "api", "--paginate"]:
            return super().__call__(cmd)
        self.seen.append(cmd)
        route = cmd[3]
        if self.fail is not None and self.fail in route:
            return subprocess.CompletedProcess(cmd, 1, "", "gh: Bad Gateway (HTTP 502)\n")
        if route == OPEN_ROUTE:
            lines = [json.dumps([n, n == 9, list(names)]) for n, names in self.carried.items()]
        elif route == LABELS_ROUTE:
            lines = self.repo
        elif (found := re.fullmatch(rf"repos/{REPO}/issues/(\d+)/comments", route)) is not None:
            lines = [json.dumps(list(c)) for c in self.comments.get(int(found[1]), ())]
        elif (found := re.fullmatch(rf"repos/{REPO}/issues/(\d+)/labels", route)) is not None:
            lines = list(self.carried[int(found[1])])
        else:
            raise AssertionError(f"an unexpected read: {route}")
        return subprocess.CompletedProcess(cmd, 0, "".join(line + "\n" for line in lines), "")

    def routes(self) -> list[str]:
        return [c[3] for c in self.seen if c[:3] == ["gh", "api", "--paginate"]]


@dataclass
class Gh:
    """`shipmill gh`'s gh: every call it is given, without the binary; fail: the write that fails, from 1"""

    calls: list[list[str]] = field(default_factory=list)
    fail: int | None = None

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        self.calls.append(list(argv[1:]))
        if self.fail == len(self.writes):
            return 1, "HTTP 502\n"
        return 0, ""

    @property
    def writes(self) -> list[list[str]]:
        return [c for c in self.calls if set(c) & WRITES]


def checkout(tmp_path: Path, config: str | None = ON) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    root = repo_with_release(tmp_path / "repo")
    if config is not None:
        (root / ".github").mkdir()
        (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    return root


def run(root: Path, host: Host, reads: Reads, gh: Gh, *args: str) -> int:
    """`shipmill labels` as the entry point runs it: an error is its message on stderr and exit 2"""
    try:
        return main(
            ["--repo", str(root), "labels", *args],
            state=reads,
            login=login,
            gh_capture=gh,
            environ=host.env(),
            home=host.home,
        )
    except ReleaseError as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        return 2


def added(gh: Gh, number: int) -> list[str]:
    """The labels one POST added to the item, or [] when no call added any"""
    found = [c for c in gh.writes if f"repos/{REPO}/issues/{number}/labels" in c and "POST" in c]
    assert len(found) <= 1  # S-117-7: the missing ones in one call
    return [part.removeprefix("labels[]=") for call in found for part in call if part.startswith("labels[]=")]


def removed(gh: Gh, number: int) -> list[str]:
    prefix = f"repos/{REPO}/issues/{number}/labels/"
    return [part.removeprefix(prefix) for c in gh.writes if "DELETE" in c for part in c if part.startswith(prefix)]


@pytest.mark.parametrize(
    ("item", "zone", "wanted"),
    [
        (record(Holder.AGENT, Step.BUILD), None, ("holder:agent", "step:build")),
        (record(Holder.MAINTAINER, Step.DECIDE), "scope", ("holder:maintainer", "step:decide", "zone:scope")),
        (record(Holder.POSTPONED), None, ("holder:postponed",)),  # an event clears it: no step
        (record(Holder.ATTENTION), None, ("holder:attention",)),
        (record(Holder.NOBODY), "security", ("holder:nobody", "zone:security")),
    ],
)
def test_s117_4_the_function_gives_the_holder_always_the_step_and_zone_when_there_is_one(
    item: Item, zone: str | None, wanted: tuple[str, ...]
) -> None:
    assert labels(item, zone) == wanted
    assert all(is_state(name) for name in wanted)


def test_s117_4_every_holder_and_step_has_its_label_and_description() -> None:
    for holder in Holder:
        assert labels(record(holder), None) == (f"holder:{holder.value}",)
        assert description(f"holder:{holder.value}").endswith("(written by shipmill)")
    for step in Step:
        assert labels(record(Holder.AGENT, step), None)[1] == f"step:{step.value}"
        assert description(f"step:{step.value}").startswith("Next step: ")
    assert description("zone:scope") == "Its open question's zone: scope (written by shipmill)"
    assert all(len(description(f"zone:{zone}")) <= 100 for zone in known_zones())  # GitHub's limit
    with pytest.raises(ValueError, match="no state label"):
        description("needs-decision")


def test_s117_5_the_zone_is_the_newest_trusted_questions() -> None:
    known = known_zones()
    assert question_zone([asked("scope")], BOT, known) == "scope"
    assert question_zone([asked("scope", BOT, "NONE")], BOT, known) == "scope"  # the App's own
    assert question_zone([asked("scope"), asked("security")], BOT, known) == "security"  # the newest
    assert question_zone([asked("scope")], None, known) == "scope"  # no App: a person's question
    # no such question, no zone line, or an unknown id: none
    assert question_zone([asked("scope", "mallory", "NONE")], BOT, known) is None
    assert question_zone([("amy", "OWNER", "just a comment")], BOT, known) is None
    assert question_zone([asked(None)], BOT, known) is None
    assert question_zone([asked("no-such-zone")], BOT, known) is None
    assert question_zone([], BOT, known) is None


def test_s117_5_only_an_item_labelled_needs_decision_has_its_comments_read(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    reads = Reads({4: ["needs-decision", "opportunity"]}, {4: [asked("scope")], 9: [asked("security")]})
    code = run(checkout(tmp_path), host, reads, Gh(), "--dry-run", "--json")
    found = {i["number"]: i["labels"] for i in json.loads(capsys.readouterr().out)["items"]}
    assert code == 0
    assert found == {4: [*WANTED[4], "zone:scope"], 9: WANTED[9]}
    assert [r for r in reads.routes() if r.endswith("/comments")] == [f"repos/{REPO}/issues/4/comments"]


def test_s117_6_dry_run_prints_what_differs_and_writes_nothing(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path)
    reads, gh = Reads({4: ["holder:agent", "opportunity"], 9: WANTED[9]}), Gh()
    assert run(root, host, reads, gh, "--dry-run") == 0
    assert capsys.readouterr().out.splitlines() == [
        "#4 issue: +holder:maintainer +step:accept -holder:agent",
        "1 changed, 1 unchanged",
    ]
    assert gh.writes == []
    assert run(root, host, Reads({4: ["holder:agent"]}, repo=["holder:agent"]), gh, "--dry-run", "--json") == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and gh.writes == []
    assert json.loads(out) == {
        "schema": 1,
        "repo": REPO,
        "created": ["holder:maintainer", "step:accept", "step:land"],
        "items": [
            {
                "number": 4,
                "kind": "issue",
                "labels": WANTED[4],
                "add": WANTED[4],
                "remove": ["holder:agent"],
            },
            {"number": 9, "kind": "pull", "labels": WANTED[9], "add": WANTED[9], "remove": []},
        ],
    }


def test_s117_6_item_sets_only_the_items_named_and_an_unknown_one_exits_2(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root, gh = checkout(tmp_path), Gh()
    assert run(root, host, Reads(), gh, "--item", "9", "--json") == 0
    found = json.loads(capsys.readouterr().out)
    assert [i["number"] for i in found["items"]] == [9]
    assert added(gh, 9) == WANTED[9] and added(gh, 4) == []
    gh = Gh()
    assert run(root, host, Reads(), gh, "--item", "9", "--item", "77") == 2
    assert "#77 is no open issue or pull request" in capsys.readouterr().err
    assert gh.writes == []


def test_s117_7_it_adds_in_one_call_removes_each_and_touches_no_other_label(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    carried = {
        4: ["holder:agent", "step:build", "zone:scope", "opportunity", "holder"],
        9: ["step:land", "bug"],
    }
    gh = Gh()
    assert run(checkout(tmp_path), host, Reads(carried, repo=["holder:maintainer"]), gh) == 0
    assert added(gh, 4) == WANTED[4] and removed(gh, 4) == ["holder%3Aagent", "step%3Abuild", "zone%3Ascope"]
    assert added(gh, 9) == ["holder:agent"] and removed(gh, 9) == []  # an issue and a pull request alike
    named = {part for call in gh.writes for part in call}
    assert not any("opportunity" in part or "bug" in part or part.endswith("/holder") for part in named)
    assert capsys.readouterr().out.splitlines()[-1] == "2 changed, 0 unchanged"


def test_s117_7_change_counts_only_state_labels() -> None:
    item = Open(4, Kind.ISSUE, frozenset({"holder:agent", "bug", "zone:scope", "steps"}))
    found = change(item, ("holder:agent", "step:build"))
    assert (found.add, found.remove) == (("step:build",), ("zone:scope",))
    assert found.line == "#4 issue: +step:build -zone:scope"


def test_s117_8_a_repo_that_matches_gets_no_write(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    carried = {4: [*WANTED[4], "opportunity"], 9: WANTED[9]}
    reads, gh = Reads(carried), Gh()
    assert run(checkout(tmp_path), host, reads, gh) == 0
    assert gh.writes == []
    assert capsys.readouterr().out == "0 changed, 2 unchanged\n"
    assert LABELS_ROUTE not in reads.routes()  # nothing to add, so the repo's labels aren't read


def test_s117_9_a_label_the_repo_lacks_is_created_before_its_first_use(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    reads, gh = Reads({9: WANTED[9]}, repo=["holder:agent", "step:land", "step:accept", "bug"]), Gh()
    assert run(checkout(tmp_path), host, reads, gh, "--json") == 0
    creates = [c for c in gh.writes if f"repos/{REPO}/labels" in c]
    assert len(creates) == 1 and "name=holder:maintainer" in creates[0]  # none that no item gets
    assert "description=Waits on the maintainer (written by shipmill)" in creates[0]
    assert gh.writes.index(creates[0]) < next(i for i, c in enumerate(gh.writes) if "labels[]=holder:maintainer" in c)
    assert json.loads(capsys.readouterr().out)["created"] == ["holder:maintainer"]
    assert reads.routes().count(LABELS_ROUTE) == 1


def test_s117_10_the_key_defaults_to_false_and_takes_only_a_boolean(tmp_path: Path) -> None:
    def parsed(extra: str) -> AgentsConfig:
        root = tmp_path / str(len(list(tmp_path.iterdir())))
        root.mkdir()
        path = root / "shipmill.toml"
        path.write_text(f'[agents]\nprompt = "/t"\n{extra}', encoding="utf-8")
        return AgentsConfig.parse(Table(tomllib.loads(path.read_text(encoding="utf-8")), path.name).table("agents"))

    assert parsed("").state_labels is False
    assert parsed("state_labels = true\n").state_labels is True
    for bad in ('"true"', "1", '["true"]'):
        with pytest.raises(ReleaseError, match="state_labels"):
            parsed(f"state_labels = {bad}\n")
    assert gh_identity_of(checkout(tmp_path / "on")).state_labels is True
    assert gh_identity_of(checkout(tmp_path / "off", OFF)).state_labels is False
    assert gh_identity_of(checkout(tmp_path / "none", None)).state_labels is False


@pytest.mark.parametrize("config", [OFF, None])
def test_s117_10_without_the_key_it_exits_2_and_dry_run_and_clear_run(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], config: str | None
) -> None:
    root = checkout(tmp_path, config)
    reads, gh = Reads(), Gh()
    assert run(root, host, reads, gh) == 2
    assert "[agents] state_labels = true" in capsys.readouterr().err
    assert gh.calls == [] and reads.seen == []  # before any read or write
    assert run(root, host, Reads(), gh, "--dry-run") == 0
    assert capsys.readouterr().out.splitlines()[-1] == "2 changed, 0 unchanged"
    assert gh.writes == []
    if config is not None:  # a write needs an identity; the key alone doesn't stop --clear
        assert run(root, host, Reads({4: ["holder:agent"]}), gh, "--clear") == 0
        assert removed(gh, 4) == ["holder%3Aagent"]


def test_s117_11_clear_removes_every_state_label_and_adds_none(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    carried = {4: ["holder:maintainer", "step:accept", "zone:scope", "needs-decision"], 9: ["holder:agent", "bug"]}
    reads, gh = Reads(carried), Gh()
    assert run(checkout(tmp_path), host, reads, gh, "--clear") == 0
    assert removed(gh, 4) == ["holder%3Amaintainer", "step%3Aaccept", "zone%3Ascope"]
    assert removed(gh, 9) == ["holder%3Aagent"]
    assert not any("POST" in c for c in gh.writes)
    assert capsys.readouterr().out.splitlines() == [
        "#4 issue: -holder:maintainer -step:accept -zone:scope",
        "#9 pull: -holder:agent",
        "2 changed, 0 unchanged",
    ]
    assert reads.routes() == [OPEN_ROUTE]  # it wants no label, so it reads no facts and no comments
    assert not any(c[1].endswith(".py") for c in reads.seen)


def test_s117_12_it_writes_as_shipmill_gh_writes_and_is_refused_where_gh_is(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = Gh()
    assert run(checkout(tmp_path / "host"), host, Reads(), gh) == 0
    assert gh.writes and all(c[0] == "api" for c in gh.writes)  # through shipmill gh's own gh
    capsys.readouterr()
    # no identity chosen: `shipmill gh` refuses a write, so nothing is written
    undecided = '[agents]\nprompt = "/t"\nstate_labels = true\n' + ACT
    gh = Gh()
    assert run(checkout(tmp_path / "undecided", undecided), host, Reads(), gh) == 2
    assert gh.writes == []
    assert "identity" in capsys.readouterr().err


def test_s117_13_one_read_of_the_facts_one_of_the_labels_and_comments_only_under_a_question(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    reads = Reads({4: ["needs-decision"], 9: WANTED[9]}, {4: [asked("scope")]}, repo=["holder:agent"])
    assert run(checkout(tmp_path), host, reads, Gh()) == 0
    scripts = [Path(c[1]).name for c in reads.seen if c[1].endswith(".py")]
    assert scripts.count("triage_state.py") == 1 and scripts.count("watch_state.py") == 1
    assert sorted(reads.routes()) == sorted([OPEN_ROUTE, LABELS_ROUTE, f"repos/{REPO}/issues/4/comments"])
    assert not any(c[:3] == ["gh", "pr", "view"] for c in reads.seen)  # no read per item
    assert not any(c[1:3] == ["status", "--item"] or "status" in c[:4] and "--item" in c for c in reads.seen)


def test_s117_13_a_failed_read_of_the_apps_bot_login_exits_2_and_writes_nothing(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    # the App's questions would read unanswered, so its items' zones and holders would be wrong
    config = f'[agents]\nprompt = "/t"\napp_id = {test_app.APP_ID}\nstate_labels = true\n' + ACT
    root = checkout(tmp_path, config)
    key = default_key(test_app.APP_ID, host.home)
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text("not a real key\n", encoding="utf-8")
    key.chmod(0o600)
    reads, gh = Reads({4: ["needs-decision"]}, {4: [asked("scope", BOT, "NONE")]}), Gh()
    try:
        code = main(
            ["--repo", str(root), "labels"],
            state=reads,
            login=login,
            gh_capture=gh,
            environ=host.env(),
            home=host.home,
            api=Refused(),
            signer=test_app.FakeSigner(),
        )
    except ReleaseError as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        code = 2
    assert code == 2 and gh.calls == []
    assert "the App's bot login can't be read" in capsys.readouterr().err


@pytest.mark.parametrize("fail", ["issues?state=open", "/comments", "/labels?per_page"])
def test_s117_13_a_failed_read_exits_2_and_writes_nothing(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], fail: str
) -> None:
    reads, gh = Reads({4: ["needs-decision"]}, {4: [asked("scope")]}, fail=fail), Gh()
    assert run(checkout(tmp_path), host, reads, gh) == 2
    assert gh.writes == [] and capsys.readouterr().out == ""


def test_s117_7_a_failed_write_exits_2_naming_the_item_and_keeps_what_is_written(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = Gh(fail=2)  # the second write
    assert run(checkout(tmp_path), host, Reads(repo=[*WANTED[4], *WANTED[9]]), gh) == 2
    assert added(gh, 4) == WANTED[4] and len(gh.writes) == 2
    err = capsys.readouterr().err
    assert "labelling #9" in err and "the next run finishes the rest" in err


def test_s117_14_status_item_json_carries_the_functions_labels(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path)
    carried, comments = {4: ["needs-decision", "opportunity"]}, {4: [asked("scope")]}
    assert run(root, host, Reads(carried, comments), Gh(), "--dry-run", "--json") == 0
    planned = {i["number"]: i["labels"] for i in json.loads(capsys.readouterr().out)["items"]}
    for number in (4, 9):
        reads = Reads(carried, comments)
        assert main(["--repo", str(root), "status", "--item", str(number), "--json"], state=reads, login=login) == 0
        found = json.loads(capsys.readouterr().out)
        assert found["labels"] == planned[number]
        assert found["schema"] == 1 and found["step"] is None
    assert planned[4] == [*WANTED[4], "zone:scope"]
    reads = Reads(carried, comments)
    assert main(["--repo", str(root), "status", "--item", "9"], state=reads, login=login) == 0
    assert "holder:" not in capsys.readouterr().out and not any(r.endswith("/labels") for r in reads.routes())


def test_s117_15_the_install_guide_names_the_key_the_groups_and_whose_they_are() -> None:
    text = (Path(__file__).parents[1] / "docs" / "install.md").read_text(encoding="utf-8")
    for said in ("state_labels = false", "`holder:<holder>`", "`step:<kind>`", "`zone:<id>`", "$CR labels"):
        assert said in text
    assert "The labels are shipmill's to write" in text


def test_parse_open_refuses_what_is_no_item() -> None:
    assert parse_open('[4, false, ["a"]]\n\n[9, true, []]\n') == {
        4: Open(4, Kind.ISSUE, frozenset({"a"})),
        9: Open(9, Kind.PULL, frozenset()),
    }
    for bad in ("nope", "[4, false]", '["4", false, []]', "[4, 0, []]", "[4, false, [1]]", "[true, false, []]"):
        with pytest.raises(ReleaseError, match="can't be read"):
            parse_open(bad + "\n")


def test_plan_text_counts_changed_and_unchanged() -> None:
    same = change(Open(4, Kind.ISSUE, frozenset({"holder:agent"})), ("holder:agent",))
    assert not same.changed
    assert Plan(REPO, (same,), ()).text() == "0 changed, 1 unchanged\n"
    assert state_labels.KEY == "state_labels" and Request(()).dry_run is False
