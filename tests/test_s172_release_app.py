"""Spec 172: releases land as a GitHub App of their own, `[release] app_id`, and as the one in
`[agents] app_id` without it"""

import base64
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.config import CONFIG_PATH
from shipmill.doctor import CALLER, Check
from shipmill.domain.release.branch_rules import Classic
from shipmill.domain.release.caller import land_environment
from shipmill.domain.release.plan import Decision
from shipmill.errors import ReleaseError
from shipmill.forge.app_api import Answer
from shipmill.policy import Policy
from shipmill.policy.settings import judged, load

from .conftest import POLICY, Repo
from .moved_commands import Ran, ran
from .test_app import FakeSigner, key_file
from .test_app_token import MintApi
from .test_doctor_landing import APP, OPTED_IN, FakeRules, rule, ruleset
from .test_doctor_landing import landing as rows_of
from .test_land_as_app import ENV, _origin, _prepared, _stable_unmoved
from .test_move_major_tag_app import KEY_STEP, PEM, _bash, _outputs
from .test_protected_branch_docs import section
from .test_ruleset import CALLER as RULESET_CALLER
from .test_ruleset import CI

ROOT = Path(__file__).resolve().parents[1]
RELEASE = 77
AGENTS = f'\n[agents]\nprompt = "/t"\napp_id = {APP}\n'
RELEASE_TABLE = f"\n[release]\napp_id = {RELEASE}\n"
BOTH_KEYS = r"(?=.*\[release\] app_id)(?=.*\[agents\] app_id)"


# The setting


@pytest.mark.parametrize(
    ("tables", "lands_as"),
    [(RELEASE_TABLE, RELEASE), (AGENTS + RELEASE_TABLE, RELEASE), (AGENTS, APP), ("", None), ("\n[release]\n", None)],
)
def test_s172_1_the_landing_app_is_the_release_app_else_the_agents(tables: str, lands_as: int | None) -> None:
    assert load(POLICY + tables).land_app_id == lands_as


def test_s172_1_the_checkouts_reader_reads_it_too(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + RELEASE_TABLE)
    policy = Policy.load(repo.root / CONFIG_PATH)
    assert (policy.release_app_id, policy.land_app_id) == (RELEASE, RELEASE)
    assert policy.agents is not None and policy.agents.app_id == APP  # agents still write as theirs


@pytest.mark.parametrize("value", ["0", "-1", '"77"', "true", "77.0"])
def test_s172_2_a_bad_app_id_exits_2_naming_it_though_the_agents_app_is_set(value: str) -> None:
    with pytest.raises(ReleaseError, match=r"\[release\]: app_id must be"):
        load(POLICY + AGENTS + f"\n[release]\napp_id = {value}\n")


def test_s172_2_any_other_key_exits_2_naming_the_section_and_the_key() -> None:
    with pytest.raises(ReleaseError, match=r"\[release\]: unknown keys \['app'\]"):
        load(POLICY + AGENTS + "\n[release]\napp = 77\n")


# proves: S-172-2
def test_the_merge_gate_names_no_release_section_as_unknown() -> None:
    """D-234: the gate's tolerant read drops an unknown key and lists it; this one is known"""
    assert judged(POLICY + AGENTS + RELEASE_TABLE, "shipmill.toml").refused == ()


# shipmill land. What it pushes with the token is test_land_as_app.py's


@dataclass
class RefusingApi(MintApi):
    """GitHub refuses the JWT: the key isn't the App's"""

    def get(self, path: str, token: str | None) -> Answer:
        self.calls.append((path, token or ""))
        return Answer(401, '{"message": "A JSON web token could not be decoded"}')


def _configured(repo: Repo, tables: str) -> Decision:
    """A stable release due on an unmoved main whose config holds the tables"""
    repo.git.run("checkout", "-q", "main")
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + tables)
    repo.git.run("commit", "-qam", "Set the App")
    repo.git.run("push", "-q", "origin", "main")
    return _stable_unmoved(repo)


def _issuer(jwt: str) -> str:
    """The App a JWT speaks for, its `iss` claim"""
    claims = jwt.split(".")[1]
    return str(json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))["iss"])


