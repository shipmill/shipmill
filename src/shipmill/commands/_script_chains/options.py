"""The options `show`, `impact`, `stalled` and `path` share, as the scope a chain is read from"""

import argparse

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.chain import ChainScope
from shipmill.domain.reference import ItemRef


def reference(text: str) -> ItemRef:
    try:
        return ItemRef.parse(text.strip())
    except ShipmillError:
        raise argparse.ArgumentTypeError(f"malformed reference {text!r}: want owner/repo#N") from None


def repo_name(text: str) -> RepoName:
    try:
        return RepoName(text.strip())
    except ShipmillError:
        raise argparse.ArgumentTypeError(f"malformed repo {text!r}: want OWNER/NAME") from None


def login_name(text: str) -> str:
    if not text.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return text


def add_trust(parser: argparse.ArgumentParser) -> None:
    """Whose text counts"""
    parser.add_argument(
        "--trusted-only",
        action="store_true",
        help="read an issue the starting repos don't trust the author of for its state alone (D-16)",
    )
    parser.add_argument(
        "--bot-login", type=login_name, help="the login shipmill's sessions write as, such as <slug>[bot]"
    )


def add_starts(parser: argparse.ArgumentParser) -> None:
    """The issues and repos `impact` and `stalled` start from"""
    parser.add_argument("issues", nargs="*", type=reference, metavar="OWNER/REPO#N", help="an issue to start from")
    parser.add_argument(
        "--repo",
        action="append",
        default=[],
        type=repo_name,
        metavar="OWNER/NAME",
        help="start from every open issue of the repo",
    )
    add_trust(parser)


def scope_of(parser: argparse.ArgumentParser, args: argparse.Namespace) -> ChainScope:
    """The scope of `add_starts`' options, which name at least one start"""
    if not args.issues and not args.repo:
        parser.error("needs a reference or --repo OWNER/NAME to start from")
    return ChainScope(tuple(args.issues), tuple(args.repo), args.trusted_only, args.bot_login)
