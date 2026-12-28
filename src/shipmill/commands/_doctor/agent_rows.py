"""The rows of a config's [agents]: the direction, whom agents write as, the App they write through and how
their pull requests merge"""

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from shipmill.commands._doctor.reads import Hub
from shipmill.commands._doctor.row import Row, Status
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Installation, TrustRead
from shipmill.domain.gate.app_permissions import OPTIONAL_PERMISSIONS
from shipmill.domain.items.agent_as_person import NAME as AGENT_AS_PERSON
from shipmill.domain.items.agent_as_person import Flagged
from shipmill.policy.agents import AgentsConfig, Author, Credit, MergeMethod, Mode, WriteAs, identity_choices
from shipmill.policy.direction import DIRECTION, DirectionReading
from shipmill.policy.requires import FILE as CONFIG_FILE

type Reading = Callable[[], DirectionReading]  # the checkout's own direction, never its product home's (S-071-13)
type PeopleReader = Callable[[int], Flagged]  # spec 012's flagged items for [agents] app_id; ShipmillError when unread
type SessionApp = Callable[[int, str], Installation | None]
"""[agents] app_id's installation on the repo, read with the App's key; None: no key on the host"""

DECIDER = "decider, a merge names who decided it in Co-authored-by"  # what [agents] author reads as
WAITING_ROW = "waiting"  # the keys of a session that waits on you (#2487)


class Checked(Protocol):
    """S-082-8: whether the App's token, minted for the repo, reads it, as `forge.app_coverage` checked"""

    @property
    def reads(self) -> bool: ...

    @property
    def slug(self) -> str: ...

    @property
    def page(self) -> str: ...

    @property
    def problem(self) -> str | None: ...


type IdentityProbe = Callable[[int, str], Checked | None]
"""S-082-10: whether [agents] app_id's token, minted for the repo, reads it; None: no key on the host"""

DIRECTION_GUIDE = "https://github.com/shipmill/shipmill/blob/main/docs/direction.md"  # the direction, for people


def direction_row(root: Path, reading: Reading, cli: str) -> Row:
    """S-024-5: a repo whose agents implement ([agents]) works toward docs/product.md (D-34), so
    a missing direction, or one `product check` refuses, is a FAIL naming the fix. Only the
    maintainer writes it, so the fix asks them for its content; doctor never writes it"""
    check_command = f"`{cli} product check`"
    if not (root / DIRECTION).is_file():
        detail = (
            f"[agents] is set, so the agents work toward the product's direction, but there is no {DIRECTION}:"
            " ask the maintainer for the mission, users, goals, non-goals, and quality bar and write"
            f" {DIRECTION} as {DIRECTION_GUIDE} describes (the shipmill-setup skill does), then run {check_command}"
        )
        return Row(Status.FAIL, "direction", detail)
    try:
        problems = reading().problems
    except (ShipmillError, OSError) as exc:  # a file that isn't UTF-8 text, or one it can't read
        return Row(Status.FAIL, "direction", f"{exc}: fix it, then run {check_command}")
    if problems:
        more = "" if len(problems) == 1 else f" (and {len(problems) - 1} more)"
        detail = (
            f"{DIRECTION} is not well formed: {problems[0]}{more}; its structure is in {DIRECTION_GUIDE};"
            f" run {check_command} for each line, fix them"
        )
        return Row(Status.FAIL, "direction", detail)
    return Row(Status.PASS, "direction", f"{DIRECTION} is well formed")


GOALS_ROW = "goals"


GOALS_MOVED = (
    "the gate no longer opens Direction proposals or proposes goals' plans (D-165):"
    " github-ship-watch's weekly retro opens each due proposal and has product intake propose each due goal's"
    " plan, so schedule it (`/schedule` a weekly routine running /shipmill:github-ship-watch's Weekly retro);"
    " the gate still takes up the plans' replies"
)


def goals_rows(reading: Reading) -> list[Row]:
    """D-165 (#2488): a well-formed direction with goals gets a line saying where their
    Direction proposals and plan proposals moved, the weekly retro; none without goals or with a
    direction the direction line already fails"""
    try:
        found = reading().direction
    except ShipmillError, OSError:  # the direction line names the fix
        return []
    if found is None or not found.goals:
        return []
    goals = found.goals
    listed = "1 goal" if len(goals) == 1 else f"{len(goals)} goals"
    return [Row(Status.PASS, GOALS_ROW, f"{listed}; {GOALS_MOVED}")]


