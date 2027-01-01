"""What a config says of the triage rules, and the one place the rules are set from it: the watch, `status`
and `items show` each take their `Setup` here, so one issue reads the same state in all three (#3505)"""

import datetime as dt
from dataclasses import dataclass
from typing import Self

from shipmill.domain.items import label
from shipmill.domain.items.item_rules import Roles, Setup
from shipmill.policy.settings import Settings


@dataclass(frozen=True, slots=True)
class TriageSettings:
    """The product's home, whether this repo is one, [agents] parked_days (spec 092), the self-found
    hold's date (spec 165) and [operate] incident_label. A checkout without a config has the defaults"""

    home: str | None = None
    coordinates: bool = False  # this repo is its product's home, which names its components
    parked_days: int = 0
    self_found_since: dt.date | None = None
    incident: str = label.INCIDENT

    @classmethod
    def of(cls, settings: Settings | None) -> Self:
        if settings is None:
            return cls()
        product, agents = settings.product, settings.agents
        return cls(
            home=None if product is None else product.home,
            coordinates=product is not None and bool(product.repos),
            parked_days=0 if agents is None else agents.parked_days,
            self_found_since=None if agents is None else agents.self_found_held_since,
            incident=settings.operate.incident_label,
        )

    def home_of(self, repo: str) -> str | None:
        """The home the rules read an upstream report's route with: the component's, or the repo itself in
        the home repo, whose coordinator routes its own, so its reports are never read as holds (#1487)"""
        return repo if self.home is None and self.coordinates else self.home

    def setup(
        self,
        repo: str,
        bot_login: str | None,
        roles: Roles | None,
        *,
        trusted_only: bool = False,
        standing: bool = True,
    ) -> Setup:
        """The rules for repo; without standing, those of a read of a few issues, which parks none and holds
        none as self-found"""
        return Setup(
            bot_login=bot_login,
            trusted_only=trusted_only,
            home=self.home_of(repo),
            roles=roles,
            parked_days=self.parked_days if standing else 0,
            self_found_since=self.self_found_since if standing else None,
            incident=self.incident,
        )
