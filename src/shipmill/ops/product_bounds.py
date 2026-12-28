"""What a checkout's `[product]` lets its session link, one rule for `link` and `wait`: a wait on an issue
outside the product, in a repo that is neither the home nor one the home's `[product] repos` lists, is
recorded where the item is; a link between two of the product's repos is the coordinator's (D-84, D-241)"""

from collections.abc import Callable, Collection
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.relations import ItemUnread, Linkable, RelationHub
from shipmill.domain.reference import ItemRef
from shipmill.ops.refusal import Code, Refusal, refuse
from shipmill.policy.agents import ProductConfig

type HomeRepos = Callable[[str], Collection[str]]
"""The repos that the `[product] repos` of a component's home lists, given the home; `ShipmillError` when
they can't be read"""


@dataclass(frozen=True, slots=True)
class Bounds:
    """The product of the checkout whose repo is `own`: its `[product]`, None where it stands alone"""

    own: str
    config: ProductConfig | None
    home_repos: HomeRepos

    @property
    def home(self) -> str | None:
        """The product's home where this repo is its component"""
        return None if self.config is None else self.config.home

    def outside(self, ref: ItemRef) -> bool:
        """Whether ref is in no repo of the product; False where there is none. A component reads its
        home's list for any repo but its own and the home"""
        if self.config is None or same(ref.repo, self.own) or (self.home is not None and same(ref.repo, self.home)):
            return False
        listed = self.config.repos if self.home is None else self.home_repos(self.home)
        return not any(same(ref.repo, repo) for repo in listed)

    def refusal(self, item: ItemRef, other: ItemRef, *, child: bool = False, fix: str | None = None) -> Refusal | None:
        """Why a component may not link item to other: it writes its own items alone, and one of them waits
        on its own repo's or on an issue outside the product, which is never its sub-issue"""
        if self.home is None:
            return None
        if not same(item.repo, self.own):
            return self._across(item, fix)
        if same(other.repo, self.own):
            return None
        if child or same(other.repo, self.home):
            return self._across(other, fix)
        try:
            return None if self.outside(other) else self._across(other, fix)
        except ShipmillError as unread:
            said = f"whether {other} is outside the product of {self.home} can't be told: {unread}"
            return Refusal(Code.CROSS_REPO, said, unread.fix)

    def _across(self, ref: ItemRef, fix: str | None) -> Refusal:
        said = (
            f"{ref} is in another repo than this one ({self.own}), a component of {self.home} ([product] home): an "
            "item here waits only on items in the same repo and on issues outside the product (D-84, D-241), and a "
            f"link across the product's repos is the coordinator's, from {self.home}; report work for another repo in "
            "this repo, labelled upstream"
        )
        return Refusal(Code.CROSS_REPO, said, fix)


def read_outside(hub: RelationHub, ref: ItemRef) -> Linkable:
    """An item outside the product, read with the token that writes: the App would never see one it can't
    read close. The rule judged the name given, so one that GitHub knows by another is refused"""
    try:
        found = hub.item(ref, as_writer=True)
    except ItemUnread as unread:
        said = f"the App can't read {ref}, so it would never see it close: {unread}"
        fix = "check the reference, or wait on an issue in this repo that stands in for it, labelled upstream"
        raise refuse(Code.UNREAD_BLOCKER, said, fix, rule="D-241") from None
    if found.ref != ref:
        said = f"GitHub knows {ref} as {found.ref}, a repo that wasn't looked for in the product"
        raise refuse(Code.CROSS_REPO, said, f"name it as {found.ref}")
    return found


def same(one: str, other: str) -> bool:
    return one.casefold() == other.casefold()
