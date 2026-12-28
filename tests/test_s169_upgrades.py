"""Spec 169, slice 2 (S-169-10): the six upgrades that take out the keys `policy.load` refuses and
that no upgrade removed: [notices] and, under [agents], plugin_update, credit, notify,
remind_hours and state_labels. Each edit takes out or rewrites its own key alone, a second one
changes nothing, and `policy.load` reads the result as the old reader read the config before"""

import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill import UVX, policy
from shipmill.config import CONFIG_PATH
from shipmill.deprecations import DeprecationId
from shipmill.deprecations import find as find_deprecation
from shipmill.errors import ReleaseError
from shipmill.github import UPGRADE_LABEL
from shipmill.host.git import Git
from shipmill.host.tree import WorkingTree
from shipmill.ops.upgrade_apply import apply
from shipmill.policy import Policy, Settings, raw
from shipmill.policy.agents import Author
from shipmill.policy.upgrade import UpgradeId
from shipmill.policy.upgrade_catalogue import STRICT_READS, find, pending
from shipmill.policy.upgrade_issue import body, marked, marker

from .conftest import FakeGitHub
from .test_gate import checkout
from .test_gate_upgrades import setup, swept_tick
from .test_retire_key_upgrades import BASE
from .upgrading import refusal, upgraded

__all__ = ["checkout"]  # the fixture, imported for the sweep's test

# A client's config as it stands in a repo: comments on, above and between the keys, the old keys'
# names in a prompt, a comment, and another table, and each line of an old key marked by KEYS
CONFIG = """\
# Release policy of demo.  (two spaces, kept)
name = "demo"
mode = "release"
branch = "main"
version_files = "pyproject"

[changelog]   # one fragment per pull request
style = "keep-a-changelog"
fragments = "changelog.d"

[bump]
from = "headings"
major = ["Breaking"]
minor = ["Added", "Changed"]
patch = ["Fixed"]

# The lanes
[lanes.stable]
quiet_minutes = 30     # after the last merge
github_release = true

[notices]
# the pre-release's command
pin = "uv add demo=={version}"
install = "uv add demo"   # the stable one

# Who works here: notify = nobody
[agents]   # the gate
prompt = '''
/shipmill:github-issue-triage {repo}
notify = true
credit = "decider"
'''
# the App
app_id = 12345
plugin_update = true   # daily
credit = "decider"  # name who decided
notify = false
remind_hours = 8
state_labels = true
wip = 3   # issues at once

[agents.roles]
release = ["octo"]

[autonomy]
triage = "act"
land = "propose"

[decisions]
contract-change = "notify"   # not ask
"""
NOTICES = """\
[notices]
# the pre-release's command
pin = "uv add demo=={version}"
install = "uv add demo"   # the stable one

"""
# each upgrade with the text it takes out of CONFIG and the text it puts there
EDITS: Mapping[str, tuple[str, str]] = {
    "drop-notices": (NOTICES, ""),
    "drop-agents-plugin-update": ("plugin_update = true   # daily\n", ""),
    "drop-agents-credit": ('credit = "decider"  # name who decided\n', 'author = "app"\n'),
    "drop-agents-notify": ("notify = false\n", ""),
    "drop-agents-remind-hours": ("remind_hours = 8\n", ""),
    "drop-agents-state-labels": ("state_labels = true\n", ""),
}
# the text of each that `policy.load`'s refusal names
KEYS = {
    "drop-notices": "notices",
    "drop-agents-plugin-update": "plugin_update",
    "drop-agents-credit": "credit",
    "drop-agents-notify": "notify",
    "drop-agents-remind-hours": "remind_hours",
    "drop-agents-state-labels": "state_labels",
}
each = pytest.mark.parametrize("upgrade", list(EDITS))


