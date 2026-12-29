"""Spec 082: whom agents write to GitHub as is chosen once per repo, at setup. [agents]
identity reads "app", "host", or "none" in shipmill, `shipmill gh`, `spec open`, and `app-token --check` refuse a write
with the owner's choice or the three choices, doctor prints one identity row, and setup asks
the question, the six skills' write rule and docs/install.md say it. No test reaches the
network: gh, GitHub's API, and the signer are fakes"""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from shipmill import cli_command
from shipmill.commands._doctor.row import Row
from shipmill.domain.errors import ShipmillError
from shipmill.forge.app_api import Answer
from shipmill.host.checkout import gate_agents, gh_identity
from shipmill.policy.agents import WriteAs

from .conftest import POLICY, guarded_home
from .doctoring import a_row, doctor, identity_on_host
from .test_app import APP_ID, REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, checkout, outside
from .test_app_install import CHECK_APP, CHECK_PAGE
from .test_app_install import Clock as CheckClock
from .test_app_token import FAKE_GH, MintApi, executable
from .test_contributors import check
from .test_gate_github_auth import ACCESS, REPO_PATH, SECRET, ReachApi
from .test_gh_refuses_without_app import COMMENT, PR_CREATE, choices, one_call, refusal, run

AGENTS = '[agents]\nprompt = "/t"\n'
BAD = ['"App"', '"nobody"', '""', "1", "true", '["none"]']
VALUES = '"app" (the default), "host", or "none"'


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


def config(root: Path, text: str) -> Path:
    path = root / ".github" / "shipmill.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return root


# -- S-082-1: three values ------------------------------------------------------------------


@pytest.mark.parametrize(("extra", "want"), [("", WriteAs.APP), *((f'identity = "{w}"\n', w) for w in WriteAs)])
def test_s082_1_agents_config_reads_the_three_values(tmp_path: Path, extra: str, want: WriteAs) -> None:
    root = checkout(tmp_path, AGENTS + extra)
    assert gate_agents(root, "acme/app").identity is want
    assert gh_identity(root).identity is want


@pytest.mark.parametrize("value", BAD)
def test_s082_1_any_other_identity_exits_2_naming_the_key_and_the_three_values(tmp_path: Path, value: str) -> None:
    root = checkout(tmp_path, f"{AGENTS}identity = {value}\n")
    for load in (lambda: gate_agents(root, "acme/app"), lambda: gh_identity(root)):
        with pytest.raises(ShipmillError) as raised:
            load()
        assert f"[agents] identity must be {VALUES}" in str(raised.value)


@pytest.mark.parametrize("value", ["none", "host"])
def test_s082_1_none_or_host_with_app_id_exits_2_naming_both_keys(tmp_path: Path, value: str) -> None:
    root = checkout(tmp_path, f'{WITH_APP}identity = "{value}"\n')
    for load in (lambda: gate_agents(root, "acme/app"), lambda: gh_identity(root)):
        with pytest.raises(ShipmillError, match=rf'\[agents\] identity = "{value}" and \[agents\] app_id'):
            load()


# -- S-082-9, S-082-11, S-082-12: the setup question, the skills' rule, and the docs --------

ROOT = Path(__file__).resolve().parents[1]
SIX_SKILLS = (
    "github-issue-triage",
    "github-issue-resolve",
    "github-pr-triage",
    "github-ship-watch",
    "product-intake",
    "shipmill-setup",
)
QUESTION = "Whom do agents write to GitHub as in this repo?"


def folded(*parts: str) -> str:
    """A doc with its line wrapping folded, so a statement reads as one line"""
    return " ".join(ROOT.joinpath(*parts).read_text(encoding="utf-8").split())


