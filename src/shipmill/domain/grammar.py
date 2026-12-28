"""Spec 166, M-2 and R-7: the grammar of the short texts `domain` reads, each a pattern matched
whole: an item's reference, an owner/name, a goal's and a non-goal's id, a login, a commit's SHA,
GitHub's time stamp, a marker key's whole number, time and date, a config upgrade's id, and the
label registry's color, config section and key, spec number and placeholder, the texts the gate's
records key by, and a goal plan's lines. The few other `domain`
modules that import `re` each read one kind of text (`tests/test_v2_imports.py`, RE_ALLOWED);
`model.py` imports each of the older ones back, but the label registry's, which `domain.items.label_registry` reads.
"""

import datetime as dt
import re
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError

type Pattern = re.Pattern[str]
type Match = re.Match[str]

# A number of a person's text, 18 digits at most, so it reads as an int (Python refuses one past
# 4,300 digits) and fits SQLite's 64-bit INTEGER; a longer one is off the grammar
NUMBER = r"[1-9]\d{0,17}"
LARGEST = 10**18 - 1  # the last number NUMBER reads, so a writer refuses what a reader would
REF = re.compile(rf"(?P<repo>[\w.-]+/[\w.-]+)#(?P<number>{NUMBER})")

REPO = re.compile(r"[\w.-]+/[\w.-]+")  # S-153-1: an owner/name in REF's grammar
_SEGMENT = re.compile(r"[A-Za-z0-9._-]+")  # the characters GitHub allows in an owner or a repo name


def plain_part(part: str) -> bool:
    """One plain folder name: GitHub's characters, never `.` or `..`"""
    return part not in {".", ".."} and _SEGMENT.fullmatch(part) is not None


def is_plain_repo(repo: str) -> bool:
    """repo is owner/name by `app.repo_name`'s rule, each part a plain name by the cache's rule
    (#3178: the model's, so `agents` reads it without importing `app`)"""
    owner, slash, name = repo.partition("/")
    return bool(owner and slash and name) and "/" not in name and plain_part(owner) and plain_part(name)


HOME_REF = re.compile(rf"#(?P<number>{NUMBER})")
HOME_REFS = re.compile(rf"(?:#{NUMBER}(?: #{NUMBER})*)?")  # a row that lists `#N` alone, or nothing
# S-161-27: a goal of a repo's direction as an item, `owner/name G-n`, or with a home `G-n`
GOAL_REF = re.compile(rf"(?P<repo>[\w.-]+/[\w.-]+) (?P<goal>G-{NUMBER})")
HOME_GOAL = re.compile(rf"G-{NUMBER}")
GOAL_ID = re.compile(rf"G-{NUMBER}")
NON_GOAL_ID = re.compile(rf"N-{NUMBER}")  # #2924: a non-goal of the direction, as a Won't fix names it
# A login is GitHub's fact, so its shape is checked loosely: today's sign-up grammar refuses
# what GitHub still serves (a legacy login's trailing hyphen or `--`, an Enterprise Managed
# User's `<handle>_<shortcode>`, #2926). 1 to 39 characters, a Bot's with `[bot]`, and none
# that a login never holds: whitespace, a control character, `@`, `/`, or a bracket
PERSON = re.compile(r"[^\s\x00-\x1f\x7f@/\[\]]{1,39}")  # a person's login: LOGIN without a Bot's [bot]
LOGIN = re.compile(PERSON.pattern + r"(?:\[bot\])?")
# A login read in prose, a bare @login or a legacy relay's `Decision by @login`: by a login's own
# characters, a legacy login's trailing or doubled '-' and a managed user's '_' included (#2926),
# since LOGIN's loose class would take the punctuation after it (#2934)
MENTIONED = r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}"
# A login mentioned bare: not inside a word, an email, a path, or a mention's own text, nor an App's
BARE_MENTION = re.compile(rf"(?<![A-Za-z0-9_`@/.+-])@(?P<login>{MENTIONED})(?![A-Za-z0-9_-])(?!\[bot\])")
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)", re.DOTALL)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)

# The legacy relay's first line (needs-decision.md before spec 160), the login bare or in a code
# span (D-61), its groups named `bare` and `span`: `ops.text_write`'s guard refuses a comment opening
# with it, never a reader
DECISION_BY_NAMED = re.compile(
    r"Decision by (?:@(?P<bare>" + MENTIONED + r")(?=$|\s|[,;:)]|[.!?](?:\s|$))"
    r"|`@(?P<span>" + LOGIN.pattern + r")`(?![\w`-]))"
)

