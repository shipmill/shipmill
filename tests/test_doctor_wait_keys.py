"""#2487: doctor warns that [agents] max_wait_minutes does nothing under mode = "headless",
and the key keeps working, with no row, for an interactive session (D-15)"""

import pytest

from shipmill.commands._doctor.agent_rows import WAITING_ROW
from shipmill.commands._doctor.row import Row
from shipmill.policy.table import CONFIG_PATH

from .conftest import Repo
from .doctoring import a_row, doctor

HEADLESS_WAIT = a_row(
    "WARN",
    WAITING_ROW,
    '[agents] max_wait_minutes does nothing under mode = "headless": it stops only an interactive session'
    " that waits on you, and a headless session never waits; delete max_wait_minutes",
)


def rows(repo: Repo, lines: str) -> list[Row]:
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


def test_2487_beside_the_removed_keys_of_a_wait_the_warning_stays_one_row(repo: Repo) -> None:
    lines = 'mode = "headless"\nnotify = true\nremind_hours = 4\nmax_wait_minutes = 15\n'
    assert rows(repo, lines) == [HEADLESS_WAIT]  # the two removed keys are `refused` rows (S-175-24)