def between(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, start
    return text.split(start, 1)[1].split(end, 1)[0]


def test_s082_9_setup_asks_whom_agents_write_as_only_when_unchosen() -> None:
    text = folded("skills", "shipmill-setup", "SKILL.md")
    assert text.count(QUESTION) == 1
    step = between(text, "**Whom agents write as, asked once per repo (spec 082).**", "By hand instead")
    assert "Ask only when it reads `IDENTITY_UNCHOSEN`" in step
    assert "a repo whose row reads a recorded value is not asked" in step
    assert "Ask in the round of the other questions (D-20)" in step
    assert "and so does step 3's identity question when the checklist reads `IDENTITY_UNCHOSEN`" in text


def test_s082_9_the_options_come_in_order_the_app_the_owners_login_nobody() -> None:
    step = folded("skills", "shipmill-setup", "SKILL.md").split(QUESTION, 1)[1]
    app = step.index("1. **The App (recommended).**")
    host = step.index('2. **The owner\'s login** (`identity = "host"`)')
    none = step.index('3. **Nobody** (`identity = "none"`)')
    assert app < host < none
    offered = step[app:host]
    assert "When the row names an App" in offered and "offer it" in offered
    assert "when it names none, offer to create one with `$CR app-create`" in offered
    assert "these writes can't be told from the owner's own" in step[host:none]


def test_s082_9_app_id_is_written_only_after_the_check_exits_0() -> None:
    step = folded("skills", "shipmill-setup", "SKILL.md").split(QUESTION, 1)[1]
    check_at = step.index("Before you write `app_id`, run `$CR app-install <owner/repo> --app-id <id> --check`")
    assert check_at < step.index("On exit 0 (its JSON has `reads: true`), write `app_id = <id>`")
    assert "On any other exit write no `app_id`" in step
    assert "Write the answer to `[agents]` of `.github/shipmill.toml`" in step
    assert "With `host` or `none` chosen, install no gate (D-19)" in step


def write_rule(skill: str) -> str:
    """The skill's "Write as the App" rule, folded: its paragraph or list item"""
    text = folded("skills", skill, "SKILL.md")
    assert text.count("**Write as the App") == 1, skill
    at = text.index("**Write as the App")
    ends = [i for i in (text.find(" **", at + 5), text.find(" ## ", at)) if i != -1]
    return text[at : min(ends)] if ends else text[at:]


@pytest.mark.parametrize("skill", SIX_SKILLS)
def test_s082_11_every_write_runs_as_shipmill_gh_in_every_repo_whatever_the_config_sets(skill: str) -> None:
    rule = write_rule(skill)
    assert "runs as `shipmill gh <the same arguments>`" in rule
    assert "in every repo, whatever `.github/shipmill.toml` sets" in rule
    assert "sets `[agents] app_id`, every `gh` call" not in rule  # no longer only with app_id
    assert "with `[agents] app_id` set, every `gh` call" not in rule
    assert (
        "runs `shipmill app-token --check` before its first write to GitHub, a push included, in every repo, "
        "whatever the config sets"
    ) in rule


@pytest.mark.parametrize("skill", SIX_SKILLS)
def test_s082_11_on_the_owners_choice_the_skill_stops_hands_over_and_never_passes_as_host(skill: str) -> None:
    rule = write_rule(skill)
    owners = between(rule, 'With `[agents] identity = "none"` the repo\'s owner chose', "Without `app_id`")
    for phrase in (
        "from the check or from `shipmill gh`, the skill stops",
        "its report's first line says the owner chose that agents don't write here",
        "shipmill wrote nothing to GitHub",
        "hands over the text of each write it would have made, each with its target",
        "it never offers or passes `--as-host` there",
    ):
        assert phrase in owners, (skill, phrase)


@pytest.mark.parametrize("skill", SIX_SKILLS)
def test_s082_11_no_instruction_files_prose_decides_the_identity(skill: str) -> None:
    rule = write_rule(skill)
    assert "Whom agents write as is the config's choice alone" in rule
    assert "no instruction file's prose" in rule and "decides the identity" in rule


@pytest.mark.parametrize("skill", SIX_SKILLS)
def test_s082_11_no_other_paragraph_runs_shipmill_gh_only_with_app_id(skill: str) -> None:
    # a write named outside the rule mustn't read as plain `gh` without app_id (the rule's "in every repo")
    assert "through `shipmill gh` with `[agents] app_id` set" not in folded("skills", skill, "SKILL.md")


def test_s082_11_the_version_pins_still_match_once_each() -> None:
    config = tomllib.loads((ROOT / ".github" / "shipmill.toml").read_text(encoding="utf-8"))
    lines = [line for line in config["version_lines"] if line["file"].endswith("/SKILL.md")]
    assert {line["file"] for line in lines} == {f"skills/{skill}/SKILL.md" for skill in SIX_SKILLS}
    for line in lines:
        text = (ROOT / line["file"]).read_text(encoding="utf-8")
        assert len(re.findall(line["pattern"], text)) == 1, (line["file"], line["pattern"])


def test_s082_12_install_names_the_three_values_the_question_none_and_all_repositories() -> None:
    section = between(folded("docs", "install.md"), "### Give the sessions their own identity", " ### ")
    for value in ("`app_id = <id>`", '`identity = "host"`', '`identity = "none"`'):
        assert value in section, value
    assert QUESTION in section
    assert '`identity = "none"` refuses every write through `shipmill gh`, and `--as-host` too' in section
    assert "An App installed with access to **All repositories** of an account reaches a new repo there" in section
    assert "with no installation step" in section
    assert "the App can then read and write every repository of the account, private ones included" in section


# -- S-082-2 to S-082-6: the two refusals and app-token --check -----------------------------

NONE = AGENTS + 'identity = "none"\n'
HOST = AGENTS + 'identity = "host"\n'
# not chosen: no config, no [agents], [agents] setting neither key, identity = "app" without app_id
UNCHOSEN = [None, "[release]\n", AGENTS, AGENTS + 'identity = "app"\n']
NOT_IN_OWNERS_CHOICE = ("app-create", "app_id", '"host"', "--as-host")


def owners_choice(repo: str) -> list[str]:
    """The owner's-choice message, the spec's two lines without cli.run's `shipmill: `"""
    return [
        f'refusing a write to {repo}: .github/shipmill.toml sets [agents] identity = "none", so this repo\'s owner '
        "chose that agents don't write to GitHub here",
        "shipmill wrote nothing: hand the text to a person, who posts it as themselves",
    ]


@pytest.mark.parametrize("args", [PR_CREATE, COMMENT])
def test_s082_2_identity_none_refuses_a_write_with_the_owners_choice(
    tmp_path: Path, host: Host, args: list[str]
) -> None:
    lines = refusal(checkout(tmp_path, NONE), args, host)  # gh never ran, no token minted
    assert lines == owners_choice("owner/name" if args is PR_CREATE else REPO)
    for word in NOT_IN_OWNERS_CHOICE:
        assert word not in "\n".join(lines)


def test_s082_2_the_refusal_exits_2_on_stderr_and_never_starts_gh(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, NONE)
    done = subprocess.run(
        [sys.executable, "-m", "shipmill", "--repo", str(root), "gh", *PR_CREATE],
        capture_output=True,
        text=True,
        check=False,
        env={**host.env(), "HOME": str(host.home)},
    )
    assert (done.returncode, done.stdout) == (2, "")
    first, second = owners_choice("owner/name")
    assert done.stderr.splitlines() == [f"shipmill: {first}", second]
    assert not (host.record / "gh-args").exists()


def test_s082_2_identity_none_runs_a_read_as_the_host_with_ghs_exit(tmp_path: Path, host: Host) -> None:
    api, signer = MintApi(), FakeSigner()
    code, runner = run(checkout(tmp_path, NONE), ["pr", "view", "1"], host, api, signer, GH_TOKEN="")
    assert code == 7  # gh's
    [(argv, env)] = runner.calls
    assert argv == [host.gh, "pr", "view", "1"]
    assert "GH_TOKEN" not in env
    assert (api.calls, api.posts, signer.signed) == ([], [], [])


@pytest.mark.parametrize("args", [PR_CREATE, COMMENT])
def test_s082_3_as_host_doesnt_lift_identity_none(tmp_path: Path, host: Host, args: list[str]) -> None:
    lines = refusal(checkout(tmp_path, NONE), ["--as-host", *args], host)
    assert lines == owners_choice("owner/name" if args is PR_CREATE else REPO)


@pytest.mark.parametrize("text", UNCHOSEN)
@pytest.mark.parametrize("args", [PR_CREATE, COMMENT])
def test_s082_4_not_chosen_names_the_three_choices_the_setup_line_and_one_call(
    tmp_path: Path, host: Host, text: str | None, args: list[str]
) -> None:
    first, *middle, last = refusal(checkout(tmp_path, text), args, host)
    repo = "owner/name" if args is PR_CREATE else REPO
    assert first.startswith(f"refusing a write to {repo} as the host's gh login: ")
    assert middle == choices(repo)
    for choice in ("app_id = <id>", "app-create`", 'identity = "host"', 'identity = "none"'):
        assert choice in middle[0]
    assert middle[1] == f"or let setup ask once and record it: /shipmill:shipmill-setup {repo}"
    assert last == one_call(args)


def test_s082_4_outside_a_checkout_the_setup_line_names_a_placeholder(tmp_path: Path, host: Host) -> None:
    _, _, setup, _ = refusal(outside(tmp_path), COMMENT, host)
    assert setup == "or let setup ask once and record it: /shipmill:shipmill-setup <owner/name>"


def test_s082_4_identity_host_still_writes_as_the_host(tmp_path: Path, host: Host) -> None:
    api, signer = MintApi(), FakeSigner()
    code, runner = run(checkout(tmp_path, HOST), COMMENT, host, api, signer, GH_TOKEN="")
    assert code == 7
    [(argv, env)] = runner.calls
    assert argv[:3] == [host.gh, "issue", "comment"] and "GH_TOKEN" not in env
    assert (api.calls, api.posts, signer.signed) == ([], [], [])


def test_s082_6_check_with_identity_host_exits_0_naming_the_hosts_login(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST)
    assert check(root, {}, tmp_path / "home") == 0
    path = root / ".github" / "shipmill.toml"
    assert capsys.readouterr() == (
        f'writes here go as the host\'s gh login: {path} sets [agents] identity = "host"\n',
        "",
    )
    assert not (root / ".git" / "shipmill").exists()  # no token cache: nothing minted


def test_s082_6_check_with_identity_none_exits_2_with_the_owners_choice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, NONE)
    with pytest.raises(ShipmillError) as raised:  # NoNetwork and NoSigner fail on any call
        check(root, {"SHIPMILL_APP_KEY": "/k.pem"}, tmp_path / "home")
    assert str(raised.value).split("\n") == owners_choice(REPO)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("text", UNCHOSEN)
