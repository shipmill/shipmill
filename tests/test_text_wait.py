"""Spec 126: the text-wait label, written by chains.py link and unlink with the link change, and
checked by shipmill-setup; no reconcile writes any label since spec 131"""

from pathlib import Path
from types import ModuleType

import pytest

from .test_setup_state import ss as ss  # noqa: F401  (the fixture)
from .test_setup_state import write

TEXT_WAIT = "text-wait"
REFUSED = "Issues must belong to the same owner"


# -- S-126-8: chains.py link and unlink (since spec 160: the records S-160-23 names)


# -- S-126-9: the label goes with the link change, through the same gh


# -- S-126-18: shipmill-setup checks the label


@pytest.mark.parametrize("config", [None, 'mode = "release"\n', '[agents]\nprompt = "x"\nmode = "headless"\n'])
def test_s126_18_labels_missing_names_text_wait(ss: ModuleType, tmp_path: Path, config: str | None) -> None:
    if config is not None:
        write(tmp_path, ".github/shipmill.toml", config)
    wanted = ss.wanted_labels(tmp_path)
    assert wanted[TEXT_WAIT][1].startswith("A wait no blocked-by relation records")
    have = {name for name in wanted if name != TEXT_WAIT}
    row = ss.labels_row([name for name in wanted if name not in have], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", TEXT_WAIT)
    assert " text-wait," in ss.labels_row([], wanted).detail