@pytest.mark.parametrize(
    ("tables", "app"),
    [
        pytest.param(RELEASE_TABLE, RELEASE, id="s172_3-release-alone"),
        pytest.param(AGENTS + RELEASE_TABLE, RELEASE, id="s172_3-both"),
        pytest.param(AGENTS, APP, id="s172_4-agents-alone"),
    ],
)
def test_s172_3_s172_4_land_mints_one_token_as_the_landing_app(
    tmp_path: Path, repo: Repo, tables: str, app: int
) -> None:
    argv = _prepared(repo, _configured(repo, tables))
    api = MintApi()
    key = str(key_file(tmp_path))
    assert main([*argv, "--app-key", key], repo.github, api=api, signer=FakeSigner(), environ=ENV) == 0
    [(_, bearer, body)] = api.posts
    assert _issuer(bearer) == str(app)
    assert body == {"repositories": ["demo"], "permissions": {"contents": "write", "workflows": "write"}}


def test_s172_3_a_key_of_another_app_exits_2_with_nothing_pushed_and_no_other_app_tried(
    tmp_path: Path, repo: Repo
) -> None:
    argv = _prepared(repo, _configured(repo, AGENTS + RELEASE_TABLE))
    before = _origin(repo)
    api = RefusingApi()
    with pytest.raises(ReleaseError) as caught:
        main([*argv, "--app-key", str(key_file(tmp_path))], repo.github, api=api, signer=FakeSigner(), environ=ENV)
    said = str(caught.value)
    assert said.startswith(f"land can't push as the App {RELEASE}, so it pushed nothing: ")
    assert f"use App {RELEASE}'s own private key" in said
    assert {_issuer(token or "") for _, token in api.calls} == {str(RELEASE)} and api.posts == []
    assert _origin(repo) == before


def test_s172_4_with_neither_key_land_exits_2_naming_both_and_pushes_nothing(tmp_path: Path, repo: Repo) -> None:
    argv = _prepared(repo, _stable_unmoved(repo))
    before = _origin(repo)
    api = MintApi()
    with pytest.raises(ReleaseError, match=BOTH_KEYS):
        main([*argv, "--app-key", str(key_file(tmp_path))], repo.github, api=api, signer=FakeSigner(), environ=ENV)
    assert _origin(repo) == before and api.calls == []


# move-major-tag.yml


def _key_step(tmp_path: Path, config: str) -> tuple[int, str, dict[str, str]]:
    work = tmp_path / "work"
    (work / ".github").mkdir(parents=True)
    (work / CONFIG_PATH).write_text(config, encoding="utf-8")
    proc, _ = _bash(KEY_STEP, work, tmp_path, {"KEY": PEM, "ENVIRONMENT": "shipmill-release"})
    return proc.returncode, proc.stdout, _outputs(tmp_path)


@pytest.mark.parametrize(
    ("tables", "app"), [(RELEASE_TABLE, RELEASE), (AGENTS + RELEASE_TABLE, RELEASE), (AGENTS, APP)]
)
def test_s172_5_the_key_step_hands_over_the_landing_app(tmp_path: Path, tables: str, app: int) -> None:
    code, _, outputs = _key_step(tmp_path, tables)
    assert (code, outputs["app-id"]) == (0, str(app))


@pytest.mark.parametrize("value", ["0", "-1", '"77"', '""', "true", "77.0", None])
def test_s172_5_a_bad_or_missing_app_id_fails_naming_it_with_no_key_file(tmp_path: Path, value: str | None) -> None:
    config = 'mode = "auto"\n' if value is None else AGENTS + f"\n[release]\napp_id = {value}\n"
    code, said, outputs = _key_step(tmp_path, config)
    assert code == 1 and outputs == {}
    assert "[release] app_id" in said and "Nothing was pushed" in said
    assert not (tmp_path / "shipmill-land-key.pem").exists()


# shipmill ruleset


def _ruleset(repo: Repo, tables: str) -> Ran:
    repo.write(repo.policy_file, POLICY + tables)
    repo.write(".github/workflows/release.yml", RULESET_CALLER)
    repo.write(".github/workflows/ci.yml", CI)
    return ran("--repo", str(repo.root), "ruleset")


