"""Report what a repo's issue-to-release pipeline still owes: the release bot, the
recent releases, the environments shipmill operate runs, and the issue intake.

Usage: watch_state.py <owner/repo> [--repo-dir PATH] [--releases N] [--grace MIN]
                      [--tool SPEC] [--incident-label LABEL] [--json]
                      [--bot-login LOGIN] [--trusted-only]
                      [--role NAME=FILLER[,FILLER...] ...] [--no-host] [--no-trends]
                      [--snapshot FILE] [--now TIME]
       watch_state.py <owner/repo> --host {sessions,shipmill} [--host-wide] [--repo-dir PATH] [--json]
       watch_state.py <owner/repo> (--tier N [--known FILE] [--patch FILE] | --sweep) [--repo-dir PATH] [--json] ...

Release bot (a repo with .github/shipmill.toml). "The default branch" in this help is the branch
releases land on: the config's top-level branch, else GitHub's default branch (#694); it is the
one branch fetched, and every read at origin/<branch> reads it.
  BOT_FAILED      the bot's latest finished run failed (cancelled runs are ignored:
                  a newer push cancels the settle wait on purpose)
  BOT_STALLED     a shipmill bot in release mode has a release due now, no run of
                  its workflow is queued or running, and none started in --grace minutes
  BOT_PLAN_FAILED a shipmill bot's `shipmill plan --event schedule --dry-run` on the default
                  branch failed with its own `shipmill: ` error (a CHANGELOG it refuses, say;
                  any other failure, such as uvx's, still exits 2): that error line, and the
                  plan to run in the checkout to see it. The watch reads the plan as no release
                  due and reads the rest; the release workflow's own plan stops at the same error
  BOT_OK          none of these; BOT_NONE when the repo has no bot (it releases by "tag X",
                  or its config sets mode = "off" and it has no release workflow)
  WORK_BRANCH_STALE  for a shipmill bot: a shipmill/v* work branch on origin while no run of
                  the workflow is unfinished (asked by status, however old), so no run owns it: a
                  run cancelled before its cleanup job left it, and each later run stops
                  at it unless its prepare job may list the runs (actions: read)

A red default branch (spec 079; GitHub's default branch, read by github-pr-triage's
base_red.py --json with the --bot-login, run once in the checkout; a run that fails exits 2):
  BASE_RED        <branch>@<sha7> for every reading but GREEN, its detail the state in words
                  and the numbers it names (`rerun due`, `rerun running`, `culprit #N`,
                  `candidates #A #B`, `no green in the last 30 commits`), then `repair open:
                  #R` and `asked in #Q` when the reading has them; and `green again, close #Q`
                  for a GREEN reading while the question issue is open. Its fix: land the
                  repair, answer the question, rerun the failed runs, wait for a running
                  rerun, close the question, or github-pr-triage, whose ci-failures.md says
                  what to do. An action; an agent's row only under [autonomy] revert propose
                  or act (default observe), and then for green again or a reading with
                  neither a repair nor a question open, save a rerun still running

The watch never reads worktrees (spec 044): `shipmill factory` reports the kept ones.

Milestones (spec 022; for a shipmill bot whose config has a lane with milestone = true, from
`uvx shipmill==<version> --repo <repo-dir> milestones --json`, never run without one):
  MILESTONE_WAITING   a goal's milestone with no open issues whose specs aren't built or
                  shipped, with what holds it (reported, never an action: the build work is
                  the factory's)
  MILESTONE_OVERTAKEN an open milestone with open issues whose version a stable tag already
                  took: the version the lane cuts next, and the fix, the rename to it
                  through `shipmill gh api -X PATCH` (an action, never an agent's by itself)
  MILESTONE_RELEASED an open milestone with no open issues whose version a stable tag took:
                  its release shipped it (spec 068), and the fix closes it through `shipmill
                  gh api -X PATCH ... -f state=closed` (an action, never an agent's by itself)
  MILESTONE_MISSING no open milestone is titled a stable version above the newest stable
                  tag: the version the lane cuts next, and the fix that creates its milestone,
                  the maintainer's step (D-32; reported with its fix, never an action)
  A milestones read the planner failed is a warning on stderr with no row; a failing
  `shipmill milestones`, or JSON it can't read, stops the watch (exit 2)

Each of the --releases newest version tags (default 3):
  NOT_PUBLISHED   the package is on PyPI but this version isn't, --grace minutes after
                  the tag
  PUBLISHING      the same, inside --grace
  PREDATES_PUBLISH  the same, for a tag created before the package's first upload to
                  PyPI (the earliest file of any release): cut before the repo published,
                  so nothing to repair (reported, never an action)
  PUBLISHED       PyPI lists it; NO_REGISTRY when the package isn't on PyPI at all
  The watch posts no notice on a fixed issue and reports none missing (D-69, #921)

Hold and postmortems (a repo with a shipmill config):
  HOLD            an open shipmill-hold issue, with who opened it and when (reported, never
                  an action by itself: a person stopped the factory on purpose)
  POSTMORTEM_DUE  an issue labelled [operate] incident_label (default "incident") closed as
                  completed (not as not planned or a duplicate) that no docs/postmortems/*.md
                  on the default branch names in an "Incident: owner/repo#N" line (or the
                  issue's URL, or "#N" for the repo itself), read through the GitHub
                  contents API, not the checkout

Class of service (spec 070; only for a config with an [agents] table): the open issues labelled
both opportunity and planned (an accepted opportunity, D-10) are listed, and for those carrying
expedite or fixed-date one GraphQL read takes their milestone's due date, their sub-issues, and
their newest label events. A class label counts only when the newest labeled event adding it
names a person (a User, not a Bot or the --bot-login) as its actor; one the App added, or whose
actor can't be read, counts as no label. With both labels counting the opportunity reads as
standard. Each row is an action for the maintainer, never an agent's, and in no --tier:
  CLASS_CONFLICT  both expedite and fixed-date count; fix "remove one of `expedite` and
                  `fixed-date` from #N"
  FIXED_DATE_AT_RISK  a fixed-date opportunity whose milestone is due in 2 days or fewer (UTC
                  dates), or past, with an open sub-issue or none at all, as `#N due
                  YYYY-MM-DD, K build issues open`; fix "expedite #N or move its milestone's due
                  date"
  FIXED_DATE_NO_DATE  a fixed-date opportunity in no milestone, or in one without a due date;
                  fix "set the due date of #N's milestone"

Config upgrades (a repo with a shipmill config; spec 014's shipmill-upgrade issues, each
opened by its upgrade pair, spec 160; one of shipmill's with no pair, such as one in the legacy
spelling, is unread: an upgrade issue all the same, so never in ISSUES, with no row, since
nothing says which upgrade it proposes):
  UPGRADE_PENDING an open upgrade issue an agent session takes up now, as #N with the
                  upgrade's id and what the session does: ask the maintainer (the
                  [autonomy] upgrade default, propose, and act under an open shipmill-hold),
                  open the pull request (act), take up a trusted reply to its question, or
                  close it as not planned when a pull request from the repo's own
                  shipmill/upgrade-<id> branch closed unmerged. None under observe, nor for an
                  issue labelled shipmill-upgrade-later ("not now") or with an open pull request
                  closing it. One labelled needs-decision whose question has no trusted reply
                  is in NEEDS_DECISION instead. Upgrade issues are never in ISSUES or
                  ISSUES_OPEN. With --trusted-only, one the release workflow opened as the
                  Bot github-actions[bot], with both the label and the pair, reads as above
                  (D-30); one triage_state.py reads as UNTRUSTED (opened by neither an OWNER,
                  MEMBER, or COLLABORATOR, the --bot-login, nor so by the release workflow)
                  stays in UNTRUSTED and nothing else (D-16)

The direction (spec 034; only for a config with an [agents] table, which nothing reads
without): `git cat-file -e origin/<branch>:docs/product.md` after the fetch of the default
branch, and when it is there `shipmill --repo <repo-dir> product check --ref origin/<branch>
--local` (this repo's own file, never a product home's); any other failure of either stops
the watch (exit 2). The direction issues (labelled shipmill-direction, open and closed, one
REST read) are read only while the file is absent, and the pull requests from shipmill/direction only while one is open:
  DIRECTION_MISSING  subject docs/product.md: the file is absent, or product check refuses it
                  (its first problem). The fix names where the question stands: the open
                  direction issue's URL, the open shipmill/direction pull request's (the repo's
                  own, never a fork's), with neither the github-ship-watch skill, and for a
                  refused file `shipmill product check`. An action (exit 1), never an
                  agent's: the answer is the maintainer's (D-34)
  DIRECTION_PENDING  while the file is absent, what a session does: open the direction
                  question (no direction issue at all), or on the oldest open one, #N: ask the
                  maintainer (no needs-decision label), take up the answer (labelled, a trusted
                  reply after its question), or close it as not planned (a pull request from
                  the repo's own shipmill/direction closed unmerged since it was opened or
                  last reopened, read from its events only then). None while its question
                  waits (it is in NEEDS_DECISION), while a shipmill/direction pull request is
                  open, or for a refused file. An agent's row
  A direction issue closed for any reason, with none open and no file, is a decline: no row,
  and TRIAGE_MODE adds "no direction: declined in #N"

Operations (only when the config declares environments; read from the
deployments and issues shipmill operate writes):
  OPERATE_FAILED  the latest finished run of the workflow that calls shipmill's operate.yml
                  failed (cancelled runs are ignored)
  UNHEALTHY       an environment's newest "shipmill health" deployment status is a failure
  PROMOTION_DUE   an open "Ready to promote" proposal issue, with its approve command; or a
                  `from` environment operate would promote (act) or propose promoting
                  (propose, or the hold) now if it ran: its source baked a release
                  (bake_minutes since its success, or since the first health status after
                  a failed check), it is behind that release and never tried it, and
                  deploy.<name> autonomy isn't observe; yet no operate workflow runs on a
                  schedule (no caller, no schedule in it, or no run in the last hour).
                  Unlike operate, it doesn't look for a deploy run started on the tag that
                  hasn't made its deployment yet, so a hand-started deploy can read as due
                  for those few minutes
  INCIDENT_OPEN   an open issue labelled [operate] incident_label (default "incident"),
                  with its age and the pull requests linked to close it; one whose body
                  opens with no `incident` pair is noted that shipmill operate doesn't read
                  it, as one it opened before spec 160 (close it once resolved, D-199)
  DEPLOYMENTS_FORBIDDEN  a deployments or deployment-statuses read failed on GitHub's
                  "Resource not accessible by integration (HTTP 403)": the token's GitHub App
                  has no deployments: read (#973). One row per repo, subject the repo, naming
                  the environments not read; their UNHEALTHY and deployment-based
                  PROMOTION_DUE rows are skipped this pass, and the rest of the report stands
                  (proposal issues and incidents are read as usual). The fix: grant
                  deployments: read in the App's settings and accept it on the installation
                  (shipmill/shipmill#968). Reported, never an action by
                  itself, and never an agent's; any other failure of these reads (a 5xx, a
                  404, another 403) still exits 2

Intake (github-issue-triage's triage_state.py):
  ISSUES          issues needing triage action, counted by state. One ISSUES row more per
                  approved spec nobody split (spec 053), subject its file: `SPEC_UNSPLIT
                  S-NNN <title> (docs/specs/NNN-<slug>.md): approved, no build issues, no open
                  issue follows it`, for a spec at origin/<branch> (read with git ls-tree and
                  cat-file after the fetch, never the working tree, parsed by
                  github-issue-triage's specs.py) whose status is approved, whose Issues
                  section lists no build issue, and that no open issue follows: none links its
                  file in its body (triage_state.py's "specs") and none reads BLOCKED or
                  UNBLOCKED on the pull request that added it (the newest commit of the branch
                  adding the file, `git log --diff-filter=A`, and its merged pull requests, one
                  `gh api repos/<repo>/commits/<sha>/pulls`, read only for a spec the rest
                  leave). Its fix is /shipmill:github-issue-triage <repo>; an agent's row. The
                  spec is merged content of the default branch, so the row is read with
                  --trusted-only too, and an open issue that links the spec follows it whoever
                  opened it (it is in UNTRUSTED for a person then). triage_state.py's
                  STALE_HANDOFF issues, a person's item whose sub-issue parent closed (#1313),
                  are an ISSUES row of their own, `STALE_HANDOFF #N ...`, its fix "close it or
                  say why it still waits on the maintainer: /shipmill:github-issue-triage
                  <repo>"; an agent's row. With [agents], triage_state.py runs with
                  --parked-days, the config's [agents] parked_days (default 7, 0 never; a
                  value not an integer from 0 to 90 exits 2 naming the key), so an issue
                  triaged with nothing pending on which nothing happened that long is in
                  ISSUES as PARKED_DUE #N, which tier 6 hands (spec 092)
  ISSUES_OPEN     the other open issues, by state: in progress, blocked, triaged, or
                  postponed, less the ones NEEDS_DECISION and UNTRUSTED list (reported,
                  never an action by itself). A person's item waiting on its assignees
                  (WITH_PERSON, spec 017) names them, then its roles' teams (spec 036),
                  which may stand alone: WITH_PERSON #N (@login ... @org/team ...). An
                  upstream report, which waits outside (spec 038), is listed here only, as
                  UPSTREAM #N, or UPSTREAM_UNOWNED #N when nobody linked or took it
                  (#1487): never in ISSUES, NEEDS_DECISION, or an agent row. With
                  [agents], an open direction issue (spec 034: labelled shipmill-direction,
                  written by shipmill with its direction pair or, a legacy one, none, opened
                  by an OWNER, MEMBER, or COLLABORATOR or the --bot-login, which triage_state.py marks
                  "direction": true on its line) is in neither ISSUES nor ISSUES_OPEN
  PRS_OPEN        open non-draft pull requests (reported, never an action by itself),
                  less the ones NEEDS_DECISION, UNTRUSTED, and PRS_PARKED list, as #N each:
                  first the ones labelled needs-decision whose question has a trusted reply,
                  oldest reply first, then the rest (S-122-4). Its fix follows the
                  config's [autonomy] land as shipmill reads it (spec 040: default propose;
                  with none of triage, fix, and land set, act when the [agents] prompt says
                  "merge when green" or "land"; an open shipmill-hold issue turns act into
                  propose): none under act, a person merges the ones labelled shipmill-ready
                  under propose, [autonomy] land named under observe, and adding [agents]
                  without one
  LAND_DUE        with [land.window] (spec 056), the oldest of the pull requests PRS_OPEN would
                  list that carry its queued_label (by the newest LabeledEvent adding it), when
                  `shipmill window --json` reads the window open and next_merge now or earlier:
                  #N <title>: the land window is open; queued since <time>. An action whose fix
                  is /shipmill:github-pr-triage <repo>, the landing session's where [autonomy]
                  land isn't observe, never an agent row's
  LAND_QUEUED     each other such pull request, #N <title>: <why>, the why being the next
                  opening, the spacing, or behind #M (reported, never an action by itself). A
                  queued pull request is in neither PRS_OPEN nor, without the window, read at
                  all: `shipmill window` and one GraphQL read of the queued ones' newest label
                  events run only while one is open
  PRS_PARKED     open non-draft pull requests that are a person's item, labelled human or
                  role:<name> with an assignee, as WITH_PERSON #N (@login ...) (reported,
                  never an action: no session starts for one, #853); one with the label and
                  no assignee stays in PRS_OPEN, for a session to assign. Under [autonomy]
                  land = "propose", the ones labelled shipmill-ready wait on a person's merge
                  and follow as TO_MERGE #N, after a "; " when both parts are there:
                  WITH_PERSON #4 (@a); TO_MERGE #12 (spec 061). One that depends on an item
                  still open (its reading's depends= or a waits-on pair, S-160-23), or one
                  whose state can't be read, follows as WAITS_ON #N (owner/repo#M ...), never
                  in PRS_OPEN or the land window's queue (spec 041, #1645); --tier 3 prints
                  this row too
  AGENT_DRAFT     open draft pull requests the --bot-login authored (D-67, #914) with nothing
                  open on them: no needs-decision question waiting on a reply and no hold
                  comment naming an item still open. An agent's row: a session marks each
                  ready and lands it (github-pr-triage). A person's draft is in no row
  AGENT_DRAFT_HELD  those still held, as #N (question) or #N (owner/repo#M), the question
                  one in NEEDS_DECISION too (reported, never an action by itself)
  NEEDS_DECISION  issues and pull requests labelled needs-decision whose question has no
                  reply, as #N only (triage_state.py's rule, applied to pull requests'
                  comments too): a person owes the answer, so an action, but never an
                  agent's. A pull request with a trusted comment after its question that no
                  reading covers yet is not in it: a session reads that first (S-160-13)
  VETOED          issues and pull requests, open, closed, or merged, whose decision taken at
                  notify (spec 030, labelled decided) holds an unanswered trusted veto, as #N
                  only: the issues triage_state.py reads as VETOED (a closed one's line says
                  "closed": true), the open pull requests labelled decided (their comments read
                  only then, by triage_state.py's rule), and the closed and merged ones labelled
                  decided and updated in the last 14 days (one gh pr list; with --trusted-only,
                  never a fork's). An agent's row: the gate starts a session to take the veto up.
                  One in it is in no other row; an item labelled decided without such a veto
                  reads as it would without the label
  UNTRUSTED       with --trusted-only, the issues triage_state.py reads as UNTRUSTED, the
                  open plan issues the --bot-login didn't open (PLANS), the outsiders'
                  requests and opportunities (SPEC_DUE, FEEDBACK_DUE), and the pull
                  requests whose head is in a fork, as #N only (reported, never an
                  action: an interactive session takes them up, D-16)
  PLANS           goals' plans that need a session (spec 028), from product-intake's
                  `intake_state.py --json`, run once per repo in the checkout with the
                  --bot-login, and with --plans (with --tool when given, [agents] wip as
                  --wip, and the --role flags) only when the checkout has docs/product.md:
                  PLAN_DUE with its goals (G-n),
                  PLAN_ANSWERED, PLAN_ACCEPTED, PLAN_DONE (a finished plan whose
                  outcome is due, spec 097), and PLAN_HOLD_MET (a held plan whose
                  condition was met, its re-check due, spec 098; a PLAN_HELD plan is in
                  no row), and PLAN_REPLACED (an older open plan of a goal, spec 106) with
                  their plan issues (#N); with --goals and --projects beside --plans (spec
                  106), GOAL_OVERDUE with its goals, GOAL_PROPOSAL_DUE and NEEDS_GOAL with
                  their opportunities, and PROJECT_START_DUE, PROJECT_IDLE, and
                  PROJECT_STOP_DUE with their heads; each state and holder those rows may
                  carry is checked, and one intake_state.py could not print stops the watch.
                  The autonomy line may carry the product's "projects" (S-106-28); the session
                  runs product intake. With --trusted-only, an open plan issue the
                  --bot-login didn't open is in none of these and in UNTRUSTED, and in no
                  other row (D-16). A --tier or --sweep read runs intake without the goal
                  triggers (D-165), so its PLANS row has no PLAN_DUE and no GOAL_OVERDUE,
                  which read spec 027's goal report: the gate hands the rest in tier 7, and
                  the weekly retro's full report hands a goal's PLAN_DUE
  PLAN_OPEN       from the same run (#1680): the plan issues intake_state.py reads
                  PLAN_OPEN, as #N, each waiting on the maintainer's answer, as fleet.py
                  queue lists them: one the --bot-login opened, or an OWNER, MEMBER, or
                  COLLABORATOR (its "association"); with --trusted-only, the --bot-login's
                  alone. Report-only, never an action or an agent's: only the maintainer
                  answers a plan. The --sweep read and --tier 7 print it too, with a
                  PLAN_STATE row of those plans' answer dates alone, as rows no tier hands,
                  so the gate's records name them (S-149-8). A plan noted "unclear
                  accept asked" (spec 096) is in no plan row: its question is
                  NEEDS_DECISION's while it waits. A plan intake_state.py reads
                  PLAN_OVERDUE, past its answer date (spec 106), is in this row too
  PLAN_FILED      from the same run (#1724): the accepted plans intake_state.py reads
                  PLAN_FILED whose note names kept items with another parent (D-114), each
                  `#N(another parent: #a, #b)`, trusted as PLAN_OPEN; the gate's walk
                  reads what such a plan waits on from it. Report-only,
                  never an action or an agent's, and in no --tier or --sweep read; the
                  PLANS row still lists no filed plan (S-096-13)
  GOALS           from the same run (spec 110), in the full report only: each goal's
                  measure reading from its "goal-report" line, in the direction's order,
                  `G-n <status>`, ` (<value_text>)` when it has one, `, <K> weeks` when
                  met_weeks is above 0, `, <state>` (written, planned, overdue, met,
                  dropped) from the goal's GOAL_* row for a goal of kind goal, and
                  `, stalled <N> weeks` when stalled, joined by "; ". Report-only, never an
                  action or an agent's, and in no --tier or --sweep read. A goal-report
                  line with a missing key, a status outside met, not met, no data, and no
                  measure, a goal id that isn't G-<n>, or a met_weeks or weeks_unserved
                  that isn't a non-negative integer stops the watch (exit 2)
  DIRECTION_DUE   from the same run (spec 110): each goal due for a direction proposal,
                  `G-n met for 4 weeks` (a measure line met 4 weeks in a row) or `G-n
                  stalled for 3 weeks` (a goal of kind goal or of no kind that stalled; a
                  measure never), once each, as met when both; none for a goal the
                  direction marks met or dropped. A goal is left out while an issue titled
                  either `Direction: G-n met for 4 weeks` or `Direction: G-n stalled for 3
                  weeks`, opened by an OWNER, MEMBER, or COLLABORATOR or the --bot-login,
                  is open or closed as not planned: the titles are read in one gh api
                  search/issues per read, and only when a goal is due. An action and an
                  agent's: the session opens each goal's Direction issue. In the full
                  report alone (D-165): a --tier or --sweep read reads no goal's trigger,
                  so no gate tick builds the goal report; the weekly retro opens them
  PLAN_HELD, GOAL_STATE, PLAN_STATE, PROJECT_STATE, OPPORTUNITY_STATE
                  were read by `--item` and `--open-items` alone, which spec 161 dropped
                  with `status --item`, `status --summary` and `queue` (D-205); no read
                  prints them now
  SPEC_DUE        from the same intake_state.py run (spec 074): `ACCEPTED #N ...`, every
                  opportunity the maintainer accepted that triage hasn't taken, oldest first;
                  the session runs github-issue-triage's spec gate on each. An agent's row at
                  any [autonomy] intake level
  FEEDBACK_DUE    from the same run: `NEW_FEEDBACK #N ...`, the requests triage handed to
                  intake (their "handed" not null) at least FEEDBACK_AFTER (24 hours) before
                  the read, oldest hand-off first; one intake pass groups them all. A request
                  handed over later, one triage never handed over, a discussion, and a
                  request intake reads HELD (waiting for room under [agents] outcomes, spec
                  101) are in no row; a held one reading NEW_FEEDBACK again keeps its hand-off
                  time. The autonomy line may carry the product's "outcomes" (spec 101),
                  checked and otherwise unused. Under [autonomy] intake = "observe"
                  (intake_state.py's autonomy line) it is report-only: the full report
                  prints it, and no --tier or
                  --sweep read does; under propose it is an agent's row. With --trusted-only,
                  a request or opportunity whose opener is neither an OWNER, MEMBER, or
                  COLLABORATOR nor the --bot-login is in neither row and in UNTRUSTED (D-16).
                  Both rows name issue numbers only, never a title or body
  CHAIN_NO_GATE   an item of a chain one of the repo's open issues belongs to (spec 017,
                  github-issue-triage's chains.py show --trusted-only, run once over the open
                  issues but the ones read as UNTRUSTED or closed, and never reading or
                  following an issue whose author is neither an OWNER, MEMBER, or COLLABORATOR
                  of this repo (in another repo: its owner or collaborator) nor the
                  --bot-login, D-16) that is ready, linked to another item, and in a
                  repo whose .github/shipmill.toml has no [agents] table, or that has none:
                  nothing takes it up, so the chain stalls there. One row per item, naming it
                  and its repo; an action for a person (a gate there, or the item done by
                  hand), never an agent's
  CHAIN_CYCLE     a cycle that same chains.py show run marks (spec 041: open issues each
                  holding the next, so none can start) with an item outside this repo: one
                  row per distinct cycle, its subject the loop's first item, its detail the
                  loop ("a -> b -> a"). A cycle wholly in this repo gets none: its triage
                  reads CYCLE and a session asks. An action for a person (which link is
                  wrong), never an agent's
  CHAIN_UNREADABLE  the chain walk failed (a gh error, an issue past a page of labels or
                  relations, a config it can't parse, a malformed reference in a row's ref
                  or cycle): one row naming the item the error names (else the repo) and
                  the error's first line, in place of the CHAIN_NO_GATE and CHAIN_CYCLE
                  rows, while the rest of the watch stands; an action for a person, never
                  an agent's
  CHAIN_STALLED   in the full report only (never under --tier or --sweep), from that same
                  chains.py show run (spec 086): one row per head idle 7 days or more, a head
                  an open issue that holds 1 or more open issues (held) and waits for neither
                  items nor cycle (waiting_for); subject its reference, detail `holds K open
                  issue(s), no event for D day(s), waits for <waiting_for>`, fix chains.py show
                  on it. A malformed held, waiting_for, or idle_days is CHAIN_UNREADABLE.
                  Reported, never an action and never an agent's: it leaves the exit code as
                  it was

Upstream reports (spec 038; only in a home repo's checkout, whose config has [product] repos,
from github-issue-triage's `upstream_state.py <repo>`, run in the checkout with the
--bot-login; never run without [product] repos, and then none of these rows appear):
  UPSTREAM_DUE    the reports the coordinator acts on, as owner/repo#N by state: ROUTE_DUE
                  (route it to the owning repos), ANSWERED (route it by the maintainer's
                  answer), CLOSE_DUE (every child closed: close it with its summary),
                  VERIFY_DUE (a report with a ## Check whose children closed: run it),
                  CHECK_FAILED (its check failed: file the fix as a new child; spec 042).
                  An agent's row: the gate starts the coordinator's session for it
  UPSTREAM_ASKED  the reports whose needs-decision question has no reply, as owner/repo#N:
                  the maintainer owes the answer, so an action, never an agent's
  UPSTREAM_UNTRUSTED  the reports whose author is neither an OWNER, MEMBER, or COLLABORATOR
                  of their repo nor the --bot-login, as owner/repo#N (reported, never an
                  action: an interactive session takes them up, D-16)
  UPSTREAM_UNREADABLE  upstream_state.py failed (a gh error, `shipmill gh --product` refusing,
                  a config it refuses): one row with the error's first line, in place of the
                  rows above, while the rest of the watch stands; an action for a person,
                  never an agent's

PyPI's window (#597; the pinned `uvx shipmill==<version>` form only, never --tool's):
  PYPI_WAIT       uv found no shipmill==<version> on PyPI (its "there is no version of" resolution
                  error), even run once more as `uvx --refresh-package shipmill ...`, since a
                  release's tag moves minutes before PyPI serves it and uv caches the index up to
                  10 minutes: one row per version, naming the reads it stands in for (the release
                  plan, worktrees, milestones, the direction, plans and feedback (the one
                  intake_state.py run), upstream reports; with --trusted-only, a
                  plans read takes the issues and pull requests with it, since its untrusted plan
                  issues aren't known), with the release's publish.yml run as the fix. The rest of
                  the watch stands; reported, never an action by itself, and never an agent's

--bot-login and --trusted-only go through to triage_state.py: the login shipmill's
sessions write as (whose comment is the question, and whose issue is trusted), and the
trust filter of an unattended gate. The config's [product] home (spec 038) goes through
as --home, which words an upstream report's note, and in the home repo (its config has
[product] repos) the repo itself does, whose coordinator routes its reports (#1487); a home
that isn't owner/name exits 2.
Each --role flag (spec 036: a role's resolved fillers, one per role, maintainer included, as
`shipmill roles --flags` prints them) goes through to triage_state.py as given, so a person's
item reads ASSIGN_DUE (an ISSUES action) rather than NO_ASSIGNEE, and to intake_state.py
--plans, so a plan answer the --bot-login relays for a maintainer counts (D-68); flags
triage_state.py would refuse exit 2 before anything is read.

Trends (spec 078; only in the full report, with or without --no-host, for a config with a
[trends] section: one `trends.py <owner/repo> --repo-dir <repo-dir> --json` run in the checkout,
never under --tier, --sweep, or --host, nor with --no-trends; a config without [trends] makes
no trends read):
  DRIFT           one row per configured series trends.py reads at the report tier, subject the
                  series: `<newest> against mean <mean>, <deviation>σ over <N> buckets of <D>d:
                  <diagnosis>` (`flat baseline` in place of the deviation when the baseline is
                  flat), the diagnosis the up to 3 workflows or pull requests trends.py names;
                  its fix the trends.py command that prints the whole report. None for a series
                  at log, ok, or no data. Reported, never an action and never an agent's: it
                  leaves the exit code as it was, and no gate tick reads it (D-58). A trends.py
                  failure stops the watch (exit 2) like any other read

Repository settings:
  BRANCH_DELETE_OFF  delete_branch_on_merge is off: merged pull request branches stay on
                  GitHub, and a stacked pull request isn't retargeted when the one under it
                  merges. A person turns it on (shipmill-setup's setup_state.py --fix does), so
                  an action but never an agent's; no row while it is on

Workflows:
  RUNS_ACTIVE     a queued or running workflow run of any workflow, one row each, with its
                  status, age, event, branch, and link (reported, never an action by itself),
                  then, after "; ", what its jobs do (#1014): `running: <job> since HH:MM UTC`
                  for each job in progress, `no job started`, `no job running` between its
                  jobs, or `jobs unreadable` when GitHub refuses the jobs read (403, 404); any
                  other failure of that read exits 2. A run queued behind another run's
                  running job on the one runner is waiting, not stalled. Only the full report
                  reads it, one jobs read per active run; a --tier or --sweep read doesn't

Agents (all reported, never an action by itself):
  TRIAGE_MODE     how far the gate's sessions go: the effective triage, fix, and land levels,
                  each with its source as `shipmill autonomy` reads it (config, default,
                  prompt, or hold), then the rest of [agents], less the prompt and the
                  deprecated prs; "no [agents]" without one
  AGENT_SESSION   a Claude Code session on this host working the repo, one row each, from
                  `claude agents --json`: a gate session (named "shipmill <owner/repo>") or one
                  whose folder is in the checkout, with its kind, status, and age
  LOOP            on a Mac, the launchd job running `shipmill gate` for the repo: its
                  interval, whether it runs now, its last exit code, and its log's last
                  decision; "none" without one. A /loop or a /schedule routine lives in a
                  session or the cloud, where no script reads it
  HOST_UNKNOWN    the agent sessions weren't read: claude isn't on PATH (a cloud session)
  GATE_SESSIONS_DEAD  on a Mac, the gate log's last decision is SESSION_DEAD: its last
                  session ended other than ok, on a usage limit, an authentication failure,
                  or with no result without an error, however long it ran (spec 089; an
                  interactive one: claude agents lists it failed, or done within 60 s),
                  with how many did so
                  in a row and the session log's last line. A person clears it (`claude auth
                  login`, or reading the session's log or `claude logs <id>`), so an action
                  but never an agent's
  GATE_IDLE       one row per hand the gate marked idle (spec 061): an issue or pull request
                  its last session wrote nothing on, which the gate hands to no session until
                  it changes on GitHub; and, before a walk past retry_hours marks it so, per
                  hand whose session ended ok and whose subject GitHub shows unchanged since
                  the hand (its updatedAt, a pull request's head and check rollup; one query
                  per 50 such hands, none without one, #2085). Read from handed.json in the state directory of the
                  gate's folder (launchd's working directory, else
                  ~/.local/share/shipmill/gates/<owner>/<name>, else tmp/shipmill-gate beside
                  the main checkout, else the checkout), <git rev-parse --git-common-dir>/
                  shipmill; oldest first. Subject the hand's `<kind> #<N>`; detail `idle since
                  <YYYY-MM-DD HH:MM> UTC (<age> ago): session <id> wrote nothing on it; waits
                  for a change`, its end by spec 092 (S-092-14) under the config's [agents]
                  idle_days (default 3 with an [agents] table, 0 never): `waits on
                  <owner/repo>#<N>` in place of `waits for a change` for a hand whose waits
                  names the item its subject's newest waits-on marker by the bot named (D-111),
                  which the gate's walk reads as a wait on that item; for a
                  hand that will be due (no waits, no wake, idle_days not 0) `waits for a
                  change, or is handed again <YYYY-MM-DD HH:MM> UTC to name what it waits on`,
                  idle_days after the hand; for a hand with wake, handed once on time, `session
                  <id>, handed it after <n> d idle, wrote nothing on it; waits for a change`.
                  With idle_days = 0 and no waits it reads as spec 061 words it. No file, or
                  no idle hand, no row; a handed.json that isn't the
                  JSON object of hands the gate writes exits 2. In the full report and
                  --no-host, never --tier, --sweep, or --host. Reported, never an action
  GATE_PAUSED     spec 089: the credential the gate's sessions use (its job's --claude-token
                  file, else ~/.config/shipmill/claude-token, else the login) is paused, so
                  no gate on the host starts a session with it. Read from
                  $XDG_STATE_HOME/shipmill/claude/<credential>.json (~/.local/state without
                  XDG_STATE_HOME; for a gate on launchd, as its job's EnvironmentVariables
                  set it, not the shell), the credential named by 16 hex digits of the token file's
                  SHA-256, never the token. Subject the cause, limit or auth; detail `until
                  <YYYY-MM-DD HH:MM> UTC, or once /usage shows room: ...` for a limit (its
                  resetsAt, or retry_hours after it began), `until the token changes: ...` for
                  an auth pause on a token file, `until claude auth status reports a login:
                  ...` on the login. Fix: the token's (`claude setup-token`) or `claude auth
                  login` for auth, none for a limit. Spec 100: a job with --anthropic-api-key
                  names its key file's credential the same way; detail `until <YYYY-MM-DD
                  HH:MM> UTC: ...` for a limit, `until the key changes: ...` for auth, whose
                  fix creates a Console API key. A lifted pause, a limit past its time, or
                  a token or key file the gate refuses (CLAUDE_AUTH), no row. Spec 095: the host's
                  pause too, read from $XDG_STATE_HOME/shipmill/host/<cause>.json: subject
                  github_limit, detail `until gh api rate_limit shows room, <YYYY-MM-DD HH:MM>
                  UTC by the clock: ...`, no fix; subject disk, detail `until 2.0 GiB free:
                  ...`, its fix freeing space. A lifted one, no row. Where GATE_IDLE is;
                  reported, never an agent's
  GATE_RETRY      spec 089: one row per hand in handed.json an error end's backoff holds,
                  soonest first: subject the hand's key (`<kind> #<N>`, or the item gate.json
                  names for its fingerprint), detail `after <YYYY-MM-DD HH:MM> UTC: <n> error
                  ends in a row`. The gate hands it again by itself. Where GATE_IDLE is;
                  reported, never an agent's
  GATE_NO_GITHUB  S-095-9: one row per hand in handed.json whose session ended no_github,
                  every gh and shipmill gh call it made refused or failing: subject as
                  GATE_RETRY's, detail `session <id> never reached GitHub: ...`, its fix the
                  gate's allowlist, [agents.sandbox], or GitHub token, and the session's log.
                  Where GATE_IDLE is; reported, never an agent's
  GATE_CHECKOUT_MISSING  on a Mac, one row per gate job on the host, this repo's or another's
                  (each dev.shipmill.gate.*.plist in ~/Library/LaunchAgents, no other plist),
                  whose WorkingDirectory is not a folder: launchd exits 78 before shipmill
                  gate runs, so the gate never reports it (#1155). Subject the job's label;
                  detail its repo (the owner/name after gate in its ProgramArguments), the
                  missing folder, and launchctl's last exit code when it has one. The fix adds
                  the folder back as a worktree of its main checkout and kickstarts the job
                  when the folder is <main>/tmp/shipmill-gate and <main> is a git checkout;
                  when it is ~/.local/share/shipmill/gates/<owner>/<name> for the job's repo
                  (#1156), the same from the person's checkout of the repo, named
                  <its checkout>; else writes the job again with shipmill launchd from a
                  fresh clone. A gate
                  plist that isn't one, or names no one repo after gate, or no
                  WorkingDirectory, exits 2. An action for a person, never an agent's, and
                  in no tier

Gate setup (the config's [agents] table):
  GATE_NO_APP     an [agents] prompt with no app_id: no GitHub App is connected, so the
                  gate's sessions write as the host's gh login (their PRs, comments, and
                  commits read as the maintainer's, who can't approve them). A person
                  connects one with shipmill-setup's step 3 under The gate (app-create,
                  then app_id in [agents]), so an action but never an agent's (D-98); no
                  row without a prompt, with app_id, or with identity = "host". With
                  identity = "none" it says the gate's sessions stop at their first
                  write: remove the prompt, or choose an App or identity = "host"

shipmill on this host (from `claude plugin list --json` and `claude plugin marketplace list --json`):
  SHIPMILL_VERSION   the latest shipmill release (the ref of the marketplace entry on
                  shipmill/shipmill's default branch, spec 031; an entry without a github
                  source and a vX.Y.Z ref exits 2), the shipmill@shipmill plugin's installs
                  that apply to the repo (user scope, and local or project scope in the
                  checkout or the gate's launchd working directory, each taken as the project
                  Claude Code loads it as: a linked worktree's main checkout), the gate's
                  checkout's own installs (tmp/shipmill-gate,
                  ~/.local/share/shipmill/gates/<owner>/<name>, the launchd working directory,
                  or the checkout itself when it is a linked worktree: Claude Code keys an
                  install on each), the install a session in the gate's folder loads
                  ("a session loads <scope> <version> (<project>)": the most specific scope
                  installed for its project, local, project, user, then managed; ", older
                  than <latest>" when it lags, which the gate reports and still starts
                  sessions on, spec 031), and the marketplace's source when it isn't
                  shipmill/shipmill (reported, never an action)
  SHIPMILL_OUTDATED  the user-scope install when it is older than the latest release, with
                  its one update, run anywhere: `claude plugin marketplace update shipmill &&
                  claude plugin update shipmill@shipmill --scope user` (Claude Code updates
                  from its local copy of the marketplace, which may predate the release; spec
                  039). A project- or local-scope install is never this row: it is counted
                  in PLUGIN_SHADOWING. One more
                  row, subject "shipmill on PATH" (#583), when the person's CLI differs from
                  the install a session loads: the first `shipmill` on PATH outside the
                  environment running the check (a folder whose shipmill resolves into it, or
                  into a uvx run's environment in uv's cache, is skipped), asked `shipmill
                  --version` with only PATH and HOME and 10 s; older, or exiting non-zero
                  ("predates shipmill --version"), or never answering in time or starting
                  ("doesn't answer shipmill --version"), or exiting 0 with anything but
                  `shipmill X.Y.Z` ("answers shipmill --version with '<its first line>'",
                  #628), its fix is `uv tool upgrade shipmill`, newer the install's update.
                  No row without one on PATH or without an install a session loads. An
                  action for a person, never an agent's
  PLUGIN_SHADOWING  one row, subject "plugin keyed", for the project- and local-scope
                  installs of shipmill@shipmill keyed on the repo's main checkout, its linked
                  worktrees, or its gate checkouts, at any version; with --host shipmill
                  --host-wide, on any folder of the host (spec 039, #764); none, no row. Each
                  shadows the user install in its folder. The detail
                  gives their count, lowest and highest versions, folders, and how many of
                  those are missing; the fix is `uvx shipmill==<the plugin's version>
                  plugin-clean`, after `claude plugin install shipmill@shipmill --scope user`
                  on a host with no user install. An action for a person, never an agent's
  SKILL_SHADOWED  one row per link or copy of a shipmill skill (a folder name under skills/)
                  in ~/.claude/skills or ~/.agents/skills, a folder with a SKILL.md (a broken
                  link or a plain file loads as nothing), that doesn't resolve into the
                  plugin's cache (~/.claude/plugins/cache/shipmill): a prompt's /<name> loads
                  it, not the plugin's (#236). The fix, removing it or calling the skill as
                  /shipmill:<name>, is a person's in their home folder: an action, never an
                  agent's

Every gh call goes through gh_call.py, beside this script: a gh read (the watch never writes
GitHub) that fails on a server or network error (HTTP 5xx, a timeout, a reset or refused
connection, an unexpected EOF) is run once more after 5 seconds; when that fails too, the
watch exits 2 with an error line ending "transient GitHub API error: rerun". An auth,
not-found, rate-limit, or any other failure stops it at once, save a deployments read GitHub
refuses the App, the DEPLOYMENTS_FORBIDDEN row (#973).

--incident-label names the label the repo's incidents carry, in place of the config's
[operate] incident_label (fleet.py passes a fleet file's incident_label this way).

--json prints one JSON object per row: state, subject, detail, and agent, true when the
row needs an agent (BOT_FAILED, BOT_STALLED, WORK_BRANCH_STALE, NOT_PUBLISHED,
ISSUES, PLANS, OPERATE_FAILED, INCIDENT_OPEN, UPGRADE_PENDING, DIRECTION_PENDING, UPSTREAM_DUE, VETOED,
SPEC_DUE, DIRECTION_DUE, and FEEDBACK_DUE but under intake = "observe"; a BASE_RED row by its reading and
[autonomy] revert, above): the rows
shipmill gate starts a
session for. A waiting
item is in no agent row, so it neither starts a session nor changes the gate's fingerprint.
Each line has a fix too (spec 011): the one line that clears the row, an exact command where
one exists (every gh naming the repo, every git its checkout with -C), else the decision to
make; null for a row with nothing to clear. Every action row, HOLD, UNTRUSTED,
UPSTREAM_UNTRUSTED, PYPI_WAIT, DEPLOYMENTS_FORBIDDEN, MILESTONE_MISSING, and DRIFT carry one, and PRS_OPEN unless
[autonomy] land is act with [agents].
A fix is built from the repo, numbers, run ids, tags, paths, and config keys, never from an
issue's or a pull request's text (D-16). The table prints it on an indented "fix:" line
after its row, unless the row's detail already ends with it. The PRS_OPEN line also has
heads, each listed pull request's number (a string) mapped to its head commit's SHA, so a
push to one changes the gate's fingerprint (#546); the table never prints it.

Expedite rows (spec 070, S-070-3; a --tier 3 or --tier 6 read with an [agents] table and a
LAND_DUE, PRS_OPEN, AGENT_DRAFT, or `STATE #N ...` ISSUES row): the read lists the open issues
labelled opportunity, planned, and expedite once, and only with one, reads their label events
and sub-issues in one GraphQL query and, with a pull request row, each such pull request's
closing issues in one more. An expedite outcome is an opportunity of class expedite (its
expedite label added by a person, and no fixed-date a person added beside it) and its
sub-issues. Each row naming one of them, or a pull request closing one, is cut in two: an
expedite row of those, whose --json line has "expedite": true, and the row of the others as
it was; the gate's walk takes an expedite row before the tier's standard rows. A row naming
none stays whole, and no other row or read ever has the key.

Impact (spec 086; a --tier 4 or --tier 6 read with an ISSUES row naming issues): the read runs
one github-issue-triage chains.py show --json --trusted-only over the repo's open issues (tier
6's from its triage read, tier 4's from one gh issue list of their numbers), and each ISSUES
row's --json line gains "impact": [[number, held], ...] for each of its issues that holds 1 or
more open issues, most held first, then the number; [] for none. The gate's walk takes the
rows of tiers 4 and 6 whose issues hold the most first. A walk that fails adds its
CHAIN_UNREADABLE row and leaves every impact [], so the tier's rows still print in their
order. No other read prints the key.

Holds and incidents lead the report. Exit 0 when nothing needs action, 1 when any
BOT_FAILED, BOT_STALLED, BOT_PLAN_FAILED, WORK_BRANCH_STALE, NOT_PUBLISHED,
ISSUES, PLANS, OPERATE_FAILED, UNHEALTHY, PROMOTION_DUE, INCIDENT_OPEN, POSTMORTEM_DUE,
NEEDS_DECISION, BRANCH_DELETE_OFF, SHIPMILL_OUTDATED, GATE_NO_APP, DIRECTION_MISSING, GATE_SESSIONS_DEAD,
GATE_CHECKOUT_MISSING, SKILL_SHADOWED, PLUGIN_SHADOWING, UPGRADE_PENDING, DIRECTION_PENDING, CHAIN_NO_GATE, CHAIN_CYCLE,
CHAIN_UNREADABLE, MILESTONE_OVERTAKEN, MILESTONE_RELEASED,
UPSTREAM_DUE, UPSTREAM_ASKED, UPSTREAM_UNREADABLE, VETOED, AGENT_DRAFT, LAND_DUE, CLASS_CONFLICT,
FIXED_DATE_AT_RISK, FIXED_DATE_NO_DATE, SPEC_DUE, DIRECTION_DUE, BASE_RED, or FEEDBACK_DUE (not under intake =
"observe") row is present, 2
on bad input or a git, gh, or uvx failure (a failing `shipmill
milestones`, or a failing intake_state.py; a `shipmill plan` failing with its own
`shipmill: ` error is the BOT_PLAN_FAILED row instead, and uv finding no pinned version the
PYPI_WAIT row), and on a missing or malformed
.claude-plugin/plugin.json (spec 031).
Needs git, an authenticated gh, and uvx (for a shipmill bot's plan and milestones, a
direction's check and its plans); claude on PATH only for the rows that read live sessions
and plugin installs.

--host sessions or --host shipmill prints only that section's rows of this host, as `shipmill
factory` reads them (spec 044): the AGENT_SESSION (or HOST_UNKNOWN) and GATE_CHECKOUT_MISSING rows, or the
SHIPMILL_VERSION, SHIPMILL_OUTDATED, PLUGIN_SHADOWING, and SKILL_SHADOWED rows. It reads none
of the pipeline: no fetch, no issue, pull request, or run; exit 1 when a row it prints is an
action row, as above. PLUGIN_SHADOWING counts only the keyed installs on the repo's main
checkout, its linked worktrees, and its gate checkouts; --host-wide, with --host shipmill,
counts every one on the host, as `shipmill factory` reads it (#764). --no-host is the full
report without those two sections, which
`shipmill status` reads with --host, each on its own, so a failing `claude` or marketplace
read is one factory check's error rather than the report's end (#745); the gate's launchd
rows (LOOP, GATE_SESSIONS_DEAD) and GATE_IDLE stay in it; GATE_CHECKOUT_MISSING, a host-wide row, is the
sessions section's.

--tier N and --sweep are the reads shipmill gate's walk makes (spec 046), and print no host
row and no report-only row, save tier 3's PRS_PARKED (S-061-11), on which no session starts.
The gate walks seven tiers in order and stops at the first item no
session has taken: 1 INCIDENT_OPEN, OPERATE_FAILED; 2 BASE_RED, BOT_FAILED, NOT_PUBLISHED,
WORK_BRANCH_STALE, BOT_STALLED; 3 LAND_DUE, PRS_OPEN; 4 VETOED and triage's DECIDED; 5 UPGRADE_PENDING,
UPSTREAM_DUE; 6 triage's other action states and SPEC_UNSPLIT; 7 DIRECTION_PENDING, PLANS,
SPEC_DUE, FEEDBACK_DUE (D-69 retired tier 8, UNANNOUNCED; D-165 took DIRECTION_DUE out of the
gate, to the weekly retro). --tier N prints that
tier's rows, and NEEDS_DECISION in tiers 3 and 4, where the gate's headless notifications
read it; its ISSUES rows are one per triage state, `STATE #N ...`. Tier 2 reads BASE_RED
first, from base_red.py only when --known's base_read is true or absent (spec 079: the gate
sets it when the default head's check rollup fails or its last reading wasn't GREEN), reads
NOT_PUBLISHED for the newest tag alone, and leaves BOT_STALLED to the sweep; tier 3 reads the
open pull requests and one batched GraphQL read of the comments of those labelled
needs-decision or decided, and the land window's queue as the full report does; tier 4 runs
triage_state.py --label needs-decision --label decided, less a DECIDED read from a relay;
tier 6 runs triage_state.py on every open issue, and gives its DECIDED read from a relay with
the label off, then fetches the landing branch and gives SPEC_UNSPLIT (spec 053), read on
every tier 6 read, not on a sweep: a spec merging or an issue changing is a change the gate's
check sees. Its --json ISSUES rows carry "start", each candidate's start record by number as
triage_state.py gives it (spec 130, S-130-11), and its candidates triage reads BLOCKED are one
ISSUES_OPEN row `BLOCKED #N ...` with theirs, no action and no agent's, so the walk neither
hands nor takes it. With [agents] wip it runs triage_state.py --wip N and adds one
ISSUES_IN_PROGRESS row `#N ...` (maybe empty), no action: the agents' issues triage_state.py
counts in progress, which the gate's wip clause counts (spec 130, S-130-9); tiers 5 and 7 read
as --sweep does, below. No --tier or --sweep read builds spec
027's goal report (D-165, superseding D-125): with --trusted-only, tiers 4 and 6 read the plan
issues with intake_state.py --no-goal-triggers, and tiers 5 and 7 and the sweep run it with
--plans --projects --no-goal-triggers, so no gate tick runs retro.py gather --goals or takes
its lock, and their PLANS row has no goal's PLAN_DUE; the full report alone reads the goals
whole. --sweep prints the timed sections' rows: BOT_STALLED, UPGRADE_PENDING, UPSTREAM_DUE,
DIRECTION_PENDING, PLANS, SPEC_DUE, and FEEDBACK_DUE (FEEDBACK_DUE only under intake =
"propose"), the same rows the full report gives in those states, from their own reads alone
(SWEPT_READS, #2494): the repo view and the landing branch's fetch, then the release
workflow's last runs and shipmill plan, the open shipmill-upgrade issues (their comments and
declined pull requests as upgrade_rows reads them, and with --trusted-only one GraphQL read
of their openers), upstream_state.py with [product] repos, the direction's state with
[agents], and intake_state.py without the goal triggers. No triage, pull request, tag or
PyPI, milestone, incident, hold, or work-branch read: the change check the gate's sweep
forces is their floor (D-58). Tiers 5 and 7 read the same way.
--known FILE (with --tier)
holds what the gate's change check read already: GitHub's default branch, whether a hold is
open, the open pull requests, the open incidents, and the newest workflow runs, so tiers 1
and 3 make no gh read of them again, and base_read or not; a workflow none of those runs
belongs to is read with gh run list.

--snapshot FILE (spec 103) is a gate session's first read: FILE is the snapshot.json the gate
wrote before it launched the session, the rows its walk's tiers printed and its sweep's. They
are printed, as --json or the table, with one stderr line `read from the gate's snapshot of
<at> (tiers <span>)`, only when the snapshot is fresh: it is the JSON the gate writes, taken
less than 15 minutes ago with this run's --role, --trusted-only, and --bot-login, of this
repo, and precheck.py, run again now, reads every one of its reads unmoved; then no other read
is made.
Anything else reads the state as without --snapshot, after one stderr line `snapshot not used:
<why>`. It goes with the full report alone, never --tier, --sweep, or --host, and no other
state script takes it: a read before a write stays fresh.

--patch FILE (spec 103, with --tier 6 alone) passes FILE, the gate's snapshot.json, to
triage_state.py --patch, which reads again only the open issues that changed since the tier 6
readings FILE keeps (triage_state.py's help says which), keeps the rest, writes them back, and
reads every open issue when it can't patch; each of its `tier 6 patch drift: ...` lines goes
on to stderr. The tier's rows are those a read without it prints.

Every shipmill command runs as `uvx shipmill==<version>`, the version in the plugin's own
.claude-plugin/plugin.json three folders above scripts/ (spec 031), or as `uvx --from <tool>
shipmill` with --tool.

The logic of skills/github-ship-watch/scripts/watch_state.py, moved into the package as it
was (spec 148, S-148-7): that file keeps the guard and a shim, and `shipmill state watch` calls
main here in process.
"""

