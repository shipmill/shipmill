"""`shipmill claim`, for a session started by hand (spec 102): claim, renew, release, and list
the claim refs, on an injected stand-in for GitHub's git refs and commits"""

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig, gh_identity_of
from shipmill.claims import Claim, ClaimNumber, ClaimsHub, Holder, Until, Written, read_claims, take, take_over
from shipmill.cli import _claims_gh, _gate_claims, _gate_writes, _GhPath, _GhReaders, main
from shipmill.config import CONFIG_PATH, Table
from shipmill.errors import ReleaseError
from shipmill.forge.writer import AppReach
from shipmill.github import GhCli

from .conftest import Repo
from .test_claims import FakeHub

NOW = dt.datetime(2026, 12, 1, 10, 30, 45, tzinfo=dt.UTC)
SLUG = "acme/web"
MINE = Holder("8d6e3a1b-2c4f-4e5d-9a7b-0c1d2e3f4a5b")
GATE = Holder("gate 5f1c0d2e")
WRITES = ("commit", "create", "update")


@dataclass
class Hubs:
    """The claims stand-in `claim` is handed, and each (checkout, repo, writes) it was asked for"""

    hub: FakeHub = field(default_factory=FakeHub)
    asked: list[tuple[Path, str, bool]] = field(default_factory=list)

    def __call__(self, top: Path, repo: str, writes: bool) -> ClaimsHub:
        self.asked.append((top, repo, writes))
        return self.hub

    @property
    def written(self) -> list[str]:
        return [c for c in self.hub.calls if c in WRITES]


@pytest.fixture
def checkout(repo: Repo) -> Repo:
    repo.git.run("remote", "set-url", "origin", f"https://github.com/{SLUG}.git")
    return repo


def run(repo: Repo, hubs: Hubs, *args: str, env: dict[str, str] | None = None) -> int:
    return main(["--repo", str(repo.root), "claim", *args], claims=hubs, now=NOW, environ=env or {})


def hold(hubs: Hubs, holder: Holder, minutes: int, number: int = 12) -> None:
    """Another writer's claim on the number, until now plus minutes (negative: lapsed)"""
    until = Until.at(NOW + dt.timedelta(minutes=minutes))
    assert take(hubs.hub, Claim(ClaimNumber(number), holder, until)).value == "written"
    hubs.hub.calls.clear()


def tip_claim(hubs: Hubs, number: int = 12) -> Claim | None:
    found = {r.number.value: r.claim for r in read_claims(hubs.hub)}
    hubs.hub.calls.clear()
    return found[number]