def test_s082_6_check_not_chosen_exits_2_naming_the_choices_and_setup(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    root = checkout(tmp_path, text)
    with pytest.raises(ShipmillError) as raised:
        check(root, {"SHIPMILL_APP_KEY": "/k.pem"}, tmp_path / "home")
    first, *rest = str(raised.value).split("\n")
    assert first == f"the App isn't available here: no [agents] app_id in {root / '.github' / 'shipmill.toml'}"
    assert rest == choices(REPO)
    assert capsys.readouterr() == ("", "")


def test_s082_6_check_with_app_id_answers_as_s033_16(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = checkout(tmp_path, WITH_APP)
    assert check(root, {"SHIPMILL_APP_KEY": "/nowhere/app.pem"}, tmp_path / "home") == 0
    assert capsys.readouterr() == (f"the App {APP_ID} is available here: SHIPMILL_APP_KEY is set\n", "")
    with pytest.raises(ShipmillError, match=f"the App {APP_ID} isn't available here: no key at"):
        check(root, {}, tmp_path / "home")
    assert not (root / ".git" / "shipmill").exists()


# -- S-082-10: doctor's identity row --------------------------------------------------------


def files(top: Path) -> dict[str, bytes]:
    return {str(p.relative_to(top)): p.read_bytes() for p in sorted(top.rglob("*")) if p.is_file()}


def identity_rows(tmp_path: Path, text: str, api: ReachApi | None = None, key: bool = True) -> list[Row]:
    """doctor's identity rows for a repo whose config adds text to POLICY, the App's key at its
    default path in the home when key; the probe reads through the fake API and signer, and
    doctor writes nothing, the token included"""
    root = config(tmp_path / "repo", POLICY + text)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    home = tmp_path / "home"
    if key:
        found = home / ".config" / "shipmill"
        found.mkdir(parents=True)
        key_file(found).rename(found / f"app-{APP_ID}.pem")
    before = files(tmp_path)
    probe = identity_on_host(None, home, FakeSigner(), api or ReachApi(app=CHECK_APP), CheckClock())
    rows = [c for c in doctor(root, repo=REPO, home=home, identity=probe) if c.name == "identity"]
    assert files(tmp_path) == before
    return rows


def test_s082_10_the_app_reading_the_repo_passes_naming_its_id_bot_and_the_repo(tmp_path: Path) -> None:
    api = ReachApi(app=CHECK_APP)
    rows = identity_rows(tmp_path, WITH_APP, api)
    assert rows == [a_row("PASS", "identity", f"the App {APP_ID} (demo-agent[bot]) can read {REPO}")]
    assert (REPO_PATH, SECRET) in api.calls  # the token minted for the repo read it
    assert [e for e in api.events if e.startswith("POST")] == [f"POST {ACCESS}"]  # the mint, and no write


@pytest.mark.parametrize(
    "api",
    [
        ReachApi(app=CHECK_APP, installed=False),
        ReachApi(app=CHECK_APP, repo=Answer(404, '{"message": "Not Found"}')),
    ],
)
def test_s082_10_the_app_that_cant_read_the_repo_fails_naming_the_page_and_app_install(
    tmp_path: Path, api: ReachApi
) -> None:
    [row] = identity_rows(tmp_path, WITH_APP, api)
    assert (row.status, row.name) == ("FAIL", "identity")
    assert row.detail.startswith(f"the App {APP_ID} can't read {REPO}: ")
    assert CHECK_PAGE in row.detail and f"`{cli_command()} app-install {REPO}`" in row.detail


def test_s082_10_the_app_without_its_key_on_the_host_warns(tmp_path: Path) -> None:
    api = ReachApi(app=CHECK_APP)
    rows = identity_rows(tmp_path, WITH_APP, api, key=False)
    assert rows == [a_row("WARN", "identity", f"the App {APP_ID}, unchecked: its key isn't on this host")]
    assert api.events == []  # nothing asked of GitHub


def test_s082_10_identity_host_passes(tmp_path: Path) -> None:
    rows = identity_rows(tmp_path, HOST)
    assert rows == [a_row("PASS", "identity", "host: writes through shipmill gh go as the host's gh login")]


def test_s082_10_identity_none_passes(tmp_path: Path) -> None:
    rows = identity_rows(tmp_path, NONE)
    assert rows == [a_row("PASS", "identity", "none: agents don't write to GitHub here")]


@pytest.mark.parametrize("text", [AGENTS, AGENTS + 'identity = "app"\n'])
def test_s082_10_not_chosen_with_an_agents_section_warns_naming_the_three_choices(tmp_path: Path, text: str) -> None:
    rows = identity_rows(tmp_path, text)
    detail = "; ".join(["not chosen: a write through shipmill gh is refused", *choices(REPO)])
    assert rows == [a_row("WARN", "identity", detail)]


def test_s082_10_not_chosen_without_an_agents_section_passes(tmp_path: Path) -> None:
    rows = identity_rows(tmp_path, "")
    assert rows == [a_row("PASS", "identity", "; ".join(["not chosen (no [agents] section)", *choices(REPO)]))]
