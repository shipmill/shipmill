"""`shipmill link`: record that an issue or a pull request waits on another, or make one its sub-issue.
`LinkCommand` is the run `unlink` and the `script chains` forms of both share"""

import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, bounds_of, desk
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.relations import RelationHub
from shipmill.domain.reference import ItemRef
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.relation import Reach, Relations
from shipmill.forge.writer import AS_HOST, OneCall
from shipmill.ops.link import Link, Linking, link, refuse_across, waits_outside
from shipmill.ops.product_bounds import same

NAME = "link"
HELP = "record that an item waits on another, or is its sub-issue: GitHub's relation, or a record of the wait"

type Operate = Callable[[RelationHub, Link], ops.Effect[Linking]]
type Hub = Callable[[Reach, str | None], RelationHub]


def own_reference(text: str) -> Callable[[str], ItemRef]:
    """The reference an argument names, given the checkout's repo"""
    try:
        ItemRef.parse(text.strip(), home="owner/name")
    except ShipmillError:
        raise argparse.ArgumentTypeError(f"{text!r} is no reference: write #N or owner/repo#N") from None
    return lambda home: ItemRef.parse(text.strip(), home=home)


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkCommand:
    """A command that makes a link, or with `takes_off` removes one. A script's form gives `whole`, the
    reader of a whole reference, for `#N` isn't one to it, and `login`, the reader of `--bot-login`"""

    name: str
    about: str
    operate: Operate
    takes_off: bool = False
    whole: Callable[[str], ItemRef] | None = None
    login: Callable[[str], str] | None = None

    def run(self, argv: Sequence[str], at: At[ItemHub], hub: Hub) -> ops.Effect[Linking]:
        args = self._parser().parse_args(argv)
        once = OneCall(self.name, tuple(word for word in argv if word != AS_HOST), args.as_host)
        here = at(args.repo, self.name, write=True, once=once)

        def ref(given: ItemRef | Callable[[str], ItemRef]) -> ItemRef:
            return given if isinstance(given, ItemRef) else given(here.repo)

        given = Link(
            command=self.name,
            item=ref(args.item),
            other=ref(args.child if args.child is not None else args.blocked_by),
            child=args.child is not None,
            relation_only=getattr(args, "no_text", False),
        )
        bounds = bounds_of(here)
        coordinated = getattr(args, "product", False)
        if self.takes_off:
            refuse_across(given, bounds)
            alone = bounds.config is None and not same(given.item.repo, given.other.repo)
            given = replace(given, outside=alone or bounds.outside(given.other))
        else:
            given = replace(given, outside=waits_outside(given, bounds, coordinated=coordinated))
        reach = Reach.of(here.writer, (given.item, given.other), bounds.config, coordinated=coordinated)
        relations = hub(reach, getattr(args, "bot_login", None))
        return here.carry(lambda: self.operate(relations, given))

    def _parser(self) -> argparse.ArgumentParser:
        parser = arguments(self.name, f"{self.about[0].upper()}{self.about[1:]}.")
        kind = self.whole or own_reference
        form = "owner/repo#N" if self.whole else "#N or owner/repo#N"
        parser.add_argument("item", type=kind, help=f"the item that waits, or the parent: {form}")
        how = parser.add_mutually_exclusive_group(required=True)
        waits = "the item it waits on (a pull request, for a pull request alone)"
        how.add_argument("--blocked-by", type=kind, metavar="REF", help=waits)
        how.add_argument("--child", type=kind, metavar="REF", help="the issue to put under it as a sub-issue")
        host = "write as your own gh login, this once, in a repo whose config sets no [agents] identity (spec 037)"
        parser.add_argument(AS_HOST, action="store_true", help=host)
        if self.login is not None:
            whose = "the login whose texts alone are shipmill's own, such as <slug>[bot] (default: the one that writes)"
            parser.add_argument("--bot-login", type=self.login, help=whose)
        if not self.takes_off:
            across = "the coordinator's: link items of the product's repos, with the App's token over them (spec 038)"
            parser.add_argument("--product", action="store_true", help=across)
            alone = "write GitHub's relation alone: exit 2 where the forge refuses it, with no record of the wait"
            parser.add_argument("--no-text", action="store_true", help=alone)
        return parser


def run(argv: Sequence[str], at: At[ItemHub] = desk, hub: Hub = Relations) -> ops.Effect[Linking]:
    return LinkCommand(name=NAME, about=HELP, operate=link).run(argv, at, hub)