def test_s102_11_a_free_number_is_claimed_for_claim_minutes_as_a_new_holder(
    checkout: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    hubs = Hubs()
    assert run(checkout, hubs, "12") == 0
    line = capsys.readouterr().out.strip()
    found = re.fullmatch(r"claimed #12 until 2026-12-01T11:30Z as ([0-9a-f-]{36})", line)
    assert found is not None, line
    assert tip_claim(hubs) == Claim(ClaimNumber(12), Holder(found[1]), Until.parse("2026-12-01T11:30Z"))
    assert hubs.asked == [(checkout.root, SLUG, True)]


def test_s102_11_a_lapsed_claim_is_taken_over_with_minutes_and_the_environments_holder(
    checkout: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    hubs = Hubs()
    hold(hubs, GATE, -1)
    env = {"SHIPMILL_CLAIM_HOLDER": str(MINE)}
    assert run(checkout, hubs, "12", "--minutes", "15", env=env) == 0
    assert capsys.readouterr().out == f"claimed #12 until 2026-12-01T10:45Z as {MINE}\n"
    assert tip_claim(hubs) == Claim(ClaimNumber(12), MINE, Until.parse("2026-12-01T10:45Z"))


def test_s102_11_another_holders_live_claim_exits_1_naming_it_and_writes_nothing(
    checkout: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    hubs = Hubs()
    hold(hubs, GATE, 30)
    assert run(checkout, hubs, "12", "--holder", str(MINE)) == 1
    assert capsys.readouterr().out == "#12 claimed by gate 5f1c0d2e until 2026-12-01T11:00Z\n"
    assert hubs.written == []
    assert tip_claim(hubs) == Claim(ClaimNumber(12), GATE, Until.parse("2026-12-01T11:00Z"))


@pytest.mark.parametrize("by_env", [False, True])
def test_s102_11_the_live_claims_own_holder_renews_it(
    checkout: Repo, capsys: pytest.CaptureFixture[str], by_env: bool
) -> None:
    hubs = Hubs()
    hold(hubs, GATE, 10)
    args, env = (("12",), {"SHIPMILL_CLAIM_HOLDER": str(GATE)}) if by_env else (("12", "--holder", str(GATE)), {})
    assert run(checkout, hubs, *args, env=env) == 0
    assert capsys.readouterr().out == "claimed #12 until 2026-12-01T11:30Z as gate 5f1c0d2e\n"
    assert hubs.written == ["commit", "update"]  # a move, not a second create
    assert tip_claim(hubs) == Claim(ClaimNumber(12), GATE, Until.parse("2026-12-01T11:30Z"))


def test_s102_11_holder_flag_wins_over_the_environment(checkout: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    hubs = Hubs()
    hold(hubs, GATE, 10)
    assert run(checkout, hubs, "12", "--holder", str(MINE), env={"SHIPMILL_CLAIM_HOLDER": str(GATE)}) == 1
    assert capsys.readouterr().out == "#12 claimed by gate 5f1c0d2e until 2026-12-01T10:40Z\n"


def test_s102_11_a_take_another_writer_beat_exits_1_naming_its_claim(
    checkout: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    """Both read no claim; the other create lands first, so this one's create reads as taken"""
    hubs = Hubs()

    class Racing(FakeHub):
        def create_ref(self, ref: str, sha: str) -> bool:
            if ref not in self.refs:
                other = Claim(ClaimNumber(12), GATE, Until.parse("2026-12-01T11:30Z"))
                self.refs[ref] = self.create_commit(other.message, [])
            return super().create_ref(ref, sha)

    hubs.hub = Racing()
    assert run(checkout, hubs, "12", "--holder", str(MINE)) == 1
    assert capsys.readouterr().out == "#12 claimed by gate 5f1c0d2e until 2026-12-01T11:30Z\n"


def test_s102_11_a_renewal_the_same_holder_beat_reads_as_its_own_claim(
    checkout: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    """The gate's tick renews `gate <id>`'s claim while its session, whose env names the same
    holder (S-102-8), renews it too: the claim the move lost to is the holder's own, exit 0"""
    hubs = Hubs()
    hold(hubs, GATE, 10)
    renewed = Claim(ClaimNumber(12), GATE, Until.parse("2026-12-01T11:40Z"))
    hubs.hub.race = hubs.hub.create_commit(renewed.message, [hubs.hub.refs["refs/shipmill/claims/12"]])
    assert run(checkout, hubs, "12", env={"SHIPMILL_CLAIM_HOLDER": str(GATE)}) == 0
    assert capsys.readouterr().out == "claimed #12 until 2026-12-01T11:40Z as gate 5f1c0d2e\n"


def test_s102_12_release_ends_the_holders_claim_now(checkout: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    hubs = Hubs()
    hold(hubs, MINE, 30)
    assert run(checkout, hubs, "12", "--release", "--holder", str(MINE)) == 0
    assert capsys.readouterr().out == f"released #12 as {MINE}\n"
    assert tip_claim(hubs) == Claim(ClaimNumber(12), MINE, Until.parse("2026-12-01T10:30Z"))
    assert run(checkout, hubs, "--list") == 0
    assert capsys.readouterr().out == ""  # released: lapsed at once


def test_s102_12_release_of_another_holders_live_claim_exits_1(
    checkout: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    hubs = Hubs()
    hold(hubs, GATE, 30)
    assert run(checkout, hubs, "12", "--release", env={"SHIPMILL_CLAIM_HOLDER": str(MINE)}) == 1
    assert capsys.readouterr().out == "#12 claimed by gate 5f1c0d2e until 2026-12-01T11:00Z\n"
    assert hubs.written == []


@pytest.mark.parametrize("before", [None, -5])
def test_s102_12_release_with_no_live_claim_says_not_claimed(
    checkout: Repo, capsys: pytest.CaptureFixture[str], before: int | None
) -> None:
    hubs = Hubs()
    if before is not None:
        hold(hubs, MINE, before)
    assert run(checkout, hubs, "12", "--release", "--holder", str(MINE)) == 0
    assert capsys.readouterr().out == "#12 not claimed\n"
    assert hubs.written == []


def listed(hubs: Hubs) -> None:
    hold(hubs, GATE, 50, number=7)
    hold(hubs, MINE, 20, number=31)
    hold(hubs, GATE, -3, number=4)  # lapsed: left out
    garbled = hubs.hub.create_commit("a message that isn't a claim", [])
    assert hubs.hub.create_ref("refs/shipmill/claims/9", garbled)
    hubs.hub.calls.clear()


def test_s102_13_list_prints_the_live_claims_oldest_until_first_and_unreadable_ones(
    checkout: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    hubs = Hubs()
    listed(hubs)
    assert run(checkout, hubs, "--list") == 0
    assert capsys.readouterr().out == (
        f"#31 {MINE} until 2026-12-01T10:50Z\n#7 gate 5f1c0d2e until 2026-12-01T11:20Z\n#9 unreadable\n"
    )
    assert hubs.written == []
    assert hubs.asked == [(checkout.root, SLUG, False)]  # a read, never a write


def test_s102_13_list_json_prints_the_same_as_a_list(checkout: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    hubs = Hubs()
    listed(hubs)
    assert run(checkout, hubs, "--list", "--json") == 0
    assert json.loads(capsys.readouterr().out) == [
        {"number": 31, "holder": str(MINE), "until": "2026-12-01T10:50Z", "unreadable": False},
        {"number": 7, "holder": "gate 5f1c0d2e", "until": "2026-12-01T11:20Z", "unreadable": False},
        {"number": 9, "holder": None, "until": None, "unreadable": True},
    ]


@pytest.mark.parametrize("number", ["0", "-3", "12a", "#12", "1.5", "١٢"])
def test_s102_14_a_malformed_number_exits_2_before_any_read(checkout: Repo, number: str) -> None:
    hubs = Hubs()
    with pytest.raises(SystemExit) as exit_:
        run(checkout, hubs, number)
    assert exit_.value.code == 2
    assert hubs.asked == []


@pytest.mark.parametrize("minutes", ["14", "1441", "0", "60.5", "x"])
def test_s102_14_minutes_outside_15_to_1440_exit_2_before_any_read(checkout: Repo, minutes: str) -> None:
    hubs = Hubs()
    with pytest.raises(SystemExit) as exit_:
        run(checkout, hubs, "12", "--minutes", minutes)
    assert exit_.value.code == 2
    assert hubs.asked == []


@pytest.mark.parametrize(
    ("args", "env", "said"),
    [
        (("12", "--release"), {}, "claim --release needs the holder"),
        (("12", "--holder", " gate 1"), {}, "a claim's holder is one line"),
        (("12",), {"SHIPMILL_CLAIM_HOLDER": ""}, "a claim's holder is one line"),
        ((), {}, "claim needs the issue or pull request number"),
        (("--list", "12"), {}, "claim --list takes no a number"),
        (("12", "--json"), {}, "claim takes --json with --list or --build alone"),
        (("12", "--release", "--holder", "x", "--minutes", "30"), {}, "claim --release takes no --minutes"),
    ],
)
def test_s102_14_release_without_a_holder_and_other_misuse_exit_2_before_any_read(
    checkout: Repo, args: tuple[str, ...], env: dict[str, str], said: str
) -> None:
    hubs = Hubs()
    with pytest.raises(ReleaseError, match=re.escape(said)):
        run(checkout, hubs, *args, env=env)
    assert hubs.asked == []


def test_s102_15_claim_minutes_defaults_to_60_and_the_command_uses_the_configs(
    checkout: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    assert AgentsConfig.parse(Table({"prompt": "/t"}, "[agents]")).claim_minutes == 60
    checkout.write(
        str(CONFIG_PATH), checkout.read(str(CONFIG_PATH)) + '\n[agents]\nprompt = "/t"\nclaim_minutes = 90\n'
    )
    assert gh_identity_of(checkout.root).claim_minutes == 90
    hubs = Hubs()
    assert run(checkout, hubs, "12", "--holder", str(MINE)) == 0
    assert capsys.readouterr().out == f"claimed #12 until 2026-12-01T12:00Z as {MINE}\n"


@pytest.mark.parametrize(
    ("value", "said"),
    [
        ("14", "claim_minutes must be in 15..1440, got 14"),
        ("1441", "claim_minutes must be in 15..1440, got 1441"),
        ('"60"', "claim_minutes must be an integer, got '60'"),
        ("60.0", "claim_minutes must be an integer, got 60.0"),
        ("true", "claim_minutes must be an integer, got True"),
    ],
)
def test_s102_15_the_config_refuses_claim_minutes_that_isnt_an_integer_from_15_to_1440(
    tmp_path: Path, value: str, said: str
) -> None:
    (tmp_path / CONFIG_PATH).parent.mkdir(parents=True)
    (tmp_path / CONFIG_PATH).write_text(f'[agents]\nprompt = "/t"\nclaim_minutes = {value}\n', encoding="utf-8")
    with pytest.raises(ReleaseError, match=re.escape(said)):
        AgentsConfig.load(tmp_path)


def gh_hub() -> AppReach:
    """Never reached: each case below refuses before any token or gh call"""

    class Unreached:
        def __getattr__(self, name: str) -> object:
            raise AssertionError(f"{name} was reached")

    unreached = Unreached()
    return AppReach(unreached, unreached, unreached)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("agents", "said"),
    [
        ("", "refusing a write to acme/web as the host's gh login: .github/shipmill.toml sets no [agents] app_id"),
        ('identity = "none"', 'sets [agents] identity = "none"'),
        ("app_id = 4242", "4242"),  # the App's key, missing: no fallback to the host's login (D-14)
    ],
)
def test_s102_11_writes_go_as_shipmill_gh_writes_them(checkout: Repo, tmp_path: Path, agents: str, said: str) -> None:
    """D-14, D-54: as the App where app_id is set, else only as [agents] identity allows"""
    checkout.write(str(CONFIG_PATH), checkout.read(str(CONFIG_PATH)) + f'\n[agents]\nprompt = "/t"\n{agents}\n')
    home = tmp_path / "home"
    home.mkdir()
    with pytest.raises(ReleaseError, match=re.escape(said)):
        _claims_gh(checkout.root, SLUG, True, environ={"PATH": ""}, home=home, hub=gh_hub())


# -- `shipmill gate`'s claims seam (spec 102, #1703): what _gate hands gate() as claims=


def gate_path(environ: dict[str, str], home: Path) -> _GhPath:
    def unused(*args: object) -> object:
        raise AssertionError("unused")

    readers = _GhReaders(unused, unused, unused, unused, unused, home, unused, unused)  # type: ignore[arg-type]
    return _GhPath(gh_hub(), environ, home, readers)


def with_agents(checkout: Repo, agents: str) -> None:
    checkout.write(str(CONFIG_PATH), checkout.read(str(CONFIG_PATH)) + f'\n[agents]\nprompt = "/t"\n{agents}\n')


def fake_gh(tmp_path: Path) -> str:
    """A PATH whose gh GhCli finds; never run here"""
    folder = tmp_path / "bin"
    folder.mkdir()
    gh = folder / "gh"
    gh.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    gh.chmod(0o755)
    return str(folder)


def no_reads() -> dict[str, str]:
    raise AssertionError("a repo with no writer of claims reads none")


# What the claim calls GitHub answers, as logging_gh's gh prints them: #12's ref, at A, is a
# lapsed claim; a take-over's updateRefs is refused, and the read-back finds another writer's C
_A, _B, _C = "a" * 40, "b" * 40, "c" * 40
_LAPSED = "shipmill claim #12\\nholder: gate 1\\nuntil: 2026-12-01T10:00Z"
_LOGGING_GH = f"""#!/bin/sh
who="${{GH_TOKEN:-host}}${{GH_REPO:+ on $GH_REPO}}"
case "$*" in
  *git/matching-refs*) echo "$who matching-refs" >> "$LOG"
    printf '%s\\n' '{{"ref":"refs/shipmill/claims/12","object":{{"sha":"{_A}"}}}}' ;;
  *git/commits*) echo "$who commit" >> "$LOG"; printf '%s\\n' '{{"sha":"{_B}"}}' ;;
  *git/refs*) echo "$who create" >> "$LOG" ;;
  *git/ref/*) echo "$who read-back" >> "$LOG"; printf '%s\\n' '{{"object":{{"sha":"{_C}"}}}}' ;;
  *--input*) echo "$who update" >> "$LOG"; echo 'GraphQL: Something went wrong' >&2; exit 1 ;;
  *"object(oid"*) echo "$who messages" >> "$LOG"
    printf '%s\\n' '{{"data":{{"repository":{{"c0":{{"message":"{_LAPSED}"}}}}}}}}' ;;
  *) echo "$who repository-id" >> "$LOG"; printf '%s\\n' '{{"data":{{"repository":{{"id":"R_1"}}}}}}' ;;
esac
"""


def logging_gh(tmp_path: Path) -> tuple[str, Path]:
    """A PATH whose gh answers the claim calls (_LOGGING_GH) and logs each one with whose token
    it went as, the read token's value or `host` without one, and `on <GH_REPO>` where set; and
    the log"""
    folder = tmp_path / "logging-bin"
    folder.mkdir()
    log = tmp_path / "gh.log"
    gh = folder / "gh"
    gh.write_text(_LOGGING_GH.replace('"$LOG"', f'"{log}"'), encoding="utf-8")
    gh.chmod(0o755)
    return str(folder), log


def logged(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


@pytest.mark.parametrize("agents", ["", 'identity = "none"'])
def test_s102_8_a_gate_on_a_repo_with_no_writer_of_claims_gets_no_hub(
    checkout: Repo, tmp_path: Path, agents: str
) -> None:
    """D-54: no App and no host identity, so the gate's tick reads and writes no claim rather
    than failing every tick on a refused write"""
    with_agents(checkout, agents)
    made = _gate_claims(checkout.root, SLUG, gate_path({"PATH": ""}, tmp_path), False, no_reads)
    assert made() is None


def test_2201_a_real_tick_reads_its_claims_as_its_reads_and_writes_them_as_shipmill_claim(
    checkout: Repo, tmp_path: Path
) -> None:
    """#2201, S-102-8, spec 093: the walk's claims read goes as the tick's reads; a take-over's
    writes, and the read-back of its refused updateRefs, go as `shipmill claim` writes them, here
    the host's login (D-14), with GH_REPO the gate's repo"""
    with_agents(checkout, 'identity = "host"')
    folder, log = logging_gh(tmp_path)
    reads = {"GH_TOKEN": "read-token", "PATH": folder}
    state = str(tmp_path / "host-state")  # spec 155: the host's writes record in the test's own host state
    made = _gate_claims(
        checkout.root, SLUG, gate_path({"PATH": folder, "XDG_STATE_HOME": state}, tmp_path), False, lambda: reads
    )
    hub = made()
    assert hub is not None
    (read,) = read_claims(hub)
    assert read.claim is not None and not read.live(NOW)
    wanted = Claim(ClaimNumber(12), GATE, Until.at(NOW + dt.timedelta(minutes=60)))
    assert take_over(hub, read, wanted, NOW) is Written.TAKEN  # the read-back found another writer's tip
    assert logged(log) == [
        "read-token matching-refs",
        "read-token messages",
        f"host on {SLUG} commit",
        f"host on {SLUG} repository-id",
        f"host on {SLUG} update",
        f"host on {SLUG} read-back",
    ]


def test_2201_a_tick_that_writes_no_claim_mints_no_write_token(checkout: Repo, tmp_path: Path) -> None:
    """#2201: the claims read needs no write token, so a missing --app-key key fails only the
    tick's first claim write, naming the key (as _gate_writes sets it), before any call"""
    with_agents(checkout, "app_id = 4242")
    folder, log = logging_gh(tmp_path)
    key = tmp_path / "gate.pem"
    path = _gate_writes(gate_path({"PATH": folder}, tmp_path), key)
    made = _gate_claims(checkout.root, SLUG, path, False, lambda: {"GH_TOKEN": "read-token", "PATH": folder})
    hub = made()
    assert hub is not None
    assert [r.number.value for r in read_claims(hub)] == [12]
    assert logged(log) == ["read-token matching-refs", "read-token messages"]
    with pytest.raises(ReleaseError, match=re.escape(f"no App private key at {key}")):
        take(hub, Claim(ClaimNumber(13), GATE, Until.at(NOW + dt.timedelta(minutes=60))))
    assert logged(log) == ["read-token matching-refs", "read-token messages"]


def test_s102_8_a_dry_run_gate_reads_the_claims_as_its_tick_reads_minting_no_write_token(
    checkout: Repo, tmp_path: Path
) -> None:
    with_agents(checkout, "app_id = 4242")  # its key missing: a real tick would fail, a dry run never asks
    token = {"GH_TOKEN": "read-token", "PATH": fake_gh(tmp_path)}
    made = _gate_claims(checkout.root, SLUG, gate_path({"PATH": ""}, tmp_path), True, lambda: token)
    hub = made()
    assert isinstance(hub, GhCli) and hub.env == token
