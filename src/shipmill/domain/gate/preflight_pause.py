"""#2492 (D-167): a launch preflight that refuses for a cause of the host writes a pause every tick of every
gate reads before its first GitHub read: `hooks_failed` with the plugin version whose self-test failed,
`claude_auth` keyed on a credential as spec 089's pauses are, and `github_auth` for an outage on a spec 114
bucket. A self-test that only timed out writes `hooks_timeout` instead (#3739), which also ends by
itself SLOW_FOR after it: a busy host is no broken hook. It is a record of its own, since a gate of an older
release refuses a key it doesn't know. It counts the timeouts in a row on one plugin version, and from the
SLOW_AGAIN-th on it asks the maintainer, still ending by itself: a hook that always hangs is no busy host.

#2493: a session's end writes two more, each naming that session, so the same end never writes it again:
`network` for a `network` end, which lifts as `github_auth` does, once GitHub answers; and `claude_refused`
for Claude's API 403, which lifts once one gate's probe session ends ok, a probe started at most once every
REFUSED_EVERY across the host and only after `claude auth status` passes.

These are their type and rules; `store.preflight_pauses` keeps the records"""

import datetime as dt
import enum
from collections.abc import Callable
from dataclasses import dataclass

from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.credential_pause import CredentialPause
from shipmill.domain.gate.host_pause import HostHeld, HostPause
from shipmill.domain.grammar import CREDENTIAL_NAME


class Preflight(enum.StrEnum):
    """The launch preflights whose refusal pauses the host, as their records and journal lines
    name them, and the session ends that pause it the same way (#2493)"""

    HOOKS = "hooks_failed"
    SLOW = "hooks_timeout"  # the self-test only timed out (#3739)
    CLAUDE = "claude_auth"
    GITHUB = "github_auth"
    NETWORK = "network"  # a session's network end, on the gate's bucket
    REFUSED = "claude_refused"  # Claude's API 403 for a session, on its credential


PROBE_EVERY = dt.timedelta(minutes=5)  # a github_auth or network pause asks GitHub at most this often across the host
REFUSED_EVERY = dt.timedelta(minutes=30)  # a claude_refused pause starts a probe at most this often across the host
SLOW_FOR = dt.timedelta(minutes=15)  # a hooks_timeout pause ends by itself this long after it was written
SLOW_AGAIN = 3  # this many timeouts in a row on one plugin version ask the maintainer
SLOW_AGAIN_FIX = (
    "see what loads this host; if nothing does, run shipmill doctor, which runs the same self-test and names the"
    " hook that hangs, then claude plugin update shipmill@shipmill"
)
HOOK_CAUSES = (Preflight.HOOKS, Preflight.SLOW)  # the pauses that name the plugin's version, for headless gates alone
ASKED = (Preflight.GITHUB, Preflight.NETWORK, Preflight.REFUSED)  # the pauses that record when they last asked
ANSWERED = (Preflight.GITHUB, Preflight.NETWORK)  # the pauses keyed on a bucket, which lift once GitHub answers
ENDED = (Preflight.NETWORK, Preflight.REFUSED)  # the pauses a session's end writes, naming it
PROBLEM_SHOWN = 300  # a problem is kept cut to this many characters
PLUGIN_NAMED = "shipmill@shipmill"
NETWORK_FIX = "check the host's network connection; the gates launch again by themselves once GitHub answers"
REFUSED_FIX = (
    "ask the organization's admin to enable Claude Code for this account, or give the gate another credential;"
    " a probe session lifts the pause once Claude's API accepts it"
)


def check_key(cause: Preflight, key: str | None) -> None:
    """The key a pause's cause takes, none for hooks_failed and hooks_timeout, a credential's name or a bucket's; any
    other is refused"""
    if cause in HOOK_CAUSES:
        if key is not None:
            raise ValueError(f"a {cause.value} pause is keyed on nothing")
        return
    if key is None:
        raise ValueError(f"a {cause.value} pause is keyed on its credential or bucket")
    if cause in (Preflight.CLAUDE, Preflight.REFUSED) and CREDENTIAL_NAME.fullmatch(key) is None:
        raise ValueError(f"a {cause.value} pause is keyed on login or 16 hex digits, got {key!r}")
    if cause in ANSWERED:
        Bucket(key)


