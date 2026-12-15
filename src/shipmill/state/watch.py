"""Report what a repo's issue-to-release pipeline still owes: the release bot, the
recent releases, the environments shipmill operate runs, and the issue intake.

Usage: watch_state.py <owner/repo> [--repo-dir PATH] [--releases N] [--grace MIN]
                      [--tool SPEC] [--incident-label LABEL] [--json]
                      [--bot-login LOGIN] [--trusted-only]
                      [--role NAME=FILLER[,FILLER...] ...] [--no-host] [--no-trends]
                      [--item N | --open-items | --snapshot FILE] [--now TIME]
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

The requester's answer (spec 021), for each closed issue that a published pre-release tag
among those fixed (github-pr-triage's shipped.py --json) and that holds a pre-release notice
shipmill posted before D-69 (its newest comment with the `<!-- shipmill:available:
pre-release <tag> -->` marker, the notice); the requester is the issue's author, compared by
login exactly, and an issue a bot or a deleted account opened has none. Reported, never an
action by itself: no label, hold, or reopen follows from it (D-16):
  REQUESTER_REPORT  the requester commented after the notice (a shipmill notice is no
                  comment of theirs), or reacted 👎 to it: the issue, the tag, and the
                  comment's or the notice's link, for triage to read as a possible regression
  The notice's reactions are read (one more gh call) only when it has a 👎 at all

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
with the `<!-- shipmill-upgrade: <id> <version> -->` marker on its first line):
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
                  Bot github-actions[bot], with both the label and the marker, reads as above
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
                  with its age and the pull requests linked to close it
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
                  <!-- shipmill-direction --> as its body's first line, opened by an OWNER,
                  MEMBER, or COLLABORATOR or the --bot-login, which triage_state.py marks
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
                  WITH_PERSON #4 (@a); TO_MERGE #12 (spec 061). One whose body's Depends on
                  lines name an item still open, or one whose state can't be read, follows
                  as WAITS_ON #N (owner/repo#M ...), never in PRS_OPEN or the land window's
                  queue (spec 041, #1645); --tier 3 prints this row too
  AGENT_DRAFT     open draft pull requests the --bot-login authored (D-67, #914) with nothing
                  open on them: no needs-decision question waiting on a reply and no hold
                  comment naming an item still open. An agent's row: a session marks each
                  ready and lands it (github-pr-triage). A person's draft is in no row
  AGENT_DRAFT_HELD  those still held, as #N (question) or #N (owner/repo#M), the question
                  one in NEEDS_DECISION too (reported, never an action by itself)
  NEEDS_DECISION  issues and pull requests labelled needs-decision whose question has no
                  reply, as #N only (triage_state.py's rule, applied to pull requests'
                  comments too): a person owes the answer, so an action, but never an
                  agent's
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
                  PLAN_DUE with its goals (G-n), PLAN_MALFORMED,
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
                  `#N(another parent: #a, #b)`, trusted as PLAN_OPEN; `shipmill status
                  --item` and queue read what such a plan waits on from it. Report-only,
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
  PLAN_HELD     in an --item or --open-items read only (spec 098, S-098-13, #2224), from
                  the same run: the plan issues intake_state.py reads PLAN_HELD, each
                  `#N until <condition>` as its hold names it, trusted as PLAN_OPEN;
                  `shipmill status --item`, `status --summary`, and `queue` read a held
                  plan's condition from it. The full report lists no held plan (spec 098's
                  Out of scope), so this row is in no other read
  GOAL_STATE,     in an --item or --open-items read only (S-106-25, #2224), from the same
  PLAN_STATE,     run: each goal's state and holder (GOAL_STATE), each trusted open plan's
  PROJECT_STATE   answer date, the plan replacing it, or its send-back (PLAN_STATE), and each
                  project head's state, its check issue, why a held one is held, the
                  product's active count under [agents] projects, and its overdue plans
                  (PROJECT_STATE), as ids, numbers, states, and dates; `shipmill status
                  --item` reads them, and `status --summary` and `queue` all but GOAL_STATE.
                  --item takes a goal id (G-3) too, which reads these rows, a hold, the
                  gate's pause, and the PLANS row naming the goal. An --item read of a number runs intake_state.py with
                  --projects alone, so no plan, goal, or retro is read, unless the item is
                  labelled goal-plan, goal-proposal, or opportunity, or --trusted-only is
                  given (#1831). An --open-items read carries PLAN_STATE and PROJECT_STATE
                  too (#2224), never GOAL_STATE (#1866)
  OPPORTUNITY_STATE  in an --item or --open-items read only (#2009, #2098), from the same
                  run: each accepted opportunity's state by the goal its accept names
                  (ACCEPTED_INTO with its goal id, GOAL_PROPOSED with its proposal's number,
                  GOAL_PROPOSAL_DUE, NEEDS_GOAL), its opener trusted as the PLANS row trusts
                  it (D-16); `shipmill status --item`, `status --summary`, and `queue` read an
                  accepted opportunity's condition from it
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
from github-issue-triage's `upstream_state.py <repo> --json`, run in the checkout with the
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
                  which shipmill queue and status --item read as a wait on that item; for a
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
<why>`. It goes with the full report alone, never --tier, --sweep, --host, --item, or
--open-items, and no other state script takes it: a read before a write stays fresh.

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
import datetime as dt
import functools
import hashlib
import importlib.util
import json
import os
import plistlib
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tomllib
import traceback
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from types import ModuleType
from typing import Any
from xml.parsers.expat import ExpatError

from shipmill import gh_call as gh_call_bridge
from shipmill import script_commands, thread_output
from shipmill.bundle import skills_dir
from shipmill.scripts import precheck
from shipmill.state import triage

SKILLS = skills_dir()
# the scripts the watch's reads name as their commands' programs, from the command table: each
# read runs its module in this process (in_process_read), starting no child (spec 148, #2879)
TRIAGE_STATE = SKILLS / script_commands.COMMANDS[script_commands.STATE]["triage"]
CHAINS = SKILLS / script_commands.COMMANDS[script_commands.SCRIPT]["chains"]
UPSTREAM_STATE = SKILLS / script_commands.COMMANDS[script_commands.STATE]["upstream"]
INTAKE_STATE = SKILLS / script_commands.COMMANDS[script_commands.STATE]["intake"]


def package_command(module: str) -> tuple[str, ...]:
    """A moved script's module (S-148-9) run in a child that imports the package this one is in,
    as TRENDS_COMMAND runs trends, so no module under src/shipmill names or runs a script"""
    boot = (
        "import runpy, sys; sys.path.append(sys.argv.pop(1)); "
        f"runpy.run_module({module!r}, run_name='__main__', alter_sys=True)"
    )
    return (sys.executable, "-P", "-c", boot, str(Path(__file__).resolve().parents[2]))


# shipmill.scripts.shipped (moved by S-148-9), run in a child that imports the package
SHIPPED_COMMAND = package_command("shipmill.scripts.shipped")
DIRECTION = Path("docs/product.md")  # the product's direction (spec 024), whose goals a plan serves
# intake_state.py's plan states (spec 028): the ones that make it exit 1, in its order, and the rest
# PLAN_DONE: spec 097; PLAN_HOLD_MET (a held plan's re-check) and PLAN_HELD, no action: spec 098
# PLAN_REPLACED (spec 106): an older open plan of a goal, its session closes it for the newer one
PLAN_ACTION = (
    "PLAN_DUE",
    "PLAN_MALFORMED",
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
# Spec 098: intake_state.py's held plans, `#N until <condition>`, read in an --item or
# --open-items read only (#2224)
PLAN_HELD = "PLAN_HELD"
HELD_UNTIL = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}|release|(?:[\w.-]+/[\w.-]+)?#[1-9][0-9]*", re.IGNORECASE)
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
# in an --item read (S-106-25) and, all but GOAL_STATE, an --open-items read (#2224) only:
# each goal's, plan's, and project head's state, read by `shipmill status --item` (its
# item_status.py), `status --summary`, and `queue`, from the same intake_state.py run
GOAL_STATE = "GOAL_STATE"
PLAN_STATE = "PLAN_STATE"
PROJECT_STATE = "PROJECT_STATE"
# #2009: an accepted opportunity's state by the goal its accept names (spec 106), in an --item
# or (#2098) --open-items read only, so `shipmill status --item` and `queue` read ACCEPTED_INTO
# and GOAL_PROPOSED alike, no PLANS action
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
TRUSTED_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
# triage_state.py's person's item under a closed parent (#1313), and what clears it
STALE_HANDOFF = "STALE_HANDOFF"
STALE_FIX = "close it or say why it still waits on the maintainer"
VETOED = "VETOED"  # triage_state.py's state and this script's row for an unanswered veto (spec 030)
BASE_RED = "BASE_RED"  # spec 079: the default branch read anything but GREEN by base_red.py
POLICY = Path(".github/shipmill.toml")
# a GitHub login, as a WITH_PERSON line's assignees name them: the row shows nothing else (D-16)
LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\[bot\])?$")
# The plugin's own plugin.json, three folders above scripts/: the repo's root in a checkout,
# the package's folder in the wheel, which force-includes it there (spec 031)
PLUGIN_JSON = SKILLS.parent / ".claude-plugin" / "plugin.json"
PLUGIN_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")  # X.Y.Z, matched whole (fullmatch)
# The latest release is the marketplace's: the ref its shipmill entry names on the default branch
MARKETPLACE_FILE = ".claude-plugin/marketplace.json"
RELEASE_REF = re.compile(r"^v\d+\.\d+\.\d+$")
READ_MARKETPLACE = [
    "gh",
    "api",
    "-H",
    "Accept: application/vnd.github.raw+json",
    f"repos/shipmill/shipmill/contents/{MARKETPLACE_FILE}",
]
# an app_id key anywhere in the config, bare or as agents.app_id: only [agents] has one
APP_ID_KEY = re.compile(r"^\s*(?:[\"']?agents[\"']?\s*\.\s*)?[\"']?app_id[\"']?\s*=", re.MULTILINE)


# triage_state.py's logic, for its needs-decision rule (one rule for issues and pull requests) and
# for the tiers' reads, called in process (S-148-7): the package's shipmill.state.triage
TRIAGE = triage
# S-127-3: read from triage_state.py's STATES, never kept by hand. TRIAGE_ACTION: its ACTION,
# the issue states a walk tier hands, which make it exit 1; BY_PULL_REQUEST: the action states
# this script hands by a row other than ISSUES (VETOED its own, and AGENT_DRAFT the pull
# request's own row, D-67, #914, the issue listed in ISSUES_OPEN)
ISSUE_ROW: str = TRIAGE.ISSUES_ROW
TRIAGE_ACTION = frozenset(r.name for r in TRIAGE.STATES if r.tier is not None)
BY_PULL_REQUEST = frozenset(r.name for r in TRIAGE.STATES if r.tier is not None and r.row != ISSUE_ROW)
# S-130-11: the open issues no row hands; tier 6 prints its BLOCKED candidates in one, no action
HELD_ISSUES = "ISSUES_OPEN"
# S-130-9: tier 6's row of the agents' issues in progress under [agents] wip, `#N ...`, no action
IN_PROGRESS_ISSUES = "ISSUES_IN_PROGRESS"
START_KINDS = frozenset({"blocker", "spec", "revert", "veto"})
HOLD_STATES = frozenset({"open", "closed", "merged"})
GATE_SESSION = "shipmill "  # shipmill gate names its sessions "shipmill <owner/repo> ..."
LAUNCH_AGENTS = Path.home() / "Library" / "LaunchAgents"
SHIPMILL_REPO = "shipmill/shipmill"  # where shipmill releases
PLUGIN = "shipmill@shipmill"  # the Claude Code plugin, in its marketplace
# the home folder's user skills: one named like a shipmill skill answers a prompt's /<name>
# in place of the plugin's /shipmill:<name> (#236)
USER_SKILLS = (Path(".claude/skills"), Path(".agents/skills"))
PLUGIN_CACHE = Path(".claude/plugins/cache") / PLUGIN.partition("@")[2]  # the plugin's own copies, by version
GATE_CHECKOUT = Path("tmp/shipmill-gate")  # where shipmill-setup put the gate's checkout before #1156
# #1156: where shipmill-setup puts it now, under the home folder, as <GATES>/<owner>/<name>:
# outside the repo, so a cleanup of the repo's tmp/ no longer deletes it
GATES = Path(".local/share/shipmill/gates")
# the gate log's decision lines: QUIET, LAUNCH, RUNNING, WAITING, UNCHANGED, HELD,
# HOOKS_FAILED, CLAUDE_AUTH, SESSION_DEAD, or an error (PYPI_WAIT too, from a release before D-164)
GATE_DECISION = re.compile(r"^(?:[A-Z][A-Z_]*|error): ")
# shipmill's spec 113: the UTC time `shipmill gate` starts each of its text lines with
GATE_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00 ")
SESSION_DEAD = "SESSION_DEAD: "  # the gate's last session ended dead and it starts another (#500)
AUTH_FIX = "claude auth login"  # shipmill's claude_auth.FIX
# shipmill's claude_token.rejected_fix: a dead session's fix when the gate uses a token file (spec 035)
TOKEN_FIX = re.compile(r"the token in (?P<path>.+) was not accepted; run claude setup-token and save it to (?P=path)")
# shipmill's claude_token.key_rejected_fix: and when it uses an API key file (spec 100, S-100-12)
KEY_FIX = re.compile(r"the key in (?P<path>.+) was not accepted; create a Console API key and save it to (?P=path)")
# shipmill's gate.no_github_fix: a dead session's fix when it never reached GitHub (S-095-9)
NO_GITHUB_WORDS = (
    "allow gh and uvx shipmill gh in the gate's allowlist and [agents.sandbox], or fix the GitHub token"
    " its sessions get; its calls are in "
)
NO_GITHUB_FIX = re.compile(re.escape(NO_GITHUB_WORDS) + r"\S+\.log")
VERSION_TAG = re.compile(r"^v\d+\.\d+")  # skips moving major tags such as v0
ACTION = {
    "BOT_FAILED",
    "BOT_STALLED",
    "BOT_PLAN_FAILED",
    "WORK_BRANCH_STALE",
    "NOT_PUBLISHED",
    "ISSUES",
    "PLANS",
    "OPERATE_FAILED",
    "UNHEALTHY",
    "PROMOTION_DUE",
    "INCIDENT_OPEN",
    "POSTMORTEM_DUE",
    "NEEDS_DECISION",
    "BRANCH_DELETE_OFF",
    "SHIPMILL_OUTDATED",
    "GATE_NO_APP",
    "DIRECTION_MISSING",
    "GATE_SESSIONS_DEAD",
    "GATE_CHECKOUT_MISSING",  # #1155: a gate job's WorkingDirectory is gone, a person adds it back
    "SKILL_SHADOWED",
    "PLUGIN_SHADOWING",
    "UPGRADE_PENDING",
    "DIRECTION_PENDING",
    "CHAIN_NO_GATE",
    "CHAIN_CYCLE",
    "CHAIN_UNREADABLE",
    "MILESTONE_OVERTAKEN",
    "MILESTONE_RELEASED",  # spec 068: a watch pass closes it, as it renames an overtaken one
    "UPSTREAM_DUE",
    "UPSTREAM_ASKED",
    "UPSTREAM_UNREADABLE",
    VETOED,
    "AGENT_DRAFT",  # D-67: the App's own draft with nothing open on it, a session marks it ready (#914)
    "LAND_DUE",  # spec 056: the land window's queue head, landed where [autonomy] land isn't observe
    # spec 070: an accepted opportunity's class waits on the maintainer's choice, never an agent's
    "CLASS_CONFLICT",
    "FIXED_DATE_AT_RISK",
    "FIXED_DATE_NO_DATE",
    "SPEC_DUE",  # spec 074: accepted opportunities the spec gate hasn't taken
    "FEEDBACK_DUE",  # spec 074: handed-over requests, report-only under [autonomy] intake = "observe"
    "DIRECTION_DUE",  # spec 110: a goal met for 4 weeks or stalled, its Direction proposal not yet open
    BASE_RED,  # spec 079: a red default branch, an agent's row by its reading and [autonomy] revert
}
# the states whose row needs an agent: --json marks each row's "agent" from this, and
# shipmill gate starts a session on those rows (SKILL.md's repair table says what it does)
AGENT = {
    "BOT_FAILED",
    "BOT_STALLED",
    "WORK_BRANCH_STALE",
    "NOT_PUBLISHED",
    "ISSUES",
    VETOED,
    "PLANS",
    "OPERATE_FAILED",
    "INCIDENT_OPEN",
    "UPGRADE_PENDING",
    "DIRECTION_PENDING",
    "UPSTREAM_DUE",
    "AGENT_DRAFT",
    "SPEC_DUE",
    "FEEDBACK_DUE",
    "DIRECTION_DUE",  # spec 110: a session opens each due goal's Direction proposal
}
# the states whose every row carries a fix, the one line that clears it (spec 011): every
# action, and the report-only rows a person still has to act on. PRS_OPEN carries one unless
# a gate lands pull requests ([autonomy] land act, land_fix); every other state's fix is None
# (MILESTONE_MISSING: spec 068's create, the maintainer's step, D-32)
FIXED = ACTION | {
    "HOLD",
    "UNTRUSTED",
    "UPSTREAM_UNTRUSTED",
    "PYPI_WAIT",
    "DEPLOYMENTS_FORBIDDEN",
    "MILESTONE_MISSING",
    "DRIFT",  # spec 078: the trends.py command that prints the whole drift report
}
FIX_INDENT = " " * 15  # the table's fix line starts under the subject column
RUN_ID = re.compile(r"/actions/runs/(\d+)(?:/|$)")  # a workflow run's URL names its id
HEAD_SHA = re.compile(r"[0-9a-f]{40}")  # a pull request's headRefOid (#546)
LEAD = ("INCIDENT_OPEN", "HOLD")  # the report starts with these, in this order
# the statuses of a run that hasn't finished: shipmill's github.ACTIVE_STATUSES, in its order
UNFINISHED = ("queued", "in_progress", "waiting", "pending", "requested")
ACTIVE = set(UNFINISHED)
# a release's work branch: shipmill's land.WORK_PREFIX and a version tag
WORK_BRANCH = re.compile(r"^refs/heads/(shipmill/v\d+\.\d+\S*)$")
HOLD_LABEL = "shipmill-hold"  # shipmill's autonomy.HOLD_LABEL
READY_LABEL = "shipmill-ready"  # shipmill's status.READY_LABEL: a pull request a person may merge
INCIDENT_LABEL = "incident"  # the default of [operate] incident_label
HEALTH_PREFIX = "shipmill health"  # starts the description of every status shipmill operate writes
OPERATE_SILENT = dt.timedelta(hours=1)  # a scheduled operate runs every 10 minutes
AUTONOMY = ("observe", "propose", "act")
RELEASE_TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?(?:\.dev(\d+))?")  # shipmill's version.PATTERN
PRE_RANK = {"a": 1, "b": 2, "rc": 3}
POSTMORTEMS = "docs/postmortems"  # one file per incident, named in an "Incident: owner/repo#N" line
SYMLINK_MODE = 0o120000  # a tree entry's git mode for a symlink, whose blob text is its target, not the file
# "Incident: owner/repo#N", the issue's URL, or "#N" for the repo itself; one per line
POSTMORTEM_NAMES = re.compile(
    r"^Incident:[ \t]*(?:https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)|([\w.-]+/[\w.-]+)?#(\d+))[ \t]*$",
    re.MULTILINE,
)
POSTMORTEM_REASONS = {None, "", "COMPLETED"}  # closed as done; "" or None on issues closed before GitHub kept a reason
ISSUE_LIMIT = 1000  # per label or search; no repo has that many holds, incidents, or proposals
PROPOSAL_LABEL = "shipmill-proposal"  # shipmill's github.PROPOSAL_LABEL
PROPOSAL_SEARCH = 'in:title "Ready to"'  # proposals opened before the label; the marker in the body decides
PROPOSAL = re.compile(r"<!-- shipmill:propose deploy=(?P<env>\S+) -->")  # shipmill's operate.deploy_marker
PROPOSED_TAG = re.compile(r"<!-- shipmill:tag=(?P<tag>\S+) -->")
# a notice's first line, as shipped.py wrote it before D-69 (spec 021); none is posted since #921
AVAILABLE = re.compile(r"^<!-- shipmill:available: (\S+) (\S+) -->\s*$")
COMMENT_ID = re.compile(r"#issuecomment-(\d+)$")  # an issue comment's URL names its id
GHOST = "ghost"  # the login GitHub shows for every deleted account
ENV_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")  # shipmill's environments._NAME
# uv's resolution error for a pinned shipmill its index doesn't list: PyPI doesn't serve the
# release yet, or uv's cached index (kept up to 10 minutes) predates the upload (#597). Read
# with the stderr's whitespace collapsed, since uv wraps it; any other failure never matches
NO_VERSION = re.compile(
    r"No solution found when resolving tool dependencies: \S+ Because there is no version of"
    r" shipmill==(\d+\.\d+\.\d+) and you require shipmill==\1, we can conclude that your requirements"
    r" are unsatisfiable"
)
PINNED = re.compile(r"shipmill==(\d+\.\d+\.\d+)")  # the second word of the pinned uvx form, whole
# a config upgrade's issue (spec 014): triage_state.py's label and first-line marker, one
# definition for the watch and for the trust filter that lets the release workflow's in (D-30)
UPGRADE_LABEL: str = TRIAGE.UPGRADE_LABEL
UPGRADE_LATER_LABEL = "shipmill-upgrade-later"  # shipmill's github.UPGRADE_LATER_LABEL: answered "not now"
UPGRADE_BRANCH = "shipmill/upgrade-"  # an upgrade pull request's head: this and the upgrade's id
# shipmill's question for a missing direction (spec 034): triage_state.py's label, marker, and
# rule (direction_issue), one definition for the watch and for triage
DIRECTION_LABEL: str = TRIAGE.DIRECTION_LABEL
DIRECTION_BRANCH = "shipmill/direction"  # the head of the pull request adding docs/product.md
# a refused direction is the maintainer's to repair (D-34): the fix names the check, nothing else
DIRECTION_REPAIR = f"fix {DIRECTION.as_posix()}, then run shipmill product check"
# git cat-file -e's error for a path its ref lacks (LC_ALL=C); any other failure is a failure
GIT_ABSENT = re.compile(r"^fatal: path '[^']*' (?:does not exist|exists on disk, but not) in '")
OPERATE_USES = re.compile(
    r"^\s*(?:-\s*)?uses:\s*[\"']?(?:[\w.-]+/[\w.-]+/\.github/workflows/operate\.ya?ml@|\./\.github/workflows/operate\.ya?ml)",
    re.MULTILINE,
)


class Refused(SystemExit):
    """Bad input: the message goes to stderr, and the watch exits 2"""

    def __init__(self, message: str) -> None:
        super().__init__(2)
        self.message = message

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True)
class Hold:
    """One hold of a start record (spec 130, S-130-11), as triage_state.py --json gives it"""

    kind: str
    on: str
    state: str
    until: str | None
    vetoed: str | None
    pr: str | None

    def json(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "on": self.on,
            "state": self.state,
            "until": self.until,
            "vetoed": self.vetoed,
            "pr": self.pr,
        }


@dataclass(frozen=True)
class Start:
    """A candidate's start record (spec 130, S-130-11): the state it reads without its holds, and
    each hold"""

    unheld: str
    holds: tuple[Hold, ...]

    def json(self) -> dict[str, Any]:
        return {"unheld": self.unheld, "holds": [h.json() for h in self.holds]}


@dataclass(frozen=True)
class Row:
    """One finding. fix is the one line that clears it, built from trusted values only (the
    repo, numbers, run ids, tags, paths, config keys), never an issue's or a pull request's
    text (D-16); a FIXED state without one is a programming error. heads, on a PRS_OPEN row
    only, is each listed pull request's head SHA by number: in --json only, so the gate sees
    a push to one (#546). report_only, on a FEEDBACK_DUE row only, marks one read under
    [autonomy] intake = "observe" (spec 074): no action and no agent's, and in no --tier or
    --sweep read. expedite marks a row of tier 3 or 6 naming only an expedite outcome's
    issues or the pull requests closing one (S-070-3): in --json only, as "expedite": true, so
    the gate's walk takes it before the tier's standard rows; a row without it prints no key.
    needs_agent, on a BASE_RED row only, is its own verdict that it needs an agent (S-079-6):
    the state alone doesn't say, so BASE_RED is in no AGENT set. impact, on an ISSUES row of a
    read that ran the chain walk only (spec 086), is (number, held) for each of its issues
    that holds 1 or more, most held first: in --json only, as "impact"; None prints no key.
    start, on a tier 6 ISSUES or ISSUES_OPEN row only, is (number, Start) for each of its
    issues that is a candidate for build work (spec 130, S-130-11): in --json only, as "start"
    by number; () prints no key"""

    state: str
    subject: str
    detail: str
    fix: str | None = None
    heads: tuple[tuple[int, str], ...] = ()
    report_only: bool = False
    expedite: bool = False
    needs_agent: bool = False
    impact: tuple[tuple[int, int], ...] | None = None
    start: tuple[tuple[int, Start], ...] = ()

    def __post_init__(self) -> None:
        if self.impact is not None and self.state != "ISSUES":
            raise ValueError(f"only an ISSUES row has impact, not {self.state}")
        if self.start and self.state not in ("ISSUES", HELD_ISSUES):
            raise ValueError(f"only an ISSUES or {HELD_ISSUES} row has start records, not {self.state}")
        if self.state in FIXED and not self.fix:
            raise ValueError(f"a {self.state} row needs a fix: {self.subject} {self.detail}")
        if self.needs_agent and self.state != BASE_RED:
            raise ValueError(f"only a {BASE_RED} row says itself whether it needs an agent, not {self.state}")
        if self.heads and self.state != "PRS_OPEN":
            raise ValueError(f"only a PRS_OPEN row has heads, not {self.state}")
        if self.report_only and self.state != "FEEDBACK_DUE":
            raise ValueError(f"only a FEEDBACK_DUE row is report-only by its level, not {self.state}")
        if self.expedite and self.state not in EXPEDITABLE:
            raise ValueError(f"a {self.state} row is never expedite")

    @property
    def action(self) -> bool:
        """Whether the row needs action, so the watch exits 1"""
        return self.state in ACTION and not self.report_only

    @property
    def agent(self) -> bool:
        """Whether the row needs an agent: --json's "agent", and the gate's Finding.agent"""
        return (self.state in AGENT and not self.report_only) or self.needs_agent

    def text(self) -> str:
        return row_text(self.state, self.subject, self.detail, self.fix)

    def json(self) -> dict[str, Any]:
        found: dict[str, Any] = {
            "state": self.state,
            "subject": self.subject,
            "detail": self.detail,
            "agent": self.agent,
            "fix": self.fix,
        }
        if self.heads:
            found["heads"] = {str(number): sha for number, sha in self.heads}
        if self.expedite:
            found["expedite"] = True
        if self.impact is not None:
            found["impact"] = [[number, held] for number, held in self.impact]
        if self.start:
            found["start"] = {str(number): record.json() for number, record in self.start}
        return found


def row_text(state: str, subject: str, detail: str, fix: str | None) -> str:
    """A row as the table prints it: its fix on a line of its own, unless the detail ends with it"""
    line = f"{state:<14} {subject:<16} {detail}"
    if fix is None or detail.endswith(fix):
        return line
    return f"{line}\n{FIX_INDENT}fix: {fix}"


def plugin_version(path: Path = PLUGIN_JSON) -> str:
    """The version in the plugin's plugin.json, X.Y.Z: the CLI release the plugin pins (spec
    031, D-43). A missing file, one that isn't JSON, or another version is refused, naming it"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Refused(f"error: {path} is missing: the plugin's version names the shipmill it runs") from None
    except json.JSONDecodeError as exc:
        raise Refused(f"error: {path} is not JSON: {exc}") from None
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or PLUGIN_VERSION.fullmatch(version) is None:
        raise Refused(f"error: {path}: version must be X.Y.Z, got {version!r}")
    return version


def shipmill_cli(tool: str | None = None, path: Path = PLUGIN_JSON) -> list[str]:
    """How a skill script runs the CLI: `uvx shipmill==<the plugin's version>` from PyPI, the
    release the skills were written against (spec 031); `uvx --from <tool> shipmill` when a
    person passes --tool"""
    if tool is not None:
        return ["uvx", "--from", tool, "shipmill"]
    return ["uvx", f"shipmill=={plugin_version(path)}"]


def marketplace_release(text: str) -> str:
    """The latest release's tag: the ref of the marketplace entry named shipmill, from the text
    of shipmill/shipmill's .claude-plugin/marketplace.json. An entry whose source isn't a
    github object with a ref vX.Y.Z is refused, naming the file and the entry (S-031-2)"""
    where = f"{SHIPMILL_REPO}:{MARKETPLACE_FILE}"
    name = PLUGIN.partition("@")[0]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: {where} is not JSON: {exc}") from None
    plugins = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(plugins, list):
        raise Refused(f"error: {where} has no plugins list")
    found = [p for p in plugins if isinstance(p, dict) and p.get("name") == name]
    if len(found) != 1:
        raise Refused(f"error: {where} lists the plugin {name!r} {len(found)} times, want exactly 1")
    source = found[0].get("source")
    ref = source.get("ref") if isinstance(source, dict) and source.get("source") == "github" else None
    if not isinstance(ref, str) or not RELEASE_REF.match(ref):
        raise Refused(
            f"error: {where}: the plugins entry {name!r} has source {json.dumps(source)},"
            ' not {"source": "github", "repo": ..., "ref": "vX.Y.Z"}'
        )
    return ref


def rerun_fix(repo: str, url: str) -> str:
    """The rerun of a failed run's failed jobs, the id read from the run's URL"""
    found = RUN_ID.search(url)
    if found is None:
        raise Refused(f"error: {url!r} is not a workflow run's URL")
    return f"gh run rerun {found.group(1)} --failed -R {repo}"


def skill_fix(skill: str, repo: str) -> str:
    return f"/shipmill:{skill} {repo}"


@dataclass(frozen=True)
class Run:
    status: str
    conclusion: str
    created: dt.datetime
    url: str


@dataclass(frozen=True)
class ActiveRun:
    """A workflow run of any workflow, as the RUNS_ACTIVE row shows it"""

    workflow: str
    status: str
    event: str
    branch: str
    created: dt.datetime
    url: str
    id: int


@dataclass(frozen=True)
class Job:
    """A job of an active run, as its RUNS_ACTIVE row names it (#1014)"""

    name: str
    status: str
    started: dt.datetime | None


@dataclass(frozen=True)
class Tag:
    name: str
    created: dt.datetime


def gh_call_module() -> ModuleType:
    """gh_call.py's logic: the module registered as shipmill_gh_call, which is the package's
    shipmill.scripts.gh_call (S-148-4), loading no file"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    return gh_call_bridge.module()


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
    called = in_process_read(cmd, cwd, given)
    if called is not None:
        return called
    return subprocess.run(
        cmd, cwd=cwd, env=None if given is None else dict(given), capture_output=True, text=True, check=False
    )


def run(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    return checked(cmd, gh_call.run(cmd, cwd, env))


def capture(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    called = in_process_read(cmd, None, gh_call.placed(None))
    if called is not None:
        return called
    proc: subprocess.CompletedProcess[str] = gh_call.run(cmd)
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
        upstream = importlib.import_module("shipmill.state.upstream")
        return main_in_process(UPSTREAM_STATE.name, functools.partial(upstream.main, here=cwd), rest)
    if program == [sys.executable, str(INTAKE_STATE)]:
        intake = importlib.import_module("shipmill.state.intake")
        proc: subprocess.CompletedProcess[str] = intake.in_process(rest, cwd, env)
        return proc
    return None


def checked(cmd: list[str], proc: subprocess.CompletedProcess[str]) -> str:
    """The command's output; a failed command stops the watch (exit 2)"""
    if proc.returncode != 0:
        sys.stderr.write(f"error: {shown_command(cmd)}: {proc.stderr.strip()}\n")
        raise SystemExit(2)
    return proc.stdout


SHOWN_LIMIT = 200  # characters of a failed command an error line shows, its endpoint always whole
GH_VALUES = (*GH_FIELDS, "-H", "--header")  # gh flags whose value a body or a header carries


def shown_command(cmd: Sequence[str]) -> str:
    """#853: a failed command as its error line names it, shlex-joined, so a gh api read names
    its endpoint. A gh field's or header's value is left out (`-f query=...`, `-H Accept:...`),
    since a request body or a header can carry a token; past SHOWN_LIMIT characters the words
    after the endpoint (gh api's first positional word, else the third word) are cut, a whole
    word at a time, and the line ends `...`"""
    words = [shlex.quote(w) for w in (hidden_values(cmd) if list(cmd[:1]) == ["gh"] else list(cmd))]
    endpoint = min(2, len(words) - 1)
    if list(cmd[:1]) == ["gh"] and list(cmd[1:2]) == ["api"]:
        at = 2
        while at < len(cmd) and cmd[at].startswith("-"):
            at += 2 if cmd[at] in (*GH_VALUES, "-X", "--method", "-q", "--jq", "-t", "--template") else 1
        endpoint = min(at, len(words) - 1)
    kept = words[: endpoint + 1]
    for word in words[endpoint + 1 :]:
        if len(" ".join([*kept, word])) > SHOWN_LIMIT:
            return f"{' '.join(kept)} ..."
        kept.append(word)
    return " ".join(kept)


def hidden_values(cmd: Sequence[str]) -> list[str]:
    """A gh command's words with each field's and header's value replaced by `...`, keeping a
    field's key and a header's name"""

    def hide(value: str) -> str:
        # kept up to the first `=` or `:`, whichever comes first: a header's value may hold an `=`
        cuts = [at for at in (value.find("="), value.find(":")) if at >= 0]
        return f"{value[: min(cuts) + 1]}..." if cuts else "..."

    words: list[str] = []
    for at, word in enumerate(cmd):
        if at and cmd[at - 1] in GH_VALUES:
            words.append(hide(word))
        elif word.startswith("--") and word.partition("=")[0] in GH_VALUES and "=" in word:
            words.append(f"{word.partition('=')[0]}={hide(word.partition('=')[2])}")
        elif word[:2] in ("-f", "-F", "-H") and len(word) > 2:
            words.append(word[:2] + hide(word[2:]))
        else:
            words.append(word)
    return words


class PypiWait(Exception):
    """The pinned shipmill isn't on PyPI as uv sees it, even with its index refreshed (#597)"""

    def __init__(self, version: str) -> None:
        super().__init__(version)
        self.version = version


def no_version(text: str) -> str | None:
    """The version uv's "no version of shipmill==<v>" resolution error names in text, else None"""
    found = NO_VERSION.search(" ".join(text.split()))
    return found.group(1) if found else None


def unserved(cmd: Sequence[str], proc: subprocess.CompletedProcess[str]) -> str | None:
    """The version when cmd runs the pinned CLI, `uvx shipmill==<v> ...` (never --tool's `uvx
    --from`), and failed on uv's "no version" error for that very version; None otherwise"""
    pinned = PINNED.fullmatch(cmd[1]) if proc.returncode != 0 and len(cmd) > 1 and cmd[0] == "uvx" else None
    if pinned is None or no_version(proc.stderr) != pinned.group(1):
        return None
    return pinned.group(1)


def pinned(
    cmd: list[str], execute: Callable[[list[str]], subprocess.CompletedProcess[str]]
) -> subprocess.CompletedProcess[str]:
    """The pinned CLI's result, run once more as `uvx --refresh-package shipmill ...` when uv
    found no such version, since its cached index may predate the upload (#597)"""
    proc = execute(cmd)
    if unserved(cmd, proc) is None:
        return proc
    return execute([cmd[0], "--refresh-package", "shipmill", *cmd[1:]])


def pinned_run(cmd: list[str], execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture) -> str:
    """run for the CLI: its output; PyPI's wait, retried, raises PypiWait; any other failure
    stops the watch (exit 2)"""
    proc = pinned(cmd, execute)
    version = unserved(cmd, proc)
    if version is not None:
        raise PypiWait(version)
    return checked(cmd, proc)


def pypi_wait_row(version: str, what: str) -> Row:
    """PYPI_WAIT: the reads the pinned CLI owed this pass, in place of their rows (#597). Report
    only, never an agent's: the next pass reads them once PyPI serves the release. The fix is
    doctor's and status's for a version PyPI doesn't serve, the release's publish.yml run"""
    tag = f"v{version}"
    fix = (
        f"check the publish.yml run for {tag}: gh run list --repo {SHIPMILL_REPO} --workflow publish.yml;"
        f" if none passed, publish it: gh workflow run publish.yml --repo {SHIPMILL_REPO} -f tag={tag}"
    )
    return Row("PYPI_WAIT", f"shipmill=={version}", f"waits for PyPI; not read: {what}", fix)