def headless_wait_row(agents: AgentsConfig, raw: Mapping[str, Any]) -> Row | None:
    """#2487: a WARN when a headless [agents] sets max_wait_minutes, which stops only an
    interactive session waiting on you, and a headless session never waits; None when the
    mode is interactive or the key is unset, as the key keeps working there (D-15)"""
    section = raw.get("agents")
    if agents.mode is not Mode.HEADLESS or not isinstance(section, Mapping) or "max_wait_minutes" not in section:
        return None
    return Row(
        Status.WARN,
        WAITING_ROW,
        '[agents] max_wait_minutes does nothing under mode = "headless": it stops only an interactive session'
        " that waits on you, and a headless session never waits; delete max_wait_minutes",
    )


CLAIMS = "claims"


def claim_row(agents: AgentsConfig, every: int) -> Row | None:
    """S-102-15: a WARN when [agents] claim_minutes isn't more than the launchd job's --every,
    since the gate renews its claims on its ticks and a lease no longer than their spacing can
    lapse while the session still works; None (no row) when it is more (D-9)"""
    if agents.claim_minutes > every:
        return None
    return Row(
        Status.WARN,
        CLAIMS,
        f"[agents] claim_minutes = {agents.claim_minutes} isn't more than the launchd job's --every {every}, so a"
        f" gate's claim can lapse between two ticks and another session take its issue; set claim_minutes in"
        f" {CONFIG_FILE} above {every}",
    )


SESSIONS = "sessions"


def sessions_row(agents: AgentsConfig) -> Row | None:
    """S-116-19: a WARN when [agents] mode is interactive and max_sessions is above 1, since the
    gate reads it as 1 there (spec 116, Q-3); None (no row) at 1, absent, or in headless mode (D-9)"""
    if agents.mode is Mode.HEADLESS or agents.max_sessions == 1:
        return None
    return Row(
        Status.WARN,
        SESSIONS,
        f'[agents] max_sessions = {agents.max_sessions} reads as 1 with mode = "{agents.mode}": the gate'
        f' runs more than one session at a time only in headless mode; set mode = "headless" in'
        f" {CONFIG_FILE}, or max_sessions = 1",
    )


def credit_still_names(agents: AgentsConfig, raw: Mapping[str, Any]) -> bool:
    """S-051-4: whether the removed [agents] credit alone still makes a merge name its deciders: it is
    "decider", the App writes, and no author takes its place"""
    section = raw.get("agents")
    on = isinstance(section, Mapping) and section.get("credit") == Credit.DECIDER
    return on and agents.author is None and agents.app_id is not None


def credit_row(agents: AgentsConfig, raw: Mapping[str, Any]) -> Row:
    """S-049-11: the credit row, for a repo with [agents]: whom a merge through `shipmill gh` names
    in Co-authored-by, a setting rather than a fault, so a PASS. Spec 051 folded credit into
    [agents] author; a credit still set is a row of its own (S-175-24)"""
    if agents.author is not None:
        return Row(Status.PASS, "credit", f'{DECIDER} ([agents] author = "{agents.author}", spec 051)')
    if credit_still_names(agents, raw):
        return Row(Status.PASS, "credit", f'{DECIDER} ([agents] credit = "decider", spec 049)')
    return Row(Status.PASS, "credit", "off")


def author_row(
    agents: AgentsConfig,
    logins_of: Callable[[int], Sequence[object]],
    secret_of: Callable[[int], tuple[bool, str]],
    cli: str,
) -> Row:
    """S-051-15: the author row, for a repo with [agents]: the mode, a setting rather than a
    fault, so a PASS. Assisted mode lists the logins with a stored user access token for the
    App on this host, read from the files' names alone; none stored is still a PASS, as every
    write then goes as the App, and a store it can't read is a WARN. It ends with whether the
    App's client secret, which refreshes an expired token, is beside the App's key, by one
    stat and never read: a WARN when it is missing, wider than 0600, or empty"""
    if agents.author is Author.DECIDER and agents.app_id is not None:
        secret_ok, secret = secret_of(agents.app_id)
        try:
            logins = logins_of(agents.app_id)
        except ShipmillError as exc:
            return Row(Status.WARN, "author", f"decider (spec 051); can't read the stored logins: {exc}; {secret}")
        state = Status.PASS if secret_ok else Status.WARN
        if not logins:
            return Row(
                state,
                "author",
                f"decider, 0 people authorized (spec 051): every write goes as the App until a person runs "
                f"`{cli} app-login`; {secret}",
            )
        people = "1 person" if len(logins) == 1 else f"{len(logins)} people"
        return Row(
            state,
            "author",
            f"decider, {people} authorized (spec 051): {', '.join(f'`@{x}`' for x in logins)}; {secret}",
        )
    if agents.author is Author.APP:
        return Row(Status.PASS, "author", "app, the App writes and names the decider (spec 051)")
    return Row(Status.PASS, "author", "unset (spec 051)")


