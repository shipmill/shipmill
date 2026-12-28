"""Spec 161, D-201: the generic renderer (`present.py`) and the read path's `list_age` (S-161-15).
Spec 162 (D-213) made `items show`'s answer the item graph and dropped `views.py`: the tests of
S-161-16, S-161-19, S-161-20, S-161-21 and S-161-31 moved onto spec 162's criteria
(`tests/test_s162_output.py`)"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill import present
from shipmill.domain.errors import ShipmillError
from shipmill.domain.reference import ItemRef
from shipmill.store.cache import Cache

from .test_s158_item_cache import DAY, LOCAL, MINUTE, REPO, T0, Clock, Forge, issue, ref


def test_s161_22_json_off_a_terminal_text_on_one_and_the_flags_force_their_format() -> None:
    assert present.chosen(as_json=False, as_text=False, tty=False) is present.Format.JSON
    assert present.chosen(as_json=False, as_text=False, tty=True) is present.Format.TEXT
    assert present.chosen(as_json=True, as_text=False, tty=True) is present.Format.JSON
    assert present.chosen(as_json=False, as_text=True, tty=False) is present.Format.TEXT
    with pytest.raises(ValueError, match="together"):
        present.chosen(as_json=True, as_text=True, tty=False)


def test_s161_plain_refuses_a_value_with_no_json_form() -> None:
    with pytest.raises(TypeError, match="no JSON form"):
        present.plain(object())
    assert present.plain(dt.date(2026, 12, 17)) == "2026-12-17"
    assert present.plain(ItemRef(REPO, 3)) == f"{REPO}#3"  # spelled as text by its own __str__


def test_s161_21_each_value_prints_as_its_json_on_a_text_line() -> None:
    assert present.shown(None) == "none" and present.shown([]) == "none"
    assert present.shown([f"{REPO}#3", f"{REPO}#5"]) == f"{REPO}#3, {REPO}#5"
    with pytest.raises(TypeError, match="has no view"):  # spec 166 build 11: text is a result's view's
        present.render({"a": 1}, present.Format.TEXT)  # type: ignore[arg-type]


# -- the read path (section 4) ----------------------------------------------------------------------


def test_s161_15_list_age_bounds_the_list_read_and_defaults_to_max_age(tmp_path: Path) -> None:
    forge, clock = Forge(), Clock()
    forge.put(issue(1))
    cache = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL)
    try:
        cache.read([ref(1)], max_age=DAY)
        assert forge.list_reads == [REPO]
        clock.at = T0 + MINUTE
        cache.read([ref(1)], max_age=DAY)  # list_age defaults to max_age: listed within a day
        assert forge.list_reads == [REPO]
        cache.read([ref(1)], max_age=DAY, list_age=dt.timedelta(0))  # 0: the list read runs first
        assert forge.list_reads == [REPO, REPO]
        assert forge.item_reads == [ref(1)]  # the row the list read kept is served
        clock.at = T0 + 30 * MINUTE
        cache.read([ref(1)], max_age=DAY, list_age=dt.timedelta(hours=1))
        assert forge.list_reads == [REPO, REPO]
        with pytest.raises(ShipmillError, match="list_age is 0 or more"):
            cache.read([ref(1)], max_age=DAY, list_age=-MINUTE)
    finally:
        cache.close()