def merged_waits(rows: list[Row]) -> list[Row]:
    """The rows with one PYPI_WAIT row per version, where its first stood, naming every read"""
    waits: dict[str, list[str]] = {}
    for row in rows:
        if row.state == "PYPI_WAIT":
            waits.setdefault(row.subject, []).append(row.detail.partition("; not read: ")[2])
    merged = []
    for row in rows:
        if row.state != "PYPI_WAIT":
            merged.append(row)
        elif row.subject in waits:
            merged.append(pypi_wait_row(row.subject.partition("==")[2], ", ".join(waits.pop(row.subject))))
    return merged


def parse_time(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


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
    if policy is None:
        return None
    workflows = repo_dir / ".github" / "workflows"
    caller = workflows / "release.yml"
    if caller.is_file() and re.search(r"shipmill|release-lanes|\./\.github/workflows/prepare\.yml", caller.read_text()):
        return "release.yml", True
    if (workflows / "release-bot.yml").is_file():
        return "release-bot.yml", False
    if releases_off(repo_dir, policy):
        return None
    raise Refused(f"error: {policy} exists but neither release.yml nor release-bot.yml calls a bot")


def releases_off(repo_dir: Path, policy: Path) -> bool:
    """Whether the config's top-level mode is "off", read as shipmill reads it, with tomllib"""
    text = (repo_dir / policy).read_text(encoding="utf-8")
    try:
        return tomllib.loads(text).get("mode") == "off"
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None


def release_mode_310(text: str) -> str | None:
    """mode on Python 3.10: the plain string before the first table, so never [agents]' mode;
    None without one, which reads as releases on"""
    return toml_string(toml_tables(text).get("", ""), "mode")


@dataclass(frozen=True)
class Due:
    """A release the shipmill planner would cut now: its reason and the lane it names"""

    reason: str
    lane: str


def failed_run(runs: list[Run]) -> Run | None:
    """The newest finished run, newest first, when it failed; a cancelled run is skipped: a
    newer push cancels the settle wait on purpose"""
    finished = [r for r in runs if r.status == "completed" and r.conclusion != "cancelled"]
    return finished[0] if finished and finished[0].conclusion not in {"success", "skipped"} else None


def bot_rows(
    runs: list[Run], due: Due | None, now: dt.datetime, grace: dt.timedelta, name: str, repo: str
) -> list[Row]:
    """Classify the bot from its recent runs, newest first, and a planned due release"""
    rows = []
    failed = failed_run(runs)
    if failed is not None:
        rows.append(Row("BOT_FAILED", name, f"{failed.conclusion}: {failed.url}", rerun_fix(repo, failed.url)))
    if due is not None:
        active = any(r.status in ACTIVE for r in runs)
        recent = bool(runs) and now - runs[0].created < grace
        if not active and not recent:
            start = f"gh workflow run {name} -R {repo} -f lane={due.lane} -f dry-run=false"
            rows.append(Row("BOT_STALLED", name, f"due and not running: {due.reason}", start))
    return rows or [Row("BOT_OK", name, "")]


def work_branch_rows(branches: dict[str, str], runs: list[Run], workflow: str, repo: str) -> list[Row]:
    """Each work branch on origin (name to commit) while none of the workflow's unfinished
    runs (fetch_unfinished) is queued or in progress: no run owns it, so it stops every
    later run. Its fix is the watch's repair, which checks the owners again before it
    deletes the branch: never a bare delete"""
    if any(r.status in ACTIVE for r in runs):
        return []
    return [
        Row(
            "WORK_BRANCH_STALE",
            name,
            f"at {sha[:12]}, and no run of {workflow} is queued or in progress",
            skill_fix("github-ship-watch", repo),
        )
        for name, sha in sorted(branches.items())
    ]


def work_branches(repo_dir: Path) -> dict[str, str]:
    """The shipmill/v* work branches on origin, asked of origin itself, with their commits"""
    found = {}
    for line in run(["git", "ls-remote", "--heads", "origin"], cwd=repo_dir).splitlines():
        sha, _, ref = line.partition("\t")
        match = WORK_BRANCH.match(ref)
        if match:
            found[match.group(1)] = sha
    return found


def fetch_runs(repo: str, workflow: str) -> list[Run]:
    out = run(
        ["gh", "run", "list", "-R", repo, "-w", workflow, "-L", "10", "--json", "status,conclusion,createdAt,url"]
    )
    return [Run(r["status"], r["conclusion"] or "", parse_time(r["createdAt"]), r["url"]) for r in json.loads(out)]


def fetch_unfinished(
    repo: str, workflow: str, execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture
) -> list[Run]:
    """The workflow's runs that haven't finished, newest first, asked of GitHub by status as
    prepare's active_runs does, however many newer runs have finished. A failed query stops
    the watch: it must never read as no owner, which deletes a branch"""
    found = {}
    # in_progress is asked again last: a run approved after the first in_progress query and
    # before the waiting one would otherwise be in neither list
    for status in (*UNFINISHED, "in_progress"):
        cmd = ["gh", "run", "list", "-R", repo, "-w", workflow, "-s", status, "-L", "100"]
        cmd += ["--json", "status,conclusion,createdAt,url"]
        listed = json.loads(checked(cmd, execute(cmd)))
        if not isinstance(listed, list):
            raise Refused(f"error: gh run list -s {status} printed {type(listed).__name__}, not a JSON array")
        for r in listed:
            found[r["url"]] = Run(r["status"], r["conclusion"] or "", parse_time(r["createdAt"]), r["url"])
    return sorted(found.values(), key=lambda r: r.created, reverse=True)


class PlanFailed(Exception):
    """`shipmill plan` itself refused the default branch: its last stderr line, its `shipmill: `
    error"""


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


def plan_failed_row(failed: PlanFailed, workflow: str, repo_dir: Path, branch: str, tool: str | None) -> Row:
    """The plan's failure as the bot's row: its error line, and the same plan run in the
    checkout, which shows the error once the checkout is at origin's default branch"""
    checkout = shlex.quote(str(repo_dir))
    plan = f"{shlex.join(shipmill_cli(tool))} --repo {checkout} plan --event schedule --dry-run"
    return Row("BOT_PLAN_FAILED", workflow, f"shipmill plan failed: {failed}", f"on an up-to-date {branch}: {plan}")


def bot_plan(
    repo: str, repo_dir: Path, policy: Path, branch: str, tool: str | None, workflow: str, execute: Spawn = spawn
) -> tuple[Due | None, list[Row]]:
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


def milestone_lanes_310(text: str, policy: Path) -> bool:
    """milestone_lanes on Python 3.10: plain [lanes.<name>] tables, each with milestone = true
    or false; any other form of [lanes] is refused rather than misread"""
    unreadable = Refused(
        f"error: {policy}: can't read [lanes] on Python 3.10: use 3.11+ or plain [lanes.<name>] tables"
    )
    tables = toml_tables(text)
    if not blank(tables.get("lanes", "")) or re.search(
        r"^\s*[\"']?lanes[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE
    ):
        raise unreadable
    found = False
    for name, body in tables.items():
        if name.split(".")[0] != "lanes" or len(name.split(".")) != 2:
            continue
        for line in body.splitlines():
            if not re.match(r"^\s*[\"']?milestone[\"']?\s*=", line):
                continue
            value = re.match(r"^\s*[\"']?milestone[\"']?\s*=\s*(true|false)\s*(?:#.*)?$", line)
            if value is None:
                raise unreadable
            found = found or value.group(1) == "true"
    return found


MILESTONE_STATES = ("MILESTONE_WAITING", "MILESTONE_OVERTAKEN", "MILESTONE_RELEASED", "MILESTONE_MISSING")


def milestone_rows(text: str) -> list[Row]:
    """`shipmill milestones --json`'s rows (#475, spec 022): MILESTONE_WAITING, report only,
    and MILESTONE_OVERTAKEN, an action whose fix is the rename; spec 068's MILESTONE_RELEASED,
    an action whose fix is the close, and MILESTONE_MISSING, reported with the create, the
    maintainer's (D-32). Anything else it prints stops
    the watch (exit 2); a read the planner failed goes to stderr as a warning, with no row,
    since the release's own plan reports its errors as BOT_PLAN_FAILED"""
    try:
        report = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: shipmill milestones --json printed no JSON: {exc}") from None
    if not isinstance(report, dict) or not {"milestones", "error"} <= set(report):
        raise Refused(f"error: shipmill milestones --json printed {text[:200]!r}, not milestones and an error")
    found, error = report["milestones"], report["error"]
    if not isinstance(found, list) or not (error is None or isinstance(error, str) and error):
        raise Refused(f"error: shipmill milestones --json printed {text[:200]!r}, not milestones and an error")
    if error is not None and found:
        raise Refused(f"error: shipmill milestones --json printed rows and an error: {text[:200]!r}")
    if error is not None:
        sys.stderr.write(f"warning: shipmill milestones: not read: {' '.join(error.split())}\n")
    rows = []
    for item in found:
        if not isinstance(item, dict) or not milestone_item(item):
            raise Refused(f"error: shipmill milestones --json printed a malformed row: {item!r}")
        rows.append(Row(item["state"], item["milestone"], item["detail"], item["fix"]))
    return rows


def milestone_item(item: dict[str, Any]) -> bool:
    """A well-formed row: a waiting one names no number, version, or fix; an overtaken one its
    milestone's number, the version next, and the rename; a released one its number and the
    close, no version; a missing one no number, and the version next, its subject, and the
    create"""
    texts = all(isinstance(item.get(k), str) and item[k] for k in ("milestone", "detail"))
    state = item.get("state")
    if not texts or state not in MILESTONE_STATES:
        return False
    if state == "MILESTONE_WAITING":
        return all(item.get(k) is None for k in ("number", "next", "fix"))
    number = item.get("number")
    numbered = isinstance(number, int) and not isinstance(number, bool) and number > 0
    fixed = isinstance(item.get("fix"), str) and bool(item["fix"])
    following = isinstance(item.get("next"), str) and bool(item["next"])
    if state == "MILESTONE_RELEASED":
        return numbered and fixed and item.get("next") is None
    if state == "MILESTONE_MISSING":
        return number is None and fixed and following and item["next"] == item["milestone"]
    return numbered and fixed and following


def milestones(
    repo_dir: Path, policy: Path, tool: str | None, execute: Callable[[list[str]], str] = pinned_run
) -> list[Row]:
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


def version_tags(repo_dir: Path) -> list[Tag]:
    out = run(
        [
            "git",
            "for-each-ref",
            "--sort=-creatordate",
            "--format=%(refname:short)%00%(creatordate:iso-strict)",
            "refs/tags",
        ],
        cwd=repo_dir,
    )
    tags = []
    for line in out.splitlines():
        name, _, created = line.partition("\x00")
        if VERSION_TAG.match(name):
            tags.append(Tag(name, parse_time(created)))
    return tags


def package_name(repo_dir: Path) -> str | None:
    pyproject = repo_dir / "pyproject.toml"
    if not pyproject.is_file():
        return None
    project = re.search(r"^\[project\]\s*$(.*?)(?=^\[|\Z)", pyproject.read_text(), re.MULTILINE | re.DOTALL)
    name = re.search(r'^name\s*=\s*"([^"]+)"', project.group(1), re.MULTILINE) if project else None
    return name.group(1) if name else None


def pypi_json(path: str) -> Any:
    """PyPI's JSON for a project or a project/version, or None when PyPI hasn't it (404);
    any other failure stops the watch (exit 2)"""
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{path}/json", timeout=20) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        sys.stderr.write(f"error: PyPI {path}: HTTP {exc.code}\n")
        raise SystemExit(2) from exc
    except urllib.error.URLError as exc:
        sys.stderr.write(f"error: PyPI {path}: {exc.reason}\n")
        raise SystemExit(2) from exc


def on_pypi(path: str) -> bool:
    return pypi_json(path) is not None


def first_upload(project: object, package: str) -> dt.datetime | None:
    """The earliest upload time across every file of every release in a project's PyPI
    JSON; None when PyPI holds no file of it. A malformed answer stops the watch"""
    releases = project.get("releases") if isinstance(project, dict) else None
    if not isinstance(releases, dict):
        raise Refused(f"error: PyPI {package}: the project JSON has no releases table")
    times = []
    for version, files in releases.items():
        if not isinstance(files, list):
            raise Refused(f"error: PyPI {package}: release {version} lists no files")
        for file in files:
            uploaded = file.get("upload_time_iso_8601") if isinstance(file, dict) else None
            if not isinstance(uploaded, str):
                raise Refused(f"error: PyPI {package}: a file of {version} has no upload_time_iso_8601")
            times.append(parse_time(uploaded))
    return min(times) if times else None


def publish_row(
    tag: Tag,
    package: str | None,
    listed: bool | None,
    now: dt.datetime,
    grace: dt.timedelta,
    first: dt.datetime | None = None,
    *,
    repo: str,
    runs_on: Callable[[str], list[Run]],
) -> Row:
    """A version tag against PyPI; first is the package's earliest upload there, and a tag
    created before it was cut before the repo published, so its absence needs no repair.
    runs_on reads the runs on a tag, newest first, only for a NOT_PUBLISHED row's fix"""
    if package is None or listed is None:
        return Row("NO_REGISTRY", tag.name, "")
    if listed:
        return Row("PUBLISHED", tag.name, f"{package} {tag.name[1:]} on PyPI")
    if first is not None and tag.created < first:
        return Row("PREDATES_PUBLISH", tag.name, f"{package} {tag.name[1:]} tagged before the first PyPI upload")
    if now - tag.created < grace:
        return Row("PUBLISHING", tag.name, f"tagged {int((now - tag.created).total_seconds() // 60)} min ago")
    fix = publish_fix(repo, tag.name, runs_on(tag.name))
    return Row("NOT_PUBLISHED", tag.name, f"{package} {tag.name[1:]} missing from PyPI", fix)


def publish_fix(repo: str, tag: str, runs: list[Run]) -> str:
    """The rerun of the newest finished run on the tag when it failed; else where to look"""
    failed = failed_run(runs)
    if failed is not None:
        return rerun_fix(repo, failed.url)
    return f"find the publish run for {tag}: gh run list -R {repo} --branch {tag}"


def fetch_tag_runs(repo: str, tag: str) -> list[Run]:
    """The workflow runs a tag started, newest first"""
    out = run(
        ["gh", "run", "list", "-R", repo, "--branch", tag, "-L", "20", "--json", "status,conclusion,createdAt,url"]
    )
    found = [Run(r["status"], r["conclusion"] or "", parse_time(r["createdAt"]), r["url"]) for r in json.loads(out)]
    return sorted(found, key=lambda r: r.created, reverse=True)


def fixed_issues(repo: str, repo_dir: Path, prev: str, tag: str, env: dict[str, str] | None = None) -> list[int]:
    """The closed issues the release fixed, from shipped.py --json, which reads and never
    posts (D-69); ``env`` is the process environment it runs in"""
    out = run([*SHIPPED_COMMAND, repo, prev, tag, "--repo-dir", str(repo_dir), "--json"], env=env)
    found = []
    for line in out.splitlines():
        record = json.loads(line)
        number = record.get("number") if isinstance(record, dict) else None
        if not isinstance(number, int) or isinstance(number, bool):
            raise Refused(f"error: shipped.py printed {line!r}, a record without an issue number")
        found.append(number)
    return found


# -- the requester's answer (spec 021) -----------------------------------------------------


@dataclass(frozen=True)
class Notice:
    """An issue's newest pre-release notice, and what its requester (the issue's author) did
    after it: the comments they wrote, and whether anyone reacted 👍 or 👎 to it at all"""

    number: int
    tag: str
    url: str  # the notice comment's, ending #issuecomment-<id>
    requester: str
    voted: bool  # a 👎 by anyone: only then are its reactions read
    after: tuple[str, ...]  # the URLs of the requester's comments after the notice, oldest first


@dataclass(frozen=True)
class Reaction:
    login: str
    content: str  # the REST API's: +1, -1, laugh, ...
    created: dt.datetime


def pre_release(tag: str) -> bool:
    """A dev, a, b, or rc release tag, whose notice asks the requester to answer"""
    key = version_key(tag)
    return key is not None and (key[3] < 4 or key[5] != 2**62)


def pre_release_notice(number: int, view: dict[str, Any]) -> Notice | None:
    """The issue's newest pre-release notice, from `gh issue view --json author,comments`;
    None without one, or when the author is a bot or a deleted account: a requester is a
    person, compared by login exactly (gh names an App author app/<slug>, its comments <slug>)"""
    author = view.get("author") or {}
    login = author.get("login")
    if not isinstance(login, str) or not login or author.get("is_bot") or login == GHOST:
        return None
    comments = view["comments"]
    found = None
    for at, comment in enumerate(comments):
        marker = AVAILABLE.match(comment["body"].partition("\n")[0])
        # anyone can write a marker: one whose tag is no pre-release tag is no notice, so its
        # text never reaches the row (D-16)
        if marker is not None and marker.group(1) == "pre-release" and pre_release(marker.group(2)):
            found = at, marker.group(2)
    if found is None:
        return None
    at, tag = found
    notice = comments[at]
    after = tuple(
        c["url"]
        for c in comments[at + 1 :]
        if (c.get("author") or {}).get("login") == login and AVAILABLE.match(c["body"].partition("\n")[0]) is None
    )
    groups = {g["content"] for g in notice.get("reactionGroups") or [] if g["users"]["totalCount"] > 0}
    return Notice(number, tag, notice["url"], login, "THUMBS_DOWN" in groups, after)


def requester_rows(notice: Notice, reactions: list[Reaction], now: dt.datetime) -> list[Row]:
    """REQUESTER_REPORT when the requester commented after the notice or reacted 👎 (S-021-7).
    Anyone else's reaction or comment is triage's, as before; the row is reported only, and
    nothing follows from it by itself. A 👍 gives no row: D-69 retired REQUESTER_CONFIRMED"""
    mine = sorted((r for r in reactions if r.login == notice.requester), key=lambda r: r.created)
    down = [r for r in mine if r.content == "-1"]
    subject = f"#{notice.number}"
    rows = []
    said = []
    if notice.after:
        more = f" (+{len(notice.after) - 1} more)" if len(notice.after) > 1 else ""
        said.append(f"commented after the notice, {notice.after[0]}{more}")
    if down:
        said.append(f"reacted 👎 {ago(now - down[0].created)} ago, {notice.url}")
    if said:
        rows.append(Row("REQUESTER_REPORT", subject, f"{notice.tag}: the requester {'; '.join(said)}"))
    return rows


def fetch_view(repo: str, number: int) -> dict[str, Any]:
    view: dict[str, Any] = json.loads(
        run(["gh", "issue", "view", str(number), "-R", repo, "--json", "author,comments"])
    )
    return view


def fetch_reactions(repo: str, url: str) -> list[Reaction]:
    """The reactions to an issue comment, by its URL, through the REST API"""
    found = COMMENT_ID.search(url)
    if found is None:
        raise Refused(f"error: {url} names no issue comment")
    jq = '.[] | [(.user.login // ""), .content, .created_at]'
    cmd = ["gh", "api", "-X", "GET", "--paginate", f"repos/{repo}/issues/comments/{found.group(1)}/reactions"]
    out = run([*cmd, "--jq", jq])
    return [Reaction(str(r[0]), str(r[1]), parse_time(str(r[2]))) for r in map(json.loads, out.splitlines())]


def answers_rows(
    repo: str,
    numbers: list[int],
    now: dt.datetime,
    view_of: Callable[[int], dict[str, Any]],
    reactions_of: Callable[[str], list[Reaction]],
) -> list[Row]:
    """The requester rows of the issues a pre-release fixed: each issue read once, and its
    notice's reactions only when someone reacted 👎 to it"""
    rows = []
    for number in numbers:
        notice = pre_release_notice(number, view_of(number))
        if notice is not None:
            rows += requester_rows(notice, reactions_of(notice.url) if notice.voted else [], now)
    return rows


# -- holds and operations ------------------------------------------------------------------


@dataclass(frozen=True)
class Environment:
    name: str
    source: str | None  # `from`: promoted from this environment
    bake_minutes: int
    deploy: str = "act"  # [autonomy] deploy.<name>: observe, propose, or act (the default, D-7)


@dataclass(frozen=True)
class Deployment:
    id: int
    ref: str  # a release tag, as shipmill dispatches deploys on the tag
    sha: str
    created: dt.datetime


@dataclass(frozen=True)
class Status:
    id: int
    state: str
    description: str
    created: dt.datetime


@dataclass(frozen=True)
class Current:
    """An environment's newest deployment that reached success, with its statuses oldest first"""

    deployment: Deployment
    statuses: tuple[Status, ...]

    @property
    def tag(self) -> str:
        return self.deployment.ref.removeprefix("refs/tags/")


@dataclass(frozen=True)
class Issue:
    number: int
    title: str
    body: str
    created: dt.datetime
    author: str
    labels: tuple[str, ...]
    closing_prs: tuple[int, ...]  # pull requests linked to close it
    closed: dt.datetime | None = None
    state_reason: str | None = None  # a closed issue's: COMPLETED, NOT_PLANNED, or DUPLICATE


@dataclass(frozen=True)
class Config:
    """What the watch reads from the shipmill config"""

    environments: list[Environment]
    incident_label: str
    upgrade: str = "propose"  # [autonomy] upgrade: observe, propose (the default), or act (spec 014)
    land: str = "propose"  # [autonomy] land, with the legacy reading of [agents] prompt (spec 040)
    revert: str = "observe"  # [autonomy] revert: observe (the default), propose, or act (spec 079)


def ago(span: dt.timedelta) -> str:
    minutes = int(span.total_seconds() // 60)
    if minutes < 120:
        return f"{minutes} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h"
    return f"{minutes // (24 * 60)} d"


def config(text: str, policy: Path, incident_label: str | None = None) -> Config:
    """The environments, the incident label, and the upgrade, land, and revert autonomy of the
    config, read as shipmill reads it, with tomllib. A given incident_label (the --incident-label
    flag) takes the place of the config's, which is still checked"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    envs, levels = environments_toml(raw, policy), deploy_autonomy_toml(raw, policy)
    label, upgrade = incident_label_toml(raw, policy), upgrade_autonomy_toml(raw, policy)
    land = land_autonomy_toml(raw, policy)
    revert = revert_autonomy_toml(raw, policy)
    deployed = [replace(e, deploy=levels.get(e.name, "act")) for e in envs]
    return Config(deployed, incident_label or label, upgrade, land, revert)


def revert_level(value: object, policy: Path) -> str:
    if not isinstance(value, str) or value not in AUTONOMY:
        raise Refused(f"error: {policy}: [autonomy] revert must be one of {list(AUTONOMY)}, got {value!r}")
    return value


def revert_autonomy_toml(raw: dict[str, object], policy: Path) -> str:
    """[autonomy] revert of the parsed config, or its default, observe (spec 079, D-63)"""
    table = raw.get("autonomy", {})
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: autonomy is not a table")
    return revert_level(table.get("revert", "observe"), policy)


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


def requires_value_310(text: str, policy: Path) -> str | None:
    """requires on Python 3.10: one plain string line before the first table, or refused"""
    top = toml_tables(text).get("", "")
    lines = [line for line in top.splitlines() if re.match(rf"^\s*[\"']?{REQUIRES_KEY}[\"']?\s*=", line)]
    if not lines:
        return None
    found = re.match(rf"^\s*{REQUIRES_KEY}\s*=\s*(?:\"([^\"]*)\"|'([^']*)')\s*(?:#.*)?$", lines[0])
    if found is None or len(lines) > 1:
        raise Refused(f'error: {policy}: can\'t read {REQUIRES_KEY} on Python 3.10: write it as requires = ">=X.Y"')
    return found.group(1) if found.group(1) is not None else found.group(2)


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


def fetch_landing(repo_dir: Path, branch: str, fetched: str | None = None) -> None:
    """Fetch the landing branch into origin/<branch>, past a rewrite, with the tags; the branch
    reaches git only inside a refs/heads/ refspec, never as a word of its own (#892, D-66).
    fetched, --fetched: the branch shipmill gate's tick has current already, fetched no more
    (D-158); any other branch is fetched"""
    if fetched is not None and fetched == branch:
        return
    refspec = f"+refs/heads/{branch}:refs/remotes/origin/{branch}"
    run(["git", "fetch", "-q", "--force", "--tags", "origin", refspec], cwd=repo_dir)


def landing_branch_310(text: str, policy: Path) -> str | None:
    """branch on Python 3.10: one plain string line before the first table, or refused"""
    top = toml_tables(text).get("", "")
    lines = [line for line in top.splitlines() if re.match(r"^\s*[\"']?branch[\"']?\s*=", line)]
    if not lines:
        return None
    found = re.match(r"^\s*branch\s*=\s*(?:\"([^\"]*)\"|'([^']*)')\s*(?:#.*)?$", lines[0])
    if found is None or len(lines) > 1:
        raise Refused(f'error: {policy}: can\'t read branch on Python 3.10: write it as branch = "<name>"')
    return found.group(1) if found.group(1) is not None else found.group(2)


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


def autonomy_level(value: object, name: str, policy: Path) -> str:
    if not isinstance(value, str) or value not in AUTONOMY:
        raise Refused(f"error: {policy}: [autonomy] deploy.{name} must be one of {list(AUTONOMY)}, got {value!r}")
    return value


def upgrade_level(value: object, policy: Path) -> str:
    if not isinstance(value, str) or value not in AUTONOMY:
        raise Refused(f"error: {policy}: [autonomy] upgrade must be one of {list(AUTONOMY)}, got {value!r}")
    return value


def upgrade_autonomy_toml(raw: dict[str, object], policy: Path) -> str:
    """[autonomy] upgrade of the parsed config, or its default, propose"""
    table = raw.get("autonomy", {})
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: autonomy is not a table")
    return upgrade_level(table.get("upgrade", "propose"), policy)


def upgrade_autonomy_310(text: str, policy: Path) -> str:
    """[autonomy] upgrade, a plain string key of a plain [autonomy] table, or propose"""
    found = autonomy_string_310(text, policy, "upgrade")
    return upgrade_level("propose" if found is None else found, policy)


def autonomy_string_310(text: str, policy: Path, name: str) -> str | None:
    """[autonomy] <name> on Python 3.10, a plain string key of a plain [autonomy] table, or
    None without it; any other form is refused rather than misread"""
    tables = toml_tables(text)
    if re.search(r"^\s*[\"']?autonomy[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE):
        raise Refused(f"error: {policy}: can't read [autonomy] on Python 3.10: use 3.11+ or a plain [autonomy] table")
    found = None
    for line in tables.get("autonomy", "").splitlines():
        if not re.match(rf"^\s*[\"']?{name}[\"']?\s*=", line):
            continue
        key = re.match(rf"^\s*[\"']?{name}[\"']?\s*=\s*(?:\"([^\"]*)\"|'([^']*)')\s*(?:#.*)?$", line)
        if key is None or found is not None:
            raise Refused(f"error: {policy}: can't read [autonomy] {name} on Python 3.10: use 3.11+")
        found = key.group(1) if key.group(1) is not None else key.group(2)
    return found


# -- [autonomy] triage, fix, and land (spec 040): how far the gate's sessions go, read as
# shipmill's AutonomyPolicy reads them, since a script can't import shipmill

AGENT_STAGES = ("triage", "fix", "land")  # shipmill's autonomy.AGENT_STAGES
# shipmill's AutonomyPolicy defaults (D-51): a pull request waits for a person to merge it
AGENT_DEFAULTS = {"triage": "act", "fix": "act", "land": "propose"}
# the legacy reading's words (S-040-6): shipmill's autonomy._LANDS
LANDS = re.compile(r"\b(?:merge\s+when\s+green|land)\b", re.IGNORECASE)


@dataclass(frozen=True)
class AgentLevel:
    """One agent stage's row of `shipmill autonomy`: its configured level and where that
    comes from, config, default, or prompt (the legacy reading); the hold is applied on read"""

    stage: str
    configured: str
    source: str

    def effective(self, held: bool) -> str:
        return held_level(self.configured, held)

    def record(self, held: bool) -> dict[str, str]:
        """The row as `shipmill autonomy --json` prints it: a stage the hold lowers reads hold"""
        effective = self.effective(held)
        source = "hold" if effective != self.configured else self.source
        return {"stage": self.stage, "configured": self.configured, "effective": effective, "source": source}

    def text(self, held: bool) -> str:
        """`land propose (hold)`: the effective level and its source"""
        row = self.record(held)
        return f"{self.stage} {row['effective']} ({row['source']})"


def agent_level(value: object, stage: str, policy: Path) -> str:
    if not isinstance(value, str) or value not in AUTONOMY:
        raise Refused(f"error: {policy}: [autonomy] {stage} must be one of {list(AUTONOMY)}, got {value!r}")
    return value


def agent_levels(found: dict[str, object], sets_stage: bool, prompt: object, policy: Path) -> tuple[AgentLevel, ...]:
    """The agent stages' levels from the keys [autonomy] sets (found), each checked, the rest at
    their default; and S-040-6, with no end date (D-63): a config that sets none of triage, fix,
    and land reads land as act from an [agents] prompt holding "merge when green" or "land" as a
    word"""
    levels = {
        stage: AgentLevel(stage, agent_level(found[stage], stage, policy), "config")
        if stage in found
        else AgentLevel(stage, AGENT_DEFAULTS[stage], "default")
        for stage in AGENT_STAGES
    }
    if not sets_stage and isinstance(prompt, str) and LANDS.search(prompt) is not None:
        levels["land"] = AgentLevel("land", "act", "prompt")
    return tuple(levels[stage] for stage in AGENT_STAGES)


def agent_levels_toml(raw: dict[str, object], policy: Path) -> tuple[AgentLevel, ...]:
    """[autonomy] triage, fix, and land of the parsed config, with the legacy reading of
    [agents] prompt (S-040-6)"""
    table = raw.get("autonomy", {})
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: autonomy is not a table")
    found = {stage: table[stage] for stage in AGENT_STAGES if stage in table}
    agents = raw.get("agents")
    prompt = agents.get("prompt") if isinstance(agents, dict) else None
    return agent_levels(found, bool(found), prompt, policy)


def agent_levels_310(text: str, policy: Path) -> tuple[AgentLevel, ...]:
    """[autonomy] triage, fix, and land, each a plain string key of a plain [autonomy] table,
    with the legacy reading of [agents] prompt (S-040-6): a triage, fix, or land key in any
    form ends it"""
    found: dict[str, object] = {}
    for stage in AGENT_STAGES:
        value = autonomy_string_310(text, policy, stage)
        if value is not None:
            found[stage] = value
    stages = "|".join(AGENT_STAGES)
    body = toml_tables(text).get("autonomy", "")
    sets_stage = re.search(rf"^\s*[\"']?(?:{stages})[\"']?\s*[.=]", body, re.MULTILINE) is not None
    table = agents_table_310(text, policy)
    prompt = table.get("prompt") if table is not None else None
    said = json.loads(prompt) if prompt is not None and prompt.startswith('"') else None
    return agent_levels(found, sets_stage, said, policy)


def land_autonomy_toml(raw: dict[str, object], policy: Path) -> str:
    """[autonomy] land of the parsed config, or its default, propose, with the legacy reading
    of [agents] prompt (S-040-6)"""
    return agent_levels_toml(raw, policy)[-1].configured


def land_autonomy_310(text: str, policy: Path) -> str:
    """[autonomy] land on Python 3.10, as agent_levels_310 reads it"""
    return agent_levels_310(text, policy)[-1].configured


def held_level(level: str, held: bool) -> str:
    """The effective level: an open shipmill-hold issue turns act into propose (D-8)"""
    return "propose" if level == "act" and held else level


def held_land(level: str, held: bool) -> str:
    """The effective land level, under the hold as every stage's is"""
    return held_level(level, held)


def deploy_autonomy_toml(raw: dict[str, object], policy: Path) -> dict[str, str]:
    """[autonomy] deploy.<name> of the parsed config, per environment that sets it"""
    table = raw.get("autonomy", {})
    deploy = table.get("deploy", {}) if isinstance(table, dict) else None
    if not isinstance(deploy, dict):
        raise Refused(f"error: {policy}: [autonomy] deploy is a table of environments")
    return {name: autonomy_level(value, name, policy) for name, value in deploy.items()}


def environments_toml(raw: dict[str, object], policy: Path) -> list[Environment]:
    """The [environments] tables of the parsed config, in the order the config declares them"""
    tables = raw.get("environments", {})
    if not isinstance(tables, dict):
        raise Refused(f"error: {policy}: environments is not a table")
    found = []
    for name, table in tables.items():
        if not isinstance(table, dict):
            raise Refused(f"error: {policy}: environments.{name} is not a table")
        source = table.get("from")
        bake = table.get("bake_minutes", 0)
        if not (source is None or isinstance(source, str)) or isinstance(bake, bool) or not isinstance(bake, int):
            raise Refused(f"error: {policy}: environments.{name} has a malformed from or bake_minutes")
        found.append(Environment(name, source or None, bake))
    return found


def incident_label_toml(raw: dict[str, object], policy: Path) -> str:
    """[operate] incident_label of the parsed config, or the default"""
    table = raw.get("operate", {})
    label = table.get("incident_label", INCIDENT_LABEL) if isinstance(table, dict) else None
    if not isinstance(label, str) or not label:
        raise Refused(f"error: {policy}: [operate] incident_label must be a non-empty string")
    return label


# -- the Python 3.10 fallback: no tomllib, so the plain forms are read with regexes, and any
# other form is refused rather than misread. This module runs on 3.14 alone and calls none of it
# (spec 148); it stays for the scripts and modules that still read the config through it (pr_gate.py,
# shipmill.state.setup), until they move


TOML_HEADER = re.compile(r"^\s*(\[\[?)\s*([^\[\]]+?)\s*\]\]?\s*(?:#.*)?$")  # a [table] or [[array]] header
AGENTS_HEADER = re.compile(r"^\s*\[+\s*[\"']?agents\b")  # a line that opens an [agents] header, well formed or not


def toml_tables(text: str) -> dict[str, str]:
    """Each [table] header of a TOML file, its dotted parts unquoted, mapped to its body; the
    keys before the first header are under "". Arrays of tables ([[x]]) are skipped"""
    tables: dict[str, str] = {}
    name: str | None = ""
    body: list[str] = []
    for line in [*text.splitlines(), "[[end]]"]:
        header = TOML_HEADER.match(line)
        if header is None:
            body.append(line)
            continue
        if name is not None:
            tables[name] = "\n".join(body)
        body = []
        parts = [p.strip().strip("\"'") for p in header.group(2).split(".")]
        name = None if header.group(1) == "[[" else ".".join(parts)
    return tables


def toml_string(body: str, key: str) -> str | None:
    found = re.search(rf"^\s*[\"']?{re.escape(key)}[\"']?\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", body, re.MULTILINE)
    return None if found is None else found.group(1) if found.group(1) is not None else found.group(2)


def blank(body: str) -> bool:
    """Only whitespace and comments"""
    return all(not line.strip() or line.strip().startswith("#") for line in body.splitlines())


def environments_310(text: str, policy: Path) -> list[Environment]:
    """The [environments.<name>] tables of the config, in order; an empty list without any"""
    unreadable = Refused(
        f"error: {policy}: can't read [environments] on Python 3.10: use 3.11+ or plain [environments.<name>] tables"
    )
    tables = toml_tables(text)
    if not blank(tables.get("environments", "")) or re.search(
        r"^\s*[\"']?environments[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE
    ):
        raise unreadable
    found = []
    for name, body in tables.items():
        parts = name.split(".")
        if parts[0] != "environments" or len(parts) == 1:
            continue
        if len(parts) != 2:
            raise unreadable
        bake = re.search(r"^\s*[\"']?bake_minutes[\"']?\s*=\s*(\d+)\s*(?:#.*)?$", body, re.MULTILINE)
        if bake is None and re.search(r"^\s*[\"']?bake_minutes[\"']?\s*=", body, re.MULTILINE):
            raise unreadable
        found.append(Environment(parts[1], toml_string(body, "from") or None, int(bake.group(1)) if bake else 0))
    return found


def deploy_autonomy_310(text: str, policy: Path) -> dict[str, str]:
    """[autonomy] deploy.<name>, written as dotted keys in a plain [autonomy] table or as keys
    of a plain [autonomy.deploy] table"""
    unreadable = Refused(
        f"error: {policy}: can't read [autonomy] deploy on Python 3.10: use 3.11+, deploy.<name> keys in a plain"
        " [autonomy] table, or a plain [autonomy.deploy] table"
    )
    tables = toml_tables(text)
    if re.search(r"^\s*[\"']?autonomy[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE):
        raise unreadable
    if any(name.startswith("autonomy.") and name != "autonomy.deploy" for name in tables):
        raise unreadable
    level = r"\s*=\s*(?:\"(?P<level>[^\"]*)\"|'(?P<plain>[^']*)')\s*(?:#.*)?$"
    found: list[tuple[str, str]] = []
    for line in tables.get("autonomy", "").splitlines():
        if not re.match(r"^\s*[\"']?deploy\b", line):
            continue
        key = re.match(rf"^\s*deploy\s*\.\s*[\"']?(?P<name>[A-Za-z0-9][A-Za-z0-9_.-]*?)[\"']?{level}", line)
        if key is None:
            raise unreadable
        found.append((key["name"], key["level"] if key["level"] is not None else key["plain"]))
    for line in tables.get("autonomy.deploy", "").splitlines():
        if blank(line):
            continue
        key = re.match(rf"^\s*[\"']?(?P<name>[A-Za-z0-9][A-Za-z0-9_.-]*?)[\"']?{level}", line)
        if key is None:
            raise unreadable
        found.append((key["name"], key["level"] if key["level"] is not None else key["plain"]))
    return {name: autonomy_level(value, name, policy) for name, value in found}


def incident_label_310(text: str, policy: Path) -> str:
    """[operate] incident_label, or the default"""
    tables = toml_tables(text)
    if re.search(r"^\s*[\"']?operate[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE):
        raise Refused(f"error: {policy}: can't read [operate] on Python 3.10: use 3.11+ or a plain [operate] table")
    body = tables.get("operate", "")
    label = toml_string(body, "incident_label")
    if label is None and re.search(r"^\s*[\"']?incident_label[\"']?\s*=", body, re.MULTILINE):
        raise Refused(f"error: {policy}: can't read [operate] incident_label on Python 3.10: use 3.11+")
    if label == "":
        raise Refused(f"error: {policy}: [operate] incident_label must be a non-empty string")
    return label or INCIDENT_LABEL


def operate_caller(repo_dir: Path) -> tuple[str, bool] | None:
    """The workflow that calls shipmill's operate.yml and whether it runs on a schedule, or None"""
    workflows = repo_dir / ".github" / "workflows"
    if not workflows.is_dir():
        return None
    for path in sorted([*workflows.glob("*.yml"), *workflows.glob("*.yaml")]):
        text = path.read_text()
        if OPERATE_USES.search(text):
            return path.name, re.search(r"^\s*schedule:", text, re.MULTILINE) is not None
    return None


def current_deployment(deployments: list[Deployment], statuses_of: Callable[[int], list[Status]]) -> Current | None:
    """The newest of the deployments, newest first, that reached success, as shipmill operate reads it"""
    for deployment in deployments:
        statuses = tuple(statuses_of(deployment.id))
        if any(s.state == "success" for s in statuses):
            return Current(deployment, statuses)
    return None


def operate_rows(runs: list[Run], caller: str, repo: str) -> list[Row]:
    failed = failed_run(runs)
    if failed is not None:
        return [Row("OPERATE_FAILED", caller, f"{failed.conclusion}: {failed.url}", rerun_fix(repo, failed.url))]
    return []


def operate_idle(caller: tuple[str, bool] | None, runs: list[Run], now: dt.datetime) -> str | None:
    """Why no shipmill operate runs on a schedule, or None while one does"""
    if caller is None:
        return "no workflow calls shipmill's operate.yml"
    name, scheduled = caller
    if not scheduled:
        return f"{name} has no schedule"
    if not runs:
        return f"{name} has never run"
    if now - runs[0].created >= OPERATE_SILENT:
        return f"{name} last ran {ago(now - runs[0].created)} ago"
    return None


def unhealthy_row(env: str, current: Current | None, now: dt.datetime) -> Row | None:
    ours = [s for s in current.statuses if s.description.startswith(HEALTH_PREFIX)] if current else []
    if current is None or not ours or ours[-1].state != "failure":
        return None
    why = ours[-1].description[len(HEALTH_PREFIX) :].lstrip(": ")
    fix = f"operate rolls {env} back after [operate] rollback_after failures; check its health check if it persists"
    return Row("UNHEALTHY", env, f"{current.tag}: {why}, since {ago(now - ours[-1].created)} ago", fix)


def proposal_issues(labelled: list[Issue], search: Callable[[], list[Issue]]) -> list[Issue]:
    """The open proposals: by their label, and always by the title search too, for one opened
    before the label (shipmill labels each on its next update), one issue once by number"""
    seen = {i.number for i in labelled}
    return labelled + [i for i in search() if i.number not in seen]


def proposal_rows(issues: list[Issue], caller: str, held: bool, repo: str) -> list[Row]:
    """The open proposal issues shipmill operate opens for a deploy that waits on approval;
    the fix is the detail's approve command, naming the repo. The environment comes from the
    issue's body, which anyone can write on an issue the title search finds, so a name no
    environment can have never reaches the fix (D-16)"""
    rows = []
    for issue in issues:
        found = PROPOSAL.search(issue.body)
        if found is None:
            continue
        env = found.group("env")
        tag = PROPOSED_TAG.search(issue.body)
        approve = f"gh workflow run {caller} -f approve={env} -f dry-run=false"
        first = f"close the {HOLD_LABEL} issues, then " if held else ""
        detail = f"#{issue.number} {tag.group('tag') if tag else issue.title}: {first}{approve}"
        if ENV_NAME.fullmatch(env):
            fix = f"{first}gh workflow run {caller} -R {repo} -f approve={env} -f dry-run=false"
        else:
            n = issue.number
            fix = f"check proposal #{n} by hand, it names no environment: gh issue view {n} -R {repo}"
        rows.append(Row("PROMOTION_DUE", env, detail, fix))
    return rows


def version_key(tag: str) -> tuple[int, int, int, int, int, int] | None:
    """A release tag's order, as shipmill's Version sorts it (PEP 440: X.Y.Z.devN < X.Y.ZaN <
    X.Y.ZbN < X.Y.ZrcN < X.Y.Z); None when the tag names no release"""
    found = RELEASE_TAG.fullmatch(tag)
    if found is None:
        return None
    major, minor, patch, pre, pre_n, dev = found.groups()
    if pre is None:
        phase, n = (0, 0) if dev is not None else (4, 0)
    else:
        phase, n = PRE_RANK[pre], int(pre_n)
    return int(major), int(minor), int(patch), phase, n, int(dev) if dev is not None else 2**62


def bake_start(current: Current) -> dt.datetime | None:
    """When the current healthy stretch began, as shipmill operate counts it: from the first
    success, but after a failed health check from the first health status that followed it;
    None while the newest check failed"""
    ours = [s for s in current.statuses if s.description.startswith(HEALTH_PREFIX)]
    failures = [s for s in ours if s.state == "failure"]
    if not failures:
        return min(s.created for s in current.statuses if s.state == "success")
    recovered = [s for s in ours if s.id > failures[-1].id]
    return recovered[0].created if recovered else None


def unpromoted_row(
    env: Environment,
    source: Current | None,
    target: Current | None,
    deployments: list[Deployment],
    idle: str | None,
    held: bool,
    command: str,
    now: dt.datetime,
    fix: str,
) -> Row | None:
    """A `from` environment that operate would promote, or propose promoting, now if it ran:
    its source baked a release, the environment is behind it and never tried it, and its
    deploy autonomy isn't observe. With operate running, its proposal issue or its deploy is
    the signal instead; with it idle, no proposal issue ever opens, so this row stands in.
    command is the detail's way to run operate, and fix the same as one line naming the repo"""
    if env.source is None or idle is None or source is None or env.deploy == "observe":
        return None  # observe never promotes, nor proposes
    wanted = version_key(source.tag)
    if wanted is None:
        return None  # operate promotes only a deployment whose ref names a release tag
    on = version_key(target.tag) if target else None
    if on is not None and on >= wanted:
        return None
    if any(d.ref.removeprefix("refs/tags/") == source.tag for d in deployments):
        return None  # tried there already, in any state: operate deploys a release once
    since = bake_start(source)
    if since is None or now - since < dt.timedelta(minutes=env.bake_minutes):
        return None
    healthy = f"{source.tag} healthy on {env.source} for {ago(now - since)}"
    if env.deploy == "act" and not held:
        would = f"operate would promote {source.tag} to {env.name} ({healthy})"
    else:  # propose, or act under the hold: operate opens a proposal issue
        after = f" after the {HOLD_LABEL} issues close" if held else ""
        approve = f"approve with `shipmill operate --approve {env.name}` once it runs{after}"
        would = f"operate would propose promoting {source.tag} to {env.name} ({approve}; {healthy})"
    return Row("PROMOTION_DUE", env.name, f"{would}, but {idle}; {command}", fix)


def incident_rows(issues: list[Issue], label: str, now: dt.datetime, repo: str) -> list[Row]:
    rows = []
    for issue in issues:
        if label not in issue.labels:
            continue
        prs = " ".join(f"#{n}" for n in issue.closing_prs)
        linked = f"PR {prs} links it" if prs else "no PR links it"
        detail = f"{issue.title}; open {ago(now - issue.created)}, {linked}"
        if issue.closing_prs:
            hotfix = " or ".join(f"{repo}#{n}" for n in issue.closing_prs)
            fix = f"land the hotfix pull request linked to it: {hotfix}"
        else:
            fix = f"{skill_fix('github-issue-resolve', repo)}#{issue.number}"
        rows.append(Row("INCIDENT_OPEN", f"#{issue.number}", detail, fix))
    return rows


def postmortem_named(texts: list[str], repo: str) -> set[int]:
    """The incidents of the repo that the postmortems name, by number"""
    named = set()
    for text in texts:
        for url_repo, url_number, short_repo, number in POSTMORTEM_NAMES.findall(text):
            owner_repo = url_repo or short_repo or repo  # a plain #N is the repo's own
            if owner_repo.lower() == repo.lower():
                named.add(int(url_number or number))
    return named


def postmortem_rows(issues: list[Issue], label: str, texts: list[str], repo: str, now: dt.datetime) -> list[Row]:
    """A closed incident that no postmortem names; an open one isn't due yet, and one closed
    as not planned or as a duplicate was no incident"""
    named = postmortem_named(texts, repo)
    rows = []
    for i in issues:
        if label not in i.labels or i.closed is None or i.state_reason not in POSTMORTEM_REASONS or i.number in named:
            continue
        missing = f"no {POSTMORTEMS}/*.md names it (Incident: {repo}#{i.number})"
        line = f"Incident: {repo}#{i.number}"
        draft = f"{skill_fix('github-ship-watch', repo)} (drafts the postmortem with its {line} line)"
        rows.append(
            Row("POSTMORTEM_DUE", f"#{i.number}", f"{i.title}; closed {ago(now - i.closed)} ago, {missing}", draft)
        )
    return rows


def postmortem_texts(repo: str, branch: str, read: Callable[[list[str]], str] = run) -> list[str]:
    """Every docs/postmortems/*.md on the default branch, the folder and its files' texts in
    one GraphQL query (#842); none without the folder. A file the query holds no whole text
    of (a symlink, binary, or truncated blob) is read through the contents API, as before. A
    branch GitHub doesn't have stops the watch"""
    owner, _, name = repo.partition("/")
    entries = "entries { name path type mode object { ... on Blob { text isBinary isTruncated } } }"
    query = (
        "query($owner: String!, $name: String!, $ref: String!, $folder: String!) "
        "{ repository(owner: $owner, name: $name) { ref: object(expression: $ref) { oid } "
        f"folder: object(expression: $folder) {{ __typename ... on Tree {{ {entries} }} }} }} }}"
    )
    fields = ["-f", f"owner={owner}", "-f", f"name={name}", "-f", f"ref={branch}"]
    cmd = ["gh", "api", "graphql", "-f", f"query={query}", *fields, "-f", f"folder={branch}:{POSTMORTEMS}"]
    found = json.loads(read(cmd))["data"]["repository"]
    if found["ref"] is None:
        sys.stderr.write(f"error: gh api {POSTMORTEMS}: no branch {branch} on {repo}\n")
        raise SystemExit(2)
    folder = found["folder"]
    if folder is None:
        return []
    if folder["__typename"] != "Tree":
        raise Refused(f"error: {repo}: {POSTMORTEMS} on {branch} is not a folder")
    raw = ["gh", "api", "-X", "GET", "-H", "Accept: application/vnd.github.raw+json"]
    texts = []
    for entry in folder["entries"]:
        if entry["type"] != "blob" or not entry["name"].endswith(".md"):
            continue
        blob = entry["object"] or {}
        whole = entry["mode"] != SYMLINK_MODE and not blob.get("isBinary") and not blob.get("isTruncated")
        if whole and isinstance(blob.get("text"), str):
            texts.append(blob["text"])
        else:
            texts.append(read([*raw, f"repos/{repo}/contents/{entry['path']}", "-f", f"ref={branch}"]))
    return texts


def hold_rows(issues: list[Issue], now: dt.datetime, repo: str) -> list[Row]:
    """The open holds; the fix is the person's decision to lift one (D-15), never an agent's"""
    return [
        Row(
            "HOLD",
            f"#{i.number}",
            f"{i.title}; opened by @{i.author} {ago(now - i.created)} ago ({i.created:%Y-%m-%d %H:%M} UTC)",
            f"close #{i.number} when the factory may go on: gh issue close {i.number} -R {repo}",
        )
        for i in issues
        if HOLD_LABEL in i.labels
    ]


# -- class of service (spec 070) -------------------------------------------------------------

# an accepted opportunity is labelled both (D-10); its class is a label a person adds to it
OPPORTUNITY_LABEL = "opportunity"
PLANNED_LABEL = "planned"
EXPEDITE_LABEL = "expedite"
FIXED_DATE_LABEL = "fixed-date"
CLASS_LABELS = (EXPEDITE_LABEL, FIXED_DATE_LABEL)
STANDARD = "standard"  # no class label that counts, or both: everything works as before spec 070
EXPEDITE = "expedite"
FIXED_DATE = "fixed date"
AT_RISK_DAYS = 2  # a fixed date this many days away or fewer, or past, with work open, is at risk
SUB_ISSUES_FIRST = 100  # an opportunity's sub-issues read; one with more is refused
CLASS_STATES = ("CLASS_CONFLICT", "FIXED_DATE_AT_RISK", "FIXED_DATE_NO_DATE")


@dataclass(frozen=True)
class Opportunity:
    """An open accepted opportunity with a class label (spec 070): the class labels that count,
    each added by a person (the newest labeled event for it names a User other than the
    --bot-login as its actor); whether it is in a milestone, and that milestone's due date as a
    UTC date (None in no milestone or one without); its sub-issues, and how many are open; and
    the sub-issues' numbers, its outcome's build issues (S-070-3)"""

    number: int
    counted: frozenset[str]
    milestone: bool
    due: dt.date | None
    subs: int
    open_subs: int
    outcome: frozenset[int] = frozenset()

    @property
    def conflict(self) -> bool:
        """Both class labels count: the opportunity reads as standard (S-070-2)"""
        return all(label in self.counted for label in CLASS_LABELS)

    @property
    def service(self) -> str:
        """Its class of service: expedite, fixed date, or standard (S-070-1)"""
        if self.conflict:
            return STANDARD
        if EXPEDITE_LABEL in self.counted:
            return EXPEDITE
        return FIXED_DATE if FIXED_DATE_LABEL in self.counted else STANDARD


def classed(issues: list[Issue]) -> list[int]:
    """The open accepted opportunities carrying a class label, whoever added it"""
    accepted = [i for i in issues if OPPORTUNITY_LABEL in i.labels and PLANNED_LABEL in i.labels]
    return sorted(i.number for i in accepted if any(label in i.labels for label in CLASS_LABELS))


def added_by_person(events: list[Any], label: str, bot_login: str | None) -> bool:
    """Whether the newest labeled event adding label names a person as its actor: a User, never
    a Bot (the App) or the --bot-login; an event whose actor can't be read, or no such event in
    those read, counts as no label, so choosing a class stays the maintainer's (N-3, D-10).
    triage_state.py's rule, which its --wip reads the class by too"""
    found: bool = TRIAGE.added_by_person(events, label, bot_login)
    return found


def read_opportunities(
    repo: str, numbers: Sequence[int], bot_login: str | None, read: Callable[[list[str]], str] = run
) -> list[Opportunity]:
    """Each classed opportunity's milestone, sub-issues, and newest LABELED_LAST label events,
    in one GraphQL query per COMMENTS_CHUNK issues; none without a number. An answer that isn't
    the issue asked for, or an opportunity with more than SUB_ISSUES_FIRST sub-issues, is refused"""
    owner, _, name = repo.partition("/")
    events = (
        f"timelineItems(itemTypes: [LABELED_EVENT], last: {LABELED_LAST})"
        " { nodes { ... on LabeledEvent { label { name } actor { __typename login } } } }"
    )
    subs = (
        f"subIssues(first: {SUB_ISSUES_FIRST})"
        " { pageInfo { hasNextPage } nodes { number state repository { nameWithOwner } } }"
    )
    fields = f"labels(first: 100) {{ nodes {{ name }} }} milestone {{ dueOn }} {subs} {events}"
    wanted = sorted(set(numbers))
    found: list[Opportunity] = []
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        chunk = wanted[start : start + COMMENTS_CHUNK]
        parts = " ".join(f"n{n}: issue(number: {n}) {{ {fields} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = json.loads(
            read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
        )
        repository = data.get("data", {}).get("repository") if isinstance(data, dict) else None
        if not isinstance(repository, dict):
            raise Refused(f"error: gh api graphql printed {str(data)[:200]} for the classed opportunities")
        found += [opportunity(repo, n, repository.get(f"n{n}"), bot_login) for n in chunk]
    return found


def opportunity(repo: str, number: int, item: object, bot_login: str | None) -> Opportunity:
    """One issue of read_opportunities' answer, refused unless it has the fields asked for"""
    if not isinstance(item, dict):
        raise Refused(f"error: gh api graphql printed {str(item)[:200]} for {repo}#{number}")
    labels = (item.get("labels") or {}).get("nodes")
    subs = item.get("subIssues")
    events = (item.get("timelineItems") or {}).get("nodes")
    milestone = item.get("milestone")
    if (
        not isinstance(labels, list)
        or not isinstance(subs, dict)
        or not isinstance(subs.get("nodes"), list)
        or not isinstance(events, list)
        or not (milestone is None or isinstance(milestone, dict))
    ):
        raise Refused(f"error: gh api graphql printed {str(item)[:200]} for {repo}#{number}")
    if (subs.get("pageInfo") or {}).get("hasNextPage"):
        raise Refused(f"error: {repo}#{number} has more than {SUB_ISSUES_FIRST} sub-issues")
    names = {label.get("name") for label in labels if isinstance(label, dict)}
    counted = frozenset(x for x in CLASS_LABELS if x in names and added_by_person(events, x, bot_login))
    due_on = None if milestone is None else milestone.get("dueOn")
    due = None if not due_on else parse_time(str(due_on)).astimezone(dt.UTC).date()
    states = [s.get("state") for s in subs["nodes"] if isinstance(s, dict)]
    numbers = [
        (s.get("number"), (s.get("repository") or {}).get("nameWithOwner"))
        for s in subs["nodes"]
        if isinstance(s, dict)
    ]
    if not all(isinstance(n, int) and not isinstance(n, bool) and n > 0 and isinstance(r, str) for n, r in numbers):
        raise Refused(f"error: gh api graphql printed a sub-issue without its number or repo for {repo}#{number}")
    # a sub-issue in another repo is no issue of this one, whatever its number
    outcome = frozenset(n for n, r in numbers if isinstance(n, int) and str(r).lower() == repo.lower())
    return Opportunity(number, counted, milestone is not None, due, len(states), states.count("OPEN"), outcome)


def class_rows(opportunities: list[Opportunity], now: dt.datetime) -> list[Row]:
    """S-070-2, S-070-11, S-070-12: the classes that wait on the maintainer's choice, each an
    action but never an agent's, since no session makes that choice: CLASS_CONFLICT for both
    labels, and for a fixed date FIXED_DATE_NO_DATE without a due date, FIXED_DATE_AT_RISK when it
    is AT_RISK_DAYS away or fewer, or past, while a sub-issue is open or none was filed"""
    rows: list[Row] = []
    today = now.astimezone(dt.UTC).date()
    for o in sorted(opportunities, key=lambda o: o.number):
        subject = f"#{o.number}"
        if o.conflict:
            detail = f"labelled both {EXPEDITE_LABEL} and {FIXED_DATE_LABEL}: reads as {STANDARD}"
            fix = f"remove one of `{EXPEDITE_LABEL}` and `{FIXED_DATE_LABEL}` from #{o.number}"
            rows.append(Row("CLASS_CONFLICT", subject, detail, fix))
        elif o.service == FIXED_DATE and o.due is None:
            where = "its milestone has no due date" if o.milestone else "it is in no milestone"
            rows.append(Row("FIXED_DATE_NO_DATE", subject, where, f"set the due date of #{o.number}'s milestone"))
        elif o.service == FIXED_DATE and o.due is not None and (o.due - today).days <= AT_RISK_DAYS:
            if o.open_subs or not o.subs:
                detail = f"due {o.due:%Y-%m-%d}, {o.open_subs} build issues open"
                rows.append(
                    Row("FIXED_DATE_AT_RISK", subject, detail, f"expedite #{o.number} or move its milestone's due date")
                )
    return rows


def service_rows(repo: str, bot_login: str | None, now: dt.datetime) -> list[Row]:
    """The class rows of the open accepted opportunities; the label events, milestones, and
    sub-issues are read only for those carrying a class label"""
    numbers = classed(fetch_issues(repo, "--label", OPPORTUNITY_LABEL, "--label", PLANNED_LABEL))
    return class_rows(read_opportunities(repo, numbers, bot_login), now) if numbers else []


# the rows of tiers 3 and 6 an expedite outcome's issue or pull request can be in (S-070-3)
EXPEDITABLE = frozenset({"LAND_DUE", "PRS_OPEN", "AGENT_DRAFT", "ISSUES"})
BY_PULL = frozenset({"LAND_DUE", "PRS_OPEN", "AGENT_DRAFT"})  # rows naming pull requests, not issues
CLOSING_FIRST = 50  # the issues a pull request closes, read for whether one is an expedite outcome's


def expedite_issues(repo: str, bot_login: str | None) -> frozenset[int]:
    """S-070-3: the issues of the expedite outcomes, each open accepted opportunity of class
    expedite (Opportunity.service) and its sub-issues. One gh issue list of the open accepted
    opportunities labelled expedite, and only with one, read_opportunities' one GraphQL read"""
    labels = ("--label", OPPORTUNITY_LABEL, "--label", PLANNED_LABEL, "--label", EXPEDITE_LABEL)
    numbers = classed(fetch_issues(repo, *labels))
    found: set[int] = set()
    for o in read_opportunities(repo, numbers, bot_login) if numbers else []:
        if o.service == EXPEDITE:
            found |= {o.number, *o.outcome}
    return frozenset(found)


def closing_issues(
    repo: str, numbers: Sequence[int], read: Callable[[list[str]], str] = run
) -> dict[int, frozenset[int]]:
    """The issues of this repo each pull request closes (its closingIssuesReferences), in one
    GraphQL query per COMMENTS_CHUNK pull requests; none without a number. An answer that isn't
    the pull request asked for is refused"""
    owner, _, name = repo.partition("/")
    refs = f"closingIssuesReferences(first: {CLOSING_FIRST}) {{ nodes {{ number repository {{ nameWithOwner }} }} }}"
    wanted = sorted(set(numbers))
    found: dict[int, frozenset[int]] = {}
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        chunk = wanted[start : start + COMMENTS_CHUNK]
        parts = " ".join(f"n{n}: pullRequest(number: {n}) {{ {refs} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = json.loads(
            read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
        )
        repository = data.get("data", {}).get("repository") if isinstance(data, dict) else None
        for n in chunk:
            item = repository.get(f"n{n}") if isinstance(repository, dict) else None
            nodes = ((item or {}).get("closingIssuesReferences") or {}).get("nodes") if isinstance(item, dict) else None
            if not isinstance(nodes, list):
                raise Refused(f"error: gh api graphql printed {str(item)[:200]} for {repo}#{n}'s closing issues")
            found[n] = frozenset(
                int(c["number"])
                for c in nodes
                if isinstance(c, dict)
                and str((c.get("repository") or {}).get("nameWithOwner", "")).lower() == repo.lower()
            )
    return found


def listed_numbers(row: Row) -> tuple[str, list[int]] | None:
    """An expeditable row's issues or pull requests, with the prefix its detail keeps: an ISSUES
    row's `STATE ` and its `#N ...`, PRS_OPEN's and AGENT_DRAFT's `#N ...`, LAND_DUE's subject.
    None for a row of any other shape, as SPEC_UNSPLIT's, which names a spec"""
    if row.state == "LAND_DUE":
        found = re.fullmatch(r"#(\d+)", row.subject)
        return ("", [int(found.group(1))]) if found else None
    head, _, rest = row.detail.partition(" ") if row.state == "ISSUES" else ("", "", row.detail)
    words = rest.split(" ")
    if not rest or not all(re.fullmatch(r"#\d+", w) for w in words):
        return None
    return (f"{head} " if head else "", [int(w[1:]) for w in words])


def expedite_marked(rows: list[Row], issues: frozenset[int], closing: Mapping[int, frozenset[int]]) -> list[Row]:
    """S-070-3: each row of tier 3 or 6 cut in two, an expedite row naming the issues of an
    expedite outcome (issues) or the pull requests closing one (closing), and the row of the
    others, which stays as it was; a row naming none stays whole, and every other row as it is"""
    marked: list[Row] = []
    for row in rows:
        listed = listed_numbers(row) if row.state in EXPEDITABLE else None
        if listed is None:
            marked.append(row)
            continue
        prefix, numbers = listed
        if row.state in BY_PULL:
            fast = [n for n in numbers if closing.get(n, frozenset()) & issues]
        else:
            fast = [n for n in numbers if n in issues]
        if not fast:
            marked.append(row)
            continue
        if row.state == "LAND_DUE":
            marked.append(replace(row, expedite=True))
            continue
        slow = [n for n in numbers if n not in fast]
        for part, flag in ((fast, True), (slow, False)):
            if part:
                heads = tuple((n, sha) for n, sha in row.heads if n in part)
                detail = prefix + " ".join(f"#{n}" for n in part)
                marked.append(replace(row, detail=detail, heads=heads, expedite=flag))
    return marked


def tier_expedite(
    args: argparse.Namespace, text: str | None, rows: list[Row], read: Callable[[list[str]], str] = run
) -> list[Row]:
    """A tier 3 or 6 read's rows with S-070-3's expedite rows marked, for a config with [agents]
    (spec 070's classes need one); the closing issues are read only with an expedite outcome and
    a pull request row"""
    if text is None or agents_table(text, POLICY) is None:
        return rows
    if not any(r.state in EXPEDITABLE and listed_numbers(r) is not None for r in rows):
        return rows  # no row an expedite outcome could be in: nothing more is read
    issues = expedite_issues(args.repo, args.bot_login)
    if not issues:
        return rows
    pulls = [n for r in rows if r.state in BY_PULL for n in (listed_numbers(r) or ("", []))[1]]
    closing = closing_issues(args.repo, pulls, read) if pulls else {}
    return expedite_marked(rows, issues, closing)


def ordered(rows: list[Row]) -> list[Row]:
    """Incidents and holds first, the rest in the order found"""
    return sorted(rows, key=lambda r: LEAD.index(r.state) if r.state in LEAD else len(LEAD))


def fetch_issues(repo: str, *filters: str, state: str = "open") -> list[Issue]:
    """The issues a filter picks: a label, or a title search, so no repo has too many"""
    fields = "number,title,body,createdAt,closedAt,stateReason,author,labels,closedByPullRequestsReferences"
    cmd = ["gh", "issue", "list", "-R", repo, "--state", state, *filters, "-L", str(ISSUE_LIMIT), "--json", fields]
    found = json.loads(run(cmd))
    if len(found) >= ISSUE_LIMIT:
        raise Refused(f"error: {repo} has {ISSUE_LIMIT}+ {state} issues for {' '.join(filters)}")
    return [
        Issue(
            int(i["number"]),
            i["title"],
            i["body"] or "",
            parse_time(i["createdAt"]),
            (i["author"] or {}).get("login", "ghost"),
            tuple(label["name"] for label in i["labels"]),
            tuple(int(p["number"]) for p in i["closedByPullRequestsReferences"]),
            parse_time(i["closedAt"]) if i["closedAt"] else None,
            i["stateReason"],
        )
        for i in found
    ]


# #973: gh's error line for a read the token's GitHub App may not make, as a deployments read
# gets it from an App without deployments: read; only that 403 is a row, any other failure exits 2
NO_INTEGRATION_ACCESS = re.compile(r"\bResource not accessible by integration \(HTTP 403\)")
DEPLOYMENTS_FORBIDDEN = "DEPLOYMENTS_FORBIDDEN"


class DeploymentsForbidden(Exception):
    """A deployments or deployment-statuses read GitHub refused the token's App (#973)"""


def deployments_read(cmd: list[str]) -> str:
    """A deployments read's output; GitHub's integration 403 is DeploymentsForbidden, and any
    other failure stops the watch (exit 2), as run's does"""
    proc = capture(cmd)
    if proc.returncode != 0 and NO_INTEGRATION_ACCESS.search(proc.stderr):
        raise DeploymentsForbidden(shown_command(cmd))
    return checked(cmd, proc)


def fetch_deployments(repo: str, environment: str) -> list[Deployment]:
    query = ["-f", f"environment={environment}", "-f", "per_page=100"]  # as shipmill operate reads them
    out = deployments_read(["gh", "api", "-X", "GET", f"repos/{repo}/deployments", *query])
    found = [Deployment(int(d["id"]), d["ref"], d["sha"], parse_time(d["created_at"])) for d in json.loads(out)]
    return sorted(found, key=lambda d: d.id, reverse=True)


def fetch_statuses(repo: str, deployment: int) -> list[Status]:
    cmd = ["gh", "api", "-X", "GET", f"repos/{repo}/deployments/{deployment}/statuses", "-f", "per_page=100"]
    out = deployments_read(cmd)
    found = [
        Status(int(s["id"]), s["state"], s["description"] or "", parse_time(s["created_at"])) for s in json.loads(out)
    ]
    return sorted(found, key=lambda s: s.id)


def operate_start(caller: tuple[str, bool] | None, repo: str, repo_dir: Path) -> tuple[str, str]:
    """How an idle operate runs once: the words a PROMOTION_DUE detail ends with, and the fix
    as one line naming the repo and the checkout"""
    if caller:
        command = f"run it once: gh workflow run {caller[0]} -f dry-run=false"
        return command, f"gh workflow run {caller[0]} -R {repo} -f dry-run=false"
    written = f"shipmill --repo {shlex.quote(str(repo_dir))} init --operate"
    fix = f"{written}, land it, then run it once: gh workflow run operate.yml -R {repo} -f dry-run=false"
    return "write one with `shipmill init --operate`, then run it once", fix


def deployments_forbidden_row(repo: str, unread: list[str]) -> Row:
    """DEPLOYMENTS_FORBIDDEN (#973): one notice per repo naming the environments whose
    deployments GitHub refused the token's App (no deployments: read), so their UNHEALTHY and
    PROMOTION_DUE rows weren't read this pass; never an action nor an agent's"""
    names = ", ".join(unread)
    detail = f"the GitHub App lacks deployments: read, so {names} went unread: no health or promotion check"
    fix = (
        f"the App lacks deployments: read on {repo}: grant it in the App's settings and accept it on the"
        " installation (shipmill/shipmill#968)"
    )
    return Row(DEPLOYMENTS_FORBIDDEN, repo, detail, fix)


def operations_rows(
    repo: str, repo_dir: Path, envs: list[Environment], held: bool, label: str, now: dt.datetime
) -> list[Row]:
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


Comments = list[tuple[str, str, str]]  # (login, author association, body), oldest first


class Comment(tuple[str, str, str]):
    """A comment as the decision rules read it, (login, author association, body), that also
    carries when it was posted (at) from the same read, so the PRS_OPEN row orders the answered
    pull requests by their reply's time (S-122-4) with no read of its own; at is None only when
    the read gave no time"""

    at: dt.datetime | None

    def __new__(cls, login: str, association: str, body: str, at: dt.datetime | None) -> Comment:
        made = super().__new__(cls, (login, association, body))
        made.at = at
        return made


def comment_time(value: object) -> dt.datetime | None:
    """A comment's time as a read gives it: None when the read gave none, else an ISO time"""
    if value is None:
        return None
    if not isinstance(value, str):
        raise Refused(f"error: a comment's time must be an ISO time string, got {value!r}")
    return parse_time(value)


def pr_comments(repo: str, number: int, read: Callable[[list[str]], str] = run) -> Comments:
    """A pull request's conversation comments, every page, through the REST API (a Bot's
    login carries "[bot]" there, as --bot-login does), each with its time"""
    jq = '.[] | [(.user.login // "ghost"), .author_association, (.body // ""), .created_at]'
    out = read(["gh", "api", "--paginate", f"repos/{repo}/issues/{number}/comments", "--jq", jq])
    return [
        Comment(str(c[0]), str(c[1]), str(c[2]), comment_time(c[3] if len(c) > 3 else None))
        for c in map(json.loads, out.splitlines())
    ]


def reply_time(comments: Comments, bot_login: str | None) -> dt.datetime | None:
    """S-122-4: the time of the first trusted reply (a person's, as triage_state.py's replies
    reads one) to a needs-decision item's newest question, from the comments NEEDS_DECISION
    already read; None when it has no such reply or its read gave no time"""
    asked = TRIAGE.question(comments, bot_login)
    if asked is None:
        return None
    for comment in comments[asked + 1 :]:
        if TRIAGE.replies(comment, bot_login):
            return comment.at if isinstance(comment, Comment) else None
    return None


@dataclass(frozen=True)
class Upgrades:
    """What the open shipmill-upgrade issues add to the report (spec 014)"""

    rows: list[Row]  # UPGRADE_PENDING, one per issue an agent session takes up now
    waiting: list[int]  # labelled needs-decision, the question with no trusted reply yet
    owned: frozenset[int]  # every upgrade issue: the watch reads it here, never as triage's work


def upgrade_id(issue: Issue) -> str | None:
    """The upgrade an issue proposes, from the marker on its body's first line; None without one"""
    name: str | None = TRIAGE.upgrade_id(issue.body)
    return name


ANSWERED = "answered; take up the answer"  # an upgrade or direction issue's answer, a reply or a relay


def relay_pending(comments: Comments, bot_login: str | None) -> str | None:
    """What an upgrade or direction issue with the needs-decision label off owes a relay by the
    App after its question (triage_state.py's relayed): ANSWERED, or for one out of the relay
    grammar (D-93, triage_state.py's relay_refused) "relay not counted: <reason>; ask again"
    (#1302); None without such a relay"""
    relay = TRIAGE.relayed(comments, bot_login)
    if relay is None:
        return None
    refused: str | None = TRIAGE.relay_refused(comments, bot_login, relay[0])
    return ANSWERED if refused is None else f"{TRIAGE.RELAY_NOT_COUNTED.format(reason=refused)}; ask again"


def upgrade_open(issue: Issue, level: str) -> bool:
    """Whether an upgrade issue is taken up, or waits on its question, under [autonomy] upgrade
    level: not under observe, nor once answered "not now" or closed by an open pull request"""
    return level != "observe" and UPGRADE_LATER_LABEL not in issue.labels and not issue.closing_prs


def upgrade_rows(
    issues: list[Issue],
    level: str,
    held: bool,
    comments_of: Callable[[int], Comments],
    declined_of: Callable[[str], list[int]],
    repo: str,
    bot_login: str | None = None,
) -> Upgrades:
    """The open shipmill-upgrade issues (S-014-10): level is [autonomy] upgrade, held whether
    a shipmill-hold issue is open (act then reads as propose, D-8). Under observe none is
    taken up. One answered "not now" (shipmill-upgrade-later) or with an open pull request
    closing it waits; one labelled needs-decision waits too until a trusted reply (by
    triage_state.py's rule); any other is UPGRADE_PENDING. Its detail says what the session
    does: close it as not planned when a pull request on its branch closed unmerged
    (declined_of, read only then; a merged one closed the issue already), take up the answer
    (a reply, or with the label off an answer relayed from a session after the question,
    triage_state.py's relayed), ask again when that relay is out of its grammar (D-93, #1302:
    "relay not counted: <reason>; ask again"), open the pull request (act), or ask. The id comes from the
    marker only; the fix never holds issue text (D-16)"""
    rows: list[Row] = []
    waiting: list[int] = []
    owned: set[int] = set()
    fix = skill_fix("github-ship-watch", repo)
    for issue in sorted(issues, key=lambda i: i.number):
        name = upgrade_id(issue) if UPGRADE_LABEL in issue.labels else None
        if name is None:
            continue  # not shipmill's proposal: triage reads it as any issue
        owned.add(issue.number)
        if not upgrade_open(issue, level):
            continue
        asked = TRIAGE.DECISION_LABEL in issue.labels
        if asked and TRIAGE.waits_on_decision(comments_of(issue.number), bot_login):
            waiting.append(issue.number)
            continue
        declined = declined_of(name)
        if declined:
            pr = f"#{max(declined)}"
            detail = f"{name}: pull request {pr} closed unmerged, a decline: close #{issue.number} as not planned"
        elif asked:
            detail = f"{name}: {ANSWERED}"
        elif (taken := relay_pending(comments_of(issue.number), bot_login)) is not None:
            detail = f"{name}: {taken}"
        elif level == "act" and not held:
            detail = f"{name}: open the pull request (upgrade = act)"
        else:
            under = f"act, held by {HOLD_LABEL}" if level == "act" else level
            detail = f"{name}: ask the maintainer (upgrade = {under})"
        rows.append(Row("UPGRADE_PENDING", f"#{issue.number}", detail, fix))
    return Upgrades(rows, waiting, frozenset(owned))


def is_direction(issue: dict[str, Any], bot_login: str | None = None) -> bool:
    """Whether one of the REST API's issues is a direction issue (spec 034): triage_state.py's
    direction_issue, labelled, marked, and opened by an OWNER, MEMBER, or COLLABORATOR or the
    --bot-login (D-16); a pull request is none"""
    if "pull_request" in issue:
        return False
    user = issue.get("user")
    node = {
        "body": issue.get("body") or "",
        "author": {"login": user["login"], "__typename": user.get("type")} if user else None,
        "authorAssociation": issue.get("author_association"),
        "labels": {"nodes": [{"name": label["name"]} for label in issue["labels"]]},
    }
    found: bool = TRIAGE.direction_issue(node, bot_login)
    return found


def direction_numbers(found: list[dict[str, Any]], bot_login: str | None = None) -> frozenset[int]:
    """The direction issues among the REST API's issues, by number"""
    return frozenset(int(issue["number"]) for issue in found if is_direction(issue, bot_login))


def triage_directions(triage: str) -> frozenset[int]:
    """The open direction issues triage_state.py marks on its --json lines ("direction": true),
    read from the one triage run, so keeping them out of the issue rows costs no gh call"""
    found = set()
    for line in triage.splitlines():
        row = json.loads(line)
        if row.get("direction") is True:
            found.add(int(row["number"]))
    return frozenset(found)


@dataclass(frozen=True)
class Direction:
    """What a repo's direction adds to the report (spec 034)"""

    rows: list[Row]  # DIRECTION_MISSING and DIRECTION_PENDING
    declined: int | None = None  # the newest closed direction issue, a decline, when none is open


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


def direction_found(repo: str, read: Callable[[list[str]], str] = run) -> list[dict[str, Any]]:
    """The issues labelled shipmill-direction, open and closed, through the REST API, which
    gives each author's association (gh issue list doesn't), every page: one read"""
    path = f"repos/{repo}/issues?labels={DIRECTION_LABEL}&state=all&per_page=100"
    out = read(["gh", "api", "--paginate", path, "--jq", ".[]"])
    return [json.loads(line) for line in out.splitlines() if line]


def direction_prs(repo: str, read: Callable[[list[str]], str] = run) -> list[dict[str, Any]]:
    """The pull requests from shipmill/direction, open, closed, and merged"""
    cmd = ["gh", "pr", "list", "-R", repo, "--head", DIRECTION_BRANCH, "--state", "all"]
    fields = "number,state,isCrossRepository,closedAt"
    found: list[dict[str, Any]] = json.loads(read([*cmd, "--json", fields, "-L", "100"]))
    return found


def direction_reopened(repo: str, number: int, read: Callable[[list[str]], str] = run) -> dt.datetime | None:
    """When the direction issue was last reopened, from its events, every page; None if never"""
    jq = '.[] | select(.event == "reopened") | .created_at'
    out = read(["gh", "api", "--paginate", f"repos/{repo}/issues/{number}/events", "--jq", jq])
    times = [parse_time(line) for line in out.splitlines() if line]
    return max(times) if times else None


def declined_while_open(
    question: dict[str, Any], own: list[dict[str, Any]], reopened: Callable[[], dt.datetime | None]
) -> list[int]:
    """The repo's own shipmill/direction pull requests that closed unmerged while the question
    was open (spec 034): after it was opened and after its last reopen, so a reopened issue,
    or a new one, asks again (S-034-7). reopened, the issue's events, is read only when such a
    pull request closed after the issue was opened"""
    opened = parse_time(question["created_at"])
    closed = [p for p in own if p["state"] == "CLOSED" and parse_time(p["closedAt"]) > opened]
    if not closed:
        return []
    last = reopened()
    return sorted(int(p["number"]) for p in closed if last is None or parse_time(p["closedAt"]) > last)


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
    """DIRECTION_MISSING and DIRECTION_PENDING for a repo with [agents] (spec 034). present is
    whether origin/<branch> holds docs/product.md; problems, what `shipmill product check`
    names there, is read only then. Otherwise found, the direction issues, is read: none at
    all asks for the question; a closed one with none open is a decline, no row; an open one
    (the oldest) reads prs, from the repo's own shipmill/direction only (never a fork's, D-16):
    an open one waits on the maintainer's merge, no DIRECTION_PENDING. comments_of is read for
    an issue labelled needs-decision: with no trusted reply after its question it waits, in
    NEEDS_DECISION, no DIRECTION_PENDING. With the label off it is read unless a pull request
    declined the direction: an answer relayed from a session after the question
    (triage_state.py's relayed) is the maintainer's answer too, unless it is out of its grammar
    (D-93, #1302): then DIRECTION_PENDING says "relay not counted: <reason>; ask again". Each fix
    is built from the repo, the numbers, and
    the path, never from an issue's text (D-16)"""
    subject = DIRECTION.as_posix()
    absent = f"no {subject} on origin/{branch}"
    session = skill_fix("github-ship-watch", repo)
    if present:
        named = problems()
        if not named:
            return Direction([])
        more = f" (and {len(named) - 1} more)" if len(named) > 1 else ""
        detail = f"shipmill product check refuses {subject} on origin/{branch}: {named[0]}{more}"
        return Direction([Row("DIRECTION_MISSING", subject, detail, DIRECTION_REPAIR)])
    issues = [issue for issue in found() if is_direction(issue, bot_login)]
    opened = sorted(int(issue["number"]) for issue in issues if issue["state"] == "open")
    closed = [int(issue["number"]) for issue in issues if issue["state"] == "closed"]
    if not opened and closed:
        return Direction([], max(closed))
    if not opened:
        missing = Row("DIRECTION_MISSING", subject, f"{absent}; no direction question asked yet", session)
        return Direction([missing, Row("DIRECTION_PENDING", subject, "open the direction question", session)])
    number = opened[0]  # with several open, the oldest is the question
    question = next(issue for issue in issues if int(issue["number"]) == number)
    own = [p for p in prs() if p["isCrossRepository"] is False]
    waiting = sorted(int(p["number"]) for p in own if p["state"] == "OPEN")
    if waiting:
        pr = waiting[-1]
        detail = f"{absent}; pull request #{pr} adds it, for the maintainer to merge"
        return Direction(
            [Row("DIRECTION_MISSING", subject, detail, f"review and merge https://github.com/{repo}/pull/{pr}")]
        )
    answer = f"answer the direction question: https://github.com/{repo}/issues/{number}"
    asked = TRIAGE.DECISION_LABEL in {label["name"] for label in question["labels"]}
    if asked and TRIAGE.waits_on_decision(comments_of(number), bot_login):
        detail = f"{absent}; the direction question #{number} waits on the maintainer"
        return Direction([Row("DIRECTION_MISSING", subject, detail, answer)])
    declined_own = declined_while_open(question, own, lambda: reopened_of(number))
    if declined_own:
        pr = declined_own[-1]
        stands = f"pull request #{pr} for #{number} closed unmerged"
        pending = f"pull request #{pr} closed unmerged, a decline: close #{number} as not planned"
    elif asked:
        stands, pending = f"#{number} has the maintainer's answer", ANSWERED
    elif (taken := relay_pending(comments_of(number), bot_login)) is not None:
        answered = taken == ANSWERED
        stands = f"#{number} has the maintainer's answer" if answered else f"#{number}'s relay was not counted"
        pending = taken
    else:
        stands, pending = f"#{number} is open, its question not asked", "ask the maintainer"
    return Direction(
        [
            Row("DIRECTION_MISSING", subject, f"{absent}; {stands}", answer),
            Row("DIRECTION_PENDING", f"#{number}", pending, session),
        ]
    )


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
            lambda n: pr_comments(repo, n, read),
            bot_login,
            lambda n: direction_reopened(repo, n, read),
        )
    except PypiWait as wait:
        return Direction([pypi_wait_row(wait.version, "the direction")])


def declined_prs(repo: str, name: str) -> list[int]:
    """The pull requests from the repo's own upgrade branch that closed without merging. gh's
    closed state lists merged ones too, which GitHub tells apart as MERGED; a fork's branch of
    the same name is anyone's, so it never declines (D-16)"""
    cmd = ["gh", "pr", "list", "-R", repo, "--head", f"{UPGRADE_BRANCH}{name}", "--state", "closed"]
    found = json.loads(run([*cmd, "--json", "number,state,isCrossRepository", "-L", "100"]))
    return declined(found)


def declined(found: list[dict[str, Any]]) -> list[int]:
    """gh pr list's closed pull requests that closed unmerged, from the repo itself"""
    return sorted(int(p["number"]) for p in found if p["state"] == "CLOSED" and p["isCrossRepository"] is False)


# -- the land window (spec 056) ---------------------------------------------------------------

QUEUED_DEFAULT = "land-queued"  # [land.window] queued_label's default, shipmill's land_window.DEFAULT_QUEUED_LABEL
LABELED_LAST = 100  # a queued pull request's newest label events read, for when its queued_label was added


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


def queued_label_310(text: str, policy: Path) -> str | None:
    tables = toml_tables(text)
    unreadable = Refused(
        f"error: {policy}: can't read [land.window] on Python 3.10: use 3.11+ or a plain [land.window] table"
    )
    if re.search(r"^\s*[\"']?land[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE):
        raise unreadable
    if re.search(r"^\s*[\"']?window[\"']?\s*[.=]", tables.get("land", ""), re.MULTILINE):
        raise unreadable
    if "land.window" not in tables:
        return None
    body = tables["land.window"]
    label = toml_string(body, "queued_label")
    if label is None and re.search(r"^\s*[\"']?queued_label[\"']?\s*=", body, re.MULTILINE):
        raise unreadable
    if label is not None and not label.strip():
        raise Refused(f"error: {policy}: [land.window] queued_label must be a non-empty string, got {label!r}")
    return QUEUED_DEFAULT if label is None else label


@dataclass(frozen=True)
class Window:
    """What the watch reads of `shipmill window --json`: open now, the next opening when closed,
    when the spacing allows the next held merge, each in the window's zone, and the last held
    merge and the spacing that time comes from"""

    timezone: str
    open: bool
    opens: dt.datetime | None
    next_merge: dt.datetime  # shown only: past the spacing it is that run's own now (#2089)
    last_held_merge: dt.datetime | None
    spacing_minutes: int

    def due(self, now: dt.datetime) -> bool:
        """Open, and the spacing lets the next held merge through at now, on the caller's clock:
        no held merge, no spacing, or the last held merge plus the spacing at now or earlier"""
        if not self.open:
            return False
        if self.last_held_merge is None or self.spacing_minutes == 0:
            return True
        return self.last_held_merge + dt.timedelta(minutes=self.spacing_minutes) <= now


def parse_window(text: str) -> Window | None:
    """`shipmill window --json`'s object, None for `configured: false`; anything else it prints
    stops the watch"""
    what = "shipmill window --json"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: {what} printed no JSON: {exc}") from None
    if not isinstance(data, dict) or not isinstance(data.get("configured"), bool):
        raise Refused(f"error: {what} printed {text[:200]!r}, not a window")
    if not data["configured"]:
        return None
    if not isinstance(data.get("open"), bool) or not isinstance(data.get("timezone"), str):
        raise Refused(f"error: {what} printed {text[:200]!r}, without open or timezone")

    def moment(key: str, missing: bool) -> dt.datetime | None:
        found = data.get(key)
        if found is None and missing:
            return None
        try:
            when = dt.datetime.fromisoformat(found) if isinstance(found, str) else None
        except ValueError:
            when = None
        if when is None or when.tzinfo is None:
            raise Refused(f"error: {what} printed {key} {found!r}, not a time with a zone")
        return when

    next_merge = moment("next_merge", False)
    assert next_merge is not None  # moment() refuses a missing one
    for key in ("spacing_minutes", "last_held_merge"):
        if key not in data:
            raise Refused(f"error: {what} printed no {key}: {text[:200]!r}")
    spacing = data["spacing_minutes"]
    if not isinstance(spacing, int) or isinstance(spacing, bool) or spacing < 0:
        raise Refused(f"error: {what} printed spacing_minutes {spacing!r}, not a whole number of minutes")
    opens, last = moment("opens", True), moment("last_held_merge", True)
    return Window(data["timezone"], data["open"], opens, next_merge, last, spacing)


def window_run(
    repo_dir: Path, branch: str, tool: str | None, execute: Callable[[list[str]], str] = pinned_run
) -> Window | None:
    """`shipmill window --json` at the default branch; PypiWait passes through"""
    ref = f"origin/{branch}"
    return parse_window(execute([*shipmill_cli(tool), "--repo", str(repo_dir), "window", "--json", "--ref", ref]))


@dataclass(frozen=True)
class Queued:
    """A pull request carrying queued_label: its title, and when the label was last added"""

    number: int
    title: str
    since: dt.datetime


@dataclass(frozen=True)
class Queue:
    """The land window's queue (spec 056): the window, now, and the open pull requests carrying
    its queued_label, by number"""

    window: Window
    now: dt.datetime
    entries: dict[int, Queued]


def queued_since(
    repo: str, numbers: Sequence[int], label: str, read: Callable[[list[str]], str] = run
) -> dict[int, Queued]:
    """Each pull request's title and the newest LabeledEvent adding label, from its newest
    LABELED_LAST label events, in one GraphQL query per COMMENTS_CHUNK pull requests; one whose
    events hold none adding it is refused"""
    owner, _, name = repo.partition("/")
    wanted = sorted(set(numbers))
    found: dict[int, Queued] = {}
    events = (
        f"timelineItems(itemTypes: [LABELED_EVENT], last: {LABELED_LAST})"
        " { nodes { ... on LabeledEvent { createdAt label { name } } } }"
    )
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        chunk = wanted[start : start + COMMENTS_CHUNK]
        parts = " ".join(f"n{n}: pullRequest(number: {n}) {{ title {events} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = json.loads(
            read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
        )
        repository = data.get("data", {}).get("repository") if isinstance(data, dict) else None
        if not isinstance(repository, dict):
            raise Refused(f"error: gh api graphql printed {str(data)[:200]} for the queued pull requests' labels")
        for n in chunk:
            item = repository.get(f"n{n}")
            nodes = item.get("timelineItems", {}).get("nodes") if isinstance(item, dict) else None
            if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not isinstance(nodes, list):
                raise Refused(f"error: gh api graphql printed {str(item)[:200]} for {repo}#{n}")
            added = [
                parse_time(str(e["createdAt"]))
                for e in nodes
                if isinstance(e, dict) and isinstance(e.get("label"), dict) and e["label"].get("name") == label
            ]
            if not added:
                raise Refused(
                    f"error: {repo}#{n} carries {label} but none of its newest {LABELED_LAST} label events adds it;"
                    f" remove {label} from {repo}#{n} and add it again"
                )
            found[n] = Queued(n, item["title"], max(added))
    return found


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
) -> tuple[Queue | None, list[Row]]:
    """The queue, for a config with [land.window] and an open non-draft pull request carrying
    its queued_label; `shipmill window` and the label events are read only then. The PYPI_WAIT
    row stands in its place while PyPI doesn't serve the pinned shipmill (#597)"""
    label = None if text is None else queued_label(text, POLICY)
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


def utc_stamp(moment: dt.datetime) -> str:
    return moment.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")


def land_rows(queue: Queue, numbers: Sequence[int], repo: str) -> list[Row]:
    """S-056-9, S-056-10: the queued pull requests, oldest first by when queued_label was last
    added; while the window is open and next_merge is now or earlier, the oldest is LAND_DUE (an
    action, the landing session's), and each other one LAND_QUEUED, report only, with why it waits.
    Whether next_merge has come is judged by Window.due on the watch's clock, never by next_merge
    itself: `shipmill window` runs after the watch took now and, past the spacing, prints its own
    later now as next_merge, which stays for the spacing reason only (#2089)"""
    entries = sorted((queue.entries[n] for n in numbers), key=lambda e: (e.since, e.number))
    window = queue.window
    due = window.due(queue.now)
    rows = []
    for i, entry in enumerate(entries):
        since = f"queued since {utc_stamp(entry.since)}"
        if due and i == 0:
            detail = f"{entry.title}: the land window is open; {since}"
            rows.append(Row("LAND_DUE", f"#{entry.number}", detail, skill_fix("github-pr-triage", repo)))
            continue
        if due:
            why = f"behind #{entries[0].number}"
        elif window.open:
            why = f"spacing: the next held merge after {window.next_merge:%H:%M} {window.timezone}"
        elif window.opens is None:
            why = "the land window is closed and doesn't open within a week"
        else:
            why = f"the land window opens {window.opens:%Y-%m-%d %H:%M} {window.timezone}"
        rows.append(Row("LAND_QUEUED", f"#{entry.number}", f"{entry.title}: {why}; {since}"))
    return rows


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
) -> list[Row]:
    """The intake rows from triage_state.py's exit code and --json lines, and the open pull
    requests (number, isDraft, isCrossRepository, labels, headRefOid, assignees, author). Each pull
    request is UNTRUSTED (with trusted_only, a head in a fork), else waiting on a decision
    (labelled, no reply; its comments are read only then), else VETOED (labelled decided with
    an unanswered trusted veto, triage_state.py's rule; its comments are read only then), else,
    a draft the bot_login authored (D-67, #914; its author and comments are read only for a draft),
    AGENT_DRAFT, or AGENT_DRAFT_HELD while a hold comment names an item still open (hold_states,
    triage_state.py's upstream_states by default, reads their states) or its question waits too,
    else in no row when a person's draft, else in PRS_PARKED as WITH_PERSON #N (@login ...) when a person's
    item with an assignee (pr_people, #853), else in the land window's queue, else in PRS_PARKED
    as TO_MERGE #N when land is propose and it is labelled shipmill-ready, waiting on a person's
    merge (S-061-11), else in PRS_OPEN, the answered needs-decision ones first by their reply's
    time, oldest first, from the comments already read (S-122-4). closed_prs are the closed and
    merged pull requests labelled decided in the veto window (number, isCrossRepository):
    each with such a veto is VETOED too, save a fork's with trusted_only. VETOED issues and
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
    pull request PRS_OPEN would list that is in it is in LAND_DUE or LAND_QUEUED instead"""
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
    vetoed = list(counts.get(VETOED, []))
    ready: list[tuple[int, str]] = []
    parked: list[tuple[int, list[str]]] = []  # #853: a person's pull request, with whom it waits on
    drafts: list[int] = []  # D-67: the App's own drafts with nothing open on them (#914)
    held: list[tuple[int, str]] = []  # and the ones still held, with what holds each
    queued: list[int] = []  # spec 056: the ones in the land window's queue, out of PRS_OPEN
    to_merge: list[int] = []  # S-061-11: under land = "propose", the ones labelled shipmill-ready
    waits: list[tuple[int, list[str]]] = []  # spec 041: held by a Depends on line naming an open item
    answers: dict[int, dt.datetime | None] = {}  # S-122-4: the answered needs-decision ones, by reply time
    linked = depends_holds([p for p in prs if not (trusted_only and p["isCrossRepository"])], repo, hold_states)
    for pr in prs:
        number = int(pr["number"])
        labels = {label["name"] for label in pr["labels"]}
        mine = own_draft(pr, bot_login)
        if trusted_only and pr["isCrossRepository"]:
            untrusted.append(number)
        elif TRIAGE.DECISION_LABEL in labels and TRIAGE.waits_on_decision(asked_in := comments_of(number), bot_login):
            waiting.append(number)
            if mine:
                held.append((number, "question"))
        elif TRIAGE.DECIDED_LABEL in labels and TRIAGE.vetoed(comments_of(number), bot_login) is not None:
            vetoed.append(number)
        elif mine:
            hold = (
                linked[number][0]
                if number in linked
                else open_hold(comments_of(number), repo, number, hold_states, bot_login=bot_login)
            )
            if hold is None:
                drafts.append(number)
            else:
                held.append((number, hold))
        elif pr["isDraft"]:
            continue  # a person's draft is theirs until marked ready: it starts no session (D-67)
        elif number in linked:
            waits.append((number, linked[number]))  # spec 041: never handed to land while it waits
        elif people := pr_people(pr):
            parked.append((number, people))
        elif queue is not None and number in queue.entries:
            queued.append(number)
        elif land == "propose" and READY_LABEL in labels:
            to_merge.append(number)  # S-061-11: reviewed and labelled, it waits on a person's merge
        else:
            ready.append((number, head_sha(pr)))
            if TRIAGE.DECISION_LABEL in labels:  # S-122-4: its question has a trusted reply, so it is not waiting
                answers[number] = reply_time(asked_in, bot_login)
    for pr in closed_prs:
        number = int(pr["number"])
        if trusted_only and pr["isCrossRepository"]:
            continue  # a fork's closed pull request starts no unattended session (D-16)
        if TRIAGE.vetoed(comments_of(number), bot_login) is not None:
            vetoed.append(number)
    if queue is not None and queued:
        rows += land_rows(queue, queued, repo)
    if ready:
        listed = " ".join(f"#{n}" for n in answered_first([n for n, _ in ready], answers))
        rows.append(Row("PRS_OPEN", repo, listed, land_fix(land, repo), tuple(sorted(ready))))
    parts = []
    if parked:
        parts.append("WITH_PERSON " + " ".join(f"#{n} ({' '.join(people)})" for n, people in sorted(parked)))
    if to_merge:
        parts.append("TO_MERGE " + " ".join(f"#{n}" for n in sorted(to_merge)))
    if waits:
        parts.append("WAITS_ON " + " ".join(f"#{n} ({' '.join(on)})" for n, on in sorted(waits)))
    if parts:
        rows.append(Row("PRS_PARKED", repo, "; ".join(parts)))
    if drafts:
        fix = f"mark each ready, then land it: {skill_fix('github-pr-triage', repo)}"
        rows.append(Row("AGENT_DRAFT", repo, " ".join(f"#{n}" for n in sorted(drafts)), fix))
    if held:
        rows.append(Row("AGENT_DRAFT_HELD", repo, " ".join(f"#{n} ({why})" for n, why in sorted(held))))
    if vetoed:
        named = " ".join(f"#{n}" for n in sorted(set(vetoed)))
        take_up = f"take up each veto (needs-decision.md): {skill_fix('github-issue-triage', repo)}"
        rows.append(Row(VETOED, repo, named, take_up))
    if waiting:
        named = " ".join(f"#{n}" for n in sorted(set(waiting)))
        rows.append(Row("NEEDS_DECISION", repo, named, f"answer the needs-decision question on {repo} {named}"))
    if untrusted:
        review = (
            f"review them in an interactive session: {skill_fix('github-issue-triage', repo)} for issues,"
            f" {skill_fix('github-pr-triage', repo)} for pull requests"
        )
        rows.append(Row("UNTRUSTED", repo, " ".join(f"#{n}" for n in sorted(set(untrusted))), review))
    return rows


def head_sha(pr: dict[str, Any]) -> str:
    """An open pull request's headRefOid, 40 lowercase hex characters, or refused (#546)"""
    sha = pr.get("headRefOid")
    if not isinstance(sha, str) or HEAD_SHA.fullmatch(sha) is None:
        raise Refused(f"error: gh pr list printed #{pr['number']} with headRefOid {sha!r}, not a commit SHA")
    return sha


def pr_people(pr: dict[str, Any]) -> list[str]:
    """#853: whom an open pull request waits on as a person's item, as @login: its assignees
    when it is labelled human or role:<name> (triage_state.py's rule, compared
    case-insensitively); empty for one without the label, or with it and no assignee yet, which
    stays a session's to assign. Its assignees are read only then, as gh pr list prints them,
    objects with a login; anything else is refused"""
    if not TRIAGE.item_roles({"labels": {"nodes": pr["labels"]}}):
        return []
    found = pr.get("assignees")
    logins = isinstance(found, list) and all(
        isinstance(a, dict) and isinstance(a.get("login"), str) and LOGIN.match(a["login"]) for a in found
    )
    if not isinstance(found, list) or not logins:
        raise Refused(f"error: gh pr list printed #{pr['number']}'s assignees as something other than a list of logins")
    return [f"@{a['login']}" for a in found]


Ref = tuple[str, str, int]  # owner, name, number
HoldStates = Callable[[set[Ref]], dict[Ref, str]]  # each held-on item's state, as triage_state.py's ref_state reads it
HOLD_CLOSED = frozenset({*TRIAGE.CLOSED_STATES, "CLOSED_UNMERGED"})  # a hold on one of these holds nothing


def pr_author(pr: dict[str, Any]) -> str:
    """An open pull request's author as REST and --bot-login spell it: gh prints an App's login
    as app/<slug> (is_bot true), its REST login is <slug>[bot]; a deleted account's is ghost.
    Anything but an object with a string login is refused"""
    author = pr.get("author")
    if author is None:
        return GHOST
    if not isinstance(author, dict) or not isinstance(author.get("login"), str):
        raise Refused(f"error: gh pr list printed #{pr['number']}'s author as something other than a login")
    login = author["login"]
    if login.startswith("app/"):
        return f"{login[len('app/') :]}[bot]"
    return f"{login}[bot]" if author.get("is_bot") is True and not login.endswith("[bot]") else login


def own_draft(pr: dict[str, Any], bot_login: str | None) -> bool:
    """D-67 (#914): an open draft the --bot-login authored, which a gate session resumes once
    nothing on it is open; a person's draft, or any draft without --bot-login, is its author's.
    The author is read only for a draft"""
    return bot_login is not None and pr["isDraft"] is True and TRIAGE.same_login(pr_author(pr), bot_login)


def depends_holds(
    prs: Sequence[dict[str, Any]], repo: str, hold_states: HoldStates | None = None
) -> dict[int, list[str]]:
    """Spec 041: each pull request whose body's Depends on lines (triage_state.py's
    dependency_refs, a plain #N of the repo itself) name an item still open, with those items
    as owner/repo#N, sorted; the states read once for every pull request, only when one names
    an item. One whose state can't be read holds, so a failed read never hands it to land"""
    owner, _, name = repo.partition("/")
    named: dict[int, set[Ref]] = {}
    for pr in prs:
        number = int(pr["number"])
        spelled = TRIAGE.dependency_refs({"body": pr.get("body") or ""}, (owner, name))
        folded = {TRIAGE.fold(r): r for r in spelled}  # one spelling per item, case ignored
        refs = {r for f, r in folded.items() if f != TRIAGE.fold((owner, name, number))}
        if refs:
            named[number] = refs
    if not named:
        return {}
    wanted = set().union(*named.values())
    states = (hold_states or (lambda asked: TRIAGE.upstream_states(asked)[0]))(wanted)
    found = {}
    for number, refs in named.items():
        still = sorted(r for r in refs if states.get(r) not in HOLD_CLOSED)
        if still:
            found[number] = [f"{o}/{n}#{k}" for o, n, k in still]
    return found


def answered_first(numbers: list[int], answers: dict[int, dt.datetime | None]) -> list[int]:
    """S-122-4: PRS_OPEN's order: first the answered needs-decision pull requests, oldest reply
    first, then the rest in their order; one whose read gave no reply time has nothing to order
    by and stays with the rest (every read of GitHub's gives one)"""
    timed = sorted((at, n) for n in numbers if (at := answers.get(n)) is not None)
    first = [n for _, n in timed]
    return first + [n for n in numbers if n not in first]


def open_hold(
    comments: Comments, repo: str, number: int, hold_states: HoldStates | None = None, *, bot_login: str | None
) -> str | None:
    """The first item a hold comment on an agent's draft (#number) names that is still open,
    as owner/repo#N, triage_state.py's hold_refs rule ("waits on #12", "blocked by o/r#5",
    never the draft itself), its states read only when one is named; None when every one is
    closed or merged, or none is named. Only a comment by an OWNER, MEMBER, or COLLABORATOR or
    the bot_login holds (D-16, #2534): an outsider's hold sentence never keeps a draft from
    resuming. One whose state can't be read holds, so a failed read never resumes a draft"""
    owner, _, name = repo.partition("/")
    nodes = [{"body": body} for author, association, body in comments if TRIAGE.trusted(author, association, bot_login)]
    refs = set(TRIAGE.hold_refs({"number": number, "comments": {"nodes": nodes}}, (owner, name)))
    if not refs:
        return None
    states = (hold_states or (lambda wanted: TRIAGE.upstream_states(wanted)[0]))(refs)
    still = sorted(r for r in refs if states.get(r) not in HOLD_CLOSED)
    return None if not still else f"{still[0][0]}/{still[0][1]}#{still[0][2]}"


def person_logins(row: dict[str, Any]) -> list[str]:
    """Whom a WITH_PERSON line waits on, as shown: its assignees as @login, then its teams as
    @org/team. assignees is a list of logins; teams (spec 036, absent from a line read without
    --role flags) a list of teams, and the assignees may be empty only with a team. Anything
    else is malformed"""
    found = row.get("assignees")
    teams = row.get("teams", [])
    logins = isinstance(found, list) and all(isinstance(p, str) and LOGIN.match(p) for p in found)
    named = isinstance(teams, list) and all(isinstance(t, str) and TRIAGE.TEAM.fullmatch(t) for t in teams)
    if not isinstance(found, list) or not logins or not named or not (found or teams):
        raise Refused(f"error: triage_state.py printed a WITH_PERSON line without its assignees or teams: {row!r}")
    return [*(f"@{p}" for p in found), *teams]


def open_issue(number: int, waits_on: dict[int, list[str]]) -> str:
    """An ISSUES_OPEN issue as #N, a person's item with whom it waits on: #N (@a @b @org/team)"""
    people = waits_on.get(number)
    return f"#{number}" if people is None else f"#{number} ({' '.join(people)})"


def land_fix(land: str | None, repo: str) -> str | None:
    """PRS_OPEN's fix by the effective [autonomy] land level, as `shipmill status` words it
    (S-040-11): without [agents] no gate lands them; under observe no session does; under
    propose a session reviews them and a person merges the ones labelled shipmill-ready; under
    act the gate lands them, so there is nothing to clear"""
    by_hand = f"or land them by hand: {skill_fix('github-pr-triage', repo)}"
    if land is None:
        return f"add [agents] to {POLICY} for a gate to land them, {by_hand}"
    if land == "observe":
        return f'set land = "propose" or "act" in [autonomy], {by_hand}'
    if land == "propose":
        merge = f"merge each pull request labelled {READY_LABEL} once you have read it"
        return f'{merge}, or set land = "act" in [autonomy] in {POLICY}'
    return None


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
) -> list[str]:
    """triage_state.py's command line: with the config's [product] home as --home (spec 038),
    each of roles, a --role flag's NAME=FILLER[,FILLER...] value, as its own --role (spec
    036), each of labels as a --label, which reads only the open issues carrying one
    (spec 046), parked, the config's [agents] parked_days, as --parked-days when not 0
    (spec 092), patch, the gate's snapshot.json, as --patch (spec 103), by_number as
    --open-by-number, which reads the same open issues beside each other (#1995), and wip, the
    config's [agents] wip, as --wip (spec 130, S-130-9)"""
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
    return cmd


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
) -> tuple[int, str]:
    """triage_state.py's exit code (0 or 1) and its --json lines; with patch, each of its
    patch drift lines goes on to stderr (spec 103, S-103-21); with wip, its last line is the
    room under it (S-130-9), which the caller takes off"""
    cmd = triage_command(repo, bot_login, trusted_only, home, roles, labels, parked, patch, by_number, wip)
    return triage_result(triage_in_process(cmd), patch)


def triage_in_process(
    cmd: Sequence[str], main: Callable[[Sequence[str]], int] = triage.main
) -> subprocess.CompletedProcess[str]:
    """S-148-7: triage_command's run, triage_state.py's main called in this process on the words
    after its program, starting no process: its stdout, stderr and exit code returned as its
    process returned them, a SystemExit's code as the interpreter exits with it, and any other
    exception as its traceback on stderr with exit 1, as the child died with them. Only this
    thread's output is taken (thread_output.captured), so a read on another of the watch's threads
    still writes to the watch's own streams. main stands in for triage's"""
    return main_in_process(TRIAGE_STATE.name, main, list(cmd[2:]))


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
    queue_of: Callable[[list[dict[str, Any]]], tuple[Queue | None, list[Row]]] | None = None,
    reads: IntakeReads | None = None,
) -> list[Row]:
    """The intake rows from triage_run's exit code and lines, the open pull requests, and the
    closed and merged ones labelled decided and updated in the veto window (spec 030);
    land is the effective [autonomy] land level, None without [agents]; directions are the
    open direction issues, never in the issue rows (spec 034). The pull requests' reads are
    intake_reads' with read and queue_of, or reads when given, read before (#1469)"""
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
    )