SHA = re.compile(r"[0-9a-f]{40}")
ASK_HASH = re.compile(r"[0-9a-f]{64}")  # S-160-18: the SHA-256 of an ask a question names
COMMIT_OID = re.compile(r"[0-9a-f]{4,40}")  # a commit's object id, abbreviated or whole
UPGRADE_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")  # a config upgrade's id (D-30)
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)")
COMMENT_ID = re.compile(NUMBER)  # a comment's databaseId
# A marker key's whole number, time to the second in UTC, and date (spec 160, `domain.marks.codec`)
WHOLE = re.compile(rf"0|{NUMBER}")
TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
CHECK_TIME = re.compile(  # a check's, a comment's or a commit's time as GitHub writes one (#962)
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})"
)
PROTECTED_AREA = re.compile(r"- `([^`]*)`: (\S.*)")  # a REVIEW.md's Protected areas item
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# The label registry's (spec 128, `domain.items.label_registry`): a label's color, the config section and
# key that name a label, a spec's number, and the one placeholder of a prefix's description
LABEL_COLOR = re.compile(r"[0-9a-f]{6}")
CONFIG_SECTION = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*")
CONFIG_KEY = re.compile(r"[a-z][a-z0-9_]*")
SPEC_NUMBER = re.compile(r"[0-9]{3}")
LABEL_PLACEHOLDER = re.compile(r"\{[^}]*\}")
# The gate's records (spec 169, `domain.gate.gate_records`): a subject's hand in handed.json, `<kind> #<N>`; a
# waited item as its waits names it, stricter than REF (S-153-8: it keeps refusing what it refused, and
# its owner/name is safe inside a query); a worktree's head, a SHA-1 or a SHA-256 in full; a refused
# key as tick.json names it, `[agents] plugin_update`
SUBJECT_KEY = re.compile(r"[A-Z][A-Z_]*(?: [A-Z][A-Z_]*)? #\d+")
WAITED_REPO = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9._-]+"
WAITED = re.compile(rf"({WAITED_REPO})#([1-9]\d*)")
WAITED_NAME = re.compile(WAITED_REPO)
# #914: a pull request's author as GraphQL prints it, an Enterprise Managed User's login with its
# _shortcode too (octocat_acme); never a "/", so only a Bot's reads as app/<slug>
AUTHOR = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_-]*[A-Za-z0-9])?")
# The line a tier 6 read prints for an issue its reconciliation found patched wrong (S-103-21)
PATCH_DRIFT = re.compile(r"^tier 6 patch drift: #(\d+) ")
FULL_OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
REFUSAL_KEY = re.compile(r"(\[[^\]\s]+\]) (\S+)")
# A GitHub budget's bucket (spec 114, `domain.gate.bucket`), and the reads of the gate's journals (specs 113
# and 129): a span back from now, an origin on GitHub, a host's name (no space and no slash, so never a
# path), and a row's name in `states`, a triage state or a tier 6 kind, never an item's text
BUCKET = re.compile(r"host|app-[1-9][0-9]*-[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?")  # EMU owners carry `_`
SPAN = re.compile(r"([1-9][0-9]*)([hd])")  # ASCII digits alone: \d takes `1\u0660d` as 10 days
GITHUB_ORIGIN = re.compile(r"(?:^|[/@.])github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$")
HOST_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}")
KIND_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
# The watch's row (spec 169, `domain.gate.watch_row`): the triage state an ISSUES row's detail starts with
TRIAGE_STATE = re.compile(r"[A-Z][A-Z_]*")
# The triage read's (spec 169, `domain.items.triage_text` and `domain.items.triage_patch`): a spec file an
# issue's body names (spec 053), a link to it too, a longer word around it not; a spec's title and
# status lines, as specs.py reads them; and the notes of the read's own states, whose times and
# numbers --patch keeps: a check that waits (spec 133), a veto window's end, an item's number, and
# a held project's head
SPEC_FILE = re.compile(r"(?<![\w.-])docs/specs/\d{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md(?![\w-]|\.\w)")
# A line typed in a pull request's body that counts for nothing since spec 160: `Spec for #N`, whose pair
# `spec open` writes, its repo and number read by `spec adopt`, and `Part of #N`, whose pair `pr open --part-of`
# writes
TYPED_SPEC_FOR = re.compile(r"^\s*(?:[-*]\s+)?Spec for\s+([\w.-]+/[\w.-]+)?#([0-9]+)\b")
TYPED_PART_OF = re.compile(r"^\s*(?:[-*]\s+)?Part of:?\s+(?:[\w.-]+/[\w.-]+)?#[0-9]+\b", re.IGNORECASE)
SPEC_TITLE = re.compile(r"^# S-\d{3,}: \S")
SPEC_STATUS = re.compile(r"^status: (\S+)$")
CHECK_WAITS_UNTIL = re.compile(r"check waits until (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)(?: |$)")
WINDOW_UNTIL = re.compile(r"veto window of #\d+ until (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)")
NAMED_NUMBER = re.compile(r"#(\d+)")
HELD_HEAD = re.compile(r"\Aproject #(\d+) held\Z")
# A start record (spec 130, `domain.gate.start_record`): the item a hold is on, the pull request of a stack's
# base, and the number of the issue the record is of
HOLD_ITEM = re.compile(r"(?P<repo>[\w.-]+/[\w.-]+)#(?P<number>[1-9]\d*)")
HOLD_PULL = re.compile(r"#(?P<number>[1-9]\d*)")
START_NUMBER = re.compile(r"[1-9]\d*")
# The start predicate (`domain.gate.start`): a head branch a `Stack on:` line may name, a ref-safe token with
# no `..`, `//`, `@{`, leading `-` or `/`; a state note that lists the item's linked pull requests and nothing
# else (`#P:open #Q:merged(part)`, `#P:draft(needs-decision)`, #3119, #3131), its first open one, and the App's
# drafts it lists, with whether one waits on a decision
STACK_BRANCH = re.compile(r"(?!-)(?!/)(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]+")
_LISTED = r"#[1-9]\d*:[a-z_]+(?:\((?:part|needs-decision)\))?"
PULL_LIST = re.compile(rf"{_LISTED}(?: {_LISTED})*")
OPEN_LISTED = re.compile(r"#(?P<number>[1-9]\d*):open\b")
DRAFT_LISTED = re.compile(r"#(?P<number>[1-9]\d*):draft\b(?P<asks>\(needs-decision\))?")
# A state note's waits (`domain.gate.triage_line.note_waits`): an open or draft pull request of an issue in
# progress, and an item a blocked one waits on with its state
NOTE_PULL = re.compile(r"(?<![\w/])#(\d+):(?:open|draft)\b")
NOTE_WAIT = re.compile(r"(?P<ref>[\w.-]+/[\w.-]+#\d+):(?P<state>\w+)")
# The merge gate's checks (`domain.gate.check_entries`): the run and the job an Actions URL names, `page` the
# run's own URL, and the check run another app's URL names, as a `repairs=` URL names a base's failed run
WORKFLOW_RUN_URL = re.compile(
    r"(?P<page>https://[^/]+/[^/]+/[^/]+/actions/runs/(?P<run>[0-9]+))(?:/job/(?P<job>[0-9]+)|/attempts/[0-9]+)?/?"
)
CHECK_RUN_URL = re.compile(r"https://[^/]+/[^/]+/[^/]+/runs/([0-9]+)/?")
# github-pr-triage's local branches for pull request #N, which have no upstream (#1207, `domain.gate.worktrees`);
# at most 9 digits, as GitHub refuses the whole read for a number GraphQL's Int can't hold. Since #2875 a branch
# carries the first 8 characters of its session's id, `land-<N>-<session8>`, so no two sessions fetch into one;
# the old names still read, for worktrees left before it
_PULL = "[1-9][0-9]{0,8}"
PULL_BRANCH = re.compile(
    rf"review-(?P<review>{_PULL})(?:-.+)?|push-(?P<push>{_PULL})|land-(?P<land>{_PULL})(?:-[0-9a-f]{{8}})?"
)
# The watch's tiers 1 to 3 (spec 169, `domain.gate.watch_tiers`): the run a workflow run's URL names, a version
# tag (never a moving major one such as v0), a release's work branch, land.WORK_PREFIX and a version tag, a
# commit as base_red.py prints it, and a pull request or an issue as a row lists it
RUN_ID = re.compile(r"/actions/runs/(\d+)(?:/|$)")
VERSION_TAG = re.compile(r"^v\d+\.\d+")
WORK_BRANCH = re.compile(r"^refs/heads/(shipmill/v\d+\.\d+\S*)$")
SHORT_OID = re.compile(r"[0-9a-f]{7,64}")
LISTED_NUMBER = re.compile(r"#(\d+)")
# The watch's other rows (spec 169 slice 19, `domain.gate.watch_release`, `watch_operate` and `watch_host`): a
# release's tag as the marketplace names it, and any of shipmill's (version.PATTERN); an environment's
# name; the incident a postmortem names, `owner/repo#N`, the issue's URL, or `#N` for the repo itself, one
# a line
RELEASE_REF = re.compile(r"^v\d+\.\d+\.\d+$")
RELEASE_TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?(?:\.dev(\d+))?")
ENVIRONMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
POSTMORTEM_NAMES = re.compile(
    r"^Incident:[ \t]*(?:https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)|([\w.-]+/[\w.-]+)?#(\d+))[ \t]*$",
    re.MULTILINE,
)
# The gate's log on this host: a decision's line (QUIET, LAUNCH, SESSION_DEAD, ..., or an error; PYPI_WAIT
# too, from a release before D-164) and the UTC time it starts with since spec 113; the fixes the gate
# writes for a refused token or key file (gate.credential's fixes, specs 035 and
# 100) and for a session's own log, and a log's path
GATE_DECISION = re.compile(r"^(?:[A-Z][A-Z_]*|error): ")
GATE_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00 ")
TOKEN_REJECTED = re.compile(
    r"the token in (?P<path>.+) was not accepted; run claude setup-token and save it to (?P=path)"
)
KEY_REJECTED = re.compile(
    r"the key in (?P<path>.+) was not accepted; create a Console API key and save it to (?P=path)"
)
# Every CLAUDE_AUTH fix a token file brings, TOKEN_REJECTED's among them
TOKEN_FIX = re.compile(
    rf"(?:{TOKEN_REJECTED.pattern}|run claude setup-token and save the token to .+|chmod 600 .+"
    r"|chown \d+ .+, or save a new token there with claude setup-token|create .+, or drop --claude-token)"
)
# A credential as its pause's file is named (spec 089): the login, or 16 hex digits of its file's SHA-256
CREDENTIAL_NAME = re.compile(r"login|[0-9a-f]{16}")
# A usage window's line of `claude -p "/usage"` (spec 089)
USAGE_WINDOW = re.compile(r"^\s*Current ([^:\n]+): (\d+(?:\.\d+)?)% used\b", re.MULTILINE)
SESSION_LOG_FIX = re.compile(r"tail -n 20 \S+\.log|claude logs [\w-]+")
LOG_PATH = re.compile(r"\S+\.log")
# launchd's: `launchctl print`'s state and last exit code of a job, the characters a gate job's label
# replaces (launchd.label), and the owner/name its arguments run the gate for
LAUNCHD_STATE = re.compile(r"^\tstate = (.+)$", re.MULTILINE)
LAST_EXIT = re.compile(r"^\tlast exit code = (.+)$", re.MULTILINE)
LABEL_UNSAFE = re.compile(r"[^a-z0-9.-]")
GATE_JOB_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+")
# What the host answers: `shipmill --version` (S-031-25), and the folders of uv's cache that hold uvx's
# environments
CLI_VERSION = re.compile(r"shipmill (\d+\.\d+\.\d+)")
UV_CACHE_ENVS = re.compile(r"archive-v\d+|environments-v\d+")
# gh's line for a read GitHub refuses: a deployments read of an App without deployments: read (#973), only
# that 403; and a jobs read it refuses the token (403) or doesn't show it (404)
NO_INTEGRATION_ACCESS = re.compile(r"\bResource not accessible by integration \(HTTP 403\)")
JOBS_UNREADABLE = re.compile(r"\(HTTP 40[34]\)")
# An item as `script chains impact --json` names it, and the item an error of that walk names (specs 041 and 086)
CHAIN_REF = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)#[1-9]\d*$")
NAMED_REF = re.compile(r"(?<![\w.-])[\w.-]+/[\w.-]+#[1-9]\d*\b")
# The alias of a subject in the watch's GraphQL read of the handed subjects (#2085)
SUBJECT_ALIAS = re.compile(r"h\d+")

