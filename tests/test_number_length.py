"""A reference in an issue's or a commit's text holds a number of 18 digits at most, as the
marker grammar's does (`domain.grammar`); a longer run of digits names no item"""

import pytest

from shipmill.domain.items import pool_text
from shipmill.domain.items.closing import commit_closes

HOME = "acme/app"


@pytest.mark.parametrize("text", ["#{}", "acme/app#{}", "https://github.com/acme/app/issues/{}"])
def test_an_issues_reference_names_no_item_past_the_length(text: str) -> None:
    found = pool_text.REFERENCE.search(text.format("9" * 18))
    assert found is not None and found["num"] == "9" * 18
    for digits in ("9" * 19, "9" * 5000):
        assert pool_text.REFERENCE.search(text.format(digits)) is None


@pytest.mark.parametrize("text", ["Fixes #{}", "Fixes acme/app#{}", "Fixes https://github.com/acme/app/issues/{}"])
def test_a_commits_closing_keyword_names_no_item_past_the_length(text: str) -> None:
    assert [ref.number for ref in commit_closes(text.format("9" * 18), HOME)] == [int("9" * 18)]
    for digits in ("9" * 19, "9" * 5000):
        assert commit_closes(text.format(digits), HOME) == ()
