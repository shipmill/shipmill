"""`shipmill claim`: claim an issue or a pull request for a session"""

import argparse
import datetime as dt
import functools
import os
import uuid
from collections.abc import Callable, Mapping, Sequence

from shipmill.commands import arguments
from shipmill.commands.frame import At, Desk, desk, item_number
from shipmill.commands.item_read import Host, ReadSettings, Sources, live
from shipmill.domain.gate.claim import CLAIM_MINUTES, MINUTES_MAX, MINUTES_MIN, Claim, Holder, Until
from shipmill.domain.reference import ItemRef
from shipmill.forge.claim_refs import ClaimRefs
from shipmill.ops.claim import HOLDER_ENV, NAME, Claimed, ClaimList, claim, listing, release
from shipmill.ops.item_answer import Answered

HELP = "claim an issue or pull request for a session, by a lease on GitHub that lapses by itself"

type StartRead = Callable[[Desk[object], ItemRef, Claim | None], Answered]


def start_now(here: Desk[object], item: ItemRef, other: Claim | None) -> Answered:
    """The item's graph and its take read from GitHub now, by the settings of `origin/HEAD`"""
    found = here.settings()
    settings = ReadSettings() if found is None else ReadSettings.of(found)
    return live(Sources.of(Host.now()), settings, here.top, item, other)


def minutes(text: str) -> int:
    if not text.isascii() or not text.isdecimal() or not MINUTES_MIN <= int(text) <= MINUTES_MAX:
        raise argparse.ArgumentTypeError(f"{text!r} is no whole number of minutes from {MINUTES_MIN} to {MINUTES_MAX}")
    return int(text)


def run(
    argv: Sequence[str],
    at: At[object] = desk,
    start: StartRead = start_now,
    environ: Mapping[str, str] = os.environ,
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> Claimed | ClaimList:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}. Exits 1 when another holder's claim is live.")
    parser.add_argument("number", nargs="?", type=item_number, help="the issue or pull request")
    parser.add_argument("--holder", type=Holder, help=f"who claims (default: ${HOLDER_ENV}, else a new id, printed)")
    default = f"[agents] claim_minutes, {CLAIM_MINUTES} when not set"
    parser.add_argument(
        "--minutes",
        type=minutes,
        help=f"the lease, {MINUTES_MIN} to {MINUTES_MAX} (default: {default}; a renewal without it never ends sooner)",
    )
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--release", action="store_true", help="end the holder's claim")
    what.add_argument(
        "--list", action="store_true", help="the live claims of open items, the first to lapse at the top"
    )
    what.add_argument(
        "--build",
        action="store_true",
        help="for a session no gate started: claim the issue only when it may be built now, read live from GitHub",
    )
    args = parser.parse_args(argv)
    if args.list:
        if args.number is not None or args.holder is not None or args.minutes is not None:
            parser.error("--list takes no number, --holder or --minutes: it lists every claim")
        refs = ClaimRefs.of(at(args.repo, NAME, write=False).writer)
        return listing(refs, refs.closed, clock())
    if args.number is None:
        parser.error("give the issue's or pull request's number, or --list")
    if args.release and args.minutes is not None:
        parser.error("--release takes no --minutes: it ends the claim now")
    named = args.holder or (Holder(environ[HOLDER_ENV]) if HOLDER_ENV in environ else None)
    if args.release and named is None:
        parser.error(f"--release needs the holder whose claim it ends: --holder, or {HOLDER_ENV} in the environment")
    holder = named or Holder(str(uuid.uuid4()))
    here = at(args.repo, NAME, write=True)
    hub, item = ClaimRefs.of(here.writer), ItemRef(here.repo, args.number)
    if args.release:
        return release(hub, item, holder, clock())
    now = clock()
    until = Until.at(now + dt.timedelta(minutes=args.minutes or lease(here)))
    ready = functools.partial(start, here, item) if args.build else None
    return claim(hub, item, holder, until, now, ready, asked=args.minutes)


def lease(here: Desk[object]) -> int:
    found = here.settings()
    return CLAIM_MINUTES if found is None or found.agents is None else found.agents.claim_minutes
