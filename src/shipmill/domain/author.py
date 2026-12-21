"""Spec 166 section 4: who wrote an item or a marker, lifted from `model.py` with the codec,
since a parsed marker's spot names its text's author. `model.py` imports both back. Build 3
(S-3): `app_of`, the login rule that tells the App's login from a person's.
"""

from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LOGIN


class Association(StrEnum):
    """An author's association with the repo, as GitHub's `authorAssociation` gives it"""

    OWNER = "OWNER"
    MEMBER = "MEMBER"
    COLLABORATOR = "COLLABORATOR"
    CONTRIBUTOR = "CONTRIBUTOR"
    FIRST_TIME_CONTRIBUTOR = "FIRST_TIME_CONTRIBUTOR"
    FIRST_TIMER = "FIRST_TIMER"
    MANNEQUIN = "MANNEQUIN"
    NONE = "NONE"


@dataclass(frozen=True, slots=True)
class Author:
    """Who wrote an item or a marker: a login as GitHub spells it (`ghost` for a deleted
    account, a Bot's with `[bot]`), its association, and whether GitHub gave it as a Bot (its
    `__typename`: a User named like a Bot is none, D-30). Whether it is trusted is the reader's
    rule (D-16), never a fact"""

    login: str
    association: Association
    bot: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.login, str) or LOGIN.fullmatch(self.login) is None:
            raise ShipmillError(f"{self.login!r} is no GitHub login")
        if not isinstance(self.association, Association):
            raise ShipmillError(f"{self.association!r} is no author association")
        if not isinstance(self.bot, bool):
            raise ShipmillError(f"whether {self.login} is a Bot is true or false, got {self.bot!r}")


def app_of(bot_login: str | None) -> str | None:
    """The App's login where the --bot-login names one (`<slug>[bot]`, D-62); None where shipmill
    writes as a person, the maintainer's own account. S-3: lifted from `readings.py`, which imports
    it back"""
    return bot_login if bot_login is not None and bot_login.lower().endswith("[bot]") else None