@dataclass(frozen=True)
class IntakeReads:
    """What intake reads of the pull requests, none of it from triage_state.py"""

    prs: list[dict[str, Any]]
    closed: list[dict[str, Any]]
    comments: dict[int, Comments]
    queue: Queue | None
    waits: list[Row]


def intake_reads(
    repo: str,
    bot_login: str | None,
    trusted_only: bool,
    now: dt.datetime,
    read: Callable[[list[str]], str] = run,
    queue_of: Callable[[list[dict[str, Any]]], tuple[Queue | None, list[Row]]] | None = None,
) -> IntakeReads:
    """The open pull requests, the closed and merged ones labelled decided in the veto window,
    and the comments of every pull request intake may ask about, a labelled open one or a
    closed one, save a fork's with trusted_only: one batched read, not one read each (#842).
    queue_of reads the land window's queue from the open pull requests (spec 056, land_queue),
    with its PYPI_WAIT row"""
    prs = json.loads(read(["gh", "pr", "list", "-R", repo, "--json", PR_FIELDS, "-L", "100"]))
    closed = decided_prs(repo, now, read)
    wanted = [pr for pr in prs if asked(pr) or own_draft(pr, bot_login)] + list(closed)
    numbers = [int(pr["number"]) for pr in wanted if not (trusted_only and pr["isCrossRepository"])]
    comments = batched_comments(repo, numbers, read)
    queue, waits = (None, []) if queue_of is None else queue_of(prs)
    return IntakeReads(prs, closed, comments, queue, waits)


