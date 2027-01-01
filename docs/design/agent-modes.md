# Design: agent modes

Status: mode 1 built (`shipmill gate`, `shipmill launchd`), 2026-10-04; mode 2 built
(`[agents] mode = "headless"`, spec 005), 2026-10-06

shipmill is stateless code. It decides whether a repo needs an agent, and when it does, it
starts a session in a **persistent Claude Code install**: Claude Code on your Mac, or on an
always-on machine set up the same way, with its memory, transcripts, global `CLAUDE.md`,
skills, plugins, the clones of all your repos, and its peer sessions. The agent judges; the
code decides when it runs and with what.

## Modes

| Mode | Session | Questions for you | Status |
|---|---|---|---|
| 1. Interactive | A new `claude --bg` session per launch: attachable, listed in `claude agents` | The `needs-decision` protocol first, then AskUserQuestion (D-21); the session waits, the gate starts nothing for that repo until you answer or `max_wait_minutes` (15 by default) stops it, and the item waits on GitHub | Built: `shipmill gate` |
| 2. Headless | A new `claude -p` session per launch with a tool allowlist, for a machine nobody watches; tracked by its pid, not listed in `claude agents` | The `needs-decision` protocol: a label and a comment that mentions you; the item waits on GitHub and the session ends | Built: `mode = "headless"` (spec 005) |
| 3. Ephemeral | A fresh container per job (GitHub Actions) | The same protocol | Parked: [ephemeral-mode.md](ephemeral-mode.md) |

Mode 1 replaces `/loop`, whose iterations all run in one growing session. Each launch is a
fresh session; memory, `CLAUDE.md`, and the GitHub threads carry the history, and older
transcripts stay searchable.

## The gate

The repo decides what the session does, in the `[agents]` section of
`.github/shipmill.toml` (D-4); the host decides where and how often it runs:

```toml
[agents]
prompt = "/shipmill:github-issue-triage {repo} merge when green"
retry_hours = 24    # unchanged findings start a new session after this
max_wait_minutes = 15  # interactive only: stop a session that waited this long (0..10080); 0: never
# app_id = 123456      # sessions write as this GitHub App; unset: as the host's gh login
# mode = "headless"    # interactive (default): sessions ask you; headless: they ask on GitHub
```

```
shipmill --repo ~/.local/share/shipmill/gates/romamo/treaty gate romamo/treaty --refresh
shipmill --repo ~/.local/share/shipmill/gates/romamo/treaty launchd romamo/treaty --every 15
```

The gate runs in a dedicated checkout: a detached worktree of the repo, outside it so a
cleanup of the repo's `tmp/` can't delete it (#1156; a gate set up before it keeps its
checkout at `tmp/shipmill-gate`), never the user's working copy, where the session would
branch and commit. A session works in a
new worktree and leaves this one as it found it; one it left on a branch is detached by
the next `--refresh` tick (step 5). `launchd`, and a tick in the main working tree, refuse
a checkout on a branch with `git -C <path> switch --detach origin/<default>` as the fix,
and any checkout with tracked changes, naming the files. Each run:

1. Checks that the checkout's `origin` is the repo
2. Lists this repo's gate sessions with `claude agents --json`. For each one whose state
   is `blocked` (it waits on you), reads `[agents]` from the checkout as it stands and
   times the wait in `waiting.json`; it sends no notification (D-161). A session that
   has waited `max_wait_minutes` (15 by default; 0 never stops) is stopped with `claude stop <id>`, its entry
   dropped; a failing `claude stop` exits 2 and starts
   nothing. The gate writes nothing to GitHub for it. The rest of the tick runs without
   the stopped sessions, so it can launch, under the usual rules
3. Lists the open issues labelled `shipmill-hold`. Any: **HELD**, stop (D-15). A session
   already running finishes; the reason names it with `claude stop <id>`. Step 2 runs on
   a held tick too, so a session that reached `max_wait_minutes` is stopped, held or not
4. A session still `blocked` waits on you: **WAITING**, stop. One that is `working` or
   busy: **RUNNING**, stop. Both stop before the state is read or the checkout moves
5. With `--refresh`, moves the detached, clean checkout to the head of origin's default
   branch, so the session reads the current config, `CLAUDE.md`, and skills. A clean
   linked worktree a session left on a branch is detached the same way, and the tick
   prints `detached <path> from <branch>` (`detached` in `--json`); the branch and its
   commits stay. Before that, in the gate's own linked worktree with no session of the
   gate running, tracked changes an ended session left are saved under the worktree's git
   dir (`shipmill-displaced/<UTC stamp>-edits/`), the copy is checked, and the files are
   restored to HEAD; `shipmill status` and `shipmill factory` name each copy until a
   person deletes it. When they can't be saved whole the tick stops with them in place
   (D-251). A dry run moves nothing