# A headless session's log (specs 048, 089, 095, 100 and 138; `domain.gate.session_log`, `session_command` and
# `session_end`): the commands its Bash calls run, and what Claude Code, its API, git and gh print
# S-095-9: what a Bash command runs, read without a shell: a heredoc's body, and quoted text,
# are no command (`git commit -m "fix; gh ..."`); each part between ; & | ( ` { and new lines
# is one, and a part runs gh or shipmill gh when, after VAR=value assignments, `env` with its
# options and assignments, and `timeout` with its options and duration, it starts with gh by its
# name or path, shipmill gh, or uvx [its options, --from with its package] shipmill[==pin] gh
HEREDOC = re.compile(r"(?<!<)<<-?(?!<)\s*(['\"]?)([A-Za-z_][\w.-]*)\1")
QUOTED = re.compile(r""""(?:[^"\\]|\\.)*"|'[^']*'""", re.DOTALL)
COMMAND_PARTS = re.compile(r"&&|\|\||[;&|\n(`{]")
ASSIGNED = r"[A-Za-z_]\w*=\S*\s+"
GITHUB_CALL = re.compile(
    rf"\s*(?:(?:then|do|else|!)\s+)?(?:{ASSIGNED})*"
    rf"(?:env(?:\s+-\S+)*\s+(?:{ASSIGNED})*|timeout(?:\s+(?:-[sk]\s+\S+|-\S+))*\s+\d\S*\s+(?:{ASSIGNED})*)*"
    r"(?:(?:\S*/)?uvx\s+(?:--from\s+\S+\s+|-\S+\s+)*)?(?:(?:\S*/)?shipmill(?:[=@]\S*)?\s+)?(?:\S*/)?gh(?:\s|$)"
)
# Spec 138 (S-138-3): a part that runs shipmill gh, plain or through uvx, as GITHUB_CALL reads one
SHIPMILL_GH = re.compile(
    rf"\s*(?:(?:then|do|else|!)\s+)?(?:{ASSIGNED})*"
    rf"(?:env(?:\s+-\S+)*\s+(?:{ASSIGNED})*|timeout(?:\s+(?:-[sk]\s+\S+|-\S+))*\s+\d\S*\s+(?:{ASSIGNED})*)*"
    r"(?:(?:\S*/)?uvx\s+(?:--from\s+\S+\s+|-\S+\s+)*)?(?:\S*/)?shipmill(?:[=@]\S*)?\s+gh(?:\s|$)"
)
HELD_QUOTE = re.compile(r"\x00(\d+)\x00")  # a quoted word set aside while a command is split
ITEM_URL = re.compile(r"https?://github\.com/([^/\s]+/[^/\s]+)/(?:issues|pull)/([1-9]\d*)", re.IGNORECASE)
REPO_NAMED = re.compile(r"(?:https?://)?(?:github\.com/)?([^/\s]+/[^/\s]+?)(?:\.git)?/?")
NETWORK = re.compile(
    r"Could not resolve host|Temporary failure in name resolution|Connection refused|Connection reset by peer"
    r"|Network is unreachable|error connecting to|connection timed out|TLS handshake timeout",
    re.IGNORECASE,
)
# #3719: Claude Code's own error when the network keeps it from Claude's API, read nowhere else, so the ENOTFOUND
# of a project's own command never counts
CLAUDE_UNREACHED = re.compile(rf"{NETWORK.pattern}|\bENOTFOUND\b|Can['\u2019]t reach the API server", re.IGNORECASE)
# #2493 (D-183): a part that runs git, gh, or shipmill (plain or through uvx), read as GITHUB_CALL
# reads one: the calls whose network failure is the host's, never a project's own command's output;
# a git part counts only when its subcommand talks to a remote (git_remote)
NETWORK_CALL = re.compile(
    rf"\s*(?:(?:then|do|else|!)\s+)?(?:{ASSIGNED})*"
    rf"(?:env(?:\s+-\S+)*\s+(?:{ASSIGNED})*|timeout(?:\s+(?:-[sk]\s+\S+|-\S+))*\s+\d\S*\s+(?:{ASSIGNED})*)*"
    r"(?:(?:\S*/)?uvx\s+(?:--from\s+\S+\s+|-\S+\s+)*)?(?:\S*/)?(?P<program>git|gh|shipmill(?:[=@]\S*)?)(?:\s|$)"
)
# #2668: git's own remote failure, a line git or ssh prints itself (fatal:, error:, ssh:) that names
# a network failure; a hook's output inside a push or pull prints its lines otherwise, so a refused
# connection in its test run is the project's; the prefix is git's and ssh's own lowercase, so a
# hook's ERROR:root: log line isn't one
GIT_NETWORK = re.compile(
    rf"^(?-i:fatal|error|ssh):.*(?:{NETWORK.pattern}|Failed to connect to|Couldn't connect to server)",
    re.IGNORECASE | re.MULTILINE,
)
PART_RESIDUE = re.compile(r"[\s\d<>&)}]*")  # what a redirection like 2>&1, or a closing ) or }, leaves of a part
# what Claude Code prints when it can't authenticate; a session whose log holds one ended dead (#500)
AUTH_FAILURE = re.compile(
    r"Failed to authenticate|OAuth (?:session|token) (?:has )?expired|Invalid API key|authentication_error"
    r"|Please run /login",
    re.IGNORECASE,
)
# spec 100 (S-100-13): what the API answers a Console API key whose credit ran out; a session
# whose log holds it ended limit, as on a usage limit
CREDIT_EXHAUSTED = re.compile(r"credit balance is too low", re.IGNORECASE)
# #2493: what Claude's API answers an account it refuses, such as an organization that disabled
# Claude Code's access, on stderr or in a failed result; the session ended auth and pauses the host
CLAUDE_REFUSED = re.compile(r"API Error: 403\b|organization has disabled Claude", re.IGNORECASE)
# Spec 095 (S-095-1): what a failed tool result reads when an outside cause stopped the session
GITHUB_LIMITED = re.compile(
    # spec 114 (S-114-5): the budget's refusal, github_budget.Refusal.line, is GitHub's limit too
    r"API rate limit (?:already )?exceeded|secondary rate limit|budget of \S+ is at its \w+ reserve",
    re.IGNORECASE,
)
# S-155-12: shipmill's own refusals of a call, forge.budget's GH_SPENT and BudgetHold.line
GITHUB_SPENT = re.compile(
    rf"GitHub's (?P<resource>core|graphql) (?:limit|budget) of (?P<bucket>{BUCKET.pattern}) "
    r"is (?:spent|at its \w+ reserve) until (?P<until>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d)"
)
DISK_FULL = re.compile(r"No space left on device")
# A tool call Claude Code refused, as its result reads, and a character no printed line holds
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
UNSHOWN = re.compile(r"[\x00-\x1f\x7f-\x9f]")  # C0, DEL and C1: a comment's escape sequence never reaches the terminal
DENIED = re.compile(r"Permission for this tool use was denied|Permission to use \S+ has been denied")