def decided_prs_command(repo: str, now: dt.datetime) -> list[str]:
    """gh's list of the closed and merged pull requests labelled decided and updated in
    triage_state.py's veto window (a veto comment updates one): gh's closed state lists merged
    ones too"""
    since = (now - TRIAGE.VETO_WINDOW).astimezone(TRIAGE.UTC).strftime("%Y-%m-%d")
    cmd = ["gh", "pr", "list", "-R", repo, "--state", "closed", "--label", TRIAGE.DECIDED_LABEL]
    return [*cmd, "--search", f"updated:>={since}", "--json", "number,isCrossRepository", "-L", str(ISSUE_LIMIT)]


def decided_prs(repo: str, now: dt.datetime, read: Callable[[list[str]], str] = run) -> list[dict[str, Any]]:
    """The pull requests decided_prs_command lists; as many as its limit is refused"""
    found: list[dict[str, Any]] = json.loads(read(decided_prs_command(repo, now)))
    if len(found) >= ISSUE_LIMIT:
        raise Refused(f"error: {repo} has {ISSUE_LIMIT}+ closed pull requests labelled {TRIAGE.DECIDED_LABEL}")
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


def spec_rows(repo: str, repo_dir: Path, branch: str, triage: str, read: Callable[[list[str]], str] = run) -> list[Row]:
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
    rows: list[Row] = []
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

    rows: list[Row]  # PLANS, one row for every plan state that needs a session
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


def intake_goals(item: int | str | None) -> str:
    """#1866: how an --item or --open-items (item None) read runs intake_state.py's goals. Only a
    goal id's read reads them whole, spec 027's report (retro.py gather --goals) among them, for
    its GOAL_STATE and PLANS rows; an issue or pull request number's reads the goal proposals'
    states alone, the only goal-state part `shipmill status --item` reads of a number; and
    --open-items' reads no goal's row, as none names an issue or pull request"""
    if isinstance(item, str):
        return ALL_GOALS
    return NO_GOALS if item is None else GOAL_PROPOSALS