@dataclass(frozen=True, slots=True)
class PreflightPause:
    """A preflight's pause of the host: its cause, what it is keyed on (none for hooks_failed and
    hooks_timeout, the credential's id for claude_auth, the bucket's name for github_auth), when and
    by which gate's repo it was written, the preflight's problem and fix, for the first two the plugin
    version whose self-test failed, for github_auth, network, and claude_refused when it was last
    asked, and when it lifted, None while it holds. A network or claude_refused pause names the
    session whose end wrote it (#2493), and a claude_refused one the repo of the gate whose next
    session probes it, None while no gate does. A hooks_timeout one counts the timeouts in a row on its
    plugin version up to it, 0 once a self-test passed since. It never holds a token: a credential is named by
    its hash"""

    cause: Preflight
    key: str | None
    at: dt.datetime
    repo: str
    problem: str
    fix: str
    version: str | None = None
    checked: dt.datetime | None = None
    lifted: dt.datetime | None = None
    session: str | None = None
    probe: str | None = None
    timeouts: int = 0

    def __post_init__(self) -> None:
        check_key(self.cause, self.key)
        if (self.version is None) is (self.cause in HOOK_CAUSES):
            raise ValueError("only a hooks_failed or hooks_timeout pause names the plugin version, and it must")
        if self.checked is not None and self.cause not in ASKED:
            raise ValueError("only a github_auth, network, or claude_refused pause records when it last asked")
        if (self.session is None) is (self.cause in ENDED):
            raise ValueError("a network or claude_refused pause names the session whose end wrote it, the others none")
        if self.probe is not None and self.cause is not Preflight.REFUSED:
            raise ValueError("only a claude_refused pause names the gate that probes it")
        if self.timeouts < 0 or (self.timeouts and self.cause is not Preflight.SLOW):
            raise ValueError("only a hooks_timeout pause counts timeouts, and never below 0")
        if not self.repo or not self.problem or not self.fix:
            raise ValueError("a preflight's pause names the gate's repo, the problem, and its fix")
        if self.at.tzinfo is None:
            raise ValueError("at must carry its offset")

    @property
    def holds(self) -> bool:
        return self.lifted is None

    def ends_at(self) -> dt.datetime | None:
        """When a hooks_timeout pause ends by itself; None for the others, which wait for what lifts them"""
        return self.at + SLOW_FOR if self.cause is Preflight.SLOW else None

    def holds_at(self, now: dt.datetime) -> bool:
        """Whether it holds a gate at now: not lifted, and not past its own end"""
        ends = self.ends_at()
        return self.holds and (ends is None or now < ends)

    @property
    def asks_maintainer(self) -> bool:
        """Whether the self-test timed out so often in a row that a busy host no longer explains it"""
        return self.timeouts >= SLOW_AGAIN

    @property
    def shown_fix(self) -> str:
        return SLOW_AGAIN_FIX if self.asks_maintainer else self.fix

    @property
    def bucket(self) -> Bucket | None:
        return Bucket(self.key) if self.cause in ANSWERED and self.key is not None else None

    def probing(self, repo: str | None, now: dt.datetime) -> bool:
        """A claude_refused pause whose probe is the gate of repo, until its next ask is due"""
        return self.probe is not None and self.probe == repo and now < self.asks_at()

    def record(self) -> dict[str, str | int]:
        found: dict[str, str | int] = {
            "cause": self.cause.value,
            "at": self.at.isoformat(),
            "repo": self.repo,
            "problem": self.problem,
            "fix": self.fix,
        }
        if self.version is not None:
            found["version"] = self.version
        if self.checked is not None:
            found["checked"] = self.checked.isoformat()
        if self.lifted is not None:
            found["lifted"] = self.lifted.isoformat()
        if self.session is not None:
            found["session"] = self.session
        if self.probe is not None:
            found["probe"] = self.probe
        if self.cause is Preflight.SLOW:
            found["timeouts"] = self.timeouts
        return found

    def asks_at(self) -> dt.datetime:
        """When a github_auth or network pause asks GitHub next, PROBE_EVERY after it last did,
        or after it was written; a claude_refused one starts its next probe REFUSED_EVERY after"""
        every = REFUSED_EVERY if self.cause is Preflight.REFUSED else PROBE_EVERY
        return (self.checked or self.at) + every

    def until(self) -> str:
        """What lifts it, as its PAUSED line and doctor name it"""
        if self.cause is Preflight.HOOKS:
            return (
                f"the installed {PLUGIN_NAMED} is no longer {self.version}, and the next launch tests its hooks again"
            )
        ends = self.ends_at()
        if ends is not None:
            return (
                f"it ends by itself at {ends.isoformat(timespec='minutes')}, or once the installed {PLUGIN_NAMED} is no"
                f" longer {self.version}, and the next launch tests its hooks again"
            )
        if self.cause is Preflight.CLAUDE:
            return "claude auth status passes with this credential, asked by each tick"
        when = self.asks_at().isoformat(timespec="minutes")
        if self.cause is Preflight.REFUSED:
            probe = "" if self.probe is None else f", the gate of {self.probe} probing now"
            return (
                "one probe session ends ok, started by one gate once claude auth status passes,"
                f" at most once every 30 minutes across the host, next at {when}{probe}"
            )
        probe = "gh api repos/<repo> as the host's login" if self.key == "host" else "the App check's GET /app"
        return f"GitHub answers {probe}, asked at most once every 5 minutes across the host, next at {when}"

    def reason(self) -> str:
        """The PAUSED reason: the cause, the problem, the gate that found it, what lifts it, and
        the fix after "fix: " """
        scope = "" if self.cause in HOOK_CAUSES else " on this credential"
        if self.cause in ANSWERED:
            scope = f" on {self.key}"
        found = self.at.isoformat(timespec="minutes")
        if self.asks_maintainer:
            found += f", timed out {self.timeouts} times in a row"
        return (
            f"{self.cause.value}: {self.problem} (found by the gate of {self.repo} at {found}); no gate on this host"
            f"{scope} starts a session or reads GitHub until {self.until()}; fix: {self.shown_fix}"
        )

    def held(self) -> HostHeld:
        return HostHeld(self.reason(), self.shown_fix)