# What the watch reads of an intake row's note (D-114, spec 106): the plan's items with
# another parent, the plan that replaced one, and the issue a note names
ANOTHER_PARENT = re.compile(r"(?:^|; )another parent: (#[1-9]\d*(?:, #[1-9]\d*)*)(?:; |$)")
REPLACED_BY = re.compile(r"by #([1-9]\d*)")
# git cat-file -e's error for a path its ref lacks (LC_ALL=C); any other failure is a failure
GIT_ABSENT = re.compile(r"^fatal: path '[^']*' (?:does not exist|exists on disk, but not) in '")
# A checkout's workflow files: one that calls shipmill's operate, one with a schedule, a release caller,
# and pyproject.toml's [project] table and name
OPERATE_USES = re.compile(
    r"^\s*(?:-\s*)?uses:\s*[\"']?(?:[\w.-]+/[\w.-]+/\.github/workflows/operate\.ya?ml@|\./\.github/workflows/operate\.ya?ml)",
    re.MULTILINE,
)
SCHEDULE_KEY = re.compile(r"^\s*schedule:", re.MULTILINE)
CALLS_RELEASE = re.compile(r"shipmill|release-lanes|\./\.github/workflows/prepare\.yml")
PROJECT_TABLE = re.compile(r"^\[project\]\s*$(.*?)(?=^\[|\Z)", re.MULTILINE | re.DOTALL)
PROJECT_NAME = re.compile(r'^name\s*=\s*"([^"]+)"', re.MULTILINE)
# owner/name, as github-ship-watch's fleet.py checks it: a name isn't only dots (R-7)
OWNER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/(?!\.+$)[A-Za-z0-9._-]+$")
# The weekly measures' texts (specs 078, 109 and 119): a stable release's tag, `shipmill operate`'s
# comment on a restored incident, the marks of a pull request Claude Code made (its body's footer, a
# commit's trailers), a co-author's email, one git trailer, and the blank lines between paragraphs
STABLE_TAG = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
HEALTHY_AGAIN = re.compile(r"^\S+ is healthy again on ")
CLAUDE_FOOTER = re.compile(r"Generated with \[Claude Code\]", re.IGNORECASE)
CLAUDE_CO_AUTHOR = re.compile(r"^Co-Authored-By: Claude\b", re.IGNORECASE | re.MULTILINE)
CLAUDE_SESSION = re.compile(r"^Claude-Session:", re.IGNORECASE | re.MULTILINE)
CO_AUTHOR_EMAIL = re.compile(r"^co-authored-by:.*<([^<>\s]+)>\s*$", re.IGNORECASE | re.MULTILINE)
TRAILER_LINE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9-]*):[ \t]*(.*?)\s*$")
WRITTEN_TRAILER = re.compile(r"[A-Za-z0-9-]+: .+")  # a trailer's line as git and shipmill write it
PARAGRAPH_BREAK = re.compile(r"\n(?:[ \t]*\n)+")
# The id a change's `Shipmill-Session:` line names, a lowercase UUID (spec 119)
SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# The id a review's writer goes by, and a commit's line that names its session, the key in any case (S-118-7)
REVIEW_WRITER = re.compile(r"[a-z0-9-]{1,64}")
SESSION_TRAILER = re.compile(r"shipmill-session:[ \t]*([A-Za-z0-9-]{1,64})", re.IGNORECASE)
# A `Files:` line of a verdict (spec 085), and a path it or a plan names in backticks
FILES_LINE = re.compile(r"^[ \t]*(?:[-*+][ \t]+)?Files:(?P<paths>.*)$")
BACKTICKED = re.compile(r"`([^`]+)`")
FILES_WORD = re.compile(r"^\s*(?:[-*+]\s+)?Files:", re.IGNORECASE)  # such a line of a plan, in any case
# A CVE's or a GitHub advisory's id (D-104), whose three groups use GitHub's 32 letters and digits
ADVISORY = re.compile(r"\b(?:CVE-\d{4}-\d{4,}|GHSA(?:-[23456789cfghjmpqrvwx]{4}){3})\b", re.IGNORECASE)
# The merge gate's (spec 171 slice 5): the issue an agent's branch names, `<prefix>/<N>-<slug>` (D-91, #1943),
# and a Dependabot alert written as #N, which GitHub reads as the issue of that number (#1321), alone or in
# a list: `Dependabot alerts #N, #M and #K`
BRANCH_ISSUE = re.compile(r"[A-Za-z0-9._-]+/([1-9][0-9]*)-[A-Za-z0-9._-]+")
DEPENDABOT = re.compile(
    r"\bdependabot(?:\s+alerts?)?:?\s+#[0-9]+\b(?:\s*(?:,\s*(?:and\s+)?|and\s+|&\s*)#[0-9]+\b)*", re.IGNORECASE
)
# The weekly retro's texts (specs 027, 030 and 058): a comment's id at the end of its url, the line
# GitHub's Revert button writes in a revert's body, the quality bar's ids in a plan's `Serves:`, and
# a spec's file name, its `serves:` line and an item of its `## Issues`
COMMENT_URL = re.compile(r"#issuecomment-([1-9][0-9]*)$")
REVERTS = re.compile(r"^\s*Reverts (?:([\w.-]+/[\w.-]+))?#([1-9][0-9]*)\s*$")
QUALITY_ID = re.compile(r"Q-[1-9][0-9]*")
QUALITY_IDS = re.compile(r"quality bar \(([^()]*)\)")
SPEC_NAMED = re.compile(r"^\d{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
SPEC_SERVES = re.compile(r"^serves:(.*)$")
SPEC_ISSUE = re.compile(r"^- (?:([\w.-]+/[\w.-]+))?#(\d+)\b")
# An upstream stand-in's "Stands in for owner/repo#N" line (spec 038), and each reference it names:
# owner/repo#N or the issue's or pull request's URL (`domain.items.upstream_reports`)
STANDS_IN = re.compile(r"^[ \t]*(?:[-*][ \t]+)?stands in for\b:?(?P<refs>.*)$", re.IGNORECASE | re.MULTILINE)
STANDS_IN_REF = re.compile(
    r"(?:https://github\.com/)?(?P<owner>[\w.-]+)/(?P<name>[\w.-]+)(?:#|/issues/|/pull/)(?P<num>\d+)"
)
# The weekly retro's findings and rule proposals (spec 077): a question's numbered option and the mark of
# its recommended one, the I-n, N-n, Q-n and D-n ids a finding cites, a title's punctuation and spacing,
# and a proposal body's fences, its `## ` sections, its `- #N` lines and its Shown failing lines
OPTION = re.compile(r"^\s*([1-9][0-9]*)\.\s+(.+)$")
RECOMMENDED = " (recommended)"
OPTION_NAMED = re.compile(r"\boptions?[ \t]+#?[1-9][0-9]*\b", re.IGNORECASE)  # an option by its number (#3309)
CITED = re.compile(r"(?<![\w-])([DINQ]-[1-9][0-9]*)(?![\w-])")
TITLE_NOISE = re.compile(r"[\W_]+")
BODY_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
SECTION_HEADING = re.compile(r"^##[ \t]+(.*?)[ \t]*$")
ENDS_SECTION = re.compile(r"^#{1,2}(?:[ \t]|$)")  # a level 1 or 2 heading ends a section
RAISED_LINE = re.compile(r"^- #([1-9][0-9]*)\b")
COMMAND_LINE = re.compile(r"^Command:[ \t]*(\S.*)$")
HEAD_LINE = re.compile(r"^Head:[ \t]*([0-9a-f]{40})[ \t]*$")
EXIT_LINE = re.compile(r"^Exit:[ \t]*(-?[0-9]+)[ \t]*$")
# The leak check's (spec 081, `domain.leaks`): a dotenv line, a URL's password, each known token
# format with the name a finding gives it, a run long enough to look random, and one of hex alone
DOTENV_LINE = re.compile(r"(?:export\s+)?([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(.*)")
URL_PASSWORD = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s/:@]*:([^\s/@]+)@")
_NOT_TOKEN = r"(?<![A-Za-z0-9_])"
TOKEN_FORMATS: tuple[tuple[str, Pattern], ...] = (
    (
        "a GitHub token",
        re.compile(rf"{_NOT_TOKEN}(?:gh[pousr]_[A-Za-z0-9]{{36,}}|github_pat_[A-Za-z0-9_]{{22,}})"),
    ),
    ("an Anthropic key", re.compile(rf"{_NOT_TOKEN}sk-ant-[A-Za-z0-9_-]{{20,}}")),
    ("an AWS access key id", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])")),
    ("a Slack token", re.compile(rf"{_NOT_TOKEN}xox[a-z]-[A-Za-z0-9-]{{10,}}")),
    # a block: its BEGIN line, any headers, then key material, not a mention of the header alone
    (
        "a PEM private key",
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----\s+(?:[A-Za-z-]+:[^\n]*\n\s*)*[A-Za-z0-9+/=]{20,}"),
    ),
)
LONG_RUN = re.compile(r"[A-Za-z0-9+/=_-]{32,}")
HEX = re.compile(r"[0-9A-Fa-f]+")
# An owner/name reference (S-081-18): a GitHub login (letters, digits, single inner hyphens, 39
# at most) and a repo name. In a github.com URL, https or ssh, the two parts after the host; else
# a bare pair standing alone: no letter, digit, `.`, `_`, `-`, `/`, `@`, `:`, or `~` before it
# (so no path's inner pair, other host's URL, npm scope, or `~/` path) and no `/` after it (so no
# path's leading pair). LISTED_REPO is an entry of the private file's `repos`, `owner/*` for every
# repo of the owner (S-081-20)
_LOGIN = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
_REPO = r"[A-Za-z0-9._-]{1,100}"
URL_REFERENCE = re.compile(rf"(?<![\w.-])(?:www\.)?github\.com[/:]({_LOGIN})/({_REPO})", re.IGNORECASE)
BARE_REFERENCE = re.compile(rf"(?<![\w.@:/~-])({_LOGIN})/({_REPO})(?![\w.-])(?!/)")
LISTED_REPO = re.compile(rf"({_LOGIN})/(\*|{_REPO})")
# What `leaks check --field` calls its text: words of plain characters, one space apart (S-081-13)
FIELD_WORDS = re.compile(r"[A-Za-z0-9_.-]+(?: [A-Za-z0-9_.-]+)*")
_EDGE = r"[^\W_]"  # a letter or a digit, in any script