def report_goals(host: bool) -> str:
    """D-165 (#2488): how report_rows runs intake_state.py's goals. The full report (host) reads
    them whole, spec 027's goal report among them, for its GOALS, PLANS, and DIRECTION_DUE rows;
    a read without the host's rows (the sweep, tiers 5 and 7) reads no goal's trigger, so no gate
    tick runs retro.py gather --goals or takes its report.lock"""
    return ALL_GOALS if host else NO_GOALS


def intake_after_fetch(item: int | str | None) -> bool:
    """#1975: whether an --item or --open-items (item None) read's intake read waits for the
    landing branch's fetch. Only a goal id's does: its goals' report runs retro.py, which checks
    the checkout against origin/HEAD; without the goal triggers (intake_goals) intake_state.py
    fetches nothing, its direction read at origin/HEAD as the last fetch left it (#2270), so it
    starts beside the repo view and the fetch, not after them"""
    return intake_goals(item) == ALL_GOALS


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
    --no-goal-triggers, and with NO_GOALS, --plans --projects --no-goal-triggers (intake_goals,
    #1866; the sweep's read, D-165). With config, this watch's --config, also --config config,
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
        if ours or (not trusted_only and row.get("association") in TRUSTED_ASSOCIATIONS):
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
    (PLAN_DUE, PLAN_MALFORMED, PLAN_ANSWERED, PLAN_ACCEPTED, PLAN_DONE, PLAN_HOLD_MET,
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


def plans_waiting(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[Row]:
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
        if ours or (not trusted_only and association in TRUSTED_ASSOCIATIONS):
            waiting.append(f"#{row['number']}")
    return [Row(PLAN_OPEN, repo, " ".join(waiting), PLAN_OPEN_FIX)] if waiting else []


def plans_held(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[Row]:
    """S-098-13: PLAN_HELD from intake_state.py --plans --json's lines, the plan issues it reads
    PLAN_HELD, each `#N until <condition>` as its hold object names the condition, trusted as
    plans_waiting trusts a plan (D-16). Read in an --item or --open-items read only (#2224): the
    full report lists no held plan (spec 098's Out of scope). A condition intake_state.py could not have written
    (not a date, an item, or release) is refused, so no issue's text reaches the row"""
    held: list[str] = []
    for line in text.splitlines():
        row = plan_line(line)
        if row is None or row["kind"] != "plan" or row["state"] != PLAN_HELD:
            continue
        hold, association = row.get("hold"), row.get("association")
        until = hold.get("until") if isinstance(hold, dict) else None
        if not isinstance(until, str) or HELD_UNTIL.fullmatch(until) is None:
            raise Refused(f"error: intake_state.py printed a malformed held plan row: {line[:200]!r}")
        if association is not None and not isinstance(association, str):
            raise Refused(f"error: intake_state.py printed a malformed plan row: {line[:200]!r}")
        ours = bot_login is not None and row["author"].lower() == bot_login.lower()
        if ours or (not trusted_only and association in TRUSTED_ASSOCIATIONS):
            held.append(f"#{row['number']} until {until}")
    return [Row(PLAN_HELD, repo, "; ".join(held))] if held else []


def plans_filed(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[Row]:
    """#1724: PLAN_FILED from intake_state.py --plans --json's lines, the accepted plans it reads
    PLAN_FILED whose note names kept items of this repo with another parent (D-114: named, never
    the plan's sub-issues), each `#N(another parent: #a, #b)`, trusted as plans_waiting trusts a
    plan (D-16); `shipmill status --item` and queue read what such a plan waits on from it.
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
        if ours or (not trusted_only and association in TRUSTED_ASSOCIATIONS):
            filed.append(f"#{row['number']}(another parent: {found.group(1)})")
    return [Row(PLAN_FILED, repo, "; ".join(filed))] if filed else []


def item_states(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[Row]:
    """S-106-25: in an --item read, and through open_item_states all but GOAL_STATE in an
    --open-items read (#2224), from intake_state.py --plans --goals --projects --json's lines,
    the rows `shipmill status --item` reads a goal's, a plan's, and a project head's
    condition from, each part a fixed form of ids, numbers, states, and dates (D-16):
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
        if not (ours or (not trusted_only and association in TRUSTED_ASSOCIATIONS)):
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


def open_item_states(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[Row]:
    """#2098, #2224: in an --open-items read, the held plans' PLAN_HELD row (plans_held) and of
    item_states' rows all but GOAL_STATE (#1866: the read runs no goal's trigger), from the same
    intake_state.py --plans --projects run, so `shipmill queue` reads a plan, a project head, and
    an accepted opportunity as `shipmill status --item` does (S-094-8, S-098-13, S-106-25),
    GOAL_PROPOSED only where intake_state.py reads it (S-106-24); no read of its own, trusted as
    those rows trust (D-16). A plan issue's line that plans_held or item_states refuses (its
    held condition or answer date can't be read, or a held plan's association isn't a string)
    is left out of these rows, said on stderr, so its plan reads as triage reads it and the
    rest of the read stands, as before #2224; an --item read refuses it. Any other line is
    refused as plans_rows and item_states refuse it"""
    lines = text.splitlines()
    kept = lines[:1]  # the autonomy line, which feedback_rows checks on every read
    for line in lines[1:]:
        row = plan_line(line) if goal_line(line) is None else None
        if row is None or row["kind"] != "plan":
            kept.append(line)
            continue
        try:
            plans_held(line, repo, bot_login, trusted_only)
            item_states("\n".join([*lines[:1], line]), repo, bot_login, trusted_only)
        except Refused as refused:
            sys.stderr.write(f"{refused}; the --open-items read leaves that line out\n")
            continue
        kept.append(line)
    read = "\n".join(kept)
    states = [r for r in item_states(read, repo, bot_login, trusted_only) if r.state != GOAL_STATE]
    return [*plans_held(read, repo, bot_login, trusted_only), *states]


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


def goals_row(text: str, repo: str) -> list[Row]:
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
        if not (ours or issue.get("author_association") in TRUSTED_ASSOCIATIONS):
            continue
        if issue.get("state") == "open" or issue.get("state_reason") == "not_planned":
            found.add(title_key(issue["title"]))
    return frozenset(found)


def direction_due_rows(
    text: str, repo: str, bot_login: str | None = None, read: Callable[[list[str]], str] = run
) -> list[Row]:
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
) -> list[Row]:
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

    rows: list[Row]  # SPEC_DUE and FEEDBACK_DUE, at most one of each per repo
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
    if row["association"] in TRUSTED_ASSOCIATIONS:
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
    reads as UNTRUSTED, whose "Depends on" lines an outsider wrote, and no closed one (a
    closed VETOED issue's line says "closed": true)"""
    numbers = set()
    for line in triage.splitlines():
        row = json.loads(line)
        if row["state"] not in NOT_CHAIN_STARTS and row.get("closed") is not True:
            numbers.add(int(row["number"]))
    return [f"{repo}#{n}" for n in sorted(numbers)]


def chain_no_gate_rows(shown: object) -> list[Row]:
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


def chain_cycle_rows(repo: str, shown: object) -> list[Row]:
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


def chain_stalled_rows(shown: object) -> list[Row]:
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


def chain_unreadable_row(repo: str, starts: list[str], error: str) -> Row:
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
) -> list[Row]:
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


def upstream_unreadable_row(repo: str, repo_dir: Path, error: str) -> Row:
    """UPSTREAM_UNREADABLE: upstream_state.py failed (a gh error, a `shipmill gh --product`
    refusal, a config it refuses), so the reports weren't read; the rest of the watch stands,
    as for CHAIN_UNREADABLE. The detail is the error's first line; the fix reruns the script in
    the checkout to see it, from the repo and the path alone"""
    lines = [line.strip() for line in error.splitlines() if line.strip()]
    first = next((line for line in lines if line.startswith("error:")), lines[0] if lines else "no error output")
    fix = f"see why: uv run --directory {repo_dir} --no-project python {UPSTREAM_STATE} {repo}"
    return Row("UPSTREAM_UNREADABLE", repo, first, fix)


def upstream_report_rows(repo: str, code: int, text: str) -> list[Row]:
    """UPSTREAM_DUE (the reports the coordinator routes, takes the answer of, closes, or
    runs or follows up the ## Check of, spec 042),
    UPSTREAM_ASKED (a question the maintainer owes), and UPSTREAM_UNTRUSTED (reports by an
    author the coordinator doesn't trust, D-16), from upstream_state.py's exit code and --json
    lines. Each names its reports as owner/repo#N, checked, never a report's text or note.
    A line it can't read, or an exit code its lines don't explain, is refused"""
    listed: dict[str, list[str]] = {}
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise Refused(f"error: upstream_state.py printed {line[:200]!r}, not JSON: {exc}") from None
        if not isinstance(row, dict) or row.get("state") not in UPSTREAM_STATES:
            raise Refused(f"error: upstream_state.py printed a row without a known state: {line[:200]!r}")
        ref = row.get("ref")
        if not isinstance(ref, str) or CHAIN_REF.match(ref) is None:
            raise Refused(f"error: upstream_state.py printed a malformed reference {ref!r}")
        listed.setdefault(row["state"], []).append(ref)
    due = "; ".join(f"{s} {' '.join(listed[s])}" for s in UPSTREAM_ACTION if s in listed)
    if (code == 1) != bool(due):
        raise Refused(f"error: upstream_state.py exited {code}, which its rows don't explain")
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


def upstream_rows(repo: str, repo_dir: Path, bot_login: str | None = None, execute: Spawn = spawn) -> list[Row]:
    """The upstream report rows of a home repo, a checkout whose config has [product] repos:
    one upstream_state.py run in the checkout, where it reads the config and the product's
    token. A run that fails is one UPSTREAM_UNREADABLE row instead, never the watch's exit 2;
    one that failed on the pinned shipmill's "no version" error, retried already, is the
    PYPI_WAIT row (#597)"""
    cmd = [sys.executable, str(UPSTREAM_STATE), repo, "--json"]
    cmd += ["--bot-login", bot_login] if bot_login is not None else []
    proc = execute(cmd, repo_dir, None)
    if proc.returncode == 2 and no_version(proc.stderr) == plugin_version():
        return [pypi_wait_row(plugin_version(), "upstream reports")]
    if proc.returncode not in (0, 1):
        why = proc.stderr or f"error: upstream_state.py exited {proc.returncode}"
        return [upstream_unreadable_row(repo, repo_dir, why)]
    try:
        return upstream_report_rows(repo, proc.returncode, proc.stdout)
    except Refused as refused:
        return [upstream_unreadable_row(repo, repo_dir, str(refused))]


def coordinator_rows(
    text: str | None,
    policy: Path | None,
    repo: str,
    repo_dir: Path,
    bot_login: str | None = None,
    execute: Spawn = spawn,
) -> list[Row]:
    """The upstream report rows when the config (its text, None without one) has [product]
    repos, the home repo's coordinator (spec 038); none, and no upstream_state.py run, without"""
    if text is None or policy is None or product_repos(text, policy) is None:
        return []
    return upstream_rows(repo, repo_dir, bot_login, execute)


# -- agents --------------------------------------------------------------------------------


def triage_mode_row(text: str, policy: Path, declined: int | None = None, held: bool = False) -> Row:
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


def gate_app_rows(table: dict[str, str] | None) -> list[Row]:
    """D-98 (superseding D-19): the [agents] table (agents_table's) configures a gate without an
    App, which only a person connects, unless identity records the owner's choice: "host" reads
    no row, and "none" says the gate's sessions stop at their first write, as setup's
    AGENTS_NO_WRITE. Never an agent's row, or every tick on an app-less repo would start a session"""
    if table is None or "prompt" not in table or "app_id" in table:
        return []
    raw = table.get("identity", '"app"')
    identity = json.loads(raw) if raw.startswith('"') else None  # shipmill validates it, not the watch
    if identity == "host":
        return []
    if identity == "none":
        fix = 'remove the [agents] prompt, or choose an App (shipmill-setup\'s step 3, app-create) or identity = "host"'
        detail = f'identity = "none": the gate\'s sessions stop at their first write; {fix}'
        return [Row("GATE_NO_APP", "[agents]", detail, fix)]
    fix = "run shipmill-setup's step 3 (app-create), then set app_id in [agents]"
    return [Row("GATE_NO_APP", "[agents]", f"no app connected: sessions write as the host's gh login; {fix}", fix)]


def agents_table(text: str, policy: Path) -> dict[str, str] | None:
    """[agents] of the config, each value as TOML writes it; None without the table"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    return agents_table_toml(raw, policy)


def agents_table_toml(raw: dict[str, object], policy: Path) -> dict[str, str] | None:
    table = raw.get("agents")
    if table is None:
        return None
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: agents is not a table")
    return {k: json.dumps(v) if isinstance(v, (str, bool)) else str(v) for k, v in table.items()}


def agents_table_310(text: str, policy: Path) -> dict[str, str] | None:
    """[agents] as a plain table of one-line keys; any other form is refused, a broken
    header such as "[agents" too, which tomllib refuses and the table reader would skip"""
    for line in text.splitlines():
        if AGENTS_HEADER.match(line) and TOML_HEADER.match(line) is None:
            raise Refused(f"error: {policy}: can't read [agents] on Python 3.10: a malformed header {line.strip()!r}")
    tables = toml_tables(text)
    if "agents" not in tables:
        return None
    if any(name.startswith("agents.") for name in tables):
        raise Refused(f"error: {policy}: can't read [agents] on Python 3.10: use 3.11+ or a plain [agents] table")
    found = {}
    for line in tables["agents"].splitlines():
        if blank(line):
            continue
        key = re.match(r"^\s*(\w+)\s*=\s*(\"[^\"]*\"|'[^']*'|[^#\s]+)\s*(?:#.*)?$", line)
        if key is None:
            raise Refused(f"error: {policy}: can't read [agents] on Python 3.10: use 3.11+ ({line.strip()!r})")
        value = key.group(2)
        found[key.group(1)] = json.dumps(value[1:-1]) if value[0] in "\"'" else value
    return found


# -- product (spec 038) ----------------------------------------------------------------------


PRODUCT_HEADER = re.compile(r"^\s*\[+\s*[\"']?product\b")  # a line that opens a [product] header, well formed or not
PRODUCT_HOME = re.compile(r"^\s*[\"']?home[\"']?\s*[.=]")  # a home key's line in [product], dotted or not
PRODUCT_HOME_VALUE = re.compile(r"^\s*[\"']?home[\"']?\s*=\s*(?:\"([^\"\\]*)\"|'([^']*)')\s*(?:#.*)?$")


def product_home(text: str, policy: Path) -> str | None:
    """[product] home of the config, the product's home repo as owner/name (spec 038); None
    without the table or the key, or for `standalone = true` (spec 043). The other key, repos,
    is the home repo's own and not read here. A home that isn't owner/name by triage_state.py's
    rule is refused, and so is standalone set to anything but true or beside another key"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    return product_home_toml(raw, policy)


def triage_home(text: str, policy: Path, repo: str) -> str | None:
    """The --home triage_state.py reads with: the config's [product] home in a component, the
    repo itself in the home repo (its config has [product] repos), whose coordinator routes
    its own upstream reports (upstream_state.py's ROUTE_DUE, #1487), else None. triage_state.py
    reads no product holds and adds no hold note with --home naming the repo itself"""
    home = product_home(text, policy)
    if home is None and product_repos(text, policy) is not None:
        return repo
    return home


def checked_home(home: object, policy: Path) -> str | None:
    """A [product] home as read, refused unless it is owner/name by triage_state.py's rule"""
    if home is None:
        return None
    if isinstance(home, str) and TRIAGE.home_repo(home):
        return home
    raise Refused(f"error: {policy}: [product] home must be owner/name, such as acme/product; got {home!r}")


def product_home_toml(raw: dict[str, object], policy: Path) -> str | None:
    table = raw.get("product")
    if table is None:
        return None
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: product is not a table")
    if standalone_toml(table, policy):
        return None
    return checked_home(table.get("home"), policy)


def standalone_toml(table: dict[str, object], policy: Path) -> bool:
    """True for a [product] table that is `standalone = true` alone, a repo that stands alone
    (spec 043), which reads as no table; False without the key. standalone with any other
    value, or beside another key, is refused naming the key, as shipmill's ProductConfig does"""
    if "standalone" not in table:
        return False
    others = sorted(set(table) - {"standalone"})
    if others:
        raise Refused(
            f"error: {policy}: [product] standalone can't be set beside {others[0]}; a repo that stands alone"
            " sets standalone = true alone, a product's repo sets home or repos instead"
        )
    if table["standalone"] is not True:
        raise Refused(f"error: {policy}: [product] standalone takes only true; got {table['standalone']!r}")
    return True


PRODUCT_KEY = re.compile(r"^\s*[\"']?([A-Za-z0-9_-]+)[\"']?\s*[.=]")  # a key's line in [product], dotted or not
PRODUCT_STANDALONE_VALUE = re.compile(r"^\s*[\"']?standalone[\"']?\s*=\s*(.*?)\s*(?:#.*)?$")


def standalone_310(body: str, policy: Path) -> bool:
    """standalone_toml on Python 3.10, from the body of a plain [product] table: only a line
    `standalone = true` alone reads as standalone; a value other than true, a second standalone,
    or another key or line beside it is refused naming it"""
    lines = [line for line in body.splitlines() if not blank(line)]
    keys = [PRODUCT_KEY.match(line) for line in lines]
    if not any(key is not None and key.group(1) == "standalone" for key in keys):
        return False
    for line, key in zip(lines, keys, strict=True):
        if key is None:
            raise Refused(f"error: {policy}: can't read [product] on Python 3.10: use 3.11+ ({line.strip()!r})")
        if key.group(1) != "standalone":
            raise Refused(
                f"error: {policy}: [product] standalone can't be set beside {key.group(1)}; a repo that stands"
                " alone sets standalone = true alone, a product's repo sets home or repos instead"
            )
    if len(lines) > 1:
        raise Refused(f"error: {policy}: [product] standalone is set twice")
    found = PRODUCT_STANDALONE_VALUE.match(lines[0])
    value = None if found is None else found.group(1)
    if value != "true":
        raise Refused(f"error: {policy}: [product] standalone takes only true; got {value or lines[0].strip()!r}")
    return True


def product_table_310(text: str, policy: Path) -> str | None:
    """The body of a plain [product] table on Python 3.10; None without one. Any other form
    of the table (an array of tables, a dotted key, a malformed header) is refused"""
    for line in text.splitlines():
        header = TOML_HEADER.match(line)
        if PRODUCT_HEADER.match(line) and (header is None or header.group(1) == "[["):
            # toml_tables skips an array of tables, which tomllib reads as no table: refused
            raise Refused(f"error: {policy}: can't read [product] on Python 3.10: a malformed header {line.strip()!r}")
    tables = toml_tables(text)
    if re.search(r"^\s*[\"']?product[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE) or any(
        name.startswith("product.") for name in tables
    ):
        raise Refused(f"error: {policy}: can't read [product] on Python 3.10: use 3.11+ or a plain [product] table")
    return tables.get("product")


def product_home_310(text: str, policy: Path) -> str | None:
    """[product] home on Python 3.10: a plain [product] table whose home is a one-line
    string; any other form of home is refused rather than misread. repos may take any form"""
    body = product_table_310(text, policy)
    if body is None or standalone_310(body, policy):
        return None
    home = None
    for line in body.splitlines():
        if PRODUCT_HOME.match(line) is None:
            continue
        found = PRODUCT_HOME_VALUE.match(line)
        if found is None or home is not None:
            raise Refused(f"error: {policy}: can't read [product] home on Python 3.10: use 3.11+ ({line.strip()!r})")
        home = found.group(1) if found.group(1) is not None else found.group(2)
    return checked_home(home, policy)


PRODUCT_KEYS = ("home", "repos", "standalone")
PRODUCT_REPOS_VALUE = re.compile(r"^\s*[\"']?repos[\"']?\s*=\s*\[(.*)\]\s*(?:#.*)?$")
PRODUCT_LIST_ITEM = re.compile(r"\s*(?:\"([^\"\\]*)\"|'([^']*)')\s*")


def product_repos(text: str, policy: Path) -> tuple[str, ...] | None:
    """[product] repos of the config, the home repo's component repos (spec 038); None without
    the table, in a component's (home set), or for `standalone = true` (spec 043). Checked as
    shipmill's ProductConfig checks them: only home, repos, or standalone in the table, one of
    them and never two, and repos a non-empty list of owner/name with no repo twice (case
    ignored); anything else is refused naming the key.
    That repos needs [agents] app_id is the caller's to check, as it is the writer's"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    table = raw.get("product")
    if table is None:
        return None
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: product is not a table")
    unknown = sorted(set(table) - set(PRODUCT_KEYS))
    if unknown:
        raise Refused(
            f"error: {policy}: [product] has an unknown key {unknown[0]!r}; it holds home, repos, or standalone"
        )
    if standalone_toml(table, policy):
        return None
    repos = table.get("repos")
    if repos is not None and not (isinstance(repos, list) and all(isinstance(r, str) for r in repos)):
        raise Refused(f"error: {policy}: [product] repos must be a list of owner/name strings; got {repos!r}")
    return checked_repos("home" in table, repos, policy)


def checked_repos(has_home: bool, repos: list[str] | None, policy: Path) -> tuple[str, ...] | None:
    """[product] repos as read, refused unless it is a non-empty list of owner/name by
    triage_state.py's rule with no repo twice, in a table without home"""
    if repos is None:
        if not has_home:
            raise Refused(f"error: {policy}: [product] sets neither home (in a component) nor repos (in the home repo)")
        return None
    if has_home:
        raise Refused(f"error: {policy}: [product] home and repos can't both be set; a repo is the home or a component")
    if not repos:
        raise Refused(f"error: {policy}: [product] repos must list at least one repo")
    seen: set[str] = set()
    for repo in repos:
        if not TRIAGE.home_repo(repo):
            raise Refused(f"error: {policy}: [product] repos holds {repo!r}; each repo is owner/name")
        if repo.lower() in seen:
            raise Refused(f"error: {policy}: [product] repos lists {repo} twice")
        seen.add(repo.lower())
    return tuple(repos)


def product_repos_310(text: str, policy: Path) -> tuple[str, ...] | None:
    """[product] repos on Python 3.10: a plain [product] table whose repos is a one-line list
    of strings and whose other keys are home alone; any other form is refused rather than
    misread. product_home_310 checks the headers and home"""
    home = product_home_310(text, policy)
    tables = toml_tables(text)
    if "product" not in tables:
        return None
    headers = [TOML_HEADER.match(line) for line in text.splitlines()]
    if sum(1 for h in headers if h is not None and h.group(1) == "[" and h.group(2).strip("\"' ") == "product") > 1:
        # toml_tables keeps the last of two [product] tables, which tomllib refuses: refused too
        raise Refused(f"error: {policy}: [product] is declared twice; keep one [product] table")
    if standalone_310(tables["product"], policy):
        return None
    repos: list[str] | None = None
    for line in tables["product"].splitlines():
        if blank(line) or PRODUCT_HOME.match(line):
            continue
        found = PRODUCT_REPOS_VALUE.match(line)
        if found is None or repos is not None:
            raise Refused(f"error: {policy}: can't read [product] on Python 3.10: use 3.11+ ({line.strip()!r})")
        inner = found.group(1).strip().rstrip(",")
        items = [PRODUCT_LIST_ITEM.fullmatch(part) for part in inner.split(",")] if inner.strip() else []
        if any(item is None for item in items):
            raise Refused(f"error: {policy}: can't read [product] repos on Python 3.10: use 3.11+ ({line.strip()!r})")
        repos = [item.group(1) if item.group(1) is not None else item.group(2) for item in items if item is not None]
    return checked_repos(home is not None, repos, policy)


# a root key that opens [agents] as a dotted key or an inline table, which 3.10's reader skips
AGENTS_ROOT_KEY = re.compile(r"^\s*[\"']?agents[\"']?\s*[.=]", re.MULTILINE)


def gh_writer(repo_dir: Path) -> list[str]:
    """The command a skill script's writing gh call starts with (spec 012, #290, spec 050):
    for a checkout whose config has an [agents] section, `shipmill gh` run as
    `uvx shipmill==<the plugin's version>`, as the skills run it (spec 031), whether or not
    it sets app_id: with app_id the write posts as the App, with `identity = "host"` as the
    host's login with the agent marker, and with neither `shipmill gh` exits 2 (D-54). Plain
    gh only for a checkout with no config or no [agents] section. A config this reader refuses
    raises Refused rather than reading as no [agents], and so does an app_id or agents key the
    reader didn't find in [agents] (Python 3.10's fallback skips a header it can't parse and a
    root dotted key). Reads keep plain gh. The config is the checkout's, found from a
    subfolder as `shipmill gh` finds it"""
    here = repo_dir.resolve()
    top = next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), here)
    path = top / POLICY
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    table = agents_table(text, path) if text else None
    if table is None:
        if APP_ID_KEY.search(text) or AGENTS_ROOT_KEY.search(toml_tables(text).get("", "")):
            raise Refused(f"error: {path}: [agents] is set but not read as a plain [agents] table; fix the file")
        return ["gh"]
    if "app_id" not in table and APP_ID_KEY.search(text):
        raise Refused(f"error: {path}: app_id is set but not read from a plain [agents] table; fix the file")
    return [*shipmill_cli(), "--repo", str(top), "gh"]


def session_rows(text: str, repo: str, repo_dir: Path, now: dt.datetime) -> list[Row]:
    """`claude agents --json`'s sessions working the repo: the gate's, by name, and any whose
    folder is in the checkout"""
    try:
        sessions = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: claude agents --json printed no JSON: {exc}") from None
    if not isinstance(sessions, list):
        raise Refused("error: claude agents --json: expected a JSON array")
    rows = []
    for s in sessions:
        if not isinstance(s, dict) or not isinstance(s.get("startedAt"), int):
            raise Refused(f"error: claude agents --json printed a session without startedAt: {s!r}")
        name, cwd = str(s.get("name") or ""), Path(str(s.get("cwd") or "/"))
        gate = name == GATE_SESSION + repo or name.startswith(f"{GATE_SESSION}{repo} ")
        if not gate and cwd != repo_dir and repo_dir not in cwd.parents:
            continue
        started = dt.datetime.fromtimestamp(s["startedAt"] / 1000, tz=dt.UTC)
        status = "/".join(str(s[k]) for k in ("status", "state") if s.get(k))
        who = "gate" if gate else str(s.get("kind") or "session")
        detail = f"{who} {status}, started {ago(now - started)} ago: {name or s.get('sessionId', '')}"
        rows.append(Row("AGENT_SESSION", str(s.get("id") or s.get("pid") or ""), detail))
    return rows


def gate_label(repo: str) -> str:
    """The gate's launchd label, as shipmill's launchd.label builds it"""
    owner, _, name = repo.partition("/")
    return "dev.shipmill.gate." + re.sub(r"[^a-z0-9.-]", "-", f"{owner}.{name}".lower())


def loop_row(
    label: str, plist: dict[str, object] | None, printed: str | None, log: str | None, now: dt.datetime
) -> Row:
    """The gate's launchd job: from its plist, `launchctl print` (None when not loaded), and
    its log's text (None without a log)"""
    if plist is None:
        return Row("LOOP", "none", "no launchd job runs shipmill gate for this repo (shipmill launchd)")
    interval = plist.get("StartInterval")
    parts = [f"launchd every {ago(dt.timedelta(seconds=interval))}" if isinstance(interval, int) else "launchd"]
    if printed is None:
        parts.append("installed but not loaded")
    else:
        state = re.search(r"^\tstate = (.+)$", printed, re.MULTILINE)
        code = re.search(r"^\tlast exit code = (.+)$", printed, re.MULTILINE)
        parts.append(state.group(1) if state else "state unknown")
        if code:
            parts.append(f"last exit {code.group(1)}")
    if log is not None:
        decisions = gate_decisions(log)
        if decisions:
            parts.append(f"last: {decisions[-1]}")
    return Row("LOOP", label, "; ".join(parts))


def gate_plist(repo: str) -> dict[str, object] | None:
    """The gate's launchd job for the repo, on a Mac; None without one"""
    path = LAUNCH_AGENTS / f"{gate_label(repo)}.plist"
    if sys.platform != "darwin" or not path.is_file():
        return None
    with path.open("rb") as handle:
        found = plistlib.load(handle)
    if not isinstance(found, dict):
        raise Refused(f"error: {path} is not a launchd job")
    return found


def live_rows(repo: str, repo_dir: Path, now: dt.datetime) -> list[Row]:
    """The sessions working the repo on this host, or HOST_UNKNOWN without claude on PATH"""
    claude = shutil.which("claude")
    if claude is None:
        return [Row("HOST_UNKNOWN", "claude", "not on PATH: the agent sessions weren't read")]
    return session_rows(run([claude, "agents", "--json"]), repo, repo_dir, now)


def agent_rows(repo: str, repo_dir: Path, now: dt.datetime) -> list[Row]:
    """The sessions and, on a Mac, the gate's launchd job and the host's gate jobs whose
    checkout is gone; what this host can see"""
    return [*live_rows(repo, repo_dir, now), *launchd_rows(repo, now), *gate_checkout_rows()]


def launchctl_print(label: str) -> str | None:
    """`launchctl print` of the job in this user's GUI domain; None when it isn't loaded"""
    proc = subprocess.run(
        ["launchctl", "print", f"gui/{os.getuid()}/{label}"], capture_output=True, text=True, check=False
    )
    return proc.stdout if proc.returncode == 0 else None


def launchd_rows(repo: str, now: dt.datetime) -> list[Row]:
    """On a Mac, the gate's launchd job and whether its sessions die; nothing elsewhere"""
    if sys.platform != "darwin":
        return []
    label = gate_label(repo)
    plist = gate_plist(repo)
    if plist is None:
        return [loop_row(label, None, None, None, now)]
    printed = launchctl_print(label)
    log_path = plist.get("StandardOutPath")
    log = Path(log_path).read_text(errors="replace") if isinstance(log_path, str) and Path(log_path).is_file() else None
    dead = dead_rows(label, log, log_path if isinstance(log_path, str) else None)
    return [loop_row(label, plist, printed, log, now), *dead]


def gate_decisions(log: str) -> list[str]:
    """The gate log's decision lines, each without the UTC time a gate since spec 113 starts it with"""
    lines = (GATE_STAMP.sub("", line, count=1) for line in log.splitlines())
    return [line for line in lines if GATE_DECISION.match(line)]


def dead_rows(label: str, log: str | None, log_path: str | None) -> list[Row]:
    """#500: GATE_SESSIONS_DEAD when the gate log's last decision is SESSION_DEAD, the gate's
    sessions ending right after they start (a run of them in a row when it says so). The fix is
    the one the gate wrote last on the line when it is `claude auth login`, a token file's
    `claude setup-token` fix (spec 035), a key file's Console API key fix (spec 100), a `tail` of the
    session's log, or an interactive session's `claude logs <id>`, else a tail of the gate's
    own log"""
    decisions = gate_decisions(log or "")
    if not decisions or not decisions[-1].startswith(SESSION_DEAD):
        return []
    line = decisions[-1]
    named = line.rpartition("; fix: ")[2]  # the gate writes its fix last, after the session log's line
    # claude logs <id>: an interactive session's, which leaves no log of the gate's
    if (
        named == AUTH_FIX
        or TOKEN_FIX.fullmatch(named)
        or KEY_FIX.fullmatch(named)
        or re.fullmatch(r"tail -n 20 \S+\.log|claude logs [\w-]+", named)
        or NO_GITHUB_FIX.fullmatch(named)
    ):
        fix = named
    elif log_path is not None:
        fix = f"tail -n 50 {shlex.quote(log_path)}"
    else:
        fix = f"launchctl print gui/{os.getuid()}/{label}"
    return [Row("GATE_SESSIONS_DEAD", label, line[len(SESSION_DEAD) :], fix)]


HANDED = "handed.json"  # shipmill's walk.HANDED: the gate's hands, in its state directory (spec 046, 061)
# shipmill's walk.HAND_KEYS, PULL_KEYS, and SUBJECT_KEY: a hand's fields, and a subject's key `<kind> #<N>`
HAND_KEYS = frozenset({"session", "at"})
PULL_KEYS = frozenset({"head", "rollup"})
SUBJECT_KEY = re.compile(r"[A-Z][A-Z_]*(?: [A-Z][A-Z_]*)? #\d+")
# shipmill's walk.End: how a hand's session ended (spec 089, spec 095, #2493)
ENDS = ("ok", "limit", "auth", "error", "github_limit", "disk", "no_github", "network")
HAND_EXTRA = frozenset({"idle", "waits", "wake", "ended", "errors", "until"})  # walk.HAND_EXTRA; errors, until: backoff
# shipmill's walk.WAITED: the item an idle hand waits on, `<owner/repo>#<N>` (spec 092)
WAITED_ITEM = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9._-]+#[1-9]\d*")


def gate_state(folder: Path) -> Path | None:
    """The gate's state directory for its folder, `<git rev-parse --git-common-dir>/shipmill`
    as shipmill's gate.state_dir reads it; None for a missing folder or one outside git, where
    no gate keeps one"""
    if not folder.is_dir():
        return None
    cmd = ["git", "-C", str(folder), "rev-parse", "--path-format=absolute", "--git-common-dir"]
    # LC_ALL=C: the "not a git repository" check reads git's message, which a localized git translates
    env = {**gh_call.environ(), "LC_ALL": "C"}
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env)
    if proc.returncode != 0 and "not a git repository" in proc.stderr:
        return None
    if proc.returncode != 0:
        raise Refused(f"error: git rev-parse in {folder}: {proc.stderr.strip()}")
    return Path(proc.stdout.strip()) / "shipmill"


def moment_of(value: object) -> dt.datetime | None:
    """An ISO 8601 time with its offset, None for anything else"""
    try:
        when = dt.datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return when if when is not None and when.tzinfo is not None else None


@dataclass(frozen=True)
class IdleHand:
    """An idle hand of handed.json as GATE_IDLE reads it: its session, its at in UTC, the item
    its waits names (`<owner/repo>#<N>`, None without), and whether it carries wake (spec 092)"""

    session: str
    at: dt.datetime
    waits: str | None
    wake: bool

    def ending(self, idle_days: int) -> str:
        """Spec 092 (S-092-14): what the row says after its `<age> ago): `. A hand with waits
        waits on that item; one with wake was handed after idle_days and wrote nothing; one
        that will be due is handed again idle_days after its at. With idle_days 0 and no waits,
        spec 061's words (S-061-20)"""
        waits = "waits for a change" if self.waits is None else f"waits on {self.waits}"
        if idle_days and self.wake:
            return f"session {self.session}, handed it after {idle_days} d idle, wrote nothing on it; {waits}"
        if idle_days and self.waits is None:
            again = self.at + dt.timedelta(days=idle_days)
            waits += f", or is handed again {again:%Y-%m-%d %H:%M} UTC to name what it waits on"
        return f"session {self.session} wrote nothing on it; {waits}"


def idle_hand(path: Path, key: object, entry: object) -> IdleHand | None:
    """A hand of handed.json, checked as shipmill's walk.hand_of reads it: its session, at,
    waits, and wake when it is marked idle, None when it isn't; anything else the gate never
    writes is refused"""
    where = f"error: {path}: {key}"
    if not isinstance(entry, dict) or not HAND_KEYS <= set(entry) <= HAND_KEYS | PULL_KEYS | HAND_EXTRA:
        raise Refused(
            f"{where}: expected session and at, head and rollup or neither,"
            " and idle, waits, wake, ended, errors, until or not"
        )
    if "ended" in entry and entry["ended"] not in ENDS:
        raise Refused(f"{where}: ended must be one of {', '.join(ENDS)}, got {entry['ended']!r}")
    errors = entry.get("errors", 0)
    if isinstance(errors, bool) or not isinstance(errors, int) or ("errors" in entry and errors < 1):
        raise Refused(f"{where}: errors must be a positive count, got {errors!r}")
    if "until" in entry and (entry.get("ended") != "error" or errors < 1 or moment_of(entry["until"]) is None):
        raise Refused(f"{where}: until is an ISO 8601 time with its offset, on a hand that ended error with errors")
    session, at, idle = entry["session"], entry["at"], entry.get("idle", False)
    if not isinstance(session, str) or not session:
        raise Refused(f"{where}: session must be a non-empty string")
    if set(entry) & PULL_KEYS:
        if not set(entry) >= PULL_KEYS or not isinstance(entry["head"], str) or not entry["head"]:
            raise Refused(f"{where}: a pull request's hand needs a head SHA and its rollup")
        if entry["rollup"] is not None and not isinstance(entry["rollup"], str):
            raise Refused(f"{where}: rollup must be a string or null")
    if not isinstance(idle, bool):
        raise Refused(f"{where}: idle must be true or false")
    if "waits" in entry and (not isinstance(entry["waits"], str) or WAITED_ITEM.fullmatch(entry["waits"]) is None):
        raise Refused(f"{where}: waits must be <owner/repo>#<N>, got {entry['waits']!r}")
    if "waits" in entry and not idle:
        raise Refused(f"{where}: only an idle hand has waits")
    if "wake" in entry and entry["wake"] != "idle":  # shipmill's walk.WAKE (spec 092)
        raise Refused(f"{where}: wake must be 'idle', got {entry['wake']!r}")
    try:
        when = dt.datetime.fromisoformat(at) if isinstance(at, str) else None
    except ValueError:
        when = None
    if when is None or when.tzinfo is None:
        raise Refused(f"{where}: at must be an ISO 8601 time with its offset")
    if not idle:
        return None
    if not isinstance(key, str) or SUBJECT_KEY.fullmatch(key) is None:
        raise Refused(f"{where}: only a subject's hand, `<kind> #<N>`, is idle")
    at_utc = when.astimezone(dt.UTC)
    return IdleHand(session, at_utc, entry.get("waits"), "wake" in entry)


CURSOR_OVERLAP = dt.timedelta(minutes=5)  # shipmill's walk.CURSOR_OVERLAP: an update GitHub indexed late
SUBJECTS_CHUNK = 50  # subjects one query of their updatedAt reads, as shipmill's walk.PAGE


@dataclass(frozen=True)
class Subject:
    """A handed subject as GitHub has it now (#2085): when it was last updated, and a pull
    request's head SHA and its check rollup state (None with no checks); head None for an issue"""

    updated: dt.datetime
    head: str | None = None
    rollup: str | None = None


def hands_of(path: Path) -> dict[str, Any]:
    """handed.json's JSON object of hands, each checked as the gate writes it; {} without the
    file. A file that isn't the JSON object of hands the gate writes is refused, naming its path"""
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise Refused(f"error: {path}: not JSON: {exc}") from None
    if not isinstance(data, dict):
        raise Refused(f"error: {path}: expected a JSON object of hands, as shipmill gate writes it")
    for key, entry in data.items():
        idle_hand(path, key, entry)
    return data


def ended_hand(key: str, entry: dict[str, Any]) -> bool:
    """#2085: a subject's hand, `<kind> #<N>`, not marked idle, whose session ended ok (#2093
    records it on the tick that finds the session gone): it may be idle before a walk past
    retry_hours marks it so; one still running, or ended any other way, is not"""
    return SUBJECT_KEY.fullmatch(key) is not None and entry.get("ended") == "ok" and not entry.get("idle", False)


def ended_subjects(path: Path) -> list[int]:
    """#2085: the numbers of handed.json's ended hands (ended_hand), each once, ascending: the
    subjects whose updatedAt idle_rows reads"""
    return sorted({int(key.rsplit("#", 1)[1]) for key, entry in hands_of(path).items() if ended_hand(key, entry)})


def subject_answer(cmd: list[str]) -> str:
    """subject_reads' gh api graphql answer. gh exits 1 on any GraphQL error, and GitHub adds a
    NOT_FOUND error on its alias to the null it answers for a gone subject, which reads changed:
    an answer with only such errors is read; any other failure stops the watch (exit 2)"""
    proc = capture(cmd)
    if proc.returncode != 0 and gone_only(proc.stdout):
        return proc.stdout
    return checked(cmd, proc)


def gone_only(stdout: str) -> bool:
    """A GraphQL answer whose errors are all NOT_FOUND on a subject's alias, `repository.h<N>`"""
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return False
    errors = data.get("errors") if isinstance(data, dict) else None
    return (
        isinstance(errors, list)
        and bool(errors)
        and all(
            isinstance(e, dict)
            and e.get("type") == "NOT_FOUND"
            and isinstance(e.get("path"), list)
            and len(e["path"]) == 2
            and e["path"][0] == "repository"
            and re.fullmatch(r"h\d+", str(e["path"][1])) is not None
            for e in errors
        )
    )


def subject_reads(
    repo: str, numbers: Sequence[int], read: Callable[[list[str]], str] = subject_answer
) -> dict[int, Subject]:
    """#2085: each subject's updatedAt, and a pull request's head and check rollup, in one
    GraphQL query per SUBJECTS_CHUNK of them; no query without a number. One GitHub answers
    null for (gone) is left out, so it reads changed, as shipmill's walk reads it"""
    owner, _, name = repo.partition("/")
    wanted = sorted(set(numbers))
    pull = "updatedAt headRefOid commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }"
    found: dict[int, Subject] = {}
    for start in range(0, len(wanted), SUBJECTS_CHUNK):
        chunk = wanted[start : start + SUBJECTS_CHUNK]
        parts = " ".join(
            f"h{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ updatedAt }} ... on PullRequest {{ {pull} }} }}"
            for n in chunk
        )
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = json.loads(
            read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
        )
        repository = data.get("data", {}).get("repository") if isinstance(data, dict) else None
        if not isinstance(repository, dict):
            raise Refused(f"error: gh api graphql printed no repository for {repo}'s handed subjects")
        for n in chunk:
            item = repository.get(f"h{n}")
            if item is None:
                continue
            found[n] = subject_of(repo, n, item)
    return found


def subject_of(repo: str, number: int, item: object) -> Subject:
    """One subject of subject_reads' answer; anything else is refused"""
    where = f"error: gh api graphql printed {str(item)[:200]} for {repo}#{number}"
    stamp = item.get("updatedAt") if isinstance(item, dict) else None
    updated = moment_of(stamp.replace("Z", "+00:00")) if isinstance(stamp, str) else None
    if not isinstance(item, dict) or updated is None:
        raise Refused(f"{where}, not its updatedAt")
    if "headRefOid" not in item:
        return Subject(updated)
    head, commits = item["headRefOid"], item.get("commits")
    nodes = commits.get("nodes") if isinstance(commits, dict) else None
    if not isinstance(head, str) or not head or not isinstance(nodes, list):
        raise Refused(f"{where}, not a pull request's head and commits")
    commit = nodes[0].get("commit") if nodes and isinstance(nodes[0], dict) else None
    if nodes and (not isinstance(commit, dict) or "statusCheckRollup" not in commit):
        raise Refused(f"{where}, not its head commit's check rollup")
    status = commit["statusCheckRollup"] if isinstance(commit, dict) else None
    if status is not None and (not isinstance(status, dict) or not isinstance(status.get("state"), str)):
        raise Refused(f"{where}, not a check rollup state")
    return Subject(updated, head, None if status is None else status["state"])


def unchanged(entry: dict[str, Any], subject: Subject | None) -> bool:
    """#2085: nothing changed on a hand's subject since the hand, as shipmill's walk.idle reads
    it (D-87): its updatedAt earlier than the hand's at less CURSOR_OVERLAP, and a pull
    request's head and check rollup the hand's. One GitHub didn't answer for reads changed"""
    if subject is None:
        return False
    if subject.updated >= dt.datetime.fromisoformat(entry["at"]) - CURSOR_OVERLAP:  # hands_of checked at
        return False
    if "head" not in entry:
        return subject.head is None
    return bool(subject.head == entry["head"] and subject.rollup == entry["rollup"])


def idle_rows(
    path: Path, now: dt.datetime, idle_days: int = 0, *, reads: Mapping[int, Subject] | None = None
) -> list[Row]:
    """Spec 061: one GATE_IDLE row per hand in the gate's handed.json marked idle, oldest first;
    none without the file. #2085: with reads, the subjects of its ended hands (ended_subjects,
    read by subject_reads), also one per ended hand whose subject is unchanged since the hand,
    before a walk past retry_hours marks it idle: its session ended ok and wrote nothing on it.
    Reported, never an action: the subject waits on someone or something outside the gate. Its
    end is spec 092's for the config's [agents] idle_days (IdleHand.ending). A file that isn't
    the JSON object of hands the gate writes is refused, naming its path"""
    found = reads or {}
    idle = []
    for key, entry in hands_of(path).items():
        hand = idle_hand(path, key, entry)
        if hand is None and ended_hand(key, entry) and unchanged(entry, found.get(int(key.rsplit("#", 1)[1]))):
            at = dt.datetime.fromisoformat(entry["at"])  # hands_of checked it
            # no waits on a hand not marked idle (idle_hand); wake on the one idle_days handed (spec 092)
            hand = IdleHand(entry["session"], at.astimezone(dt.UTC), None, "wake" in entry)
        if hand is not None:
            idle.append((hand.at, key, hand))
    return [
        Row(
            "GATE_IDLE",
            key,
            f"idle since {at:%Y-%m-%d %H:%M} UTC ({ago(now - at)} ago): {hand.ending(idle_days)}",
        )
        for at, key, hand in sorted(idle, key=lambda found: (found[0], found[1]))
    ]


# spec 089: the credentials' pauses every gate on the host shares, shipmill's claude_pause
PAUSES = Path("shipmill") / "claude"  # under $XDG_STATE_HOME, ~/.local/state without it
TOKEN_DEFAULT = Path(".config") / "shipmill" / "claude-token"  # shipmill's claude_token.DEFAULT, under home
LOGIN_CREDENTIAL = "login"  # a gate with no token file: the host's Claude Code login
PAUSE_KEYS = frozenset({"cause", "session", "at", "resets_at", "notified", "lifted"})
RETRY_HOURS = 24  # shipmill's [agents] retry_hours default


def pauses_folder(environ: dict[str, str], home: Path) -> Path:
    """shipmill's claude_pause.pauses_dir: $XDG_STATE_HOME/shipmill/claude, ~/.local/state when
    unset or empty; a relative one is refused"""
    base = environ.get("XDG_STATE_HOME", "")
    folder = Path(base) if base else home / ".local" / "state"
    if not folder.is_absolute():
        raise Refused(f"error: XDG_STATE_HOME must be an absolute path, got {base!r}")
    return folder / PAUSES


TOKEN_PREFIX = "sk-ant-oat"  # shipmill's claude_token.PREFIX
KEY_PREFIX = "sk-ant-api"  # shipmill's claude_token.API_KEY (spec 100)
KEY_FLAG = "--anthropic-api-key"  # shipmill's claude_token.KEY_FLAG


def key_file(args: list[str]) -> Path | None:
    """Spec 100: the API key file the gate's sessions use, its job's --anthropic-api-key; None
    without the flag, as it has no default"""
    if KEY_FLAG not in args[:-1]:
        return None
    return Path(args[args.index(KEY_FLAG) + 1]).expanduser()


def token_file(args: list[str], home: Path) -> Path:
    """The token file the gate's sessions use: its job's --claude-token, else the default"""
    if token_named(args):
        return Path(args[args.index("--claude-token") + 1]).expanduser()
    return home / TOKEN_DEFAULT


def token_named(args: list[str]) -> bool:
    """Whether the job's --claude-token names the file, so a missing one is refused, not the login"""
    return "--claude-token" in args[:-1]


def token_refused(content: bytes, prefix: str = TOKEN_PREFIX) -> bool:
    """Whether shipmill's claude_token.checked refuses the content, or with KEY_PREFIX its
    read_key; nothing of it is shown"""
    if not content.strip() or any(b > 0x7E or (b < 0x20 and b not in b"\t\n\r") for b in content):
        return True
    text = content.decode("ascii")
    value = text[:-1] if text.endswith("\n") else text
    lines = [line for line in text.splitlines() if line.strip()]
    return len(lines) > 1 or any(c.isspace() for c in value) or not value.startswith(prefix)


def credential_name(token: Path, named: bool = False, key: bool = False) -> str | None:
    """shipmill's claude_pause.credential_id: 16 hex digits of the SHA-256 of the token file's
    content, or of the API key file's when key (spec 100, S-100-14), or login without the
    default token file; the file is read only to hash it, never shown.
    None for a file the gate refuses as claude_token.read_token or read_key does (a named one
    missing, not a regular file, another user's, group or others' to read, unreadable, or not a
    token or key): the gate stops at CLAUDE_AUTH and reads no pause"""
    try:
        found = token.stat()
    except FileNotFoundError:
        return None if named or key else LOGIN_CREDENTIAL
    except OSError:
        return None
    if not stat.S_ISREG(found.st_mode) or found.st_uid != os.getuid() or found.st_mode & 0o077:
        return None
    try:
        content = token.read_bytes()
    except OSError:
        return None
    refused = token_refused(content, KEY_PREFIX if key else TOKEN_PREFIX)
    return None if refused else hashlib.sha256(content).hexdigest()[:16]


def pause_record(path: Path) -> dict[str, object] | None:
    """A pause as shipmill's claude_pause.load_pause reads it, its times parsed; None without
    the file; anything else the gate never writes is refused"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise Refused(f"error: {path}: not JSON: {exc}") from None
    if not isinstance(data, dict) or not {"cause", "session", "at"} <= set(data) <= PAUSE_KEYS:
        raise Refused(f"error: {path}: expected cause, session, at, and resets_at, notified, and lifted or not")
    if data["cause"] not in ("limit", "auth") or not isinstance(data["session"], str):
        raise Refused(f"error: {path}: cause must be limit or auth, and session a string")
    found: dict[str, object] = {"cause": data["cause"], "session": data["session"]}
    for key in ("at", "resets_at", "notified", "lifted"):
        if key in data:
            when = moment_of(data[key])
            if when is None:
                raise Refused(f"error: {path}: {key} must be an ISO 8601 time with its offset")
            found[key] = when.astimezone(dt.UTC)
    return found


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


def parked_days(table: dict[str, str] | None) -> int:
    """The config's [agents] parked_days (agents_days)"""
    return agents_days(table, "parked_days", PARKED_DAYS)


def idle_days(repo_dir: Path, given: Path | None = None) -> int:
    """The config's [agents] idle_days in the checkout (agents_days): GATE_IDLE's end (S-092-14);
    given: --config (policy_file)"""
    policy = policy_file(repo_dir, given)
    table = None if policy is None else agents_table((repo_dir / policy).read_text(encoding="utf-8"), policy)
    return agents_days(table, "idle_days", IDLE_DAYS)


def paused_rows(
    pauses: Path, token: Path, retry: int, now: dt.datetime, named: bool = False, key: bool = False
) -> list[Row]:
    """Spec 089 (S-089-13): GATE_PAUSED while a pause holds for the credential the gate's
    sessions use, its subject the cause and its detail `until <when>`: a limit's resetsAt, or
    retry_hours after it began without one, or sooner once /usage shows room; an auth pause
    until the token changes, or for the login until claude auth status reports one. A limit
    whose time has passed lifts on the gate's next tick: no row. The fix is the token's for
    auth, none for a limit. Spec 100: with key, token is the gate's API key file, whose limit
    lifts by the clock alone (no /usage probe runs for a key) and whose auth pause holds until
    the key changes, its fix the key's (S-100-12, S-100-14). Reported, never an agent's"""
    credential = credential_name(token, named, key)
    if credential is None:
        return []
    found = pause_record(pauses / f"{credential}.json")
    if found is None or "lifted" in found:
        return []
    cause, session, at = found["cause"], found["session"], found["at"]
    if not isinstance(at, dt.datetime):
        raise Refused(f"error: {pauses}: the pause of {credential} has no at")
    if cause == "limit":
        resets = found.get("resets_at")
        lifts = resets if isinstance(resets, dt.datetime) else at + dt.timedelta(hours=retry)
        if lifts <= now:
            return []
        if key:
            detail = f"until {lifts:%Y-%m-%d %H:%M} UTC: a usage limit or the API credit stopped session {session}"
            return [Row("GATE_PAUSED", "limit", detail)]
        detail = f"until {lifts:%Y-%m-%d %H:%M} UTC, or once /usage shows room: a usage limit stopped session {session}"
        return [Row("GATE_PAUSED", "limit", detail)]
    if key:
        fix = f"the key in {token} was not accepted; create a Console API key and save it to {token}"
        return [Row("GATE_PAUSED", "auth", f"until the key changes: its key was refused for session {session}", fix)]
    if credential == LOGIN_CREDENTIAL:
        detail = f"until claude auth status reports a login: Claude Code refused session {session}'s login"
        return [Row("GATE_PAUSED", "auth", detail, "claude auth login")]
    fix = f"the token in {token} was not accepted; run claude setup-token and save it to {token}"
    return [Row("GATE_PAUSED", "auth", f"until the token changes: its token was refused for session {session}", fix)]


HOST_PAUSES = Path("shipmill") / "host"  # shipmill's host_pause.host_dir, under $XDG_STATE_HOME
HOST_CAUSES = ("github_limit", "disk")  # shipmill's host_pause.CAUSES
HOST_KEYS = frozenset({"cause", "session", "at", "resets_at", "lifted", "bucket"})  # host_pause.KEYS
GITHUB_WINDOW_HOURS = 1  # shipmill's host_pause.GITHUB_WINDOW
DISK_FLOOR_GIB = 2  # shipmill's host_pause.DISK_FLOOR, in GiB


def host_record(path: Path, cause: str) -> dict[str, object] | None:
    """A host pause as shipmill's host_pause.load_host_pause reads it, its times parsed; None
    without the file; anything else the gate never writes is refused"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise Refused(f"error: {path}: not JSON: {exc}") from None
    if not isinstance(data, dict) or not {"cause", "session", "at"} <= set(data) <= HOST_KEYS:
        raise Refused(f"error: {path}: expected cause, session, at, and resets_at and lifted or not")
    if data["cause"] != cause or not isinstance(data["session"], str):
        raise Refused(f"error: {path}: cause must be {cause}, and session a string")
    bucket = path.stem if cause == "github_limit" else None  # spec 114: a github_limit pause is its bucket's
    if data.get("bucket") != bucket:
        wanted = f"bucket must be {bucket}" if bucket else f"a {cause} pause has no bucket"
        raise Refused(f"error: {path}: {wanted}")
    found: dict[str, object] = {"cause": cause, "session": data["session"], "bucket": bucket}
    for key in ("at", "resets_at", "lifted"):
        if key in data:
            when = moment_of(data[key])
            if when is None:
                raise Refused(f"error: {path}: {key} must be an ISO 8601 time with its offset")
            found[key] = when.astimezone(dt.UTC)
    return found


def host_paused_rows(folder: Path) -> list[Row]:
    """Spec 095 (S-095-8): GATE_PAUSED while the host's pause holds, its subject the cause:
    github_limit until gh api rate_limit shows room, or by the clock at its reset or GitHub's
    hour after it began, one row per bucket whose pause holds, naming it (spec 114, S-114-10);
    disk until the gate's checkout has the floor free, its fix freeing space. A lifted pause, no
    row. Reported, never an agent's"""
    rows = []
    limits = folder / "github_limit"
    paths = [("github_limit", p) for p in sorted(limits.glob("*.json"))] if limits.is_dir() else []
    for cause, path in [*paths, ("disk", folder / "disk.json")]:
        found = host_record(path, cause)
        if found is None or "lifted" in found:
            continue
        session, at = found["session"], found["at"]
        if not isinstance(at, dt.datetime):
            raise Refused(f"error: {folder}: the {cause} pause has no at")
        if cause == "github_limit":
            resets = found.get("resets_at")
            lifts = resets if isinstance(resets, dt.datetime) else at + dt.timedelta(hours=GITHUB_WINDOW_HOURS)
            detail = (
                f"until gh api rate_limit shows room, {lifts:%Y-%m-%d %H:%M} UTC by the clock: "
                f"GitHub's rate limit stopped session {session} on {found['bucket']}"
            )
            rows.append(Row("GATE_PAUSED", cause, detail))
        else:
            detail = f"until {DISK_FLOOR_GIB}.0 GiB free: no space left on device stopped session {session}"
            fix = f"free space on the file system holding the gate's checkout, {DISK_FLOOR_GIB} GiB or more"
            rows.append(Row("GATE_PAUSED", cause, detail, fix))
    return rows


def retry_rows(path: Path, record: Path, now: dt.datetime) -> list[Row]:
    """Spec 089 (S-089-13): one GATE_RETRY row per hand in handed.json its backoff holds, its
    until still ahead, soonest first: the subject the hand's key (an item's fingerprint named
    by gate.json's item when it is the last launch's), the detail `after <time> UTC: <n> error
    ends in a row`. Reported, never an agent's: the gate hands it again by itself"""
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise Refused(f"error: {path}: not JSON: {exc}") from None
    if not isinstance(data, dict):
        raise Refused(f"error: {path}: expected a JSON object of hands, as shipmill gate writes it")
    last = launch_record(record)
    held = []
    for key, entry in data.items():
        idle_hand(path, key, entry)  # checked as the gate writes it
        until = moment_of(entry.get("until")) if isinstance(entry, dict) else None
        if until is None or until <= now:
            continue
        named = last.get("item") if last.get("fingerprint") == key and isinstance(last.get("item"), str) else key
        held.append((until.astimezone(dt.UTC), str(named), entry["errors"]))
    return [
        Row("GATE_RETRY", named, f"after {until:%Y-%m-%d %H:%M} UTC: {errors} error ends in a row")
        for until, named, errors in sorted(held)
    ]


def launch_record(record: Path) -> dict[str, object]:
    """gate.json's last launch, {} without the file; one that isn't a JSON object is refused"""
    if not record.is_file():
        return {}
    try:
        loaded = json.loads(record.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise Refused(f"error: {record}: not JSON: {exc}") from None
    if not isinstance(loaded, dict):  # shipmill's gate.load_launch refuses it too
        raise Refused(f"error: {record}: expected a JSON object, as shipmill gate writes it")
    return loaded


def no_github_rows(path: Path, record: Path) -> list[Row]:
    """S-095-9 (D-147): one GATE_NO_GITHUB row per hand in handed.json whose session ended
    no_github, oldest first: the subject named as retry_rows names it, the detail naming the
    session, and the fix shipmill's gate.no_github_fix gives, with the session's log in the
    gate's state folder. Reported, never an agent's: the maintainer fixes the gate's grants
    or token, and the gate hands the item again after retry_hours"""
    last = launch_record(record)
    found = []
    for key, entry in hands_of(path).items():  # each checked as the gate writes it
        if entry.get("ended") != "no_github":
            continue
        named = last.get("item") if last.get("fingerprint") == key and isinstance(last.get("item"), str) else key
        found.append((moment_of(entry["at"]), str(named), entry["session"]))
    log = path.parent / "sessions"  # shipmill's gate.session_log
    return [
        Row(
            "GATE_NO_GITHUB",
            named,
            f"session {session} never reached GitHub: each of its gh calls was refused or failed",
            f"{NO_GITHUB_WORDS}{log / f'{session}.log'}",
        )
        for _, named, session in sorted(found)
    ]


def gate_idle_rows(repo: str, repo_dir: Path, now: dt.datetime) -> list[Row]:
    """The GATE_IDLE rows of the gate's folder (gate_folder: launchd's working directory, else
    where shipmill-setup puts it, else tmp/shipmill-gate beside the main checkout, else the
    checkout), read from its state directory's handed.json"""
    plist = gate_plist(repo)
    workdir = plist.get("WorkingDirectory") if plist else None
    folder = gate_folder(repo_dir, workdir if isinstance(workdir, str) else None, gate_home(repo, Path.home()))
    state = gate_state(folder)
    return [] if state is None else idle_rows(state / HANDED, now, idle_days(repo_dir))


def gate_environ(plist: dict[str, object] | None, environ: Mapping[str, str]) -> dict[str, str]:
    """The environment the gate's tick reads XDG_STATE_HOME from: its launchd job's
    EnvironmentVariables, since launchd hands a job none of a shell's, else this process's,
    for a gate run by hand"""
    if plist is None:
        return dict(environ)
    found = plist.get("EnvironmentVariables", {})
    if not isinstance(found, dict):
        raise Refused(f"error: the gate job {plist.get('Label')}: EnvironmentVariables must be a dict")
    return {str(k): str(v) for k, v in found.items()}


def gate_wait_rows(repo: str, repo_dir: Path, now: dt.datetime, given: Path | None = None) -> list[Row]:
    """GATE_IDLE, with the ended hands whose subjects GitHub shows unchanged (#2085), then spec
    089's GATE_PAUSED for the credential the gate's sessions use, spec 095's for the host,
    GATE_RETRY for its hands in backoff, and GATE_NO_GITHUB for its hands whose session never
    reached GitHub (S-095-9), from the gate's folder as gate_idle_rows finds it; given:
    --config (policy_file)"""
    plist = gate_plist(repo)
    workdir = plist.get("WorkingDirectory") if plist else None
    folder = gate_folder(repo_dir, workdir if isinstance(workdir, str) else None, gate_home(repo, Path.home()))
    state = gate_state(folder)
    if state is None:
        return []
    args = plist.get("ProgramArguments") if plist else None
    job = [str(a) for a in args] if isinstance(args, list) else []
    pauses = pauses_folder(gate_environ(plist, os.environ), Path.home())
    key = key_file(job)  # spec 100: the job's key file, which the gate reads instead of any token
    paused = (
        paused_rows(pauses, token_file(job, Path.home()), retry_hours(repo_dir, given), now, token_named(job))
        if key is None
        else paused_rows(pauses, key, retry_hours(repo_dir, given), now, key=True)
    )
    hosted = host_paused_rows(pauses.parent.parent / HOST_PAUSES)  # spec 095: the host's, after the credential's
    reads = subject_reads(repo, ended_subjects(state / HANDED))  # #2085: no query without an ended hand
    idle = idle_rows(state / HANDED, now, idle_days(repo_dir, given), reads=reads)
    retry = retry_rows(state / HANDED, state / "gate.json", now)
    return [*idle, *paused, *hosted, *retry, *no_github_rows(state / HANDED, state / "gate.json")]


GATE_PREFIX = "dev.shipmill.gate."  # shipmill's launchd.LABEL_PREFIX: each gate job's label and plist name
GATE_OPTIONS = ("--repo", "--from")  # shipmill's launchd.OPTIONS: options before gate whose value could read "gate"
DEFAULT_CHECK_EVERY = 5  # shipmill's launchd.DEFAULT_CHECK_EVERY: the minutes `shipmill launchd` runs the gate every
GATE_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+")  # owner/name, matched whole
SOME_CHECKOUT = "<its checkout>"  # the checkout a person clones, named in the fix unquoted


def gate_job(path: Path) -> tuple[str, dict[str, object], list[str]]:
    """A gate job's plist: its repo, the owner/name after `gate` in its ProgramArguments as
    shipmill's launchd.gate_repos reads it, the job, and its arguments. A plist that isn't one,
    names no one repo, or another repo's job, is refused, as factory refuses it"""
    with path.open("rb") as handle:
        try:
            job = plistlib.load(handle)
        except (ValueError, ExpatError) as exc:  # InvalidFileException is a ValueError
            raise Refused(f"error: {path} is not a plist: {exc}") from None
    if not isinstance(job, dict):
        raise Refused(f"error: {path} is not a launchd job")
    args = job.get("ProgramArguments")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise Refused(f"error: {path} has no ProgramArguments list of strings")
    named = [args[i + 1] for i in range(1, len(args) - 1) if args[i] == "gate" and args[i - 1] not in GATE_OPTIONS]
    if len(named) != 1 or GATE_REPO.fullmatch(named[0]) is None:
        raise Refused(f"error: {path} names no one repo after gate in its ProgramArguments")
    if f"{gate_label(named[0])}.plist" != path.name:
        raise Refused(f"error: {path} runs the gate for {named[0]}, whose job is {gate_label(named[0])}")
    return named[0], job, args


def relaunch_fix(repo: str, job: dict[str, object], args: list[str]) -> str:
    """The job written again from a checkout a person clones, as shipmill's launchd.cli_fix
    writes it: its interval, App key, Claude token file, and Claude Code flags kept. Spec 138
    (S-138-15): the job keeps its StartInterval as --interval (#2571; --check-every before it),
    named only when it isn't the default, and is written without --every, which its gate no
    longer reads, whether or not it had one"""
    command = [*shipmill_cli(), "--repo", SOME_CHECKOUT, "launchd", repo]
    interval = job.get("StartInterval")
    minutes = interval // 60 if isinstance(interval, int) and not isinstance(interval, bool) else None
    if minutes is not None and minutes != DEFAULT_CHECK_EVERY:
        command += ["--interval", str(minutes)]
    for option in ("--app-key", "--claude-token"):
        if option in args[:-1]:
            command += [option, args[args.index(option) + 1]]
    command += [a for a in args if a.startswith("--claude-arg=")]
    shown = " ".join(word if word == SOME_CHECKOUT else shlex.quote(word) for word in command)
    return f"clone {repo}, then write its job again from that checkout: {shown}"


def checkout_missing_rows(agents: Path, platform: str, uid: int, printed: Callable[[str], str | None]) -> list[Row]:
    """#1155: on a Mac, GATE_CHECKOUT_MISSING for each gate job on the host, this repo's or
    another's, whose WorkingDirectory is not a folder: launchd exits 78 before shipmill gate
    runs, so the gate never reports it. agents is the LaunchAgents folder, printed `launchctl
    print` of a label (None when not loaded). Only dev.shipmill.gate.*.plist is read. The fix
    adds the gate's checkout back as a worktree of its main checkout when that is still a git
    checkout; for a folder where shipmill-setup puts it outside the repo (#1156), whose path
    names no main checkout, the same from the person's checkout of the repo; else writes the
    job again from a fresh clone"""
    if platform != "darwin":
        return []
    rows = []
    for path in sorted(agents.glob(f"{GATE_PREFIX}*.plist")):
        repo, job, args = gate_job(path)
        folder = job.get("WorkingDirectory")
        if not isinstance(folder, str) or not folder:
            raise Refused(f"error: {path} has no WorkingDirectory")
        if Path(folder).is_dir():
            continue
        label = path.stem
        detail = f"{repo}: its WorkingDirectory {folder} is missing, so launchd stops it before shipmill gate runs"
        code = re.search(r"^\tlast exit code = (.+)$", printed(label) or "", re.MULTILINE)
        if code:
            detail += f"; last exit {code.group(1)}"
        gone = Path(folder)
        main = gone.parent.parent
        kickstart = f"launchctl kickstart gui/{uid}/{label}"
        if gone.parts[-2:] == GATE_CHECKOUT.parts and (main / ".git").exists():
            where, checkout = shlex.quote(str(main)), shlex.quote(folder)
            fix = (
                f"git -C {where} worktree prune && git -C {where} worktree add --detach {checkout} origin/HEAD"
                f" && {kickstart}"
            )
        elif gone.parts[-len(GATES.parts) - 2 :] == (*GATES.parts, *repo.split("/")):
            checkout = shlex.quote(folder)
            fix = (
                f"from your checkout of {repo}: git -C {SOME_CHECKOUT} worktree prune"
                f" && git -C {SOME_CHECKOUT} worktree add --detach {checkout} origin/HEAD && {kickstart}"
            )
        else:
            fix = relaunch_fix(repo, job, args)
        rows.append(Row("GATE_CHECKOUT_MISSING", label, detail, fix))
    return rows


def gate_checkout_rows() -> list[Row]:
    """This host's gate jobs whose checkout is gone (#1155), read host-wide on every watch"""
    if sys.platform != "darwin":  # no launchd, and no os.getuid on every platform
        return []
    return checkout_missing_rows(LAUNCH_AGENTS, sys.platform, os.getuid(), launchctl_print)


# Spec 039: the one supported install is at user scope; its update refreshes the marketplace
# first (Claude Code updates from its local copy of it, #477) and names no folder. shipmill's
# plugin.USER_UPDATE and USER_INSTALL, the same text
USER_UPDATE = (
    f"claude plugin marketplace update {PLUGIN.partition('@')[2]} && claude plugin update {PLUGIN} --scope user"
)
USER_INSTALL = f"claude plugin install {PLUGIN} --scope user"
KEYED_SCOPES = ("local", "project")  # the scopes Claude Code keys an install on a folder at


def shadow_fix(user: bool) -> str:
    """S-039-4, S-039-5: plugin-clean's dry run, run as the plugin pins the CLI (spec 031);
    without a user install, that install first"""
    clean = " ".join([*shipmill_cli(), "plugin-clean"])
    return clean if user else f"{USER_INSTALL} && {clean}"


def plugin_fix(scope: str, user: bool) -> str:
    """The fix for one install (spec 039): the user install's single update; a project- or
    local-scope one is removed with plugin-clean, never updated in its folder"""
    return shadow_fix(user) if scope in KEYED_SCOPES else USER_UPDATE


def plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def shadowing_row(keyed: list[tuple[str, Path]], versions: dict[tuple[str, Path], str], user: bool) -> Row | None:
    """S-039-4: the project- and local-scope installs of the plugin given, the repo's or every
    one on the host (#764), at any version, as one row: their count, lowest and highest
    versions, folders, and how many of those are missing, with plugin-clean's fix. None without"""
    if not keyed:
        return None
    keys = {}
    for k in keyed:
        key = version_key(f"v{versions[k]}")
        if key is None:
            raise Refused(f"error: {PLUGIN} {k[0]} install keyed on {k[1]} has version {versions[k]!r}")
        keys[versions[k]] = key
    found = sorted(keys, key=lambda v: keys[v])
    span = found[0] if len(found) == 1 else f"{found[0]} to {found[-1]}"
    folders = {p for _, p in keyed}
    missing = sum(1 for p in folders if not p.is_dir())
    installs = plural(len(keyed), "project- or local-scope install", "project- or local-scope installs")
    what = f"{installs} of {PLUGIN} ({span}, {plural(len(folders), 'folder', 'folders')}, {missing} missing)"
    fix = shadow_fix(user)
    verb = "shadows" if len(keyed) == 1 else "shadow"
    said = f"{verb} the user install" if user else "with no user install to load in their place"
    return Row("PLUGIN_SHADOWING", "plugin keyed", f"{what} {said}; {fix}", fix)


SESSION_PRECEDENCE = ("local", "project", "user", "managed")


def session_install(
    keyed: list[tuple[str, Path]], unkeyed: list[tuple[str, str]], versions: dict[tuple[str, Path], str], project: Path
) -> tuple[str, str] | None:
    """The scope and version of the install a session in the project loads (D-35), as
    shipmill's gate reads it (plugin.py's effective()): the most specific scope the plugin is
    installed at for the project, local, then project, then user, then managed; None without"""
    for scope in SESSION_PRECEDENCE:
        found = [versions[(s, p)] for s, p in keyed if s == scope and p == project]
        found += [v for s, v in unkeyed if s == scope]
        if len(found) > 1:
            raise Refused(f"error: claude plugin list --json lists {PLUGIN} twice at {scope} scope for {project}")
        if found:
            return scope, found[0]
    return None


PATH_CLI = "shipmill on PATH"  # the subject of the person's CLI's SHIPMILL_OUTDATED row (#583)
UV_UPGRADE = "uv tool upgrade shipmill"  # the fix for a lagging `uv tool install shipmill`, shipmill's launchd.UPGRADE
CLI_VERSION = re.compile(r"shipmill (\d+\.\d+\.\d+)")  # what `shipmill --version` prints (S-031-25), matched whole
VERSION_TIMEOUT = 10.0  # seconds a shipmill on PATH has to answer --version
ANSWER_SHOWN = 80  # characters of an answer that isn't `shipmill X.Y.Z` its row shows (#628)
UV_CACHE_ENVS = re.compile(r"archive-v\d+|environments-v\d+")  # the folders of uv's cache holding uvx's environments


@dataclass(frozen=True)
class PathCli:
    """The person's shipmill on PATH (#583): its path as PATH names it, and the version its
    --version printed; None for a release from before --version, which answers it exit 2, for
    one that never answered, whose reason is silent (a timeout, or it can't start), and for one
    that exits 0 printing something else, whose answer is its first line, bounded (#628)"""

    path: Path
    version: str | None
    silent: str | None = None
    answer: str | None = None


def shown_answer(stdout: str) -> str:
    """What a row shows of a --version answer that isn't `shipmill X.Y.Z`: its first line,
    cut to ANSWER_SHOWN characters; the row quotes it with control characters escaped"""
    lines = stdout.strip().splitlines()
    first = lines[0] if lines else ""
    return first if len(first) <= ANSWER_SHOWN else first[:ANSWER_SHOWN] + "..."


class NoAnswer(Exception):
    """A shipmill on PATH that never answered --version: it timed out or couldn't start. A row,
    never a stop: the gate reads this script every tick, and no plugin check holds a session (D-164)"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def own_environments(prefix: str = sys.prefix, script: Path = Path(__file__)) -> tuple[Path, ...]:
    """The environment running the check: the interpreter's, and the virtual environment that
    holds this script, when one does (the one `uvx shipmill==<version> status` puts first on
    PATH for its own run, #236)"""
    found = [Path(prefix).resolve()]
    held = next((p for p in script.resolve().parents if (p / "pyvenv.cfg").is_file()), None)
    if held is not None and held not in found:
        found.append(held)
    return tuple(found)


def uvx_environment(program: Path) -> bool:
    """Whether a resolved program lives in an environment uv's cache made for one uvx run
    (<cache>/archive-v0/<id>/, the folder holding pyvenv.cfg): another run's, such as the gate's
    `uvx shipmill@latest`, whose bin its sessions inherit first on PATH, never a person's
    install; a `uv tool install` lives in uv's tools folder instead"""
    held = next((p for p in program.parents if (p / "pyvenv.cfg").is_file()), None)
    return held is not None and UV_CACHE_ENVS.fullmatch(held.parent.name) is not None


def path_shipmill(path: str, environments: Sequence[Path]) -> Path | None:
    """The first `shipmill` on path outside the environments: a folder whose `shipmill`
    resolves into one of them is skipped, as shipmill's cli_command() skips it (#236), and so is
    one in an environment of uv's cache, a uvx run's own. An empty or relative entry names the
    working folder, a checkout that may be a pull request's, so it is never searched"""
    for folder in path.split(os.pathsep):
        if not folder or not os.path.isabs(folder):
            continue
        found = shutil.which("shipmill", path=folder)
        if found is None:
            continue
        resolved = Path(found).resolve()
        if any(resolved == env or env in resolved.parents for env in environments) or uvx_environment(resolved):
            continue
        return Path(found)
    return None


def answer_version(program: Path, timeout: float = VERSION_TIMEOUT) -> subprocess.CompletedProcess[str]:
    """`<program> --version`, given PATH and HOME only, never the watch's tokens, and timeout
    seconds; one that doesn't answer in time or can't start raises NoAnswer with the reason"""
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(Path.home())}
    try:
        return subprocess.run(
            [str(program), "--version"],
            capture_output=True,
            text=True,
            errors="replace",  # an arbitrary program's bytes: never a decode error (#628)
            check=False,
            env=env,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        raise NoAnswer(f"timed out after {timeout:g} s") from None
    except OSError as exc:
        raise NoAnswer(f"can't start: {exc.strerror or exc}") from None


def path_cli(
    path: str | None = None,
    environments: Sequence[Path] | None = None,
    execute: Callable[[Path], subprocess.CompletedProcess[str]] = answer_version,
) -> PathCli | None:
    """The person's shipmill (S-031-26): the first on path (default: $PATH) outside the
    environment running the check, with the version its --version printed; None without one. A
    non-zero exit predates --version (S-031-27), one that never answers is silent, and an exit 0
    that isn't `shipmill X.Y.Z` keeps its answer: all rows, never a stop, since the gate reads
    this script every tick (#628)"""
    searched = os.environ.get("PATH", "") if path is None else path
    program = path_shipmill(searched, own_environments() if environments is None else environments)
    if program is None:
        return None
    try:
        proc = execute(program)
    except NoAnswer as silent:
        return PathCli(program, None, silent.reason)
    if proc.returncode != 0:
        return PathCli(program, None)
    found = CLI_VERSION.fullmatch(proc.stdout.strip())
    if found is None:
        return PathCli(program, None, answer=shown_answer(proc.stdout))
    return PathCli(program, found.group(1))


def path_cli_row(cli: PathCli, plugin: str, update: str) -> Row | None:
    """S-031-26, S-031-27: the person's shipmill against the plugin a session loads (plugin, its
    version), one SHIPMILL_OUTDATED row when they differ. Older, or from before --version: uv's
    upgrade. Newer: the plugin is behind, so update, S-031-15's update of that install. None
    when they match. One that never answered is the row too, with its reason and uv's upgrade,
    and so is one whose exit 0 printed something else, with that answer quoted (#628)"""
    if cli.silent is not None:
        detail = f"{cli.path} doesn't answer shipmill --version: {cli.silent}, the plugin is {plugin}; {UV_UPGRADE}"
        return Row("SHIPMILL_OUTDATED", PATH_CLI, detail, UV_UPGRADE)
    if cli.answer is not None:
        detail = f"{cli.path} answers shipmill --version with {cli.answer!r}, the plugin is {plugin}; {UV_UPGRADE}"
        return Row("SHIPMILL_OUTDATED", PATH_CLI, detail, UV_UPGRADE)
    if cli.version is None:
        detail = f"{cli.path} predates shipmill --version, the plugin is {plugin}; {UV_UPGRADE}"
        return Row("SHIPMILL_OUTDATED", PATH_CLI, detail, UV_UPGRADE)
    mine, theirs = version_key(f"v{cli.version}"), version_key(f"v{plugin}")
    if mine is None or theirs is None:
        raise Refused(f"error: can't compare shipmill {cli.version!r} on PATH with the plugin's {plugin!r}")
    if mine == theirs:
        return None
    fix = UV_UPGRADE if mine < theirs else update
    return Row("SHIPMILL_OUTDATED", PATH_CLI, f"{cli.path} is {cli.version}, the plugin is {plugin}; {fix}", fix)


def plugin_rows(
    plugins: object,
    marketplaces: object,
    latest: str,
    folders: list[Path],
    gates: list[Path] | None = None,
    session: Path | None = None,
    cli: Callable[[], PathCli | None] | None = None,
    counted: Sequence[Path] | None = None,
) -> list[Row]:
    """The plugin's installs that apply to the repo, against the latest release: from `claude
    plugin list --json` and `claude plugin marketplace list --json`, parsed (None when claude
    isn't on PATH). An install applies at user scope, or at local or project scope in one of
    the folders (the projects Claude Code loads) or the gates. The user install behind the
    release is a SHIPMILL_OUTDATED row with its single update (S-039-2). The project- and
    local-scope installs keyed on a folder of counted (repo_folders, a repo's report), or with
    counted None on any folder of the host (shipmill factory's), at any version, are counted in
    one PLUGIN_SHADOWING row, whose fix is plugin-clean (S-039-4, #764): none is a row of its
    own. A folder is matched with symlinks resolved on both sides.
    session, the project a session in the gate's folder loads as, adds the install that
    session would load to SHIPMILL_VERSION, and says when it is behind; the gate reports it
    and still starts sessions (spec 031). cli, read only when a session loads an install, is
    the person's shipmill on PATH (path_cli), compared with that install's version (#583)"""
    newest = version_key(latest)
    if newest is None:
        raise Refused(f"error: {SHIPMILL_REPO}'s latest release {latest!r} is not a version tag")
    if plugins is None:
        return [Row("SHIPMILL_VERSION", "shipmill", f"latest {latest}; plugin: claude isn't on PATH, not read")]
    if not isinstance(plugins, list):
        raise Refused("error: claude plugin list --json: expected a JSON array")
    installs = []
    keyed = []  # every scope and folder an install of the plugin is keyed on
    unkeyed = []  # the user- and managed-scope installs: scope and version
    versions = {}
    for e in plugins:
        if not isinstance(e, dict) or e.get("id") != PLUGIN:
            continue
        if not isinstance(e.get("scope"), str) or not isinstance(e.get("version"), str):
            raise Refused(f"error: claude plugin list --json: {PLUGIN} install {e!r}")
        where = e.get("projectPath")
        if where is not None and not isinstance(where, str):
            raise Refused(f"error: claude plugin list --json: {PLUGIN} install {e!r}")
        if where is not None:
            keyed.append((e["scope"], Path(where)))
            versions[(e["scope"], Path(where))] = e["version"]
        elif e["scope"] in ("user", "managed"):
            unkeyed.append((e["scope"], e["version"]))
        if e["scope"] == "user" or (where is not None and (Path(where) in folders or Path(where) in (gates or []))):
            installs.append((e["scope"], e["version"], where))
    user = any(scope == "user" for scope, _ in unkeyed)
    rows = []
    for scope, version, where in installs:
        key = version_key(f"v{version}")
        if key is None:
            raise Refused(f"error: {PLUGIN} {scope} install has version {version!r}")
        if where is None and key < newest:  # a keyed install is the shadowing row's (S-039-4)
            rows.append(
                Row("SHIPMILL_OUTDATED", f"plugin {scope}", f"{version}, latest {latest}; {USER_UPDATE}", USER_UPDATE)
            )
    found = ", ".join(f"{scope} {version}" + (f" ({where})" if where else "") for scope, version, where in installs)
    detail = f"latest {latest}; plugin: {found or 'not installed for this repo on this host'}"
    if session is not None:
        loads = session_install(keyed, unkeyed, versions, session)
        if loads is None:
            detail += f"; a session loads none ({session})"
        else:
            key = version_key(f"v{loads[1]}")
            if key is None:
                raise Refused(f"error: {PLUGIN} {loads[0]} install has version {loads[1]!r}")
            behind = f", older than {latest}" if key < newest else ""
            detail += f"; a session loads {loads[0]} {loads[1]} ({session}){behind}"
            person = None if cli is None else cli()
            if person is not None:
                row = path_cli_row(person, loads[1], plugin_fix(loads[0], user))
                rows += [] if row is None else [row]
    own = None if counted is None else {p.resolve() for p in counted}
    shadows = [k for k in keyed if k[0] in KEYED_SCOPES and (own is None or k[1].resolve() in own)]
    shadowing = shadowing_row(shadows, versions, user)
    rows += [] if shadowing is None else [shadowing]
    market = PLUGIN.partition("@")[2]
    for m in marketplaces if isinstance(marketplaces, list) else []:
        origin = m.get("repo") if isinstance(m, dict) and m.get("name") == market else None
        if isinstance(origin, str) and origin.lower() != SHIPMILL_REPO:
            detail += f"; marketplace source {origin}, now {SHIPMILL_REPO}"
    return [Row("SHIPMILL_VERSION", "shipmill", detail), *rows]


def claude_json(claude: str, *args: str) -> object:
    out = run([claude, *args, "--json"])
    try:
        return json.loads(out)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: claude {' '.join(args)} --json printed no JSON: {exc}") from None


def main_checkout(folder: Path, common_dir: str) -> Path:
    """The project Claude Code keys a folder's local and project installs on: a linked git
    worktree's main checkout, given `git rev-parse --git-common-dir` (#198); the folder itself
    otherwise"""
    common = Path(common_dir.strip())
    return common.parent if common.name == ".git" else folder


def project_folder(folder: Path) -> Path:
    """main_checkout() of a folder on disk; a missing folder, or one outside git, is its own"""
    if not folder.is_dir():
        return folder
    cmd = ["git", "-C", str(folder), "rev-parse", "--path-format=absolute", "--git-common-dir"]
    # LC_ALL=C: the "not a git repository" check reads git's message, which a localized git translates
    env = {**gh_call.environ(), "LC_ALL": "C"}
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env)
    if proc.returncode != 0 and "not a git repository" in proc.stderr:
        return folder
    if proc.returncode != 0:
        sys.stderr.write(f"error: git rev-parse in {folder}: {proc.stderr.strip()}\n")
        raise SystemExit(2)
    return main_checkout(folder, proc.stdout)


def gate_home(repo: str, home: Path) -> Path:
    """The gate's checkout for owner/name where shipmill-setup puts it (#1156)"""
    owner, _, name = repo.partition("/")
    return home / GATES / owner / name


def plugin_folders(repo_dir: Path, workdir: Path | None, outside: Path | None = None) -> tuple[list[Path], list[Path]]:
    """The projects Claude Code loads for the checkout and the gate's working directory, and
    the gate's checkouts, keyed apart from them (#233): the conventional tmp/shipmill-gate,
    outside (gate_home, #1156) when it is a folder, the working directory, and the checkout
    itself when either is a linked worktree. A conventional checkout that is a clone of its
    own is a project too, whose installs its sessions load"""
    main = project_folder(repo_dir)
    folders, gates = [main], [main / GATE_CHECKOUT]
    if outside is not None and outside.is_dir():
        gates.append(outside)
    for conventional in gates:
        if conventional.is_dir() and project_folder(conventional) == conventional:  # a clone of its own
            folders.append(conventional)
    for folder in [repo_dir] if workdir is None else [repo_dir, workdir]:
        project = project_folder(folder)
        if project not in folders:
            folders.append(project)
        if folder != project and folder not in gates:
            gates.append(folder)
    return folders, gates


def latest_release(execute: Callable[[list[str]], str] = run) -> str:
    """shipmill's latest release tag: the ref of the marketplace entry on shipmill/shipmill's
    default branch (S-031-2), never `gh release view`: an install can only be updated to what
    the marketplace serves"""
    return marketplace_release(execute(READ_MARKETPLACE))


def repo_worktrees(folder: Path) -> list[Path]:
    """The checkouts of folder's repository, as `git worktree list --porcelain` lists them: its
    main checkout and each linked worktree, one gone from disk included until git prunes it;
    none for a missing folder or one outside git"""
    if not folder.is_dir():
        return []
    cmd = ["git", "-C", str(folder), "worktree", "list", "--porcelain"]
    # LC_ALL=C: the "not a git repository" check reads git's message, which a localized git translates
    env = {**gh_call.environ(), "LC_ALL": "C"}
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env)
    if proc.returncode != 0 and "not a git repository" in proc.stderr:
        return []
    if proc.returncode != 0:
        sys.stderr.write(f"error: git worktree list in {folder}: {proc.stderr.strip()}\n")
        raise SystemExit(2)
    return [Path(line[len("worktree ") :]) for line in proc.stdout.splitlines() if line.startswith("worktree ")]


def repo_folders(folders: Sequence[Path], gates: Sequence[Path]) -> list[Path]:
    """#764: the folders a repo's report counts keyed installs on: plugin_folders' projects and
    gate checkouts, and every checkout of their repositories (the main checkout's linked
    worktrees among them), symlinks resolved"""
    found: list[Path] = []
    for folder in [*folders, *gates, *(t for f in folders for t in repo_worktrees(f))]:
        resolved = folder.resolve()
        if resolved not in found:
            found.append(resolved)
    return found


def shipmill_rows(repo: str, repo_dir: Path, *, host_wide: bool) -> list[Row]:
    """The host's shipmill plugin against shipmill's latest release, the marketplace's (S-031-2).
    host_wide counts every keyed install on the host in PLUGIN_SHADOWING, as shipmill factory
    reports it; a repo's report (doctor, setup_state.py, status, the watch) counts only those
    keyed on the repo's folders (repo_folders, #764)"""
    latest = latest_release()
    plist = gate_plist(repo)
    workdir = plist.get("WorkingDirectory") if plist else None
    outside = gate_home(repo, Path.home())
    folders, gates = plugin_folders(repo_dir, Path(workdir) if isinstance(workdir, str) else None, outside)
    session = project_folder(gate_folder(repo_dir, workdir if isinstance(workdir, str) else None, outside))
    claude = shutil.which("claude")
    if claude is None:
        return plugin_rows(None, None, latest, folders, gates)
    plugins = claude_json(claude, "plugin", "list")
    market = claude_json(claude, "plugin", "marketplace", "list")
    counted = None if host_wide else repo_folders(folders, gates)
    return plugin_rows(plugins, market, latest, folders, gates, session, path_cli, counted)


def gate_folder(repo_dir: Path, workdir: str | None, outside: Path | None = None) -> Path:
    """The folder the gate starts its sessions in: launchd's working directory, else outside
    (gate_home, where shipmill-setup puts it since #1156) when it exists, else the
    tmp/shipmill-gate beside the main checkout of a gate set up before it when that exists,
    else the checkout"""
    if workdir is not None:
        return Path(workdir)
    if outside is not None and outside.is_dir():
        return outside
    beside = project_folder(repo_dir) / GATE_CHECKOUT
    return beside if beside.is_dir() else repo_dir


def skill_names() -> list[str]:
    """shipmill's skills: the folders beside this skill's that hold a SKILL.md"""
    return sorted(path.parent.name for path in SKILLS.glob("*/SKILL.md"))


def shadow_rows(home: Path, names: list[str]) -> list[Row]:
    """The links and copies of shipmill's skills, named in names, in the home folder's user
    skills (~/.claude/skills, ~/.agents/skills): a prompt's /<name> loads one of them in place
    of the plugin's (#236). A link into the plugin's cache is the plugin's own. A person's fix
    in their home folder, never an agent's. Only a folder with a SKILL.md loads as a skill, so
    a broken link or a plain file of that name shadows nothing"""
    cache = (home / PLUGIN_CACHE).resolve()
    rows = []
    for folder in USER_SKILLS:
        for name in names:
            path = home / folder / name
            if not (path / "SKILL.md").is_file():
                continue
            target = path.resolve()
            if target == cache or cache in target.parents:
                continue
            what, remove = (f"a link to {target}", f"rm {path}") if path.is_symlink() else ("a copy", f"rm -r {path}")
            fix = f"remove it ({remove}) or call the skill as /shipmill:{name}"
            rows.append(
                Row("SKILL_SHADOWED", name, f"{path} is {what}: /{name} loads it, not the plugin's; {fix}", fix)
            )
    return rows


# -- repository settings -------------------------------------------------------------------


def settings_rows(repo: str, delete_on_merge: object) -> list[Row]:
    """The repo settings the pipeline relies on, from `gh repo view`; a value that isn't a
    boolean is refused, never guessed"""
    if not isinstance(delete_on_merge, bool):
        raise Refused(f"error: gh repo view {repo}: deleteBranchOnMerge is {delete_on_merge!r}, not a boolean")
    if delete_on_merge:
        return []
    fix = f"gh repo edit {repo} --delete-branch-on-merge"
    return [Row("BRANCH_DELETE_OFF", repo, f"merged PR branches stay on GitHub; turn it on: {fix}", fix)]


# -- workflows -----------------------------------------------------------------------------


def active_rows(runs: list[ActiveRun], now: dt.datetime, jobs: Callable[[ActiveRun], list[Job] | None]) -> list[Row]:
    """The queued and running workflow runs, oldest first, each with what its jobs do (#1014):
    a run queued behind another's job on the one runner reads no job started, not a stall"""
    return [
        Row(
            "RUNS_ACTIVE",
            r.workflow,
            f"{r.status} {ago(now - r.created)}: {r.event} on {r.branch}, {r.url}; {jobs_note(jobs(r))}",
        )
        for r in sorted(runs, key=lambda r: r.created)
        if r.status in ACTIVE
    ]


def jobs_note(jobs: list[Job] | None) -> str:
    """What a run's jobs do: the running ones with their starts, else whether any started;
    None, jobs GitHub wouldn't show, reads unreadable, never a guess"""
    if jobs is None:
        return "jobs unreadable"
    running = [j for j in jobs if j.status == "in_progress"]
    if running:
        return "running: " + ", ".join(f"{j.name} since {clock(j.started)}" for j in running)
    if any(j.status == "completed" for j in jobs):
        return "no job running"
    return "no job started"


def clock(at: dt.datetime | None) -> str:
    """A job's start as HH:MM UTC; a running job without one is GitHub's answer refused"""
    if at is None:
        raise Refused("error: gh api .../jobs listed an in_progress job with no started_at")
    return at.astimezone(dt.UTC).strftime("%H:%M UTC")


# a jobs read GitHub refuses the token (the App's 403) or doesn't show it (404): `jobs unreadable`
JOBS_UNREADABLE = re.compile(r"\(HTTP 40[34]\)")


def fetch_jobs(
    repo: str, run_id: int, execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture
) -> list[Job] | None:
    """The run's jobs of its latest attempt; None when GitHub refuses or hides them (403,
    404), and any other failure stops the watch as a failed read does (#1014)"""
    cmd = ["gh", "api", "--paginate", f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100", "--jq", ".jobs[]"]
    proc = execute(cmd)
    if proc.returncode != 0 and JOBS_UNREADABLE.search(proc.stderr):
        return None
    found = []
    for line in checked(cmd, proc).splitlines():
        if not line.strip():
            continue
        j = json.loads(line)
        if not isinstance(j, dict) or not isinstance(j.get("name"), str) or not isinstance(j.get("status"), str):
            raise Refused(f"error: {shown_command(cmd)} listed a job without a name and a status: {line}")
        started = j.get("started_at")
        found.append(Job(j["name"], j["status"], parse_time(started) if isinstance(started, str) else None))
    return found


def fetch_active(repo: str) -> list[ActiveRun]:
    """The repo's newest runs of every workflow; a run still active is among them"""
    fields = "workflowName,status,event,headBranch,createdAt,url,databaseId"
    out = run(["gh", "run", "list", "-R", repo, "-L", "100", "--json", fields])
    return [
        ActiveRun(
            r["workflowName"],
            r["status"],
            r["event"],
            r["headBranch"],
            parse_time(r["createdAt"]),
            r["url"],
            int(r["databaseId"]),
        )
        for r in json.loads(out)
    ]


# spec 044: the host's rows `shipmill factory` reads, a section at a time, so one check's
# failure leaves the others: the live sessions, and the shipmill installs and skill copies
HOST_SECTIONS = ("sessions", "shipmill")


def host_rows(section: str, repo: str, repo_dir: Path, now: dt.datetime, *, host_wide: bool) -> list[Row]:
    """host_wide: shipmill factory's read of the shipmill section, whose PLUGIN_SHADOWING counts
    every keyed install on the host; shipmill status reads the repo's (#764)"""
    if section == "sessions":  # #1155: with the host's gate jobs whose checkout is gone, as factory reads them
        return [*live_rows(repo, repo_dir, now), *gate_checkout_rows()]
    return [*shipmill_rows(repo, repo_dir, host_wide=host_wide), *shadow_rows(Path.home(), skill_names())]


# -- a red default branch (spec 079) ---------------------------------------------------------

# shipmill.scripts.base_red (moved by S-148-9), run in a child that imports the package
BASE_RED_COMMAND = package_command("shipmill.scripts.base_red")
BASE_LIMIT = 30  # base_red.py's --limit, which a NO_GREEN row names
BASE_STATES = ("GREEN", "PENDING", "RERUN_DUE", "CULPRIT", "CANDIDATES", "NO_GREEN")
BASE_KEYS = frozenset({"state", "branch", "sha", "failed", "pending", "rerun", "candidates", "repair", "asked"})
BASE_SHA = re.compile(r"[0-9a-f]{7,64}")
LAND_SKILL = "github-pr-triage"  # its ci-failures.md's "A red default branch" says what a session does


@dataclass(frozen=True)
class BaseReading:
    """base_red.py --json's reading, checked: what a BASE_RED row names of it. candidates are
    each candidate's merged pull request number, or None for a commit no pull request merged,
    with its SHA"""

    state: str
    branch: str
    sha: str
    pending: tuple[str, ...]
    rerun: tuple[str, ...]
    candidates: tuple[tuple[str, int | None], ...]
    repair: tuple[int, ...]
    asked: tuple[int, ...]


def base_numbers(data: dict[str, Any], key: str) -> tuple[int, ...]:
    found = data[key]
    if not isinstance(found, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in found):
        raise Refused(f"error: base_red.py printed {key} {found!r}, not a list of numbers")
    return tuple(found)


def base_urls(items: object, key: str) -> tuple[str, ...]:
    if not isinstance(items, list) or not all(isinstance(u, str) and u.startswith("https://") for u in items):
        raise Refused(f"error: base_red.py printed {key} {items!r}, not a list of URLs")
    return tuple(items)


def base_reading(text: str, branch: str) -> BaseReading:
    """base_red.py --json's object, refused unless it has every key with the shape it names"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Refused(f"error: base_red.py printed {text[:200]!r}, not JSON: {exc}") from None
    if not isinstance(data, dict) or not set(data) >= BASE_KEYS:
        raise Refused(
            f"error: base_red.py printed {str(data)[:200]}, not a reading with {', '.join(sorted(BASE_KEYS))}"
        )
    if data["state"] not in BASE_STATES or data["branch"] != branch:
        raise Refused(f"error: base_red.py read {data['state']!r} of {data['branch']!r}, not a state of {branch}")
    sha = data["sha"]
    if not isinstance(sha, str) or BASE_SHA.fullmatch(sha) is None:
        raise Refused(f"error: base_red.py printed sha {sha!r}, not a commit")
    pending = data["pending"]
    if not isinstance(pending, list) or not all(isinstance(p, dict) for p in pending):
        raise Refused(f"error: base_red.py printed pending {pending!r}, not a list of checks")
    candidates = []
    found = data["candidates"]
    if not isinstance(found, list):
        raise Refused(f"error: base_red.py printed candidates {found!r}, not a list")
    for candidate in found:
        commit = candidate.get("sha") if isinstance(candidate, dict) else None
        pull = candidate.get("pull") if isinstance(candidate, dict) else None
        number = isinstance(pull, int) and not isinstance(pull, bool)
        if not isinstance(commit, str) or BASE_SHA.fullmatch(commit) is None or not (pull is None or number):
            raise Refused(f"error: base_red.py printed candidate {str(candidate)[:200]}, not a commit and its pull")
        candidates.append((commit, pull))
    return BaseReading(
        data["state"],
        branch,
        sha,
        base_urls([p.get("url") for p in pending], "pending"),
        base_urls(data["rerun"], "rerun"),
        tuple(candidates),
        base_numbers(data, "repair"),
        base_numbers(data, "asked"),
    )


def numbered(numbers: Sequence[int]) -> str:
    return " ".join(f"#{n}" for n in numbers)


def base_row(reading: BaseReading, level: str, repo: str) -> Row | None:
    """The BASE_RED row of a reading (S-079-6): for every state but GREEN, its detail the state
    in words and the numbers it names, then the repair or question open; for GREEN with the
    question issue still open, `green again, close #Q`; else none. An agent's row only under
    [autonomy] revert propose or act, and then for green again, or a reading with neither a
    repair nor a question open (with one, it is tier 3's or tier 4's), save PENDING, a rerun
    still running, which has nothing for a session to do yet"""
    subject = f"{reading.branch}@{reading.sha[:7]}"
    acts = level in ("propose", "act")
    if reading.state == "GREEN":
        if not reading.asked:
            return None
        said = shlex.quote(f"{subject} is green again")
        fix = "; ".join(f"shipmill gh issue close {n} -R {repo} --comment {said}" for n in reading.asked)
        return Row(BASE_RED, subject, f"green again, close {numbered(reading.asked)}", fix, needs_agent=acts)
    names = " ".join(f"#{pull}" if pull is not None else sha[:7] for sha, pull in reading.candidates)
    words = {
        "PENDING": "rerun running",
        "RERUN_DUE": "rerun due",
        "CULPRIT": f"culprit {names}",
        "CANDIDATES": f"candidates {names}",
        "NO_GREEN": f"no green in the last {BASE_LIMIT} commits",
    }[reading.state]
    parts = [words]
    parts += [f"repair open: {numbered(reading.repair)}"] if reading.repair else []
    parts += [f"asked in {numbered(reading.asked)}"] if reading.asked else []
    if reading.repair:
        fix = skill_fix(LAND_SKILL, repo)  # land the repair (D-75)
    elif reading.asked:
        fix = f"answer the needs-decision question on {repo} {numbered(reading.asked)}"
    elif reading.state == "RERUN_DUE":
        fix = "; ".join(rerun_fix(repo, url) for url in reading.rerun)
    elif reading.state == "PENDING":
        fix = f"wait for the rerun: {' '.join(reading.pending)}"
    else:
        fix = skill_fix(LAND_SKILL, repo)
    agent = acts and reading.state != "PENDING" and not reading.repair and not reading.asked
    return Row(BASE_RED, subject, "; ".join(parts), fix, needs_agent=agent)


def base_red_rows(
    repo: str, repo_dir: Path, branch: str, bot_login: str | None, level: str, execute: Spawn = spawn
) -> list[Row]:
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
# gate's headless notifications read. TIERS names watch rows only (S-127-6): its ISSUES rows
# are one per triage state, tier 4's those triage_state.py's STATES places in tier 4
# (DECIDED_STATES) and tier 6's every other. Tiers 5 and 7 and BOT_STALLED are the sweep's: the gate
# reads them from its last --sweep. D-69 (#921) retired tier 8, UNANNOUNCED
TIERS: dict[int, tuple[str, ...]] = {
    1: ("INCIDENT_OPEN", "OPERATE_FAILED"),
    2: (BASE_RED, "BOT_FAILED", "NOT_PUBLISHED", "WORK_BRANCH_STALE", "BOT_STALLED"),  # BASE_RED first (spec 079)
    # LAND_DUE: the land window's queue head (spec 056); AGENT_DRAFT: the App's own draft to resume (D-67)
    # PRS_PARKED: report only, so tier 3 shows what it left out of PRS_OPEN (S-061-11)
    3: ("LAND_DUE", "PRS_OPEN", "AGENT_DRAFT", "NEEDS_DECISION", "PRS_PARKED"),
    4: (VETOED, "ISSUES", "NEEDS_DECISION"),
    5: ("UPGRADE_PENDING", "UPSTREAM_DUE"),
    6: ("ISSUES",),
    # PLANS: read without the goal report, so no goal's PLAN_DUE (D-165); SPEC_DUE and
    # FEEDBACK_DUE: accepted opportunities and handed-over requests (spec 074). D-165 (#2488):
    # DIRECTION_DUE is no gate row; the weekly retro takes it up
    7: ("DIRECTION_PENDING", "PLANS", "SPEC_DUE", "FEEDBACK_DUE"),
}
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
DECIDED_STATES = frozenset(r.name for r in TRIAGE.STATES if r.tier == 4 and r.row == ISSUE_ROW)
ASKED = (TRIAGE.DECISION_LABEL, TRIAGE.DECIDED_LABEL)  # tier 4's items; tier 3 reads these pull requests' comments
COMMENTS_LAST = 100  # comments a batched read takes of each item; one with more is read whole
COMMENTS_CHUNK = 50  # items one batched comment query reads, so a long list never asks too much of one query
# the open pull requests' fields gh pr list reads, and --known holds; assignees: whom a person's one waits on
# (#853); author: whether a draft is the App's own (D-67, #914); body: its Depends on lines (spec 041)
PR_FIELDS = "number,isDraft,isCrossRepository,labels,headRefOid,assignees,author,body"


@dataclass(frozen=True)
class Known:
    """What shipmill gate's change check read already (--known FILE), so a tier reads none of
    it again (spec 046): GitHub's default branch, whether a shipmill-hold is open (the gate
    walks only without one, D-15), the open pull requests as `gh pr list --json
    number,isDraft,isCrossRepository,labels,headRefOid,assignees,author` prints them, the open incidents, and
    the newest workflow runs, each with its workflow's file name. base_read (spec 079): whether
    tier 2 runs base_red.py, which the gate says from the default head's check rollup and its
    last reading; a file without the key, as a gate before it writes, reads it"""

    default_branch: str
    held: bool
    prs: list[dict[str, Any]]
    incidents: list[Issue]
    runs: list[tuple[str, Run]]
    base_read: bool = True


KNOWN_KEYS = frozenset({"default_branch", "held", "prs", "incidents", "runs"})
BASE_READ = "base_read"  # spec 079: known.json's one optional key


def read_known(path: Path) -> Known:
    """--known's file, refused unless it holds exactly what Known names, base_read or not"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # json.JSONDecodeError is a ValueError
        raise Refused(f"error: --known {path}: {exc}") from None
    return known_of(data, f"--known {path}")


def known_of(data: object, where: str) -> Known:
    """What the change check read, as --known's file holds it (S-148-10: the gate passes it as a
    value), refused unless it holds exactly what Known names, base_read or not; where names it in
    the refusal"""
    try:
        if not isinstance(data, dict) or set(data) - {BASE_READ} != KNOWN_KEYS:
            raise ValueError("expected exactly default_branch, held, prs, incidents, and runs, and base_read or not")
        if not isinstance(data["default_branch"], str) or not data["default_branch"]:
            raise ValueError("default_branch must be a branch name")
        if not isinstance(data["held"], bool):
            raise ValueError("held must be true or false")
        if not isinstance(data.get(BASE_READ, True), bool):
            raise ValueError("base_read must be true or false")
        for key in ("prs", "incidents", "runs"):
            if not isinstance(data[key], list) or not all(isinstance(item, dict) for item in data[key]):
                raise ValueError(f"{key} must be a list of objects")
        for pr in data["prs"]:
            if set(pr) != set(PR_FIELDS.split(",")):
                raise ValueError(f"a pull request needs exactly gh pr list's fields, got {sorted(pr)}")
            if not known_pr(pr):
                raise ValueError(f"pull request {pr['number']!r} is not as gh pr list prints it")
        for i in data["incidents"]:
            if not isinstance(i.get("labels"), list) or not isinstance(i.get("closing_prs"), list):
                raise ValueError(f"incident {i.get('number')!r}: labels and closing_prs must be lists")
        incidents = [
            Issue(
                int(i["number"]),
                str(i["title"]),
                "",
                parse_time(i["createdAt"]),
                str(i["author"]),
                tuple(str(label) for label in i["labels"]),
                tuple(int(n) for n in i["closing_prs"]),
            )
            for i in data["incidents"]
        ]
        runs = [
            (
                str(r["workflow"]),
                Run(str(r["status"]), str(r["conclusion"] or ""), parse_time(r["createdAt"]), r["url"]),
            )
            for r in data["runs"]
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise Refused(f"error: {where}: {exc}") from None
    return Known(data["default_branch"], data["held"], list(data["prs"]), incidents, runs, data.get(BASE_READ, True))


def known_pr(pr: dict[str, Any]) -> bool:
    """Whether a --known pull request's values are gh pr list's: a number, two flags, its
    labels as objects with a name, its assignees as objects with a login, and its author as
    one too (null for a deleted account)"""
    number = pr["number"]
    author = pr["author"]
    return (
        isinstance(number, int)
        and not isinstance(number, bool)
        and (author is None or (isinstance(author, dict) and isinstance(author.get("login"), str)))
        and isinstance(pr["isDraft"], bool)
        and isinstance(pr["isCrossRepository"], bool)
        and isinstance(pr["body"], str)
        and isinstance(pr["labels"], list)
        and all(isinstance(label, dict) and isinstance(label.get("name"), str) for label in pr["labels"])
        and isinstance(pr["assignees"], list)
        and all(isinstance(a, dict) and isinstance(a.get("login"), str) for a in pr["assignees"])
    )


def known_runs(known: Known | None, workflow: str, repo: str) -> list[Run]:
    """The workflow's ten newest runs, newest first, from the change check's runs; read with
    gh run list without them, or when none of the newest runs the gate read is the workflow's"""
    found = [] if known is None else [r for name, r in known.runs if name == workflow]
    return sorted(found, key=lambda r: r.created, reverse=True)[:10] if found else fetch_runs(repo, workflow)


def split_issues(rows: list[Row], decided: bool) -> list[Row]:
    """The ISSUES row as one row per triage state, `STATE #N ...`, tier 4's states with
    decided and every other without; any other row as it is"""
    split: list[Row] = []
    for row in rows:
        if row.state != "ISSUES":
            split.append(row)
            continue
        for part in row.detail.split("; "):
            if (part.split(" ", 1)[0] in DECIDED_STATES) == decided:
                split.append(Row("ISSUES", row.subject, part, row.fix))
    return split


def comment_login(author: dict[str, Any] | None) -> str:
    """A comment author's login as the REST API shows it: a Bot's with "[bot]", a deleted
    account's as ghost"""
    if author is None:
        return GHOST
    login = str(author["login"])
    return f"{login}[bot]" if author.get("__typename") == "Bot" else login


def batched_comments(repo: str, numbers: Sequence[int], read: Callable[[list[str]], str] = run) -> dict[int, Comments]:
    """Each issue's or pull request's conversation comments, oldest first, in one GraphQL
    query per COMMENTS_CHUNK items (spec 046): the last COMMENTS_LAST of each, and one with
    more read whole with pr_comments. No query without a number"""
    wanted = sorted(set(numbers))
    found: dict[int, Comments] = {}
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        found.update(comments_chunk(repo, wanted[start : start + COMMENTS_CHUNK], read))
    return found


def comments_chunk(repo: str, wanted: list[int], read: Callable[[list[str]], str]) -> dict[int, Comments]:
    """batched_comments' one query, for at most COMMENTS_CHUNK items"""
    owner, _, name = repo.partition("/")
    nodes = "nodes { author { __typename login } authorAssociation body createdAt }"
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
            found[n] = pr_comments(repo, n, read)
            continue
        found[n] = [
            Comment(
                comment_login(c["author"]),
                str(c["authorAssociation"]),
                c["body"] or "",
                comment_time(c.get("createdAt")),
            )
            for c in comments["nodes"]
        ]
    return found


def asked(item: dict[str, Any]) -> bool:
    """An open pull request labelled needs-decision or decided, as gh pr list prints it"""
    return any(label["name"] in ASKED for label in item["labels"])


def open_prs(repo: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = json.loads(run(["gh", "pr", "list", "-R", repo, "--json", PR_FIELDS, "-L", "100"]))
    return found


def default_branch(repo: str, known: Known | None) -> str:
    if known is not None:
        return known.default_branch
    view = json.loads(run(["gh", "repo", "view", repo, "--json", "defaultBranchRef"]))
    return str(view["defaultBranchRef"]["name"])


def fetched_tags(
    repo: str, repo_dir: Path, text: str | None, known: Known | None, fetched: str | None = None
) -> list[Tag]:
    """The version tags, newest first, once the landing branch and its tags are fetched"""
    fetch_landing(repo_dir, landing_branch(text, POLICY, default_branch(repo, known)), fetched)
    return version_tags(repo_dir)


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


def production_rows(
    args: argparse.Namespace, repo_dir: Path, text: str | None, known: Known | None, now: dt.datetime
) -> list[Row]:
    """Tier 1: OPERATE_FAILED and INCIDENT_OPEN, for a config with environments, as the full
    report reads them, from the change check's runs and incidents"""
    if text is None:
        return []
    read = config(text, POLICY, args.incident_label)
    if not read.environments:
        return []
    caller = operate_caller(repo_dir)
    rows = operate_rows(known_runs(known, caller[0], args.repo), caller[0], args.repo) if caller else []
    incidents = known.incidents if known is not None else fetch_issues(args.repo, "--label", read.incident_label)
    return rows + incident_rows(incidents, read.incident_label, now, args.repo)


def lane_rows(
    args: argparse.Namespace, repo_dir: Path, text: str | None, known: Known | None, now: dt.datetime
) -> list[Row]:
    """Tier 2 but BOT_STALLED (the sweep's): BASE_RED from base_red.py when the change check
    asks for it (spec 079), BOT_FAILED from the change check's runs, the work branches, and
    NOT_PUBLISHED for the newest tag alone"""
    grace = dt.timedelta(minutes=args.grace)
    rows = tier_base_rows(args, repo_dir, text, known)
    bot = bot_workflow(repo_dir, args.config)
    if bot is not None and text is not None:
        workflow, shipmill = bot
        branches = work_branches(repo_dir) if shipmill else {}
        runs = known_runs(known, workflow, args.repo)
        rows += [r for r in bot_rows(runs, None, now, grace, workflow, args.repo) if r.state == "BOT_FAILED"]
        owners = fetch_unfinished(args.repo, workflow) if branches else []
        rows += work_branch_rows(branches, owners, workflow, args.repo)
    tags = fetched_tags(args.repo, repo_dir, text, known, args.fetched)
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
    args: argparse.Namespace, repo_dir: Path, text: str | None, known: Known | None, execute: Spawn = spawn
) -> list[Row]:
    """Tier 2's BASE_RED (spec 079): base_red.py's reading of GitHub's default branch, run only
    when --known asks for it (base_read) or there is no --known, with [autonomy] revert"""
    if known is not None and not known.base_read:
        return []
    level = "observe" if text is None else config(text, POLICY, args.incident_label).revert
    return base_red_rows(args.repo, repo_dir, default_branch(args.repo, known), args.bot_login, level, execute)


def land_level(args: argparse.Namespace, text: str | None, known: Known | None, now: dt.datetime) -> str | None:
    """The effective [autonomy] land level, None without [agents], under a hold the change
    check found or, without it, read"""
    if text is None or agents_table(text, POLICY) is None:
        return None
    if known is not None:
        held = known.held
    else:
        held = bool(hold_rows(fetch_issues(args.repo, "--label", HOLD_LABEL), now, args.repo))
    return held_land(config(text, POLICY, args.incident_label).land, held)


def landing_rows(
    args: argparse.Namespace, repo_dir: Path, text: str | None, known: Known | None, now: dt.datetime
) -> list[Row]:
    """Tier 3: LAND_DUE (spec 056), PRS_OPEN, and AGENT_DRAFT from the change check's pull
    requests, and the ones waiting on a decision, whose comments, with those labelled decided
    and the --bot-login's drafts (D-67), are one batched read. The land window and its queue's
    label events are read only with a queued pull request open"""
    prs = known.prs if known is not None else open_prs(args.repo)
    wanted = [int(pr["number"]) for pr in prs if asked(pr) or own_draft(pr, args.bot_login)]
    comments = batched_comments(args.repo, wanted)
    land = land_level(args, text, known, now)
    queue, _ = land_queue(args.repo, repo_dir, text, default_branch(args.repo, known), prs, now, args.tool)
    rows = intake(args.repo, 0, "", prs, comments.__getitem__, args.bot_login, args.trusted_only, land, queue=queue)
    return tier_expedite(args, text, [r for r in rows if r.state in TIERS[3]])


def upgrade_issues(repo: str, text: str | None) -> list[Issue]:
    """The open shipmill-upgrade issues carrying the upgrade's marker, which triage never reads
    as its work (spec 014); none without a config"""
    if text is None:
        return []
    return [i for i in fetch_issues(repo, "--label", UPGRADE_LABEL) if upgrade_id(i) is not None]


def asked_upgrades(upgrades: list[Issue], level: str) -> list[int]:
    """The upgrade issues labelled needs-decision whose question can wait on a reply, as
    upgrade_rows reads them under [autonomy] upgrade level, so tier 4's NEEDS_DECISION is the
    full report's"""
    return [i.number for i in upgrades if TRIAGE.DECISION_LABEL in i.labels and upgrade_open(i, level)]


def asked_rows(
    args: argparse.Namespace, repo_dir: Path, text: str | None, known: Known | None, now: dt.datetime
) -> list[Row]:
    """Tier 4: VETOED and triage's DECIDED, from the open items labelled needs-decision or
    decided and the closed pull requests labelled decided, with their comments; the items still
    waiting on a reply are NEEDS_DECISION, an upgrade issue's too"""
    table = None if text is None else agents_table(text, POLICY)
    untrusted = plan_trust(args, repo_dir, table, given=args.config)
    if untrusted is None:
        return []
    home = None if text is None else triage_home(text, POLICY, args.repo)
    code, triage = triage_run(args.repo, args.bot_login, args.trusted_only, home, args.role, ASKED)
    upgrades = upgrade_issues(args.repo, text)
    level = "observe" if text is None else config(text, POLICY, args.incident_label).upgrade
    waiting = asked_upgrades(upgrades, level)
    prs = [pr for pr in (known.prs if known is not None else open_prs(args.repo)) if asked(pr)]
    closed = decided_prs(args.repo, now)
    numbers = [*waiting, *(int(pr["number"]) for pr in prs), *(int(pr["number"]) for pr in closed)]
    comments = batched_comments(args.repo, numbers)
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
    )
    found = [r for r in asked_issues(split_issues(rows, decided=True), triage) if r.state in TIERS[4]]
    # spec 086: each ISSUES row's impact, from one chain walk over the repo's open issues
    return tier_impact(args, found, lambda: open_starts(args.repo))


def asked_issues(rows: list[Row], triage: str) -> list[Row]:
    """Tier 4's rows less a DECIDED read from a relay (an issue labelled decided with the
    needs-decision label off reads one too), which tier 6 alone gives, so no tick hands it from
    both tiers (D-58)"""
    relays = relayed_numbers(triage)
    kept: list[Row] = []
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
        if row["state"] == "DECIDED" and str(row.get("note", "")).endswith(f", {TRIAGE.RELAYED}"):
            found.add(f"#{row['number']}")
    return frozenset(found)


def issue_rows(args: argparse.Namespace, repo_dir: Path, text: str | None, known: Known | None) -> list[Row]:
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
        args.repo, args.bot_login, args.trusted_only, home, args.role, parked=parked, patch=args.patch, wip=wip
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
    found = tier_expedite(args, text, found) + spec_rows(args.repo, repo_dir, branch, triage)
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
    if value["unheld"] not in TRIAGE.CANDIDATES:
        raise Refused(f"{shown}: unheld must be one of {', '.join(TRIAGE.CANDIDATES)}")
    holds = []
    for hold in value["holds"]:
        if not isinstance(hold, dict) or set(hold) != {"kind", "on", "state", "until", "vetoed", "pr"}:
            raise Refused(f"{shown}: a hold needs exactly kind, on, state, until, vetoed, and pr")
        texts = [hold[k] for k in ("until", "vetoed", "pr")]
        if (
            hold["kind"] not in START_KINDS
            or hold["state"] not in HOLD_STATES
            or not isinstance(hold["on"], str)
            or re.fullmatch(r"[\w.-]+/[\w.-]+#[1-9]\d*", hold["on"]) is None
            or not all(t is None or isinstance(t, str) for t in texts)
            or (hold["pr"] is not None and re.fullmatch(r"#[1-9]\d*", hold["pr"]) is None)
        ):
            raise Refused(f"{shown}: a hold is malformed")
        holds.append(Hold(hold["kind"], hold["on"], hold["state"], hold["until"], hold["vetoed"], hold["pr"]))
    return Start(value["unheld"], tuple(holds))


def with_start(
    rows: list[Row], records: Mapping[int, tuple[str, Start]], skipped: frozenset[int], repo: str
) -> list[Row]:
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


def relayed_rows(rows: list[Row], triage: str) -> list[Row]:
    """Tier 6's DECIDED: the issues triage_state.py reads DECIDED from an answer relayed from a
    session (its note ends "relayed"), whose label is off, so tier 4 never reads them, as an
    ISSUES row `DECIDED #N ...`; an issue the intake left out of ISSUES stays out"""
    relays = relayed_numbers(triage)
    found: list[Row] = []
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

    rows: list[Row]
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


def issue_numbers(row: Row) -> list[int] | None:
    """An ISSUES row's issues, each `STATE #N ...` part's numbers (the full report joins the
    parts with "; "); None for a part with any other word, as SPEC_UNSPLIT's"""
    found: list[int] = []
    for part in row.detail.split("; "):
        words = part.split(" ")[1:]
        if not words or not all(re.fullmatch(r"#\d+", w) for w in words):
            return None
        found += [int(w[1:]) for w in words]
    return found


def with_impact(rows: list[Row], held: Mapping[int, int]) -> list[Row]:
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
        marked.append(replace(row, impact=tuple(impact)))
    return marked


def tier_impact(
    args: argparse.Namespace,
    rows: list[Row],
    starts: Callable[[], list[str]],
    execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = capture,
) -> list[Row]:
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

# trends.py's file, as the DRIFT row's fix names it for a person to run (the command table's path)
TRENDS = SKILLS / script_commands.COMMANDS[script_commands.SCRIPT]["trends"]
# shipmill.scripts.trends (moved by S-148-9), run in a child that imports the package this one is
# in, as retro.py runs metrics (its METRICS_COMMAND), so no module under src/shipmill runs a script
TRENDS_BOOT = (
    "import runpy, sys; sys.path.append(sys.argv.pop(1)); "
    "runpy.run_module('shipmill.scripts.trends', run_name='__main__', alter_sys=True)"
)
TRENDS_COMMAND = (sys.executable, "-P", "-c", TRENDS_BOOT, str(Path(__file__).resolve().parents[2]))
TREND_SERIES = ("ci_pass_rate", "flaky_reruns", "review_time", "lead_time")  # trends.py's SERIES
RUN_TRENDS = frozenset({"ci_pass_rate", "flaky_reruns"})  # diagnosed by workflow, the others by pull request
TREND_TIERS = frozenset({"no data", "ok", "log", "report"})
DRIFT_TIER = "report"  # the one tier the watch reports; log is trends.py's own output alone
TRENDS_HEADER = re.compile(r"^\s*\[+\s*[\"']?trends[\"']?\s*[\].]")  # [trends], [[trends]], [trends.x]
TRENDS_ROOT_KEY = re.compile(r"^\s*[\"']?trends[\"']?\s*[.=]")  # a root key that sets trends inline


def trends_configured(text: str, policy: Path) -> bool:
    """Whether the config has a [trends] section (spec 078), the one thing that makes the full
    report run trends.py; its keys are trends.py's to check, which refuses what it can't read"""
    try:
        return "trends" in tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None


def trends_configured_310(text: str) -> bool:
    """Python 3.10's reading: a [trends] header in any form, or a root key setting trends, so
    every form tomllib reads as the section runs trends.py, which refuses the ones it can't read"""
    if any(TRENDS_HEADER.match(line) for line in text.splitlines()):
        return True
    return any(TRENDS_ROOT_KEY.match(line) for line in toml_tables(text).get("", "").splitlines())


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


def drift_row(item: object, days: int, fix: str) -> Row | None:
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


def drift_rows(repo: str, repo_dir: Path, text: str) -> list[Row]:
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


def trends_rows(repo: str, repo_dir: Path, execute: Spawn = spawn) -> list[Row]:
    """The full report's DRIFT rows: one trends.py --json run in the checkout, where it reads
    [trends]; a run that fails stops the watch (exit 2), like any other read"""
    proc = execute([*TRENDS_COMMAND, repo, "--repo-dir", str(repo_dir), "--json"], repo_dir, None)
    if proc.returncode != 0:
        raise Refused(f"error: trends.py failed with exit {proc.returncode}: {proc.stderr.strip()}")
    return drift_rows(repo, repo_dir, proc.stdout)


def tier_rows(tier: int, args: argparse.Namespace, repo_dir: Path, known: Known | None, now: dt.datetime) -> list[Row]:
    """One tier's rows (spec 046); tiers 5 and 7 are the sweep's sections, read by its own reads
    (swept_rows, #2494)"""
    if tier in (5, 7):
        return [
            r
            for r in swept_rows(args, repo_dir, now)
            if r.state in TIERS[tier] or (tier == 7 and r.state in SWEPT_PLANS)
        ]
    policy = policy_file(repo_dir, args.config)
    text = None if policy is None else (repo_dir / policy).read_text(encoding="utf-8")
    if tier == 1:
        return production_rows(args, repo_dir, text, known, now)
    if tier == 2:
        return lane_rows(args, repo_dir, text, known, now)
    if tier == 3:
        return landing_rows(args, repo_dir, text, known, now)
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
SNAPSHOT_ROW_EXTRA = frozenset({"heads", "expedite", "impact"})  # as Row.json prints them, when it does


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
        "--item",
        type=item_arg,
        metavar="N",
        help="print only the full report's rows `shipmill status --item N` reads, skipping the reads that"
        " can't give one (#1469); N is an issue or pull request number, or a goal id, G-3 (spec 106)",
    )
    parser.add_argument(
        "--open-items",
        action="store_true",
        help="print only the full report's rows `shipmill status --summary` and `shipmill queue` read: --item's"
        " sections, for every open item at once, without the rows only an --item read prints (#1855) save"
        " OPPORTUNITY_STATE (#2098), and without the PLANS row's goal parts, as no goal's trigger is read (#1866)",
    )
    parser.add_argument(
        "--triage-out",
        type=Path,
        metavar="FILE",
        help="with --item or --open-items: write the triage_state.py --json lines this read ran to FILE,"
        " so `shipmill status` takes its issues from them instead of running triage_state.py again (#2789)",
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


def report_rows(args: argparse.Namespace, repo_dir: Path, now: dt.datetime, host: bool = True) -> list[Row]:
    """Every section's rows, the full report; without host, none of the host's rows. #2256:
    triage_state.py and intake_state.py, the report's longest reads (intake_state.py's runs
    spec 027's goal report), run beside the other sections: triage_state.py from the start,
    intake_state.py once the landing branch is fetched, as its goal report reads origin/HEAD.
    Each is read where a serial report reads it, so the rows, their order, and a failure's
    one error line are the same; a failure elsewhere stops the watch once both have ended"""
    with thread_output.Pool(max_workers=2) as pool:  # a worker's lines go to its read's capture (#2879)
        return report_read(args, repo_dir, now, host, pool)


def report_read(
    args: argparse.Namespace, repo_dir: Path, now: dt.datetime, host: bool, pool: ThreadPoolExecutor
) -> list[Row]:
    """report_rows' rows, triage_state.py and intake_state.py run on pool"""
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
        cmd = triage_command(args.repo, args.bot_login, args.trusted_only, home, args.role, parked=parked)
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

    rows: list[Row] = settings_rows(args.repo, view["deleteBranchOnMerge"])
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
    asked: dict[int, None] = {}  # the issues a pre-release fixed, whose requester may have answered a notice
    for i, tag in enumerate(tags[: args.releases]):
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
        if row.state in {"PUBLISHED", "NO_REGISTRY"} and i + 1 < len(tags) and pre_release(tag.name):
            asked.update((n, None) for n in fixed_issues(args.repo, repo_dir, tags[i + 1].name, tag.name))
    rows += answers_rows(
        args.repo, list(asked), now, lambda n: fetch_view(args.repo, n), lambda url: fetch_reactions(args.repo, url)
    )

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
            lambda n: pr_comments(args.repo, n),
            lambda name: declined_prs(args.repo, name),
            args.repo,
            args.bot_login,
        )  # its rows come with the intake's, which knows which issues triage_state.py trusts

    plans = Plans([], frozenset())
    feedback = Feedback([], frozenset())
    # #1680: the plans waiting on the maintainer's answer, and #1724's unlinked filed plans, report-only
    waiting: list[Row] = []
    goals: list[Row] = []  # spec 110: GOALS, report-only, and DIRECTION_DUE, from the same run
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
            code, triage = triage_run(args.repo, args.bot_login, args.trusted_only, home, args.role, parked=parked)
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
        rows += [*launchd_rows(args.repo, now), *gate_wait_rows(args.repo, repo_dir, now, args.config)]
    else:  # GATE_IDLE beside LOOP (spec 061), and in no --host section
        rows += [*agent_rows(args.repo, repo_dir, now), *gate_wait_rows(args.repo, repo_dir, now, args.config)]
        rows += shipmill_rows(args.repo, repo_dir, host_wide=False)
        rows += shadow_rows(Path.home(), skill_names())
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


def swept_release(sweep: Sweep) -> list[Row]:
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


def swept_upgrades(sweep: Sweep) -> list[Row]:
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
        lambda n: pr_comments(args.repo, n),
        lambda name: declined_prs(args.repo, name),
        args.repo,
        args.bot_login,
    ).rows
    if not args.trusted_only:
        return rows
    untrusted = upgrade_untrusted(args.repo, [int(r.subject[1:]) for r in rows], args.bot_login)
    return [r for r in rows if int(r.subject[1:]) not in untrusted]