def kept_out(found: PreflightPause | None, pause: PreflightPause) -> bool:
    """Whether found keeps pause from being written: found holds; or pause is a session's end
    (#2493) and found, lifted, was written by the same session or lifted at or after that end,
    whichever session it names, since each tick reads its gate's last end again until the next
    launch, and two gates on one bucket would otherwise pause it anew for each other for ever"""
    if found is None:
        return False
    if found.holds_at(pause.at):
        return True
    if pause.session is None:
        return False
    return found.session == pause.session or (found.lifted is not None and found.lifted >= pause.at)


def network_pause(bucket: Bucket, session: str, ended: dt.datetime, repo: str) -> PreflightPause:
    """#2493: the pause a session's network end writes on the gate's bucket"""
    problem = f"a network failure stopped session {session}"
    return PreflightPause(Preflight.NETWORK, bucket.name, ended, repo, problem, NETWORK_FIX, session=session)


def refused_pause(credential: str, session: str, ended: dt.datetime, repo: str) -> PreflightPause:
    """#2493: the pause a session Claude's API refused with a 403 writes on its credential"""
    problem = f"Claude's API refused session {session} (403)"
    return PreflightPause(Preflight.REFUSED, credential, ended, repo, problem, REFUSED_FIX, session=session)


@dataclass(frozen=True, slots=True)
class PreflightReads:
    """What a preflight's pause of Claude Code lifts on: version, the version of the user- or
    managed-scope install a session in the gate's checkout would load (a local read; None when
    a project or local install applies, none does, or it can't be read); auth, whether `claude
    auth status` passes with the gate's credential. None asks nothing, and the pause holds"""

    version: Callable[[], str | None]
    auth: Callable[[], bool] | None = None


@dataclass(frozen=True, slots=True)
class LiveNoted:
    """S-116-13: the pauses the ends of gate.json's live launches wrote on the tick that recorded
    them, which a dry run didn't write: each credential's (spec 089), and the host's or the
    bucket's (spec 095, spec 114)"""

    credentials: tuple[tuple[str, CredentialPause], ...] = ()
    host: HostPause | None = None
    ended: tuple[PreflightPause, ...] = ()  # #2493: the network and claude_refused pauses written

    def credential(self, named: str) -> CredentialPause | None:
        """The pause a live launch's end wrote for the credential named, the last one written"""
        found = [pause for credential, pause in self.credentials if credential == named]
        return found[-1] if found else None