IDENTITY_ROW = "identity"  # doctor's row for whom agents write to GitHub as (spec 082)


def identity_row(agents: AgentsConfig | None, repo: str | None, probe: IdentityProbe | None, cli: str) -> Row:
    """S-082-10: whom agents write to GitHub as here. With app_id, a PASS when the App's token
    reads the repo, a FAIL naming the installation page and `app-install` when it can't, and a
    WARN when it can't be checked (no key on the host, no repo, GitHub out of reach); without
    it, the recorded host or none is a PASS, and no recorded choice a WARN naming the three
    choices, or a PASS without an [agents] section (D-9)"""
    slug = repo or "<owner/name>"
    choices = "; ".join(identity_choices(slug))
    if agents is None:
        return Row(Status.PASS, IDENTITY_ROW, f"not chosen (no [agents] section); {choices}")
    app_id = agents.app_id
    if app_id is None:
        if agents.identity is WriteAs.HOST:
            return Row(Status.PASS, IDENTITY_ROW, "host: writes through shipmill gh go as the host's gh login")
        if agents.identity is WriteAs.NONE:
            return Row(Status.PASS, IDENTITY_ROW, "none: agents don't write to GitHub here")
        return Row(Status.WARN, IDENTITY_ROW, f"not chosen: a write through shipmill gh is refused; {choices}")
    if repo is None or probe is None:
        why = "no GitHub repo to read for this checkout" if repo is None else "doctor reads no GitHub here"
        return Row(Status.WARN, IDENTITY_ROW, f"the App {app_id}, unchecked: {why}")
    try:
        checked = probe(app_id, repo)
    except ShipmillError as exc:  # an open key, a refused JWT, GitHub out of reach: each names its fix
        return Row(Status.WARN, IDENTITY_ROW, f"the App {app_id}, unchecked on {repo}: {exc}")
    if checked is None:
        return Row(Status.WARN, IDENTITY_ROW, f"the App {app_id}, unchecked: its key isn't on this host")
    if checked.reads:
        return Row(Status.PASS, IDENTITY_ROW, f"the App {app_id} ({checked.slug}[bot]) can read {repo}")
    detail = (
        f"the App {app_id} can't read {repo}: {checked.problem}; install it on {repo} at {checked.page},"
        f" then run `{cli} app-install {repo}`"
    )
    return Row(Status.FAIL, IDENTITY_ROW, detail)


APP = "app"  # doctor's row for the session App's optional permissions (D-77)


def optional_permission_rows(read: SessionApp, app_id: int, repo: str) -> list[Row]:
    """D-77: a WARN per optional permission the App's installation on repo lacks, naming it and
    that the owner accepts it on the installation's page, else one PASS; sessions start either
    way, so none is a FAIL. A read that fails is a WARN (the gate's App check reports it as its
    own), and without the key on the host there is no row"""
    try:
        found = read(app_id, repo)
    except ShipmillError as exc:
        return [Row(Status.WARN, APP, f"can't check the App {app_id}'s optional permissions on {repo}: {exc}")]
    if found is None:
        return []
    notices = found.notices(repo)
    if notices:
        return [Row(Status.WARN, APP, notice) for notice in notices]
    names = ", ".join(p.named() for p in OPTIONAL_PERMISSIONS)
    return [Row(Status.PASS, APP, f"app {found.slug} on {repo} is granted the optional {names}")]


TRUST_ROW = "trust"  # D-223: whether the gate's token reads an author's permission on the repo


type TrustProbe = Callable[[int, str], TrustRead | None]