import argparse
import contextlib
import datetime as dt
import functools
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import traceback
from collections.abc import Callable, Container, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from types import ModuleType
from typing import Any

from shipmill import item_rules, model, release_marks, script_commands, thread_output
from shipmill.bundle import skills_dir

# the config reader, moved to shipmill.config (#3115), re-exported for this module and its callers
from shipmill.config import AGENT_DEFAULTS as AGENT_DEFAULTS
from shipmill.config import AGENT_STAGES as AGENT_STAGES
from shipmill.config import AUTONOMY as AUTONOMY
from shipmill.config import INCIDENT_LABEL as INCIDENT_LABEL
from shipmill.config import LANDS as LANDS
from shipmill.config import PRODUCT_KEYS as PRODUCT_KEYS
from shipmill.config import TOML_HEADER as TOML_HEADER
from shipmill.config import AgentLevel as AgentLevel
from shipmill.config import Config as Config
from shipmill.config import Environment as Environment
from shipmill.config import Refused as Refused
from shipmill.config import agent_level as agent_level
from shipmill.config import agent_levels as agent_levels
from shipmill.config import agent_levels_toml as agent_levels_toml
from shipmill.config import agents_table as agents_table
from shipmill.config import agents_table_toml as agents_table_toml
from shipmill.config import autonomy_level as autonomy_level
from shipmill.config import autonomy_string_310 as autonomy_string_310
from shipmill.config import blank as blank
from shipmill.config import checked_home as checked_home
from shipmill.config import checked_repos as checked_repos
from shipmill.config import config as config
from shipmill.config import deploy_autonomy_toml as deploy_autonomy_toml
from shipmill.config import environments_310 as environments_310
from shipmill.config import environments_toml as environments_toml
from shipmill.config import held_land as held_land
from shipmill.config import held_level as held_level
from shipmill.config import incident_label_310 as incident_label_310
from shipmill.config import incident_label_toml as incident_label_toml
from shipmill.config import land_autonomy_toml as land_autonomy_toml
from shipmill.config import product_home as product_home
from shipmill.config import product_home_toml as product_home_toml
from shipmill.config import product_repos as product_repos
from shipmill.config import product_table_310 as product_table_310
from shipmill.config import revert_autonomy_toml as revert_autonomy_toml
from shipmill.config import revert_level as revert_level
from shipmill.config import standalone_toml as standalone_toml
from shipmill.config import toml_string as toml_string
from shipmill.config import toml_tables as toml_tables
from shipmill.config import triage_home as triage_home
from shipmill.config import upgrade_autonomy_toml as upgrade_autonomy_toml
from shipmill.config import upgrade_level as upgrade_level
from shipmill.domain import author as author_rules
from shipmill.domain.gate import (
    watch_expedite,
    watch_facts,
    watch_host,
    watch_landing,
    watch_operate,
    watch_plugin,
    watch_questions,
    watch_release,
    watch_row,
    watch_tiers,
    watch_waits,
)
from shipmill.domain.gate.gate_records import End as End
from shipmill.domain.gate.start_record import Start, hold_of, parse_start

# the rows' rules, lifted into domain (spec 169, slices 18 and 19), re-exported for this module and its callers
from shipmill.domain.gate.watch_expedite import CLASS_LABELS as CLASS_LABELS
from shipmill.domain.gate.watch_expedite import CLASS_STATES as CLASS_STATES
from shipmill.domain.gate.watch_expedite import EXPEDITE_LABEL as EXPEDITE_LABEL
from shipmill.domain.gate.watch_expedite import FIXED_DATE as FIXED_DATE
from shipmill.domain.gate.watch_expedite import FIXED_DATE_LABEL as FIXED_DATE_LABEL
from shipmill.domain.gate.watch_expedite import OPPORTUNITY_LABEL as OPPORTUNITY_LABEL
from shipmill.domain.gate.watch_expedite import PLANNED_LABEL as PLANNED_LABEL
from shipmill.domain.gate.watch_expedite import STANDARD as STANDARD
from shipmill.domain.gate.watch_expedite import Opportunity as Opportunity
from shipmill.domain.gate.watch_expedite import class_rows as class_rows
from shipmill.domain.gate.watch_expedite import classed as classed
from shipmill.domain.gate.watch_expedite import expedite_marked as expedite_marked
from shipmill.domain.gate.watch_expedite import listed_numbers as listed_numbers
from shipmill.domain.gate.watch_facts import KNOWN_PR_FIELDS as KNOWN_PR_FIELDS
from shipmill.domain.gate.watch_facts import PR_FIELDS as PR_FIELDS
from shipmill.domain.gate.watch_facts import Issue as Issue
from shipmill.domain.gate.watch_facts import Known as Known
from shipmill.domain.gate.watch_facts import Run as Run
from shipmill.domain.gate.watch_facts import Tag as Tag
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_facts import ago as ago
from shipmill.domain.gate.watch_facts import parse_time as parse_time
from shipmill.domain.gate.watch_host import gate_app_rows as gate_app_rows
from shipmill.domain.gate.watch_host import gate_label as gate_label
from shipmill.domain.gate.watch_host import loop_row as loop_row
from shipmill.domain.gate.watch_landing import ASKED as ASKED
from shipmill.domain.gate.watch_landing import Comments as Comments
from shipmill.domain.gate.watch_landing import HoldStates as HoldStates
from shipmill.domain.gate.watch_landing import Queue as Queue
from shipmill.domain.gate.watch_landing import Queued as Queued
from shipmill.domain.gate.watch_landing import Window as Window
from shipmill.domain.gate.watch_landing import asked as asked
from shipmill.domain.gate.watch_landing import land_rows as land_rows
from shipmill.domain.gate.watch_operate import PROPOSAL_LABEL as PROPOSAL_LABEL
from shipmill.domain.gate.watch_operate import PROPOSAL_SEARCH as PROPOSAL_SEARCH
from shipmill.domain.gate.watch_operate import ActiveRun as ActiveRun
from shipmill.domain.gate.watch_operate import Current as Current
from shipmill.domain.gate.watch_operate import Deployment as Deployment
from shipmill.domain.gate.watch_operate import Job as Job
from shipmill.domain.gate.watch_operate import Status as Status
from shipmill.domain.gate.watch_operate import bake_start as bake_start
from shipmill.domain.gate.watch_operate import current_deployment as current_deployment
from shipmill.domain.gate.watch_operate import deployments_forbidden_row as deployments_forbidden_row
from shipmill.domain.gate.watch_operate import operate_idle as operate_idle
from shipmill.domain.gate.watch_operate import operate_start as operate_start
from shipmill.domain.gate.watch_operate import postmortem_named as postmortem_named
from shipmill.domain.gate.watch_operate import postmortem_rows as postmortem_rows
from shipmill.domain.gate.watch_operate import proposal_issues as proposal_issues
from shipmill.domain.gate.watch_operate import unhealthy_row as unhealthy_row
from shipmill.domain.gate.watch_operate import unpromoted_row as unpromoted_row
from shipmill.domain.gate.watch_plugin import ANSWER_SHOWN as ANSWER_SHOWN
from shipmill.domain.gate.watch_plugin import USER_UPDATE as USER_UPDATE
from shipmill.domain.gate.watch_plugin import PathCli as PathCli
from shipmill.domain.gate.watch_questions import DIRECTION as DIRECTION
from shipmill.domain.gate.watch_questions import UPGRADE_LABEL as UPGRADE_LABEL
from shipmill.domain.gate.watch_questions import Direction as Direction
from shipmill.domain.gate.watch_questions import Upgrades as Upgrades
from shipmill.domain.gate.watch_questions import declined as declined
from shipmill.domain.gate.watch_questions import triage_directions as triage_directions
from shipmill.domain.gate.watch_questions import unread_upgrade as unread_upgrade
from shipmill.domain.gate.watch_questions import upgrade_id as upgrade_id
from shipmill.domain.gate.watch_questions import upgrade_open as upgrade_open
from shipmill.domain.gate.watch_release import PlanFailed as PlanFailed
from shipmill.domain.gate.watch_release import merged_waits as merged_waits
from shipmill.domain.gate.watch_release import pypi_wait_row as pypi_wait_row
from shipmill.domain.gate.watch_row import ACTION as ACTION
from shipmill.domain.gate.watch_row import AGENT as AGENT
from shipmill.domain.gate.watch_row import BASE_RED as BASE_RED
from shipmill.domain.gate.watch_row import EXPEDITABLE, HELD_ISSUES, IN_PROGRESS_ISSUES, ISSUES, WatchRow, row_text
from shipmill.domain.gate.watch_row import FIX_INDENT as FIX_INDENT
from shipmill.domain.gate.watch_row import FIXED as FIXED
from shipmill.domain.gate.watch_tiers import ACTIVE as ACTIVE
from shipmill.domain.gate.watch_tiers import BASE_LIMIT as BASE_LIMIT
from shipmill.domain.gate.watch_tiers import LEAD as LEAD
from shipmill.domain.gate.watch_tiers import TIERS as TIERS
from shipmill.domain.gate.watch_tiers import UNFINISHED as UNFINISHED
from shipmill.domain.gate.watch_tiers import UNREAD_INCIDENT as UNREAD_INCIDENT
from shipmill.domain.gate.watch_tiers import VETOED as VETOED
from shipmill.domain.gate.watch_tiers import BaseReading as BaseReading
from shipmill.domain.gate.watch_tiers import Due as Due
from shipmill.domain.gate.watch_tiers import hold_rows as hold_rows
from shipmill.domain.gate.watch_tiers import ordered as ordered
from shipmill.domain.gate.watch_tiers import skill_fix as skill_fix
from shipmill.domain.gate.watch_tiers import work_branch_rows as work_branch_rows
from shipmill.domain.gate.watch_waits import Subject as Subject
from shipmill.domain.grammar import WORK_BRANCH as WORK_BRANCH
from shipmill.domain.items import label_registry
from shipmill.domain.items.item_text import Ref
from shipmill.domain.items.label import HOLD as HOLD_LABEL
from shipmill.errors import ReleaseError
from shipmill.forge import permission as forge_permission
from shipmill.forge import watch_reads
from shipmill.forge.pinned_cli import NO_VERSION as NO_VERSION
from shipmill.forge.pinned_cli import PINNED as PINNED
from shipmill.forge.pinned_cli import no_version as no_version
from shipmill.forge.pinned_cli import pinned as pinned
from shipmill.forge.pinned_cli import unserved as unserved
from shipmill.forge.watch_reads import COMMENTS_CHUNK as COMMENTS_CHUNK
from shipmill.forge.watch_reads import ISSUE_LIMIT as ISSUE_LIMIT
from shipmill.forge.watch_reads import SYMLINK_MODE as SYMLINK_MODE
from shipmill.forge.watch_reads import DeploymentsForbidden as DeploymentsForbidden
from shipmill.forge.watch_reads import pypi_json as read_pypi
from shipmill.forge.watch_reads import shown_command as shown_command

# how this shipmill names itself, moved to shipmill.plugin_pin (#3132), re-exported for this module and its callers
from shipmill.plugin_pin import PLUGIN_JSON as PLUGIN_JSON
from shipmill.plugin_pin import PLUGIN_VERSION as PLUGIN_VERSION
from shipmill.plugin_pin import gh_call_module as gh_call_module
from shipmill.plugin_pin import gh_writer as gh_writer
from shipmill.plugin_pin import package_command as package_command
from shipmill.plugin_pin import plugin_version as plugin_version
from shipmill.plugin_pin import shipmill_cli as shipmill_cli
from shipmill.policy.autonomy import Autonomy, Hold, Stage, StageKind
from shipmill.policy.release import Mode
from shipmill.policy.settings import Settings
from shipmill.policy.settings import load as load_settings
from shipmill.policy.table import Invalid
from shipmill.scripts import precheck
from shipmill.state import triage
from shipmill.store import watch_checkout as checkout_reads
from shipmill.store import watch_host as host_reads
from shipmill.store.gate_records import HANDED
from shipmill.store.watch_checkout import gate_home as gate_home
from shipmill.store.watch_checkout import main_checkout as main_checkout
from shipmill.store.watch_checkout import operate_caller as operate_caller
from shipmill.store.watch_checkout import package_name as package_name
from shipmill.store.watch_host import HOST_PAUSES as HOST_PAUSES
from shipmill.store.watch_host import LAUNCH_AGENTS as LAUNCH_AGENTS
from shipmill.store.watch_host import credential_name as credential_name
from shipmill.store.watch_host import key_file as key_file
from shipmill.store.watch_host import launchctl_print as launchctl_print
from shipmill.store.watch_host import own_environments as own_environments
from shipmill.store.watch_host import path_shipmill as path_shipmill
from shipmill.store.watch_host import shadow_rows as shadow_rows
from shipmill.store.watch_host import token_file as token_file
from shipmill.store.watch_host import token_named as token_named

SKILLS = skills_dir()
# the scripts the watch's reads name as their commands' programs, from the command table: each
# read runs its module in this process (in_process_read), starting no child (spec 148, #2879)
TRIAGE_STATE = SKILLS / "github-issue-triage" / "scripts" / "triage_state.py"
CHAINS = SKILLS / script_commands.COMMANDS[script_commands.SCRIPT]["chains"]
UPSTREAM_STATE = SKILLS / "github-issue-triage" / "scripts" / "upstream_state.py"
INTAKE_STATE = SKILLS / script_commands.COMMANDS[script_commands.STATE]["intake"]


# intake_state.py's plan states (spec 028): the ones that make it exit 1, in its order, and the rest
# PLAN_DONE: spec 097; PLAN_HOLD_MET (a held plan's re-check) and PLAN_HELD, no action: spec 098
# PLAN_REPLACED (spec 106): an older open plan of a goal, its session closes it for the newer one
PLAN_ACTION = (
    "PLAN_DUE",
    "PLAN_ANSWERED",
    "PLAN_ACCEPTED",
    "PLAN_DONE",
    "PLAN_HOLD_MET",
    "PLAN_REPLACED",
)
# PLAN_OVERDUE (spec 106): an open plan past its answer date, no action, still the maintainer's
PLAN_STATES = frozenset(
    {*PLAN_ACTION, "PLAN_WAITS", "PLAN_OPEN", "PLAN_OVERDUE", "PLAN_HELD", "PLAN_FILED", "PLAN_DECLINED"}
)
PLAN_OVERDUE = "PLAN_OVERDUE"
# #1680: the report-only row of the plans waiting on the maintainer's answer, intake_state.py's
# PLAN_OPEN, and the fix fleet.py queue asks of one (its ASKED[PLAN]; tests/test_status_plan_waits.py
# keeps the two equal)
PLAN_OPEN = "PLAN_OPEN"
PLAN_OPEN_FIX = "answer the goal plan"
# #1724: the report-only row of the accepted plans intake_state.py reads PLAN_FILED whose kept
# items of this repo have another parent (D-114, so none is the plan's child), each
# `#N(another parent: #a, #b)` from its note; no session, no tier, no action
PLAN_FILED = "PLAN_FILED"
ANOTHER_PARENT = re.compile(r"(?:^|; )another parent: (#[1-9]\d*(?:, #[1-9]\d*)*)(?:; |$)")
# Spec 096: intake_state.py's PLAN_OPEN note once the session asked about an unclear accept; the
# plan's question is NEEDS_DECISION's then, never the PLAN_OPEN row's
UNCLEAR_ACCEPT_ASKED = "unclear accept asked"
# #2100: intake_state.py's PLAN_OPEN or PLAN_OVERDUE note of an accepted plan whose body was edited
# after the accept, its answer date after it; the PLAN_STATE part marks it ` edited`
EDITED_AFTER_ACCEPT = "edited after accept"
GOAL_ID = re.compile(r"G-[1-9]\d*")
# Spec 106: intake_state.py's --goals rows ("goal-state"), its --projects rows ("project"), and
# its opportunity states that name a goal; each that starts a session is a PLANS action
GOAL_STATES = frozenset({"GOAL_PROPOSED", "GOAL_WRITTEN", "GOAL_PLANNED", "GOAL_MET", "GOAL_DROPPED", "GOAL_OVERDUE"})
GOAL_HOLDERS = frozenset({"maintainer", "agent", "projects"})  # or null, a met or dropped goal's
GOAL_ACTION = ("GOAL_OVERDUE",)
PROJECT_ACTION = ("PROJECT_START_DUE", "PROJECT_IDLE", "PROJECT_STOP_DUE")
PROJECT_STATES = frozenset(
    {
        "PROJECT_HELD",
        "PROJECT_ACTIVE",
        "PROJECT_FOCUS",
        "PROJECT_CLOSING",
        "PROJECT_CLOSED",
        "PROJECT_STOPPED",
        *PROJECT_ACTION,
    }
)
PROJECT_HOLDERS = frozenset({"start", "agents", "maintainer", "checker", "agent"})  # or null, a closed head's
# GOAL_PROPOSAL_DUE opens the goal proposal, NEEDS_GOAL's session asks once which goal it serves;
# spec 111's GOAL_GONE and DECLINE_RECHECK name an id the direction no longer lists
OPPORTUNITY_ACTION = ("GOAL_PROPOSAL_DUE", "NEEDS_GOAL", "GOAL_GONE", "DECLINE_RECHECK")
OPPORTUNITY_GOAL_STATES = frozenset({*OPPORTUNITY_ACTION, "ACCEPTED_INTO", "GOAL_PROPOSED"})
# every state the PLANS row lists, in its order
PLANS_ACTION = (*PLAN_ACTION, *GOAL_ACTION, *OPPORTUNITY_ACTION, *PROJECT_ACTION)
# a goal's horizon, a date or a release version, as the direction writes it
HORIZON = re.compile(r"[\w.+-]+")
# each goal's, plan's, and project head's state from one intake_state.py run (item_states);
# since --item and --open-items went (D-205), only the sweep prints PLAN_STATE's waiting plans
# (plans_open, S-149-8)
GOAL_STATE = "GOAL_STATE"
PLAN_STATE = "PLAN_STATE"
PROJECT_STATE = "PROJECT_STATE"
# #2009: an accepted opportunity's state by the goal its accept names (spec 106), ACCEPTED_INTO
# and GOAL_PROPOSED alike, no PLANS action; no read prints its row since --item and
# --open-items went (D-205)
OPPORTUNITY_STATE = "OPPORTUNITY_STATE"
OPPORTUNITY_ITEM_STATES = ("ACCEPTED_INTO", "GOAL_PROPOSAL_DUE", "GOAL_PROPOSED", "NEEDS_GOAL")
# Spec 110: intake_state.py's --plans --goals "goal-report" lines, one per goal of the direction
# from spec 027's report, the full report's GOALS row (report-only) and the DIRECTION_DUE action
GOALS = "GOALS"
DIRECTION_DUE = "DIRECTION_DUE"
GOAL_REPORT_KEYS = frozenset(
    {"kind", "goal", "goal_kind", "status", "value_text", "met_weeks", "stalled", "weeks_unserved", "ended"}
)
GOAL_REPORT_STATUSES = frozenset({"met", "not met", "no data", "no measure"})
GOAL_MEASURED = frozenset({"met", "not met", "no data"})  # a goal with a measure line (spec 027)
GOAL_KINDS = frozenset({"goal", "measure"})  # spec 105's kinds, or null
GOAL_ENDED = frozenset({"met", "dropped"})  # spec 106's goal state in the direction, or null
# spec 027's thresholds, as intake_state.py passes them to its report: the N of a Direction title
MET_WEEKS = 4
STALLED_WEEKS = 3
# the Direction issues a retro or a DIRECTION_DUE session opens, read in one search per sweep
DIRECTION_SEARCH = 'in:title "Direction:"'
# a closing head whose check issue is closed, as intake_state.py --projects notes it
CHECKED_NOTE = re.compile(r"check #[1-9]\d* closed; the head is open")
# intake_state.py's PLAN_WAITS note while a plan of the product is overdue (S-106-9)
OVERDUE_NOTE = re.compile(r"^plan ([\w.-]+/[\w.-]+#[1-9]\d*) overdue$")
OVERDUE_REF = re.compile(r"[\w.-]+/[\w.-]+#[1-9]\d*")
NOTE_NUMBER = re.compile(r"(?<![\w/#])#([1-9]\d*)\b")
# spec 074: intake_state.py's feedback lines the watch places, the kinds they come in, its intake
# levels, the wait after triage's hand-off before an intake pass is due, and the trusted openers
FEEDBACK_STATES = frozenset({"NEW_FEEDBACK", "ACCEPTED"})
FEEDBACK_KINDS = frozenset({"issue", "discussion", "opportunity"})
INTAKE_LEVELS = ("observe", "propose")
FEEDBACK_AFTER = dt.timedelta(hours=24)
TRUSTED_ASSOCIATIONS = author_rules.TRUSTED  # D-16; trust itself is `trusted_row` (D-223)


