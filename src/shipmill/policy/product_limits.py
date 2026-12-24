"""The product's limits, `[agents] outcomes` (spec 101) and `projects` (spec 106): one for the whole
product, set in its home. A component reads them in its home's config, whose text its caller gives"""

from collections.abc import Iterable
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.project_rows import Product
from shipmill.policy.settings import Settings
from shipmill.policy.table import Table, raw

MOST = 100
"""A limit's ceiling, `[agents] wip`'s"""


class Limit(StrEnum):
    """A limit, by its key under `[agents]`"""

    OUTCOMES = "outcomes"
    PROJECTS = "projects"


def home_of(settings: Settings | None) -> str | None:
    """The product's home when the checkout is a component of one, whose limits are the home's"""
    return None if settings is None or settings.product is None else settings.product.home


def own(repo: str, settings: Settings | None, limit: Limit) -> Product:
    """The product of a repo that is no component: itself, with the repos its `[product] repos` lists"""
    agents = None if settings is None else settings.agents
    most = None if agents is None else {Limit.OUTCOMES: agents.outcomes, Limit.PROJECTS: agents.projects}[limit]
    if settings is None or most is None:
        return Product(repo, (repo,), None)
    return Product(repo, _unique((repo, *(() if settings.product is None else settings.product.repos))), most)


def of_home(repo: str, home: str, text: str, where: str, limit: Limit) -> Product:
    """The product of a component, from its home's config alone: only the limit and the repos it lists
    are read, so another key of it, one this shipmill refuses among them, stops no component (S-038-4)"""
    top = Table(raw(text, where), where)
    most = top.table("agents", optional=True).integer(limit.value, default=None, low=1, high=MOST)
    if most is None:
        return Product(home, (repo,), None)
    listed = top.table("product", optional=True).strings("repos", default=())
    try:
        named = [str(RepoName(name)) for name in listed]
    except ShipmillError as exc:
        raise ShipmillError(f"{where}: [product] repos: {exc}") from None
    return Product(home, _unique((repo, home, *named)), most)


def _unique(repos: Iterable[str]) -> tuple[str, ...]:
    """The repos in order, one named twice, in any case, kept once"""
    kept: dict[str, str] = {}
    for repo in repos:
        kept.setdefault(repo.lower(), repo)
    return tuple(kept.values())
