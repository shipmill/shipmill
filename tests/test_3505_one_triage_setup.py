"""#3505: `status`, the watch and `items show` set the triage rules from the config alike, so an issue reads
one state in all three"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill import policy
from shipmill.commands.items_show import ReadSettings
from shipmill.domain.items.item_rules import Setup

from . import watch_out as watch
from .test_s169_status import REPO, Reads, checkout, host, shipmill

NEEDED = 'name = "demo"\nmode = "off"\n'
AGENTS = '[agents]\nprompt = "/t"\napp_id = 7\nparked_days = 7\nself_found_held_since = 2026-12-12\n'
SINCE = dt.date(2026, 12, 12)


@pytest.mark.parametrize(
    ("config", "home", "parked", "since"),
    [
        (NEEDED, None, 0, None),
        (NEEDED + AGENTS, None, 7, SINCE),
        (NEEDED + '[product]\nhome = "acme/home"\n' + AGENTS, "acme/home", 7, SINCE),
        (NEEDED + '[product]\nrepos = ["acme/api"]\n' + AGENTS, REPO, 7, SINCE),  # its own coordinator (#1487)
    ],
)
def test_3505_each_command_reads_the_triage_rules_the_config_gives(
    tmp_path: Path, config: str, home: str | None, parked: int, since: dt.date | None
) -> None:
    root = checkout(tmp_path / "repo", config=config)
    reads = Reads()
    apps = lambda repo, state, home: (lambda app_id, key: None, lambda app_id, key: None)  # noqa: E731
    done = shipmill(host(tmp_path, reads, apps=apps), "--repo", str(root), "status", "--json")
    assert reads.triaged, done.out
    shown = reads.triaged[0].setup
    assert (shown.home, shown.parked_days, shown.self_found_since) == (home, parked, since)
    watched = watch.triage_asked(watch.watch(root, repo=REPO)).setup
    item = ReadSettings.of(policy.load(config, "shipmill.toml")).triage.setup(REPO, None, None)
    assert rules(shown) == rules(watched) == rules(item)


def rules(setup: Setup) -> tuple[object, ...]:
    """What the config alone sets, without the logins each command resolves"""
    return setup.home, setup.parked_days, setup.self_found_since, setup.trusted_only, setup.marker, setup.postponed