def trusted_row(association: object, login: object) -> bool:
    """D-16 as D-223 refines it, for a row's or an issue's association and its author's login:
    an OWNER, MEMBER or COLLABORATOR, or a person with write access where it reads NONE or
    CONTRIBUTOR to the token that read it (the --bot-login is each caller's own rule)"""
    if not isinstance(association, str):
        return False
    return author_rules.trusted(association, login if isinstance(login, str) else None)


# triage_state.py's person's item under a closed parent (#1313), and what clears it
STALE_HANDOFF = "STALE_HANDOFF"
STALE_FIX = "close it or say why it still waits on the maintainer"
POLICY = Path(".github/shipmill.toml")
# a GitHub login, as a WITH_PERSON line's assignees name them: the row shows nothing else (D-16)
LOGIN = model.LOGIN  # read whole (fullmatch)


# triage_state.py's logic, for its needs-decision rule (one rule for issues and pull requests) and
# for the tiers' reads, called in process (S-148-7): the package's shipmill.state.triage
TRIAGE = triage
# S-127-3: read from triage_state.py's STATES, never kept by hand. TRIAGE_ACTION: its ACTION,
# the issue states a walk tier hands, which make it exit 1; BY_PULL_REQUEST: the action states
# this script hands by a row other than ISSUES (VETOED its own, and AGENT_DRAFT the pull
# request's own row, D-67, #914, the issue listed in ISSUES_OPEN)
ISSUE_ROW: str = item_rules.ISSUES_ROW
TRIAGE_ACTION = frozenset(r.name for r in item_rules.STATES if r.tier is not None)
BY_PULL_REQUEST = frozenset(r.name for r in item_rules.STATES if r.tier is not None and r.row != ISSUE_ROW)
Row = watch_row.made  # the watch's way to make a row; its type is WatchRow
READY_LABEL = label_registry.READY  # a pull request a person may merge
# shipmill's question for a missing direction (spec 034): triage_state.py's label and rule
# (direction_issue), one definition for the watch and for triage
DIRECTION_LABEL: str = TRIAGE.DIRECTION_LABEL
# git cat-file -e's error for a path its ref lacks (LC_ALL=C); any other failure is a failure
GIT_ABSENT = re.compile(r"^fatal: path '[^']*' (?:does not exist|exists on disk, but not) in '")


gh_call = gh_call_module()
gh_read = gh_call.gh_read
GH_FIELDS = gh_call.GH_FIELDS