def write_config(root: Path, text: str) -> Path:
    path = root / CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def edited(text: str, *upgrades: str) -> str:
    """CONFIG's text less what each upgrade takes out"""
    for upgrade in upgrades:
        out, put = EDITS[upgrade]
        # the prompt holds a line of the same start, so the edit is the last match, never the first
        head, found, tail = text.rpartition(out)
        assert found
        text = head + put + tail
    return text


def setting(upgrade: str) -> str:
    """CONFIG with the upgrade's key as its only old one"""
    return edited(CONFIG, *(u for u in EDITS if u != upgrade)).replace('author = "app"\n', "")


def without_old_keys(settings: Settings, author: Author | None) -> Settings:
    """What the old reader read, less the old keys and the refusal of plugin_update, with author"""
    assert settings.agents is not None
    agents = replace(
        settings.agents, credit=None, notify=None, remind_hours=None, state_labels=None, author=author, refused=()
    )
    return replace(settings, notices=None, agents=agents, refused=())


# -- each key --------------------------------------------------------------------------------


@each
def test_s169_10_takes_its_key_out_and_policy_load_reads_the_rest_with_the_same_meaning(
    tmp_path: Path, upgrade: str
) -> None:
    text = setting(upgrade)
    path = write_config(tmp_path, text)
    with pytest.raises(policy.Invalid, match=rf"\b{KEYS[upgrade]}\b"):
        policy.load(text)
    before = Policy.parse(raw(text, "shipmill.toml"), "shipmill.toml")

    apply(WorkingTree(tmp_path), find(UpgradeId(upgrade)))

    after = path.read_text(encoding="utf-8")
    assert after == edited(text, upgrade)
    author = Author.APP if upgrade == "drop-agents-credit" else None
    loaded = policy.load(after, "shipmill.toml")
    assert loaded == without_old_keys(before, author)
    assert before.agents is not None and loaded.agents is not None
    # a merge names its deciders after exactly when it did before
    assert (loaded.agents.trailer is None) == (before.agents.trailer is None)


@each
def test_s169_10_a_second_apply_refuses_and_changes_nothing(tmp_path: Path, upgrade: str) -> None:
    path = write_config(tmp_path, CONFIG)
    assert upgraded(tmp_path, "--apply", upgrade) == 0
    once = path.read_bytes()
    assert once.decode() == edited(CONFIG, upgrade)  # the five other old keys stay as they are
    again = refusal(tmp_path, "--apply", upgrade)
    assert f"upgrade {upgrade} doesn't apply" in again
    assert path.read_bytes() == once


@pytest.mark.parametrize("order", [list(EDITS), list(EDITS)[::-1]], ids=["listed", "reversed"])
@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_s169_10_all_six_in_any_order_leave_a_config_policy_load_reads(
    tmp_path: Path, order: list[str], newline: str
) -> None:
    path = write_config(tmp_path, CONFIG.replace("\n", newline))
    assert [str(u.id) for u in pending(raw(CONFIG))] == list(EDITS)
    for upgrade in order:
        apply(WorkingTree(tmp_path), find(UpgradeId(upgrade)))
    after = path.read_bytes().decode()
    assert after == edited(CONFIG, *EDITS).replace("\n", newline)
    assert pending(raw(after)) == ()
    before = Policy.parse(raw(CONFIG), "shipmill.toml")
    # the prompt's own line endings are TOML's to keep, so the LF text is the one compared
    assert policy.load(after.replace(newline, "\n"), "shipmill.toml") == without_old_keys(before, Author.APP)
    policy.load(after)


@each
def test_s169_10_a_config_without_the_key_is_offered_nothing(tmp_path: Path, upgrade: str) -> None:
    text = edited(CONFIG, *EDITS)
    path = write_config(tmp_path, text)
    with pytest.raises(ReleaseError, match=f"upgrade {upgrade} doesn't apply"):
        apply(WorkingTree(tmp_path), find(UpgradeId(upgrade)))
    assert path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("value", ["false", '"yes"', "3"])