def swept_upstream(sweep: Sweep) -> list[Row]:
    """UPSTREAM_DUE: upstream_state.py, only in a home repo with [product] repos (spec 038)"""
    return coordinator_rows(sweep.text, sweep.policy, sweep.args.repo, sweep.repo_dir, sweep.args.bot_login)


def swept_direction(sweep: Sweep) -> list[Row]:
    """DIRECTION_PENDING: the direction's state, only with [agents] (spec 034)"""
    args = sweep.args
    return direction_state(sweep.table, args.repo, sweep.repo_dir, sweep.branch, args.tool, args.bot_login).rows


# S-149-8: the rows of the goal plans waiting on the maintainer's accept that the sweep, tier 7's read,
# prints beside its own, rows no tier hands: PLAN_OPEN names them, PLAN_STATE their answer dates
SWEPT_PLANS = (PLAN_OPEN, PLAN_STATE)
PLAN_WAITING = re.compile(r"#(?P<number>[1-9]\d*) (?:PLAN_OPEN|PLAN_OVERDUE) ")


def plans_open(text: str, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> list[Row]:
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


def swept_intake(sweep: Sweep) -> list[Row]:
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


SWEEP_READERS: dict[str, Callable[[Sweep], list[Row]]] = {
    "release": swept_release,
    "upgrades": swept_upgrades,
    "upstream": swept_upstream,
    "direction": swept_direction,
    "intake": swept_intake,
}


def swept_rows(args: argparse.Namespace, repo_dir: Path, now: dt.datetime) -> list[Row]:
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
    rows: list[Row] = []
    for name in dict.fromkeys(SWEPT_READS[s] for s in SWEPT):  # each read once, in SWEPT's order
        rows += SWEEP_READERS[name](sweep)
    return [r for r in rows if r.state in SWEPT or r.state in SWEPT_PLANS]  # S-149-8: the plans, in no tier


# -- one item's rows (#1469) -----------------------------------------------------------------

# the rows `shipmill status --item` reads whole, whatever they name (its item_status.py): the
# hold, the items waiting on a decision, and the pull requests to land and parked
ITEM_WHOLE = frozenset({"HOLD", "NEEDS_DECISION", "PRS_OPEN", "PRS_PARKED"})
# a #N of this repo in a row's subject or detail, never one of owner/repo#N: shipmill's
# item_status.OWN_NUMBER (tests/test_watch_item.py keeps the two equal)
OWN_NUMBER = re.compile(r"(?<![\w/#])#(\d+)\b")


def names_item(row: Row, number: int) -> bool:
    return any(int(n) == number for n in OWN_NUMBER.findall(f"{row.subject} {row.detail}"))


GATE_WAITS = frozenset({"GATE_IDLE", "GATE_RETRY", "GATE_NO_GITHUB"})  # an item the gate holds, named in the row


def item_arg(text: str) -> int | str:
    """--item's value: an issue or pull request number, 1 or more, or a goal id (S-106-25)"""
    if GOAL_ID.fullmatch(text):
        return text
    if re.fullmatch(r"[1-9]\d*", text):
        return int(text)
    raise argparse.ArgumentTypeError(
        f"{text!r} is neither an issue or pull request number, 1 or more, nor a goal id, G-3"
    )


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


def item_row(row: Row, number: int | str, grouped: frozenset[int] = frozenset()) -> bool:
    """Whether `shipmill status --item <number>` reads the row: one of ITEM_WHOLE, or a row
    naming #number that is an agent's (its --json `agent`) or GATE_IDLE. For a goal id, the
    hold, the gate's pause, the goals' states, and the PLANS row naming the goal (S-106-25).
    #2101: for a request grouped into opportunities (item_grouped), the SPEC_DUE row and the
    OPPORTUNITY_STATE parts naming one of them, and the gate's PLANS hand in backoff, whose
    time an answered plan waits on"""
    if row.state == "GATE_PAUSED":  # spec 089: the whole gate waits, this item too
        return True
    if row.state == "GATE_RETRY" and row.subject.split(" ")[0] == "PLANS":
        return True
    if isinstance(number, int) and grouped:
        if row.state == "SPEC_DUE" and any(int(n) in grouped for n in OWN_NUMBER.findall(row.detail)):
            return True
        if row.state == OPPORTUNITY_STATE and any(
            part.startswith(f"#{n} ") for part in row.detail.split("; ") for n in grouped
        ):
            return True
    if row.state in (GOAL_STATE, PLAN_STATE, PROJECT_STATE):  # S-106-25: read whole
        return True
    if isinstance(number, str):
        named = row.state == "PLANS" and number in GOAL_ID.findall(row.detail)
        return row.state == "HOLD" or named
    if row.state in ITEM_WHOLE:
        return True
    if row.state == PLAN_HELD:  # S-098-13: names a held plan, read for its condition
        return any(part.startswith(f"#{number} ") for part in row.detail.split("; "))
    if row.state == PLAN_FILED:  # #1724: names an accepted plan, read for the items it waits on
        return any(part.startswith(f"#{number}(") for part in row.detail.split("; "))
    if row.state == OPPORTUNITY_STATE:  # #2009: names an accepted opportunity, read for its goal
        return any(part.startswith(f"#{number} ") for part in row.detail.split("; "))
    return names_item(row, number) and (row.state in GATE_WAITS or bool(row.json()["agent"]))


# #1831: the labels of the items intake_state.py's --plans and --goals rows can name: a plan
# (its PLANS, PLAN_STATE, PLAN_HELD, and PLAN_FILED parts), a goal proposal (GOAL_STATE), and
# an opportunity (accepted into a goal's plan, ACCEPTED_INTO rather than SPEC_DUE)
PLAN_ROW_LABELS = frozenset({"goal-plan", "goal-proposal", OPPORTUNITY_LABEL})


def item_labels(repo: str, number: int, read: Callable[[list[str]], str] = run) -> frozenset[str]:
    """The labels of the issue or pull request numbered number, one REST read"""
    found = json.loads(read(["gh", "api", f"repos/{repo}/issues/{number}", "--jq", "[.labels[].name]"]))
    if not isinstance(found, list) or not all(isinstance(n, str) for n in found):
        raise Refused(f"error: gh api printed {str(found)[:200]} for {repo}#{number}'s labels")
    return frozenset(found)


def item_plans(repo: str, item: int | str, read: Callable[[list[str]], str] = run) -> bool:
    """#1831: whether an --item read runs intake_state.py with --plans and --goals, the reads of
    the plans and the goals (and the retro for a goal id alone, intake_goals): for a goal id, or
    an item labelled one of PLAN_ROW_LABELS; any other item reads the project heads alone, as no
    other row of theirs can name it"""
    return isinstance(item, str) or bool(item_labels(repo, item, read) & PLAN_ROW_LABELS)


def item_grouped(triage: str, number: int | str) -> frozenset[int]:
    """#2101: the opportunities triage_state.py's --json line of the item names it grouped into
    ("grouped", #1643), from the one triage run; none for a goal id or an item not grouped"""
    if not isinstance(number, int):
        return frozenset()
    for line in triage.splitlines():
        row = json.loads(line)
        if isinstance(row, dict) and row.get("number") == number:
            grouped = row.get("grouped") or []
            if not isinstance(grouped, list) or not all(type(n) is int and n > 0 for n in grouped):
                raise Refused(f"error: triage_state.py printed a malformed grouped: {line[:200]!r}")
            return frozenset(grouped)
    return frozenset()


def intake_again(item: int | str, projects_only: bool, triage: str) -> bool:
    """#2101: whether an --item read whose intake read the heads alone (item_plans) reads the
    plans after all: for a request grouped into opportunities, whose SPEC_DUE row and
    OPPORTUNITY_STATE parts `shipmill status --item` reads its opportunities' states from"""
    return projects_only and bool(item_grouped(triage, item))


@dataclass(frozen=True)
class ItemRows:
    """--item's and --open-items' rows, and the opportunities the item is grouped into (#2101)"""

    rows: list[Row]
    grouped: frozenset[int] = frozenset()


def item_rows(args: argparse.Namespace, repo_dir: Path, now: dt.datetime) -> ItemRows:
    """--item's rows (#1469): the full report's rows less the sections no row item_row keeps
    can come from, each kept one read as report_rows reads it, the independent ones at once,
    and listed in report_rows' order; main keeps the rows item_row reads. Left out, as no row
    of theirs is an agent's: the repo settings, the milestones, the tags and their requesters,
    the triage mode, the App, the classes of service, the postmortems, the deployments and
    promotions, the chains, the drift, the active runs, and the host's rows but GATE_IDLE. Left
    out, as their agent's rows never name a #N: BOT_FAILED and OPERATE_FAILED (a run's URL),
    WORK_BRANCH_STALE and NOT_PUBLISHED (a branch or a tag), and the upstream reports
    (owner/repo#N). BOT_STALLED, whose
    reason is the planner's, is read only with a release due. The triage read and the intake
    read start before the default branch's read and fetch, which neither needs (#1831), save a
    goal id's intake read, whose goals' report reads origin/HEAD (#1975). With --open-items
    (#1855) the same sections are read for every open item at once, as `shipmill status
    --summary` and `shipmill queue` explain each: the intake reads the plans as the full
    report does, and of the rows only an --item read prints (the held plans, the goals',
    plans', project heads', and accepted opportunities' states) all but the goals' are added
    (#2098, #2224, from the same intake read), so every other row is the full report's, save
    the PLANS row's parts naming a goal id. Neither --open-items nor an --item read of a
    number reads a goal's trigger or spec 027's report (#1866, intake_goals): the PLANS row
    has no PLAN_DUE or GOAL_OVERDUE part naming a goal, and an --item read of a number's
    GOAL_STATE row names the goal proposals alone; only an --item read of a goal id reads
    the goals whole"""
    policy = policy_file(repo_dir, args.config)
    text = None if policy is None else (repo_dir / policy).read_text(encoding="utf-8")
    read = None if policy is None or text is None else config(text, policy, args.incident_label)
    table = None if policy is None or text is None else agents_table(text, policy)
    planned = (repo_dir / DIRECTION).is_file()

    def stalled() -> list[Row]:
        bot = bot_workflow(repo_dir, args.config)
        if policy is None or bot is None or not bot[1]:
            return []
        due, _ = bot_plan(args.repo, repo_dir, policy, branch, args.tool, bot[0])
        if due is None:
            return []
        return bot_rows(fetch_runs(args.repo, bot[0]), due, now, dt.timedelta(minutes=args.grace), bot[0], args.repo)

    def base_red() -> list[Row]:
        revert = "observe" if read is None else read.revert
        return base_red_rows(args.repo, repo_dir, default, args.bot_login, revert)

    def intake_lines(projects_only: bool) -> str | PypiWait:
        wip = plan_wip(table, POLICY) if planned else None
        try:
            return intake_run(
                args.repo,
                repo_dir,
                planned,
                args.tool,
                args.bot_login,
                wip,
                roles=args.role if planned else (),
                projects_only=projects_only,
                goals=intake_goals(args.item),  # #1866: the goals' report for a goal id's read alone
                config=args.config,
            )
        except PypiWait as wait:
            return wait

    def triage() -> tuple[int, str]:
        home = None if policy is None or text is None else triage_home(text, policy, args.repo)
        # #2789: for --triage-out, read as `shipmill status` reads the issues, with [agents] wip
        # (S-130-9), whose room line the rows below never read
        wip = None if args.triage_out is None or table is None else plan_wip(table, POLICY)
        # #1995: --open-items reads every open issue, so it reads those past the first page at once
        code, lines = triage_run(
            args.repo,
            args.bot_login,
            args.trusted_only,
            home,
            args.role,
            parked=parked_days(table),
            by_number=args.open_items,
            wip=wip,
        )
        if args.triage_out is not None:  # #2789: the caller's issues, from this one run
            args.triage_out.write_text(lines, encoding="utf-8")
        return code, in_flight(lines, wip)[0]

    with thread_output.Pool(max_workers=8) as pool:  # a worker's error: line goes to its read's capture (#2879)
        # with --trusted-only, PyPI's wait for the plans' shipmill leaves the issues and the pull
        # requests unread (D-16), so neither starts before the intake's lines say it's read
        triage_read = None if args.trusted_only else pool.submit(triage)
        # #1831: with --trusted-only the plans' read is what keeps an outsider's plan in UNTRUSTED (D-16)
        # --open-items: every open item's rows, the full report's (#1866: no goal's), OPPORTUNITY_STATE
        # (#2098), and PLAN_HELD, PLAN_STATE, and PROJECT_STATE (#2224)
        every = args.item is None
        projects_only = planned and not args.trusted_only and not every and not item_plans(args.repo, args.item)
        early = None if intake_after_fetch(args.item) else pool.submit(intake_lines, projects_only)
        view = json.loads(run(["gh", "repo", "view", args.repo, "--json", "defaultBranchRef,deleteBranchOnMerge"]))
        default = view["defaultBranchRef"]["name"]
        branch = landing_branch(text, POLICY, default)
        # #1995: base_red.py, the longest read left (its gh reads run one after another), reads
        # the default branch through gh alone, never the fetched refs, so it starts beside the
        # fetch; a failed fetch still stops the watch first, as base_read is read after it
        base_read = pool.submit(base_red)
        fetch_landing(repo_dir, branch, args.fetched)
        intake_read = early if early is not None else pool.submit(intake_lines, False)
        bot_read = pool.submit(stalled)
        idle_read = pool.submit(gate_wait_rows, args.repo, repo_dir, now)

        def pulls() -> IntakeReads:
            return intake_reads(
                args.repo,
                args.bot_login,
                args.trusted_only,
                now,
                queue_of=lambda prs: land_queue(args.repo, repo_dir, text, default, prs, now, args.tool),
            )

        pulls_read = None if args.trusted_only else pool.submit(pulls)
        upgrades = None
        land = None
        rows: list[Row] = []
        if policy is not None and read is not None:
            direction_read = pool.submit(direction_state, table, args.repo, repo_dir, branch, args.tool, args.bot_login)
            holds_read = pool.submit(fetch_issues, args.repo, "--label", HOLD_LABEL)
            upgrade_read = pool.submit(fetch_issues, args.repo, "--label", UPGRADE_LABEL)
            incidents_read = (
                pool.submit(fetch_issues, args.repo, "--label", read.incident_label) if read.environments else None
            )
            holds = hold_rows(holds_read.result(), now, args.repo)
            land = None if table is None else held_land(read.land, bool(holds))
            rows += [*bot_read.result(), *base_read.result(), *direction_read.result().rows, *holds]
            if incidents_read is not None:
                rows += incident_rows(incidents_read.result(), read.incident_label, now, args.repo)
            upgrades = upgrade_rows(
                upgrade_read.result(),
                read.upgrade,
                bool(holds),
                lambda n: pr_comments(args.repo, n),
                lambda name: declined_prs(args.repo, name),
                args.repo,
                args.bot_login,
            )
        else:
            rows += [*bot_read.result(), *base_read.result()]
        lines = intake_read.result()
        if triage_read is not None and intake_again(args.item, projects_only, triage_read.result()[1]):
            lines = intake_lines(False)  # #2101: a grouped request reads its opportunities' states
        plans = Plans([], frozenset())
        feedback = Feedback([], frozenset())
        if not isinstance(lines, PypiWait):
            plans = plans_rows(lines, args.repo, args.bot_login, args.trusted_only) if planned else plans
            feedback = feedback_rows(lines, args.repo, now, args.bot_login, args.trusted_only)
        rows += plans.rows + feedback.rows
        if planned and not isinstance(lines, PypiWait):  # S-098-13: a held plan's condition
            rows += [] if every else plans_held(lines, args.repo, args.bot_login, args.trusted_only)
            rows += plans_filed(lines, args.repo, args.bot_login, args.trusted_only)  # #1724
            # S-106-25; #2098, #2224: --open-items' held plans and states, but no goal's
            states = open_item_states if every else item_states
            rows += states(lines, args.repo, args.bot_login, args.trusted_only)
        grouped: frozenset[int] = frozenset()
        if not (isinstance(lines, PypiWait) and args.trusted_only):
            code, triaged = triage_read.result() if triage_read is not None else triage()
            grouped = frozenset() if every else item_grouped(triaged, args.item)
            directions = triage_directions(triaged) if table is not None else frozenset()
            rows += intake_rows(
                args.repo,
                code,
                triaged,
                args.bot_login,
                args.trusted_only,
                land,
                upgrades,
                plans.untrusted | (feedback.untrusted - (upgrades.owned if upgrades is not None else frozenset())),
                now,
                directions,
                reads=pulls_read.result() if pulls_read is not None else pulls(),
            )
            rows += spec_rows(args.repo, repo_dir, branch, triaged)
        rows += idle_read.result()
    return ItemRows(merged_waits(rows), grouped)


def main(argv: Sequence[str] | None = None) -> int:
    """watch_state.py's command line: argv the words after the program, None for sys.argv's. A
    Refused writes its message to stderr before the watch exits 2, as the script's run did"""
    try:
        return watch_report(argv)
    except Refused as refused:
        sys.stderr.write(f"{refused}\n")
        raise


def watch_report(argv: Sequence[str] | None) -> int:
    """main's run, a Refused raised to it"""
    args = parsed(argv)
    repo_dir = Path(args.repo_dir).resolve()
    # #2023: the one time every mode reads, --now's when given
    now = dt.datetime.now(dt.UTC) if args.now is None else args.now
    if args.host is not None:
        found = host_rows(args.host, args.repo, repo_dir, now, host_wide=args.host_wide)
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
    if args.sweep:
        rows = swept_rows(args, repo_dir, now)
    elif args.tier is not None:
        known = None if args.known is None else read_known(args.known)
        rows = tier_rows(args.tier, args, repo_dir, known, now)
    elif args.item is not None:
        read = item_rows(args, repo_dir, now)
        rows = [r for r in read.rows if item_row(r, args.item, read.grouped)]
    elif args.open_items:  # #1855: the full report's rows, but no goal's part (#1866), and OPPORTUNITY_STATE (#2098)
        rows = item_rows(args, repo_dir, now).rows
    else:
        rows = report_rows(args, repo_dir, now)
    for row in ordered(rows):
        print(json.dumps(row.json(), sort_keys=True) if args.json else row.text())
    return 1 if any(r.action for r in rows) else 0


def checked_config(args: argparse.Namespace, repo_dir: Path) -> None:
    """The config a read reads, checked before any other read: the gate's copy (--config) refused
    when missing or malformed, and the requires line before the config's other keys"""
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

    rows: list[Row]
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
            rows = swept_rows(args, repo_dir, now) if args.sweep else tier_rows(args.tier, args, repo_dir, given, now)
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
    if args.item is not None and (args.tier is not None or args.sweep or args.host is not None):
        parser.error("--item reads the full report's rows: it goes without --tier, --sweep, and --host")
    if args.open_items and (args.item is not None or args.tier is not None or args.sweep or args.host is not None):
        parser.error("--open-items reads the full report's rows: it goes without --item, --tier, --sweep, and --host")
    if args.triage_out is not None and args.item is None and not args.open_items:
        parser.error("--triage-out goes with --item or --open-items")
    if args.snapshot is not None and (
        args.item is not None or args.open_items or args.tier is not None or args.sweep or args.host is not None
    ):
        parser.error(
            "--snapshot reads the gate's rows: it goes without --item, --open-items, --tier, --sweep, and --host"
        )
    if "/" not in args.repo:
        parser.error("repo must be owner/name")
    if not 1 <= args.releases <= 20:
        parser.error("--releases must be 1..20")
    return args