@pytest.mark.parametrize(
    ("tables", "app"), [(RELEASE_TABLE, RELEASE), (AGENTS + RELEASE_TABLE, RELEASE), (AGENTS, APP)]
)
def test_s172_6_the_rulesets_one_bypass_actor_is_the_landing_app(repo: Repo, tables: str, app: int) -> None:
    done = _ruleset(repo, tables)
    assert done.code == 0, done.err
    assert json.loads(done.out)["bypass_actors"] == [
        {"actor_id": app, "actor_type": "Integration", "bypass_mode": "always"}
    ]


def test_s172_6_with_neither_key_it_exits_2_naming_both(repo: Repo) -> None:
    done = _ruleset(repo, "")
    assert (done.code, done.out) == (2, "")
    assert re.search(BOTH_KEYS, done.err)


# shipmill init --caller --land-as-app


def _init(repo: Repo, tables: str, *flags: str) -> str:
    repo.write(repo.policy_file, POLICY + tables)
    assert main(["--repo", str(repo.root), "init", "--caller", "--land-as-app", *flags]) == 0
    return repo.read(str(CALLER))


def test_s172_7_the_release_app_alone_is_enough_to_opt_in(repo: Repo) -> None:
    assert land_environment(_init(repo, RELEASE_TABLE)) == "shipmill-land"


def test_s172_7_with_neither_key_it_exits_2_naming_both_and_writes_nothing(repo: Repo) -> None:
    with pytest.raises(ReleaseError, match=BOTH_KEYS + ".*Nothing was written"):
        _init(repo, "")
    assert not (repo.root / CALLER).exists()