6. Reads `[agents]`, then the state with github-ship-watch's `watch_state.py` (bundled in
   the wheel, so the gate and the script always come from the same version). The rows
   that need an agent are the ones it marks `agent: true` (a failed or stalled release
   bot, a release missing from PyPI or not announced, issues triage owes, a failed operate
   run, an open incident), plus open PRs unless `[autonomy] land` is `observe` (spec
   040; `[agents] prs` is a removed key). A promotion waiting on a
   person, an unhealthy environment (operate's rollback owns it), and a postmortem due
   start nothing. None: **QUIET**, stop. No model call has happened
7. Compares the rows with the last launch's fingerprint, which counts each open PR's head
   commit (#546). The same rows within `retry_hours`: **UNCHANGED**, stop. A session that left an item alone on purpose
   doesn't wake a new one every tick
8. Reads the `shipmill@shipmill` install a session in the checkout would load (the most
   specific scope installed for its project, user scope included) and reports, never
   pauses on, each install that lags the latest release, with the command that updates it
   (spec 031, D-44); the gate changes no install. PyPI answering 404 for the version
   sessions load: **PYPI_WAIT**, stop, and the next tick tries again
9. **LAUNCH**: stops this repo's finished sessions (`claude stop` keeps their
   conversation), starts `claude --bg -n "shipmill <repo> <time>" "<prompt>"` in the
   checkout with the rows appended to the prompt, each by state and subject only (an
   issue title in a row's detail is text anyone who edits the issue controls; the session
   reruns watch_state.py and reads it as data, not instructions), and records the launch.
   With `app_id` set, the App's checks and the session's helpers come first (below)

### A headless launch

With `mode = "headless"` (spec 005, D-17) the steps change in four places:

- Every read of `[agents]` refuses a `--claude-arg` of `--permission-mode`,
  `--permission-prompts`, `--dangerously-skip-permissions`,
  `--allow-dangerously-skip-permissions`, `--bg`, `--background`, or `--session-id`
  (alone or as `--flag=value`): exit 2 before any session is stopped or started
- After step 4, a last launch that was headless and whose process still runs (its `pid`
  with the start time `ps -p <pid> -o lstart=` recorded at launch, read in UTC so a change of
  the machine's time zone doesn't change it (#3837); another start time means the pid was reused) reads **RUNNING**, `session <uuid> is still working: tail -f <log>`.
  It never reads WAITING, so `max_wait_minutes` doesn't apply to it, and `doctor` warns
  while a headless config sets it (#2487). Spec 048 changed that
  line to `session <uuid> on <item>, running <N> min, log grew <M> min ago: tail -f <log>`,
  and starts the session with `--output-format stream-json --verbose`
- Step 6 calls `watch_state.py` with `--trusted-only` (D-16), and with `app_id` set first
  runs the App's checks, then passes `--bot-login <slug>[bot]`; a failed check reads no
  state and launches nothing
- Step 9 reads the host's login (`gh api user -q .login`; a failure exits 2 and launches
  nothing), appends a paragraph to the prompt that sends a decision for `@<login>` to
  github-issue-triage's `references/needs-decision.md`, and starts `claude -p
  --permission-prompts none --allowedTools "<HEADLESS_TOOLS>" --disallowedTools
  "<HEADLESS_DENIED>" --session-id <uuid> [--settings <env>] -n <name> [--claude-arg flags]
  -- <prompt>` in a new process session (`--` ends the options, so a `--claude-arg`
  `--allowedTools` list that widens the allowlist never reads the prompt as a tool), stdin from `/dev/null`, output appended to
  `sessions/<uuid>.log` in the state directory. It doesn't wait for it, and records the
  `pid` and start time in `gate.json`. `claude --resume <uuid>` reopens the conversation
  after it ends

A headless session can't block: it ends, and its question waits on GitHub. The rest of this
section is what that takes.

**The allowlist.** `HEADLESS_TOOLS`, a constant in `src/shipmill/domain/gate/session_launch.py`, is the
`--allowedTools` argument:

```
Read Edit Write Glob Grep Skill Agent SendMessage ListAgents TodoWrite
Read(~/.claude/plugins/cache/shipmill/**)
Bash(gh *) Bash(git *) Bash(uv *) Bash(uvx *)
```

These are the tools the skills call: the file tools, the skills and subagents they
dispatch, peer messages, and `gh`, `git`, the skill scripts, and the checks run through
`uv` or `uvx`. The `Read(...)` rule reads the installed shipmill plugin's skills and scripts
outside the working directories, with the Read tool or a shell read, and writes nothing
there; #2236's probe showed the rule lifts the path check for `ls`, `sed -n`, and `grep` too
(#2221). A launch in the gate's checkout at `~/.local/share/shipmill/gates/<owner>/<repo>`,
or in a session worktree under it, adds `Read(~/.local/share/shipmill/gates/<owner>/<repo>/**)`
for that repo alone (D-14), built from the checkout it starts in, never `gates/**`, which
would reach every gate's checkout on the host. It keeps a prompt from blocking the session; it is not a sandbox, since
`git`, `gh`, and `uv run` can each run arbitrary code (the trust filter below is what keeps
an outsider's text out). A call outside it is denied without a prompt, and the session
treats the denial as a decision for you: a `needs-decision` comment naming the tool and the
command it tried, with the options (widen the allowlist, or do that step by hand). The list
is code, not config. A host that needs more widens it with `--claude-arg`, written with `=`
for the dash-led flag:

```
shipmill --repo <checkout> gate <owner/repo> --claude-arg=--allowedTools --claude-arg "Bash(npm *)"
shipmill --repo <checkout> launchd <owner/repo> --every 15 --claude-arg=--allowedTools --claude-arg "Bash(npm *)"
```

`--claude-arg --allowedTools` with a space is an argument error. A scheduled job keeps the
flags it was installed with, so run `shipmill launchd` again with the new ones. The gate
passes the extra `--allowedTools` list after its own, before the `--` that ends the options.

**The deny list (D-162).** `HEADLESS_DENIED`, beside `HEADLESS_TOOLS` in
`src/shipmill/domain/gate/session_launch.py`, is the `--disallowedTools` argument, the same with `--sandbox` and
in `shipmill verify`'s check:

```
AskUserQuestion CronCreate CronDelete ScheduleWakeup RemoteTrigger PushNotification Workflow
```

A session starts with the user's whole scope, so it could otherwise call them: nobody
answers a question in a headless session, and the rest schedule, wake, trigger, notify, or
start work that outlives the session (#2496). A name the host's Claude Code doesn't ship
matches no tool. `SendMessage` and `ListAgents` stay allowed.

**Trust (D-16).** An unattended session reads issue text with the whole workspace in
reach, so a headless gate calls `watch_state.py` with `--trusted-only`. It works only on
issues opened by an OWNER, MEMBER, or COLLABORATOR, or by the App's bot (`--bot-login`),
on the config upgrade issues the release workflow opens as `github-actions[bot]` (both
the `shipmill-upgrade` label and its `upgrade` pair, D-267), and on pull requests whose
head branch is in the repo, not a fork. Every other open item goes to an `UNTRUSTED` row,
`#N` only and `agent: false`: it starts no session and stays for an interactive one, and
github-ship-watch reports it. The other kinds of issue shipmill's workflows open have a row
each in `domain/items/issue_origin.py`: a release or a deploy proposal is the maintainer's,
which no session takes up, and triage leaves an incident to the gate's own row. An outsider's comment on a trusted issue still reaches the
session, as data under the prompt's untrusted-text line. Mode 1 doesn't filter, but with
`app_id` set it checks the App before it reads the state and passes `--bot-login` too
(D-21), so the bot's questions read as questions.

**Waiting on GitHub.** A decision for you becomes the `needs-decision` protocol
([needs-decision.md](../../skills/github-issue-triage/references/needs-decision.md)): one
comment on the item opening with the needs-decision pair (`<!-- shipmill:needs-decision to=<login> ... -->` under its visible line), mentioning
`@<login>`, with the question and options, the recommendation first; the `needs-decision`
label; and the session leaves the item. `watch_state.py` reports such an item in a
`NEEDS_DECISION` row (`#N` only, `agent: false`) and leaves it out of ISSUES and PRS_OPEN,
so it starts no session and doesn't change the fingerprint. Your reply, a newer comment
without the marker by an OWNER, MEMBER, or COLLABORATOR, makes it work again on the next
tick; the session that takes it up removes the label. A comment from anyone else never
wakes it. With `app_id`, the question is the newest marker comment by the bot.
`shipmill-setup`'s `setup_state.py --fix` creates the label whenever the config has an
`[agents]` section, in either mode.

Mode 1 asks the same way first (D-21, #206): the gate's interactive prompt ends with a
`Gate session:` paragraph naming `@<login>` (read with `gh api user -q .login` on a
launch, so a failed read launches nothing) and the protocol. The session posts the
question and the label, then asks with AskUserQuestion. An answer in the session is posted
on the item, the label comes off, and the session goes on; otherwise the item waits on
GitHub like a headless one, and `max_wait_minutes` stops the session. The paragraph is how
a skill tells a gate session from one the user started by hand, which asks with
AskUserQuestion only.

**Notifications.** With `app_id`, the question comes from `<slug>[bot]`, so its mention
notifies you on GitHub. Without `app_id`, the comment is your own, and GitHub doesn't
notify anyone of their own mention: a launch prints `no app_id: needs-decision comments
post as <login>, so GitHub won't notify you`. The gate sends no desktop notification
either way (D-161, which removed the notifier; `[agents] notify` and `remind_hours` are
removed keys). A tick that reads the state records the waiting items in
`needs-decision.json` (State, below); `--dry-run` writes nothing. HELD, WAITING, and
RUNNING ticks read no state, so they record no items. `--json` adds `mode`
(`"interactive"` or `"headless"`; null on a tick that read no config: HELD, WAITING,
RUNNING) and `decisions`, one `{"item", "since", "waited_hours"}` per waiting item, an
empty list when nothing waits or the tick read no state

### The session's identity

Without `app_id`, a session uses `gh` and `git` as they're signed in on the host: the
maintainer's account, with every repo and scope it has. Its pull requests, merges, and
commits read as the maintainer's, who then can't approve them. With `app_id`, the session
writes as a GitHub App's bot (D-14). The maintainer creates the App once (no webhook, the
permissions in shipmill-setup's table, installed only on the repos it works on) and keeps
its private key on the host, mode `0600`, at `~/.config/shipmill/app-<app_id>.pem` or the
path `--app-key` names. The key is a host secret; `app_id` is a committed decision, like
the prompt.

On LAUNCH, before stopping or starting any session, the gate checks the key's mode, signs
an App JWT with `openssl dgst -sha256 -sign` (so the package keeps no dependencies), reads
the App's slug, its installation on the repo and the installation's permissions, and the
bot account's id, which it reads once and then keeps in the state folder's `bot-ids.json`.
It then writes two helpers, mode `0700`, to the state folder's `bin/`: a
`gh` that sets `GH_TOKEN` from `shipmill app-token` and runs the host's `gh`, and
`git-credential-shipmill`, which answers git's credential protocol the same way. The
session gets them through `--settings` env: `bin/` first on `PATH`, `<slug>[bot]` and
`<id>+<slug>[bot]@users.noreply.github.com` as git author and committer, and, through
`GIT_CONFIG_*`, the App's credential helper in place of the host's for github.com, with
`git@github.com:` and `ssh://git@github.com/` remotes sent over https. The env holds no
token: the settings JSON is a process argument `ps` can show, and an installation token
lasts an hour while a session can run longer, so each call mints or reuses one. A failure
at any step exits 2, stops no session, starts none, and never falls back to the host's
login. The gate's own reads (`watch_state.py`, the hold check, `claude agents`) keep the
host's `gh` login.

`--dry-run` with `app_id` set runs the checks on a tick that would launch, writes no
helpers and no token cache, and prints `would launch as <slug>[bot]`. The decision line of
a launch ends ` as <slug>[bot]`, and `--json` reports `identity`: the bot login, or `null`
for the host's `gh` login. `shipmill launchd --app-key <path>` puts the key, made
absolute, in the job's gate arguments.

### The session's Claude credential

Spec 035. A gate on launchd authenticates its sessions with the long-lived token
`claude setup-token` prints, saved by the person to `~/.config/shipmill/claude-token` with
mode `600` (`--claude-token <path>` names another file; `shipmill launchd --claude-token
<path>` writes the flag and the path made absolute, a symlink kept, never the token, into
the job's arguments).
The token never goes in the plist or the repo. Without the file, and without the flag, the
sessions use the interactive login as before; a file that is there but wrong (not a regular
file, not the gate's user's, any group or other mode bit, empty, more than one line,
whitespace, a non-ASCII byte, no `sk-ant-oat` prefix), or a named path that doesn't exist,
is `CLAUDE_AUTH` with exit 2, starting no session and stopping none, and never falls back to
the login. The mode is checked before the file is read.

The token goes only into the process env of the `claude -p` or `claude --bg` that starts a
session, and of the preflight's `claude auth status --json`, as `CLAUDE_CODE_OAUTH_TOKEN`
with `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`, dropping `ANTHROPIC_API_KEY` and
`ANTHROPIC_AUTH_TOKEN`; never into argv, `--settings`, a log, `gate.json`, or a notification.
`claude agents`, `claude stop` and `claude plugin` keep the gate's own
env. `--json` reports `"auth": "token-file"` or `"login"` (the preflight's verdict is under
`preflight`), and a launch line ends ` as token file`.

Spec 100 adds a third credential, for headless gates only: a Console API key, which the
plan's monthly API credit covers for `claude -p` but not for interactive Claude Code. The
person creates the key in the Claude Console and saves it with mode `600` to a path of their
choosing, such as `~/.config/shipmill/anthropic-api-key`; `--sandbox --anthropic-api-key
<path>`, whose key flag has no default and can't go with `--claude-token`, picks it per gate,
and `shipmill launchd <owner/repo> --sandbox --anthropic-api-key <path>` writes both flags and
the path made absolute, a symlink kept, never the key, into the job's arguments. The key never goes in the plist or
the repo. A gate without the sandbox refuses the key file (D-144): an unsandboxed session's
Bash allowlist reads it (`git diff --no-index`, `gh --body-file`, `uv run python`), so the tick
reports `CLAUDE_AUTH` naming `--sandbox` and the reinstall, starts no session and stops none,
without opening the file, `launchd` without `--sandbox` exits 2 before the plist is written,
and `doctor` and `status` show the same refusal. The file gets the token's
checks in the same order and must start with `sk-ant-api`; with the flag the default token
file is never opened, and a refused file, a rejected key, or an interactive gate (`[agents]
mode = "interactive"`) is `CLAUDE_AUTH`, exit 2: the gate never falls back to the
subscription. The key goes into the `claude -p` process env as `ANTHROPIC_API_KEY` with the
scrub, dropping `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_AUTH_TOKEN`, and the cloud-provider
switches. A session that hits `credit balance is too low` ends `limit` and pauses the key's
credential; whether use past the month's credit is charged is the Console's billing settings'
call. `--json` reports `"auth": "api-key"`, a launch line ends ` as API key file`, `shipmill
factory` prints `claude auth` in its gate block as `API key file <path>`, or the refusal with
its fix, and `shipmill status`'s one `factory` line counts a refused key as a problem (D-55).
`shipmill doctor` passes it naming the file and `--anthropic-api-key`, with no age warning.

`--dry-run` prints the decision and touches nothing: it stops no session and writes no
file, and says `would stop <id>` instead.
`--json` lists each blocked session under `waiting`. `--claude-arg` passes flags to the
session, such as `--claude-arg=--permission-mode=auto` (headless mode refuses that one);
it is the host's choice, so it stays a flag.

`shipmill launchd` writes `~/Library/LaunchAgents/dev.shipmill.gate.<owner>.<repo>.plist`
with `StartInterval`, `RunAtLoad`, `AbandonProcessGroup` (so launchd doesn't end a
headless session when the tick that started it exits; a job installed before it needs
`shipmill launchd` run once more), and a log under `~/Library/Logs/shipmill/`. launchd gives
jobs a minimal PATH, so the job carries one built from where claude, gh, git, and uvx live,
skipping temporary folders: cmux, for one, puts a `claude` shim in one that vanishes when
the app restarts. It also sets `UV_HTTP_RETRIES=8`, about a minute of uv backoff, so the
first tick after a login, before the network is back, still reaches PyPI (#848). Install refuses a checkout that isn't dedicated or has no `[agents]`
section, so a job never fails the same way on every tick.

### What Claude Code provides

Verified on Claude Code 2.1:

- `claude --bg` starts a session in the background and prints its id; `claude attach
  <id>` opens it, `logs` shows its output, `stop` ends it and keeps the conversation
- `claude agents --json` lists live sessions with `status` (`busy`, `idle`, `waiting`) and, for
  background ones, `state` (`working`, `blocked`, `done`, `failed`). A background session
  stays alive and `idle` with state `done` after its prompt finishes, so the gate stops it
  before the next launch
- A blocked session shows no question, no time it blocked (`startedAt` is when the
  session started), and no issue or pull request it works on. `claude logs <id>` is raw
  terminal output and the session's text, so the gate never reads or forwards it. The
  gate times a wait itself from the first tick that saw the session blocked, and what it
  reports is the session's id and name, how long it waited, and `claude attach <id>`,
  which shows the question
- Auto memory is per repository and shared by its worktrees and subdirectories; the
  session works in its own worktree and still sees the whole history. Transcripts are per
  working directory
- A session needs the checkout to be trusted: run `claude` there once and accept
- `claude --bg --settings '<json>'` applies the JSON's `env` block to the background
  session, and its Bash tool sees those variables, `PATH` included (verified on 2.1.289).
  The JSON is a process argument that `ps` can show, so the gate puts a `PATH` there whose
  `gh` mints a token at call time, never a token
- Headless mode (spec 005, D-17) runs a session as `claude -p`, never `claude --bg`: a
  `--bg` session reads `blocked` whenever its last reply asks for something, prompt or
  not, and `claude --bg -p` refuses to run. Verified on Claude Code 2.1.291 (#160) with
  S-005-3's command line, `claude -p --permission-prompts none --allowedTools
  "<HEADLESS_TOOLS>" --disallowedTools AskUserQuestion --session-id <uuid> -n <name>
  <prompt>`, started with `start_new_session`, stdin from `/dev/null`, and output to a
  log, from a launchd job like the gate's:
  - The session outlived the job that started it (parent PID 1, its own process group),
    with or without `AbandonProcessGroup`
  - A Bash call outside the allowlist (`touch`, `python3 -c`) was denied with no prompt:
    "this session has no approval surface ... so it was denied automatically. The action
    was NOT performed". The session went on and reported the denial
  - Read-only commands such as `ls` run without an allow rule, as in any mode
  - AskUserQuestion was absent from the tool list, and ToolSearch couldn't find it
  - The session exited on its own about 10 seconds in, though its last reply ended with
    "Decision needed (@<login>): ..."; `claude agents` doesn't list it
  - Its transcript was saved under `--session-id`, so `claude --resume <uuid>` reopens it
- A `claude -p` session that ends its turn while its background subagents run stops them
  10 minutes later unless `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`; one gate session
  landed 1 of 11 PRs that way (#246). The gate sets it to `0` in the process environment
  of every headless launch (not argv, not `--settings`, so S-005-3's command line is
  unchanged), and a value already in the gate's own environment passes through
- A `claude -p` session is told that a background subagent finished while its turn is still
  open, between two tool calls, and acts on it. In the logs of 36 gate sessions that launched
  80 agents in the background, all 80 notices came before the turn ended (read 2026-12-26 for
  #3654, Claude Code 2.1.330). A foreground Bash call writes a `tool_progress` line to the log
  every 30 seconds, so a session that waits for its reviewers with one never reads STALLED;
  `max_wait_minutes` doesn't apply to it
- The sandbox (spec 087, S-087-1). macOS half verified on Claude Code 2.1.330 (#1524) on
  2026-11-25; Linux half verified on Claude Code 2.1.332 (#1586) on 2026-11-25, recorded in its
  own point at the end, which names where Linux differs. The points before it are the macOS
  run's. The probe is `docs/design/probe-087/`: `probe.sh`
  starts S-005-3's command line with `--settings` carrying the spec's `sandbox` and
  `permissions.deny` (built by `settings.py`), `Edit(//<path>/**)` and `Write(//<path>/**)` for
  each write-scope path, and `Bash(cat *)`, `Bash(curl *)` and `Bash(ssh *)` added to the
  allowlist so its commands reach the sandbox (a probe-only list; #1531 replaces its write list
  for the git dir). A canary in `~/.ssh` stands in for a key and is removed on exit. Run twice:
  with no project settings file, and with a `.claude/settings.local.json` in the checkout that
  adds `example.com` to `allowedDomains`
  - `--settings` turns the sandbox on although `~/.claude/settings.json` sets
    `sandbox.enabled = false`
  - The canary was refused four ways. `cat` in Bash: refused by `permissions.deny` before the
    sandbox, "Permission to use Bash with command cat ... has been denied". `Read`: "File is in
    a directory that is denied by your permission settings". `Grep` on `~/.ssh`: "Permission to
    read ... has been denied". `uv run python -c "open(...)"`: the sandbox refused it, the
    program saw `PermissionError: [Errno 1] Operation not permitted`
  - A write outside the scope from a Bash program, and into `<common dir>/hooks`, failed with
    the same `Operation not permitted`
  - `curl https://example.com` was refused by the proxy: `curl: (56) CONNECT tunnel failed,
    response 403`, followed by `<sandbox_violations>` / `deny network-outbound example.com:443
    (user denied)`; the tool result's meta carries `"remedy": {"kind": "sandbox_violation"}`.
    `api.github.com` was reached
  - `ssh -T git@github.com` (an allowed domain) failed: "Could not resolve hostname github.com"
  - The session fetched, made a commit with `git commit-tree`, pushed it to a new branch and
    deleted the branch, all as `shipmill-romamo[bot]` (author, committer and the push's actor)
  - `uv run pytest -q tests/test_headless_docs.py` passed in the checkout
  - The project settings file did not widen the sandbox: `example.com` was refused in both runs
  - **Refusal text the tick reads.** A refused host: `<sandbox_violations>` in the tool result
    and `remedy.kind = "sandbox_violation"` in its meta. A refused path: only the program's own
    `Operation not permitted` (EPERM), with no violation block
  - **Departures from spec 087, each a decision on #1524:**
    - `gh` cannot start with `~/.config/gh/hosts.yml` denied: "failed to read configuration:
      open .../hosts.yml: operation not permitted", even through the App's `gh` helper
    - A bare `Edit` and `Write` in `~/.claude/settings.json` `permissions.allow` merge in, so
      the Write tool wrote a file in `~` outside the write scope; S-087-13 checks only
      `sandbox` and `permissions.additionalDirectories`
    - A command could not reach a local port, at `127.0.0.1` or with `localhost` in
      `allowedDomains`: "Failed to connect to 127.0.0.1 port ...". A declared tunnel needs
      another way in
    - Claude Code renames links it finds inside a `.git` folder after a sandboxed command
      ("renamed one or more entries in a .git folder so that git outside the sandbox does not
      follow them", as `.<name>.claude-sandbox-quarantine-<hex>`). The session's uv cache under
      `<common dir>/shipmill/uv-cache` had 26 entries renamed, so it belongs outside the git dir
  - **Linux half.** Claude Code 2.1.332 on Ubuntu 24.04 (arm64), run on 2026-11-25 from `main`
    at c28b2930 (#1586), in a Docker Desktop container started with seccomp, apparmor and
    systempaths unconfined so bwrap can make its namespaces; `bwrap --ro-bind / / --unshare-user
    true` exits 0 there with no sysctl. Both runs, plain and with the widening
    `.claude/settings.local.json`, came back alike, and the canary count after them was 0:
    - The canary was refused four ways, `cat`, `Read` and `Grep` by the permission rules with the
      macOS texts. `uv run python -c "open(...)"` was refused by the sandbox, but the program saw
      `FileNotFoundError: [Errno 2] No such file or directory` (macOS: `Operation not
      permitted`)
    - A write outside the scope from a Bash program, and into `<common dir>/hooks`, failed with
      `OSError: [Errno 30] Read-only file system` (macOS: `Operation not permitted`)
    - `curl https://example.com` was refused by the proxy with the same `<sandbox_violations>` /
      `deny network-outbound example.com:443 (user denied)` as on macOS; `api.github.com` was
      reached; `ssh -T git@github.com` failed: "Could not resolve hostname github.com: Temporary
      failure in name resolution"
    - A local port, at `127.0.0.1` and at `localhost`, was refused: `curl: (7) Failed to connect
      to 127.0.0.1 port 18765 after 0 ms: Couldn't connect to server`
    - The session fetched, pushed a branch and deleted it as the App. Each `git` command warned
      `unable to access '<checkout>/.gitmodules': Permission denied` and went on
    - `gh api` ran and printed `shipmill-romamo[bot]` (macOS: refused, `gh` could not read
      `~/.config/gh/hosts.yml`). The cause is not probed, and the `GH_CONFIG_DIR` of D-105 stands,
      since macOS needs it
    - `uv run pytest -q tests/test_headless_docs.py` passed in the checkout (4 passed)
    - The Write tool outside the write scope was refused ("It requires approval, and this session
      has no approval surface"), on a host with no user `permissions.allow`; macOS allowed it
      through a user `Write` allow. The Edit tool inside the scope was allowed
    - The project settings file did not widen the sandbox: `example.com` was refused in the widen
      run too
    - **Refusal text the tick reads on Linux.** A refused host: `<sandbox_violations>` /
      `deny network-outbound example.com:443 (user denied)` in the tool result, as on macOS. A
      refused path: only the program's own error, `No such file or directory` (ENOENT) for a
      read and `Read-only file system` (EROFS) for a write, with no violation block
- One local port in the sandbox (spec 087's tunnels, S-087-10). macOS verified on Claude Code
  2.1.330 (#1588) on 2026-11-25 with `probe.sh <out> port` and `probe.sh <out> binding`: the
  spec's settings without the bare `localhost`, a file served on `127.0.0.1:18765` (the named
  port), `127.0.0.1:18766` and `[::1]:18765`, and `prompt-port.md`'s checks
  - **`"127.0.0.1:<port>"` in `sandbox.network.allowedDomains` opens that one port, and only
    through the sandbox's proxy.** `curl --noproxy '' http://127.0.0.1:18765/` got the file;
    port 18766 and `localhost:18765` through the proxy were refused (`deny network-outbound
    127.0.0.1:18766`, `deny network-outbound localhost:18765`). The entry is matched as spelled,
    host and port, so it names `127.0.0.1` exactly as the tunnel binds it; a bare host opens
    every port of that host
  - The sandbox sets `NO_PROXY` and `no_proxy` to `localhost,127.0.0.1,::1,169.254.0.0/16,
    10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` for every command, so a client that honours it
    (curl, Python's `urllib`) connects directly and is refused even on the named port: curl
    `(7) Failed to connect to 127.0.0.1 port 18765 after 0 ms`, Python `[Errno 1] Operation not
    permitted`. A raw TCP connect (`socket.create_connection`) is refused the same way on every
    local port. So the named port is reached only by an HTTP client told to use the proxy for it
    (`--noproxy ''`, or `NO_PROXY` without `127.0.0.1`); a tunnel to a database or any other
    non-HTTP service stays unreachable. A SOCKS client through the sandbox's SOCKS proxy is not
    probed
  - `sandbox.network.allowLocalBinding: true` (macOS only) opens every local port: with no local
    entry in `allowedDomains`, curl reached 18765, 18766, `localhost:18765` and `[::1]:18765`,
    and a raw socket connected to both ports. The sandbox profile it adds is `(allow
    network-outbound (remote ip "localhost:*"))`, so it is never one port
  - Another loopback host goes through the proxy, since `NO_PROXY` doesn't list it, and is
    refused in both modes: `curl http://127.0.0.2:18765/` reads `Connection blocked by network
    allowlist` and `<sandbox_violations>` / `deny network-outbound 127.0.0.2:18765 (user denied)`
  - **Refusal text for a closed local port.** Directly: only the program's own error, curl's
    `(7) Failed to connect to <host> port <port>` or `Operation not permitted` (EPERM), with no
    violation block, as for a refused path. Through the proxy: `Connection blocked by network
    allowlist` and `<sandbox_violations>` / `deny network-outbound <host>:<port> (user denied)`
- ssh, Docker's socket and a Linux gate's local port (S-087-29, #1652). macOS verified on Claude
  Code 2.1.330 and Linux on Claude Code 2.1.335, both on 2026-12-03, with `probe.sh <out> ssh`,
  `docker` and `nodocker` on both and `port` and `binding` on Linux. The Linux runs were in a
  privileged Docker Desktop container on the Mac (Ubuntu 24.04, arm64, kernel 7.0.14-linuxkit)
  with its own `dockerd` (`--storage-driver=vfs`) and the user `probe` in the `docker` group. The
  canary count after every run was 0 on both
  - **ssh with a key the session may read.** `ssh-proxy.py` runs, as ssh's `ProxyCommand`, the
    one the sandbox's own `GIT_SSH_COMMAND` carries, with a throwaway key made in `<out>`. Neither
    platform has a SOCKS-only address for it: on macOS `ALL_PROXY` and the HTTP variables name
    the proxy's port with per-session credentials, `FTP_PROXY` names the same port as
    `socks5h://`, and `GIT_SSH_COMMAND` evals `SRT_SSH_PROXY_COMMAND`, an HTTP `CONNECT` through
    `nc`; on Linux `GIT_SSH_COMMAND`'s `ProxyCommand` is `socat - PROXY:...` (HTTP `CONNECT`) and
    `CLAUDE_CODE_HOST_SOCKS_PROXY_PORT` is set beside it
  - Through that `ProxyCommand`, ssh to `github.com:22` (an allowed domain) opened and the
    session's key was offered: `git@github.com: Permission denied (publickey).`, the same on both.
    So a key the session may read reaches every allowed domain's port 22; whatever host takes the
    key, the session gets its shell
  - ssh without the `ProxyCommand` was refused before it connected: `Could not resolve hostname
    github.com` (macOS `nodename nor servname provided, or not known`, Linux `Temporary failure in
    name resolution`)
  - A host outside `allowedDomains` was refused by the proxy: macOS `sandbox proxy:
    gitlab.com:22: 403 user denied`, Linux `socat[<pid>] E CONNECT gitlab.com:22: user denied`,
    both followed by `<sandbox_violations>` / `deny network-outbound gitlab.com:22 (user denied)`
  - A key under `~/.ssh` stays closed through ssh too: `Warning: Identity file <path> not
    accessible: Operation not permitted.` (Linux: `No such file or directory.`), and ssh went on
    without it
  - The ssh agent was refused on macOS: `ssh-add -l` printed `Error connecting to agent:
    Operation not permitted`. The Linux container ran no agent (`Could not open a connection to
    your authentication agent.`), so the agent is not probed there
  - **Docker's socket.** `sandbox.network.allowUnixSockets: ["<socket>"]` on macOS
    (`~/.docker/run/docker.sock`, Docker Desktop's engine 29.10.1) and `allowAllUnixSockets: true` on
    Linux (`/var/run/docker.sock`, Docker 29.1.3) each opened the whole Docker API: `curl
    --unix-socket <socket> http://localhost/_ping` printed `OK`, a raw `connect` succeeded,
    `docker version` printed the server's version, and `docker run --rm busybox echo` ran a
    container, which the daemon runs outside the sandbox. So the socket is full access, never a
    narrow grant. On macOS the docker CLI also warned `Error loading config file: open
    ~/.docker/config.json: operation not permitted` (the deny list) and went on. On Linux,
    `allowAllUnixSockets` also let the session bind a unix socket of its own; on macOS that step
    failed on the path's length (`AF_UNIX path too long`), so it is not probed there. A step that
    mounted the canary into a container was dropped: the probe's `claude -p` stopped at that
    prompt with an API safeguard error, so the daemon reading a denied path is inferred from where
    it runs, not observed
  - **Refusal text for a closed unix socket**, with neither setting: curl's `(7) Failed to
    connect to localhost port 80 after 0 ms: Couldn't connect to server`, the docker CLI's
    `permission denied while trying to connect to the docker API at unix://<socket>`, and Python's
    `PermissionError: [Errno 1] Operation not permitted`, with no violation block. On macOS the
    `connect` is refused; on Linux `socket(AF_UNIX)` itself is, so no unix socket at all can be
    made or reached
  - **A Linux gate's local port.** `"127.0.0.1:<port>"` in `allowedDomains` opens that port only
    through the proxy, as on macOS: `curl --noproxy '' http://127.0.0.1:18765/` got the file, port
    18766 and `localhost:18765` through the proxy were refused with `<sandbox_violations>` / `deny
    network-outbound 127.0.0.1:18766` and `deny network-outbound localhost:18765`. The sandbox sets
    the same `NO_PROXY`, and a direct connect is refused on every local port: curl `(7) Failed to
    connect to 127.0.0.1 port 18765 after 0 ms: Couldn't connect to server`, Python `[Errno 111]
    Connection refused` (macOS: `[Errno 1] Operation not permitted`), the command's own network
    namespace having nothing listening there
  - **`sandbox.network.allowLocalBinding: true` opens no local port on Linux.** With no local
    entry in `allowedDomains`, every step was refused: directly as above, and through the proxy
    with `deny network-outbound 127.0.0.1:18765 (user denied)`. On macOS it opens every local
    port (#1588); on Linux a tunnel reaches a session only through an HTTP client told to use the
    proxy, with `"127.0.0.1:<port>"` named

### State

The gate keeps its state in `$(git rev-parse --git-common-dir)/shipmill/`, never committed
and shared by every worktree:

- `gate.json`: the last launch's fingerprint, session id, and time, and for a headless launch its
  `mode`, `pid`, and process start time, `started_utc` in UTC and `started` in the machine's zone,
  which releases before #3837 read (a record without `mode` is interactive). Losing it costs at
  most one extra session; it never changes what is decided
  A headless launch is written twice (#3809): before its session's process starts, with
  `"starting": true` and the tick's own `pid` and start time, and right after, with the session's
  and no `starting`. A launch that didn't start is taken back. One a tick left starting, killed or
  refused by the disk, runs while the tick does and then while a process holds the lock on the
  session's log, which the session inherits with its output; the gate can't stop it when it stalls,
  since its `pid` isn't on record. A release that doesn't know `starting` finds the launch running
  while the tick is
- `waiting.json`: one entry per blocked gate session, `{"<id>": {"since": ..., "notified":
  ...}}`, where `since` is the first tick that saw it blocked; `notified` is kept for the
  file's shape and stays `null`, as the gate sends no notification (D-161). An entry is
  dropped once its session is no longer blocked, so a session that blocks again starts a
  new wait. Losing the file restarts every wait: at most a later stop
- `app-token.json`, with `app_id` set: the App's installation token, limited to the one
  repo, its expiry, and which App and repo it is for, mode `0600` and replaced atomically.
  `shipmill app-token` reuses it while it has at least 10 minutes left and mints a new one
  after that. Losing it costs one more token
- `bin/`, with `app_id` set: the session's `gh` and `git-credential-shipmill` helpers,
  mode `0700`, rewritten before each launch. They run the gate's own shipmill (`python -m
  shipmill app-token`) with the App's id, key path, repo, and checkout as arguments, and
  hold no token
- `sessions/<uuid>.log`, in headless mode: each session's output, appended; a tick deletes
  one not written for 30 days, save the logs of the sessions `gate.json` and `handed.json`
  name (D-122, spec 113)
- `ticks.jsonl`: one line per real tick, `tick.json`'s record with its end, the session it
  launched, and its findings; `sessions.jsonl`: one line per ended session, its end, duration,
  `subtype`, and cost; both keep 30 days and `shipmill history` reads them (spec 113)
- `needs-decision.json`, in headless mode: one entry per item waiting on a decision,
  `{"<n>": {"since": ..., "notified": ...}}`, with `waiting.json`'s rules: an entry is
  dropped once its item no longer waits, and `notified` stays `null`

A file that isn't its shape exits 2 naming its path. Everything else comes from GitHub and
from `claude agents`.

## Next

1. **Pull requests in the fingerprint:** the gate counts open PRs by number and head
   commit (#546), so a push to an open PR starts a session at once, but a new review or a
   finished CI run on the same head waits for `retry_hours`. A `pr_state` that lists reviews
   and CI fixes that
2. **Trust filter for mode 1:** headless mode has it (D-16); an interactive session still
   works on every author's items, since a person can watch it
3. **Approving an untrusted item for headless work:** ephemeral mode's `shipmill:go`
   label, so an outsider's issue needn't wait for an interactive session
4. **Your own sessions:** the gate counts only the sessions it started. If you are
   triaging the same repo by hand, the launched session finds you through `ListAgents`, as
   the skills already require
