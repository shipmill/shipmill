"""Spec 173, slice 22: what the App a tick writes as answers by itself, with no tick around it: the check before the
state read, the bot account's id, the env and the helpers a session gets, and the preflight's read of the repo.
`holds` names the old whole-tick cases each test holds"""

import base64
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.app import (
    CREDENTIAL_HELPER,
    PERMISSIONS,
    UNAVAILABLE_FIX,
    Answer,
    BotIds,
    Identity,
    Openssl,
    app_check,
    install_fix,
    prepare_session,
)
from shipmill.domain.gate.session_launch import background_command
from shipmill.errors import ReleaseError
from shipmill.github_auth import GitHubAuth, github_auth

from .old_cases import holds
from .test_app import APP_ID, BOT, BOT_ID, BOT_PATH, REPO, FakeApi, FakeSigner, key_file
from .test_optional_permissions import PAGE, WITH_DEPLOYMENTS, Granting
from .test_product_token import LISTED, ProductApi

NOW = dt.datetime(2026, 10, 4, 12, 0, tzinfo=dt.UTC)
CACHED_ID = 4242  # unlike BOT_ID, so an answer shows which one it used
FORBIDDEN = Answer(403, '{"message": "Resource not accessible by integration"}')


def verdict(error: ReleaseError) -> GitHubAuth:
    """What the tick reports of a failed check"""
    return GitHubAuth.app_failed(error, APP_ID, REPO)


# -- the check before the state read


def issued(token: str) -> dict[str, int]:
    part = token.split(".")[1]
    claims: dict[str, int] = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    return claims


@holds("test_app::test_s004_4_694")
def test_a_check_signs_with_the_time_it_is_called_at(tmp_path: Path) -> None:
    """#694: a check made once, asked 10 minutes into its tick, isn't refused as expired"""
    clock, api = [NOW], FakeApi()
    check = app_check(REPO, key_file(tmp_path), tmp_path, FakeSigner(), api, clock=lambda: clock[0])
    clock[0] = NOW + dt.timedelta(minutes=10)
    check(APP_ID)
    called = int(clock[0].timestamp())
    tokens = {token for _, token in api.calls if token is not None}
    assert [issued(t) for t in tokens] == [{"iat": called - 60, "exp": called + 9 * 60, "iss": APP_ID}]


@holds("test_app::test_s004_4_a_missing")
def test_a_missing_openssl_is_named_with_the_app_and_the_repo(tmp_path: Path) -> None:
    missing = str(tmp_path / "bin" / "openssl")
    api = FakeApi()
    with pytest.raises(ReleaseError, match=f"{missing} not found") as failed:
        app_check(REPO, key_file(tmp_path), tmp_path, Openssl(missing), api)(APP_ID)
    found = verdict(failed.value)
    assert found.problem is not None and found.problem.startswith(f"the App {APP_ID} can't reach {REPO}: {missing} not")
    assert api.calls == []


@holds("test_gate_github_auth::test_s048_4_a_missing_key")
def test_a_missing_key_names_its_path_and_the_two_ways_to_get_one(tmp_path: Path) -> None:
    key = tmp_path / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    with pytest.raises(ReleaseError) as failed:
        app_check(REPO, None, tmp_path, FakeSigner(), FakeApi())(APP_ID)
    found = verdict(failed.value)
    assert found.problem == f"no App private key at {key}"
    assert found.fix is not None and found.fix.startswith(f"download the App's private key to {key}, or create")
    assert found.fix.endswith(" app-create`")


def others(error: str) -> tuple[str, str]:
    return f"the App {APP_ID} can't reach {REPO}: {error}", install_fix(REPO)


@holds("test_gate_app::test_s004_6_a_bad", "test_gate_github_auth::test_s048_4_a_403")
@pytest.mark.parametrize(
    ("answer", "problem", "fix"),
    [
        (Answer(404, '{"message": "Not Found"}'), *others(f"GitHub has no bot account {BOT} for app_id {APP_ID}")),
        (Answer(200, json.dumps({"login": BOT, "id": "1"})), *others(f"GET {BOT_PATH} gave no user id")),
        (
            Answer(200, json.dumps({"login": "someone", "id": 5})),
            *others(f"GET {BOT_PATH} answered for 'someone', not {BOT}"),
        ),
        (FORBIDDEN, *others(f"GET {BOT_PATH} for app_id {APP_ID} answered 403: {FORBIDDEN.body}")),
        (Answer(500, "oops"), f"GitHub is unavailable (GET {BOT_PATH} answered 500)", UNAVAILABLE_FIX),
    ],
    ids=["404", "no id", "another login", "403", "500"],
)
def test_a_bot_account_not_read_fails_the_check(tmp_path: Path, answer: Answer, problem: str, fix: str) -> None:
    with pytest.raises(ReleaseError) as failed:
        app_check(REPO, key_file(tmp_path), tmp_path, FakeSigner(), FakeApi(bot=answer))(APP_ID)
    found = verdict(failed.value)
    assert (found.problem, found.fix) == (problem, fix)


