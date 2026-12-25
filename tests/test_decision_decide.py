"""`decision decide` (specs 030, 150 and 171 slice 16): the decided comment of a decision at `notify`,
posted once with its label, and what refuses it before any write"""

import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import BODY_LIMIT, marked
from shipmill.domain.measures import thread_answers
from shipmill.ops.decision_decide import decided_body

from .test_decision_ask import CHECKS, HEAD, POST, URL, message, refused, run_of
from .write_world import BOT, CONFIG, REPO, World, comment

LABEL = "EDIT issue 7"
NOTIFY = f'{CONFIG}\n[decisions]\ninterpretation = "notify"\naccepted-spec = "notify"\n'
WORDS = {
    "--to": "amy",
    "--zone": "interpretation",
    "--text": "the parser reads `--old` as `--new`",
    "--why": "S-012-3 names both",
    "--not-taken": "refuse `--old`, which breaks two scripts",
}


def argv(*more: str, **words: str) -> tuple[str, ...]:
    """The command, a word given by its flag's name with `_` for `-`"""
    given = WORDS | {f"--{name.replace('_', '-')}": value for name, value in words.items()}
    return ("decision", "decide", "7", *(part for pair in given.items() for part in pair), *more)


# proves: S-150-6, S-171-29
def test_s150_6_the_decided_comment_is_posted_with_its_label(tmp_path: Path) -> None:
    world = World.at(tmp_path, config=NOTIFY)
    done = world.run(*argv()).json
    assert (done["comment"], done["label_added"], done["head"]) == (f"{URL}9000000000", True, None)
    assert done["until"] == "2026-12-25T12:00:30Z"
    assert (world.steps, world.labels) == (["LABEL decided", POST, LABEL], ["decided"])
    [body] = world.bodies
    assert body.splitlines()[:6] == [
        "Decided in zone interpretation, open to a veto until 2026-12-25 12:00.",
        "<!-- shipmill:decided zone=interpretation until=2026-12-25T12:00:30Z -->",
        "@amy Decided without waiting: the parser reads `--old` as `--new`",
        "",
        "Why: S-012-3 names both",
        "Not taken: refuse `--old`, which breaks two scripts",
    ]
    until = dt.datetime(2026, 12, 25, 12, 0, 30, tzinfo=dt.UTC)
    assert question_family.decided(body) == question_family.Decided("interpretation", until, None)
    assert thread_answers.marker(body) == ("decided", "interpretation", False)


def test_s150_6_the_window_is_the_default_branchs_veto_hours(tmp_path: Path) -> None:
    world = World.at(tmp_path, config=f"{NOTIFY}veto_hours = 48\n")
    assert world.run(*argv()).json["until"] == "2026-12-26T12:00:30Z"


# proves: S-171-3
def test_s171_3_a_later_run_finds_the_comment_with_its_window_and_adds_the_label(tmp_path: Path) -> None:
    world = World.at(tmp_path, config=NOTIFY)
    world.replay.state["labels"].append("decided")
    world.fail(1)
    done = world.run(*argv())
    assert (done.codes, done.json["written"]) == (["FAILED"], [f"{URL}9000000000"])
    world.now += dt.timedelta(hours=2)
    again = world.run(*argv()).json
    assert (again["already"], again["label_added"], again["until"]) == (True, True, "2026-12-25T12:00:30Z")
    assert (world.steps, len(world.bodies)) == ([POST, LABEL, LABEL], 1)
    other = world.run(*argv(text="the parser reads neither")).json
    assert (other["already"], len(world.bodies)) == (False, 2)
    assert world.run(*argv()).json["already"] is False  # another decision came after the first


# proves: S-150-7
def test_s150_7_a_decision_on_an_accepted_spec_names_the_pull_requests_head(tmp_path: Path) -> None:
    world = World.at(tmp_path, config=NOTIFY, pull=True)
    assert world.run(*argv()).json["head"] is None  # another zone reads no head
    reads = json.dumps({"headRefOid": HEAD, "statusCheckRollup": [run_of("lint", "FAILURE")]})
    world.replay.state["reads"][CHECKS] = reads
    assert world.run(*argv(zone="accepted-spec")).json["head"] == HEAD  # whatever its checks say
    decided = question_family.decided(world.bodies[-1])
    assert decided is not None and decided.head == HEAD


# proves: S-150-8
@pytest.mark.parametrize(
    ("level", "path"),
    [
        ("act", "goes on with no comment"),
        ("ask", "decision ask 7 --to amy --zone interpretation"),
        ("never", "role:maintainer"),
    ],
)
def test_s150_8_a_zone_not_at_notify_names_its_level_and_way(tmp_path: Path, level: str, path: str) -> None:
    config = NOTIFY.replace('interpretation = "notify"', f'interpretation = "{level}"')
    world = World.at(tmp_path, config=config)
    done = world.run(*argv())
    assert refused(done, world) == ["NOT_NOTIFY"]
    assert f"`{level}`" in message(done) and path in message(done)