def trust_row(app_id: int, repo: str, probe: TrustProbe) -> Row | None:
    """D-223: a PASS when the gate's token reads a person's permission on the repo, so an author
    with write access whose organization membership is private, whom the App's association reads
    as NONE, is trusted; a WARN naming that person and the workaround when the read is refused
    (403 or 404), as the gate then takes them for an outsider and never reads their comments or
    issues; a WARN when it can't be checked; no row without the key on the host"""
    try:
        read = probe(app_id, repo)
    except ShipmillError as exc:
        return Row(Status.WARN, TRUST_ROW, f"can't check the App {app_id}'s read of a permission on {repo}: {exc}")
    if read is None:
        return None
    path = f"GET /repos/{repo}/collaborators/{read.login}/permission"
    if read.status == 200:
        return Row(
            Status.PASS,
            TRUST_ROW,
            f"the App {app_id} reads @{read.login}'s permission on {repo}: an author with write access is"
            " trusted whichever token reads (D-223)",
        )
    return Row(
        Status.WARN,
        TRUST_ROW,
        f"the App {app_id} can't read @{read.login}'s permission on {repo} ({path} answered {read.status}):"
        f" an author with write access whose organization membership is private, such as @{read.login}"
        f" may be, reads as an outsider to the gate, so their comments and issues are never read; add"
        f" them as a direct collaborator on {repo}, or make their organization membership public",
    )


MERGE_ROW = "merge"  # doctor's row for [agents] merge (spec 072)


_PULL_SETTINGS = "Settings > General > Pull Requests"


def merge_rows(agents: AgentsConfig, hub: Hub | None) -> list[Row]:
    """S-072-9: the merge method a pull request lands with and where it comes from, a PASS
    when the repo's settings allow it; a WARN naming the repo setting when they don't, when
    merge commits are off under "squash" (a stack's base can't take one), and when the settings
    can't be read, never a guess. Only for a repo with [agents] (D-9)"""
    method = agents.merge_method
    named = f"{method} ([agents] merge)" if agents.merge is not None else f"{method} (default, D-96)"
    if hub is None:
        return [Row(Status.WARN, MERGE_ROW, f"{named}; can't read the repo's merge settings: gh isn't installed")]
    try:
        allowed = hub.merge_methods()
    except ShipmillError as exc:
        return [Row(Status.WARN, MERGE_ROW, f"{named}; can't read the repo's merge settings: {exc}")]
    rows = []
    if method is MergeMethod.MERGE and not allowed.merge:
        detail = (
            f"{named}, but the repo doesn't allow merge commits (allow_merge_commit, {_PULL_SETTINGS}),"
            f' so every merge is refused: allow them, or set [agents] merge = "squash" in {CONFIG_FILE} (D-96)'
        )
        rows.append(Row(Status.WARN, MERGE_ROW, detail))
    if method is MergeMethod.SQUASH and not allowed.squash:
        detail = (
            f"{named}, but the repo doesn't allow squash merges (allow_squash_merge, {_PULL_SETTINGS}),"
            f' so every merge is refused: allow them, or set [agents] merge = "merge" in {CONFIG_FILE} (D-96)'
        )
        rows.append(Row(Status.WARN, MERGE_ROW, detail))
    if method is MergeMethod.SQUASH and not allowed.merge:
        detail = (
            f"{named}, but the repo doesn't allow merge commits (allow_merge_commit, {_PULL_SETTINGS}),"
            " so a stack's base lands with a squash and its child is rebased onto the default branch:"
            " allow them to land a stack's base with a merge commit (D-96)"
        )
        rows.append(Row(Status.WARN, MERGE_ROW, detail))
    return rows or [Row(Status.PASS, MERGE_ROW, named)]


def agent_as_person_row(read: PeopleReader, app_id: int, cli: str) -> Row:
    """S-012-7: a WARN naming the agent-marked items a person wrote, with the fix; a failed
    read is a WARN that says so, never a crash or a silent PASS"""
    try:
        found = read(app_id)
    except ShipmillError as exc:
        return Row(
            Status.WARN, AGENT_AS_PERSON, f"can't read the last 7 days' issues, pull requests, and comments: {exc}"
        )
    if found.urls:
        return Row(Status.WARN, AGENT_AS_PERSON, found.detail(cli))
    return Row(Status.PASS, AGENT_AS_PERSON, "no agent-marked item of the last 7 days was written by a person")
