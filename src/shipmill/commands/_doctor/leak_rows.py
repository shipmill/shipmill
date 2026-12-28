"""The rows of the leak check (spec 081): the private file, the secrets it reads and its scanner"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.commands._doctor.row import Row, Status
from shipmill.commands._doctor.texts import GITLEAKS_FLOOR, GITLEAKS_VERSION
from shipmill.domain.errors import ShipmillError
from shipmill.domain.leaks import Visibility
from shipmill.policy.private_file import PRIVATE_FILE, Private, checkout_dotenvs, secrets


@dataclass(frozen=True, slots=True)
class LeakProbe:
    """What the leaks block reads besides the checkout (spec 081): the account's home, where
    the private file is (D-94); gitleaks' version, None when it isn't on PATH; and the repo's
    visibility, None when it can't be read, which the check reads as public"""

    home: Path
    gitleaks: Callable[[], str | None]
    visibility: Callable[[], Visibility | None]


LEAKS_ROW = "leaks"  # doctor's block for the leak check (spec 081)


_SHOWN_PRIVATE = f"~/{PRIVATE_FILE}"  # the private file as the rows name it


def leak_rows(root: Path, probe: LeakProbe, tracked: Callable[[], Sequence[str]]) -> list[Row]:
    """S-081-15: the leak check's block, for a repo with [agents]. `terms` on with their count,
    never a term (S-081-14), or off, a WARN when the repo is public or its visibility can't be
    read, which the check reads as public; `secrets` with each file read and how many values it
    gave, never a name or a value; `scanner` with gitleaks' version or its absence. A private
    file that doesn't load, or a secret file that can't be read, is a FAIL naming the fix, as
    the check then refuses every write"""
    rows: list[Row] = []
    try:
        private = Private.load(probe.home)
    except ShipmillError as exc:
        detail = (
            f"private file: {exc}; until it loads, every shipmill gh write and every push the hook"
            " checks is refused: fix it as docs/leaks.md describes"
        )
        rows.append(Row(Status.FAIL, LEAKS_ROW, detail))
    else:
        rows.append(terms_row(private, probe))
        if private.present:  # a missing file's terms row already names the touch step
            rows.append(repos_row(private))
        rows.append(secrets_row(root, private, tracked()))
    rows.append(scanner_row(probe))
    return rows


def terms_row(private: Private, probe: LeakProbe) -> Row:
    """The terms line: their count, or off and whether the repo is public"""
    count = len(private.terms)
    if count:
        return Row(Status.PASS, LEAKS_ROW, f"terms on: {count} term{'' if count == 1 else 's'} from {_SHOWN_PRIVATE}")
    off = f"terms off: {_SHOWN_PRIVATE} lists no terms" if private.present else f"terms off: no {_SHOWN_PRIVATE}"
    visibility = probe.visibility()
    private_repo = visibility in (Visibility.PRIVATE, Visibility.INTERNAL)
    if not private.present:  # S-081-19, D-102: shipmill gh refuses a public write from here until it exists
        seen = f"the repo is {visibility}" if visibility is not None else "the repo's visibility can't be read"
        detail = (
            f"{off} ({seen}), so shipmill gh refuses every write to a public repo from this checkout:"
            f" `mkdir -p ~/.config/shipmill && touch {_SHOWN_PRIVATE}` (an empty one is enough), then list"
            " your private names under terms, as docs/leaks.md describes"
        )
        return Row(Status.PASS if private_repo else Status.WARN, LEAKS_ROW, detail)
    if private_repo:
        return Row(Status.PASS, LEAKS_ROW, f"{off} (the repo is {visibility})")
    seen = "the repo is public" if visibility is Visibility.PUBLIC else "the repo's visibility can't be read"
    detail = (
        f"{off}, and {seen}, so a private name in an agent's write goes out unchecked: list your private"
        f" names under terms in {_SHOWN_PRIVATE}, as docs/leaks.md describes"
    )
    return Row(Status.WARN, LEAKS_ROW, detail)


def repos_row(private: Private) -> Row:
    """S-081-20, D-107: the repos line: how many the private file lists, never one, or a WARN
    when it lists none, since the App's token reads no other installation's private repo"""
    count = len(private.repos)
    if count:
        return Row(Status.PASS, LEAKS_ROW, f"repos on: {count} repo{'' if count == 1 else 's'} from {_SHOWN_PRIVATE}")
    detail = (
        f"repos off: {_SHOWN_PRIVATE} lists no repos, so an agent's write to a public repo is refused for"
        " naming a private repo only when the token at hand can read it, which the App's token can't for"
        " another installation's: list your private repos under repos, as docs/leaks.md describes"
    )
    return Row(Status.WARN, LEAKS_ROW, detail)


def secrets_row(root: Path, private: Private, tracked: Sequence[str]) -> Row:
    """The secrets line: each secret file the check reads and how many values it gave"""
    try:
        found = secrets(root, tracked, private)
    except ShipmillError as exc:
        return Row(Status.FAIL, LEAKS_ROW, f"secrets: {exc}")
    files = [*checkout_dotenvs(root, tracked), *(given for given, _ in private.secret_files)]
    if not files:
        return Row(
            Status.PASS,
            LEAKS_ROW,
            f"secrets: no untracked .env file in the checkout's root and no secret_files in {_SHOWN_PRIVATE};"
            " known token formats are still checked",
        )
    counts = ", ".join(f"{name} {sum(1 for s in found if s.source == name)}" for name in files)
    return Row(Status.PASS, LEAKS_ROW, f"secrets: values by file: {counts}")


def scanner_row(probe: LeakProbe) -> Row:
    """The scanner line: gitleaks' version beside the built-in formats, or its absence"""
    try:
        version = probe.gitleaks()
    except ShipmillError as exc:
        return Row(Status.WARN, LEAKS_ROW, f"scanner: built-in formats; can't tell gitleaks' version: {exc}")
    if version is None:
        return Row(Status.PASS, LEAKS_ROW, "scanner: built-in formats; gitleaks is not on PATH")
    found = GITLEAKS_VERSION.search(version)
    floor = ".".join(str(part) for part in GITLEAKS_FLOOR)
    if found is None or (int(found.group(1)), int(found.group(2))) < GITLEAKS_FLOOR:
        detail = (
            f"scanner: built-in formats; gitleaks {version} is on PATH, but the check runs only {floor} or"
            f" newer: upgrade gitleaks"
        )
        return Row(Status.WARN, LEAKS_ROW, detail)
    return Row(Status.PASS, LEAKS_ROW, f"scanner: built-in formats and gitleaks {version}")