@holds("test_product_token::test_s038_7")
@pytest.mark.parametrize("lacking", [False, True])
def test_a_home_repos_check_fails_on_a_listed_repo_the_app_misses(tmp_path: Path, lacking: bool) -> None:
    api = ProductApi()
    if lacking:
        api.granted["romamo/web"] = {"contents": "read", "issues": "read", "pull_requests": "read", "metadata": "read"}
    else:
        del api.installs["romamo/web"]
    with pytest.raises(ReleaseError) as failed:
        app_check(REPO, key_file(tmp_path), tmp_path, FakeSigner(), api, lambda: LISTED)(APP_ID)
    assert verdict(failed.value).problem == (
        "app demo-agent on romamo/web lacks these permissions: Issues: write"
        if lacking
        else "app demo-agent is not installed on romamo/web"
    )
    assert api.posts == [] and BOT_PATH not in api.calls


# -- #1034: the bot account's id, kept by App id


def bots(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "state" / "bots.json"
    path.parent.mkdir()
    path.write_text(content, encoding="utf-8")
    return path


@holds("test_gate_app::test_1034_a_tick_with")
def test_a_kept_id_is_used_with_no_read_of_the_account(tmp_path: Path) -> None:
    path = bots(tmp_path, json.dumps({str(APP_ID): {"slug": "demo-agent", "bot_id": CACHED_ID}}))
    api = FakeApi()
    found = app_check(REPO, key_file(tmp_path), tmp_path, FakeSigner(), api, bots=BotIds(path, True))(APP_ID)
    assert found.email == f"{CACHED_ID}+{BOT}@users.noreply.github.com"
    assert [call for call, _ in api.calls] == ["/app", f"/repos/{REPO}/installation"]


@holds("test_gate_app::test_1034_a_dry_run")
def test_ids_that_may_not_be_written_are_read_and_not_kept(tmp_path: Path) -> None:
    """A dry run's"""
    path, api = tmp_path / "bots.json", FakeApi()
    assert BotIds(path, False).bot_id("demo-agent", APP_ID, api) == BOT_ID
    assert api.calls == [(BOT_PATH, None)] and not path.exists()


@holds("test_gate_app::test_1034_a_malformed")
@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("{not json", "not JSON"),
        ("[]", "not a JSON object"),
        (json.dumps({str(APP_ID): "demo-agent"}), f"entry {APP_ID} is not an object"),
        (json.dumps({str(APP_ID): {"bot_id": 1}}), f"entry {APP_ID}'s slug is not a non-empty string"),
        (json.dumps({str(APP_ID): {"slug": "", "bot_id": 1}}), f"entry {APP_ID}'s slug is not a non-empty string"),
        (
            json.dumps({str(APP_ID): {"slug": "demo-agent", "bot_id": "1"}}),
            f"entry {APP_ID}'s bot_id is not a positive integer",
        ),
        (
            json.dumps({str(APP_ID): {"slug": "demo-agent", "bot_id": 0}}),
            f"entry {APP_ID}'s bot_id is not a positive integer",
        ),
        (
            json.dumps({str(APP_ID): {"slug": "demo-agent", "bot_id": True}}),
            f"entry {APP_ID}'s bot_id is not a positive integer",
        ),
        (json.dumps({"demo": {"slug": "demo-agent", "bot_id": 1}}), "key 'demo' is not an App id"),
    ],
)
def test_malformed_ids_fail_the_check_and_are_neither_trusted_nor_replaced(
    tmp_path: Path, content: str, reason: str
) -> None:
    path, api = bots(tmp_path, content), FakeApi()
    with pytest.raises(ReleaseError) as failed:
        app_check(REPO, key_file(tmp_path), tmp_path, FakeSigner(), api, bots=BotIds(path, True))(APP_ID)
    assert str(failed.value) == (
        f"the bot id cache {path} is malformed ({reason}); delete it, and the next App check reads the id again"
    )
    assert BOT_PATH not in [call for call, _ in api.calls] and path.read_text(encoding="utf-8") == content


# -- what a session that writes as the App starts with


def tools(tmp_path: Path) -> str:
    """A PATH whose only gh is a stand-in"""
    gh = tmp_path / "tools" / "gh"
    gh.parent.mkdir()
    gh.write_text("#!/bin/sh\n", encoding="utf-8")
    gh.chmod(0o755)
    return os.pathsep.join([str(gh.parent), "/usr/bin", "/bin"])


