"""The gate's GitHub App as `app-create` plans it (spec 006): its owner, visibility and name from the accounts a
person administers and the repos the gate runs for, and what GitHub's manifest flow and the review page say
of it"""

import html
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_permissions import OPTIONAL_PERMISSIONS, PERMISSIONS

# What a new App asks for: the session's table and the optional permissions (D-77), which a
# new installation accepts with the rest
ASKED = PERMISSIONS + OPTIONAL_PERMISSIONS
HOMEPAGE = "https://github.com/shipmill/shipmill"  # S-006-9: the App's page links to shipmill


@dataclass(frozen=True, slots=True)
class Account:
    login: str
    kind: str  # Organization or User, as GitHub names them

    @property
    def is_org(self) -> bool:
        return self.kind == "Organization"


@dataclass(frozen=True, slots=True)
class Plan:
    owner: Account
    public: bool
    name: str
    reason: str
    repos: tuple[str, ...]  # the gated repos, owner/name, sorted
    warnings: tuple[str, ...] = ()

    @property
    def installable(self) -> tuple[str, ...]:
        """The gated repos the App can be installed on: all of them when public"""
        return tuple(r for r in self.repos if self.public or _owner(r) == self.owner.login)

    def lines(self) -> list[str]:
        visibility = "public" if self.public else "private"
        lines = [f"plan: {self.name} under {self.owner.login}, {visibility}", f"  why: {self.reason}"]
        lines.append(f"  repos: {', '.join(self.repos) if self.repos else '(none found)'}")
        return lines + [f"warning: {w}" for w in self.warnings]


def _owner(repo: str) -> str:
    return repo.partition("/")[0]


def given_repos(repos: Sequence[str], found: Sequence[Account]) -> tuple[str, ...]:
    """S-006-3: --repos, each in an account the login administers"""
    logins = {a.login.lower() for a in found}
    for repo in repos:
        owner, _, name = repo.partition("/")
        if not owner or not name or "/" in name:
            raise ShipmillError(f"--repos takes owner/name, got {repo!r}")
        if owner.lower() not in logins:
            raise ShipmillError(f"{repo} is in {owner}, which your gh login doesn't administer")
    return tuple(sorted(set(repos), key=str.lower))


def plan(
    found: Sequence[Account],
    repos: Sequence[str],
    owner: str | None,
    public: bool | None,
    name: str | None,
) -> Plan:
    """S-006-4 to S-006-7: the App is the login's own unless --owner names an org it
    administers, and public only when a gated repo is outside the owner, since a private App
    installs on its owner alone"""
    if owner is None:
        chosen = found[0]
        reason = "your personal account (--owner picks an org you administer)"
    else:
        match = {a.login.lower(): a for a in found}.get(owner.lower())
        if match is None:
            raise ShipmillError(
                f"your gh login doesn't administer {owner}; creating an App under an org needs its owner role"
            )
        chosen, reason = match, f"{match.login}, as chosen"
    outside = [r for r in repos if _owner(r).lower() != chosen.login.lower()]
    if public is None:
        public = bool(outside)
        if outside:
            reason += f"; public, since {len(outside)} gated repo{'s are' if len(outside) > 1 else ' is'} elsewhere"
    warnings: tuple[str, ...] = ()
    if not public:
        warnings = tuple(f"a private App can't be installed on {r}, outside {chosen.login}" for r in outside)
    return Plan(chosen, public, name or default_name(chosen.login), reason, tuple(repos), warnings)


def owner_menu(found: Sequence[Account], repos: Sequence[str]) -> list[str]:
    """S-006-20: the accounts to pick the owner from, the login first as the default"""
    counts = Counter(_owner(r).lower() for r in repos)
    lines = ["Who should own the App?"]
    for index, account in enumerate(found, 1):
        kind = "personal" if not account.is_org else "org"
        n = counts.get(account.login.lower(), 0)
        gated = f", {n} gated repo{'s' if n != 1 else ''}" if n else ""
        default = " (default)" if index == 1 else ""
        lines.append(f"  {index}. {account.login} ({kind}{gated}){default}")
    return lines


def pick_owner(found: Sequence[Account], answer: str) -> str:
    """S-006-20: the menu's answer: empty for the default, else a number or a login"""
    text = answer.strip()
    if not text:
        return found[0].login
    if text.isdigit() and 1 <= int(text) <= len(found):
        return found[int(text) - 1].login
    for account in found:
        if account.login.lower() == text.lower():
            return account.login
    raise ShipmillError(f"no account {text!r} in the list; pass --owner")


def slug(name: str) -> str:
    """The slug GitHub makes of an App's name: lowercase, each run of other characters a dash"""
    return "-".join("".join(c if c.isascii() and c.isalnum() else " " for c in name.lower()).split())


def default_name(owner: str) -> str:
    """S-006-17: shipmill-<owner>; shipmill's own App is shipmill-agent, not shipmill-shipmill"""
    return "shipmill-agent" if owner.lower() == "shipmill" else f"shipmill-{owner.lower()}"


# What each permission lets the App's bot do, in the words the review page uses
WHY = {
    "contents": "push branches and merge pull requests",
    "pull_requests": "open, review, and merge pull requests",
    "issues": "comment on, label, and close issues",
    "actions": "rerun a failed release job",
    "workflows": "change files under .github/workflows/",
    "checks": "read CI results",
    "statuses": "read CI results",
    "discussions": "read discussions for product intake",
    "metadata": "read the repo's basic details (GitHub requires it)",
    "deployments": "read the environments' deployments for the report (optional: sessions start without it)",
}


def page(p: Plan, action: str, body: str) -> str:
    """S-006-18: the plan, what the App may do, and a button; nothing is sent to GitHub until
    the maintainer clicks. action and body are already HTML-escaped"""
    visibility = (
        "Public: it can be installed on any account, but only your key can act as it"
        if p.public
        else f"Private: it can be installed only on {html.escape(p.owner.login)}"
    )
    repos = "".join(f"<li>{html.escape(r)}</li>" for r in p.installable) or "<li>none yet</li>"
    rows = "".join(
        f"<tr><td>{html.escape(perm.label)}</td><td>{perm.access.value}</td><td>{html.escape(WHY[perm.key])}</td></tr>"
        for perm in ASKED
    )
    return (
        f"<h1>Create {html.escape(p.name)}</h1>"
        f"<p>shipmill will ask GitHub to create a GitHub App named <b>{html.escape(p.name)}</b> owned by "
        f"<b>{html.escape(p.owner.login)}</b>. Every field on GitHub's page is filled in for you: "
        "the name, the homepage, the permissions below, and no webhook.</p>"
        f"<p>{visibility}.</p><p>You will install it on:</p><ul>{repos}</ul>"
        "<table><tr><th align=left>Permission</th><th align=left>Access</th><th align=left>Used to</th></tr>"
        f"{rows}</table>"
        f"<form method=post action='{action}'><input type=hidden name=manifest value=\"{body}\">"
        "<p><button style='font-size:1.2em;padding:.5em 1em'>Create on GitHub</button></p></form>"
        "<p>On GitHub, click <b>Create GitHub App</b>. If GitHub first asks you to sign in or confirm your "
        "password, it loses the request and shows <i>We didn't find an App Manifest</i>: come back to this "
        "page and click the button again.</p>"
    )