def test_s172_8_a_rewrite_keeps_the_environment_the_workflow_names(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    first = _init(repo, RELEASE_TABLE)
    assert "next: create the shipmill-land environment" in capsys.readouterr().out  # no file there: the default
    repo.write(str(CALLER), first.replace("land-environment: shipmill-land", "land-environment: shipmill-release"))
    again = _init(repo, RELEASE_TABLE, "--force")
    assert again == first.replace("land-environment: shipmill-land", "land-environment: shipmill-release")
    assert "next: create the shipmill-release environment" in capsys.readouterr().out


def test_s172_8_a_workflow_that_names_none_gets_the_default(repo: Repo) -> None:
    named = _init(repo, RELEASE_TABLE)
    repo.write(str(CALLER), re.sub(r"\n +land-environment:.*", "\n      # land-environment: old", named))
    assert land_environment(_init(repo, RELEASE_TABLE, "--force")) == "shipmill-land"


# doctor's landing row

PROTECTED = {"main": [rule("pull_request", 7), rule("required_status_checks", 7)]}


def _rows(repo: Repo, tables: str, *actors: tuple[int, str]) -> list[Check]:
    reader = FakeRules(rules=dict(PROTECTED), sets={7: ruleset("protect", *actors)})
    return [c for c in rows_of(repo, reader, OPTED_IN, POLICY + tables) if c.detail.startswith("main")]


def test_s172_9_the_row_judges_the_rules_for_the_release_app(repo: Repo) -> None:
    [passed] = _rows(repo, AGENTS + RELEASE_TABLE, (RELEASE, "always"))
    assert passed.status == "PASS" and f"the App {RELEASE} bypasses every rule" in passed.detail
    failed = _rows(repo, AGENTS + RELEASE_TABLE, (APP, "always"))[0]
    assert failed.status == "FAIL"
    assert f"doesn't name the App {RELEASE} with bypass_mode always" in failed.detail
    assert f"fix: add the App {RELEASE} to" in failed.detail


def test_s172_9_with_neither_key_the_opt_in_fails_naming_both(repo: Repo) -> None:
    [row] = rows_of(repo, FakeRules(), OPTED_IN)
    assert row.status == "FAIL" and re.search(BOTH_KEYS, row.detail)


@pytest.mark.parametrize("mode", ["always", "pull_request"])
def test_s172_10_a_ruleset_that_still_lists_the_agents_app_warns_beside_the_pass(repo: Repo, mode: str) -> None:
    passed, warned = _rows(repo, AGENTS + RELEASE_TABLE, (RELEASE, "always"), (APP, mode))
    assert (passed.status, warned.status) == ("PASS", "WARN")
    assert warned.detail.startswith(f"main: ruleset 'protect' (7) still lets the agents' App {APP} past")
    assert f"once a release has landed as the App {RELEASE}, take the App {APP} off that list" in warned.detail


def test_s172_10_one_ruleset_over_two_branches_warns_once(repo: Repo) -> None:
    repo.git.run("tag", "v1.2.0")
    reader = FakeRules(
        rules={"main": [rule("update", 7)], "release/1.2": [rule("update", 7)]},
        sets={7: ruleset("protect", (RELEASE, "always"), (APP, "always"))},
    )
    warned = [c for c in rows_of(repo, reader, OPTED_IN, POLICY + AGENTS + RELEASE_TABLE) if c.status == "WARN"]
    assert [c.detail.split(" still ")[0] for c in warned] == ["main, release/1.2: ruleset 'protect' (7)"]


def _apps(*ids: int) -> Mapping[str, object]:
    return {"apps": [{"id": i} for i in ids]}


@pytest.mark.parametrize("part", ["reviews", "restrictions"])
def test_s172_10_a_classic_protection_that_names_the_agents_app_warns(repo: Repo, part: str) -> None:
    both, alone = _apps(RELEASE, APP), _apps(RELEASE)
    body = {
        "required_pull_request_reviews": {
            "bypass_pull_request_allowances": both if part == "reviews" else alone,
        },
        "restrictions": both if part == "restrictions" else alone,
    }
    reader = FakeRules(classic={"main": Classic(True, body)})
    rows = rows_of(repo, reader, OPTED_IN, POLICY + AGENTS + RELEASE_TABLE)
    assert [c.status for c in rows if c.detail.startswith("main")] == ["PASS", "WARN"]
    assert f"main: classic branch protection still lets the agents' App {APP} past" in rows[-1].detail


@pytest.mark.parametrize("tables", [AGENTS, AGENTS + f"\n[release]\napp_id = {APP}\n"])
def test_s172_11_without_a_release_app_of_its_own_nothing_warns(repo: Repo, tables: str) -> None:
    assert [c.status for c in _rows(repo, tables, (APP, "always"))] == ["PASS"]


# land.yml, and the docs


def test_s172_12_land_yml_names_no_release_app_and_hands_over_the_keys_path_alone() -> None:
    """land.yml stays as it was, or every local land job reads as stale (spec 121): shipmill land
    reads the App from the config, so the workflow needs no word of it. A digest pinned here would
    fail on each later change to the file, so the spec's Verification holds the byte comparison"""
    text = (ROOT / ".github" / "workflows" / "land.yml").read_text(encoding="utf-8")
    assert "[release]" not in text and "app-id" not in text
    assert 'args+=(--app-key "$APP_KEY")' in text


def test_s172_13_the_docs_give_the_steps_in_order_and_the_way_back() -> None:
    text = section((ROOT / "docs" / "release-lanes.md").read_text(encoding="utf-8"), "Protected default branch")
    steps = text.split("### A release App of its own", 1)[1].split("### The local land job", 1)[0]
    order = [
        "1. Update shipmill everywhere",
        "2. Create the App",
        "3. Create a second environment, `shipmill-release`",
        "4. Add the release App to the ruleset's bypass list",
        "5. While no Release run is in progress, merge one pull request",
        "6. Let one release land",
        "7. Take the agents' App off the bypass list",
        "8. Delete the `SHIPMILL_LAND_KEY` of the old environment",
        "The way back: before step 7, revert the pull request of step 5",
    ]
    found = [steps.find(step) for step in order]
    assert -1 not in found and found == sorted(found)


def test_s172_13_the_reference_install_and_setup_name_the_setting() -> None:
    policy = section((ROOT / "docs" / "release-lanes.md").read_text(encoding="utf-8"), "The policy")
    assert "[release] # optional" in policy and "[bot] # optional" in policy
    [row] = [
        line
        for line in (ROOT / "docs" / "install.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("| `github-actions[bot]` can push main")
    ]
    assert "`[release] app_id`" in row
    [row] = [
        line
        for line in (ROOT / "skills" / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("| Branch protection |")
    ]
    assert "`[release] app_id`" in row