@pytest.mark.parametrize(
    ("stage", "zone", "level"),
    [("", "triage", "act"), ('triage = "propose"\n', "triage", "ask"), ('triage = "observe"\n', "triage", "observe")],
    ids=["default", "propose", "observe"],
)
def test_2815_a_stage_of_the_release_side_has_a_level_too(tmp_path: Path, stage: str, zone: str, level: str) -> None:
    """The old command said that the zone had no level on the default branch"""
    world = World.at(tmp_path, config=f"{NOTIFY}\n[autonomy]\n{stage}")
    done = world.run(*argv(zone=zone))
    assert refused(done, world) == ["NOT_NOTIFY"] and f"`{level}`" in message(done)


ADVISORIES = [
    ("CVE-2024-3094", "CVE-2024-3094"),
    ("(cve-2021-44228)", "cve-2021-44228"),
    ("https://nvd.nist.gov/vuln/detail/CVE-2024-3094", "CVE-2024-3094"),
    ("GHSA-jfh8-c2jp-5v3q", "GHSA-jfh8-c2jp-5v3q"),
    ("CVE-24-3094", None),
    ("CVE-2024-123", None),
    ("GHSA-abcd-efgh-ijkl", None),  # a, b, d, e, i, k, l: no GHSA letters
    ("xCVE-2024-3094", None),
]


# proves: S-030-25
@pytest.mark.parametrize(("text", "found"), ADVISORIES)
@pytest.mark.parametrize("where", ["body", "comment", "text", "why", "not_taken"])
def test_s030_25_a_decision_on_a_known_vulnerability_is_asked(
    tmp_path: Path, text: str, found: str | None, where: str
) -> None:
    world = World.at(
        tmp_path,
        config=NOTIFY,
        body=text if where == "body" else "",
        comments=(comment(101, "mallory", f"see {text}"),) if where == "comment" else (),
    )
    done = world.run(*argv(**({where: f"about {text}"} if where not in ("body", "comment") else {})))
    if found is None:
        assert done.code == 0, done.out
        return
    assert refused(done, world) == ["ADVISORY"]
    assert found in message(done) and "decision ask 7 --to amy --zone security" in message(done)


@pytest.mark.parametrize(
    ("words", "codes"),
    [
        ({"zone": "nowhere"}, ["UNKNOWN_ZONE"]),
        ({"to": "amy b"}, ["BAD_ARGUMENTS"]),
        ({"text": "two\nlines"}, ["BAD_ARGUMENTS"]),
        ({"not_taken": " "}, ["BAD_ARGUMENTS"]),
        ({"why": " ", "zone": "nowhere", "text": "CVE-2026-12345"}, ["BAD_ARGUMENTS", "UNKNOWN_ZONE", "ADVISORY"]),
        ({"why": "thanks @bob"}, ["MENTION"]),
        ({"why": "x\n<!-- shipmill:waits-on o/r#1 -->"}, ["RECORD_MARKER"]),
        ({"why": "x" * BODY_LIMIT}, ["TOO_LONG"]),
        ({"why": "the token ghp_" + "a1B2" * 9}, ["LEAK"]),
    ],
)
def test_s150_11_every_broken_rule_refuses_before_any_write(
    tmp_path: Path, words: dict[str, str], codes: list[str]
) -> None:
    world = World.at(tmp_path, config=NOTIFY)
    assert refused(world.run(*argv(**words)), world) == codes


def test_s150_8_without_agents_there_are_no_zones(tmp_path: Path) -> None:
    world = World.at(tmp_path, config=CONFIG[: CONFIG.index("[agents]")])
    assert refused(world.run(*argv("--dry-run")), world) == ["UNKNOWN_ZONE"]


def test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing(tmp_path: Path) -> None:
    world = World.at(tmp_path, config=NOTIFY)
    shown = world.run(*argv("--dry-run")).json
    assert (shown["comment"], shown["label_added"], world.steps) == (None, False, [])
    assert world.run(*argv()).code == 0
    assert world.bodies == [marked(shown["lines"][0])] or world.bodies[0].startswith(shown["lines"][0])


def test_s150_6_the_pool_writes_its_decided_comment_with_the_same_words() -> None:
    until = dt.datetime(2026, 12, 13, 12, tzinfo=dt.UTC)
    body = decided_body("scope", until, None, "closed #4 as a duplicate of #3 (P-1)", "w", "x")
    assert body.splitlines()[2] == "Decided without waiting: closed #4 as a duplicate of #3 (P-1)"


def test_s150_6_the_text_is_the_decision_and_not_the_output(tmp_path: Path) -> None:
    """`--text` takes the decision here, so on a terminal the URL is printed and `--json` asks for JSON"""
    world = World.at(tmp_path, config=NOTIFY)
    assert world.run(*argv(), tty=True).out == f"https://github.com/{REPO}/issues/7#issuecomment-9000000000\n"
    assert world.run(*argv("--json"), tty=True).json["already"] is True
    assert world.item["comments"][0]["user"]["login"] == BOT