def private_term(text: str) -> Pattern:
    """A private term's pattern (S-081-2): it finds text case-insensitively at word boundaries, any
    run of whitespace matching a space in it"""
    body = r"\s+".join(re.escape(word) for word in text.split())
    return re.compile(rf"(?<!{_EDGE}){body}(?!{_EDGE})", re.IGNORECASE)


# A goal's horizon (spec 105, `domain.items.goal`): a date in ASCII digits, or a release with an optional `v`
HORIZON_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
HORIZON_RELEASE = re.compile(r"v?(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
# A goal plan's lines (specs 028 and 097, `domain.items.goal_plan`): a Work item, the earlier items it
# names at its end, that end written another way, and the plan a goal's next plan follows
_WORK_ID = rf"W-(?a:{NUMBER})"
PLAN_ITEM = re.compile(rf"- (?P<id>{_WORK_ID}) (?P<kind>feature|fix|existing): (?P<text>\S.*)")
PLAN_AFTER = re.compile(rf"\(after (?P<ids>{_WORK_ID}(?:, {_WORK_ID})*)\)$")
PLAN_AFTER_LIKE = re.compile(r"\(after\b[^()]*\)$")
PLAN_FOLLOWS = re.compile(rf"Follows: #(?P<number>(?a:{NUMBER}))")

# The commits and texts `review history` reads (spec 073, `domain.items.area_history`): a commit as `--before`
# names it; git's revert message, and the line GitHub's Revert button writes in a pull request's body; the
# pull request a squash or a merge commit's subject names; and one a revert's title names
REVERTS_COMMIT = re.compile(r"^This reverts commit ([0-9a-f]{7,40})\b", re.MULTILINE)
REVERTS_PULL = re.compile(r"^\s*Reverts (?:([\w.-]+/[\w.-]+))?#([1-9][0-9]*)\s*$")
SQUASHED_PULL = re.compile(r" \(#([1-9][0-9]*)\)$")
MERGED_PULL = re.compile(r"^Merge pull request #([1-9][0-9]*) from ")
NAMED_PULL = re.compile(r"#([1-9][0-9]*)\b")


def noted_state(repo: str, number: int) -> re.Pattern[str]:
    """An item as state triage's note names a hold on it, `owner/repo#N:<state>`, in any case"""
    return re.compile(rf"(?<![\w.-]){re.escape(repo)}#{number}:", re.IGNORECASE)


def path_named(path: str, *, directory: bool) -> re.Pattern[str]:
    """S-073-3: a path named in text as a whole path, not part of a longer one; a directory with or
    without its trailing slash, not a path inside it. A top-level directory needs its slash: bare,
    `tests` or `docs` is a word of prose, not a path"""
    slash = "" if not directory else "/?" if "/" in path else "/"
    return re.compile(rf"(?<![\w./-]){re.escape(path)}{slash}(?![\w/-]|\.\w)")


# The intake read's texts (specs 022, 028, 101, 106 and 111): the goal ids a text names anywhere, an
# issue's or a pull request's URL, an accept naming a goal or a new one, a question's `1. <text>`
# line, the non-goal a decline's reason names, a plan's and a spec's `Serves:` and a spec's status, a
# check issue's `## Cleanup` and its open boxes, a head's note once its check closed, and the issue
# an `existing` or a feature Work item names
GOAL_NAMED = re.compile(r"(?<![\w-])G-[1-9][0-9]*(?![\w-])")
ISSUE_URL = re.compile(r"^https://[^/]+/([\w.-]+/[\w.-]+)/(?:issues|pull)/[1-9][0-9]*$")
ACCEPT_GOAL = re.compile(r"^accept[ \t]+(G-[1-9][0-9]*)[ \t]*\.?$", re.IGNORECASE)
ACCEPT_NEW_GOAL = re.compile(r"^accept[ \t]+new[ \t]+goal[ \t]*\.?$", re.IGNORECASE)
OPTION_LINE = re.compile(r"^\s*([1-9][0-9]*)\.\s+(.+)$")
REASON_NON_GOAL = re.compile(r"(?:([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)[ \t]+)?(?<![\w-])(N-[1-9][0-9]*)(?![\w-])")
PLAN_FIELD_SERVES = re.compile(r"^\s*(?:[-*]\s+)?Serves:(.*)$")
SPEC_STATUS_LINE = re.compile(r"^status:[ \t]*(\S+)[ \t]*$")
CLEANUP_SECTION = re.compile(r"^##[ \t]+Cleanup[ \t]*$", re.MULTILINE)
SECTION_START = re.compile(r"^##[ \t]", re.MULTILINE)
UNCHECKED = re.compile(r"^[ \t]*[-*][ \t]+\[ \][ \t]+(.+?)[ \t]*$", re.MULTILINE)
CHECKED_NOTE = re.compile(r"check #[1-9][0-9]* closed; the head is open")
EXISTING_REF = re.compile(r"^(?:([\w.-]+)/([\w.-]+))?#([1-9][0-9]*)$")
OPPORTUNITY_ITEM = re.compile(r"^#([1-9][0-9]*)\b")


def path_glob(path: str) -> re.Pattern[str]:
    """A path as spec 061 reads a ``Revisit on:`` path: ``**`` any run of characters, ``/``
    included, ``*`` any run without ``/``, ``?`` one character other than ``/``, anything else
    itself"""
    parts = []
    i = 0
    while i < len(path):
        if path.startswith("**", i):
            parts.append(".*")
            i += 2
            continue
        parts.append({"*": "[^/]*", "?": "[^/]"}.get(path[i]) or re.escape(path[i]))
        i += 1
    return re.compile("".join(parts), re.DOTALL)


def names_number(branch: str, number: int) -> bool:
    """Whether a branch names an item's number as a whole number, `#<n>` or `<n>` between its
    separators (`-`, `/`, `_`, `.`) or its ends: `feat/2882-x` names 2882, never 28 (S-157-6)"""
    return re.search(rf"(?:^|[#/_.\-]){number}(?:$|[/_.\-])", branch) is not None


def zoned(value: object, what: str) -> dt.datetime:
    """A timestamp of GitHub's or of a state file, which names its time zone; ValueError for anything else"""
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a timestamp string")
    found = dt.datetime.fromisoformat(value)
    if found.tzinfo is None:
        raise ValueError(f"{what} has no time zone")
    return found


def moment(value: object, what: str) -> None:
    """Refuse a value that is no time in UTC, naming what it is"""
    if not isinstance(value, dt.datetime) or value.utcoffset() != dt.timedelta(0):
        raise ShipmillError(f"{what} is a time in UTC, got {value!r}")


@dataclass(frozen=True, slots=True)
class RepoName:
    """A GitHub repo, owner/name"""

    value: str

    def __post_init__(self) -> None:
        if not OWNER_NAME.fullmatch(self.value):  # match's $ passes a trailing newline
            raise ShipmillError(f"a repo is owner/name, such as shipmill/shipmill; got {self.value!r}")

    @property
    def key(self) -> str:
        """GitHub's owner and repo names ignore case"""
        return self.value.lower()

    def __str__(self) -> str:
        return self.value


# An owner or a repo name: the characters GitHub allows, shipmill's model._SEGMENT
SEGMENT = re.compile(r"[A-Za-z0-9._-]+")


def glob_regex(path: str) -> re.Pattern[str]:
    """A ``Revisit on:`` path as a regex (S-061-18): ``**`` any run of characters, ``/``
    included, ``*`` any run without ``/``, ``?`` one character other than ``/``, anything else
    itself. fnmatch's ``*`` crosses ``/`` and its ``[...]`` is a class, so it isn't used"""
    parts = []
    i = 0
    while i < len(path):
        if path.startswith("**", i):
            parts.append(".*")
            i += 2
        elif path[i] == "*":
            parts.append("[^/]*")
            i += 1
        elif path[i] == "?":
            parts.append("[^/]")
            i += 1
        else:
            parts.append(re.escape(path[i]))
            i += 1
    return re.compile("".join(parts), re.DOTALL)


# A change's zones (spec 030, `domain.gate.change_text` and `ops`' classification): a unified diff's hunk
# header, a plan's `Proof:` line after an optional bullet, the Actions run a URL on it names, and a
# spec's file name, never TEMPLATE.md
PATCH_HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
PROOF_LINE = re.compile(r"^\s*(?:[-*]\s+)?Proof:(.*)$")
RUN_URL = re.compile(
    r"https://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/actions/runs/(?P<run>\d+)"
    r"(?:/attempts/(?P<attempt>\d+)|/job/\d+)?/?(?![\w/])"
)
SPEC_NAME = re.compile(r"[0-9]{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")

# the merge gate's (spec 171, slice 8): the base branches a hotfix lands in, `hotfix/<name>` and, with
# [lanes.hotfix], `release/X.Y`; the release a plugin.json names; a workflow's pull-request event named
# anywhere in it; and a requirement and a version as `uvx --from` reads one (F-7, #3076)
HOTFIX_BASE = re.compile(r"hotfix/.+")
RELEASE_BASE = re.compile(r"release/[0-9]+\.[0-9]+")
PLUGIN_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
PULL_REQUEST_EVENT = re.compile(r"\b(?:pull_request(?:_target)?|merge_group)\b")
TOOL_REQUIREMENT = re.compile(
    r"(?P<name>[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\s*(?P<extras>\[[^\]]*\])?\s*(?P<spec>(?:[=<>!~]|@).*)?"
)
TOOL_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?")
DEV_VERSION = re.compile(r"\.dev\d*|\+")  # a version's dev or local segment (PEP 440)
TOOL_SEPARATORS = re.compile(r"[-_.]+")  # one `-` in a normalised package name (PEP 503)
NAMED_COMMIT = re.compile(r"(?<![\w])[0-9a-f]{7,40}(?![\w])")  # a commit an incident's text names
# spec 087: the block Claude Code's sandbox leaves in a refused command's output, and one line of it
SANDBOX_BLOCK = re.compile(r"<sandbox_violations>[ \t]*\r?\n((?:[ \t]*deny [^\n]*(?:\n|$))+)")
SANDBOX_DENY = re.compile(r"[ \t]*deny (?P<operation>[\w*-]+) (?P<target>\S+)(?: \([^)]*\))?[ \t]*\r?")
ATTACH_HINT = re.compile(r"claude attach (\S+)")  # the hint `claude --bg` prints, with its session's id
# #2877: a command's leading skill, `/plugin:skill` or `/skill`, followed by a space or its end
SKILL_TOKEN = re.compile(r"/(?:[\w.-]+:)?([\w.-]+)(?=\s|$)")


def whole_tag(tag: str) -> re.Pattern[str]:
    """tag as a whole word of an incident's text: v1.2 isn't named by v1.2.3 or by a path (#1481)"""
    return re.compile(rf"(?<![\w.\-/]){re.escape(tag)}(?![\w\-/]|\.\w)")


# What the gate's listing and a tick's items read (spec 173, slice 15): a report row's `#N` or `#N (...)`
# part, a `#N` of this repo in a row and never one of owner/repo#N, a team as a WITH_PERSON line names it,
# the triage read's notes on a started project (S-106-29), and the watch's PLAN_STATE and OPPORTUNITY_STATE parts
ROW_PART = re.compile(r"#(\d+)(?: \(([^)]*)\))?")
OWN_NUMBER = re.compile(r"(?<![\w/#])#(\d+)\b")
TEAM = re.compile(rf"@{_LOGIN}/[A-Za-z0-9][A-Za-z0-9_-]{{0,99}}")
PROJECT_WORK = re.compile(r"project #(?P<head>[1-9]\d*): check waits on its work\b")
PROJECT_DUE = re.compile(r"project #[1-9]\d*: check #(?P<check>[1-9]\d*) due\b")
PLAN_PART = re.compile(
    r"#(?P<number>[1-9]\d*) (?:(?P<state>PLAN_OPEN|PLAN_OVERDUE) answer_by=(?P<date>\d{4}-\d{2}-\d{2})"
    r"(?P<edited> edited)?"  # #2100: its body edited after its accept, which reads unread
    r"|PLAN_REPLACED replaced_by=#(?P<by>[1-9]\d*)|PLAN_ANSWERED answer=(?P<answer>edit))"
)
OPPORTUNITY_PART = re.compile(
    r"#(?P<number>[1-9]\d*) (?:ACCEPTED_INTO goal=(?P<goal>G-[1-9]\d*)"
    r"|GOAL_PROPOSED proposal=#(?P<proposal>[1-9]\d*)|(?P<state>GOAL_PROPOSAL_DUE|NEEDS_GOAL))"
)

REFS_NAMED = re.compile(rf"#({NUMBER})(?!\d)")  # each `#N` a row names
REFS_ONLY = re.compile(rf"#{NUMBER}(?: #{NUMBER})*")  # a row's detail that is only `#N` tokens (#1972)
MARKDOWN_LEAD = re.compile(r"(?:#+|[>*-]) ")  # one leading markdown marker (S-138-2)
UNPRINTED = re.compile(r"[\x00-\x1f\x7f-\x9f]")  # control characters, C0 and C1

# Downstream tests (spec 032): what a job's name and a check's title are cleaned of, so neither breaks a code span
# or a line of a log, and a workflow file's comments and its workflow_dispatch block, read as text
LINE_UNSAFE = re.compile(r"[`\x00-\x1f\x7f]+")
YAML_COMMENT = re.compile(r"(?:^|\s)#.*$", re.MULTILINE)
DISPATCH_BLOCK = re.compile(
    r"^(?P<indent>[ \t]*)workflow_dispatch:[ \t]*$(?P<body>(?:\n(?:(?P=indent)[ \t]+.*|[ \t]*$))*)", re.MULTILINE
)
SHA_INPUT = re.compile(r"^\s+sha:", re.MULTILINE)


def run_named(shipmill_id: str) -> re.Pattern[str]:
    """A run-name that carries the shipmill-id: not the id of a downstream named longer, nor of a library whose
    owner's name ends with this one's"""
    return re.compile(rf"(?<![A-Za-z0-9-]){re.escape(shipmill_id)}(?![a-z0-9-])")