def spawn(
    cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """A child script run once; the script runs its own gh calls through gh_call. Without an env
    of its own it gets the place's, the gate's read token in an in-process read (S-148-12). The
    reads in_process_read knows run in this process instead, in cwd and with that env"""
    given = gh_call.placed(env)
    where = working_folder(cwd)
    called = in_process_read(cmd, where, given)
    if called is not None:
        return called
    return subprocess.run(
        cmd, cwd=where, env=None if given is None else dict(given), capture_output=True, text=True, check=False
    )


CALLER = "watch_state.py"  # S-155-2: the caller its gh calls' ledger lines name


def run(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    return checked(cmd, gh_call.run(cmd, cwd, env, caller=gh_call.script_caller(CALLER, env)))


def working_folder(cwd: Path | None = None) -> Path | None:
    """The folder a command or an in-process read runs in: cwd when given, else the folder
    gh_call.working placed (watch.main's cwd, #3136), else None, this process's own"""
    placed = gh_call.placed_cwd(cwd)
    return None if placed is None else Path(placed)


def on_path(name: str) -> str | None:
    """shutil.which on the PATH a command started now gets (gh_call.environ: the place's, else
    this process's)"""
    return shutil.which(name, path=gh_call.environ().get("PATH"))


def capture(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    called = in_process_read(cmd, working_folder(), gh_call.placed(None))
    if called is not None:
        return called
    proc: subprocess.CompletedProcess[str] = gh_call.run(cmd, caller=gh_call.script_caller(CALLER))
    return proc


def in_process_read(
    cmd: Sequence[str], cwd: Path | None, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str] | None:
    """Spec 148 (The gate reads in process): the reads of chains.py, base_red.py, intake_state.py
    and upstream_state.py, which only read, called in this process as triage's is
    (triage_in_process) rather than started as a child: the run their process would have
    returned, or None for any other command, which spawn and capture start. Each reads the folder
    cwd as its child read the folder it ran in, None this process's own: chains as its checkout,
    upstream as its here, intake as its place, whose children start with env, the environment the
    child would have had (#2879)"""
    words = list(cmd)
    if words[: len(BASE_RED_COMMAND)] == list(BASE_RED_COMMAND):
        base_red = importlib.import_module("shipmill.scripts.base_red")
        return main_in_process(
            f"{base_red.__name__.rpartition('.')[2]}.py", base_red.main, words[len(BASE_RED_COMMAND) :]
        )
    program, rest = words[:2], words[2:]
    if program == [sys.executable, str(CHAINS)]:
        chains = importlib.import_module("shipmill.scripts.chains")
        return main_in_process(CHAINS.name, functools.partial(chains.main, checkout=cwd), rest)
    if program == [sys.executable, str(UPSTREAM_STATE)]:
        return moved_in_process(("state", "upstream"), rest, cwd)
    if program == [sys.executable, str(INTAKE_STATE)]:
        intake = importlib.import_module("shipmill.state.intake")
        proc: subprocess.CompletedProcess[str] = intake.in_process(rest, cwd, env)
        return proc
    return None


def moved_in_process(words: tuple[str, ...], rest: Sequence[str], cwd: Path | None) -> subprocess.CompletedProcess[str]:
    """A command that moved to shipmill.commands run in this process on the checkout cwd, the working
    folder when None: the run its process would have returned, its output its own (spec 169)"""
    from shipmill import commands  # noqa: PLC0415 - the runner loads the views, which few reads need
    from shipmill.commands import entry  # noqa: PLC0415

    out, err = io.StringIO(), io.StringIO()
    found = commands.Found(words, commands.MOVED[words], (*(() if cwd is None else ("--repo", str(cwd))), *rest))
    code = entry.execute(found, out, err)
    return subprocess.CompletedProcess(["shipmill", *words, *rest], code, out.getvalue(), err.getvalue())


def checked(cmd: list[str], proc: subprocess.CompletedProcess[str]) -> str:
    """The command's output; a failed command stops the watch (exit 2)"""
    if proc.returncode != 0:
        sys.stderr.write(f"error: {shown_command(cmd)}: {script_commands.child_failure(proc)}\n")
        raise SystemExit(2)
    return proc.stdout


class PypiWait(Exception):
    """The pinned shipmill isn't on PyPI as uv sees it, even with its index refreshed (#597)"""

    def __init__(self, version: str) -> None:
        super().__init__(version)
        self.version = version


def pinned_run(cmd: list[str], execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture) -> str:
    """run for the CLI: its output; PyPI's wait, retried, raises PypiWait; any other failure
    stops the watch (exit 2)"""
    proc = pinned(cmd, execute)
    version = unserved(cmd, proc)
    if version is not None:
        raise PypiWait(version)
    return checked(cmd, proc)


# -- the lifted rules and reads, as this module's callers name them (spec 169, slices 18 and 19) ---------


def refusing[**P, R](rule: Callable[P, R]) -> Callable[P, R]:
    """rule with its WatchRefused raised as this module's Refused, `error: <message>`: the watch's
    exit 2, as when the rule stood here"""

    @functools.wraps(rule)
    def refused(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return rule(*args, **kwargs)
        except WatchRefused as exc:
            raise Refused(f"error: {exc}") from None

    return refused


rerun_fix = refusing(watch_tiers.rerun_fix)
bot_rows = refusing(watch_tiers.bot_rows)
operate_rows = refusing(watch_tiers.operate_rows)
base_row = refusing(watch_tiers.base_row)
first_upload = refusing(watch_tiers.first_upload)
publish_row = refusing(watch_tiers.publish_row)
base_reading = refusing(watch_tiers.base_reading)
own_draft = refusing(watch_landing.own_draft)
parse_window = refusing(watch_landing.parse_window)
known_of = refusing(watch_facts.known_of)
pypi_json = refusing(read_pypi)
fetch_runs = functools.partial(refusing(watch_reads.fetch_runs), run)
fetch_tag_runs = functools.partial(refusing(watch_reads.fetch_tag_runs), run)
fetch_issues = functools.partial(refusing(watch_reads.fetch_issues), run)
work_branches = functools.partial(watch_reads.work_branches, run)
version_tags = functools.partial(watch_reads.version_tags, run)
fetch_landing = functools.partial(watch_reads.fetch_landing, run)


def fetch_unfinished(
    repo: str, workflow: str, execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture
) -> list[Run]:
    """watch_reads.fetch_unfinished, each query run by execute"""
    return refusing(watch_reads.fetch_unfinished)(lambda cmd: checked(cmd, execute(cmd)), repo, workflow)


def default_branch(repo: str, known: Known | None) -> str:
    """GitHub's default branch: the change check's, else read"""
    return known.default_branch if known is not None else watch_reads.default_branch(run, repo)


def incident_rows(issues: list[Issue], label: str, now: dt.datetime, repo: str) -> list[WatchRow]:
    """watch_tiers.incident_rows, an incident's pair read as shipmill operate reads it"""
    return watch_tiers.incident_rows(issues, label, now, repo, lambda body: release_marks.incident(body) is not None)


def read_opportunities(
    repo: str, numbers: Sequence[int], bot_login: str | None, read: Callable[[list[str]], str] = run
) -> list[Opportunity]:
    """watch_reads.read_opportunities, who added a class label told by the triage read's rule"""
    return refusing(watch_reads.read_opportunities)(read, repo, numbers, bot_login, added_by_person)


def closing_issues(
    repo: str, numbers: Sequence[int], read: Callable[[list[str]], str] = run
) -> dict[int, frozenset[int]]:
    return refusing(watch_reads.closing_issues)(read, repo, numbers)


def queued_since(
    repo: str, numbers: Sequence[int], label: str, read: Callable[[list[str]], str] = run
) -> dict[int, Queued]:
    return refusing(watch_reads.queued_since)(read, repo, numbers, label)


def held_on_states(refs: set[Ref]) -> dict[Ref, str]:
    """Each held-on item's state, as triage_state.py reads it"""
    states: dict[Ref, str] = TRIAGE.upstream_states(refs)[0]
    return states


def depends_holds(
    prs: Sequence[dict[str, Any]], repo: str, hold_states: HoldStates | None = None
) -> dict[int, list[str]]:
    return watch_landing.depends_holds(prs, repo, hold_states or held_on_states)


def open_hold(
    comments: Comments, repo: str, number: int, hold_states: HoldStates | None = None, *, bot_login: str | None
) -> str | None:
    return watch_landing.open_hold(comments, repo, number, hold_states or held_on_states, bot_login=bot_login)


def stopping[**P, R](read: Callable[P, R]) -> Callable[P, R]:
    """read with its WatchRefused as a failed command stops the watch: `error: <message>` on stderr, exit 2"""

    @functools.wraps(read)
    def stopped(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return read(*args, **kwargs)
        except WatchRefused as exc:
            sys.stderr.write(f"error: {exc}\n")
            raise SystemExit(2) from exc

    return stopped


# -- what the release code answers, and what runs


marketplace_release = refusing(watch_release.marketplace_release)
active_rows = refusing(watch_operate.active_rows)
settings_rows = refusing(watch_operate.settings_rows)


def plan_failed_row(failed: PlanFailed, workflow: str, repo_dir: Path, branch: str, tool: str | None) -> WatchRow:
    """watch_release.plan_failed_row, the shipmill it ran this plugin's pin or --tool's"""
    return watch_release.plan_failed_row(failed, workflow, repo_dir, branch, shipmill_cli(tool))


def milestone_rows(text: str) -> list[WatchRow]:
    """watch_release.milestone_rows, its warning written to stderr"""
    rows, warning = refusing(watch_release.milestone_rows)(text)
    if warning is not None:
        sys.stderr.write(f"warning: {warning}\n")
    return rows


def proposal_rows(issues: list[Issue], caller: str, held: bool, repo: str) -> list[WatchRow]:
    """watch_operate.proposal_rows, a proposal's pairs read as shipmill operate reads them"""
    return watch_operate.proposal_rows(issues, caller, held, repo, release_marks.proposal)


def latest_release(execute: Callable[[list[str]], str] = run) -> str:
    return refusing(watch_reads.latest_release)(execute)


def fetch_deployments(repo: str, environment: str) -> list[Deployment]:
    return watch_reads.fetch_deployments(capture, checked, repo, environment)


def fetch_statuses(repo: str, deployment: int) -> list[Status]:
    return watch_reads.fetch_statuses(capture, checked, repo, deployment)


def fetch_active(repo: str) -> list[ActiveRun]:
    return watch_reads.fetch_active(run, repo)


def fetch_jobs(
    repo: str, run_id: int, execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture
) -> list[Job] | None:
    return refusing(watch_reads.fetch_jobs)(execute, checked, repo, run_id)


def postmortem_texts(repo: str, branch: str, read: Callable[[list[str]], str] = run) -> list[str]:
    """watch_reads.postmortem_texts; a branch GitHub doesn't have stops the watch as a failed command does"""
    try:
        return refusing(watch_reads.postmortem_texts)(read, repo, branch)
    except watch_reads.NoBranch as exc:
        sys.stderr.write(f"error: {exc}\n")
        raise SystemExit(2) from exc


# -- shipmill's own questions


def upgrade_rows(
    issues: list[Issue],
    level: str,
    held: bool,
    comments_of: Callable[[int], Comments],
    declined_of: Callable[[str], list[int]],
    repo: str,
    bot_login: str | None = None,
) -> Upgrades:
    """watch_questions.upgrade_rows, a waiting question told by the triage read's rule"""
    return watch_questions.upgrade_rows(
        issues, level, held, comments_of, declined_of, repo, bot_login, TRIAGE.waits_on_decision
    )


def is_direction(issue: dict[str, Any], bot_login: str | None = None) -> bool:
    """watch_questions.is_direction, the question told by the triage read's rule"""
    return watch_questions.is_direction(issue, bot_login, TRIAGE.direction_issue)


def direction_numbers(found: list[dict[str, Any]], bot_login: str | None = None) -> frozenset[int]:
    return watch_questions.direction_numbers(found, bot_login, TRIAGE.direction_issue)


def direction_rows(
    repo: str,
    branch: str,
    present: bool,
    problems: Callable[[], list[str]],
    found: Callable[[], list[dict[str, Any]]],
    prs: Callable[[], list[dict[str, Any]]],
    comments_of: Callable[[int], Comments],
    bot_login: str | None,
    reopened_of: Callable[[int], dt.datetime | None],
) -> Direction:
    """watch_questions.direction_rows, the question and its answer told by the triage read's rules"""
    return watch_questions.direction_rows(
        repo,
        branch,
        present,
        problems,
        found,
        prs,
        comments_of,
        bot_login,
        reopened_of,
        TRIAGE.waits_on_decision,
        TRIAGE.direction_issue,
    )


def direction_found(repo: str, read: Callable[[list[str]], str] = run) -> list[dict[str, Any]]:
    return watch_reads.direction_found(read, repo)


def direction_prs(repo: str, read: Callable[[list[str]], str] = run) -> list[dict[str, Any]]:
    return watch_reads.direction_prs(read, repo)


def direction_reopened(repo: str, number: int, read: Callable[[list[str]], str] = run) -> dt.datetime | None:
    return watch_reads.direction_reopened(read, repo, number)


def declined_prs(repo: str, name: str) -> list[int]:
    return watch_reads.declined_prs(run, repo, name)


# -- this host, its checkouts and its gate


session_rows = refusing(watch_host.session_rows)
hands_of = refusing(host_reads.hands_of)
launch_record = refusing(host_reads.launch_record)
pauses_folder = refusing(host_reads.pauses_folder)
gate_environ = refusing(host_reads.gate_environ)
called_bot = refusing(checkout_reads.called_bot)


def home_folder(home: Path | None) -> Path:
    """home, else this process's home folder: what a watch given no home of its own reads (#3136)"""
    return Path.home() if home is None else home


def gate_plist(repo: str, home: Path | None = None) -> dict[str, object] | None:
    """host_reads.gate_plist, under home (default: the home folder)"""
    return refusing(host_reads.gate_plist)(repo, home_folder(home))


def dead_rows(label: str, log: str | None, log_path: str | None) -> list[WatchRow]:
    """watch_host.dead_rows, for this process's user"""
    return watch_host.dead_rows(label, log, log_path, os.getuid())


def relaunch_fix(repo: str, job: dict[str, object], args: list[str]) -> str:
    """watch_host.relaunch_fix, written with this plugin's pinned shipmill"""
    return watch_host.relaunch_fix(repo, job, args, shipmill_cli())


def checkout_missing_rows(
    agents: Path, platform: str, uid: int, printed: Callable[[str], str | None]
) -> list[WatchRow]:
    """host_reads.checkout_missing_rows, a fix written with this plugin's pinned shipmill"""
    return refusing(host_reads.checkout_missing_rows)(agents, platform, uid, printed, shipmill_cli)


def project_folder(folder: Path) -> Path:
    return stopping(checkout_reads.project_folder)(folder, gh_call.environ())


def plugin_folders(repo_dir: Path, workdir: Path | None, outside: Path | None = None) -> tuple[list[Path], list[Path]]:
    return stopping(checkout_reads.plugin_folders)(repo_dir, workdir, outside, gh_call.environ())


def repo_worktrees(folder: Path) -> list[Path]:
    return stopping(checkout_reads.repo_worktrees)(folder, gh_call.environ())


def repo_folders(folders: Sequence[Path], gates: Sequence[Path]) -> list[Path]:
    return stopping(checkout_reads.repo_folders)(folders, gates, gh_call.environ())


def gate_folder(repo_dir: Path, workdir: str | None, outside: Path | None = None) -> Path:
    return stopping(checkout_reads.gate_folder)(repo_dir, workdir, outside, gh_call.environ())


def gate_state(folder: Path) -> Path | None:
    return refusing(checkout_reads.gate_state)(folder, gh_call.environ())


# -- what the gate waits for


def ended_subjects(path: Path) -> list[int]:
    """watch_waits.ended_subjects of handed.json's hands"""
    return watch_waits.ended_subjects(hands_of(path))


def subject_answer(cmd: list[str]) -> str:
    """watch_reads.subject_answer, run as the watch runs a command"""
    return watch_reads.subject_answer(capture, checked, cmd)


def subject_reads(
    repo: str, numbers: Sequence[int], read: Callable[[list[str]], str] = subject_answer
) -> dict[int, Subject]:
    return refusing(watch_reads.subject_reads)(read, repo, numbers)


def idle_rows(
    path: Path, now: dt.datetime, idle_days: int = 0, *, reads: Mapping[int, Subject] | None = None
) -> list[WatchRow]:
    """watch_waits.idle_rows of handed.json's hands"""
    return watch_waits.idle_rows(hands_of(path), now, idle_days, reads or {})


def paused_rows(
    pauses: Path, token: Path, retry: int, now: dt.datetime, named: bool = False, key: bool = False
) -> list[WatchRow]:
    """watch_waits.paused_rows for the credential of the token file, its pause read in pauses; none for a
    file the gate refuses, which stops it before it reads a pause"""
    credential = credential_name(token, named, key)
    if credential is None:
        return []
    found = refusing(host_reads.pause_record)(pauses / f"{credential}.json")
    return watch_waits.paused_rows(credential, found, token, retry, now, key=key)


def host_paused_rows(folder: Path) -> list[WatchRow]:
    """watch_waits.host_paused_rows of the host's pauses in folder"""
    return watch_waits.host_paused_rows(refusing(host_reads.host_pauses)(folder))


def retry_rows(path: Path, record: Path, now: dt.datetime) -> list[WatchRow]:
    """watch_waits.retry_rows of handed.json's hands, with gate.json's last launch"""
    if not path.is_file():
        return []
    return watch_waits.retry_rows(hands_of(path), launch_record(record), now)


def no_github_rows(path: Path, record: Path) -> list[WatchRow]:
    """watch_waits.no_github_rows of handed.json's hands, with gate.json's last launch"""
    last = launch_record(record)
    return watch_waits.no_github_rows(hands_of(path), last, path.parent)


# -- the plugin's installs


def plugin_rows(
    plugins: object,
    marketplaces: object,
    latest: str,
    folders: list[Path],
    gates: list[Path] | None = None,
    session: Path | None = None,
    cli: Callable[[], PathCli | None] | None = None,
    counted: Sequence[Path] | None = None,
) -> list[WatchRow]:
    """watch_plugin.plugin_rows on this host's folders, a fix written with this plugin's pinned shipmill;
    cli is the person's shipmill on PATH"""
    return refusing(watch_plugin.plugin_rows)(
        plugins,
        marketplaces,
        latest,
        folders,
        gates,
        session,
        cli,
        counted,
        is_dir=Path.is_dir,
        resolve=Path.resolve,
        pinned_cli=shipmill_cli,
    )


path_cli_row = refusing(watch_plugin.path_cli_row)


def answer_version(program: Path, timeout: float = host_reads.VERSION_TIMEOUT) -> subprocess.CompletedProcess[str]:
    """host_reads.answer_version, given the place's PATH"""
    return host_reads.answer_version(program, gh_call.environ().get("PATH", ""), timeout)


def path_cli(
    path: str | None = None,
    environments: Sequence[Path] | None = None,
    execute: Callable[[Path], subprocess.CompletedProcess[str]] = answer_version,
) -> PathCli | None:
    """host_reads.path_cli on path (default: the place's PATH), outside the environments running the
    check (default: this process's)"""
    searched = gh_call.environ().get("PATH", "") if path is None else path
    return host_reads.path_cli(searched, own_environments() if environments is None else environments, execute)


def skill_names() -> list[str]:
    """host_reads.skill_names of the skills this shipmill ships"""
    return host_reads.skill_names(SKILLS)


# -- release bot ---------------------------------------------------------------------------


def policy_file(repo_dir: Path, given: Path | None = None) -> Path | None:
    """The release policy shipmill reads, or None without one. given, --config, is the config
    shipmill gate read once at the branch its tick has current (#2502): its absolute path,
    which repo_dir / path reads as itself, in the checkout's place; one that isn't a file is
    refused, never read as no config or as the checkout's"""
    if given is not None:
        if not given.is_file():
            raise Refused(f"error: --config {given}: no such file")
        return given.absolute()
    return POLICY if (repo_dir / POLICY).is_file() else None


def given_config(given: Path) -> None:
    """--config's file checked before any read (#2502): UTF-8 TOML, as shipmill reads it;
    anything else is refused, exit 2"""
    path = policy_file(Path("."), given)
    assert path is not None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"error: --config {given}: {exc}") from None
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: --config {given}: {exc}") from None


def bot_workflow(repo_dir: Path, given: Path | None = None) -> tuple[str, bool] | None:
    """The bot's workflow file and whether it is a shipmill bot, or None without a bot: no
    policy, or a policy with releases off (mode = "off") and no release workflow, which an
    agents-only repo is (#852). A release workflow that exists is read whatever the mode.
    given: --config (policy_file)"""
    policy = policy_file(repo_dir, given)
    return None if policy is None else called_bot(repo_dir, policy, lambda: releases_off(repo_dir, policy))


def releases_off(repo_dir: Path, policy: Path) -> bool:
    """Whether the config's top-level mode is "off", read as shipmill reads it, with tomllib"""
    text = (repo_dir / policy).read_text(encoding="utf-8")
    try:
        return tomllib.loads(text).get("mode") == "off"
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None


Spawn = Callable[[list[str], Path | None, dict[str, str] | None], subprocess.CompletedProcess[str]]


def planned_release(
    repo: str, repo_dir: Path, policy: Path, branch: str, tool: str | None, execute: Spawn = spawn
) -> Due | None:
    """What the shipmill planner would release now on the default branch, or None. The plan's
    own failure (its `shipmill: ` error line) raises PlanFailed (#276); a failed worktree add
    or remove, any other failure (uvx unable to fetch the tool, say), or a plan that prints no
    JSON stops the watch as any failed command does. A pinned shipmill PyPI doesn't serve yet,
    retried with uv's index refreshed, raises PypiWait (#597)"""
    shipmill = shipmill_cli(tool)  # before the worktree: a broken plugin.json leaves none behind
    work = repo_dir / "tmp" / f"ship-watch-{os.getpid()}"
    add = ["git", "worktree", "add", "-q", "--detach", str(work), f"origin/{branch}"]
    checked(add, execute(add, repo_dir, None))
    plan = [*shipmill, "plan", "--event", "schedule", "--dry-run"]
    try:
        env = {**gh_call.environ(), "GITHUB_REPOSITORY": repo}
        proc = pinned(plan, lambda cmd: execute(cmd, work, env))
    finally:
        remove = ["git", "worktree", "remove", "--force", str(work)]
        checked(remove, execute(remove, repo_dir, None))
    version = unserved(plan, proc)
    if version is not None:
        raise PypiWait(version)
    if proc.returncode != 0:
        lines = [line.strip() for line in proc.stderr.splitlines() if line.strip()]
        if lines and lines[-1].startswith("shipmill: "):  # the planner's own error, not uvx's
            raise PlanFailed(lines[-1])
    out = checked(shipmill, proc)
    decision = json.loads(out)
    policy_mode = re.search(r'^mode\s*=\s*"(\w[\w-]*)"', (repo_dir / policy).read_text(), re.MULTILINE)
    if decision["action"] != "release" or policy_mode is None or policy_mode.group(1) != "release":
        return None
    lane = decision.get("lane")
    if not isinstance(lane, str) or not lane:
        raise Refused(f"error: shipmill plan decided a release but named no lane: {out[:200]!r}")
    return Due(str(decision["reason"]), lane)


def bot_plan(
    repo: str, repo_dir: Path, policy: Path, branch: str, tool: str | None, workflow: str, execute: Spawn = spawn
) -> tuple[Due | None, list[WatchRow]]:
    """The planned release, or the plan's failure as a row read as no release due, so the
    watch goes on to the issues and pull requests (#276); PyPI's wait for the pinned shipmill is
    its PYPI_WAIT row, read the same way (#597)"""
    try:
        return planned_release(repo, repo_dir, policy, branch, tool, execute), []
    except PlanFailed as failed:
        return None, [plan_failed_row(failed, workflow, repo_dir, branch, tool)]
    except PypiWait as wait:
        return None, [pypi_wait_row(wait.version, "the release plan")]


def milestone_lanes(text: str, policy: Path) -> bool:
    """Whether a lane of the config sets milestone = true (spec 022): only then is `shipmill
    milestones` run. Read as shipmill reads it, with tomllib; a milestone that isn't a boolean is refused"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    lanes = raw.get("lanes", {})
    if not isinstance(lanes, dict):
        raise Refused(f"error: {policy}: lanes is not a table")
    found = False
    for name, table in lanes.items():
        value = table.get("milestone", False) if isinstance(table, dict) else None
        if not isinstance(value, bool):
            raise Refused(f"error: {policy}: lanes.{name} is not a table with a boolean milestone")
        found = found or value
    return found


def milestones(
    repo_dir: Path, policy: Path, tool: str | None, execute: Callable[[list[str]], str] = pinned_run
) -> list[WatchRow]:
    """Spec 022's milestone rows of the checkout's repository, from `shipmill milestones`, run
    only when a lane of its config sets milestone = true; none and nothing run otherwise. The
    PYPI_WAIT row stands in their place while PyPI doesn't serve the pinned shipmill (#597)"""
    if not milestone_lanes((repo_dir / policy).read_text(encoding="utf-8"), policy):
        return []
    try:
        out = execute([*shipmill_cli(tool), "--repo", str(repo_dir), "milestones", "--json"])
    except PypiWait as wait:
        return [pypi_wait_row(wait.version, "milestones")]
    return milestone_rows(out)


# -- releases ------------------------------------------------------------------------------


def on_pypi(path: str) -> bool:
    return pypi_json(path) is not None


# -- requires (spec 031): the oldest shipmill the config is written for, checked against the
# plugin's own version (plugin_version, above) with shipmill's requires.py text, since a
# script can't import shipmill

REQUIRES_KEY = "requires"
REQUIRES_BOUND = re.compile(r">=(\d+)\.(\d+)(?:\.(\d+))?")


def requires_invalid(value: object) -> str:
    return (
        f'{POLICY.as_posix()}: {REQUIRES_KEY} must be ">=X.Y" or ">=X.Y.Z", the oldest shipmill it needs; got {value!r}'
    )


def requires_unmet(bound: str, version: str) -> str:
    return (
        f"{POLICY.as_posix()} requires shipmill {bound}; this is {version}\n"
        "update the plugin: claude plugin marketplace update shipmill"
        " && claude plugin update shipmill@shipmill --scope user\n"
        "or the CLI: uv tool upgrade shipmill"
    )


def requires_value(text: str, policy: Path) -> object:
    """The config's top-level requires, None without one, read with tomllib"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    return raw.get(REQUIRES_KEY)


def landing_branch(text: str | None, policy: Path, default: str) -> str:
    """The branch releases land on, which the fetch, the plan, the worktrees' fix, and every
    read at origin/<branch> use: the config's top-level branch, else default, GitHub's default
    branch, as shipmill's landing checks read it (#694). text is the config, None without one"""
    if text is None:
        return default
    try:
        value: object = tomllib.loads(text).get("branch")
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    if value is None:
        return default
    if not isinstance(value, str) or not value:
        raise Refused(f"error: {policy}: branch must be a non-empty string, got {value!r}")
    why = branch_refusal(value)
    if why is not None:
        raise Refused(f"error: {policy}: branch must be a git branch name, got {value!r}: {why}")
    return value


BRANCH_FORBIDDEN = frozenset("~^:?*[\\ ")


def branch_refusal(name: str) -> str | None:
    """Why git's branch-name rules (`git check-ref-format --branch`) refuse name, None when
    they accept it: the branch reaches git, and one starting with - would read as an option
    (#892). shipmill's own check, which a skill script can't import (#889)"""
    if name.startswith("-"):
        return "it starts with -"
    if name in {"@", "HEAD"}:
        return f"it is {name}"
    bad = sorted({c for c in name if c in BRANCH_FORBIDDEN or ord(c) < 32 or ord(c) == 127})
    if bad:
        return f"it holds {''.join(bad)!r}"
    for part in ("..", "@{", "//"):
        if part in name:
            return f"it holds {part}"
    if name.startswith("/") or name.endswith("/"):
        return "it starts or ends with /"
    if name.endswith("."):
        return "it ends with ."
    for component in name.split("/"):
        if component.startswith("."):
            return "a component starts with ."
        if component.endswith(".lock"):
            return "a component ends with .lock"
    return None


def check_requires(text: str, policy: Path, version: Callable[[], str] = plugin_version) -> None:
    """Refuse a malformed requires, and one the plugin's version doesn't meet, with shipmill's
    words; the version is read only when the config sets one"""
    value = requires_value(text, policy)
    if value is None:
        return
    bound = REQUIRES_BOUND.fullmatch(value) if isinstance(value, str) else None
    if bound is None:
        raise Refused(f"error: {requires_invalid(value)}")
    have = version()
    found = PLUGIN_VERSION.match(have)
    if found is None:
        raise Refused(f"error: not an X.Y.Z version: {have!r}")
    parts = [int(n) for n in bound.groups() if n is not None]
    if tuple(int(n) for n in found.groups()) < tuple(parts + [0] * (3 - len(parts))):
        raise Refused(requires_unmet(">=" + ".".join(str(n) for n in parts), have))


# -- class of service (spec 070) -------------------------------------------------------------


def added_by_person(events: list[Any], label: str, bot_login: str | None) -> bool:
    """Whether the newest labeled event adding label names a person as its actor: a User, never
    a Bot (the App) or the --bot-login; an event whose actor can't be read, or no such event in
    those read, counts as no label, so choosing a class stays the maintainer's (N-3, D-10).
    triage_state.py's rule, which its --wip reads the class by too"""
    found: bool = TRIAGE.added_by_person(events, label, bot_login)
    return found


def service_rows(repo: str, bot_login: str | None, now: dt.datetime) -> list[WatchRow]:
    """The class rows of the open accepted opportunities; the label events, milestones, and
    sub-issues are read only for those carrying a class label"""
    numbers = classed(fetch_issues(repo, "--label", OPPORTUNITY_LABEL, "--label", PLANNED_LABEL))
    return class_rows(read_opportunities(repo, numbers, bot_login), now) if numbers else []


def expedite_issues(repo: str, bot_login: str | None) -> frozenset[int]:
    """S-070-3: the issues of the expedite outcomes, each open accepted opportunity of class
    expedite (Opportunity.service) and its sub-issues. One gh issue list of the open accepted
    opportunities labelled expedite, and only with one, read_opportunities' one GraphQL read"""
    labels = ("--label", OPPORTUNITY_LABEL, "--label", PLANNED_LABEL, "--label", EXPEDITE_LABEL)
    numbers = classed(fetch_issues(repo, *labels))
    found: set[int] = set()
    for o in read_opportunities(repo, numbers, bot_login) if numbers else []:
        if o.service == watch_expedite.EXPEDITE:
            found |= {o.number, *o.outcome}
    return frozenset(found)


def tier_expedite(
    args: argparse.Namespace, classes: bool, rows: list[WatchRow], read: Callable[[list[str]], str] = run
) -> list[WatchRow]:
    """A tier 3 or 6 read's rows with S-070-3's expedite rows marked, for a config with [agents]
    (classes: spec 070's classes need one); the closing issues are read only with an expedite outcome
    and a pull request row"""
    if not classes:
        return rows
    if not any(r.state in EXPEDITABLE and listed_numbers(r) is not None for r in rows):
        return rows  # no row an expedite outcome could be in: nothing more is read
    issues = expedite_issues(args.repo, args.bot_login)
    if not issues:
        return rows
    pulls = [n for r in rows if r.state in watch_expedite.BY_PULL for n in (listed_numbers(r) or ("", []))[1]]
    closing = closing_issues(args.repo, pulls, read) if pulls else {}
    return expedite_marked(rows, issues, closing)


def operations_rows(
    repo: str, repo_dir: Path, envs: list[Environment], held: bool, label: str, now: dt.datetime
) -> list[WatchRow]:
    caller = operate_caller(repo_dir)
    runs = fetch_runs(repo, caller[0]) if caller else []
    rows = operate_rows(runs, caller[0], repo) if caller else []

    def statuses_of(deployment: int) -> list[Status]:
        return fetch_statuses(repo, deployment)

    deployments: dict[str, list[Deployment]] = {}
    current: dict[str, Current | None] = {}
    unread: list[str] = []  # #973: the environments whose deployments GitHub refused the App
    for env in envs:
        try:
            found = fetch_deployments(repo, env.name)
            current[env.name] = current_deployment(found, statuses_of)
            deployments[env.name] = found
        except DeploymentsForbidden:
            unread.append(env.name)
    if unread:
        rows.append(deployments_forbidden_row(repo, unread))
    for env in envs:
        if env.name not in current:
            continue
        row = unhealthy_row(env.name, current[env.name], now)
        if row is not None:
            rows.append(row)
    issues = proposal_issues(
        fetch_issues(repo, "--label", PROPOSAL_LABEL), lambda: fetch_issues(repo, "--search", PROPOSAL_SEARCH)
    )
    proposals = proposal_rows(issues, caller[0] if caller else "operate.yml", held, repo)
    rows += proposals
    idle = operate_idle(caller, runs, now)
    command, fix = operate_start(caller, repo, repo_dir)
    proposed = {r.subject for r in proposals}
    for env in envs:
        if env.name in proposed or env.source is None or env.name in unread or env.source in unread:
            continue
        source = current.get(env.source)
        row = unpromoted_row(env, source, current[env.name], deployments[env.name], idle, held, command, now, fix)
        if row is not None:
            rows.append(row)
    return rows + incident_rows(fetch_issues(repo, "--label", label), label, now, repo)


# -- intake --------------------------------------------------------------------------------


# A comment as the decision rules read it (item_rules.Comment): its author, text, the reading bound to
# it (spec 160 section 3) and when it was posted, from the same read, so the PRS_OPEN row orders
# the answered pull requests by their reply's time (S-122-4) with no read of its own
Comment = item_rules.Comment


def pr_comments(repo: str, number: int, bot_login: str | None, read: Callable[[list[str]], str] = run) -> Comments:
    """A pull request's conversation comments, every page, through the REST API (a Bot's
    login carries "[bot]" there, as --bot-login does), each with its time and the reading bound
    to it (item_rules.comment_tuples)"""
    out = read(["gh", "api", "--paginate", f"repos/{repo}/issues/{number}/comments", "--jq", triage.REST_COMMENT])
    try:
        return triage.rest_comments(out, bot_login)
    except ValueError as error:
        raise Refused(f"error: {repo}#{number}'s comments can't be read: {error}") from None


def direction_present(repo_dir: Path, branch: str, execute: Spawn = spawn) -> bool:
    """Whether origin/<branch> holds docs/product.md: `git cat-file -e`, whose exit 128 with
    git's "path ... does not exist in" (or "exists on disk, but not in") says it is absent.
    Any other failure, such as a ref git can't resolve, stops the watch (exit 2)"""
    cmd = ["git", "cat-file", "-e", f"origin/{branch}:{DIRECTION.as_posix()}"]
    proc = execute(cmd, repo_dir, {**gh_call.environ(), "LC_ALL": "C"})  # git's message in English
    if proc.returncode == 0:
        return True
    if proc.returncode == 128 and GIT_ABSENT.match(proc.stderr.strip()):
        return False
    sys.stderr.write(f"error: {' '.join(cmd)}: exit {proc.returncode}: {proc.stderr.strip()}\n")
    raise SystemExit(2)


def direction_check_command(repo_dir: Path, branch: str, tool: str | None) -> list[str]:
    """`shipmill product check` at origin/<branch>, the pinned CLI or --tool's (spec 034), with
    --local: a component's own docs/product.md only, never its product home's (spec 071, #1408)"""
    return [*shipmill_cli(tool), "--repo", str(repo_dir), "product", "check", "--ref", f"origin/{branch}", "--local"]


def direction_problems(repo_dir: Path, branch: str, tool: str | None, execute: Spawn = spawn) -> list[str]:
    """The problems `shipmill product check --ref origin/<branch> --local` names, one per line; none
    for a well-formed direction (exit 0). An exit 1 that names none, or any other exit, stops
    the watch (exit 2), never read as a direction; PyPI's wait for the pinned CLI raises
    PypiWait (#597)"""
    cmd = direction_check_command(repo_dir, branch, tool)
    proc = pinned(cmd, lambda c: execute(c, repo_dir, None))
    version = unserved(cmd, proc)
    if version is not None:
        raise PypiWait(version)
    if proc.returncode == 0:
        return []
    problems = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    if proc.returncode == 1 and problems:
        return problems
    sys.stderr.write(f"error: {' '.join(cmd)}: exit {proc.returncode}: {(proc.stderr or proc.stdout).strip()}\n")
    raise SystemExit(2)


def direction_state(
    table: dict[str, str] | None,
    repo: str,
    repo_dir: Path,
    branch: str,
    tool: str | None = None,
    bot_login: str | None = None,
    execute: Spawn = spawn,
    read: Callable[[list[str]], str] = run,
) -> Direction:
    """The direction's rows for a repo whose config has [agents] (table, agents_table's), after
    the fetch of the default branch; nothing at all is read without it (spec 034). PyPI's wait
    for the pinned CLI is its PYPI_WAIT row, the direction unread (#597)"""
    if table is None:
        return Direction([])
    present = direction_present(repo_dir, branch, execute)
    try:
        return direction_rows(
            repo,
            branch,
            present,
            lambda: direction_problems(repo_dir, branch, tool, execute),
            lambda: direction_found(repo, read),
            lambda: direction_prs(repo, read),
            lambda n: pr_comments(repo, n, bot_login, read),
            bot_login,
            lambda n: direction_reopened(repo, n, read),
        )
    except PypiWait as wait:
        return Direction([pypi_wait_row(wait.version, "the direction")])


# -- the land window (spec 056) ---------------------------------------------------------------

QUEUED_DEFAULT = "land-queued"  # [land.window] queued_label's default, shipmill's land_window.DEFAULT_QUEUED_LABEL


def queued_label(text: str, policy: Path) -> str | None:
    """[land.window] queued_label, its default without the key, or None without the section,
    read with tomllib; `shipmill window` checks the rest of the section"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    land = raw.get("land")
    window = land.get("window") if isinstance(land, dict) else None
    if land is not None and (not isinstance(land, dict) or (window is not None and not isinstance(window, dict))):
        raise Refused(f"error: {policy}: [land.window] must be a table")
    if window is None:
        return None
    label = window.get("queued_label", QUEUED_DEFAULT)
    if not isinstance(label, str) or not label.strip():
        raise Refused(f"error: {policy}: [land.window] queued_label must be a non-empty string, got {label!r}")
    return label


def window_run(
    repo_dir: Path, branch: str, tool: str | None, execute: Callable[[list[str]], str] = pinned_run
) -> Window | None:
    """`shipmill window --json` at the default branch; PypiWait passes through"""
    ref = f"origin/{branch}"
    return parse_window(execute([*shipmill_cli(tool), "--repo", str(repo_dir), "window", "--json", "--ref", ref]))


def land_queue(
    repo: str,
    repo_dir: Path,
    text: str | None,
    branch: str,
    prs: Sequence[dict[str, Any]],
    now: dt.datetime,
    tool: str | None = None,
    execute: Callable[[list[str]], str] = pinned_run,
    read: Callable[[list[str]], str] = run,
) -> tuple[Queue | None, list[WatchRow]]:
    """labelled_queue for a config's text, its queued_label read alone"""
    label = None if text is None else queued_label(text, POLICY)
    return labelled_queue(repo, repo_dir, label, branch, prs, now, tool, execute, read)


def labelled_queue(
    repo: str,
    repo_dir: Path,
    label: str | None,
    branch: str,
    prs: Sequence[dict[str, Any]],
    now: dt.datetime,
    tool: str | None = None,
    execute: Callable[[list[str]], str] = pinned_run,
    read: Callable[[list[str]], str] = run,
) -> tuple[Queue | None, list[WatchRow]]:
    """The queue, for a config whose [land.window] sets label, its queued_label, and an open
    non-draft pull request carrying it; `shipmill window` and the label events are read only then.
    The PYPI_WAIT row stands in its place while PyPI doesn't serve the pinned shipmill (#597)"""
    if label is None:
        return None, []
    carrying = [int(p["number"]) for p in prs if not p["isDraft"] and any(x["name"] == label for x in p["labels"])]
    if not carrying:
        return None, []
    try:
        window = window_run(repo_dir, branch, tool, execute)
    except PypiWait as wait:
        return None, [pypi_wait_row(wait.version, "the land window")]
    if window is None:
        return None, []
    return Queue(window, now, queued_since(repo, carrying, label, read)), []


def intake(
    repo: str,
    code: int,
    triage: str,
    prs: list[dict[str, Any]],
    comments_of: Callable[[int], Comments],
    bot_login: str | None = None,
    trusted_only: bool = False,
    land: str | None = None,
    upgrades: Upgrades | None = None,
    untrusted_plans: frozenset[int] = frozenset(),
    closed_prs: Sequence[dict[str, Any]] = (),
    directions: frozenset[int] = frozenset(),
    hold_states: HoldStates | None = None,
    queue: Queue | None = None,
    maintainers: Container[str] = frozenset(),
) -> list[WatchRow]:
    """The intake rows from triage_state.py's exit code and --json lines, and the open pull
    requests (number, isDraft, isCrossRepository, labels, headRefOid, assignees, author). Each pull
    request is UNTRUSTED (with trusted_only, a head in a fork), else waiting on a decision
    (labelled, no reply, and no trusted comment after its question that no reading covers yet,
    which a session reads first, S-160-13; its comments are read only then), else VETOED (labelled
    decided with an unanswered trusted veto, triage_state.py's rule, a relayed one naming one of
    maintainers too, D-103; its comments are read only then), else,
    a draft the bot_login authored (D-67, #914; its author and comments are read only for a draft),
    AGENT_DRAFT, or AGENT_DRAFT_HELD while a hold comment names an item still open (hold_states,
    triage_state.py's upstream_states by default, reads their states) or its question waits too,
    else in no row when a person's draft, else in PRS_PARKED as WITH_PERSON #N (@login ...) when a person's
    item with an assignee (pr_people, #853), else in the land window's queue, else in PRS_PARKED
    as TO_MERGE #N when land is propose and it is labelled shipmill-ready, waiting on a person's
    merge (S-061-11), else in PRS_OPEN, the answered needs-decision ones first by their reply's
    time, oldest first, from the comments already read (S-122-4). closed_prs are the closed and
    merged pull requests labelled decided in the veto window (number, isCrossRepository):
    each with such a veto, or a trusted comment after its decided marker no reading covers yet,
    which may be one (unread_decided), is VETOED too, save a fork's with trusted_only. VETOED issues and
    pull requests share one row, an agent's (spec 030), and an issue in it is in no other
    row. land is the effective [autonomy] land level, None without [agents]: PRS_OPEN's fix
    (land_fix) follows it. upgrades are the shipmill-upgrade issues: their UPGRADE_PENDING
    rows come first, none is in the issue rows, and the ones waiting on a reply join NEEDS_DECISION. One triage_state.py
    reads as UNTRUSTED (with trusted_only, an author who is neither trusted nor the
    --bot-login; the release workflow's github-actions[bot] upgrade issue, label and marker
    both, is trusted, D-30) stays UNTRUSTED and nothing else: an unattended session never
    starts for it (D-16). So does each of untrusted_plans, the open plan issues plans_rows
    left out (spec 028), whatever triage_state.py reads it as. directions are the open
    direction issues (spec 034), shipmill's question: none is in the issue rows, one whose
    question waits on the maintainer is in NEEDS_DECISION, and one triage_state.py reads as
    UNTRUSTED stays there, as an upgrade issue does. queue is the land window's (spec 056): a
    pull request PRS_OPEN would list that is in it is in LAND_DUE or LAND_QUEUED instead, but one
    labelled shipmill-ready under land = "propose", which is a person's to merge (S-061-11)"""
    if land is not None and (not isinstance(land, str) or land not in AUTONOMY):
        raise ValueError(f"land must be None or one of {list(AUTONOMY)}, got {land!r}")
    owned = (upgrades.owned if upgrades is not None else frozenset()) | directions
    counts: dict[str, list[int]] = {}
    waits_on: dict[int, list[str]] = {}  # a WITH_PERSON issue's assignees (spec 017) and teams (spec 036)
    untrusted_upgrades = set()
    for line in triage.splitlines():
        row = json.loads(line)
        number = int(row["number"])
        if number in untrusted_plans:
            continue  # in UNTRUSTED below, and nothing else
        if number in owned and row["state"] == "UNTRUSTED":
            untrusted_upgrades.add(number)
        elif number in directions and row["state"] == "NEEDS_DECISION":
            pass  # its question waits on the maintainer: in NEEDS_DECISION (spec 034)
        elif number in owned:
            continue
        if row["state"] == "WITH_PERSON":
            waits_on[number] = person_logins(row)
        counts.setdefault(row["state"], []).append(number)
    held_back = {f"#{n}" for n in untrusted_upgrades}
    rows = [r for r in (upgrades.rows if upgrades is not None else []) if r.subject not in held_back]
    detail = "; ".join(
        f"{s} {' '.join(f'#{n}' for n in numbers)}"
        for s, numbers in sorted(counts.items())
        if s in TRIAGE_ACTION - BY_PULL_REQUEST - {STALE_HANDOFF}  # VETOED has a row of its own
    )
    if code == 1 and detail:  # triage_state.py exits 1 only with an action line: an upgrade issue's, left out
        rows.append(Row("ISSUES", repo, detail, skill_fix("github-issue-triage", repo)))
    stale = counts.get(STALE_HANDOFF, [])
    if code == 1 and stale:  # #1313: an ISSUES row of its own, its fix saying what clears it
        listed = " ".join(f"#{n}" for n in stale)
        fix = f"{STALE_FIX}: {skill_fix('github-issue-triage', repo)}"
        rows.append(Row("ISSUES", repo, f"{STALE_HANDOFF} {listed}", fix))
    elsewhere = (TRIAGE_ACTION - BY_PULL_REQUEST) | {VETOED, "NEEDS_DECISION", "UNTRUSTED"}  # rows of their own
    rest = "; ".join(
        f"{s} {' '.join(open_issue(n, waits_on) for n in numbers)}"
        for s, numbers in sorted(counts.items())
        if s not in elsewhere
    )
    if rest:
        rows.append(Row("ISSUES_OPEN", repo, rest))
    waiting = list(counts.get("NEEDS_DECISION", []))
    untrusted = [*counts.get("UNTRUSTED", []), *untrusted_plans]
    waiting += [n for n in (upgrades.waiting if upgrades is not None else []) if n not in untrusted_upgrades]
    pulls = refusing(watch_landing.placed)(
        repo,
        prs,
        comments_of,
        states_of=hold_states or held_on_states,
        waits_on=TRIAGE.waits_on_decision,
        replied=TRIAGE.replies,
        bot_login=bot_login,
        trusted_only=trusted_only,
        land=land,
        queue=queue,
        maintainers=maintainers,
    )
    vetoed = [*counts.get(VETOED, []), *pulls.vetoed]
    for pr in closed_prs:
        number = int(pr["number"])
        if trusted_only and pr["isCrossRepository"]:
            continue  # a fork's closed pull request starts no unattended session (D-16)
        said = comments_of(number)
        if (
            item_rules.vetoed(said, bot_login, maintainers) is not None
            or item_rules.unread_decided(said, bot_login, [item_rules.reading_owed(c, bot_login) for c in said])
            is not None
        ):
            vetoed.append(number)
    rows += watch_landing.pull_rows(repo, pulls, land, queue)
    rows += watch_landing.shared_rows(repo, vetoed, [*waiting, *pulls.waiting], [*untrusted, *pulls.untrusted])
    return rows


def person_logins(row: dict[str, Any]) -> list[str]:
    """Whom a WITH_PERSON line waits on, as shown: its assignees as @login, then its teams as
    @org/team. assignees is a list of logins; teams (spec 036, absent from a line read without
    --role flags) a list of teams, and the assignees may be empty only with a team. Anything
    else is malformed"""
    found = row.get("assignees")
    teams = row.get("teams", [])
    logins = isinstance(found, list) and all(isinstance(p, str) and LOGIN.fullmatch(p) for p in found)
    named = isinstance(teams, list) and all(isinstance(t, str) and TRIAGE.TEAM.fullmatch(t) for t in teams)
    if not isinstance(found, list) or not logins or not named or not (found or teams):
        raise Refused(f"error: triage_state.py printed a WITH_PERSON line without its assignees or teams: {row!r}")
    return [*(f"@{p}" for p in found), *teams]


def open_issue(number: int, waits_on: dict[int, list[str]]) -> str:
    """An ISSUES_OPEN issue as #N, a person's item with whom it waits on: #N (@a @b @org/team)"""
    people = waits_on.get(number)
    return f"#{number}" if people is None else f"#{number} ({' '.join(people)})"


def triage_command(
    repo: str,
    bot_login: str | None = None,
    trusted_only: bool = False,
    home: str | None = None,
    roles: Sequence[str] = (),
    labels: Sequence[str] = (),
    parked: int = 0,
    patch: Path | None = None,
    by_number: bool = False,
    wip: int | None = None,
    self_found: dt.date | None = None,
    config: Path | None = None,
) -> list[str]:
    """triage_state.py's command line: with the config's [product] home as --home (spec 038),
    each of roles, a --role flag's NAME=FILLER[,FILLER...] value, as its own --role (spec
    036), each of labels as a --label, which reads only the open issues carrying one
    (spec 046), parked, the config's [agents] parked_days, as --parked-days when not 0
    (spec 092), patch, the gate's snapshot.json, as --patch (spec 103), by_number as
    --open-by-number, which reads the same open issues beside each other (#1995), wip, the
    config's [agents] wip, as --wip (spec 130, S-130-9), self_found, the config's [agents]
    self_found_held_since, as --self-found-since when set (spec 165), and config, the file the
    watch read (triage_config), as --config, so the read checks no other"""
    cmd = [sys.executable, str(TRIAGE_STATE), repo, "--json", "--no-cache"]  # S-158-8: the tick writes no row
    cmd += ["--bot-login", bot_login] if bot_login is not None else []
    cmd += ["--trusted-only"] if trusted_only else []
    cmd += ["--home", home] if home is not None else []
    cmd += [item for value in roles for item in ("--role", value)]
    cmd += [item for label in labels for item in ("--label", label)]
    cmd += ["--parked-days", str(parked)] if parked else []
    cmd += ["--patch", str(patch)] if patch is not None else []
    cmd += ["--open-by-number"] if by_number else []
    cmd += ["--wip", str(wip)] if wip is not None else []
    cmd += ["--self-found-since", self_found.isoformat()] if self_found is not None else []
    cmd += ["--config", str(config)] if config is not None else []
    return cmd


def triage_config(repo_dir: Path, given: Path | None) -> Path | None:
    """The --config of the triage read: the file the watch reads its own config from (policy_file),
    the gate's copy or the --repo-dir's, since the read runs in the working folder; None without one"""
    policy = policy_file(repo_dir, given)
    return None if policy is None else (repo_dir / policy).absolute()


PATCH_DRIFT = "tier 6 patch drift: "  # triage_state.py's stderr line for a patched reading a full read differs from


def triage_run(
    repo: str,
    bot_login: str | None = None,
    trusted_only: bool = False,
    home: str | None = None,
    roles: Sequence[str] = (),
    labels: Sequence[str] = (),
    parked: int = 0,
    patch: Path | None = None,
    by_number: bool = False,
    wip: int | None = None,
    self_found: dt.date | None = None,
    config: Path | None = None,
) -> tuple[int, str]:
    """triage_state.py's exit code (0 or 1) and its --json lines; with patch, each of its
    patch drift lines goes on to stderr (spec 103, S-103-21); with wip, its last line is the
    room under it (S-130-9), which the caller takes off"""
    cmd = triage_command(
        repo, bot_login, trusted_only, home, roles, labels, parked, patch, by_number, wip, self_found, config
    )
    return triage_result(triage_in_process(cmd), patch)


def triage_in_process(
    cmd: Sequence[str],
    run: Callable[[Sequence[str], Path | None], subprocess.CompletedProcess[str]] = triage.in_process,
) -> subprocess.CompletedProcess[str]:
    """S-148-7: triage_command's run, `shipmill state triage` in this process on the words after its
    program, starting no process: a JSON line per issue, its notes on stderr and its exit code, 2
    for a run that gave no result (triage.answered). It writes to none of the watch's own streams, so
    a read on another of the watch's threads keeps its. run stands in for triage's; it reads the
    checkout gh_call.working placed (#3136), else this process's working folder"""
    return run(list(cmd[2:]), working_folder())


def main_in_process(
    program: str, main: Callable[[list[str]], int], words: list[str]
) -> subprocess.CompletedProcess[str]:
    """A moved script's main called in this process on the words after its program: its stdout,
    stderr and exit code returned as its process returned them, a SystemExit's code as the
    interpreter exits with it, and any other exception as its traceback on stderr with exit 1, as
    the child died with them. Only this thread's output is taken (thread_output.captured)"""
    with thread_output.captured() as (out, err):
        try:
            code = main(words)
        except SystemExit as exc:
            code = script_commands.exit_code(exc.code)
        except Exception:  # noqa: BLE001 - the child's uncaught error: its traceback and exit 1
            traceback.print_exc()
            code = 1
    return subprocess.CompletedProcess([program, *words], code, out.getvalue(), err.getvalue())


def triage_result(proc: subprocess.CompletedProcess[str], patch: Path | None = None) -> tuple[int, str]:
    """triage_run's reading of a triage_state.py run that ended: its exit code and its lines,
    a failure stopping the watch (exit 2) with triage_state.py's error"""
    if proc.returncode not in (0, 1):
        sys.stderr.write(f"error: triage_state.py: {proc.stderr.strip()}\n")
        raise SystemExit(2)
    if patch is not None:
        sys.stderr.writelines(drift_lines(proc.stderr))
    return proc.returncode, proc.stdout


def drift_lines(stderr: str) -> list[str]:
    """triage_state.py --patch's `tier 6 patch drift: ...` lines, of its stderr's (S-103-21)"""
    return [f"{line}\n" for line in stderr.splitlines() if line.startswith(PATCH_DRIFT)]


def intake_rows(
    repo: str,
    code: int,
    triage: str,
    bot_login: str | None,
    trusted_only: bool,
    land: str | None,
    upgrades: Upgrades | None,
    untrusted_plans: frozenset[int],
    now: dt.datetime,
    directions: frozenset[int] = frozenset(),
    read: Callable[[list[str]], str] = run,
    queue_of: Callable[[list[dict[str, Any]]], tuple[Queue | None, list[WatchRow]]] | None = None,
    reads: IntakeReads | None = None,
    maintainers: Container[str] = frozenset(),
) -> list[WatchRow]:
    """The intake rows from triage_run's exit code and lines, the open pull requests, and the
    closed and merged ones labelled decided and updated in the veto window (spec 030);
    land is the effective [autonomy] land level, None without [agents]; directions are the
    open direction issues, never in the issue rows (spec 034). The pull requests' reads are
    intake_reads' with read and queue_of, or reads when given, read before (#1469); maintainers
    are those whose relayed veto counts (D-103, #3382)"""
    found = reads if reads is not None else intake_reads(repo, bot_login, trusted_only, now, read, queue_of)
    return found.waits + intake(
        repo,
        code,
        triage,
        found.prs,
        found.comments.__getitem__,
        bot_login,
        trusted_only,
        land,
        upgrades,
        untrusted_plans,
        found.closed,
        directions,
        queue=found.queue,
        maintainers=maintainers,
    )


@dataclass(frozen=True)
class IntakeReads:
    """What intake reads of the pull requests, none of it from triage_state.py"""

    prs: list[dict[str, Any]]
    closed: list[dict[str, Any]]
    comments: dict[int, Comments]
    queue: Queue | None
    waits: list[WatchRow]


def intake_reads(
    repo: str,
    bot_login: str | None,
    trusted_only: bool,
    now: dt.datetime,
    read: Callable[[list[str]], str] = run,
    queue_of: Callable[[list[dict[str, Any]]], tuple[Queue | None, list[WatchRow]]] | None = None,
) -> IntakeReads:
    """The open pull requests, the closed and merged ones labelled decided in the veto window,
    and the comments of every pull request intake may ask about, a labelled open one or a
    closed one, save a fork's with trusted_only: one batched read, not one read each (#842).
    queue_of reads the land window's queue from the open pull requests (spec 056, land_queue),
    with its PYPI_WAIT row"""
    prs = listed_prs(repo, bot_login, trusted_only, read)
    closed = decided_prs(repo, now, read)
    wanted = [pr for pr in prs if asked(pr) or own_draft(pr, bot_login)] + list(closed)
    numbers = [int(pr["number"]) for pr in wanted if not (trusted_only and pr["isCrossRepository"])]
    comments = batched_comments(repo, numbers, bot_login, read)
    queue, waits = (None, []) if queue_of is None else queue_of(prs)
    return IntakeReads(prs, closed, comments, queue, waits)


def decided_prs_command(repo: str, now: dt.datetime) -> list[str]:
    """gh's list of the closed and merged pull requests labelled decided and updated in
    triage_state.py's veto window (a veto comment updates one): gh's closed state lists merged
    ones too"""
    since = (now - TRIAGE.VETO_WINDOW).astimezone(TRIAGE.UTC).strftime("%Y-%m-%d")
    cmd = ["gh", "pr", "list", "-R", repo, "--state", "closed", "--label", item_rules.DECIDED_LABEL]
    return [*cmd, "--search", f"updated:>={since}", "--json", "number,isCrossRepository", "-L", str(ISSUE_LIMIT)]


def decided_prs(repo: str, now: dt.datetime, read: Callable[[list[str]], str] = run) -> list[dict[str, Any]]:
    """The pull requests decided_prs_command lists; as many as its limit is refused"""
    found: list[dict[str, Any]] = json.loads(read(decided_prs_command(repo, now)))
    if len(found) >= ISSUE_LIMIT:
        raise Refused(f"error: {repo} has {ISSUE_LIMIT}+ closed pull requests labelled {item_rules.DECIDED_LABEL}")
    return found


# -- approved specs nobody split (spec 053) ---------------------------------------------------

SPECS_FOLDER = "docs/specs"  # specs.py's DEFAULT_DIR, read at origin/<branch>
SPEC_UNSPLIT = "SPEC_UNSPLIT"  # an ISSUES row's triage state for an approved spec nobody split
HELD_ON = ("BLOCKED", "UNBLOCKED")  # triage_state.py's states whose note names the holds, pull requests too


def specs_module() -> ModuleType:
    """specs.py's logic, so a spec reads as `specs.py check` reads it, imported the first time a
    spec is read: no load from a file (S-148-9)"""
    return importlib.import_module("shipmill.scripts.specs")


def git_bytes(cmd: list[str], repo_dir: Path, stdin: bytes = b"") -> bytes:
    """A git command's output as bytes; a failed one stops the watch (exit 2)"""
    # the place's env, the gate's read token in an in-process read (S-148-12)
    proc = subprocess.run(cmd, cwd=repo_dir, input=stdin, capture_output=True, check=False, env=gh_call.environ())
    if proc.returncode != 0:
        said = proc.stderr.decode("utf-8", errors="replace").strip()
        sys.stderr.write(f"error: {shown_command(cmd)}: {said}\n")
        raise SystemExit(2)
    return proc.stdout


def branch_specs(repo_dir: Path, branch: str) -> list[tuple[str, str]]:
    """Each spec at origin/<branch>, the fetched branch and never the working tree, with its
    text: the plain files of docs/specs/ named NNN-<slug>.md (specs.py's NAME, TEMPLATE.md and
    README.md aside), in one git ls-tree and one git cat-file --batch. No folder, no spec; a
    ref git can't resolve, or any other git failure, stops the watch (exit 2)"""
    specs = specs_module()
    listed = git_bytes(["git", "ls-tree", "-z", f"origin/{branch}", "--", f"{SPECS_FOLDER}/"], repo_dir)
    blobs: list[tuple[str, str]] = []
    for entry in listed.decode("utf-8").split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        mode, kind, sha = meta.split(" ")
        name = path.rpartition("/")[2]
        plain = kind == "blob" and int(mode, 8) != SYMLINK_MODE
        if plain and name not in specs.NOT_SPECS and specs.NAME.match(name):
            blobs.append((path, sha))
    if not blobs:
        return []
    out = git_bytes(["git", "cat-file", "--batch"], repo_dir, "".join(f"{sha}\n" for _, sha in blobs).encode())
    found: list[tuple[str, str]] = []
    at = 0
    for path, sha in blobs:
        end = out.index(b"\n", at)
        header = out[at:end].decode("utf-8").split(" ")
        if len(header) != 3 or header[0] != sha or header[1] != "blob":
            raise Refused(f"error: git cat-file --batch printed {out[at:end][:200]!r} for {path}")
        size = int(header[2])
        found.append((path, out[end + 1 : end + 1 + size].decode("utf-8")))
        at = end + 1 + size + 1  # the blob ends with a newline of git's own
    return found


def unsplit_specs(files: list[tuple[str, str]]) -> list[tuple[str, Any]]:
    """The specs whose status is approved and whose Issues section lists no build issue, as
    specs.py parses them (an issue line `- owner/repo#N: ...` or `- #N: ...`)"""
    found = []
    for path, text in files:
        spec, _ = specs_module().parse(Path(path), text)
        if spec is not None and spec.status == "approved" and not spec.issues:
            found.append((path, spec))
    return found


def linked_specs(lines: list[dict[str, Any]]) -> set[str]:
    """The spec files the open issues' bodies name, as triage_state.py's "specs" lists them"""
    found: set[str] = set()
    for line in lines:
        specs = line.get("specs", [])
        if not isinstance(specs, list) or not all(isinstance(s, str) for s in specs):
            raise Refused(f"error: triage_state.py printed #{line.get('number')}'s specs as {specs!r}, not paths")
        found.update(specs)
    return found


def adding_commit(repo_dir: Path, branch: str, path: str) -> str | None:
    """The newest commit of origin/<branch> that added path, None when none did. A shallow
    clone is refused (exit 2): its boundary commit reads as adding every file, so the pull
    request read would be the wrong one"""
    shallow = git_bytes(["git", "rev-parse", "--is-shallow-repository"], repo_dir).decode("utf-8").strip()
    if shallow == "true":
        raise Refused(
            f"error: {repo_dir} is a shallow clone, so the pull request that added {path} can't be"
            f" read: run `git -C {repo_dir} fetch --unshallow origin` first (spec 053)"
        )
    cmd = ["git", "log", "-n", "1", "--diff-filter=A", "--format=%H", f"origin/{branch}", "--", path]
    sha = git_bytes(cmd, repo_dir).decode("utf-8").strip()
    return sha or None


def adding_pulls(repo: str, sha: str, read: Callable[[list[str]], str] = run) -> list[int]:
    """The merged pull requests GitHub associates with the commit that added a spec: one REST
    read, made only for an approved spec nobody split whose file no open issue links"""
    found = json.loads(read(["gh", "api", f"repos/{repo}/commits/{sha}/pulls"]))
    if not isinstance(found, list) or not all(isinstance(p, dict) and isinstance(p.get("number"), int) for p in found):
        raise Refused(f"error: gh api repos/{repo}/commits/{sha}/pulls printed no list of pull requests")
    return sorted(int(p["number"]) for p in found if p.get("merged_at"))


def held_on(lines: list[dict[str, Any]], repo: str, pulls: list[int]) -> bool:
    """Whether an open issue reads BLOCKED or UNBLOCKED on one of the pull requests, as
    triage_state.py's note names a hold: owner/repo#N:<state>"""
    names = [re.compile(rf"(?<![\w.-]){re.escape(repo)}#{n}:", re.IGNORECASE) for n in pulls]
    return any(
        line["state"] in HELD_ON and any(name.search(str(line.get("note", ""))) for name in names) for line in lines
    )


def spec_rows(
    repo: str, repo_dir: Path, branch: str, triage: str, read: Callable[[list[str]], str] = run
) -> list[WatchRow]:
    """SPEC_UNSPLIT (spec 053): one ISSUES row per spec at origin/<branch> that is approved,
    lists no build issue, and that no open issue follows: none links its file in its body, and
    none reads BLOCKED or UNBLOCKED on the pull request that added it. The pull request is read
    (one git log and one gh read) only for a spec the first two leave, so a repo whose
    approved specs are split reads nothing of GitHub here. triage is triage_state.py's lines"""
    candidates = unsplit_specs(branch_specs(repo_dir, branch))
    if not candidates:
        return []
    lines = [json.loads(line) for line in triage.splitlines()]
    linked = linked_specs(lines)
    rows: list[WatchRow] = []
    for path, spec in candidates:
        if path in linked:
            continue
        sha = adding_commit(repo_dir, branch, path)
        if sha is not None and held_on(lines, repo, adding_pulls(repo, sha, read)):
            continue
        said = "approved, no build issues, no open issue follows it"
        detail = f"{SPEC_UNSPLIT} {spec.id} {spec.title} ({path}): {said}"
        rows.append(Row("ISSUES", path, detail, skill_fix("github-issue-triage", repo)))
    return rows


# -- goal plans (spec 028) ------------------------------------------------------------------


@dataclass(frozen=True)
class Plans:
    """What intake_state.py --plans's plan rows add to the report"""

    rows: list[WatchRow]  # PLANS, one row for every plan state that needs a session
    untrusted: frozenset[int]  # with trusted_only, the open plan issues the --bot-login didn't open


def plan_wip(table: dict[str, str] | None, policy: Path) -> int | None:
    """[agents] wip (agents_table's), the limit no-work plans wait under; None without it"""
    value = None if table is None else table.get("wip")
    if value is None:
        return None
    if re.fullmatch(r"[1-9]\d*", value) is None:
        raise Refused(f"error: {policy}: [agents] wip must be a whole number from 1, got {value}")
    return int(value)


ALL_GOALS = "all"  # --plans --goals --projects: the goals whole, their triggers and report among them
GOAL_PROPOSALS = "proposals"  # --no-goal-triggers too: the goal proposals' states alone (#1866)
NO_GOALS = "none"  # --plans --projects --no-goal-triggers: no goal's row (#1866), the sweep's (D-165)


def report_goals(host: bool) -> str:
    """D-165 (#2488): how report_rows runs intake_state.py's goals. The full report (host) reads
    them whole, spec 027's goal report among them, for its GOALS, PLANS, and DIRECTION_DUE rows;
    a read without the host's rows (the sweep, tiers 5 and 7) reads no goal's trigger, so no gate
    tick runs retro.py gather --goals or takes its report.lock"""
    return ALL_GOALS if host else NO_GOALS


def intake_run(
    repo: str,
    repo_dir: Path,
    plans: bool,
    tool: str | None = None,
    bot_login: str | None = None,
    wip: int | None = None,
    execute: Spawn = spawn,
    roles: Sequence[str] = (),
    projects_only: bool = False,
    goals: str = ALL_GOALS,
    config: Path | None = None,
) -> str:
    """intake_state.py --json's lines, run once per repo in the checkout, where it reads the
    config (spec 074). With plans (a checkout with docs/product.md, spec 028) it runs with
    --plans, --goals, and --projects (spec 106: each goal's state and the project heads, whose
    actions are the PLANS row's too) and reads the direction with `shipmill product show` (the plugin's pinned version,
    or --tool's when a person passed one), with wip as --wip and each of roles as a --role, so
    a relayed answer naming a maintainer counts (D-68); without, none of those flags. With
    projects_only beside plans, --projects alone, still with --tool and the roles: an --item
    read of an item no plan or goal row can name (#1831). With goals GOAL_PROPOSALS, also
    --no-goal-triggers, and with NO_GOALS, --plans --projects --no-goal-triggers (#1866; the
    sweep's read, D-165). With config, this watch's --config, also --config config,
    so it reads no config of its own (#2502). A failure (exit 2) stops the watch, save the pinned
    shipmill's "no version" error, which it has retried already: that raises PypiWait (#597)"""
    cmd = intake_command(repo, plans, tool, bot_login, wip, roles, projects_only, goals, config)
    return intake_result(execute(cmd, repo_dir, None), plans, tool)


def intake_command(
    repo: str,
    plans: bool,
    tool: str | None = None,
    bot_login: str | None = None,
    wip: int | None = None,
    roles: Sequence[str] = (),
    projects_only: bool = False,
    goals: str = ALL_GOALS,
    config: Path | None = None,
) -> list[str]:
    """intake_run's intake_state.py command line"""
    if goals not in (ALL_GOALS, GOAL_PROPOSALS, NO_GOALS):
        raise ValueError(f"intake_run's goals is {goals!r}, not one of {ALL_GOALS}, {GOAL_PROPOSALS}, {NO_GOALS}")
    read = {
        ALL_GOALS: ["--plans", "--goals", "--projects"],
        GOAL_PROPOSALS: ["--plans", "--goals", "--projects", "--no-goal-triggers"],
        NO_GOALS: ["--plans", "--projects", "--no-goal-triggers"],
    }[goals]
    flags = (["--projects"] if projects_only else read) if plans else []
    cmd = [sys.executable, str(INTAKE_STATE), repo, *flags, "--json"]
    if plans:
        cmd += ["--tool", tool] if tool is not None else []
        cmd += ["--wip", str(wip)] if wip is not None and not projects_only else []
    cmd += ["--bot-login", bot_login] if bot_login is not None else []
    cmd += [item for value in roles for item in ("--role", value)] if plans else []
    cmd += ["--config", str(config.absolute())] if config is not None else []
    return cmd


def intake_result(proc: subprocess.CompletedProcess[str], plans: bool, tool: str | None = None) -> str:
    """intake_run's reading of an intake_state.py run that ended: its lines, PypiWait for the
    pinned shipmill's "no version", a failure stopping the watch"""
    if proc.returncode == 2 and plans and tool is None and no_version(proc.stderr) == plugin_version():
        raise PypiWait(plugin_version())
    if proc.returncode not in (0, 1):  # 1 is "something needs action", not a failure
        ran = "intake_state.py --plans" if plans else "intake_state.py"
        raise Refused(f"error: {ran} failed with exit {proc.returncode}: {proc.stderr.strip()}")
    return proc.stdout


def plan_line(line: str) -> dict[str, Any] | None:
    """One of intake_state.py's --json lines when it is a plan row, checked; None for the
    autonomy line and the feedback rows"""
    try:
        row = json.loads(line)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: intake_state.py printed {line[:200]!r}, not JSON: {exc}") from None
    if not isinstance(row, dict) or row.get("kind") not in ("goal", "plan"):
        return None
    number, author = row.get("number"), row.get("author")
    well_formed = row.get("state") in PLAN_STATES
    if row["kind"] == "goal":
        well_formed &= isinstance(row.get("goal"), str) and GOAL_ID.fullmatch(row["goal"]) is not None
    else:
        well_formed &= isinstance(number, int) and not isinstance(number, bool) and number > 0
        well_formed &= isinstance(author, str) and bool(author)
    if not well_formed:
        raise Refused(f"error: intake_state.py printed a malformed plan row: {line[:200]!r}")
    return row


def a_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def a_number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def goal_line(line: str) -> dict[str, Any] | None:
    """Spec 106: one of intake_state.py's --json lines when it is a goal's state (kind
    "goal-state", from --goals), a project head's (kind "project", from --projects), or an
    accepted opportunity's that names its goal (ACCEPTED_INTO, GOAL_PROPOSAL_DUE, GOAL_PROPOSED,
    NEEDS_GOAL), checked; None for any other line. A state, holder, or field intake_state.py
    could not have printed is refused, so no issue's text reaches a row"""
    try:
        row = json.loads(line)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: intake_state.py printed {line[:200]!r}, not JSON: {exc}") from None
    if not isinstance(row, dict):
        return None
    kind, state, number = row.get("kind"), row.get("state"), row.get("number")
    if kind == "goal-state":
        goal, holder, by = row.get("goal"), row.get("holder"), row.get("by")
        well_formed = state in GOAL_STATES and isinstance(row.get("note"), str)
        well_formed &= holder is None or holder in GOAL_HOLDERS
        well_formed &= by is None or (isinstance(by, str) and HORIZON.fullmatch(by) is not None)
        if state == "GOAL_PROPOSED":  # a goal-proposal issue, not yet in the direction
            well_formed &= goal is None and a_number(number)
        else:
            well_formed &= isinstance(goal, str) and GOAL_ID.fullmatch(goal) is not None
        what = "goal"
    elif kind == "project":
        holder, check, parts = row.get("holder"), row.get("check"), row.get("parts")
        well_formed = state in PROJECT_STATES and a_number(number) and isinstance(row.get("note"), str)
        well_formed &= holder is None or holder in PROJECT_HOLDERS
        well_formed &= check is None or a_number(check)
        well_formed &= isinstance(parts, dict) and set(parts) == {"open", "closed"}
        well_formed &= isinstance(parts, dict) and all(a_count(v) for v in parts.values())
        what = "project"
    elif kind == "opportunity" and state in OPPORTUNITY_GOAL_STATES:
        author, association = row.get("author"), row.get("association")
        well_formed, what = a_number(number) and {"author", "association"} <= set(row), "opportunity"
        well_formed &= author is None or (isinstance(author, str) and bool(author))
        well_formed &= association is None or (isinstance(association, str) and association.isupper())
    else:
        return None
    if not well_formed:
        raise Refused(f"error: intake_state.py printed a malformed {what} row: {line[:200]!r}")
    return row


def trusted_plans(text: str, bot_login: str | None, trusted_only: bool) -> frozenset[int]:
    """The plan issues trusted as PLAN_OPEN's are (D-16): the --bot-login's, or with
    trusted_only off an OWNER's, MEMBER's, or COLLABORATOR's"""
    found = set()
    for line in text.splitlines():
        row = plan_line(line) if goal_line(line) is None else None
        if row is None or row["kind"] != "plan":
            continue
        ours = bot_login is not None and row["author"].lower() == bot_login.lower()
        if ours or (not trusted_only and trusted_row(row.get("association"), row["author"])):
            found.add(int(row["number"]))
    return frozenset(found)


def replaced_by(line: str, row: dict[str, Any]) -> int:
    """A PLAN_REPLACED row's newer plan, from its note `by #<new>` (S-106-10)"""
    by = re.fullmatch(r"by #([1-9]\d*)", str(row.get("note") or ""))
    if by is None:
        raise Refused(f"error: intake_state.py printed a malformed plan row: {line[:200]!r}")
    return int(by.group(1))


def plans_rows(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> Plans:
    """PLANS from intake_state.py --plans --json's lines: each plan state that needs a session
    (PLAN_DUE, PLAN_ANSWERED, PLAN_ACCEPTED, PLAN_DONE, PLAN_HOLD_MET,
    PLAN_REPLACED) with its goals (G-n) and plan issues (#N), then spec 106's (S-106-26):
    GOAL_OVERDUE with its goals, GOAL_PROPOSAL_DUE and NEEDS_GOAL with their opportunities, and
    PROJECT_START_DUE, PROJECT_IDLE, and PROJECT_STOP_DUE with their heads. With trusted_only,
    an open plan issue the --bot-login didn't open is in none and in untrusted instead (D-16):
    an unattended session never starts for it. A goal's row (no-work, or a request
    intake_state.py read from a trusted author only) is the direction's, as a goal's state is;
    an opportunity carries the maintainer's accept label, and a head intake_state.py reads
    only when a trusted author opened or labelled it. Goal ids and numbers only, never an
    issue's text (D-16)"""
    listed: dict[str, list[str]] = {}
    untrusted: set[int] = set()
    trusted = trusted_plans(text, bot_login, trusted_only)
    for line in text.splitlines():
        found = goal_line(line)
        if (
            found is not None
            and found["kind"] == "opportunity"
            and trusted_only
            and not opener_trusted(found, bot_login)
        ):
            untrusted.add(found["number"])  # D-16: an outsider's accepted opportunity starts no session
            continue
        if found is not None and found["state"] in PLANS_ACTION:
            token = found["goal"] if found["kind"] == "goal-state" else f"#{found['number']}"
            listed.setdefault(found["state"], []).append(token)
        row = plan_line(line) if found is None else None
        if row is None:
            continue
        if row["kind"] == "plan" and trusted_only and row["state"] != "PLAN_DECLINED":
            ours = bot_login is not None and row["author"].lower() == bot_login.lower()
            if not ours:
                untrusted.add(row["number"])
                continue
        if row["state"] == "PLAN_REPLACED" and replaced_by(line, row) not in trusted:
            continue  # D-16: only a trusted plan replaces one, so an outsider's never closes the App's
        if row["state"] in PLAN_ACTION:
            token = row["goal"] if row["kind"] == "goal" else f"#{row['number']}"
            listed.setdefault(row["state"], []).append(token)
    detail = "; ".join(f"{s} {' '.join(listed[s])}" for s in PLANS_ACTION if s in listed)
    rows = [Row("PLANS", repo, detail, skill_fix("product-intake", repo))] if detail else []
    return Plans(rows, frozenset(untrusted))


def plans_waiting(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[WatchRow]:
    """#1680: PLAN_OPEN from intake_state.py --plans --json's lines, the plan issues it reads
    PLAN_OPEN, as #N, whose answer is the maintainer's: fleet.py queue's PLAN items. Report-only:
    no action and no agent's, so no session starts for a plan only the maintainer answers; the sweep
    prints it as a row no tier hands (plans_open, S-149-8). Trusted as the queue trusts an item
    (D-16): one the --bot-login opened, or an OWNER, MEMBER, or COLLABORATOR; with trusted_only,
    the --bot-login's alone, as
    PLANS reads it. A plan noted `unclear accept asked` (spec 096) is in none: its question
    waits, so it is NEEDS_DECISION's, as fleet.py queue lists it in QUESTION alone. Numbers
    only, never an issue's text"""
    waiting: list[str] = []
    for line in text.splitlines():
        row = plan_line(line)
        if row is None or row["kind"] != "plan":
            continue
        association = row.get("association")
        if association is not None and not isinstance(association, str):
            raise Refused(f"error: intake_state.py printed a malformed plan row: {line[:200]!r}")
        # spec 106: a plan past its answer date still waits on the maintainer's answer, and every
        # open plan's note ends with that date, so the unclear-accept note is read by its start
        if row["state"] not in (PLAN_OPEN, PLAN_OVERDUE) or str(row.get("note") or "").startswith(UNCLEAR_ACCEPT_ASKED):
            continue
        ours = bot_login is not None and row["author"].lower() == bot_login.lower()
        if ours or (not trusted_only and trusted_row(association, row["author"])):
            waiting.append(f"#{row['number']}")
    return [Row(PLAN_OPEN, repo, " ".join(waiting), PLAN_OPEN_FIX)] if waiting else []


def plans_filed(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[WatchRow]:
    """#1724: PLAN_FILED from intake_state.py --plans --json's lines, the accepted plans it reads
    PLAN_FILED whose note names kept items of this repo with another parent (D-114: named, never
    the plan's sub-issues), each `#N(another parent: #a, #b)`, trusted as plans_waiting trusts a
    plan (D-16); the gate's walk reads what such a plan waits on from it.
    Report-only: no action, no agent's, and in no --tier or --sweep read, so no session starts
    for it, and S-096-13's PLANS row still lists no filed plan. A note naming another parent in
    any other form is refused, so no issue's text reaches the row"""
    filed: list[str] = []
    for line in text.splitlines():
        row = plan_line(line)
        if row is None or row["kind"] != "plan" or row["state"] != PLAN_FILED:
            continue
        note, association = str(row.get("note") or ""), row.get("association")
        if association is not None and not isinstance(association, str):
            raise Refused(f"error: intake_state.py printed a malformed plan row: {line[:200]!r}")
        found = ANOTHER_PARENT.search(note)
        if found is None:
            if "another parent:" in note:
                raise Refused(f"error: intake_state.py printed a malformed plan row: {line[:200]!r}")
            continue
        ours = bot_login is not None and row["author"].lower() == bot_login.lower()
        if ours or (not trusted_only and trusted_row(association, row["author"])):
            filed.append(f"#{row['number']}(another parent: {found.group(1)})")
    return [Row(PLAN_FILED, repo, "; ".join(filed))] if filed else []


def item_states(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[WatchRow]:
    """S-106-25: from intake_state.py --plans --goals --projects --json's lines, the rows a
    goal's, a plan's, and a project head's condition is read from (plans_open reads PLAN_STATE's
    waiting plans, S-149-8; the --item and --open-items reads went with D-205), each part a
    fixed form of ids, numbers, states, and dates (D-16):
      GOAL_STATE     `G-<n> <STATE> holder=<h>[ by=<horizon>][ on=#P]` per goal of kind goal, on
                     the plan or project its note names; `#N GOAL_PROPOSED holder=maintainer` per
                     goal proposal
      PLAN_STATE     `#N PLAN_OPEN answer_by=<date>`, `#N PLAN_OVERDUE answer_by=<date>`, each
                     ending ` edited` for a plan whose body was edited after its accept (intake's
                     note "edited after accept", #2100), `#N PLAN_REPLACED replaced_by=#M`, and
                     `#N PLAN_ANSWERED answer=edit` (a plan sent back with an edit, #1925), per
                     plan trusted as PLAN_OPEN's
      PROJECT_STATE  `#N <STATE> holder=<h>[ check=#C][ held=label|check][ checked]` per head
                     (` checked` marks a closing head whose check issue is closed), then
                     `active K of N` under [agents] projects and `overdue <owner/repo>#P` per
                     overdue plan of the product it read (its own, and those PLAN_WAITS names)
      OPPORTUNITY_STATE  `#N ACCEPTED_INTO goal=G-<n>`, `#N GOAL_PROPOSED proposal=#P`,
                     `#N GOAL_PROPOSAL_DUE`, and `#N NEEDS_GOAL` per accepted opportunity, its
                     opener trusted as the PLANS row trusts it (#2009)"""
    goals: list[str] = []
    plans: list[str] = []
    heads: list[str] = []
    overdue: list[str] = []
    opportunities: list[str] = []
    for line in text.splitlines():
        found = goal_line(line)
        if found is not None and found["kind"] == "opportunity":
            opportunities += opportunity_parts(line, found, bot_login, trusted_only)
            continue
        if found is not None and found["kind"] == "goal-state":
            holder = found["holder"] or "none"
            if found["state"] == "GOAL_PROPOSED":
                goals.append(f"#{found['number']} GOAL_PROPOSED holder={holder}")
                continue
            part = f"{found['goal']} {found['state']} holder={holder}"
            part += "" if found["by"] is None else f" by={found['by']}"
            on = NOTE_NUMBER.search(found["note"])
            goals.append(part + ("" if on is None else f" on=#{on.group(1)}"))
        elif found is not None and found["kind"] == "project":
            part = f"#{found['number']} {found['state']} holder={found['holder'] or 'none'}"
            part += "" if found["check"] is None else f" check=#{found['check']}"
            if found["state"] == "PROJECT_HELD":
                part += " held=label" if found["note"] == "labelled held" else " held=check"
            if found["state"] == "PROJECT_CLOSING" and CHECKED_NOTE.fullmatch(found["note"]):
                part += " checked"  # the check ran: the head waits on whoever closes it
            heads.append(part)
        row = plan_line(line) if found is None else None
        if row is None:
            continue
        note = str(row.get("note") or "")
        if row["kind"] == "goal":
            waits = OVERDUE_NOTE.fullmatch(note) if row["state"] == "PLAN_WAITS" else None
            overdue += [] if waits is None else [waits.group(1)]
            continue
        association = row.get("association")
        ours = bot_login is not None and row["author"].lower() == bot_login.lower()
        if not (ours or (not trusted_only and trusted_row(association, row["author"]))):
            continue
        answer_by = row.get("answer_by")
        dated = row["state"] == PLAN_OVERDUE or (row["state"] == PLAN_OPEN and answer_by is not None)
        if dated:  # an overdue plan always carries its date (S-106-8)
            if not isinstance(answer_by, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", answer_by) is None:
                raise Refused(f"error: intake_state.py printed a malformed plan row: {line[:200]!r}")
            edited = " edited" if note.startswith(EDITED_AFTER_ACCEPT) else ""  # #2100: its accept unread
            plans.append(f"#{row['number']} {row['state']} answer_by={answer_by}{edited}")
            overdue += [f"{repo}#{row['number']}"] if row["state"] == PLAN_OVERDUE else []
        elif row["state"] == "PLAN_REPLACED":
            plans.append(f"#{row['number']} PLAN_REPLACED replaced_by=#{replaced_by(line, row)}")
        elif row["state"] == "PLAN_ANSWERED" and note == "edit":  # #1925: sent back, intake's to revise
            plans.append(f"#{row['number']} PLAN_ANSWERED answer=edit")
    first = intake_first(text) if text else {}
    projects = first.get("projects")
    if projects is not None:
        heads.append(f"active {projects['active']} of {projects['limit']}")
    overdue += list(first.get("overdue") or ())  # the product's, other repos' among them (S-106-25)
    once: dict[str, str] = {}
    for ref in sorted(overdue):  # one plan once, whatever its case: the spelling read first
        once.setdefault(ref.lower(), ref)
    heads += [f"overdue {ref}" for ref in sorted(once.values(), key=str.lower)]
    found_rows = [(GOAL_STATE, goals), (PLAN_STATE, plans), (PROJECT_STATE, heads), (OPPORTUNITY_STATE, opportunities)]
    return [Row(state, repo, "; ".join(parts)) for state, parts in found_rows if parts]


def opportunity_parts(line: str, row: dict[str, Any], bot_login: str | None, trusted_only: bool) -> list[str]:
    """#2009: an opportunity row's OPPORTUNITY_STATE part, none for a state that names no goal or,
    with trusted_only, for an outsider's opportunity (D-16, as plans_rows trusts it)"""
    trusted = not trusted_only or opener_trusted(row, bot_login)
    return [opportunity_part(line, row)] if row["state"] in OPPORTUNITY_ITEM_STATES and trusted else []


def opportunity_part(line: str, row: dict[str, Any]) -> str:
    """#2009: an accepted opportunity's OPPORTUNITY_STATE part, the goal id or the proposal's
    number its note names, checked (D-16); a note that names neither is refused"""
    part = f"#{row['number']} {row['state']}"
    note = str(row.get("note") or "")
    if row["state"] == "ACCEPTED_INTO":
        if GOAL_ID.fullmatch(note) is None:
            raise Refused(f"error: intake_state.py printed a malformed opportunity row: {line[:200]!r}")
        return f"{part} goal={note}"
    if row["state"] == "GOAL_PROPOSED":
        proposal = NOTE_NUMBER.search(note)
        if proposal is None:
            raise Refused(f"error: intake_state.py printed a malformed opportunity row: {line[:200]!r}")
        return f"{part} proposal=#{proposal.group(1)}"
    return part


# -- each goal's measure reading and the direction proposals (spec 110) ----------------------


def goal_report_line(line: str) -> dict[str, Any] | None:
    """S-110-5: one of intake_state.py's --json lines when it is a goal's measure reading (kind
    "goal-report"), checked; None for any other line. A missing key, a status outside spec
    027's four, a goal id GOAL_ID doesn't match, a met_weeks or weeks_unserved that isn't a
    non-negative integer, or any other value intake_state.py could not have printed stops the
    watch, naming the line"""
    try:
        row = json.loads(line)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: intake_state.py printed {line[:200]!r}, not JSON: {exc}") from None
    if not isinstance(row, dict) or row.get("kind") != "goal-report":
        return None
    goal, text = row.get("goal"), row.get("value_text")
    well_formed = set(row) >= GOAL_REPORT_KEYS
    well_formed &= isinstance(goal, str) and GOAL_ID.fullmatch(goal) is not None
    well_formed &= row.get("goal_kind") is None or row.get("goal_kind") in GOAL_KINDS
    well_formed &= row.get("status") in GOAL_REPORT_STATUSES
    well_formed &= text is None or (isinstance(text, str) and bool(text) and "\n" not in text)
    well_formed &= a_count(row.get("met_weeks")) and a_count(row.get("weeks_unserved"))
    well_formed &= isinstance(row.get("stalled"), bool)
    well_formed &= row.get("ended") is None or row.get("ended") in GOAL_ENDED
    if not well_formed:
        raise Refused(f"error: intake_state.py printed a malformed goal-report line: {line[:200]!r}")
    return row


def goal_reports(text: str) -> list[dict[str, Any]]:
    """The run's goal-report lines, in the direction's order, each checked (S-110-5)"""
    return [row for row in map(goal_report_line, text.splitlines()) if row is not None]


def goals_row(text: str, repo: str) -> list[WatchRow]:
    """S-110-3: GOALS from intake_state.py --plans --goals --json's lines, one `; `-separated
    entry per goal in the direction's order: `G-n <status>`, ` (<value_text>)` when it has one,
    `, <K> weeks` when met_weeks is above 0, `, <state>` from the goal's spec 106 row in the
    same run for a goal of kind goal, and `, stalled <N> weeks` when stalled, N its
    weeks_unserved. Report-only (S-110-4): no action, no agent's, no fix, and in no --tier or
    --sweep read; none without a goal-report line. Goal ids, statuses, and metrics.py's value
    text only, never an issue's text (D-16)"""
    states: dict[str, str] = {}
    for line in text.splitlines():
        found = goal_line(line)
        if found is not None and found["kind"] == "goal-state" and found["goal"] is not None:
            states[found["goal"]] = found["state"].removeprefix("GOAL_").lower()
    entries: list[str] = []
    for report in goal_reports(text):
        entry = f"{report['goal']} {report['status']}"
        entry += "" if report["value_text"] is None else f" ({report['value_text']})"
        entry += f", {report['met_weeks']} weeks" if report["met_weeks"] > 0 else ""
        if report["goal_kind"] == "goal":
            state = states.get(report["goal"])
            if state is None:  # spec 106 gives every goal of kind goal its row in the same run
                raise Refused(f"error: intake_state.py printed no goal-state row for {report['goal']}, a goal")
            entry += f", {state}"
        entry += f", stalled {report['weeks_unserved']} weeks" if report["stalled"] else ""
        entries.append(entry)
    return [Row(GOALS, repo, "; ".join(entries))] if entries else []


def due_goals(text: str) -> list[tuple[str, str]]:
    """S-110-6: each goal due for a direction proposal, in the direction's order, as (goal,
    reason): `met for 4 weeks` when it has a measure line whose met_weeks reached MET_WEEKS,
    else `stalled for 3 weeks` when it is of kind goal or of no kind and stalled; a standing
    measure is never due as stalled, a goal whose ended is met or dropped is never due, and a
    goal met and stalled at once is due once, as met (the retro's step 4)"""
    due: list[tuple[str, str]] = []
    for report in goal_reports(text):
        if report["ended"] is not None:
            continue
        if report["status"] in GOAL_MEASURED and report["met_weeks"] >= MET_WEEKS:
            due.append((report["goal"], f"met for {MET_WEEKS} weeks"))
        elif report["stalled"] and report["goal_kind"] != "measure":
            due.append((report["goal"], f"stalled for {STALLED_WEEKS} weeks"))
    return due


def direction_titles(goal: str) -> tuple[str, str]:
    """A goal's two proposal titles, as the retro's step 4 opens them"""
    return f"Direction: {goal} met for {MET_WEEKS} weeks", f"Direction: {goal} stalled for {STALLED_WEEKS} weeks"


def title_key(title: str) -> str:
    """A title without case, punctuation, or extra spacing: retro.py's normal, which dedupe matches on"""
    return " ".join(re.sub(r"[\W_]+", " ", title.casefold()).split())


def proposed_titles(repo: str, bot_login: str | None, read: Callable[[list[str]], str] = run) -> frozenset[str]:
    """S-110-7: the titles (title_key's) of the Direction issues that count as proposed, from
    one search of the repo's issues titled Direction:, open or closed: an open one, or one
    closed as not planned (a decline, D-10), as retro.py dedupe reads DUPLICATE and DECLINED,
    opened by an OWNER, MEMBER, or COLLABORATOR or by the --bot-login (D-16). One by anyone
    else, or closed as completed, counts for nothing"""
    query = f"repo:{repo} is:issue {DIRECTION_SEARCH}"
    jq = ".items[] | {title, state, state_reason, author_association, login: .user.login}"
    cmd = ["gh", "api", "-X", "GET", "search/issues", "-f", f"q={query}", "-f", "per_page=100", "--paginate"]
    found: set[str] = set()
    for line in read([*cmd, "--jq", jq]).splitlines():
        try:
            issue = json.loads(line)
        except json.JSONDecodeError as exc:
            raise Refused(f"error: gh api search/issues printed {line[:200]!r}, not JSON: {exc}") from None
        if not isinstance(issue, dict) or not isinstance(issue.get("title"), str):
            raise Refused(f"error: gh api search/issues printed {line[:200]!r}, not an issue")
        login = issue.get("login")
        ours = bot_login is not None and isinstance(login, str) and login.lower() == bot_login.lower()
        if not (ours or trusted_row(issue.get("author_association"), login)):
            continue
        if issue.get("state") == "open" or issue.get("state_reason") == "not_planned":
            found.add(title_key(issue["title"]))
    return frozenset(found)


def direction_due_rows(
    text: str, repo: str, bot_login: str | None = None, read: Callable[[list[str]], str] = run
) -> list[WatchRow]:
    """S-110-6, S-110-7: DIRECTION_DUE, `G-1 met for 4 weeks; G-6 stalled for 3 weeks`, each due
    goal (due_goals) but one already proposed: either of its two titles (direction_titles)
    among proposed_titles, read once and only when a goal is due. An action and an agent's: the
    session opens each goal's Direction issue (spec 110). Goal ids only (D-16), so the row is
    the same with --trusted-only"""
    due = due_goals(text)
    if not due:
        return []
    proposed = proposed_titles(repo, bot_login, read)
    listed = [
        f"{goal} {reason}" for goal, reason in due if not any(title_key(t) in proposed for t in direction_titles(goal))
    ]
    return [Row(DIRECTION_DUE, repo, "; ".join(listed), skill_fix("github-ship-watch", repo))] if listed else []


def measure_rows(
    text: str, repo: str, bot_login: str | None, host: bool, read: Callable[[list[str]], str] = run
) -> list[WatchRow]:
    """Spec 110's rows from the one intake_state.py --plans --goals run of a checkout with
    docs/product.md: GOALS in the full report alone (host), never in a --tier or --sweep read
    (S-110-4), then DIRECTION_DUE from the lines given. A --tier or --sweep read runs intake
    without the goal triggers, so it has no goal-report line and no DIRECTION_DUE (D-165)"""
    goals = goals_row(text, repo) if host else []
    return goals + direction_due_rows(text, repo, bot_login, read)


# -- handed-over requests and accepted opportunities (spec 074) ------------------------------


@dataclass(frozen=True)
class Feedback:
    """What intake_state.py --json's feedback lines add to the report (spec 074)"""

    rows: list[WatchRow]  # SPEC_DUE and FEEDBACK_DUE, at most one of each per repo
    untrusted: frozenset[int]  # with trusted_only, the outsiders' requests and opportunities


def intake_outcomes(value: object) -> bool:
    """Whether the autonomy line's outcomes (spec 101) is well formed: a limit of at least 1,
    the in-flight count, and the room, N - K never below 0"""
    if not isinstance(value, dict) or set(value) != {"limit", "in_flight", "room"}:
        return False
    if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in value.values()):
        return False
    return bool(value["limit"] >= 1 and value["room"] == max(value["limit"] - value["in_flight"], 0))


def intake_projects(value: object) -> bool:
    """Whether the autonomy line's projects (S-106-28) is well formed: a limit of at least 1,
    the active count, and the room, N - K never below 0"""
    if not isinstance(value, dict) or set(value) != {"limit", "active", "room"}:
        return False
    if not all(a_count(v) for v in value.values()):
        return False
    return bool(value["limit"] >= 1 and value["room"] == max(value["limit"] - value["active"], 0))


def intake_overdue(value: object) -> bool:
    """Whether the autonomy line's overdue (S-106-25) is well formed: one or more owner/repo#P"""
    refs = value if isinstance(value, list) else []
    return bool(refs) and all(isinstance(r, str) and OVERDUE_REF.fullmatch(r) is not None for r in refs)


def intake_first(text: str) -> dict[str, Any]:
    """The first line intake_state.py --json prints, as intake_level checked it"""
    intake_level(text)
    found: dict[str, Any] = json.loads(text.splitlines()[0])
    return found


def intake_level(text: str) -> str:
    """The [autonomy] intake level from the autonomy line intake_state.py --json prints first,
    with the product's outcomes in flight when [agents] outcomes is set (spec 101) and its
    active projects when [agents] projects is (spec 106)"""
    first = text.splitlines()[0] if text else ""
    try:
        line = json.loads(first)
    except json.JSONDecodeError:
        line = None
    keys = set(line) if isinstance(line, dict) else set()
    well_formed = {"autonomy"} <= keys <= {"autonomy", "outcomes", "projects", "overdue"}
    well_formed &= "overdue" not in keys or intake_overdue(line["overdue"])
    well_formed &= "outcomes" not in keys or intake_outcomes(line["outcomes"])
    well_formed &= "projects" not in keys or intake_projects(line["projects"])
    level = line.get("autonomy") if isinstance(line, dict) and well_formed else None
    if level not in INTAKE_LEVELS:
        raise Refused(f"error: intake_state.py printed {first[:200]!r} first, not its autonomy line")
    return str(level)


def feedback_line(line: str) -> dict[str, Any] | None:
    """One of intake_state.py's --json lines when it is a NEW_FEEDBACK or ACCEPTED row,
    checked; None for the autonomy line, the other feedback states (HELD among them, a request
    waiting for room under [agents] outcomes, spec 101), and the plan rows"""
    try:
        row = json.loads(line)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: intake_state.py printed {line[:200]!r}, not JSON: {exc}") from None
    if not isinstance(row, dict) or row.get("kind") not in FEEDBACK_KINDS or row.get("state") not in FEEDBACK_STATES:
        return None
    number, author, association, handed = (row.get(k) for k in ("number", "author", "association", "handed"))
    well_formed = isinstance(number, int) and not isinstance(number, bool) and number > 0
    well_formed &= (row["kind"] == "opportunity") == (row["state"] == "ACCEPTED")
    well_formed &= author is None or (isinstance(author, str) and bool(author))
    well_formed &= association is None or (isinstance(association, str) and association.isupper())
    well_formed &= handed is None or (isinstance(handed, str) and zoned_time(handed) is not None)
    if not well_formed or not {"author", "association", "handed"} <= set(row):
        raise Refused(f"error: intake_state.py printed a malformed feedback row: {line[:200]!r}")
    return row


def zoned_time(text: str) -> dt.datetime | None:
    """A timestamp with its time zone, as GitHub prints createdAt; None for anything else"""
    try:
        found = parse_time(text)
    except ValueError:
        return None
    return found if found.tzinfo is not None else None


def opener_trusted(row: dict[str, Any], bot_login: str | None) -> bool:
    """D-16's trust in a feedback row's opener: an OWNER, MEMBER, or COLLABORATOR, or the
    --bot-login (logins compare in any case)"""
    if trusted_row(row["association"], row["author"]):
        return True
    return bot_login is not None and row["author"] is not None and row["author"].lower() == bot_login.lower()


def feedback_rows(
    text: str, repo: str, now: dt.datetime, bot_login: str | None = None, trusted_only: bool = False
) -> Feedback:
    """SPEC_DUE and FEEDBACK_DUE from intake_state.py --json's lines (spec 074). SPEC_DUE names
    every ACCEPTED opportunity, oldest (lowest number) first, for triage's spec gate.
    FEEDBACK_DUE names every NEW_FEEDBACK issue triage handed over at least FEEDBACK_AFTER
    before now, oldest hand-off first, for one intake pass; one handed over later, one triage
    never handed over (handed null), and a discussion are in no row. Under [autonomy] intake =
    "observe" (the autonomy line) FEEDBACK_DUE is report-only. With trusted_only, a request or
    opportunity whose opener isn't trusted (opener_trusted) is in neither row and in untrusted
    (D-16). Numbers only, never an issue's or a discussion's text (D-16)"""
    report_only = intake_level(text) == "observe"
    accepted: list[int] = []
    due: list[tuple[dt.datetime, int]] = []
    untrusted: set[int] = set()
    for line in text.splitlines():
        row = feedback_line(line)
        if row is None or row["kind"] == "discussion":
            continue  # triage never hands a discussion over: in no row
        if trusted_only and not opener_trusted(row, bot_login):
            untrusted.add(row["number"])
            continue
        if row["state"] == "ACCEPTED":
            accepted.append(row["number"])
        elif row["handed"] is not None and now - parse_time(row["handed"]) >= FEEDBACK_AFTER:
            due.append((parse_time(row["handed"]), row["number"]))
    rows = []
    if accepted:
        listed = " ".join(f"#{n}" for n in sorted(accepted))
        rows.append(Row("SPEC_DUE", repo, f"ACCEPTED {listed}", skill_fix("github-issue-triage", repo)))
    if due:
        listed = " ".join(f"#{n}" for _, n in sorted(due))
        fix = skill_fix("product-intake", repo)
        rows.append(Row("FEEDBACK_DUE", repo, f"NEW_FEEDBACK {listed}", fix, report_only=report_only))
    return Feedback(rows, frozenset(untrusted))


# triage_state.py's states of an issue that isn't open (SUSPECT_CLOSE, VERIFY_CLOSED,
# DECLINE_RECHECK), or that no unattended pass reads the links of (UNTRUSTED, D-16): no chain
# starts from one
NOT_CHAIN_STARTS = frozenset({"SUSPECT_CLOSE", "VERIFY_CLOSED", "DECLINE_RECHECK", "UNTRUSTED"})
CHAIN_REF = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)#[1-9]\d*$")
NAMED_REF = re.compile(r"(?<![\w.-])[\w.-]+/[\w.-]+#[1-9]\d*\b")  # the item a chains.py error names


def chain_starts(repo: str, triage: str) -> list[str]:
    """The repo's open issues, as owner/repo#N, from triage_state.py's --json lines; none it
    reads as UNTRUSTED, whose holds an outsider wrote, and no closed one (a
    closed VETOED issue's line says "closed": true)"""
    numbers = set()
    for line in triage.splitlines():
        row = json.loads(line)
        if row["state"] not in NOT_CHAIN_STARTS and row.get("closed") is not True:
            numbers.add(int(row["number"]))
    return [f"{repo}#{n}" for n in sorted(numbers)]


def chain_no_gate_rows(shown: object) -> list[WatchRow]:
    """CHAIN_NO_GATE, one row per item `chains.py show --json` marks NO_GATE that is linked to
    another item: one that waits on nothing and that nothing waits on is in no chain. The
    reference is GitHub's own spelling of the item (chains.py reads it from the forge), checked
    here, so the fix names a repo and a number, never an issue's text (D-16)"""
    if not isinstance(shown, dict) or not isinstance(shown.get("rows"), list):
        raise Refused('error: chains.py show --json printed no {"rows": [...]} object')
    rows = []
    for item in shown["rows"]:
        if not isinstance(item, dict) or item.get("gate") != "NO_GATE":
            continue
        if not (item.get("waits_on") or item.get("waited_on_by")):
            continue
        ref = str(item.get("ref"))
        found = CHAIN_REF.match(ref)
        if found is None:
            raise Refused(f"error: chains.py show --json printed a malformed reference {ref!r}")
        where = found.group("repo")
        detail = f"ready in {where}, whose {POLICY} has no [agents] table: no gate takes it up, so its chain stalls"
        fix = f"set up a gate on {where} ({skill_fix('shipmill-setup', where)}), or do {ref} by hand"
        rows.append(Row("CHAIN_NO_GATE", ref, detail, fix))
    return rows


def chain_cycle_rows(repo: str, shown: object) -> list[WatchRow]:
    """CHAIN_CYCLE (spec 041), one row per distinct loop `chains.py show --json` gives a row
    in "cycle" with an item outside the repo: triage_state.py reads only the repo's own
    issues, so it never sees that cycle. A loop wholly in the repo gets none, since its
    triage reads CYCLE and a session asks. Each reference is checked as owner/repo#N, so the
    row names repos and numbers, never an issue's text (D-16)"""
    if not isinstance(shown, dict) or not isinstance(shown.get("rows"), list):
        raise Refused('error: chains.py show --json printed no {"rows": [...]} object')
    found: dict[tuple[str, ...], list[str]] = {}
    for item in shown["rows"]:
        loop = item.get("cycle") if isinstance(item, dict) else None
        if loop is None:
            continue
        if not isinstance(loop, list) or len(loop) < 2:
            raise Refused(f"error: chains.py show --json printed a malformed cycle {loop!r}")
        for ref in loop:
            if not isinstance(ref, str) or CHAIN_REF.match(ref) is None:
                raise Refused(f"error: chains.py show --json printed a malformed reference {ref!r}")
        found.setdefault(tuple(ref.lower() for ref in loop), loop)
    rows = []
    for loop in found.values():
        if all(ref.partition("#")[0].lower() == repo.lower() for ref in loop):
            continue
        fix = f"answer which link is wrong and remove it: uv run --no-project python {CHAINS} show {loop[0]}"
        rows.append(Row("CHAIN_CYCLE", loop[0], " -> ".join(loop), fix))
    return rows


# spec 086: chains.py show's waiting_for values, and the two that mark an item no head (its
# chain waits on another item first); a head idle this many days or more is a stalled chain
WAITING_FOR = frozenset(
    {
        "decision",
        "cycle",
        "items",
        "upstream",
        "postponed",
        "maintainer",
        "person",
        "pull request",
        "no gate",
        "agent",
        "untrusted",
        "unreadable",
    }
)
NOT_HEAD = frozenset({"items", "cycle"})
STALL_DAYS = 7


def whole(item: dict[str, Any], key: str, ref: str, nullable: bool = False) -> int | None:
    """A whole number of 0 or more a show row gives under key, or None where it may be null"""
    value = item.get(key)
    if value is None and nullable:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise Refused(f"error: chains.py show --json printed a malformed {key} {value!r} for {ref}")
    return value


def chain_stalled_rows(shown: object) -> list[WatchRow]:
    """CHAIN_STALLED (spec 086), one report-only row per head `chains.py show --json` gives
    idle STALL_DAYS or more: an open issue (its idle_days not null) holding one or more,
    whose waiting_for is neither items nor cycle. The row is built from the checked
    reference, the numbers, and a waiting_for of chains.py's fixed words alone (D-16)"""
    if not isinstance(shown, dict) or not isinstance(shown.get("rows"), list):
        raise Refused('error: chains.py show --json printed no {"rows": [...]} object')
    rows = []
    for item in shown["rows"]:
        if not isinstance(item, dict):
            raise Refused("error: chains.py show --json printed a row that is no object")
        ref = str(item.get("ref"))
        if CHAIN_REF.match(ref) is None:
            raise Refused(f"error: chains.py show --json printed a malformed reference {ref!r}")
        held = whole(item, "held", ref)
        idle = whole(item, "idle_days", ref, nullable=True)
        waits = item.get("waiting_for")
        if waits is not None and waits not in WAITING_FOR:
            raise Refused(f"error: chains.py show --json printed a malformed waiting_for {waits!r} for {ref}")
        if idle is None or held is None or held < 1 or waits is None or waits in NOT_HEAD or idle < STALL_DAYS:
            continue
        detail = f"holds {held} open issue(s), no event for {idle} day(s), waits for {waits}"
        fix = f"see its chain: uv run --no-project python {CHAINS} show {ref}"
        rows.append(Row("CHAIN_STALLED", ref, detail, fix))
    return rows


def chain_unreadable_row(repo: str, starts: list[str], error: str) -> WatchRow:
    """CHAIN_UNREADABLE: the chain walk failed (a gh error, an issue past a page of labels or
    relations, a config it can't parse), so the chains weren't checked; the rest of the
    watch stands. The subject is the item the error's first line names, checked as
    owner/repo#N, else the repo; the fix reruns the walk on it (else on the starts, the
    repo's own open issues) to see the error, from those checked values alone"""
    lines = [line.strip() for line in error.splitlines() if line.strip()]
    first = next((line for line in lines if line.startswith("error:")), lines[0] if lines else "no error output")
    named = NAMED_REF.search(first)
    subject = named.group(0) if named is not None else repo
    again = subject if named is not None else " ".join(starts)
    fix = f"see why: uv run --no-project python {CHAINS} show --trusted-only {again}"
    return Row("CHAIN_UNREADABLE", subject, first, fix)


def chain_rows(
    repo: str,
    triage: str,
    bot_login: str | None = None,
    execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture,
    stalled: bool = False,
) -> list[WatchRow]:
    """The CHAIN_NO_GATE and CHAIN_CYCLE rows of the chains the repo's open issues belong to,
    and with stalled (the full report only, spec 086) the CHAIN_STALLED rows: one chains.py
    show over all of them, which reads each item once and each repo's config once, and never
    reads or follows an untrusted author's issue (--trusted-only, D-16). A walk that fails is
    one CHAIN_UNREADABLE row instead, never the watch's exit 2"""
    starts = chain_starts(repo, triage)
    if not starts:
        return []
    cmd = [sys.executable, str(CHAINS), "show", "--json", "--trusted-only"]
    cmd += ["--bot-login", bot_login] if bot_login is not None else []
    proc = execute([*cmd, *starts])
    if proc.returncode not in (0, 1):
        return [chain_unreadable_row(repo, starts, proc.stderr or f"error: chains.py show exited {proc.returncode}")]
    try:
        shown = json.loads(proc.stdout)
        found = chain_no_gate_rows(shown) + chain_cycle_rows(repo, shown)
        return found + (chain_stalled_rows(shown) if stalled else [])
    except json.JSONDecodeError as exc:
        return [chain_unreadable_row(repo, starts, f"error: chains.py show --json printed no JSON: {exc}")]
    except Refused as refused:
        return [chain_unreadable_row(repo, starts, str(refused))]


# -- upstream reports (spec 038) ------------------------------------------------------------

# upstream_state.py's states: the ones that make it exit 1, the coordinator's to act on, in
# its order, and the rest
UPSTREAM_ACTION = ("ROUTE_DUE", "ANSWERED", "CLOSE_DUE", "VERIFY_DUE", "CHECK_FAILED")
UPSTREAM_STATES = frozenset({*UPSTREAM_ACTION, "ASKED", "ROUTED", "UNTRUSTED"})


def upstream_unreadable_row(repo: str, repo_dir: Path, error: str) -> WatchRow:
    """UPSTREAM_UNREADABLE: upstream_state.py failed (a gh error, a `shipmill gh --product`
    refusal, a config it refuses), so the reports weren't read; the rest of the watch stands,
    as for CHAIN_UNREADABLE. The detail is the error's first line; the fix reruns the script in
    the checkout to see it, from the repo and the path alone"""
    lines = [line.strip() for line in error.splitlines() if line.strip()]
    first = next((line for line in lines if line.startswith("error:")), lines[0] if lines else "no error output")
    fix = f"see why: uv run --directory {repo_dir} --no-project python {UPSTREAM_STATE} {repo}"
    return Row("UPSTREAM_UNREADABLE", repo, first, fix)


def upstream_report_rows(repo: str, proc: subprocess.CompletedProcess[str]) -> list[WatchRow]:
    """UPSTREAM_DUE (the reports the coordinator routes, takes the answer of, closes, or
    runs or follows up the ## Check of, spec 042),
    UPSTREAM_ASKED (a question the maintainer owes), and UPSTREAM_UNTRUSTED (reports by an
    author the coordinator doesn't trust, D-16), from `state upstream`'s result and exit code.
    Each names its reports as owner/repo#N, checked, never a report's text or note.
    A run that gave no result, a row it can't read, or an exit code its rows don't explain, is refused"""
    try:
        answer = json.loads(proc.stdout)
    except json.JSONDecodeError:
        answer = None
    found = answer.get("rows") if isinstance(answer, dict) and answer.get("ok") is True else None
    code = proc.returncode
    if code not in (0, 1) or not isinstance(found, list):
        why = script_commands.child_failure(proc) or f"state upstream printed no result (exit {code})"
        raise Refused(why if why.startswith("error:") else f"error: {why}")
    listed: dict[str, list[str]] = {}
    for row in found:
        if not isinstance(row, dict) or row.get("state") not in UPSTREAM_STATES:
            raise Refused(f"error: state upstream printed a row without a known state: {str(row)[:200]!r}")
        ref = row.get("ref")
        if not isinstance(ref, str) or CHAIN_REF.match(ref) is None:
            raise Refused(f"error: state upstream printed a malformed reference {ref!r}")
        listed.setdefault(row["state"], []).append(ref)
    due = "; ".join(f"{s} {' '.join(listed[s])}" for s in UPSTREAM_ACTION if s in listed)
    if (code == 1) != bool(due):
        raise Refused(f"error: state upstream exited {code}, which its rows don't explain")
    rows = []
    if due:
        rows.append(Row("UPSTREAM_DUE", repo, due, skill_fix("github-issue-triage", repo)))
    if "ASKED" in listed:
        named = " ".join(listed["ASKED"])
        rows.append(Row("UPSTREAM_ASKED", repo, named, f"answer the needs-decision question on {named}"))
    if "UNTRUSTED" in listed:
        review = f"review them in an interactive session: {skill_fix('github-issue-triage', repo)}"
        rows.append(Row("UPSTREAM_UNTRUSTED", repo, " ".join(listed["UNTRUSTED"]), review))
    return rows


def upstream_rows(repo: str, repo_dir: Path, bot_login: str | None = None, execute: Spawn = spawn) -> list[WatchRow]:
    """The upstream report rows of a home repo, a checkout whose config has [product] repos:
    one upstream_state.py run in the checkout, where it reads the config and the product's
    token. A run that fails is one UPSTREAM_UNREADABLE row instead, never the watch's exit 2;
    one that failed on the pinned shipmill's "no version" error, retried already, is the
    PYPI_WAIT row (#597)"""
    cmd = [sys.executable, str(UPSTREAM_STATE), repo, "--json"]
    cmd += ["--bot-login", bot_login] if bot_login is not None else []
    proc = execute(cmd, repo_dir, None)
    if proc.returncode == 2 and no_version(script_commands.child_failure(proc)) == plugin_version():
        return [pypi_wait_row(plugin_version(), "upstream reports")]
    try:
        return upstream_report_rows(repo, proc)
    except Refused as refused:
        return [upstream_unreadable_row(repo, repo_dir, str(refused))]


def coordinator_rows(
    text: str | None,
    policy: Path | None,
    repo: str,
    repo_dir: Path,
    bot_login: str | None = None,
    execute: Spawn = spawn,
) -> list[WatchRow]:
    """The upstream report rows when the config (its text, None without one) has [product]
    repos, the home repo's coordinator (spec 038); none, and no upstream_state.py run, without"""
    if text is None or policy is None or product_repos(text, policy) is None:
        return []
    return upstream_rows(repo, repo_dir, bot_login, execute)


# -- agents --------------------------------------------------------------------------------


def triage_mode_row(text: str, policy: Path, declined: int | None = None, held: bool = False) -> WatchRow:
    """The agent stages' effective levels under the hold (held), each with its source as
    `shipmill autonomy` reads it (spec 040), then the config's other [agents] keys as the
    config sets them, less the prompt, whose words are not the levels, and the deprecated prs,
    which decides nothing; declined is the direction issue whose close declined the direction
    (spec 034), said last"""
    table = agents_table(text, policy)
    if table is None:
        return Row("TRIAGE_MODE", "[agents]", "no [agents]: no gate session runs for this repo")
    # agents_table parsed the text already, so tomllib.loads can't fail here
    levels = agent_levels_toml(tomllib.loads(text), policy)
    said = [", ".join(level.text(held) for level in levels)]
    said += [f"{k} = {table[k]}" for k in sorted(table) if k not in ("prompt", "prs")]
    said += [] if declined is None else [f"no direction: declined in #{declined}"]
    return Row("TRIAGE_MODE", "[agents]", "; ".join(said))


# -- product (spec 038) ----------------------------------------------------------------------


def live_rows(repo: str, repo_dir: Path, now: dt.datetime) -> list[WatchRow]:
    """The sessions working the repo on this host, or HOST_UNKNOWN without claude on PATH"""
    claude = on_path("claude")
    if claude is None:
        return [Row("HOST_UNKNOWN", "claude", "not on PATH: the agent sessions weren't read")]
    return session_rows(run([claude, "agents", "--json"]), repo, repo_dir, now)


def agent_rows(repo: str, repo_dir: Path, now: dt.datetime, home: Path | None = None) -> list[WatchRow]:
    """The sessions and, on a Mac, the gate's launchd job and the host's gate jobs whose
    checkout is gone; what this host can see, its jobs under home (default: the home folder)"""
    return [*live_rows(repo, repo_dir, now), *launchd_rows(repo, now, home), *gate_checkout_rows(home)]


def launchd_rows(repo: str, now: dt.datetime, home: Path | None = None) -> list[WatchRow]:
    """On a Mac, the gate's launchd job and whether its sessions die; nothing elsewhere. home:
    gate_plist's"""
    if sys.platform != "darwin":
        return []
    label = gate_label(repo)
    plist = gate_plist(repo, home)
    if plist is None:
        return [loop_row(label, None, None, None, now)]
    printed = launchctl_print(label)
    log, log_path = host_reads.gate_log(plist)
    return [loop_row(label, plist, printed, log, now), *dead_rows(label, log, log_path)]


RETRY_HOURS = 24  # shipmill's [agents] retry_hours default


def retry_hours(repo_dir: Path, given: Path | None = None) -> int:
    """The config's [agents] retry_hours, as shipmill reads it, its default without one;
    given: --config (policy_file)"""
    policy = policy_file(repo_dir, given)
    table = None if policy is None else agents_table((repo_dir / policy).read_text(encoding="utf-8"), policy)
    value = None if table is None else table.get("retry_hours")
    if value is None:
        return RETRY_HOURS
    if not value.isdigit() or int(value) < 1:
        raise Refused(f"error: {POLICY}: [agents] retry_hours must be a positive integer, got {value}")
    return int(value)


PARKED_DAYS = 7  # shipmill's [agents] parked_days default (spec 092, D-117)
IDLE_DAYS = 3  # shipmill's [agents] idle_days default (spec 092)
MAX_PARKED_DAYS = 90  # the ceiling of both


def agents_days(table: dict[str, str] | None, key: str, default: int) -> int:
    """The config's [agents] idle_days or parked_days, as shipmill reads it (spec 092): its
    default with an [agents] table without the key (D-117), 0 without the table, which runs no
    gate; a value not a whole number from 0 to 90 is refused naming the key"""
    if table is None:
        return 0
    value = table.get(key)
    if value is None:
        return default
    if not re.fullmatch(r"[0-9]+", value) or int(value) > MAX_PARKED_DAYS:
        raise Refused(f"error: {POLICY}: [agents] {key} must be an integer from 0 to {MAX_PARKED_DAYS}, got {value}")
    return int(value)


def self_found_since(table: dict[str, str] | None) -> dt.date | None:
    """Spec 165: the config's [agents] self_found_held_since (agents_table's), which the gate
    passes its triage read as --self-found-since: None without the key, or without app_id, where
    the config refuses the key and only the hold stops (S-165-1); a value that is no date fails"""
    if table is None or SELF_FOUND_KEY not in table or "app_id" not in table:
        return None
    try:
        return dt.date.fromisoformat(table[SELF_FOUND_KEY])
    except ValueError:
        raise Refused(
            f"error: {POLICY}: [agents] {SELF_FOUND_KEY} must be a date, got {table[SELF_FOUND_KEY]}"
        ) from None


SELF_FOUND_KEY = "self_found_held_since"


def parked_days(table: dict[str, str] | None) -> int:
    """The config's [agents] parked_days (agents_days)"""
    return agents_days(table, "parked_days", PARKED_DAYS)


def idle_days(repo_dir: Path, given: Path | None = None) -> int:
    """The config's [agents] idle_days in the checkout (agents_days): GATE_IDLE's end (S-092-14);
    given: --config (policy_file)"""
    policy = policy_file(repo_dir, given)
    table = None if policy is None else agents_table((repo_dir / policy).read_text(encoding="utf-8"), policy)
    return agents_days(table, "idle_days", IDLE_DAYS)


def gate_idle_rows(repo: str, repo_dir: Path, now: dt.datetime, home: Path | None = None) -> list[WatchRow]:
    """The GATE_IDLE rows of the gate's folder (gate_folder: launchd's working directory, else
    where shipmill-setup puts it, else tmp/shipmill-gate beside the main checkout, else the
    checkout), read from its state directory's handed.json; home: the home folder (default: this
    process's)"""
    plist = gate_plist(repo, home)
    workdir = plist.get("WorkingDirectory") if plist else None
    folder = gate_folder(repo_dir, workdir if isinstance(workdir, str) else None, gate_home(repo, home_folder(home)))
    state = gate_state(folder)
    return [] if state is None else idle_rows(state / HANDED, now, idle_days(repo_dir))


def gate_wait_rows(
    repo: str, repo_dir: Path, now: dt.datetime, given: Path | None = None, home: Path | None = None
) -> list[WatchRow]:
    """GATE_IDLE, with the ended hands whose subjects GitHub shows unchanged (#2085), then spec
    089's GATE_PAUSED for the credential the gate's sessions use, spec 095's for the host,
    GATE_RETRY for its hands in backoff, and GATE_NO_GITHUB for its hands whose session never
    reached GitHub (S-095-9), from the gate's folder as gate_idle_rows finds it; given:
    --config (policy_file); home: the home folder (default: this process's)"""
    plist = gate_plist(repo, home)
    workdir = plist.get("WorkingDirectory") if plist else None
    user = home_folder(home)
    folder = gate_folder(repo_dir, workdir if isinstance(workdir, str) else None, gate_home(repo, user))
    state = gate_state(folder)
    if state is None:
        return []
    args = plist.get("ProgramArguments") if plist else None
    job = [str(a) for a in args] if isinstance(args, list) else []
    pauses = pauses_folder(gate_environ(plist, gh_call.environ()), user)
    key = key_file(job)  # spec 100: the job's key file, which the gate reads instead of any token
    paused = (
        paused_rows(pauses, token_file(job, user), retry_hours(repo_dir, given), now, token_named(job))
        if key is None
        else paused_rows(pauses, key, retry_hours(repo_dir, given), now, key=True)
    )
    hosted = host_paused_rows(pauses.parent.parent / HOST_PAUSES)  # spec 095: the host's, after the credential's
    reads = subject_reads(repo, ended_subjects(state / HANDED))  # #2085: no query without an ended hand
    idle = idle_rows(state / HANDED, now, idle_days(repo_dir, given), reads=reads)
    retry = retry_rows(state / HANDED, state / "gate.json", now)
    return [*idle, *paused, *hosted, *retry, *no_github_rows(state / HANDED, state / "gate.json")]


def gate_checkout_rows(home: Path | None = None) -> list[WatchRow]:
    """This host's gate jobs whose checkout is gone (#1155), read host-wide on every watch from
    home's LaunchAgents (default: the home folder's)"""
    if sys.platform != "darwin":  # no launchd, and no os.getuid on every platform
        return []
    return checkout_missing_rows(home_folder(home) / LAUNCH_AGENTS, sys.platform, os.getuid(), launchctl_print)


def claude_json(claude: str, *args: str) -> object:
    out = run([claude, *args, "--json"])
    try:
        return json.loads(out)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: claude {' '.join(args)} --json printed no JSON: {exc}") from None


def shipmill_rows(repo: str, repo_dir: Path, *, host_wide: bool, home: Path | None = None) -> list[WatchRow]:
    """The host's shipmill plugin against shipmill's latest release, the marketplace's (S-031-2).
    host_wide counts every keyed install on the host in PLUGIN_SHADOWING, as shipmill factory
    reports it; a repo's report (doctor, setup_state.py, status, the watch) counts only those
    keyed on the repo's folders (repo_folders, #764). home: the home folder (default: this
    process's)"""
    latest = latest_release()
    plist = gate_plist(repo, home)
    workdir = plist.get("WorkingDirectory") if plist else None
    outside = gate_home(repo, home_folder(home))
    folders, gates = plugin_folders(repo_dir, Path(workdir) if isinstance(workdir, str) else None, outside)
    session = project_folder(gate_folder(repo_dir, workdir if isinstance(workdir, str) else None, outside))
    claude = on_path("claude")
    if claude is None:
        return plugin_rows(None, None, latest, folders, gates)
    plugins = claude_json(claude, "plugin", "list")
    market = claude_json(claude, "plugin", "marketplace", "list")
    counted = None if host_wide else repo_folders(folders, gates)
    return plugin_rows(plugins, market, latest, folders, gates, session, path_cli, counted)


# -- workflows -----------------------------------------------------------------------------


# spec 044: the host's rows `shipmill factory` reads, a section at a time, so one check's
# failure leaves the others: the live sessions, and the shipmill installs and skill copies
HOST_SECTIONS = ("sessions", "shipmill")


def host_rows(
    section: str, repo: str, repo_dir: Path, now: dt.datetime, *, host_wide: bool, home: Path | None = None
) -> list[WatchRow]:
    """host_wide: shipmill factory's read of the shipmill section, whose PLUGIN_SHADOWING counts
    every keyed install on the host; shipmill status reads the repo's (#764). home: the home
    folder (default: this process's)"""
    if section == "sessions":  # #1155: with the host's gate jobs whose checkout is gone, as factory reads them
        return [*live_rows(repo, repo_dir, now), *gate_checkout_rows(home)]
    return [
        *shipmill_rows(repo, repo_dir, host_wide=host_wide, home=home),
        *shadow_rows(home_folder(home), skill_names()),
    ]


# -- a red default branch (spec 079) ---------------------------------------------------------

# shipmill.scripts.base_red (moved by S-148-9), run in a child that imports the package
BASE_RED_COMMAND = package_command("shipmill.scripts.base_red")


def base_red_rows(
    repo: str, repo_dir: Path, branch: str, bot_login: str | None, level: str, execute: Spawn = spawn
) -> list[WatchRow]:
    """The BASE_RED row of base_red.py's reading of the default branch (spec 079), run once in
    the checkout with the --bot-login; a run that fails stops the watch (exit 2), like any
    other read, and it writes nothing"""
    bot = [] if bot_login is None else ["--bot-login", bot_login]
    cmd = [*BASE_RED_COMMAND, repo, "--branch", branch, "--limit", str(BASE_LIMIT), *bot, "--json"]
    proc = execute(cmd, repo_dir, None)
    if proc.returncode != 0:
        raise Refused(f"error: base_red.py failed with exit {proc.returncode}: {proc.stderr.strip()}")
    row = base_row(base_reading(proc.stdout, branch), level, repo)
    return [] if row is None else [row]


# -- the gate's tiers (spec 046) -------------------------------------------------------------

# shipmill gate walks the tiers in order and stops at the first item no session has taken. A
# --tier read prints only its tier's rows, and NEEDS_DECISION in tiers 3 and 4, which the
SWEPT = (
    "BOT_STALLED",
    "UPGRADE_PENDING",
    "UPSTREAM_DUE",
    "DIRECTION_PENDING",
    "PLANS",
    "SPEC_DUE",
    "FEEDBACK_DUE",
)
# #2494: the one read each swept state comes from, which --sweep (swept_rows, SWEEP_READERS) runs
# and nothing else: no triage, pull request, tag or PyPI, milestone, incident, or hold read (D-58).
# A state added to SWEPT needs its read here (tests/test_sweep_reads.py)
SWEPT_READS: dict[str, str] = {
    "BOT_STALLED": "release",  # the release workflow's runs, and shipmill plan's due release
    "UPGRADE_PENDING": "upgrades",  # the open shipmill-upgrade issues
    "UPSTREAM_DUE": "upstream",  # upstream_state.py, only with [product] repos
    "DIRECTION_PENDING": "direction",  # the direction's state, only with [agents]
    "PLANS": "intake",  # intake_state.py, without the goal triggers (D-165)
    "SPEC_DUE": "intake",
    "FEEDBACK_DUE": "intake",
}
# S-127-3: triage_state.py's states tier 4's ISSUES row hands, from STATES (VETOED has its own
# row); tier 6's ISSUES row hands every other one it lists
DECIDED_STATES = frozenset(r.name for r in item_rules.STATES if r.tier == 4 and r.row == ISSUE_ROW)
COMMENTS_LAST = 100  # comments a batched read takes of each item; one with more is read whole


def read_known(path: Path) -> Known:
    """--known's file, refused unless it holds exactly what Known names, base_read or not"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # json.JSONDecodeError is a ValueError
        raise Refused(f"error: --known {path}: {exc}") from None
    return known_of(data, f"--known {path}")


def known_runs(known: Known | None, workflow: str, repo: str) -> list[Run]:
    """The workflow's ten newest runs, newest first, from the change check's runs; read with
    gh run list without them, or when none of the newest runs the gate read is the workflow's"""
    found = [] if known is None else [r for name, r in known.runs if name == workflow]
    return sorted(found, key=lambda r: r.created, reverse=True)[:10] if found else fetch_runs(repo, workflow)


def split_issues(rows: list[WatchRow], decided: bool) -> list[WatchRow]:
    """The ISSUES row as one row per triage state, `STATE #N ...`, tier 4's states with
    decided and every other without; any other row as it is"""
    split: list[WatchRow] = []
    for row in rows:
        if row.state != "ISSUES":
            split.append(row)
            continue
        for part in row.detail.split("; "):
            if (part.split(" ", 1)[0] in DECIDED_STATES) == decided:
                split.append(Row("ISSUES", row.subject, part, row.fix))
    return split


def batched_comments(
    repo: str, numbers: Sequence[int], bot_login: str | None, read: Callable[[list[str]], str] = run
) -> dict[int, Comments]:
    """Each issue's or pull request's conversation comments, oldest first, in one GraphQL
    query per COMMENTS_CHUNK items (spec 046): the last COMMENTS_LAST of each, and one with
    more read whole with pr_comments. No query without a number"""
    wanted = sorted(set(numbers))
    found: dict[int, Comments] = {}
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        found.update(comments_chunk(repo, wanted[start : start + COMMENTS_CHUNK], bot_login, read))
    return found


def comments_chunk(
    repo: str, wanted: list[int], bot_login: str | None, read: Callable[[list[str]], str]
) -> dict[int, Comments]:
    """batched_comments' one query, for at most COMMENTS_CHUNK items"""
    owner, _, name = repo.partition("/")
    nodes = "nodes { author { __typename login } authorAssociation body createdAt databaseId lastEditedAt }"
    fields = f"comments(last: {COMMENTS_LAST}) {{ pageInfo {{ hasPreviousPage }} {nodes} }}"
    parts = " ".join(
        f"n{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ {fields} }} ... on PullRequest {{ {fields} }} }}"
        for n in wanted
    )
    query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
    data = json.loads(
        read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
    )
    found: dict[int, Comments] = {}
    for n in wanted:
        item = data["data"]["repository"][f"n{n}"]
        if item is None:
            raise Refused(f"error: {repo}#{n} is neither an issue nor a pull request")
        comments = item["comments"]
        if comments["pageInfo"]["hasPreviousPage"]:
            found[n] = pr_comments(repo, n, bot_login, read)
            continue
        read_nodes = [{**c, "body": c["body"] or ""} for c in comments["nodes"]]
        found[n] = item_rules.comment_tuples({"comments": {"nodes": read_nodes}}, bot_login)
    return found


def open_prs(repo: str, bot_login: str | None, trusted_only: bool) -> list[dict[str, Any]]:
    return listed_prs(repo, bot_login, trusted_only)


def listed_prs(
    repo: str, bot_login: str | None, trusted_only: bool, read: Callable[[list[str]], str] = run
) -> list[dict[str, Any]]:
    """The open pull requests as gh pr list prints PR_FIELDS, each with what it depends on as
    --known holds it (S-160-23): its reading's depends= and its waits-on pairs, with trusted_only
    a trusted author's pair alone, read by triage's pull_depends from one GraphQL query per
    COMMENTS_CHUNK of them, as owner/repo#N; no query without one"""
    prs: list[dict[str, Any]] = json.loads(read(["gh", "pr", "list", "-R", repo, "--json", PR_FIELDS, "-L", "100"]))
    owner, _, name = repo.partition("/")
    wanted = sorted({int(pr["number"]) for pr in prs})
    depends: dict[int, list[str]] = {}
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        chunk = wanted[start : start + COMMENTS_CHUNK]
        parts = " ".join(f"n{n}: pullRequest(number: {n}) {{ {TRIAGE.PULL_DEPENDS} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = json.loads(
            read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
        )
        for n in chunk:
            node = data["data"]["repository"][f"n{n}"]
            if node is None:
                raise Refused(f"error: {repo}#{n} is no pull request GitHub's GraphQL reads")
            TRIAGE.complete_thread(node, (owner, name), TRIAGE.gh_thread_read(read))  # #2960: its older comments
            depends[n] = [
                f"{o}/{r}#{k}" for o, r, k in TRIAGE.pull_depends(node, (owner, name), bot_login, trusted_only)
            ]
    return [{**pr, "depends": depends[int(pr["number"])]} for pr in prs]


def plan_trust(
    args: argparse.Namespace,
    repo_dir: Path,
    table: dict[str, str] | None,
    execute: Spawn = spawn,
    given: Path | None = None,
) -> frozenset[int] | None:
    """With --trusted-only, the open plan issues the --bot-login didn't open (spec 028), which
    no issue row holds; None while PyPI doesn't serve the plans' pinned shipmill, when no issue
    may be read at all (D-16), as the full report reads none then. It reads the plan rows
    alone, without the goal triggers (NO_GOALS), so tiers 4 and 6 never build the goal
    report: the sweep does, for tier 7 (#2021). given: --config, passed on to intake_state.py"""
    if not args.trusted_only or not (repo_dir / DIRECTION).is_file():
        return frozenset()
    try:
        wip = plan_wip(table, POLICY)
        lines = intake_run(
            args.repo,
            repo_dir,
            True,
            args.tool,
            args.bot_login,
            wip,
            roles=args.role,
            goals=NO_GOALS,
            execute=execute,
            config=given,
        )
    except PypiWait:
        return None
    return plans_rows(lines, args.repo, args.bot_login, True).untrusted


def tier_settings(repo_dir: Path, given: Path | None) -> Settings | None:
    """The config tiers 1 to 3 read, whole and once, through policy.load (S-169-29), None without
    one: given, --config, in the checkout's place (policy_file). A key no parser declares, a bad value
    or an unmet `requires` is refused, exit 2, naming the key and the fix"""
    policy = policy_file(repo_dir, given)
    if policy is None:
        return None
    where = str(POLICY) if given is None else f"--config {given}"
    try:
        return load_settings((repo_dir / policy).read_text(encoding="utf-8"), where)
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"error: {where}: {exc}") from None
    except Invalid as exc:
        raise Refused(f"error: {exc}" + (f"; fix: {exc.fix}" if exc.fix else "")) from None


def production_rows(
    args: argparse.Namespace, repo_dir: Path, settings: Settings | None, known: Known | None, now: dt.datetime
) -> list[WatchRow]:
    """Tier 1: OPERATE_FAILED and INCIDENT_OPEN, for a config with environments, as the full
    report reads them, from the change check's runs and incidents"""
    if settings is None or not settings.environments:
        return []
    label = args.incident_label or settings.operate.incident_label
    caller = operate_caller(repo_dir)
    rows = operate_rows(known_runs(known, caller[0], args.repo), caller[0], args.repo) if caller else []
    incidents = known.incidents if known is not None else fetch_issues(args.repo, "--label", label)
    return rows + incident_rows(incidents, label, now, args.repo)


def lane_rows(
    args: argparse.Namespace, repo_dir: Path, settings: Settings | None, known: Known | None, now: dt.datetime
) -> list[WatchRow]:
    """Tier 2 but BOT_STALLED (the sweep's): BASE_RED from base_red.py when the change check
    asks for it (spec 079), BOT_FAILED from the change check's runs, the work branches, and
    NOT_PUBLISHED for the newest tag alone, once the landing branch and its tags are fetched"""
    grace = dt.timedelta(minutes=args.grace)
    revert = Autonomy.OBSERVE if settings is None else settings.autonomy.revert
    rows = tier_base_rows(args, repo_dir, revert, known)
    policy = policy_file(repo_dir, args.config)
    if settings is not None and policy is not None:
        bot = called_bot(repo_dir, policy, lambda: settings.mode is Mode.OFF)
        if bot is not None:
            workflow, shipmill = bot
            branches = work_branches(repo_dir) if shipmill else {}
            runs = known_runs(known, workflow, args.repo)
            rows += [r for r in bot_rows(runs, None, now, grace, workflow, args.repo) if r.state == "BOT_FAILED"]
            owners = fetch_unfinished(args.repo, workflow) if branches else []
            rows += work_branch_rows(branches, owners, workflow, args.repo)
    default = default_branch(args.repo, known)
    set_branch = None if settings is None else settings.set_branch
    fetch_landing(repo_dir, default if set_branch is None else set_branch, args.fetched)
    tags = version_tags(repo_dir)
    package = package_name(repo_dir)
    project = pypi_json(package) if tags and package is not None else None
    if project is not None and package is not None:
        newest = tags[0]
        row = publish_row(
            newest,
            package,
            on_pypi(f"{package}/{newest.name[1:]}"),
            now,
            grace,
            first_upload(project, package),
            repo=args.repo,
            runs_on=lambda name: fetch_tag_runs(args.repo, name),
        )
        rows += [row] if row.state == "NOT_PUBLISHED" else []
    return rows


def tier_base_rows(
    args: argparse.Namespace, repo_dir: Path, revert: str, known: Known | None, execute: Spawn = spawn
) -> list[WatchRow]:
    """Tier 2's BASE_RED (spec 079): base_red.py's reading of GitHub's default branch, run only
    when --known asks for it (base_read) or there is no --known, with [autonomy] revert"""
    if known is not None and not known.base_read:
        return []
    return base_red_rows(args.repo, repo_dir, default_branch(args.repo, known), args.bot_login, revert, execute)


def land_level(
    args: argparse.Namespace, settings: Settings | None, known: Known | None, now: dt.datetime
) -> Autonomy | None:
    """The effective [autonomy] land level, None without [agents], under a hold the change
    check found or, without it, read"""
    if settings is None or settings.agents is None:
        return None
    if known is not None:
        held = known.held
    else:
        held = bool(hold_rows(fetch_issues(args.repo, "--label", HOLD_LABEL), now, args.repo))
    return settings.autonomy.effective(Stage(StageKind.LAND), Hold((HOLD_LABEL,) if held else ()))


def named_maintainers(args: argparse.Namespace) -> frozenset[str]:
    """The maintainer's users the --role flags give, whose relayed veto counts (D-103), as
    triage_state.py reads them"""
    return item_rules.maintainers_of(TRIAGE.parse_roles(args.role) if args.role else None)


def landing_rows(
    args: argparse.Namespace, repo_dir: Path, settings: Settings | None, known: Known | None, now: dt.datetime
) -> list[WatchRow]:
    """Tier 3: LAND_DUE (spec 056), PRS_OPEN, and AGENT_DRAFT from the change check's pull
    requests, and the ones waiting on a decision, whose comments, with those labelled decided
    and the --bot-login's drafts (D-67), are one batched read. The land window and its queue's
    label events are read only with a queued pull request open"""
    prs = known.prs if known is not None else open_prs(args.repo, args.bot_login, args.trusted_only)
    wanted = [int(pr["number"]) for pr in prs if asked(pr) or own_draft(pr, args.bot_login)]
    comments = batched_comments(args.repo, wanted, args.bot_login)
    land = land_level(args, settings, known, now)
    label = None if settings is None or settings.land_window is None else settings.land_window.queued_label
    queue, _ = labelled_queue(args.repo, repo_dir, label, default_branch(args.repo, known), prs, now, args.tool)
    pulls = refusing(watch_landing.placed)(
        args.repo,
        prs,
        comments.__getitem__,
        states_of=held_on_states,
        waits_on=TRIAGE.waits_on_decision,
        replied=TRIAGE.replies,
        bot_login=args.bot_login,
        trusted_only=args.trusted_only,
        land=land,
        queue=queue,
        maintainers=named_maintainers(args),
    )
    rows = watch_landing.pull_rows(args.repo, pulls, land, queue)
    rows += watch_landing.shared_rows(args.repo, pulls.vetoed, pulls.waiting, pulls.untrusted)
    classes = settings is not None and settings.agents is not None
    return tier_expedite(args, classes, [r for r in rows if r.state in TIERS[3]])


def upgrade_issues(repo: str, text: str | None) -> list[Issue]:
    """The open shipmill-upgrade issues an upgrade pair opens, and the unread ones (spec 160 D3),
    which triage never reads as its work (spec 014); none without a config"""
    if text is None:
        return []
    found = fetch_issues(repo, "--label", UPGRADE_LABEL)
    return [i for i in found if upgrade_id(i) is not None or unread_upgrade(i)]


def asked_upgrades(upgrades: list[Issue], level: str) -> list[int]:
    """The upgrade issues labelled needs-decision whose question can wait on a reply, as
    upgrade_rows reads them under [autonomy] upgrade level, so tier 4's NEEDS_DECISION is the
    full report's: an unread one is not among them"""
    return [
        i.number
        for i in upgrades
        if item_rules.DECISION_LABEL in i.labels and upgrade_open(i, level) and upgrade_id(i) is not None
    ]


def asked_rows(
    args: argparse.Namespace, repo_dir: Path, text: str | None, known: Known | None, now: dt.datetime
) -> list[WatchRow]:
    """Tier 4: VETOED and triage's DECIDED, from the open items labelled needs-decision or
    decided and the closed pull requests labelled decided, with their comments; the items still
    waiting on a reply are NEEDS_DECISION, an upgrade issue's too"""
    table = None if text is None else agents_table(text, POLICY)
    untrusted = plan_trust(args, repo_dir, table, given=args.config)
    if untrusted is None:
        return []
    home = None if text is None else triage_home(text, POLICY, args.repo)
    checked = triage_config(repo_dir, args.config)
    code, triage = triage_run(args.repo, args.bot_login, args.trusted_only, home, args.role, ASKED, config=checked)
    upgrades = upgrade_issues(args.repo, text)
    level = "observe" if text is None else config(text, POLICY, args.incident_label).upgrade
    waiting = asked_upgrades(upgrades, level)
    prs = [
        pr
        for pr in (known.prs if known is not None else open_prs(args.repo, args.bot_login, args.trusted_only))
        if asked(pr)
    ]
    closed = decided_prs(args.repo, now)
    numbers = [*waiting, *(int(pr["number"]) for pr in prs), *(int(pr["number"]) for pr in closed)]
    comments = batched_comments(args.repo, numbers, args.bot_login)
    pending = [n for n in waiting if TRIAGE.waits_on_decision(comments[n], args.bot_login)]
    owned = Upgrades([], pending, frozenset(i.number for i in upgrades))
    directions = triage_directions(triage) if table is not None else frozenset()
    rows = intake(
        args.repo,
        code,
        triage,
        prs,
        comments.__getitem__,
        args.bot_login,
        args.trusted_only,
        None,
        owned,
        untrusted,
        closed,
        directions,
        maintainers=named_maintainers(args),
    )
    found = [r for r in asked_issues(split_issues(rows, decided=True), triage) if r.state in TIERS[4]]
    # spec 086: each ISSUES row's impact, from one chain walk over the repo's open issues
    return tier_impact(args, found, lambda: open_starts(args.repo))


def asked_issues(rows: list[WatchRow], triage: str) -> list[WatchRow]:
    """Tier 4's rows less a DECIDED read from a relay (an issue labelled decided with the
    needs-decision label off reads one too), which tier 6 alone gives, so no tick hands it from
    both tiers (D-58)"""
    relays = relayed_numbers(triage)
    kept: list[WatchRow] = []
    for row in rows:
        state, *numbers = row.detail.split(" ")
        if row.state != "ISSUES" or state not in DECIDED_STATES:
            kept.append(row)
            continue
        left = [n for n in numbers if n not in relays]
        if left:
            kept.append(Row(row.state, row.subject, " ".join([state, *left]), row.fix))
    return kept


def relayed_numbers(triage: str) -> frozenset[str]:
    """The issues triage_state.py reads DECIDED from an answer relayed from a session (its note
    ends "relayed"), as #N"""
    found = set()
    for line in triage.splitlines():
        row = json.loads(line)
        if row["state"] == "DECIDED" and str(row.get("note", "")).endswith(f", {item_rules.RELAYED}"):
            found.add(f"#{row['number']}")
    return frozenset(found)


def issue_rows(args: argparse.Namespace, repo_dir: Path, text: str | None, known: Known | None) -> list[WatchRow]:
    """Tier 6: triage_state.py's every other action state, one ISSUES row each, and an
    ISSUES row SPEC_UNSPLIT for each approved spec nobody split, read at origin/<branch> once
    the landing branch is fetched (spec 053)"""
    table = None if text is None else agents_table(text, POLICY)
    untrusted = plan_trust(args, repo_dir, table, given=args.config)
    if untrusted is None:
        return []
    home = None if text is None else triage_home(text, POLICY, args.repo)
    # spec 092: a TRIAGED issue with nothing new for [agents] parked_days reads PARKED_DUE
    parked = parked_days(table)
    wip = None if table is None else plan_wip(table, POLICY)  # S-130-9: the gate's wip clause counts from it
    code, triage = triage_run(
        args.repo,
        args.bot_login,
        args.trusted_only,
        home,
        args.role,
        parked=parked,
        patch=args.patch,
        wip=wip,
        self_found=self_found_since(table),  # spec 165: the self-found hold, where the config sets it
        config=triage_config(repo_dir, args.config),
    )
    triage, flying = in_flight(triage, wip)
    owned = Upgrades([], [], frozenset(i.number for i in upgrade_issues(args.repo, text)))
    directions = triage_directions(triage) if table is not None else frozenset()

    def unread(number: int) -> Comments:
        raise AssertionError(f"tier 6 reads no pull request, yet #{number}'s comments were asked for")

    rows = intake(
        args.repo, code, triage, [], unread, args.bot_login, args.trusted_only, None, owned, untrusted, (), directions
    )
    branch = landing_branch(text, POLICY, default_branch(args.repo, known))
    fetch_landing(repo_dir, branch, args.fetched)
    found = [r for r in split_issues(rows, decided=False) if r.state == "ISSUES"] + relayed_rows(rows, triage)
    classes = text is not None and agents_table(text, POLICY) is not None
    found = tier_expedite(args, classes, found) + spec_rows(args.repo, repo_dir, branch, triage)
    # spec 086: each row's impact, from one chain walk over the open issues triage read
    found = tier_impact(args, found, lambda: chain_starts(args.repo, triage))
    # S-130-11: every candidate's start record, a BLOCKED one's in a row of its own that is no action
    found = with_start(found, start_records(triage), untrusted | owned.owned | directions, args.repo)
    if flying is not None:  # S-130-9: the agents' issues in progress under [agents] wip, no action
        found.append(Row(IN_PROGRESS_ISSUES, args.repo, " ".join(f"#{n}" for n in flying)))
    return found


def in_flight(triage: str, wip: int | None) -> tuple[str, tuple[int, ...] | None]:
    """S-130-9: triage_state.py --json --wip's lines less its last, the room under the limit, and
    the issues it counts in progress (its lines with "in_flight": true), in number order; the
    lines as they are and None without wip. A last line that is no room object is refused"""
    if wip is None:
        return triage, None
    *lines, last = triage.splitlines() or [""]
    try:
        room = json.loads(last)
    except json.JSONDecodeError:
        room = None
    if not isinstance(room, dict) or set(room) != {"wip", "in_progress", "room", "ready"} or room["wip"] != wip:
        raise Refused(f"error: triage_state.py --wip {wip} printed {last[:200]!r} last, not the room under it")
    flying = sorted(int(row["number"]) for row in map(json.loads, lines) if row.get("in_flight") is True)
    if len(flying) != room["in_progress"]:
        raise Refused(f"error: triage_state.py counts {room['in_progress']} in progress, yet marks {len(flying)}")
    return "".join(f"{line}\n" for line in lines), tuple(flying)


def start_records(triage: str) -> dict[int, tuple[str, Start]]:
    """triage_state.py --json's start records (S-130-11), each with its issue's state, by number;
    a record of any other shape is refused (exit 2), never guessed"""
    found: dict[int, tuple[str, Start]] = {}
    for line in triage.splitlines():
        row = json.loads(line)
        if "start" in row:
            found[int(row["number"])] = (str(row["state"]), start_of(row["start"], int(row["number"])))
    return found


def start_of(value: object, number: int) -> Start:
    """One start record as triage_state.py --json gives it: unheld NEEDS_PR or UNBLOCKED, and its
    holds, each with exactly kind, on, state, until, vetoed, and pr"""
    shown = f"error: triage_state.py's #{number} has start {str(value)[:200]}"
    if not isinstance(value, dict) or set(value) != {"unheld", "holds"} or not isinstance(value["holds"], list):
        raise Refused(f"{shown}, not {{unheld, holds}}")
    if value["unheld"] not in item_rules.CANDIDATES:
        raise Refused(f"{shown}: unheld must be one of {', '.join(item_rules.CANDIDATES)}")
    holds = []
    for hold in value["holds"]:
        if not isinstance(hold, dict) or set(hold) != {"kind", "on", "state", "until", "vetoed", "pr"}:
            raise Refused(f"{shown}: a hold needs exactly kind, on, state, until, vetoed, and pr")
        try:
            holds.append(hold_of(str(number), hold))
        except ReleaseError:
            raise Refused(f"{shown}: a hold is malformed") from None
    return Start(value["unheld"], tuple(holds))


def with_start(
    rows: list[WatchRow], records: Mapping[int, tuple[str, Start]], skipped: frozenset[int], repo: str
) -> list[WatchRow]:
    """S-130-11: each ISSUES row with the start record of each of its issues that has one, and
    the candidates triage_state.py reads BLOCKED, less those no issue row may list (skipped: an
    untrusted plan, an upgrade or a direction issue), in one HELD_ISSUES row `BLOCKED #N ...`
    with theirs: no action, no agent's, so the walk neither hands nor takes it"""
    marked = []
    for row in rows:
        numbers = issue_numbers(row) if row.state == "ISSUES" else None
        found = tuple((n, records[n][1]) for n in dict.fromkeys(numbers or ()) if n in records)
        marked.append(replace(row, start=found) if found else row)
    held = sorted(n for n, (state, _) in records.items() if state == "BLOCKED" and n not in skipped)
    if held:
        detail = "BLOCKED " + " ".join(f"#{n}" for n in held)
        marked.append(Row(HELD_ISSUES, repo, detail, start=tuple((n, records[n][1]) for n in held)))
    return marked


def relayed_rows(rows: list[WatchRow], triage: str) -> list[WatchRow]:
    """Tier 6's DECIDED: the issues triage_state.py reads DECIDED from an answer relayed from a
    session (its note ends "relayed"), whose label is off, so tier 4 never reads them, as an
    ISSUES row `DECIDED #N ...`; an issue the intake left out of ISSUES stays out"""
    relays = relayed_numbers(triage)
    found: list[WatchRow] = []
    for row in rows:
        for part in row.detail.split("; ") if row.state == "ISSUES" else []:
            state, *numbers = part.split(" ")
            kept = [n for n in numbers if state in DECIDED_STATES and n in relays]
            if kept:
                found.append(Row("ISSUES", row.subject, " ".join([state, *kept]), row.fix))
    return found


# -- impact (spec 086) ------------------------------------------------------------------


def held_counts(repo: str, shown: object) -> dict[int, int]:
    """spec 086: the held of each of the repo's own issues `chains.py show --json` gives one of
    1 or more, by number; a held that isn't a whole number of 0 or more is refused"""
    if not isinstance(shown, dict) or not isinstance(shown.get("rows"), list):
        raise Refused('error: chains.py show --json printed no {"rows": [...]} object')
    found: dict[int, int] = {}
    for item in shown["rows"]:
        ref = str(item.get("ref")) if isinstance(item, dict) else repr(item)
        matched = CHAIN_REF.match(ref)
        if matched is None or not isinstance(item, dict):
            raise Refused(f"error: chains.py show --json printed a malformed reference {ref!r}")
        held = item.get("held")
        if not isinstance(held, int) or isinstance(held, bool) or held < 0:
            raise Refused(f"error: chains.py show --json printed a malformed held {held!r} for {ref}")
        if held and matched.group("repo").lower() == repo.lower():
            found[int(ref.rpartition("#")[2])] = held
    return found


@dataclass(frozen=True)
class ChainRead:
    """One chains.py show run over the repo's open issues, as chain_rows runs it: its
    CHAIN_NO_GATE and CHAIN_CYCLE rows, or the one CHAIN_UNREADABLE row of a walk that failed,
    and the held of each of the repo's own issues that holds 1 or more (spec 086), empty when
    the walk failed"""

    rows: list[WatchRow]
    held: dict[int, int]


def chain_read(
    repo: str,
    starts: list[str],
    bot_login: str | None = None,
    execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture,
) -> ChainRead:
    """One chains.py show over the starts, which reads each item once and each repo's config
    once, and never reads or follows an untrusted author's issue (--trusted-only, D-16). A walk
    that fails, or prints a malformed row, is one CHAIN_UNREADABLE row and no held, never the
    watch's exit 2; no start runs no walk"""
    if not starts:
        return ChainRead([], {})
    cmd = [sys.executable, str(CHAINS), "show", "--json", "--trusted-only"]
    cmd += ["--bot-login", bot_login] if bot_login is not None else []
    proc = execute([*cmd, *starts])
    if proc.returncode not in (0, 1):
        error = proc.stderr or f"error: chains.py show exited {proc.returncode}"
        return ChainRead([chain_unreadable_row(repo, starts, error)], {})
    try:
        shown = json.loads(proc.stdout)
        rows = chain_no_gate_rows(shown) + chain_cycle_rows(repo, shown)
        return ChainRead(rows, held_counts(repo, shown))
    except json.JSONDecodeError as exc:
        error = f"error: chains.py show --json printed no JSON: {exc}"
        return ChainRead([chain_unreadable_row(repo, starts, error)], {})
    except Refused as refused:
        return ChainRead([chain_unreadable_row(repo, starts, str(refused))], {})


def issue_numbers(row: WatchRow) -> list[int] | None:
    """An ISSUES row's issues, each `STATE #N ...` part's numbers (the full report joins the
    parts with "; "); None for a part with any other word, as SPEC_UNSPLIT's"""
    found: list[int] = []
    for part in row.detail.split("; "):
        words = part.split(" ")[1:]
        if not words or not all(re.fullmatch(r"#\d+", w) for w in words):
            return None
        found += [int(w[1:]) for w in words]
    return found


def with_impact(rows: list[WatchRow], held: Mapping[int, int]) -> list[WatchRow]:
    """spec 086: each ISSUES row with its impact, (number, held) for each of its issues that
    holds 1 or more, most held first, then the number; () for none, and for a row naming no
    issue. Every other row as it is"""
    marked = []
    for row in rows:
        if row.state != "ISSUES":
            marked.append(row)
            continue
        numbers = dict.fromkeys(issue_numbers(row) or ())
        impact = sorted(((n, held[n]) for n in numbers if held.get(n, 0) >= 1), key=lambda p: (-p[1], p[0]))
        marked.append(replace(row, impact=tuple(impact), weighed=True))
    return marked


def tier_impact(
    args: argparse.Namespace,
    rows: list[WatchRow],
    starts: Callable[[], list[str]],
    execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture,
) -> list[WatchRow]:
    """A tier 4 or 6 read's rows with each ISSUES row's impact (spec 086), from one chains.py
    show over the repo's open issues (starts); a walk that fails adds its CHAIN_UNREADABLE row
    and leaves every impact empty, so the tier keeps its order. With no ISSUES row naming an
    issue nothing more is read, and the ISSUES rows read an empty impact. Starts it can't read
    (tier 4's 1000+ open issues) are a failed walk too, its fix naming the rows' own issues"""
    if not any(r.state == "ISSUES" and issue_numbers(r) for r in rows):
        return with_impact(rows, {})
    try:
        listed = starts()
    except Refused as refused:
        named = sorted({n for r in rows if r.state == "ISSUES" for n in issue_numbers(r) or ()})
        unread = chain_unreadable_row(args.repo, [f"{args.repo}#{n}" for n in named], str(refused))
        return [*with_impact(rows, {}), unread]
    read = chain_read(args.repo, listed, args.bot_login, execute)
    unreadable = [r for r in read.rows if r.state == "CHAIN_UNREADABLE"]
    return [*with_impact(rows, read.held), *unreadable]


def open_starts(repo: str, read: Callable[[list[str]], str] = run) -> list[str]:
    """Tier 4's chain starts (spec 086): the repo's open issues, as owner/repo#N, from one gh
    issue list of their numbers; tier 4's triage read holds only the items asked or decided"""
    found = json.loads(
        read(["gh", "issue", "list", "-R", repo, "--state", "open", "-L", str(ISSUE_LIMIT), "--json", "number"])
    )
    if len(found) >= ISSUE_LIMIT:
        raise Refused(f"error: {repo} has {ISSUE_LIMIT}+ open issues")
    return [f"{repo}#{n}" for n in sorted({int(i["number"]) for i in found})]


# -- trends (spec 078) -----------------------------------------------------------------------

TRENDS = SKILLS / script_commands.TRENDS_SCRIPT  # as the DRIFT row's fix names it for a person to run
TRENDS_COMMAND = script_commands.child(script_commands.SCRIPT, "trends")
TREND_SERIES = ("ci_pass_rate", "flaky_reruns", "review_time", "lead_time")  # trends.py's SERIES
RUN_TRENDS = frozenset({"ci_pass_rate", "flaky_reruns"})  # diagnosed by workflow, the others by pull request
TREND_TIERS = frozenset({"no data", "ok", "log", "report"})
DRIFT_TIER = "report"  # the one tier the watch reports; log is trends.py's own output alone


def trends_configured(text: str, policy: Path) -> bool:
    """Whether the config has a [trends] section (spec 078), the one thing that makes the full
    report run trends.py; its keys are trends.py's to check, which refuses what it can't read"""
    try:
        return "trends" in tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None


def trends_fix(repo: str, repo_dir: Path) -> str:
    """The trends.py command that prints the whole drift report, from the repo and the path alone"""
    return f"uv run --no-project python {TRENDS} {repo} --repo-dir {repo_dir}"


def trend_value(series: str, value: float) -> str:
    """A series' value as trends.py prints it: a percent, a count, or hours (days from 48 h)"""
    if series == "ci_pass_rate":
        return f"{value * 100:.1f}%"
    if series == "flaky_reruns":
        return f"{value:.1f}"
    return f"{value:.1f} h" if value < 48 else f"{value / 24:.1f} d"


def number_field(item: dict[str, Any], key: str, what: str) -> float:
    value = item.get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise Refused(f"error: trends.py printed {what} with {key} {value!r}, not a number")
    return float(value)


def drift_diagnosis(series: str, found: object) -> str:
    """trends.py's diagnosis of a series, checked: workflows by path, count, and newest run URL,
    or pull requests by number and hours; nothing an issue's or a pull request's author wrote"""
    what = f"a {series} diagnosis"
    if not isinstance(found, list):
        raise Refused(f"error: trends.py printed {what} that isn't a list")
    parts = []
    for item in found:
        if not isinstance(item, dict):
            raise Refused(f"error: trends.py printed {what} entry that isn't an object")
        if series in RUN_TRENDS:
            workflow, count, url = item.get("workflow"), item.get("count"), item.get("url")
            if set(item) != {"workflow", "count", "url"} or not isinstance(workflow, str) or not workflow:
                raise Refused(f"error: trends.py printed {what} entry {sorted(item)} without a workflow")
            if not isinstance(count, int) or isinstance(count, bool) or not isinstance(url, str):
                raise Refused(f"error: trends.py printed {what} entry for {workflow} without a count and a URL")
            done = "failed" if series == "ci_pass_rate" else "green on a rerun"
            parts.append(f"{workflow} {count} {done}, newest {url}")
            continue
        number = item.get("number")
        if set(item) != {"number", "hours"} or not isinstance(number, int) or isinstance(number, bool):
            raise Refused(f"error: trends.py printed {what} entry {sorted(item)} without a pull request's number")
        parts.append(f"#{number} {number_field(item, 'hours', what):.1f} h")
    return ("; " if series in RUN_TRENDS else ", ").join(parts)


def drift_row(item: object, days: int, fix: str) -> WatchRow | None:
    """One series of trends.py --json: a DRIFT row at the report tier, none at log, ok, or no data"""
    if not isinstance(item, dict) or item.get("series") not in TREND_SERIES or item.get("tier") not in TREND_TIERS:
        raise Refused(f"error: trends.py printed a series without a known name and tier: {json.dumps(item)[:200]}")
    series = str(item["series"])
    if item["tier"] != DRIFT_TIER:
        return None
    what = f"the {series} series"
    newest, mean = number_field(item, "newest", what), number_field(item, "mean", what)
    counted = item.get("baseline_buckets")
    if not isinstance(counted, int) or isinstance(counted, bool):
        raise Refused(f"error: trends.py printed {what} without its baseline_buckets")
    flat = item.get("flat_baseline")
    if not isinstance(flat, bool):
        raise Refused(f"error: trends.py printed {what} without flat_baseline")
    deviation = "flat baseline" if flat else f"{number_field(item, 'deviation', what):.1f}σ"
    detail = (
        f"{trend_value(series, newest)} against mean {trend_value(series, mean)},"
        f" {deviation} over {counted} buckets of {days}d"
    )
    diagnosis = drift_diagnosis(series, item.get("diagnosis"))
    return Row("DRIFT", series, f"{detail}: {diagnosis}" if diagnosis else detail, fix)


def drift_rows(repo: str, repo_dir: Path, text: str) -> list[WatchRow]:
    """The DRIFT rows from trends.py --json's object, one per series at the report tier"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: trends.py printed {text[:200]!r}, not JSON: {exc}") from None
    days = data.get("bucket_days") if isinstance(data, dict) else None
    if not isinstance(days, int) or isinstance(days, bool) or not isinstance(data.get("series"), list):
        raise Refused("error: trends.py printed no bucket_days and series")
    fix = trends_fix(repo, repo_dir)
    found = [drift_row(item, days, fix) for item in data["series"]]
    return [row for row in found if row is not None]


def trends_rows(repo: str, repo_dir: Path, execute: Spawn = spawn) -> list[WatchRow]:
    """The full report's DRIFT rows: one trends.py --json run in the checkout, where it reads
    [trends]; a run that fails stops the watch (exit 2), like any other read"""
    proc = execute([*TRENDS_COMMAND, repo, "--repo-dir", str(repo_dir), "--json"], repo_dir, None)
    if proc.returncode != 0:
        raise Refused(f"error: trends.py failed with exit {proc.returncode}: {script_commands.child_failure(proc)}")
    return drift_rows(repo, repo_dir, proc.stdout)


STRICT_TIERS = (1, 2, 3)  # the tiers that read the config through policy.load (S-169-29)


def tier_rows(
    tier: int, args: argparse.Namespace, repo_dir: Path, known: Known | None, now: dt.datetime
) -> list[WatchRow]:
    """One tier's rows (spec 046); tiers 5 and 7 are the sweep's sections, read by its own reads
    (swept_rows, #2494)"""
    if tier in (5, 7):
        return [
            r
            for r in swept_rows(args, repo_dir, now)
            if r.state in TIERS[tier] or (tier == 7 and r.state in SWEPT_PLANS)
        ]
    if tier in STRICT_TIERS:
        settings = tier_settings(repo_dir, args.config)
        read = {1: production_rows, 2: lane_rows, 3: landing_rows}[tier]
        return read(args, repo_dir, settings, known, now)
    policy = policy_file(repo_dir, args.config)
    text = None if policy is None else (repo_dir / policy).read_text(encoding="utf-8")
    if tier == 4:
        return asked_rows(args, repo_dir, text, known, now)
    return issue_rows(args, repo_dir, text, known)


# -- the gate's snapshot (spec 103, Part 2) ---------------------------------------------------

SNAPSHOT_FRESH = dt.timedelta(minutes=15)  # a snapshot this old or older is read again
SNAPSHOT_KEYS = frozenset({"at", "flags", "precheck", "tiers", "rows"})
# Part 3: tier 6's readings triage_state.py --patch keeps beside them, with the same flags
PATCH_KEYS = frozenset(TRIAGE.PATCH_KEYS)
PATCHED_TIER = 6  # the tier whose read --patch makes
SNAPSHOT_ROW = frozenset({"state", "subject", "detail", "agent", "fix"})
SNAPSHOT_ROW_EXTRA = frozenset({"heads", "expedite", "impact", "start"})  # as Row.json prints them, when it does


def precheck_module() -> ModuleType:
    """precheck.py's logic, where the pre-check's digest rules live once (spec 103): the package's
    shipmill.scripts.precheck (S-148-7), loading no file"""
    return precheck


@dataclass(frozen=True)
class Snapshot:
    """A fresh snapshot's rows, each as --json printed it, and what its stderr line names"""

    at: str
    tiers: tuple[int, ...]
    rows: tuple[dict[str, Any], ...]

    def printed(self, as_json: bool) -> list[str]:
        """Its rows as --json or the table prints them, incidents and holds first as ordered() puts them"""
        lead = len(LEAD)
        shown = sorted(self.rows, key=lambda r: LEAD.index(r["state"]) if r["state"] in LEAD else lead)
        if as_json:
            return [json.dumps(r, sort_keys=True) for r in shown]
        return [row_text(r["state"], r["subject"], r["detail"], r["fix"]) for r in shown]

    @property
    def action(self) -> bool:
        """Whether a row needs action, so the watch exits 1, as the rows' own read does"""
        return any(r["state"] in ACTION for r in self.rows)

    def line(self) -> str:
        tiers = self.tiers
        span = "none" if not tiers else str(tiers[0]) if len(tiers) == 1 else f"{tiers[0]}-{tiers[-1]}"
        return f"read from the gate's snapshot of {self.at} (tiers {span})"


def state_flags(args: argparse.Namespace) -> list[str]:
    """The flags a row depends on, in the order shipmill gate's StateRead.flags() writes them:
    each --role, then --trusted-only, then --bot-login (D-16)"""
    roles = [item for role in args.role for item in ("--role", role)]
    trusted = ["--trusted-only"] if args.trusted_only else []
    bot = [] if args.bot_login is None else ["--bot-login", args.bot_login]
    return roles + trusted + bot


def snapshot_row(data: object) -> dict[str, Any]:
    """One snapshot row, as --json printed it; ValueError on any other shape"""
    if not isinstance(data, dict) or not SNAPSHOT_ROW <= set(data) <= SNAPSHOT_ROW | SNAPSHOT_ROW_EXTRA:
        raise ValueError(f"a row needs state, subject, detail, agent, and fix, got {str(data)[:200]}")
    texts = [data[key] for key in ("state", "subject", "detail")]
    if not all(isinstance(t, str) for t in texts) or not isinstance(data["agent"], bool):
        raise ValueError(f"a row needs string state, subject, and detail, and a boolean agent: {str(data)[:200]}")
    if data["fix"] is not None and not isinstance(data["fix"], str):
        raise ValueError(f"a row's fix must be a string or null: {str(data)[:200]}")
    if data["state"] in FIXED and not data["fix"]:
        raise ValueError(f"a {data['state']} row needs a fix: {str(data)[:200]}")
    if "start" in data:  # S-130-11: its start records, read as the gate reads them (#3035)
        if data["state"] not in (ISSUES, HELD_ISSUES):
            raise ValueError(f"only an {ISSUES} or {HELD_ISSUES} row has start: {str(data)[:200]}")
        try:
            parse_start(data["start"])
        except ReleaseError as exc:
            raise ValueError(str(exc)) from None
    return data


def snapshot_of(data: object) -> tuple[str, dt.datetime, list[str], list[Any], tuple[int, ...], list[Any]]:
    """The snapshot the gate writes: at, flags, precheck, tiers, and rows, and tier 6's readings
    beside them or not (Part 3); ValueError otherwise"""
    if not isinstance(data, dict) or not SNAPSHOT_KEYS <= set(data) <= SNAPSHOT_KEYS | PATCH_KEYS:
        raise ValueError(f"expected exactly {', '.join(sorted(SNAPSHOT_KEYS))}, and tier 6's readings or not")
    at = data["at"]
    if not isinstance(at, str):
        raise ValueError("at must be a time")
    moment = dt.datetime.fromisoformat(at)
    if moment.tzinfo is None:
        raise ValueError("at must name its UTC offset")
    flags = data["flags"]
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        raise ValueError("flags must be a list of strings")
    kept = precheck.kept_of(data["precheck"])
    if not kept:
        raise ValueError("it holds no pre-check read, so nothing shows the forge unchanged")
    tiers = data["tiers"]
    if not isinstance(tiers, list) or not all(isinstance(t, int) and not isinstance(t, bool) for t in tiers):
        raise ValueError("tiers must be a list of tier numbers")
    if not set(tiers) <= set(TIERS):
        raise ValueError(f"tiers must be among {sorted(TIERS)}")
    rows = data["rows"]
    if not isinstance(rows, list):
        raise ValueError("rows must be a list")
    return at, moment, flags, kept, tuple(tiers), rows


def fresh_snapshot(
    path: Path,
    repo: str,
    flags: Sequence[str],
    now: dt.datetime,
    transport: Callable[[str, str | None], tuple[int, str | None, str]],
) -> Snapshot | str:
    """S-103-14, S-103-15: the snapshot at path when it is fresh (the JSON the gate writes, its
    at less than SNAPSHOT_FRESH before now, its flags this run's, every pre-check read it holds
    one of repo's, and each unmoved when read again through transport), else why not. The
    pre-check is read last, so a snapshot refused on its own reads nothing"""
    if not path.is_file():
        return f"no file at {path}"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return f"{path} can't be read: {exc}"
    try:
        at, moment, theirs, kept, tiers, listed = snapshot_of(json.loads(text))
        rows = tuple(snapshot_row(r) for r in listed)
    except ValueError as exc:  # json.JSONDecodeError and a bad time are ones
        return f"{path} is not the snapshot the gate writes: {exc}"
    if now - moment >= SNAPSHOT_FRESH:
        return f"it was taken at {at}, 15 minutes or more ago"
    if moment > now:
        return f"it was taken at {at}, after now"
    if list(theirs) != list(flags):
        return f"it was read with other flags: {' '.join(theirs) or 'none'}, not {' '.join(flags) or 'none'}"
    other = next((k.path for k in kept if not k.path.startswith(f"repos/{repo}/")), None)
    if other is not None:  # its rows are another repo's, whatever that repo's reads say (D-16)
        return f"it read another repo: {other}"
    script = precheck
    moved = [r.kept.path for r in script.precheck([k.path for k in kept], kept, transport) if r.moved]
    if moved:
        return f"the forge moved since the gate read it: {moved[0]}" + (
            f" and {len(moved) - 1} more" if moved[1:] else ""
        )
    return Snapshot(at, tiers, rows)


def arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="watch_state.py",  # the usage and errors name the script, as when it ran as one
        description=(__doc__ or "").splitlines()[0],
    )
    parser.add_argument("repo", help="owner/name")
    parser.add_argument("--repo-dir", default=".", help="local checkout (default: cwd)")
    parser.add_argument("--releases", type=int, default=3, help="newest version tags to check")
    parser.add_argument("--grace", type=int, default=20, help="minutes a run or an upload may take")
    parser.add_argument(
        "--tool", help="where uvx gets shipmill (default: shipmill==<the version in the plugin's plugin.json>)"
    )
    parser.add_argument("--incident-label", help="the label incidents carry (default: the config's)")
    parser.add_argument("--json", action="store_true", help="JSON lines instead of a table")
    parser.add_argument("--bot-login", help="the login shipmill's sessions write as, such as <slug>[bot]")
    parser.add_argument(
        "--trusted-only", action="store_true", help="leave untrusted issues and fork pull requests to UNTRUSTED (D-16)"
    )
    parser.add_argument(
        "--host",
        choices=HOST_SECTIONS,
        help="print only this host's rows of one section, reading nothing of the pipeline (spec 044)",
    )
    parser.add_argument(
        "--host-wide",
        action="store_true",
        help="with --host shipmill: count every keyed install on the host in PLUGIN_SHADOWING, as shipmill"
        " factory reads it; without, only those keyed on the repo's folders (#764)",
    )
    parser.add_argument(
        "--no-host",
        action="store_true",
        help="leave out the rows --host prints, which shipmill status reads on their own (#745)",
    )
    parser.add_argument(
        "--no-trends",
        action="store_true",
        help="leave out the trends.py read, and so the DRIFT rows, of a config with [trends] (spec 078)",
    )
    parser.add_argument(
        "--role",
        action="append",
        default=[],
        metavar="NAME=FILLER[,FILLER...]",
        help="a role's resolved fillers, passed to triage_state.py; one per role, maintainer included (spec 036)",
    )
    parser.add_argument(
        "--tier",
        type=int,
        choices=sorted(TIERS),
        help="print only this tier's rows, as shipmill gate walks them (spec 046)",
    )
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="print only the timed sections' rows, which shipmill gate reads every sweep_hours (spec 046)",
    )
    parser.add_argument(
        "--known",
        type=Path,
        metavar="FILE",
        help="with --tier: what shipmill gate's change check read already, so the tier reads none of it again",
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        metavar="FILE",
        help="the gate's snapshot.json: print its rows when it is fresh, else read the state as without it (spec 103)",
    )
    parser.add_argument(
        "--patch",
        type=Path,
        metavar="FILE",
        help="with --tier 6: the gate's snapshot.json, whose tier 6 readings triage_state.py --patch reads"
        " again only for the issues that changed, and keeps (spec 103)",
    )
    parser.add_argument(
        "--fetched",
        metavar="BRANCH",
        help="the landing branch shipmill gate's tick has current in origin/BRANCH, with its tags: no fetch of it"
        " again (D-158); without it, the branch is fetched as before",
    )
    parser.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        help="the config shipmill gate's tick read once at that branch, read in place of the checkout's"
        " .github/shipmill.toml and passed on to intake_state.py --config (#2502); a missing or malformed"
        " FILE exits 2; without it, the checkout's is read as before",
    )
    parser.add_argument(
        "--now",
        type=now_arg,
        metavar="TIME",
        help="the time every row's age and every check reads, an ISO-8601 time in UTC such as"
        " 2026-12-02T08:59:59Z, in place of the clock (default: now); this script's only, not the"
        " scripts it runs (#2023)",
    )
    return parser


def report_rows(
    args: argparse.Namespace, repo_dir: Path, now: dt.datetime, host: bool = True, *, home: Path | None = None
) -> list[WatchRow]:
    """Every section's rows, the full report; without host, none of the host's rows. #2256:
    triage_state.py and intake_state.py, the report's longest reads (intake_state.py's runs
    spec 027's goal report), run beside the other sections: triage_state.py from the start,
    intake_state.py once the landing branch is fetched, as its goal report reads origin/HEAD.
    Each is read where a serial report reads it, so the rows, their order, and a failure's
    one error line are the same; a failure elsewhere stops the watch once both have ended. The
    host's rows read home, the home folder (default: this process's)"""
    with thread_output.Pool(max_workers=2) as pool:  # a worker's lines go to its read's capture (#2879)
        return report_read(args, repo_dir, now, host, pool, home)


def report_read(
    args: argparse.Namespace,
    repo_dir: Path,
    now: dt.datetime,
    host: bool,
    pool: ThreadPoolExecutor,
    user_home: Path | None = None,
) -> list[WatchRow]:
    """report_rows' rows, triage_state.py and intake_state.py run on pool; user_home, report_rows'
    home (the config's [product] home is home here)"""
    grace = dt.timedelta(minutes=args.grace)

    view = json.loads(run(["gh", "repo", "view", args.repo, "--json", "defaultBranchRef,deleteBranchOnMerge"]))
    policy = policy_file(repo_dir, args.config)
    config_text = None if policy is None else (repo_dir / policy).read_text(encoding="utf-8")
    planned = (repo_dir / DIRECTION).is_file()  # a goal's plan needs goals (spec 028)

    def triage_started() -> subprocess.CompletedProcess[str]:
        """triage_state.py run as the report runs it below; a malformed config raises here,
        and below first"""
        table = None if policy is None or config_text is None else agents_table(config_text, policy)
        home = None if policy is None or config_text is None else triage_home(config_text, policy, args.repo)
        parked = parked_days(table)
        cmd = triage_command(
            args.repo,
            args.bot_login,
            args.trusted_only,
            home,
            args.role,
            parked=parked,
            self_found=self_found_since(table),
            config=triage_config(repo_dir, args.config),
        )
        return triage_in_process(cmd)

    def intake_started() -> subprocess.CompletedProcess[str]:
        """intake_state.py run as the report runs it below, in the checkout"""
        table = None if policy is None or config_text is None else agents_table(config_text, policy)
        wip = plan_wip(table, POLICY) if planned else None
        roles = args.role if planned else ()
        goals = report_goals(host)
        cmd = intake_command(args.repo, planned, args.tool, args.bot_login, wip, roles, goals=goals, config=args.config)
        return spawn(cmd, repo_dir)

    # with --trusted-only, PyPI's wait for the plans' shipmill leaves the issues unread (D-16),
    # so triage_state.py starts only once the intake's lines say it's read, as before
    triage_read = None if args.trusted_only else pool.submit(triage_started)
    branch = landing_branch(config_text, POLICY, view["defaultBranchRef"]["name"])
    fetch_landing(repo_dir, branch, args.fetched)
    intake_read = pool.submit(intake_started)

    rows: list[WatchRow] = settings_rows(args.repo, view["deleteBranchOnMerge"])
    bot = bot_workflow(repo_dir, args.config)
    if policy is None:
        rows.append(Row("BOT_NONE", args.repo, 'no release policy: releases by "tag X"'))
    elif bot is None:  # releases off and no release workflow: an agents-only repo (#852)
        rows.append(Row("BOT_NONE", args.repo, f'releases off: mode = "off" in {POLICY}'))  # --config's too
    else:
        workflow, shipmill = bot
        due, failed = bot_plan(args.repo, repo_dir, policy, branch, args.tool, workflow) if shipmill else (None, [])
        rows += failed
        # the branches before the runs: a run that ends between the two reads deleted its branch
        branches = work_branches(repo_dir) if shipmill else {}
        runs = fetch_runs(args.repo, workflow)
        rows += bot_rows(runs, due, now, grace, workflow, args.repo)
        # an older run can still own the branch behind newer finished ones, so the owners
        # are asked by status; only with a branch, so a normal pass makes no extra call
        owners = fetch_unfinished(args.repo, workflow) if branches else []
        rows += work_branch_rows(branches, owners, workflow, args.repo)
        if shipmill:
            rows += milestones(repo_dir, policy, args.tool)
    # spec 079: the default branch's head as base_red.py reads it, with [autonomy] revert; in the
    # full report only, as tier 2 reads it for the gate, so the sweep never reads it (D-58)
    if host:
        revert = (
            "observe"
            if config_text is None or policy is None
            else config(config_text, policy, args.incident_label).revert
        )
        rows += base_red_rows(args.repo, repo_dir, view["defaultBranchRef"]["name"], args.bot_login, revert)

    tags = version_tags(repo_dir)
    package = package_name(repo_dir)
    project = pypi_json(package) if package is not None else None
    registered = project is not None
    first = first_upload(project, package) if package is not None and project is not None else None
    for tag in tags[: args.releases]:
        listed = on_pypi(f"{package}/{tag.name[1:]}") if registered else None
        row = publish_row(
            tag,
            package if registered else None,
            listed,
            now,
            grace,
            first,
            repo=args.repo,
            runs_on=lambda name: fetch_tag_runs(args.repo, name),
        )
        rows.append(row)

    table = None
    upgrades = None
    home = None
    text = None
    land = None  # the effective [autonomy] land level, None without [agents]: no gate lands anything
    if policy is not None:
        text = (repo_dir / policy).read_text(encoding="utf-8")
        table = agents_table(text, policy)
        # shipmill asks for the direction only in a repo with [agents] (spec 034)
        direction = direction_state(table, args.repo, repo_dir, branch, args.tool, args.bot_login)
        # read before the triage mode, which names the levels under the hold, and listed after it
        holds = hold_rows(fetch_issues(args.repo, "--label", HOLD_LABEL), now, args.repo)
        rows.append(triage_mode_row(text, policy, direction.declined, bool(holds)))
        rows += direction.rows
        home = triage_home(text, policy, args.repo)
        rows += gate_app_rows(table)
        read = config(text, policy, args.incident_label)
        rows += holds
        # spec 070: the accepted opportunities' classes, with [agents]; no tier and not the
        # sweep keeps a class row, so only a read with the host's rows reads them (#1377)
        if table is not None and host:
            rows += service_rows(args.repo, args.bot_login, now)
        land = None if table is None else held_land(read.land, bool(holds))
        closed = fetch_issues(args.repo, "--label", read.incident_label, state="closed")
        if closed:  # the postmortems are read only once an incident has closed
            texts = postmortem_texts(args.repo, branch)
            rows += postmortem_rows(closed, read.incident_label, texts, args.repo, now)
        if read.environments:
            label = read.incident_label
            rows += operations_rows(args.repo, repo_dir, read.environments, bool(holds), label, now)
        upgrades = upgrade_rows(
            fetch_issues(args.repo, "--label", UPGRADE_LABEL),
            read.upgrade,
            bool(holds),
            lambda n: pr_comments(args.repo, n, args.bot_login),
            lambda name: declined_prs(args.repo, name),
            args.repo,
            args.bot_login,
        )  # its rows come with the intake's, which knows which issues triage_state.py trusts

    plans = Plans([], frozenset())
    feedback = Feedback([], frozenset())
    # #1680: the plans waiting on the maintainer's answer, and #1724's unlinked filed plans, report-only
    waiting: list[WatchRow] = []
    goals: list[WatchRow] = []  # spec 110: GOALS, report-only, and DIRECTION_DUE, from the same run
    unplanned = None  # PyPI's wait for the plans' pinned shipmill (#597)
    try:  # one intake_state.py run per repo, its plans only with goals (spec 074), started above (#2256)
        lines = intake_result(intake_read.result(), planned, args.tool)
        plans = plans_rows(lines, args.repo, args.bot_login, args.trusted_only) if planned else plans
        waiting = plans_waiting(lines, args.repo, args.bot_login, args.trusted_only) if planned else []
        waiting += plans_filed(lines, args.repo, args.bot_login, args.trusted_only) if planned else []  # #1724
        goals = measure_rows(lines, args.repo, args.bot_login, host) if planned else []
        feedback = feedback_rows(lines, args.repo, now, args.bot_login, args.trusted_only)
    except PypiWait as wait:
        unplanned = wait
    rows += plans.rows
    rows += goals
    rows += waiting if host else []  # a --tier or --sweep read prints no report-only row
    # a --tier or --sweep read prints no report-only row: FEEDBACK_DUE under intake = "observe"
    rows += [r for r in feedback.rows if host or not r.report_only]
    if unplanned is not None and args.trusted_only:
        # the plan issues the --bot-login didn't open are unknown, so no issue or pull request
        # is read either: one of them could start a session (D-16)
        rows.append(pypi_wait_row(unplanned.version, "plans, feedback, issues, and pull requests"))
    else:
        rows += [] if unplanned is None else [pypi_wait_row(unplanned.version, "plans and feedback")]
        if triage_read is not None:  # started above (#2256)
            code, triage = triage_result(triage_read.result())
        else:
            parked = parked_days(table)  # spec 092: as tier 6 reads them, so the report shows what the gate hands
            code, triage = triage_run(
                args.repo,
                args.bot_login,
                args.trusted_only,
                home,
                args.role,
                parked=parked,
                self_found=self_found_since(table),
                config=triage_config(repo_dir, args.config),
            )
        # the open direction issues, from triage_state.py's lines: no gh call of their own (spec 034)
        directions = triage_directions(triage) if table is not None else frozenset()
        default = view["defaultBranchRef"]["name"]
        rows += intake_rows(
            args.repo,
            code,
            triage,
            args.bot_login,
            args.trusted_only,
            land,
            upgrades,
            # an outsider's request or opportunity joins UNTRUSTED (S-074-7), save an upgrade issue
            plans.untrusted | (feedback.untrusted - (upgrades.owned if upgrades is not None else frozenset())),
            now,
            directions,
            queue_of=lambda prs: land_queue(args.repo, repo_dir, text, default, prs, now, args.tool),
            maintainers=named_maintainers(args),
        )
        # spec 086: CHAIN_STALLED from the same walk, in the full report only, never a tier's or the sweep's
        rows += chain_rows(args.repo, triage, args.bot_login, stalled=host)
        rows += spec_rows(args.repo, repo_dir, branch, triage)  # spec 053, at the branch fetched above
    rows += coordinator_rows(text, policy, args.repo, repo_dir, args.bot_login)
    # a --sweep or --tier read prints no host row (spec 046), nor RUNS_ACTIVE, no tier's or the
    # sweep's: so neither reads the runs or their jobs, one read per active run (#1014, D-58)
    if not host:
        return merged_waits(rows)
    # spec 078: the drift report, in the full report only, so no gate tick reads it (D-58)
    if policy is not None and text is not None and not args.no_trends and trends_configured(text, policy):
        rows += trends_rows(args.repo, repo_dir)
    rows += active_rows(fetch_active(args.repo), now, lambda r: fetch_jobs(args.repo, r.id))
    if args.no_host:  # shipmill status reads the host sections with --host, each on its own (#745)
        rows += [
            *launchd_rows(args.repo, now, user_home),
            *gate_wait_rows(args.repo, repo_dir, now, args.config, user_home),
        ]
    else:  # GATE_IDLE beside LOOP (spec 061), and in no --host section
        rows += [
            *agent_rows(args.repo, repo_dir, now, user_home),
            *gate_wait_rows(args.repo, repo_dir, now, args.config, user_home),
        ]
        rows += shipmill_rows(args.repo, repo_dir, host_wide=False, home=user_home)
        rows += shadow_rows(home_folder(user_home), skill_names())
    return merged_waits(rows)


# -- the sweep's own reads (#2494) -------------------------------------------------------------


@dataclass(frozen=True)
class Sweep:
    """What every read of a sweep shares: the flags, the checkout, the time, the config (its
    path and text, None without one), and the landing branch, fetched once"""

    args: argparse.Namespace
    repo_dir: Path
    now: dt.datetime
    policy: Path | None
    text: str | None
    branch: str

    @property
    def table(self) -> dict[str, str] | None:
        return None if self.policy is None or self.text is None else agents_table(self.text, self.policy)


def swept_release(sweep: Sweep) -> list[WatchRow]:
    """BOT_STALLED: the release workflow's last runs beside shipmill plan's due release, as the
    full report reads them; no work branch, milestone, tag, or PyPI read"""
    bot = bot_workflow(sweep.repo_dir, sweep.args.config)
    if bot is None or sweep.policy is None:
        return []
    workflow, shipmill = bot
    args = sweep.args
    due = bot_plan(args.repo, sweep.repo_dir, sweep.policy, sweep.branch, args.tool, workflow)[0] if shipmill else None
    runs = fetch_runs(args.repo, workflow)
    return bot_rows(runs, due, sweep.now, dt.timedelta(minutes=args.grace), workflow, args.repo)


def upgrade_untrusted(
    repo: str, numbers: Sequence[int], bot_login: str | None, read: Callable[[list[str]], str] = run
) -> frozenset[int]:
    """#2494: the upgrade issues among numbers whose opener --trusted-only doesn't trust, by
    triage_state.py's own rule (an OWNER, MEMBER, or COLLABORATOR, the --bot-login, or the
    release workflow's upgrade issue, D-30), from one GraphQL read of their openers, so the
    sweep makes no triage read to learn it. No query without a number"""
    if not numbers:
        return frozenset()
    owner, _, name = repo.partition("/")
    fields = "authorAssociation author { __typename login } body labels(first: 100) { nodes { name } }"
    parts = " ".join(f"n{n}: issue(number: {n}) {{ {fields} }}" for n in sorted(set(numbers)))
    query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
    cmd = ["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"]
    data = json.loads(read(cmd))
    found = set()
    for n in sorted(set(numbers)):
        issue = data["data"]["repository"][f"n{n}"]
        if issue is None:
            raise Refused(f"error: {repo}#{n} is no issue")
        author, association = TRIAGE.login(issue.get("author")), str(issue.get("authorAssociation") or "NONE")
        if not TRIAGE.trusted(author, association, bot_login) and not TRIAGE.workflow_upgrade(issue):
            found.add(n)
    return frozenset(found)


def swept_upgrades(sweep: Sweep) -> list[WatchRow]:
    """UPGRADE_PENDING: the open shipmill-upgrade issues, as the full report reads them; with
    --trusted-only, one an untrusted author opened is left out (upgrade_untrusted). No hold is
    read: the gate walks only without one (D-15)"""
    if sweep.policy is None or sweep.text is None:
        return []
    args = sweep.args
    level = config(sweep.text, sweep.policy, args.incident_label).upgrade
    rows = upgrade_rows(
        fetch_issues(args.repo, "--label", UPGRADE_LABEL),
        level,
        False,
        lambda n: pr_comments(args.repo, n, args.bot_login),
        lambda name: declined_prs(args.repo, name),
        args.repo,
        args.bot_login,
    ).rows
    if not args.trusted_only:
        return rows
    untrusted = upgrade_untrusted(args.repo, [int(r.subject[1:]) for r in rows], args.bot_login)
    return [r for r in rows if int(r.subject[1:]) not in untrusted]


def swept_upstream(sweep: Sweep) -> list[WatchRow]:
    """UPSTREAM_DUE: upstream_state.py, only in a home repo with [product] repos (spec 038)"""
    return coordinator_rows(sweep.text, sweep.policy, sweep.args.repo, sweep.repo_dir, sweep.args.bot_login)


def swept_direction(sweep: Sweep) -> list[WatchRow]:
    """DIRECTION_PENDING: the direction's state, only with [agents] (spec 034)"""
    args = sweep.args
    return direction_state(sweep.table, args.repo, sweep.repo_dir, sweep.branch, args.tool, args.bot_login).rows


# S-149-8: the rows of the goal plans waiting on the maintainer's accept that the sweep, tier 7's read,
# prints beside its own, rows no tier hands: PLAN_OPEN names them, PLAN_STATE their answer dates
SWEPT_PLANS = (PLAN_OPEN, PLAN_STATE)
PLAN_WAITING = re.compile(r"#(?P<number>[1-9]\d*) (?:PLAN_OPEN|PLAN_OVERDUE) ")


def plans_open(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[WatchRow]:
    """S-149-8: the goal plans waiting on the maintainer's accept, as the full report's PLAN_OPEN row
    names them (plans_waiting: intake_state.py reads them PLAN_OPEN or PLAN_OVERDUE, trusted as
    PLAN_OPEN's), then a PLAN_STATE row with those plans' parts alone, each `#N PLAN_OPEN
    answer_by=<date>` or `#N PLAN_OVERDUE answer_by=<date>` (item_states); a plan in any other state
    is in neither. No action and no agent's: no tier hands them, and only the maintainer answers"""
    waiting = plans_waiting(text, repo, bot_login, trusted_only)
    numbers = {int(n) for row in waiting for n in OWN_NUMBER.findall(row.detail)}
    parts = [
        part
        for row in item_states(text, repo, bot_login, trusted_only)
        if row.state == PLAN_STATE
        for part in row.detail.split("; ")
        if (m := PLAN_WAITING.match(part)) is not None and int(m["number"]) in numbers
    ]
    return waiting + ([Row(PLAN_STATE, repo, "; ".join(parts))] if parts else [])


def swept_intake(sweep: Sweep) -> list[WatchRow]:
    """PLANS, SPEC_DUE and FEEDBACK_DUE: one intake_state.py run, with --plans --projects but no
    goal trigger in a checkout with docs/product.md (report_goals, D-165), so a plan and an
    accepted opportunity read as the full report reads them, PLANS with no goal's PLAN_DUE; none
    while PyPI doesn't serve the plans' pinned shipmill, as the full report gives none then"""
    args = sweep.args
    planned = (sweep.repo_dir / DIRECTION).is_file()
    wip = plan_wip(sweep.table, POLICY) if planned else None
    roles = args.role if planned else ()
    goals = report_goals(False)
    cmd = intake_command(args.repo, planned, args.tool, args.bot_login, wip, roles, goals=goals, config=args.config)
    try:
        lines = intake_result(spawn(cmd, sweep.repo_dir), planned, args.tool)
    except PypiWait:
        return []
    plans = plans_rows(lines, args.repo, args.bot_login, args.trusted_only).rows if planned else []
    found = feedback_rows(lines, args.repo, sweep.now, args.bot_login, args.trusted_only)
    waiting = plans_open(lines, args.repo, args.bot_login, args.trusted_only) if planned else []  # S-149-8
    return plans + [r for r in found.rows if not r.report_only] + waiting  # FEEDBACK_DUE under intake = "observe"


SWEEP_READERS: dict[str, Callable[[Sweep], list[WatchRow]]] = {
    "release": swept_release,
    "upgrades": swept_upgrades,
    "upstream": swept_upstream,
    "direction": swept_direction,
    "intake": swept_intake,
}


def swept_rows(args: argparse.Namespace, repo_dir: Path, now: dt.datetime) -> list[WatchRow]:
    """--sweep's rows (#2494): the rows of SWEPT, each from its read in SWEPT_READS, run once
    each, and no other read; the same rows the full report gives in those states (D-58)"""
    missing = sorted(s for s in SWEPT if SWEPT_READS.get(s) not in SWEEP_READERS)
    if missing:
        raise ValueError(f"no sweep read gives {', '.join(missing)}: add it to SWEPT_READS")
    view = json.loads(run(["gh", "repo", "view", args.repo, "--json", "defaultBranchRef"]))
    policy = policy_file(repo_dir, args.config)
    text = None if policy is None else (repo_dir / policy).read_text(encoding="utf-8")
    branch = landing_branch(text, POLICY, view["defaultBranchRef"]["name"])
    fetch_landing(repo_dir, branch, args.fetched)
    sweep = Sweep(args, repo_dir, now, policy, text, branch)
    rows: list[WatchRow] = []
    for name in dict.fromkeys(SWEPT_READS[s] for s in SWEPT):  # each read once, in SWEPT's order
        rows += SWEEP_READERS[name](sweep)
    return [r for r in rows if r.state in SWEPT or r.state in SWEPT_PLANS]  # S-149-8: the plans, in no tier


# -- one item's rows (#1469) -----------------------------------------------------------------

# a #N of this repo in a row's subject or detail, never one of owner/repo#N: shipmill's
# item_status.OWN_NUMBER (tests/test_watch_item.py keeps the two equal)
OWN_NUMBER = re.compile(r"(?<![\w/#])#(\d+)\b")


def now_arg(text: str) -> dt.datetime:
    """--now's value: an ISO-8601 time in UTC, 2026-12-02T08:59:59Z or +00:00 (#2023); Python
    3.10's fromisoformat reads no trailing Z, so it is read as +00:00"""
    try:
        moment = dt.datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not an ISO-8601 time, 2026-12-02T08:59:59Z") from None
    if moment.utcoffset() != dt.timedelta(0):  # None for a naive time
        raise argparse.ArgumentTypeError(f"{text!r} is not in UTC: end it with Z or +00:00")
    return moment.astimezone(dt.UTC)


def item_labels(repo: str, number: int, read: Callable[[list[str]], str] = run) -> frozenset[str]:
    """The labels of the issue or pull request numbered number, one REST read"""
    found = json.loads(read(["gh", "api", f"repos/{repo}/issues/{number}", "--jq", "[.labels[].name]"]))
    if not isinstance(found, list) or not all(isinstance(n, str) for n in found):
        raise Refused(f"error: gh api printed {str(found)[:200]} for {repo}#{number}'s labels")
    return frozenset(found)


def main(argv: Sequence[str] | None = None, home: Path | None = None, cwd: Path | None = None) -> int:
    """watch_state.py's command line: argv the words after the program, None for sys.argv's. A
    Refused writes its message to stderr before the watch exits 2, as the script's run did; so
    does input the item rules refuse, as the triage read's fail (#3114). home is the home folder
    the host's rows read, this process's when None; cwd the working folder that the command
    line's relative paths, the triage read, and each command started without a folder of its own
    read, as a watch started there reads them (gh_call.working), this process's when None (#3136)"""
    try:
        with triage.failing(), contextlib.nullcontext() if cwd is None else gh_call.working(cwd):
            return watch_report(argv, home, cwd)
    except Refused as refused:
        sys.stderr.write(f"{refused}\n")
        raise


def watch_report(argv: Sequence[str] | None, home: Path | None = None, cwd: Path | None = None) -> int:
    """main's run, a Refused raised to it; home and cwd main's"""
    args = placed_paths(parsed(argv), cwd)
    repo_dir = Path(args.repo_dir).resolve()
    # #2023: the one time every mode reads, --now's when given
    now = dt.datetime.now(dt.UTC) if args.now is None else args.now
    if args.host is not None:
        found = host_rows(args.host, args.repo, repo_dir, now, host_wide=args.host_wide, home=home)
        for row in found:
            print(json.dumps(row.json(), sort_keys=True) if args.json else row.text())
        return 1 if any(r.action for r in found) else 0
    checked_config(args, repo_dir)
    if args.snapshot is not None:  # spec 103: the gate's rows when nothing moved since it read them
        transport = precheck.gh_transport(str(repo_dir))
        fresh = fresh_snapshot(args.snapshot.absolute(), args.repo, state_flags(args), now, transport)
        if isinstance(fresh, Snapshot):
            sys.stderr.write(f"{fresh.line()}\n")
            for line in fresh.printed(args.json):
                print(line)
            return 1 if fresh.action else 0
        sys.stderr.write(f"snapshot not used: {fresh}\n")
    with forge_permission.reading(args.repo):  # D-223: an outsider by association is asked once this run
        if args.sweep:
            rows = swept_rows(args, repo_dir, now)
        elif args.tier is not None:
            known = None if args.known is None else read_known(args.known)
            rows = tier_rows(args.tier, args, repo_dir, known, now)
        else:
            rows = report_rows(args, repo_dir, now, home=home)
    for row in ordered(rows):
        print(json.dumps(row.json(), sort_keys=True) if args.json else row.text())
    return 1 if any(r.action for r in rows) else 0


PATH_ARGS = ("known", "snapshot", "patch", "config")  # the command line's file flags, read as Paths


def placed_paths(args: argparse.Namespace, cwd: Path | None) -> argparse.Namespace:
    """args with --repo-dir and each file flag read from cwd, as a watch started there reads them
    (an absolute path stays itself); args as they are when cwd is None (#3136)"""
    if cwd is None:
        return args
    placed = argparse.Namespace(**vars(args))
    placed.repo_dir = str(cwd / args.repo_dir)
    for name in PATH_ARGS:
        value = getattr(args, name)
        if value is not None:
            setattr(placed, name, cwd / value)
    return placed


def checked_config(args: argparse.Namespace, repo_dir: Path) -> None:
    """The config a read reads, checked before any other read: the gate's copy (--config) refused
    when missing or malformed, and the requires line before the config's other keys. Tiers 1 to 3
    read it once themselves, whole (tier_settings), which checks the same first"""
    if args.tier in STRICT_TIERS:
        return
    if args.config is not None:  # #2502: the gate's copy, refused when missing or malformed, never skipped
        given_config(args.config)
    policy = policy_file(repo_dir, args.config)
    if policy is not None:  # first, as shipmill checks it before the config's other keys
        check_requires((repo_dir / policy).read_text(encoding="utf-8"), POLICY)


@dataclass(frozen=True)
class GateRead:
    """A --tier or --sweep read the gate made in this process (S-148-10): its rows in the order
    --json prints them, and what the read wrote to stderr on the reading thread, tier 6's patch
    drift lines among it (S-103-21)"""

    rows: list[WatchRow]
    stderr: str


class GateReadFailed(Exception):
    """A gate read that raised (S-148-11): the exit code its process would have exited with, and
    what it wrote to stderr, its traceback last for an uncaught error, as a failed child left them"""

    def __init__(self, code: int, stderr: str) -> None:
        super().__init__(f"exit {code}: {stderr.strip()[-500:]}")
        self.code = code
        self.stderr = stderr


def gate_read(
    argv: Sequence[str], env: Mapping[str, str] | None = None, known: Mapping[str, object] | None = None
) -> GateRead:
    """S-148-10, S-148-12: the gate's --tier or --sweep read, made in this process with no child
    for the watch: argv the words after the program, as the gate's watch_command builds them,
    known what its change check read, given as a value rather than --known's file and checked as
    --known's file is (known_of; None for the sweep, and for a tier read none was given). Every command
    the read starts runs with env (the tick's read token; None: this process's own), and
    os.environ, sys.argv and the current directory stay as they were. GateReadFailed when it
    raises, with the exit code and stderr its process would have had"""
    words = list(argv)
    if "--tier" not in words and "--sweep" not in words:
        raise ValueError("gate_read reads a --tier or the --sweep")
    if "--known" in words:
        raise ValueError("gate_read takes what the change check read as known, not --known")
    with gh_call.environment(env), thread_output.captured() as (_, err):
        try:
            args = parsed(words)  # a refused combination exits 2 with argparse's line, as the child did
            repo_dir = Path(args.repo_dir).resolve()
            now = dt.datetime.now(dt.UTC) if args.now is None else args.now
            checked_config(args, repo_dir)
            given = None if known is None else known_of(dict(known), "the change check's read")
            # #3114: input the item rules refuse exits 2, as the triage read's fail; D-223: an
            # outsider by association is asked of the repo's permission read once this run, as
            # watch_report's run asks
            with triage.failing(), forge_permission.reading(args.repo):
                rows = (
                    swept_rows(args, repo_dir, now) if args.sweep else tier_rows(args.tier, args, repo_dir, given, now)
                )
        except SystemExit as exc:  # a Refused, or a failed read's exit 2, its message on stderr
            if isinstance(exc, Refused):
                sys.stderr.write(f"{exc}\n")
            raise GateReadFailed(script_commands.exit_code(exc.code), err.getvalue()) from exc
        except Exception as exc:  # noqa: BLE001 - re-raised as the read's failure, as a child's crash was (S-148-11)
            traceback.print_exc()
            raise GateReadFailed(1, err.getvalue()) from exc
    return GateRead(list(ordered(rows)), err.getvalue())


def parsed(argv: Sequence[str] | None) -> argparse.Namespace:
    """The command line's arguments, each combination checked: parser.error exits 2 naming the one
    refused"""
    parser = arguments()
    args = parser.parse_args(argv)
    if args.incident_label is not None and not args.incident_label.strip():
        parser.error("--incident-label must not be empty")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login must not be empty")
    if args.role:  # checked by triage_state.py's rule before any read, so a bad flag reads nothing
        try:
            TRIAGE.parse_roles(args.role)
        except ValueError as exc:
            parser.error(str(exc))
    if args.host is not None and args.no_host:
        parser.error("--no-host goes without --host")
    if args.host_wide and args.host != "shipmill":
        parser.error("--host-wide goes with --host shipmill")
    if args.tier is not None and args.sweep:
        parser.error("--tier and --sweep go alone")
    if (args.tier is not None or args.sweep) and (args.host is not None or args.no_host):
        parser.error("--tier and --sweep print no host row: they go without --host and --no-host")
    if args.known is not None and args.tier is None:
        parser.error("--known goes with --tier")
    if args.patch is not None and args.tier != PATCHED_TIER:
        parser.error(f"--patch goes with --tier {PATCHED_TIER}")
    if args.no_trends and (args.tier is not None or args.sweep or args.host is not None):
        parser.error("--no-trends goes with the full report: --tier, --sweep, and --host make no trends read")
    if args.snapshot is not None and (args.tier is not None or args.sweep or args.host is not None):
        parser.error("--snapshot reads the gate's rows: it goes without --tier, --sweep, and --host")
    if "/" not in args.repo:
        parser.error("repo must be owner/name")
    if not 1 <= args.releases <= 20:
        parser.error("--releases must be 1..20")
    return args