def test_s169_10_plugin_update_goes_whatever_its_value(tmp_path: Path, value: str) -> None:
    path = write_config(tmp_path, f'[agents]\nprompt = "/t"\nplugin_update = {value}\n')  # refused, so never checked
    apply(WorkingTree(tmp_path), find(UpgradeId("drop-agents-plugin-update")))
    assert path.read_text(encoding="utf-8") == '[agents]\nprompt = "/t"\n'


# -- [agents] credit: a line in its place only where it did something --------------------------


@pytest.mark.parametrize(
    ("keys", "after"),
    [
        ('app_id = 7\ncredit = "decider"\n', 'app_id = 7\nauthor = "app"\n'),
        ('credit = "decider"\napp_id = 7\n', 'author = "app"\napp_id = 7\n'),
        ('app_id = 7\ncredit = "off"\n', "app_id = 7\n"),
        ('app_id = 7\nauthor = "decider"\ncredit = "decider"\n', 'app_id = 7\nauthor = "decider"\n'),
        ('app_id = 7\ncredit = "off"\nauthor = "app"\n', 'app_id = 7\nauthor = "app"\n'),
        # without app_id `shipmill gh` adds no trailer, and author would be refused (S-051-1)
        ('identity = "host"\ncredit = "decider"\n', 'identity = "host"\n'),
        ('credit = "decider"\n', ""),
    ],
)
def test_s169_10_credit_becomes_author_only_where_it_names_the_decider(tmp_path: Path, keys: str, after: str) -> None:
    text = f'{BASE}\n[agents]\nprompt = "/t"\n{keys}'
    path = write_config(tmp_path, text)
    credit = find(UpgradeId("drop-agents-credit"))
    added = ('author = "app"',) if 'author = "app"' in after and 'author = "app"' not in keys else ()
    assert credit.adds(raw(text)) is bool(added)
    assert credit.record(raw(text))["lines"] == list(added)
    before = Policy.parse(raw(text), "shipmill.toml").agents
    assert before is not None

    applied = apply(WorkingTree(tmp_path), credit)

    assert (applied.edited.added, applied.edited.lines) == (bool(added), added)
    assert path.read_text(encoding="utf-8") == f'{BASE}\n[agents]\nprompt = "/t"\n{after}'
    loaded = policy.load(path.read_text(encoding="utf-8")).agents
    assert loaded is not None
    if before.app_id is not None:  # the only case a merge's trailer is read in
        assert (loaded.trailer is None) == (before.trailer is None)
    assert loaded.author == before.author or (before.author is None and loaded.author is Author.APP)


def test_s169_10_a_credit_no_release_took_is_refused_and_nothing_written(tmp_path: Path) -> None:
    text = '[agents]\nprompt = "/t"\napp_id = 7\ncredit = "me"\n'
    path = write_config(tmp_path, text)
    done = refusal(tmp_path, "--apply", "drop-agents-credit")
    assert '[agents] credit must be "off" (the default) or "decider", got \'me\'' in done
    assert path.read_text(encoding="utf-8") == text


def test_s169_10_the_issue_shows_what_replaces_credit_and_what_does_not() -> None:
    credit = find(UpgradeId("drop-agents-credit"))
    decider = body(credit, raw('[agents]\nprompt = "/t"\napp_id = 7\ncredit = "decider"\n'))
    assert "It puts the line below in the place of the `credit` line of `[agents]`" in decider
    assert '```diff\n [agents]\n-credit = "decider"\n+author = "app"\n```' in decider
    off = body(credit, raw('[agents]\nprompt = "/t"\napp_id = 7\ncredit = "off"\n'))
    assert "It deletes the `credit` line from `[agents]`" in off and "adds none." in off
    assert '```diff\n [agents]\n-credit = "off"\n```' in off


# -- [notices]: what stands after the table ----------------------------------------------------


