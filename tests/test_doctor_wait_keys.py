"""#2487: doctor warns that [agents] max_wait_minutes does nothing under mode = "headless",
and the key keeps working, with no row, for an interactive session (D-15)"""

import pytest

from shipmill.config import CONFIG_PATH
from shipmill.deprecations import WAITING_ROW
from shipmill.doctor import Check, doctor

from .conftest import Repo

HEADLESS_WAIT = Check(
    "WARN",
    WAITING_ROW,
    '[agents] max_wait_minutes does nothing under mode = "headless": it stops only an interactive session'
    " that waits on you, and a headless session never waits; delete max_wait_minutes",
)


def rows(repo: Repo, lines: str) -> list[Check]:
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + f'\n[agents]\nprompt = "/t"\n{lines}')
    return [c for c in doctor(repo.root, repo.github) if c.name == WAITING_ROW]


@pytest.mark.parametrize("minutes", [0, 15, 120])
def test_2487_doctor_warns_on_a_headless_config_that_sets_max_wait_minutes(repo: Repo, minutes: int) -> None:
    assert rows(repo, f'mode = "headless"\nmax_wait_minutes = {minutes}\n') == [HEADLESS_WAIT]


@pytest.mark.parametrize(
    "lines",
    [
        'mode = "headless"\n',  # headless without the key
        'mode = "interactive"\nmax_wait_minutes = 15\n',  # the key works for an interactive session
        "max_wait_minutes = 30\n",  # interactive by default
    ],
)
def test_2487_doctor_says_nothing_of_max_wait_minutes_otherwise(repo: Repo, lines: str) -> None:
    assert rows(repo, lines) == []


def test_2487_a_headless_config_with_all_three_keys_gets_three_warnings(repo: Repo) -> None:
    found = rows(repo, 'mode = "headless"\nnotify = true\nremind_hours = 4\nmax_wait_minutes = 15\n')
    assert [c.status for c in found] == ["WARN", "WARN", "WARN"]
    assert [c.detail.split(" ", 2)[1] for c in found] == ["notify", "remind_hours", "max_wait_minutes"]