def prepared(tmp_path: Path, path: str) -> dict[str, str]:
    identity = Identity(APP_ID, "demo-agent", BOT_ID, key_file(tmp_path))
    return prepare_session(identity, tmp_path / "helpers", Path(sys.executable), tmp_path, REPO, path)


@holds("test_gate_app::test_s004_6_a_launch", "test_gate_app::test_s004_6_claude")
def test_a_sessions_env_names_the_bot_and_the_helpers_and_holds_no_token(tmp_path: Path) -> None:
    path = tools(tmp_path)
    env = prepared(tmp_path, path)
    folder = (tmp_path / "helpers").resolve()
    email = f"{BOT_ID}+{BOT}@users.noreply.github.com"
    assert env == {
        "PATH": os.pathsep.join([str(folder), path]),
        "GIT_AUTHOR_NAME": BOT,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": BOT,
        "GIT_COMMITTER_EMAIL": email,
        "GIT_CONFIG_COUNT": "4",
        "GIT_CONFIG_KEY_0": "credential.https://github.com.helper",
        "GIT_CONFIG_VALUE_0": "",
        "GIT_CONFIG_KEY_1": "credential.https://github.com.helper",
        "GIT_CONFIG_VALUE_1": str(folder / CREDENTIAL_HELPER),
        "GIT_CONFIG_KEY_2": "url.https://github.com/.insteadOf",
        "GIT_CONFIG_VALUE_2": "git@github.com:",
        "GIT_CONFIG_KEY_3": "url.https://github.com/.insteadOf",
        "GIT_CONFIG_VALUE_3": "ssh://git@github.com/",
        "SHIPMILL_APP_KEY": str((tmp_path / "app.pem").resolve()),  # spec 033
    }
    assert sorted(p.name for p in folder.iterdir()) == ["gh", CREDENTIAL_HELPER]


@holds("test_gate_app::test_s004_6_claude")
def test_an_interactive_session_gets_its_settings_after_its_name_and_before_the_given_flags() -> None:
    found = background_command("a name", '{"env": {}}', ["--permission-mode=auto"], "the prompt")
    assert found == [
        *("claude", "--bg", "-n", "a name"),
        *("--settings", '{"env": {}}', "--permission-mode=auto", "the prompt"),
    ]


@holds("test_gate_app::test_s004_6_git")
def test_git_reads_the_bot_and_the_helper_from_a_sessions_env(tmp_path: Path) -> None:
    host = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env = {**host, **prepared(tmp_path, tools(tmp_path))}

    def git(*args: str) -> list[str]:
        done = subprocess.run(["git", *args], cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
        return done.stdout.splitlines()

    # GIT_CONFIG_* is read after the host's files: its empty value resets the helpers they set
    helper = str((tmp_path / "helpers").resolve() / CREDENTIAL_HELPER)
    assert git("config", "--get-all", "credential.https://github.com.helper")[-2:] == ["", helper]
    rewrites = git("config", "--get-all", "url.https://github.com/.insteadof")
    assert rewrites[-2:] == ["git@github.com:", "ssh://git@github.com/"]
    for who in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        assert git("var", who)[0].startswith(f"{BOT} <{BOT_ID}+{BOT}@users.noreply.github.com>")


@holds("test_gate_app::test_s004_6_helpers")
def test_with_no_gh_to_wrap_there_is_no_env_and_no_helper(tmp_path: Path) -> None:
    """D-14: a failure to set up the App's identity, never a session as the host's login"""
    with pytest.raises(ReleaseError, match="gh not found on PATH"):
        prepared(tmp_path, str(tmp_path / "empty"))
    helpers = tmp_path / "helpers"
    assert not helpers.exists() or list(helpers.iterdir()) == []


# -- the preflight's read of the repo (D-77)


def unasked(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    raise AssertionError("with an App the host's login is never asked")


@holds("test_optional_permissions::")
@pytest.mark.parametrize("granted", [False, True])
def test_a_missing_optional_permission_is_a_notice_of_a_preflight_that_passes(tmp_path: Path, granted: bool) -> None:
    """S-060-9: whether a config needs it or not; the folder here holds none"""
    api = Granting(granted=dict(WITH_DEPLOYMENTS)) if granted else Granting()
    identity = Identity(APP_ID, "demo-agent", BOT_ID, key_file(tmp_path))
    found = github_auth(REPO, tmp_path, FakeSigner(), api, run=unasked, clock=lambda: NOW)(identity)
    assert found.ok
    asked = {p.key: str(p.access) for p in PERMISSIONS}
    if granted:
        assert found.notices == ()
        asked["deployments"] = "read"
    else:
        [notice] = found.notices
        assert "lacks the optional permission Deployments: read" in notice and PAGE in notice
    assert api.posts == [{"repositories": ["demo"], "permissions": asked}]