@pytest.mark.parametrize(
    ("text", "after"),
    [
        ('[notices]\npin = "x"\n# the next table\n[trends]\n', "# the next table\n[trends]\n"),  # no blank line
        ('[notices]\npin = "x"\n\n\n# last words\n', "# last words\n"),  # at the end of the file
        ("[notices]\n\n[trends]\n", "[trends]\n"),  # empty
        ('name = "demo"\n\n[notices]\npin = "x"', 'name = "demo"\n\n'),  # no newline at the end
    ],
)
def test_s169_10_a_comment_after_the_notices_table_stays(tmp_path: Path, text: str, after: str) -> None:
    path = write_config(tmp_path, text)
    apply(WorkingTree(tmp_path), find(UpgradeId("drop-notices")))
    assert path.read_text(encoding="utf-8") == after


def test_s169_10_the_issue_shows_the_notices_table_it_takes_out() -> None:
    text = body(find(UpgradeId("drop-notices")), raw(CONFIG))
    assert (
        "It deletes the `[notices]` table from `.github/shipmill.toml` (its header, its keys, and the blank lines"
        " under them) and keeps every other line. It adds none."
    ) in text
    assert '```diff\n-[notices]\n-pin = "uv add demo=={version}"\n-install = "uv add demo"\n```' in text


@pytest.mark.parametrize(
    ("upgrade", "text"),
    [
        ("drop-notices", 'notices = { pin = "x" }\n'),
        ("drop-agents-notify", 'agents = { prompt = "/t", notify = true }\n'),
        ("drop-agents-notify", '[agents]\nprompt = "/t"\n"notify" = true\n'),
    ],
)
def test_s169_10_a_spelling_the_edit_cannot_read_is_refused_and_nothing_written(
    tmp_path: Path, upgrade: str, text: str
) -> None:
    path = write_config(tmp_path, text)
    done = refusal(tmp_path, "--apply", upgrade)
    assert f"upgrade {upgrade}: no " in done
    assert path.read_text(encoding="utf-8") == text


# -- how a repo hears of them ------------------------------------------------------------------


@each
def test_s169_10_the_deprecation_names_its_upgrade_and_the_issue_says_what_a_decline_costs(upgrade: str) -> None:
    found = find(UpgradeId(upgrade))
    assert found.version == STRICT_READS
    text = body(found, raw(CONFIG))
    assert text.startswith(marker(found) + "\n")
    assert "a coming release's commands refuse" in text.replace("\n", " ")
    if upgrade != "drop-agents-plugin-update":  # refused, so no deprecation (D-64)
        name = upgrade.removeprefix("drop-")
        assert find_deprecation(DeprecationId(name)).upgrade == found.id
        assert f"`{UVX} deprecations` keeps listing this repo under `{name}`" in text


def test_s169_10_the_listing_names_each_edit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_config(tmp_path, CONFIG)
    assert upgraded(tmp_path, "--json", github=FakeGitHub()) == 0
    records = json.loads(capsys.readouterr().out)
    assert {r["id"]: (r["removed_lines"], r["lines"]) for r in records} == {
        "drop-notices": (["[notices]", 'pin = "uv add demo=={version}"', 'install = "uv add demo"'], []),
        "drop-agents-plugin-update": (["plugin_update = true"], []),
        "drop-agents-credit": (['credit = "decider"'], ['author = "app"']),
        "drop-agents-notify": (["notify = false"], []),
        "drop-agents-remind-hours": (["remind_hours = 8"], []),
        "drop-agents-state-labels": (["state_labels = true"], []),
    }


def test_s169_10_a_sweep_opens_an_issue_for_each(checkout: Git) -> None:
    old = "".join(EDITS[u][0] for u in EDITS if u != "drop-notices")
    source, seams = setup(f'{BASE}\n[agents]\nprompt = "/t"\napp_id = 7\n{old}\n{NOTICES}')
    swept_tick(checkout, source, seams)
    opened = seams.github.open_labelled_issues(UPGRADE_LABEL)
    assert sorted(str(marked(i)) for i in opened) == sorted(EDITS)
