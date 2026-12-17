"""Classify a repo's issues by what triage still owes them.

Usage: triage_state.py <owner/repo> [--marker "Triage:"] [--postponed-label postponed]
                       [--stable-tag-regex REGEX] [--hold-label release-blocker]
                       [--incident-label incident] [--closed N] [--json] [--wip N]
                       [--bot-login LOGIN] [--trusted-only] [--home OWNER/NAME]
                       [--role NAME=FILLER[,FILLER...] ...] [--label LABEL ...]
                       [--patch FILE]
       triage_state.py --states [--json]

--states prints the state table, STATES (spec 127): one line per state, or with --json one
object per state with every column, with no repo and no GitHub read. Each --json issue line
carries its state's tier, place, holder and step from that table, save that a WITH_PERSON
line assigned to one of the --role maintainer= fillers (its assignees or teams) is held by
maintainer, not people (S-094-4, computed here alone, #2485).

An open issue carrying a decision note (spec 144: a comment whose first line is
<!-- shipmill:decision-note -->, by an OWNER, MEMBER, or COLLABORATOR or the --bot-login, in
`shipmill decision note`'s form) gets `decided` on its --json line, the newest note's by,
choice, until (null without one), and at; the text output appends "decided: <choice>" and
"until <condition>" to its note. The state is as it reads without it: whether the condition
holds is the session's reading, and it doesn't propose the choice's declined or deferred work
again before then.

A triage comment is one the `verdict` pair opens (spec 160, `shipmill.verdicts`): its word,
serves, hits, grouped, revisit and kept keys are what this read takes from it, never the
`Triage:` prose under the pair; a comment without the agent marker holds no pair, so a verdict a
person types counts for nothing. --marker is read by nothing since spec 160 part 3c.

For each open issue:
  MARKER_MALFORMED a marker line of shipmill's own breaks the grammar (spec 160, S-160-14):
                   the note names the text, the line's number and why
  UNREAD           a trusted person's body or comment (an OWNER, MEMBER, or COLLABORATOR,
                   or the --bot-login without the agent marker where it names no App) has
                   no reading bound to it (S-160-13), the note naming each: read in place
                   of every state the agent or nobody holds; a person's hold (NEEDS_DECISION,
                   UNTRUSTED, UPSTREAM, UPSTREAM_UNOWNED, WITH_PERSON) and a build issue's
                   veto window rank above it. Where the --bot-login names the App, a person
                   who pastes the agent line is a person (D-62)
  NEW              no comment is a triage comment; or it has the postponed
                   label and no triage comment by an OWNER, MEMBER, or COLLABORATOR or
                   the --bot-login (D-16), its note "postponed label without a triage
                   comment" (#1766)
  NEEDS_PR         triaged "implement", no linked PR
  IN_PROGRESS      a linked PR is open
  AGENT_DRAFT      with --bot-login, every linked open PR is a draft the --bot-login
                   authored (D-67, #914), none labelled needs-decision: no session owns
                   it any more, so one marks it ready (github-pr-triage). The note names
                   each as #N:draft
  AGENT_DRAFT_HELD as AGENT_DRAFT, with one labelled needs-decision, #N:draft(needs-decision):
                   its question may still wait (github-ship-watch's AGENT_DRAFT row reads
                   its comments). A person's draft, or a ready PR beside the drafts, reads
                   IN_PROGRESS
  DONE_NOT_CLOSED  a PR that closes it merged, none open, issue still open. A merged
                   "Part of #N" PR alone doesn't count: the rest of the issue is
                   still owed, so the issue reads as its other state. Nor does a
                   merged #N the --bot-login's comment whose first line is
                   <!-- shipmill:reverted #N by #R --> names (spec 079), while its
                   revert #R stands: open, the issue reads BLOCKED, "revert #R of
                   #N open", read right after IN_PROGRESS; merged, it reads its
                   other state (NEEDS_PR for a triaged implement), #N noted
                   #N:reverted. Once #R closed unmerged, #N counts again. The same
                   marker by anyone else, or without --bot-login, counts for nothing.
                   Nor does a merged closer while a hold BLOCKED reads (a reading's
                   depends=, a hold, blockedBy, a sub-issue) is still open (#1492):
                   the issue reads as its holds say (BLOCKED, "children K/N closed"
                   for a parent). Once every hold closed, an issue with a "## Check"
                   reads VERIFY_DUE, CHECK_FAILED, or WITH_PERSON as below (spec 042)
  BLOCKED          labelled blocked, or held on an upstream issue that is still
                   open, or on a pull request (such as a spec PR) that is still
                   open, by a `waits-on` pair without turn= that opens a comment
                   of shipmill's own (`shipmill wait`), or by the `holds=` of the
                   reading bound to a trusted person's comment (spec 160,
                   S-160-23). No prose holds: a person's "waits on #12" holds
                   once a reading says so, and a status comment holds nothing.
                   Or,
                   once triaged, the reading bound to a trusted person's body says
                   `depends=` naming an issue still open (spec 160, S-160-23): a
                   "Depends on" line counts for nothing, and shipmill's own body
                   names its dependencies as blocked-by relations alone.
                   Or, once triaged, GitHub
                   records an open issue it is blocked by (blockedBy) or an open
                   sub-issue, in any repo: these and the text holds are one set,
                   so an issue named both ways is listed once. The note marks one
                   only GitHub records with (native) and a sub-issue with (child),
                   such as o/r#12:open(child), and a parent's note starts with
                   "children K/N closed". An untriaged issue reads NEW whatever its
                   body depends on and whatever GitHub records holds it. With --home,
                   holds on other repos of the product are read with the read token,
                   and a hold on an item of the home it still can't read adds the
                   coordinator's note (below). Or, triaged or not, it is a build issue
                   (its body's first line "Builds part of spec S-NNN,
                   `docs/specs/NNN-<slug>.md`", as specs.py split writes it) of a spec
                   approved at notify (spec 067): a merged pull request labelled decided
                   that changed that file carries a decided comment, its decided marker
                   <!-- shipmill:decided zone=accepted-spec until=<time> --> (spec 160),
                   by the --bot-login or an OWNER, MEMBER, or COLLABORATOR, and its veto window
                   is open: veto_hours (that comment's until= less its post time) from
                   the merge, never ending before until=. Its note starts "veto window of
                   #<PR> until <time>" (UTC), then the holds. An unanswered veto of that
                   pull request (as VETOED reads one) holds it whenever it came, its note
                   starting "#<PR> vetoed by @<login>": its take-up closes the build
                   issues. A trusted person's comment after its decided marker that no
                   reading covers yet (spec 160 section 1) may be a veto, so the window
                   doesn't pass while it waits, its note "veto window of #<PR> holds
                   @<login>'s unread comment, until it is read".
                   Once the window has passed it reads as it would without it.
                   The merged pull requests labelled decided and updated in the last 14
                   days are read in one more query, only when an open issue is a build
                   issue; one whose until= isn't a UTC time within 168 hours after its
                   comment exits 2
  UNFILLED         no source since spec 160 (a reading's depends= names no
                   placeholder): kept for the state table until spec 160 part 3
                   retires it
  MALFORMED_DEPENDS no source since spec 160 (a reading's refs are typed by the
                   grammar, a bad one MARKER_MALFORMED); before it, a Depends on line
                   naming a reference outside the strict shape: it holds on every
                   reference it names, and its note is "line <n>: <the line>" for
                   each, then the holds. Read right after UNFILLED, before CYCLE,
                   SPEC_REFUSED, BLOCKED, UNBLOCKED, and HANDOFF_DUE: rewrite the line
  HOLD_UNLINKED    once triaged (or a person's item), a comment with the agent marker, or
                   by the --bot-login (its newest such comment, neither a status comment nor
                   a question; in a component, of the repo itself), names a hold on an issue
                   still open (GitHub gave it
                   as an issue: never a pull request, S-017-9) that no reading's depends= and
                   no native relation records (spec 041, #1645): it still
                   holds on it, and its note is "unlinked <owner/repo#M>" for each, then
                   the holds. Read right after MALFORMED_DEPENDS, before CYCLE: run
                   `shipmill link #N --blocked-by <owner/repo#M>`. Never on a goal's plan
                   (labelled goal-plan, its newest trusted triage verdict **plan**, #2100):
                   its holds are its items, already its sub-issues, and a sentence of its
                   comments about one of them is that item's hold
  CYCLE           once triaged (or a person's item), it is on a cycle of the repo's open
                   issues (spec 041): each holds the next through its reading's depends=,
                   blockedBy, or sub-issues, as read here, so
                   none can start. Only issues whose holds are read count, and with
                   --trusted-only none read UNTRUSTED. Its note is "cycle <loop>", the
                   shortest loop through it from its least issue, such as "cycle o/r#3 ->
                   o/r#5 -> o/r#3", then the holds. Read right after MALFORMED_DEPENDS,
                   before SPEC_REFUSED, BLOCKED, UNBLOCKED, and HANDOFF_DUE: ask which link
                   is wrong. When another issue on its loop reads MALFORMED_DEPENDS or is
                   labelled needs-decision, it reads BLOCKED instead, its note "cycle <loop>
                   waits on owner/repo#N" naming that issue (the first on the loop), then
                   the holds: that question or line fix breaks the loop
  SPEC_REFUSED    a pull request it waits on (such as its spec PR) closed without
                   merging, and no triage comment came after the hold: decide again
                   (revise the spec in a new PR, postpone, or won't fix). A newer
                   triage comment is that decision, and the refused PR stops counting;
                   for its spec PR (its body's `item spec_for=` pair, which holds a
                   triaged issue whatever a comment says, spec 126), one posted after
                   the PR's close
  UNBLOCKED       every upstream issue it waits on has closed, and every pull
                   request merged: resume it. One closed as not planned shows as
                   owner/repo#N:not_planned in the note: its work never landed, so
                   decide whether the issue still makes sense before resuming. A hold
                   that closed before the newest triage comment holds nothing: that
                   comment decided it again (#1493), and the issue reads by its other
                   rules (BLOCKED "labelled blocked", POSTPONED, or its verdict). A
                   sub-issue, a hold whose close time is unknown, one the newest
                   triage comment names, and a person's item's holds count
                   whenever they closed. A goal's plan never reads UNBLOCKED (below)
  POSTPONED        has the postponed label and a triage comment by an OWNER, MEMBER, or
                   COLLABORATOR or the --bot-login (D-16), or is a person's item (#1766);
                   with none it reads NEW. When its newest triage comment's verdict
                   names revisit paths (spec 061), its note is "waits on <paths>"
  REVISIT          postponed before the newest stable tag: decide again. Stable means
                   the tag matches --stable-tag-regex (default: vX.Y.Z, no pre-release).
                   With revisit paths, only when a file one of them matches
                   changed between the newest stable tag before the comment and the
                   newest stable tag ("postponed before <tag>; <file> changed"), read from
                   one `gh api repos/<repo>/compare/<base>...<newest>` per base tag, paged
                   with per_page=100. A path's ** matches across "/", * and ? within one
                   segment, anything else itself. No stable tag before the comment, or a
                   compare that lists 300 files (GitHub's cap), reads REVISIT as without
                   them. When the
                   current directory has docs/product.md, the paths `docs/product.md`
                   and `docs/product/**` are read by time instead (spec 111): REVISIT,
                   "direction changed in <sha7> after the postpone", when the default
                   branch's newest commit changing docs/product.md or a file under
                   docs/product/ is newer than the newest trusted triage comment naming
                   one of them, read with one GraphQL query per run, only when such a
                   path is read; the other paths read by the tags as above.
                   With docs/product.md, also where it would read NEEDS_PR, UNBLOCKED,
                   TRIAGED, or POSTPONED (spec 111), when its newest triage comment by an
                   OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16) names an id
                   the direction no longer lists: a goal it leads with (its marker's
                   lead, else its serves) is a goal `shipmill product show --json --local`
                   lists no more, "serves G-n, which the direction no longer lists", or
                   lists with state "dropped", "serves G-n, which the direction records as
                   dropped" (a met goal changes nothing); or it is a won't fix whose
                   hits is a non-goal it lists no more, "hits N-n, which the
                   direction no longer lists". Product intake's own verdict, plan or
                   opportunity, isn't read so.
                   The direction is read with `uvx shipmill==<the plugin's version>`, once
                   per run, only when such a verdict names an id; no uvx, a broken
                   plugin.json, or a failed read exits 2
  TRIAGED          triaged, nothing pending (clarify, waiting on the reporter, ...). A
                   goal's plan (labelled goal-plan, spec 028) whose newest triage comment
                   is product intake's own plan verdict (word plan), reads TRIAGED whatever the
                   rest of that comment says: the maintainer's answer moves it, not triage.
                   Once its holds (its filed items) have all closed, such a plan, its
                   newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the
                   --bot-login being that one, reads TRIAGED with the note "work closed;
                   product intake reports the outcome" (spec 097), never UNBLOCKED or
                   VERIFY_DUE: product intake closes it with its outcome, never triage
                   with the parent's close comment. While a hold is open it reads BLOCKED.
                   A proposed goal (labelled goal-proposal, spec 106) opened by an OWNER,
                   MEMBER, or COLLABORATOR or the --bot-login reads TRIAGED from the start,
                   no triage comment needed, with the note "goal proposal: waits on the
                   maintainer", and "goal proposal: waits on the maintainer; opened by
                   the App" for the --bot-login's own (#2073); an outsider's issue with
                   the label reads as any other.
                   With --json its line carries "verdict", the word of its newest
                   triage comment when it is one the skills write (opportunity, feature,
                   clarify, needs a decision, plan, postponed, won't fix, duplicate,
                   upstream; spec 088), and no "verdict" otherwise. An opportunity or a
                   plan that is itself one the maintainer accepts or declines (labelled
                   opportunity, goal-plan, or goal-proposal) carries "proposal": true, as
                   the pool review's record (shipmill-pool-review, spec 145) does; any other
                   opportunity, a request handed to intake, carries "grouped", the
                   open opportunity issues (labelled opportunity) whose body's Evidence
                   section names it as #N, owner/name#N of the repo, or its URL,
                   ascending, once one does (#1643). Such an opportunity issue whose
                   newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the
                   --bot-login is an opportunity verdict kept open until a condition
                   (its marker's kept), its body not edited since (lastEditedAt), ends its note
                   with "kept open until: <condition>" (#2266)
  PARKED_DUE      with --parked-days N not 0 (the config's [agents] parked_days, spec
                   092), an issue that would read TRIAGED whose updatedAt is N days or
                   more ago: nothing happened on it since. Its note is "triaged
                   <YYYY-MM-DD>, nothing since (<n> d): plan, postpone, or close", the
                   date that of its newest triage comment. An action: a session decides
                   it again by references/triage-rubric.md, and its triage comment moves
                   updatedAt. A goal's plan, an opportunity, or a proposed goal (labelled
                   goal-plan, opportunity, or goal-proposal), or a request handed to product intake (its newest
                   trusted triage verdict opportunity), waits on the maintainer's answer
                   and keeps reading TRIAGED. Without the flag, or with 0, every such
                   issue reads TRIAGED. With --json, a TRIAGED line that would read so
                   once N days pass carries "parked", the UTC date <YYYY-MM-DD> it goes
                   back to triage should nothing happen on it, for shipmill status
                   --item (S-092-15)
  OPPORTUNITY_CLOSED a request handed to product intake whose newest triage comment by an
                   OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16) has the verdict
                   opportunity and names the opportunity of this repo it was grouped into,
                   "grouped into #N" (product intake's comment) or a hold on #N, where it
                   would read TRIAGED or UNBLOCKED, once #N closed (#2054). Its note is
                   "opportunity #N closed planned" when #N closed as completed carrying the
                   planned label, else "opportunity #N closed declined". An action: triage closes the request,
                   as completed citing what shipped or as not planned quoting the decline.
                   An opportunity read open here isn't read again; the others' states and
                   labels come in the holds' one query. A postponed label, a question, an
                   open pull request, or a hold still open reads as before
  NEEDS_DECISION  labelled needs-decision and its question has no reply: a headless
                   session asked the user and left it (references/needs-decision.md).
                   The question is the newest comment carrying the agent marker and
                   the marker <!-- shipmill:needs-decision to=<login> ... --> (spec 160),
                   which `shipmill decision ask` writes, by an OWNER, MEMBER, or COLLABORATOR,
                   or with --bot-login the newest such comment by that login, unless an
                   OWNER, MEMBER, or COLLABORATOR wrote a newer one (then there is no
                   question); a reply is a newer comment without the marker by an OWNER,
                   MEMBER, or COLLABORATOR (other than the --bot-login) that carries no
                   agent marker, <!-- shipmill:agent --> on any line (spec 050), whose
                   reading (spec 160 section 3) records a direct answer, `question=`
                   with its `option=`, or `own=yes`: a typed reply no reading covers
                   answers nothing; a deleted account's comment is never one. A marker comment by anyone
                   else never counts. A labelled issue with no question waits too, until
                   the label comes off
  DECIDED          labelled needs-decision and its question has a reply: act on the
                   reply and remove the label (references/needs-decision.md), after
                   which the issue reads its usual state. Read right after
                   NEEDS_DECISION, before any other state, so an answer that links an
                   open issue doesn't read BLOCKED (#309). An issue with the label
                   off reads DECIDED too, its note ending "relayed", where it would
                   read NEW, NEEDS_PR, or TRIAGED, when a relay by the --bot-login
                   came after its question and no triage comment after the relay: a
                   comment that opens with a relay marker (spec 160 section 2), an
                   answer given in a session. A relay its marker says isn't counted
                   (refused=format|zone, D-93) reads RELAY_REFUSED instead
  RELAY_REFUSED    the label is off and a relay by the --bot-login came after its
                   question, no triage comment after it, but its marker says it isn't
                   counted (D-93, #1302): ask again by the
                   needs-decision protocol, `shipmill decision ask --relay-refused`, which
                   writes the relay-refused marker under the needs-decision one. Its note
                   is "relay not counted: <reason>", such as "format", as pr_gate.py words it. Once the new question is
                   posted the relay is older than it, so the item reads NEEDS_DECISION as
                   any asked item does
  VETOED           labelled decided (spec 030, a decision taken at notify) and a veto
                   came after its first decided marker, the comment carrying the agent
                   marker and <!-- shipmill:decided ... --> by the --bot-login or an OWNER, MEMBER,
                   or COLLABORATOR, with no newer comment opening with the veto-handled
                   pair, carrying the agent marker, by such an author answering it: take the veto up
                   (references/needs-decision.md). A veto is a comment by an OWNER,
                   MEMBER, or COLLABORATOR other than the --bot-login whose reading
                   (spec 160 section 3) records veto=yes; an outsider's, a deleted
                   account's, one carrying the agent marker, or a typed "veto" no reading
                   covers never counts.
                   A relay counts as the veto of the maintainer it names (D-103, #1482):
                   a comment by the --bot-login that opens with a relay marker whose by=
                   names a user the --role maintainer flag gives, with own=yes veto=yes
                   and no refused=; its note names that login. Without --role, no relay counts.
                   Read right after DECIDED, before any other state; an
                   item labelled decided without such a veto reads its usual state
  UNTRUSTED       with --trusted-only, an issue whose author is neither an OWNER,
                   MEMBER, or COLLABORATOR nor the --bot-login, whatever it would read
                   otherwise: an unattended session leaves it to an interactive one (D-16).
                   One exception (D-30): a config upgrade's issue the release workflow
                   opened, authored by the Bot github-actions[bot], labelled
                   shipmill-upgrade, and opened by its upgrade pair (spec 160), reads as
                   usual; any other github-actions[bot] issue, or one with only the label
                   or only the pair, is UNTRUSTED
  UPSTREAM         labelled upstream: a report of a fault another repo owns, or a stand-in
                   for another repo's work, which waits outside (spec 038). Read right
                   after UNTRUSTED, before NEEDS_DECISION, DECIDED, VETOED, and every other state,
                   triaged or not, whatever its holds. Its note is "routed by OWNER/NAME"
                   with --home OWNER/NAME (the config's [product] home), else "no
                   coordinator: waits for the maintainer", and adds "asks the maintainer"
                   when it is labelled needs-decision and its question has no reply.
                   Never an action: it starts no session
  UPSTREAM_UNOWNED an UPSTREAM report without --home that waits on nobody (#1487): no
                   assignee and no link to an issue in another repo (a reading's depends=, a
                   blocked-by relation, or a sub-issue naming one; a link in its own repo
                   routes it nowhere). Its note is "no coordinator: waits for the
                   maintainer to report it where it belongs", with "asks the maintainer"
                   as UPSTREAM's. Never an action; fleet.py queue lists it as the
                   maintainer's until it is linked or assigned. With --home the
                   coordinator's ROUTE_DUE takes it up, so it reads UPSTREAM
  OFF_MILESTONE    a build issue whose feature issue (its sub-issue parent, in this
                   repo) is in a milestone it isn't in (spec 022): set its milestone
                   to the parent's. Read after UNTRUSTED, UPSTREAM, NEEDS_DECISION, DECIDED, and
                   VETOED, before any other state; one already in that milestone, or whose
                   parent has none, reads its usual state

An open issue labelled human or role:<name> (label names compared case-insensitively) is a
person's item (spec 017, spec 036): its assignees do it, no PR state (IN_PROGRESS,
DONE_NOT_CLOSED) applies, and it counts as triaged from the start, so its reading's depends=
and GitHub's holds apply with no triage comment. Its roles are its role:<name> labels, and
human counts as role:maintainer. --role NAME=FILLER[,FILLER...], one flag per role and
maintainer among them, gives each role's fillers already resolved: GitHub logins and teams
as @<org>/<team-slug> (a malformed name or filler, an empty list, a name given twice, or no
maintainer exits 2). A role no flag gives resolves to maintainer's fillers, and several
roles to the union of theirs. After UNTRUSTED, UPSTREAM, NEEDS_DECISION, DECIDED, and VETOED,
it reads:
  STALE_HANDOFF    its sub-issue parent (in any repo, read in the same query) is closed:
                   the work it was handed for is done or dropped, so close it, or say why
                   it still waits on its person (#1313). Its note is "parent
                   owner/repo#N closed". A comment created after the parent's close
                   opening with the still-waits pair, carrying the agent marker, by the
                   --bot-login or an OWNER, MEMBER, or COLLABORATOR, ends it;
                   a reopen and a new close of the parent re-arm it. Read before
                   OFF_MILESTONE and every state below, and an action. It reads so too
                   where it would read WITH_PERSON (below), after every hold, when a pull
                   request linking it (GitHub's closing reference or a part it covers,
                   not reverted per spec 079) merged after its newest
                   hand-off (#1871): the handed steps may be done on main, so read those
                   pull requests against them and post a done report naming them, or the
                   still-waits comment naming the steps left. Its note is "#M #N merged
                   after the hand-off", each such pull request. A still-waits comment, as
                   above, created after the newest such merge ends it, until a newer one
                   merges; with --json its line has no "assignees" or "teams"
After that and OFF_MILESTONE, it reads NO_ASSIGNEE (without --role) or ASSIGN_DUE (with it), else
UNFILLED, MALFORMED_DEPENDS, HOLD_UNLINKED, CYCLE, SPEC_REFUSED, BLOCKED, REVISIT, or POSTPONED as any issue
would, else, with every hold closed, one of:
  NO_ASSIGNEE      without --role flags, a person's item with no assignee: read again
                   with the flags `shipmill roles --flags` prints. With them, never read
  ASSIGN_DUE       with --role flags, a person's item with no assignee whose roles
                   resolve to at least one user, read while it is still held: assign
                   them. Its note is "assign @a @b (role:infra)", plus "role:<name>
                   undefined" for each role no flag gives; with --json, its line has an
                   "assign" list of those logins. One whose roles resolve to teams only
                   reads its holds, then the states below
  HANDOFF_DUE      no hand-off came after its newest hold closed (or ever, with no
                   hold): tell its assignees, and with --role flags its roles' teams, it
                   is their turn. A hand-off is a comment opening with the handoff pair,
                   carrying the agent marker, by an OWNER, MEMBER, or COLLABORATOR or
                   the --bot-login; a pair by anyone else, or a hand-typed line, never counts
  WITH_PERSON      a hand-off came after its newest hold closed and no done report
                   followed it, and no pull request linking it merged after it unless a
                   still-waits comment followed the newest such merge (else STALE_HANDOFF,
                   #1871): it waits on the person, however long (not an action).
                   With --json, its line has an "assignees" list of the logins it waits
                   on too, and without --role flags no other state's line has one. With
                   them, its line and HANDOFF_DUE's carry "assignees" (empty for a
                   team-only role's item) and a "teams" list of its roles' teams
  VERIFY_DUE       a done report came after the newest hand-off: run its ## Check. A
                   done report is a comment whose reading (spec 160 section 3) records
                   done=yes, by one of its assignees or an OWNER, MEMBER, or COLLABORATOR
                   or the --bot-login; a typed "done" no reading covers reports nothing

A parent (an open issue with a sub-issue, not a person's item; an upstream one reads
UPSTREAM) whose body has a "## Check" section (spec 042) reads, where it would read
UNBLOCKED, one of these. So does an issue with the section and no sub-issue, not a
person's item, once its own work merged (#1671): a merged PR links it (a closer or "Part
of #N", not reverted, nor its spec PR, whose body starts "Spec for #N", #2248), where it
would read UNBLOCKED, DONE_NOT_CLOSED, NEEDS_PR, TRIAGED, or NEW, its closed holds'
closes and those PRs' merges dating its comments; labelled postponed with a trusted
triage comment (#1766), it reads POSTPONED. With no such PR, its holds all closed (merged
PRs among them, as a feature issue's spec PR), it reads UNBLOCKED, work to build or split
(#1027).
Without the section it reads as before:
  VERIFY_DUE       no check-failed comment came after the newest close among its holds:
                   run its ## Check. Its note is the children's progress and its holds
                   (or its PRs), then "run its ## Check"
  CHECK_FAILED     a check-failed comment came after that close: file the fix as a new
                   child. A check-failed comment opens with the pair "check state=failed",
                   carrying the agent marker, by an OWNER, MEMBER, or COLLABORATOR or
                   the --bot-login; a pair by anyone else never counts
  WITH_PERSON      a check-waiting comment came after that close, and no check-failed or
                   verified comment after it: a person runs its ## Check by hand (#740),
                   not an action. A check-waiting comment opens with the pair "check
                   state=waiting", by the same authors; it waits on the login its "who"
                   names, or on its author. Its note is "check waiting
                   on @login since <date>", then the progress and its holds; with --json, its
                   line's "assignees" is that login alone, and it has no "teams"
  BLOCKED          where it would read VERIFY_DUE or CHECK_FAILED, a check-after comment
                   counts whose time is later than now: the check can't run before a
                   time it names (spec 133), not an action. A check-after comment opens
                   with the pair "check state=after after=YYYY-MM-DDTHH:MM:SSZ", by the same
                   authors, after that close, with no check-failed, verified, or
                   check-waiting comment after it; of several, the newest. Its note is
                   "check waits until <time>", then the progress and its holds. Once the
                   time passed it reads VERIFY_DUE (CHECK_FAILED only on a check-failed
                   comment after it). A check pair whose time doesn't parse, or
                   state=after with none, is malformed: MARKER_MALFORMED, never read"

For the N most recently closed issues (default 20):
  SUSPECT_CLOSE    closed by a commit whose message names "#N" after a closing
                   keyword only mid-line (a quote, a test string), not as a
                   trailer, and no same-repo merged PR closes it (by GitHub's
                   closing reference, never a keyword's text), or closed as
                   COMPLETED with no closer at all, unless it
                   carries --hold-label (a release hold is meant to close by hand).
                   An issue with --incident-label closed as COMPLETED with no closer
                   isn't one either: an incident closes by hand once the environment
                   is healthy, and ship-watch's POSTMORTEM_DUE follows it up. The
                   script can't read the shipmill config: pass [operate]
                   incident_label here when it isn't "incident". A person's item
                   closed as completed never reads SUSPECT_CLOSE: a person
                   closes their own item by hand. Nor does a close someone confirmed:
                   a comment after its last close opening with the close-confirmed pair,
                   carrying the agent marker, by an OWNER, MEMBER, or COLLABORATOR or the
                   --bot-login (D-29); a pair by anyone else never counts, and a
                   reopen and a new close re-arm it. Nor does
                   an issue labelled upstream, whoever closed it and however: the
                   product's coordinator, or the maintainer without one, closes it by
                   hand by design (spec 038)
  VERIFY_CLOSED    a person's item, closed as completed by someone other than the
                   --bot-login, with a "## Check" section and no comment after its close
                   opening with the verified pair, carrying the agent marker, by an OWNER,
                   MEMBER, or COLLABORATOR or the --bot-login: run its check. Also any other
                   issue (not a person's item, not labelled upstream) closed as
                   completed with a "## Check" section by a pull request or a commit
                   (D-76), and a parent (an issue with a sub-issue) closed so by the
                   --bot-login too (spec 042), with no such verified comment after its
                   last close: never SUSPECT_CLOSE. One a person closed by hand reads
                   as any issue does

For each closed issue labelled decided and updated in the last 14 days (a veto comment
updates it), read in the first query and paged past 50:
  VETOED           it holds an unanswered trusted veto, as an open issue's VETOED reads it,
                   or a trusted person's comment after its decided marker that no reading
                   covers yet (spec 160 section 1, noted "closed, @<login>'s comment unread,
                   maybe a veto"): no UNREAD reads a closed issue, so a session reads it;
                   its line carries "closed": true (with --json). Such an issue reads
                   nothing else, SUSPECT_CLOSE and VERIFY_CLOSED included, and one without
                   such a veto reports nothing here

When the current directory has docs/product.md (spec 111), for each closed issue found by one
search per run, repo:<owner/repo> is:issue is:closed reason:"not planned" "it hits", of at
most 100 issues:
  DECLINE_RECHECK  closed as not planned, and its newest triage comment by an OWNER, MEMBER,
                   or COLLABORATOR or the --bot-login (D-16) is a won't fix whose verdict
                   hits N-n, a non-goal the direction (read as REVISIT reads it) no
                   longer lists, noted "N-n is no longer a non-goal": reopen it and triage it
                   again. With --trusted-only, one opened by anyone else reads nothing (D-16);
                   a closed issue VETOED reads nothing else. Without docs/product.md, or
                   with --label (a read of the open issues carrying one), no search runs

With --json, an open direction issue's line (spec 034: labelled shipmill-direction, written
by shipmill (the agent marker; its direction pair, or none in a legacy one, spec 160), opened by
an OWNER, MEMBER, or COLLABORATOR or the --bot-login) carries "direction": true, whatever its
state, so github-ship-watch keeps it out of its issue rows without reading it again.

With --json, an open issue whose body names a spec file, docs/specs/NNN-<slug>.md (a link
to it included), carries "specs", those paths in the order the body names them, each once,
whatever its state: github-ship-watch's SPEC_UNSPLIT reads it as following the spec (spec
053) without reading the issue again. A line without such a path has no "specs".

With --json, an open issue that is a sub-issue of an open issue carries "parent", that
issue as owner/repo#N, in any repo and whatever the child's own state, from the parent field the first
query reads (spec 094: shipmill queue's record); a line without an open parent, or read on
a forge without sub-issues, has no "parent".

With --json, a candidate for build work (spec 130, S-130-11: an open issue that reads NEEDS_PR
or UNBLOCKED, or reads BLOCKED where, without its holds, it would read one of them) carries
"start": {"unheld": that state, "holds": [...]}, each hold {"kind": "blocker" | "spec" |
"revert" | "veto", "on": "<owner/repo#N>", "state": "open" | "closed" | "merged", "until": the
veto window's end (UTC) or null, "vetoed": the vetoing login or null, "pr": "#P" or null}.
blocker: an item it waits on (a reading's depends= or holds=, a waits-on pair, a blocked-by relation, a
sub-issue); spec: its spec pull request; revert: a standing revert of its merged pull request;
veto: the merged spec pull request whose veto window or unanswered veto holds it. pr names, on a
blocker of the repo that reads IN_PROGRESS through exactly one open pull request that is no
draft and closes it, that pull request. A hold read in no state reads open. The record is data
for the gate: the issue's state and note are read as without it, and any other issue has no
"start".

With --label LABEL (repeatable), only the open issues carrying any of the labels are read
and classified, the recently closed ones as without it: shipmill gate's tier 4 reads the
items labelled needs-decision or decided this way (spec 046).

With --wip N (a work-in-progress limit, such as the config's [agents] wip), a last
line says how many issues are IN_PROGRESS, AGENT_DRAFT, or AGENT_DRAFT_HELD (counting an
OFF_MILESTONE one with an open PR), the room left under N, and the issues
ready to start (NEEDS_PR or UNBLOCKED), oldest first; with --json, as one JSON object, and
each issue it counts in progress has "in_flight": true on its line (spec 130, S-130-9).
A person's item never counts as in progress or ready: the limit is on agents' work. The
issues of an expedite outcome (spec 070: an open opportunity labelled planned and expedite,
the expedite label added by a person and no fixed-date label a person added beside it, and
each open issue whose sub-issue parent it is) come first among the ready ones, and count in
progress like any other; their label events are read in one more query, only when an open
issue carries opportunity, planned, and expedite.

--bot-login names the login shipmill's sessions write as (an App's <slug>[bot]). --home
names the product's home repo, the config's [product] home, as owner/name (letters, digits,
".", "-", or "_" on each side; anything else exits 2). It words UPSTREAM's note, and in a
component (a repo other than the home) it reads the product's other repos (spec 065, D-84):
each hold on an item of another repo that plain gh read no state for is read again through
`shipmill gh --product <repo> api graphql`, run as `uvx shipmill==<the plugin's version>`
(spec 031), one call per owner, its repo the home for the home's owner, else that owner's
first repo among the holds. A hold read so reads as any other: BLOCKED while open, UNBLOCKED
once closed (:not_planned for one closed as not planned). A read that fails (a non-zero exit
without a GraphQL answer, or no node for the item) leaves the hold :unknown, counted as open,
with one stderr note; when such a hold still open is on an item of the home, BLOCKED's note
ends " | the coordinator's hold on the home OWNER/NAME: waits for the coordinator, ask
nobody" (D-60, #773): the session leaves the item and asks nobody, and the state stays
BLOCKED. Without --home, or with --home naming the repo itself, no `shipmill gh` runs. No
uvx, or a broken plugin.json, when a read is due exits 2.

--patch FILE (spec 103, Part 3; with --json, never with --label) is the gate's tier 6
read: FILE is its snapshot.json, whose "triage" keeps each open issue's reading by number (its
--json row, "links": the repo's numbers the reading depends on, "due": when the clock alone
changes it (the earliest of a veto window's end, a TRIAGED issue's --parked-days, and a
BLOCKED `check waits until <time>` reading's time, spec 133), or null, "updated": its
updatedAt, on an IN_PROGRESS reading "base": the pull request a start record's pr names, or
none, and "flight": true on an agents' issue --wip counts in progress), with "inputs" (a
digest of the newest stable tag, the milestones, the roles,
--home, the markers, --parked-days, the newest direction commit, and the start record's shape),
"reconciled" (the last read in full), and "read" (the last read at all). With a "triage" read
with this run's flags (--role, --trusted-only, --bot-login), the same inputs, "reconciled"
under 24 hours ago, at most 100 issues and 100 pull requests updated since "read" (less 5
minutes), and none of those pull requests merged and labelled decided (its veto window may
hold build issues whose links don't name it, spec 067), only these open issues are read, by
number: each updated since its reading (a new one too), each whose links name an issue or pull
request updated since (a closed blocker reads its dependents again), and each whose due has
passed, with the open issues their readings read whole beside them (the parent, sub-issues, a
grandparent, an opportunity grouping it, a project's head), whose readings don't print; every
other reading is kept, and an issue closed since drops out. Anything else reads every open
issue. A full read with a "triage" of the same flags and inputs compares each reading the
patched read would have kept with its own and prints
`tier 6 patch drift: #<N> <patched state> != <read state>` to stderr for each that differs.
Either way the lines printed are a full read's, and FILE keeps the readings, its other keys
staying only when they were read with the same flags.

Exit 0 when nothing needs action, 1 when any issue is NEW, NEEDS_PR, UNBLOCKED, UNFILLED,
MALFORMED_DEPENDS, HOLD_UNLINKED, CYCLE, SPEC_REFUSED, REVISIT, DONE_NOT_CLOSED, DECIDED, RELAY_REFUSED, VETOED,
SUSPECT_CLOSE,
HANDOFF_DUE, STALE_HANDOFF,
VERIFY_DUE, NO_ASSIGNEE, ASSIGN_DUE, VERIFY_CLOSED, OFF_MILESTONE, AGENT_DRAFT, DECLINE_RECHECK,
PARKED_DUE, or OPPORTUNITY_CLOSED
(never for NEEDS_DECISION, UNTRUSTED, UPSTREAM, UPSTREAM_UNOWNED, WITH_PERSON, or AGENT_DRAFT_HELD),
1 too when any is CHECK_FAILED (spec 042), 2 on bad input (an issue with more than 100
labels) or a gh failure. It pages past 20 open issues and an issue's 50 comments, 50
cross-references, 50 blocking issues, or 50 sub-issues, and back through tags to the
newest stable one, with one query when nothing is capped. A page GitHub rejects for its
resource limits is asked again at half the size, down to 10 items; one rejected at 10
fails with one error line. When GitHub's schema has no blockedBy, subIssues, or parent (an
undefinedField error naming one, such as a GitHub Enterprise Server without issue
dependencies), it classifies on the text holds alone, with no OFF_MILESTONE or parent-closed STALE_HANDOFF,
and prints one "note: native relations unavailable: <first error line>" line to stderr; any other gh error, an error
on one issue's relations too, still exits 2. Needs the gh
CLI, authenticated. The logic of skills/github-issue-triage/scripts/triage_state.py, moved into
the package as it was (spec 148, S-148-5): that file keeps the guard and a shim, and
`shipmill state triage` calls main here in process.
"""

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from concurrent.futures import Future
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple, NoReturn, Protocol
from urllib.parse import quote

from shipmill import (
    command_marks,
    config_marks,
    item_marks,
    marker_text,
    model,
    plan_rule,
    question_family,
    readings,
    thread_marks,
    thread_output,
)
from shipmill import gh_call as gh_call_bridge
from shipmill import verdicts as verdict_marks
from shipmill.agent_marker import unsigned
from shipmill.errors import ReleaseError
from shipmill.label_registry import TEXT_WAIT
from shipmill.question_family import AGENT_LINE, is_decided, is_question, is_relay
from shipmill.question_family import first_line as first_line

# An open PR's isDraft, author, and labels tell the App's own draft (D-67, #914) from other work;
# a cross-referenced PR's authorAssociation tells a trusted spec PR from an outsider's (#2478)
PR_DRAFT = "isDraft author { __typename login } labels(first: 10) { nodes { name } }"
OPEN_TIMELINE = (
    """
          nodes {
            ... on CrossReferencedEvent {
              willCloseTarget isCrossRepository
              source { ... on PullRequest { number state title body mergedAt closedAt authorAssociation """
    + PR_DRAFT
    + """ } }
            }
            ... on ConnectedEvent { subject { ... on PullRequest { number state mergedAt """
    + PR_DRAFT
    + """ } } }
          }
"""
)
CLOSED_REFS = """
          nodes {
            ... on CrossReferencedEvent {
              willCloseTarget isCrossRepository
              source { ... on PullRequest { number state title body } }
            }
          }
"""
# Who wrote it: GraphQL gives a Bot's login without the "[bot]" that REST and --bot-login carry
AUTHOR = "author { __typename login } authorAssociation"
COMMENT = "databaseId body createdAt lastEditedAt " + AUTHOR  # spec 160: a text's id and edit bind its reading
TAG_NODES = "nodes { name target { ... on Tag { tagger { date } } ... on Commit { committedDate } } }"
# The forge's own holds on an issue (spec 017): the issues it is blocked by, and its
# sub-issues, each with its repository, so a relation across repos holds as well
NATIVE_FIELDS = ("blockedBy", "subIssues")
NATIVE_NODES = (
    "pageInfo { hasNextPage endCursor } nodes { number state stateReason closedAt repository { nameWithOwner } }"
)
# A sub-issue's title and body tell a project's check issue (spec 106): the head is held without one
SUB_NODES = NATIVE_NODES.replace("nodes { number", "nodes { number title body", 1)
FIELD_NODES = {"blockedBy": NATIVE_NODES, "subIssues": SUB_NODES}
NATIVE = "".join(f"\n        {field}(first: 50) {{ {FIELD_NODES[field]} }}" for field in NATIVE_FIELDS)
# A build issue's feature issue is its sub-issue parent, whose milestone it should share; a
# person's item reads STALE_HANDOFF once its parent closed (#1313), from the same field
# (spec 022): one field of the same query, never a call per issue
PARENT = "\n        parent { number state closedAt repository { nameWithOwner } milestone { title } }"
# The fields only a forge with sub-issues and dependencies has: refusing one falls back
NATIVE_SCHEMA = (*NATIVE_FIELDS, "parent")
# A decision taken at notify carries this label (spec 030); a veto comment updates the item, so
# a closed one is read back over VETO_WINDOW, in the first query, never with a call per issue
DECIDED_LABEL = "decided"
VETO_WINDOW = dt.timedelta(days=14)
UTC = dt.UTC
# The first query's page of them; more are paged with VETOABLE_PAGE. GitHub charges a request
# for each one's comments, so a page of 50 alone would tip the first query to 3 points (#1459)
VETOABLE_FIRST = 20
VETOABLE_LATER = 50  # VETOABLE_PAGE's page, a query of its own that costs 1 point at 50
VETOABLE_NODES = (
    "pageInfo { hasNextPage endCursor } nodes { number title comments(last: 50) { nodes { " + COMMENT + " } } }"
)


def vetoable(size: str, cursor: str = "") -> str:
    """The closed issues labelled decided and updated since $since, newest first"""
    return (
        f'vetoable: issues(states: CLOSED, labels: ["{DECIDED_LABEL}"], first: {size}{cursor},'
        " filterBy: {since: $since}, orderBy: {field: UPDATED_AT, direction: DESC}) { " + VETOABLE_NODES + " }"
    )


def open_issue_fields(native: bool) -> str:
    """An open issue's fields, as a connection's nodes; without ``native``, the text holds'
    only, for a forge or token that can't read blockedBy or subIssues"""
    return "\n      nodes {" + issue_fields(native) + "\n      }\n"


def issue_fields(native: bool) -> str:
    """An open issue's own fields, as open_issue_fields' nodes and a numbered read (spec 103)
    ask for them; updatedAt is what the patched tier 6 read keeps of it, and lastEditedAt when
    its body was last edited, which ends an opportunity's `Kept open until:` hold (#2266)"""
    return (
        """
        number title body createdAt updatedAt lastEditedAt """
        + AUTHOR
        + """
        milestone { title }
        labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
        assignees(first: 10) { nodes { login } }
        comments(last: 50) { nodes { """
        + COMMENT
        + """ } }
        timelineItems(itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT], first: 50) {
          pageInfo { hasNextPage endCursor }"""
        + OPEN_TIMELINE
        + """
        }"""
        + (NATIVE + PARENT if native else "")
    )


def label_filter(labels: Sequence[str]) -> str:
    """The open issues' filter by --label (spec 046): those carrying any of the labels; none
    without one. Each label is a JSON string, so a quote in one can't end the query's"""
    return f", labels: [{', '.join(json.dumps(label) for label in labels)}]" if labels else ""


def first_query(native: bool, labels: Sequence[str] = ()) -> str:
    return (
        """
query($owner: String!, $name: String!, $size: Int!, $closed: Int!, $since: DateTime!) {
  repository(owner: $owner, name: $name) {
    open: issues(states: OPEN"""
        + label_filter(labels)
        + """, first: $size, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }"""
        + open_issue_fields(native)
        + (CLOSED_AND_TAGS.replace(CLOSED_FIELDS, CLOSED_FIELDS + CLOSED_NATIVE, 1) if native else CLOSED_AND_TAGS)
    )


def open_page(native: bool, labels: Sequence[str] = ()) -> str:
    return (
        """
query($owner: String!, $name: String!, $size: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    open: issues(states: OPEN"""
        + label_filter(labels)
        + """, first: $size, after: $cursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }"""
        + open_issue_fields(native)
        + """
    }
  }
}
"""
    )


def native_page(field: str) -> str:
    """The next page of an issue's blockedBy or subIssues"""
    return (
        """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      """
        + field
        + "(first: $size, after: $cursor) { "
        + FIELD_NODES[field]
        + """ }
    }
  }
}
"""
    )


# Whether a closed issue has sub-issues, which makes it a parent whose ## Check a close may
# owe (spec 042): a native field, so the native first query alone asks for it
# A closed body's createdAt, lastEditedAt and author bind a person's body to its reading (spec 160)
CLOSED_FIELDS = "number title stateReason body createdAt lastEditedAt " + AUTHOR
CLOSED_NATIVE = " subIssues(first: 1) { totalCount }"
TAGS_AND_CLOSED = (
    """
    tags: refs(refPrefix: "refs/tags/", last: 50, orderBy: {field: TAG_COMMIT_DATE, direction: ASC}) {
      pageInfo { hasPreviousPage startCursor }
      """
    + TAG_NODES
    + """
    }
    closed: issues(states: CLOSED, first: $closed, orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes {
        """
    + CLOSED_FIELDS
    + """
        labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
        comments(last: 5) { nodes { """
    + COMMENT
    + """ } }
        refs: timelineItems(itemTypes: [CROSS_REFERENCED_EVENT], first: 50) {
          pageInfo { hasNextPage endCursor }"""
    + CLOSED_REFS
    + """
        }
        timelineItems(itemTypes: [CLOSED_EVENT], last: 1) {
          nodes {
            ... on ClosedEvent {
              createdAt
              actor { __typename login }
              closer {
                __typename
                ... on PullRequest { number merged }
                ... on Commit { abbreviatedOid message }
              }
            }
          }
        }
      }
    }
    """
    + vetoable(str(VETOABLE_FIRST))
    + """
  }
}
"""
)
CLOSED_AND_TAGS = "\n    }" + TAGS_AND_CLOSED  # after the open issues' connection, which it closes


def numbered_query(native: bool, numbers: Sequence[int], first: bool) -> str:
    """Spec 103, Part 3: these open issues read by number, each as an alias i<N> with the
    fields the open issues' pages ask for and its state, so a closed one, a pull request, or a
    number GitHub doesn't know drops out; the first such query also reads the tags, the recent
    closes, and the closed decided issues, as the first query does"""
    aliases = "".join(
        f"\n    i{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ state{issue_fields(native)}\n    }} }}"
        for n in numbers
    )
    if not first:
        head = "\nquery($owner: String!, $name: String!) {\n  repository(owner: $owner, name: $name) {"
        return head + aliases + "\n  }\n}\n"
    rest = TAGS_AND_CLOSED.replace(CLOSED_FIELDS, CLOSED_FIELDS + CLOSED_NATIVE, 1) if native else TAGS_AND_CLOSED
    declared = "$owner: String!, $name: String!, $closed: Int!, $since: DateTime!"
    return f"\nquery({declared}) {{\n  repository(owner: $owner, name: $name) {{" + aliases + rest


QUERY = first_query(native=True)
TEXT_QUERY = first_query(native=False)  # once the forge refused blockedBy or subIssues

# Follow-up queries, each run only for a connection that an earlier page reports as capped
# (comments: one that filled its page). Every query takes its page size as $size, which
# halves when GitHub rejects the page for its resource limits (see SIZES and sized)
OPEN_PAGE = open_page(native=True)
TEXT_OPEN_PAGE = open_page(native=False)
NATIVE_PAGES = {field: native_page(field) for field in NATIVE_FIELDS}
COMMENTS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      comments(last: $size, before: $cursor) { pageInfo { hasPreviousPage startCursor } nodes { """
    + COMMENT
    + """ } }
    }
  }
}
"""
)
TIMELINE_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      timelineItems(itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT], first: $size, after: $cursor) {
        pageInfo { hasNextPage endCursor }"""
    + OPEN_TIMELINE
    + """
      }
    }
  }
}
"""
)
REFS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      refs: timelineItems(itemTypes: [CROSS_REFERENCED_EVENT], first: $size, after: $cursor) {
        pageInfo { hasNextPage endCursor }"""
    + CLOSED_REFS
    + """
      }
    }
  }
}
"""
)
VETOABLE_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String!, $since: DateTime!) {
  repository(owner: $owner, name: $name) {
    """
    + vetoable("$size", ", after: $cursor")
    + """
  }
}
"""
)
TAGS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    tags: refs(refPrefix: "refs/tags/", last: $size, before: $cursor,
               orderBy: {field: TAG_COMMIT_DATE, direction: ASC}) {
      pageInfo { hasPreviousPage startCursor }
      """
    + TAG_NODES
    + """
    }
  }
}
"""
)

# Spec 067: the merged pull requests labelled decided, most recently updated first, with the
# files each changed and its comments, read only when an open issue is a spec's build issue:
# one query for them all, never a call per issue
DECIDED_PRS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    decided: pullRequests(states: MERGED, labels: [\""""
    + DECIDED_LABEL
    + """\"], first: $size, after: $cursor,
                          orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number mergedAt updatedAt
        files(first: 100) { pageInfo { hasNextPage endCursor } nodes { path } }
        comments(last: 50) { nodes { """
    + COMMENT
    + """ } }
      }
    }
  }
}
"""
)
PR_FILES_PAGE = """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      files(first: $size, after: $cursor) { pageInfo { hasNextPage endCursor } nodes { path } }
    }
  }
}
"""
PR_COMMENTS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      comments(last: $size, before: $cursor) { pageInfo { hasPreviousPage startCursor } nodes { """
    + COMMENT
    + """ } }
    }
  }
}
"""
)

COMMENTS_CAP = 50  # comments(last: 50) in OPEN_ISSUE
CLOSED_COMMENTS_CAP = 5  # comments(last: 5) of a closed issue in CLOSED_AND_TAGS
# Each query's first page size, and what a page holds, for the error line. GitHub's rate limit
# charges a query by its worst case, not what it returns: a request for each connection per
# node of the connections it sits in, a point per 100 requests (#1459). An open issue's six
# connections cost 6 requests each, so a page of 100 cost 8 points a run even with 64 open
# issues; a page of 20 costs 2 in the first query and 1 in each later one. Older open issues
# carry more history too: a page of 100 tripped GitHub's resource limits on astral-sh/uv
OPEN_ISSUES_PAGE = 20
SIZES = {
    QUERY: OPEN_ISSUES_PAGE,
    TEXT_QUERY: OPEN_ISSUES_PAGE,
    OPEN_PAGE: OPEN_ISSUES_PAGE,
    TEXT_OPEN_PAGE: OPEN_ISSUES_PAGE,
    COMMENTS_PAGE: 100,
    TIMELINE_PAGE: 100,
    REFS_PAGE: 100,
    TAGS_PAGE: 100,
    VETOABLE_PAGE: VETOABLE_LATER,
    DECIDED_PRS_PAGE: 50,
    PR_FILES_PAGE: 100,
    PR_COMMENTS_PAGE: 100,
    **{query: 100 for query in NATIVE_PAGES.values()},
}
# A rejected page halves down to this floor; one that fails at the floor ends the run.
# At 10 open issues a page asks for a tenth of what a page of 100 did, so a page still
# rejected there holds an issue too heavy for any size, and pypa/pip's 957 issues would
# already take some 100 calls
MIN_PAGE = 10
RESOURCE_LIMITS = "RESOURCE_LIMITS_EXCEEDED"
Variables = dict[str, str | int]
# Runs one GraphQL query with its variables and returns the parsed JSON response
Runner = Callable[[str, Variables], dict[str, Any]]
Sizes = dict[str, int]
# Runs one command, such as `shipmill gh --product ... api graphql`, and returns its result
Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]
RELAY_NOT_COUNTED = "relay not counted: {reason}"  # as pr_gate.py words a relay out of its grammar


class ResourceLimitsExceeded(Exception):
    """GitHub rejected a query as too costly to run; a smaller page may fit"""


def resource_limited(response: dict[str, Any]) -> bool:
    """Every error is GitHub's resource limit (gh prints one per rejected node), so a
    smaller page may succeed; any other error is real"""
    errors: Any = response.get("errors")
    return bool(errors) and all(isinstance(e, dict) and e.get("type") == RESOURCE_LIMITS for e in errors)


class NativeUnavailable(Exception):
    """The forge has no blockedBy or subIssues: classify on text holds alone"""


NATIVE_NAME = re.compile(r"\b(?:" + "|".join(NATIVE_SCHEMA) + r")\b")
UNDEFINED = re.compile(r"doesn't exist on type|isn't a defined input type")


def names_native(error: object) -> bool:
    """Whether a GraphQL error is the schema refusing blockedBy or subIssues: an
    undefinedField naming one, or a message saying one "doesn't exist on type". An error on
    one issue's relations (a blocker the token can't read) is not: falling back then would
    read an issue held only natively as ready, so it fails like any other error"""
    if not isinstance(error, dict):
        return False
    extensions = error.get("extensions")
    message = str(error.get("message", ""))
    if isinstance(extensions, dict) and extensions.get("code") == "undefinedField":
        return extensions.get("fieldName") in NATIVE_SCHEMA or NATIVE_NAME.search(message) is not None
    return UNDEFINED.search(message) is not None and NATIVE_NAME.search(message) is not None


def native_refused(response: dict[str, Any]) -> str | None:
    """The first error's first line when every error is the schema refusing blockedBy or
    subIssues (a GitHub Enterprise Server without issue dependencies); None for any other
    response, whose errors are real"""
    errors = response.get("errors")
    if not errors or not isinstance(errors, list) or not all(names_native(e) for e in errors):
        return None
    lines = str(errors[0].get("message", "")).strip().splitlines()
    return lines[0] if lines else json.dumps(errors[0])


INCIDENT_LABEL = "incident"  # the default of [operate] incident_label
DECISION_LABEL = "needs-decision"  # references/needs-decision.md
# An agent's record (spec 050, D-62): `shipmill gh` adds this line to every body it writes, so
# a body carrying it on any line, stripped, is never a person's reply or veto
AGENT_MARKER = AGENT_LINE
GHOST = "ghost"  # the login GitHub gives a deleted account, and login() a null author
# A report of a fault another repo owns, or a stand-in for another repo's work (spec 038): it
# waits outside, for the product's coordinator or, without one, the maintainer
UPSTREAM_LABEL = "upstream"
# An owner or a repo name: the characters GitHub allows, shipmill's app._SEGMENT
SEGMENT = re.compile(r"[A-Za-z0-9._-]+")
# The author associations whose comment answers a question, and whose issue an unattended
# session works on (D-16); CONTRIBUTOR, FIRST_TIMER, NONE, and the rest never count
TRUSTED = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
# A config upgrade's issue (spec 014), as the release workflow opens it: shipmill's
# github.UPGRADE_LABEL, and the upgrade pair that opens its body (config_marks)
UPGRADE_LABEL = "shipmill-upgrade"
WORKFLOW_BOT = "github-actions[bot]"  # who the release workflow writes as
# shipmill's question for a repo's missing direction (spec 034), by its label; github-ship-watch
# asks it, so triage posts no verdict on it
DIRECTION_LABEL = "shipmill-direction"
# A spec file an issue's body names (spec 053), specs.py's NAME under docs/specs/: a link to
# it reads too, a longer word around it doesn't
SPEC_FILE = re.compile(r"(?<![\w.-])docs/specs/\d{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md(?![\w-]|\.\w)")
# A build issue specs.py split filed: its body's first line names the spec it builds part of
BUILDS = re.compile(r"\ABuilds part of spec S-\d{3,}, `(docs/specs/\d{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md)`")
LONGEST_WINDOW = dt.timedelta(hours=168)  # veto_hours' ceiling (spec 030)
# A goal's plan (spec 028): product-intake's intake_state.py PLAN_LABEL, and the verdict its
# triage comment on a plan starts with, "Triage: **plan**. ..."
PLAN_LABEL = "goal-plan"
PLAN_VERDICT = "**plan**"
# Spec 097: a plan whose holds have all closed reads TRIAGED with this note, never UNBLOCKED
PLAN_WORK_CLOSED = "work closed; product intake reports the outcome"
# Spec 106 (#2047): the App's proposed goal, product-intake's intake_state.py GOAL_PROPOSAL_LABEL;
# one a trusted author opened waits on the maintainer, read TRIAGED from the start with this note
GOAL_PROPOSAL_LABEL = "goal-proposal"
GOAL_PROPOSAL_NOTE = "goal proposal: waits on the maintainer"
# Spec 145: the pool review's record issue, its proposals the maintainer's to take or decline;
# one a trusted author opened is never work to triage (S-145-16)
POOL_REVIEW_LABEL = "shipmill-pool-review"
POOL_REVIEW_NOTE = "pool review record: its proposals wait on the maintainer"
# #2073: the note of one the --bot-login opened, the App's (intake_state.py's rule: its author is
# the --bot-login), whose sub-issue opportunity is accepted for a new goal; the note above its prefix
APP_GOAL_PROPOSAL_NOTE = f"{GOAL_PROPOSAL_NOTE}; opened by the App"
# #1766: the note of a NEW issue labelled postponed that no trusted triage comment gave a reason
POSTPONED_UNTRIAGED = "postponed label without a triage comment"
# A person's item (spec 017): its assignees do it, a hand-off comment tells them it is
# their turn, and a verified comment records that a session checked a close by hand
HUMAN_LABEL = "human"
# A role's item (spec 036): labelled role:<name>, a person's item exactly as a human one,
# which counts as role:maintainer. --role NAME=FILLER,... gives each role's fillers, already
# resolved: a role name, a GitHub user login, or a team as @<org>/<team-slug>
ROLE_PREFIX = "role:"
MAINTAINER = "maintainer"
ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")
# An organization's login in @org/team keeps the sign-up grammar: the shapes GitHub serves past it
# (#2926) are users' logins, which model.LOGIN reads (#2934)
LOGIN_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
USER = model.PERSON  # a role is filled by people, never an App's bot
TEAM = re.compile(r"@" + LOGIN_PATTERN + r"/[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
# The thread kinds a session writes (a hand-off, still-waits, verified, close-confirmed, a
# parent's check and a veto's take-up) are read from their pairs alone (thread_marks, spec 160
# part 3d): a trusted author's or the --bot-login's comment carrying the agent marker (D-16,
# D-62), never a person's hand-typed line (D18). A check comment's time, as notes show it
CHECK_AFTER_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# parent_check's BLOCKED note, whose time --patch keeps as the reading's due (spec 133): triage's
# own output, no text on GitHub
CHECK_WAITS_UNTIL = re.compile(r"check waits until (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)(?: |$)")
RELAYED = "relayed"  # the end of a DECIDED note read from a relay, which tier 6 of the watch keeps
CHECK = re.compile(r"^[ \t]*##[ \t]+Check[ \t]*$", re.MULTILINE)  # how a person's result is checked
# Spec 088: the bold words a triage comment the skills write starts with, past the marker
# (references/comments.md), as a TRIAGED line's verdict; a word outside them names none, so no
# comment text reaches a line (D-16). shipmill's status.TRIAGE_VERDICTS keeps the same set
TRIAGE_VERDICTS = (
    "opportunity",
    "feature",
    "clarify",
    "needs a decision",
    "plan",
    "postponed",
    "won't fix",
    "duplicate",
    "upstream",
)
VERDICT_WORD = re.compile(r"\*\*([^*\n]{1,60})\*\*")
IN_FLIGHT = ("IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD")  # an open PR does its work: in progress under --wip
CLOSED_STATES = ("CLOSED", "NOT_PLANNED", "MERGED")  # a hold in one of these holds nothing
# Spec 130 (S-130-11): the states a candidate for build work reads without its holds, and a hold's
# state as its start record names it; a hold read in no such state (unread) holds, so reads open
CANDIDATES = ("NEEDS_PR", "UNBLOCKED")
HOLD_STATES = {
    "OPEN": "open",
    "MERGED": "merged",
    "CLOSED": "closed",
    "NOT_PLANNED": "closed",
    "CLOSED_UNMERGED": "closed",
}
UPSTREAM = re.compile(r"(?:https://github\.com/)?(?P<owner>[\w.-]+)/(?P<name>[\w.-]+)(?:#|/issues/|/pull/)(?P<num>\d+)")
# A "Depends on" line of an issue body (a build issue split from a spec), outside a code fence,
# and the issues it names: owner/repo#N, a URL, or a plain #N for the same repo
DEPENDS = re.compile(r"^[ \t]*(?:[-*][ \t]+)?depends on\b:?(?P<refs>.*)$", re.IGNORECASE | re.MULTILINE)
DEPENDENCY = re.compile(
    r"(?:(?:https://github\.com/)?(?P<owner>[\w.-]+)/(?P<name>[\w.-]+)(?:#|/issues/|/pull/)|(?<![\w/])#)(?P<num>\d+)\b"
)
# A dependency specs.py split names by key until the issue is filed: #{B1}, o/r#{B1}
PLACEHOLDER = re.compile(r"#\{(?P<key>[^{}\s]*)\}")
# The strict shape of a Depends on line past "Depends on[:]" (spec 041): references separated
# by any mix of ",", "and", and whitespace, then a note after " (", ";", or " — " that is
# never read for references. A line naming a reference in any other shape is malformed.
# The separator takes one blank at a time: "(?:[ \t]+|...)+" backtracks exponentially on a
# run of blanks before a character that doesn't fit, and every gate tick reads every body
STRICT_REF = r"(?:https://github\.com/[\w.-]+/[\w.-]+/(?:issues|pull)/\d+|(?:[\w.-]+/[\w.-]+)?#(?:\d+|\{B[1-9]\d*\}))"
STRICT_DEPENDS = re.compile(
    rf"[ \t]*(?P<refs>{STRICT_REF}(?:(?:[ \t]|,|\band\b)+{STRICT_REF})*)(?:(?:[ \t]+\(|[ \t]*;|[ \t]+—[ \t]).*)?[ \t]*"
)
STABLE = re.compile(r"^v?\d+\.\d+\.\d+$")
KEYWORDS = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
# A PR title's closing keyword outside code spans (#987): the squash commit's subject the title
# becomes, which closes the issue once merged (D-96), as pr_gate.py and shipped.py read it. A body's
# keyword links only by GitHub's closing reference, never its text (spec 160 E5)
TITLE_CLOSER = re.compile(rf"\b{KEYWORDS}:?\s+#(\d+)\b", re.IGNORECASE)
CODE_SPAN = re.compile(r"`+[^`]*`+")
FENCE = re.compile(r"^[ \t]*(?:```|~~~)")
# A spec PR's first body line (spec 053), as github-pr-triage's pr_gate.py reads a `Spec for` line
SPEC_FOR = re.compile(r"^(?:[-*]\s+)?Spec for\s+([\w.-]+/[\w.-]+)?#([0-9]+)\b")


def graphql_cmd(query: str, variables: Variables) -> list[str]:
    """The ``gh api graphql`` command that runs one query with its variables"""
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        # -F sends an int as a number; -f keeps a string a string (a cursor, a numeric repo name)
        cmd += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    return cmd


def gh_graphql(query: str, variables: Variables, execute: Execute | None = None) -> dict[str, Any]:
    """The default runner: one ``gh api graphql`` call, run by ``execute`` (default: capture)"""
    proc = (execute or capture)(graphql_cmd(query, variables))
    if proc.returncode != 0:
        # gh exits 1 on a resource limit, with the response on stdout and its message once
        # per rejected node on stderr: hand the response back to be retried smaller. It
        # exits 1 too on a schema without blockedBy or subIssues: hand that back to be
        # asked again without them
        try:
            rejected = json.loads(proc.stdout)
        except ValueError:
            rejected = None
        if isinstance(rejected, dict) and (
            resource_limited(rejected) or native_refused(rejected) is not None or gone_only(rejected)
        ):
            return rejected
        sys.stderr.write(proc.stderr)
        raise SystemExit(2)
    response: dict[str, Any] = json.loads(proc.stdout)
    return response


NUMBERED_ALIAS = re.compile(r"i\d+")


def gone(error: object) -> bool:
    """A numbered read's error for one alias GitHub can't resolve (spec 103): an issue deleted
    or moved since the read that named it, which drops out as a closed one does"""
    if not isinstance(error, dict) or error.get("type") != "NOT_FOUND":
        return False
    path = error.get("path")
    return (
        isinstance(path, list)
        and len(path) == 2
        and path[0] == "repository"
        and isinstance(path[1], str)
        and NUMBERED_ALIAS.fullmatch(path[1]) is not None
    )


def gone_only(response: dict[str, Any]) -> bool:
    """Whether every error of an answer is one gone() reads, with the repository still there"""
    errors = response.get("errors")
    return isinstance(errors, list) and bool(errors) and all(gone(e) for e in errors)


def fail(message: str) -> NoReturn:
    sys.stderr.write(f"error: {message}\n")
    raise SystemExit(2)


def repository(run: Runner, query: str, variables: Variables) -> dict[str, Any]:
    response = run(query, variables)
    if resource_limited(response):
        raise ResourceLimitsExceeded
    refused = native_refused(response)
    if refused is not None:
        raise NativeUnavailable(refused)
    if response.get("errors"):
        fail(f"GitHub GraphQL errors: {json.dumps(response['errors'])}")
    data = (response.get("data") or {}).get("repository")
    if data is None:
        fail(f"no repository {variables['owner']}/{variables['name']} in the GraphQL response")
    result: dict[str, Any] = data
    return result


def advance(cursor: str | None, seen: set[str], what: str) -> str:
    """The next page's cursor; a missing or repeated one would page forever"""
    if not cursor or cursor in seen:
        fail(f"GitHub reported more {what}, but the page cursor did not advance ({cursor!r})")
    seen.add(cursor)
    return cursor


def sized(run: Runner, query: str, variables: Variables, sizes: Sizes, what: str) -> dict[str, Any]:
    """``repository`` at the query's page size, halving it while GitHub rejects the page for
    its resource limits. The smaller size sticks for the query's later pages, and a cursor
    from a bigger page stays valid. A page rejected at MIN_PAGE fails with one line"""
    while True:
        size = sizes[query]
        try:
            return repository(run, query, {**variables, "size": size})
        except ResourceLimitsExceeded:
            if size <= MIN_PAGE:
                fail(
                    f"{variables['owner']}/{variables['name']}: GitHub's resource limits rejected "
                    f"{what} even at {size} per page"
                )
            sizes[query] = max(size // 2, MIN_PAGE)


def issue_page(
    run: Runner, query: str, base: Variables, sizes: Sizes, number: int, field: str, cursor: str | None
) -> dict[str, Any]:
    """One page of an issue's connection; with no cursor, its first page (for comments, the newest)"""
    variables: Variables = {**base, "number": number}
    if cursor is not None:
        variables["cursor"] = cursor
    what = {
        "comments": "comments",
        "timelineItems": "cross-references",
        "refs": "cross-references",
        "blockedBy": "blocking issues",
        "subIssues": "sub-issues",
    }[field]
    issue = sized(run, query, variables, sizes, f"the {what} of #{number}").get("issue")
    if issue is None:
        fail(f"issue #{number} vanished while paging its {field}")
    page: dict[str, Any] = issue[field]
    return page


def check_labels(issue: dict[str, Any]) -> None:
    if issue["labels"]["pageInfo"]["hasNextPage"]:
        fail(f"bad input: issue #{issue['number']} has more than 100 labels, which triage_state.py does not page")


def issue_labels(node: Mapping[str, Any]) -> model.Labels:
    """Spec 151: an issue's or pull request's labels as GitHub spells them, each compared by
    `model.LabelName`, case-blind, as GitHub compares a label's name"""
    return model.Labels.of(str(n["name"]) for n in node["labels"]["nodes"])


def loose_labels(nodes: object) -> model.Labels:
    """issue_labels read without failing: the label nodes' names that are non-empty strings,
    none from an answer of another shape"""
    if not isinstance(nodes, list):
        return model.Labels()
    return model.Labels.of(
        n["name"] for n in nodes if isinstance(n, dict) and isinstance(n.get("name"), str) and n["name"]
    )


def complete_comments(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """Page an issue's comments backwards, keeping them oldest first. pageInfo on the first
    query's comments trips GitHub's resource limits on a busy repo, so a full first page
    (COMMENTS_CAP) is read again here with it"""
    if len(issue["comments"]["nodes"]) < COMMENTS_CAP:
        return
    comments = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", None)
    issue["comments"] = comments
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"]:
        cursor = advance(comments["pageInfo"]["startCursor"], seen, f"comments on #{issue['number']}")
        page = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", cursor)
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]


def complete_refs(run: Runner, query: str, base: Variables, sizes: Sizes, issue: dict[str, Any], field: str) -> None:
    """Page an issue's cross-references (or blockedBy, or subIssues) forwards, oldest first"""
    items = issue[field]
    seen: set[str] = set()
    while items["pageInfo"]["hasNextPage"]:
        what = field if field in NATIVE_FIELDS else "cross-references"
        cursor = advance(items["pageInfo"]["endCursor"], seen, f"{what} on #{issue['number']}")
        page = issue_page(run, query, base, sizes, issue["number"], field, cursor)
        items["nodes"] = items["nodes"] + page["nodes"]
        items["pageInfo"] = page["pageInfo"]


# Each role's fillers, from the --role flags: (user logins, @org/team entries)
Roles = dict[str, tuple[tuple[str, ...], tuple[str, ...]]]


def item_roles(issue: dict[str, Any]) -> list[str]:
    """The roles of a person's item, label names compared case-insensitively (spec 036): its
    role:<name> labels' names, with human counting as role:maintainer, in label order; empty
    for an issue that is no person's item"""
    return label_roles(issue_labels(issue))


def label_roles(labels: model.Labels) -> list[str]:
    """item_roles over an item's labels (#2922)"""
    found: list[str] = []
    for label in labels:
        if label == model.LabelName(HUMAN_LABEL):
            role = MAINTAINER
        elif label.starts(ROLE_PREFIX):
            role = label.key[len(ROLE_PREFIX) :]
        else:
            continue
        if role not in found:
            found.append(role)
    return found


def person_item(issue: dict[str, Any]) -> bool:
    """A person's item: labelled human or role:<name> (spec 017, spec 036)"""
    return bool(item_roles(issue))


def unique(names: list[str]) -> tuple[str, ...]:
    """The names in order, each once; GitHub logins and team slugs ignore case"""
    seen: dict[str, str] = {}
    for name in names:
        seen.setdefault(name.lower(), name)
    return tuple(seen.values())


def resolve(issue: dict[str, Any], roles: Roles) -> tuple[tuple[str, ...], tuple[str, ...], list[str]]:
    """A person's item's roles resolved through the --role flags: the union of their users,
    of their teams, and the roles no flag gives, which resolve to the maintainer's fillers"""
    return resolve_roles(item_roles(issue), roles)


def resolve_roles(own: Sequence[str], roles: Roles) -> tuple[tuple[str, ...], tuple[str, ...], list[str]]:
    """resolve over a person's item's roles, as item_roles reads them (#2922)"""
    users: list[str] = []
    teams: list[str] = []
    undefined: list[str] = []
    for role in own:
        if role not in roles:
            undefined.append(role)
        given_users, given_teams = roles.get(role, roles[MAINTAINER])
        users += given_users
        teams += given_teams
    return unique(users), unique(teams), undefined


def parse_roles(values: list[str]) -> Roles:
    """The --role NAME=FILLER[,FILLER...] flags, one per role, which must include maintainer;
    ValueError names what is wrong"""
    roles: Roles = {}
    for value in values:
        name, sep, fillers = value.partition("=")
        if not sep or not ROLE_NAME.fullmatch(name):
            raise ValueError(
                f"--role wants NAME=FILLER[,FILLER...] with NAME matching {ROLE_NAME.pattern}, got {value!r}"
            )
        if name in roles:
            raise ValueError(f"--role {name} is given twice")
        if not fillers:
            raise ValueError(f"--role {name} has no fillers")
        users: list[str] = []
        teams: list[str] = []
        for filler in fillers.split(","):
            if USER.fullmatch(filler):
                users.append(filler)
            elif TEAM.fullmatch(filler):
                teams.append(filler)
            else:
                raise ValueError(f"--role {name}: {filler!r} is neither a GitHub login nor @org/team")
        roles[name] = (unique(users), unique(teams))
    if MAINTAINER not in roles:
        raise ValueError(f"--role flags must include {MAINTAINER}=FILLER[,FILLER...]")
    return roles


def checkable(issue: dict[str, Any], bot_login: str | None) -> bool:
    """A closed person's item whose close a session may owe a check (VERIFY_CLOSED): labelled
    human or role:<name>, closed as completed, with a check (has_check)"""
    return person_item(issue) and issue["stateReason"] == "COMPLETED" and has_check(issue, bot_login)


def parent_checkable(issue: dict[str, Any], bot_login: str | None) -> bool:
    """A closed parent whose close may owe its check (spec 042): it has a sub-issue (only the
    native query asks), and is check_closable"""
    return (issue.get("subIssues") or {}).get("totalCount", 0) > 0 and check_closable(issue, bot_login)


def check_closable(issue: dict[str, Any], bot_login: str | None) -> bool:
    """A closed issue whose close by a pull request or a commit owes its check (D-76), a parent
    or not: no person's item and no upstream report, closed as completed, with a check (has_check)"""
    labels = issue_labels(issue)
    return (
        not person_item(issue)
        and UPSTREAM_LABEL not in labels
        and issue["stateReason"] == "COMPLETED"
        and has_check(issue, bot_login)
    )


def own_body(node: Mapping[str, Any], bot_login: str | None) -> bool:
    """D-62: whether an item's body is shipmill's own: it carries the agent marker, and where the
    --bot-login names the App, the App wrote it (a node read without its author by the marker
    alone)"""
    body = str(node.get("body") or "")
    if "authorAssociation" not in node and node.get("author") is None:
        return by_agent(body)
    return own_text(body, author_of(node), readings.app_of(bot_login))


def has_check(node: Mapping[str, Any], bot_login: str | None) -> bool:
    """Whether an item's body says how its result is checked (spec 042, spec 160): shipmill's own
    body (own_body) by its `item check=yes` pair alone; a person's by the `read check=yes`
    reading bound to it (readings.node_reading), never its `## Check` section. A body read
    without its createdAt or its comments binds no reading, so a person's has none there"""
    if own_body(node, bot_login):
        found = item_marks.read(str(node.get("body") or ""), item_marks.HOME)
        return found is not None and found.check
    reading = readings.node_reading(node, item_marks.HOME, bot_login)  # a yes key names no item
    return reading is not None and reading.values.get("check") is True


def check_due(issue: dict[str, Any]) -> bool:
    """fetch's read, before the --bot-login is known, of whether a closed issue owes a check
    (checkable, check_closable), so its comments are read back to its close: closed as
    completed, a person's item or neither one nor an upstream report, and shipmill's body (its
    agent marker) with the `item check=yes` pair. A person's body says so by the `read
    check=yes` reading in its readings comment, which complete_closed_comments reads back to
    (reading_due)"""
    if issue["stateReason"] != "COMPLETED":
        return False
    if not person_item(issue) and UPSTREAM_LABEL in issue_labels(issue):
        return False
    body = str(issue.get("body") or "")
    if not by_agent(body):
        return False
    found = item_marks.read(body, item_marks.HOME)
    return found is not None and found.check


def shipmills_reading(node: object) -> bool:
    """Whether a comment node is a readings comment shipmill could have written: the `readings`
    pair opens it (readings.readings_comment), by a Bot (the App) or an OWNER, MEMBER or
    COLLABORATOR (D-16: without the App shipmill writes as a person). An outsider's copy of the
    pair is none, so it stops no read back; the read judges the rest (readings.facts)"""
    if not isinstance(node, dict) or not readings.readings_comment(str(node.get("body") or "")):
        return False
    author = node.get("author")
    bot = isinstance(author, dict) and author.get("__typename") == "Bot"
    return bot or node.get("authorAssociation") in TRUSTED


def reading_due(issue: dict[str, Any]) -> bool:
    """fetch's read of whether a closed issue's comments are read back to its readings comment
    (spec 160): one that may owe a check (closed as completed, a person's item or neither one
    nor an upstream report) whose body is a person's, so its `read check=yes` lives in the
    readings comment, written at triage's first read, most often before the close; read back
    only when the closed read's comments(last: 5) are full and hold no readings comment, as
    fewer hold every comment there is"""
    if issue["stateReason"] != "COMPLETED" or by_agent(str(issue.get("body") or "")):
        return False
    if not person_item(issue) and UPSTREAM_LABEL in issue_labels(issue):
        return False
    nodes = dig(issue, "comments", "nodes")
    if not isinstance(nodes, list) or len(nodes) < CLOSED_COMMENTS_CAP:
        return False
    return not any(shipmills_reading(node) for node in nodes)


def comments_to_reading(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """A closed issue's comments, oldest first, back to its readings comment (shipmills_reading)
    and its close, or to its first comment, whichever comes first (reading_due): so they hold
    every comment comments_since_close would; the pages end, as an issue's comments do"""
    events = dig(issue, "timelineItems", "nodes")
    since = moment_or_none(dig(events[0], "createdAt")) if isinstance(events, list) and events else None

    def reached(nodes: list[dict[str, Any]]) -> bool:
        if not any(shipmills_reading(node) for node in nodes):
            return False
        oldest = moment_or_none(dig(nodes[0], "createdAt")) if nodes else None
        return since is None or oldest is None or oldest <= since

    comments = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", None)
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"] and not reached(comments["nodes"]):
        cursor = advance(comments["pageInfo"]["startCursor"], seen, f"comments on #{issue['number']}")
        page = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", cursor)
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]
    issue["comments"] = comments


def closed_at(issue: dict[str, Any]) -> dt.datetime:
    """When a closed issue last closed; one without a close event can't be checked"""
    events = issue["timelineItems"]["nodes"]
    moment = events[0].get("createdAt") if events else None
    if not moment:
        fail(f"closed issue #{issue['number']} has no close event to check its close against")
    return timestamp(moment)


def comments_since_close(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """A closed issue's comments, oldest first, back to its close: the first query asks a
    closed issue for its last few comments only, and the ones after its close tell whether
    a session verified it or someone confirmed it"""
    since = closed_at(issue)
    comments = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", None)
    seen: set[str] = set()
    while (
        comments["pageInfo"]["hasPreviousPage"]
        and comments["nodes"]
        and timestamp(comments["nodes"][0]["createdAt"]) > since
    ):
        cursor = advance(comments["pageInfo"]["startCursor"], seen, f"comments on #{issue['number']}")
        page = issue_page(run, COMMENTS_PAGE, base, sizes, issue["number"], "comments", cursor)
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]
    issue["comments"] = comments


def complete_closed_comments(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """Every comment after a closed issue's last close: a person's item may owe a check,
    and any close may have been confirmed. The first query's last few comments are enough
    unless they fill the page and all came after the close; a person's body whose readings
    comment they don't hold is read back to it (reading_due)"""
    if reading_due(issue):
        comments_to_reading(run, base, sizes, issue)
        return
    if check_due(issue):
        comments_since_close(run, base, sizes, issue)
        return
    nodes = issue["comments"]["nodes"]
    events = issue["timelineItems"]["nodes"]
    if (
        len(nodes) >= CLOSED_COMMENTS_CAP
        and events
        and events[0].get("createdAt")
        and timestamp(nodes[0]["createdAt"]) > closed_at(issue)
    ):
        comments_since_close(run, base, sizes, issue)


def fetch(
    repo: str,
    closed: int,
    stable_pattern: re.Pattern[str] = STABLE,
    run: Runner = gh_graphql,
    now: dt.datetime | None = None,
    labels: Sequence[str] = (),
    ahead: Ahead | None = None,
    numbers: Sequence[int] | None = None,
    more: Context | None = None,
    by_number: bool = False,
) -> dict[str, Any]:
    """One query, plus follow-up pages only for the connections it reports as capped. When
    the forge refuses blockedBy or subIssues, one stderr note, then the text holds alone.
    ``now`` (default: the clock) dates the window of closed decided issues it reads back;
    ``labels`` (--label, spec 046) narrows the open issues to those carrying any of them;
    ``numbers`` (spec 103, the patched read) reads only those, by number, of which the open
    issues stay, and then the ones ``more`` names of them. With ``ahead``, whose ``graphql``
    is ``run``, each page's follow-up pages start at once, on its threads, while the open
    issues are still paged (#1469); with ``by_number`` too, the open issues past the first
    page are read by number beside each other, from a list of their numbers read beside the
    first query (#1995), the same issues in the same order"""
    owner, _, name = repo.partition("/")
    if not owner or not name or "/" in name:
        fail(f"repo must be owner/name, got {repo!r}")
    moment = now if now is not None else dt.datetime.now(UTC)
    since = (moment - VETO_WINDOW).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    pages = partial(
        fetch_pages,
        owner,
        name,
        closed,
        stable_pattern,
        run,
        since=since,
        labels=labels,
        ahead=ahead,
        by_number=by_number,
    )
    try:
        return pages(native=True, numbers=numbers, more=more)
    except NativeUnavailable as refused:
        sys.stderr.write(f"note: native relations unavailable: {refused}\n")
    return pages(native=False, numbers=numbers, more=more)


def numbered_repository(run: Runner, query: str, variables: Variables) -> dict[str, Any]:
    """``repository`` for a numbered read: an alias GitHub can't resolve (gone) reads as null,
    and a query rejected for its resource limits fails with one line, as a page at MIN_PAGE does"""
    response = run(query, variables)
    errors = [e for e in response.get("errors") or [] if not gone(e)]
    answer = {**response, "errors": errors} if errors else {k: v for k, v in response.items() if k != "errors"}
    try:
        return repository(lambda _q, _v: answer, query, variables)
    except ResourceLimitsExceeded:
        where = f"{variables['owner']}/{variables['name']}"
        fail(f"{where}: GitHub's resource limits rejected a read of open issues by number")


Context = Callable[[list[dict[str, Any]]], Sequence[int]]  # issues read by number -> more to read beside them


def numbered_open(
    run: Runner,
    base: Variables,
    closed: int,
    since: str,
    native: bool,
    numbers: Sequence[int],
    more: Context | None = None,
) -> dict[str, Any]:
    """The first query's answer as a numbered read gives it (spec 103): the tags, recent closes,
    and closed decided issues, with "open" holding those of ``numbers`` that are open issues,
    in the order asked, OPEN_ISSUES_PAGE of them a query; then those ``more`` names of them,
    the context their readings need, read the same way after them"""
    asked = list(dict.fromkeys(numbers))
    first = asked[:OPEN_ISSUES_PAGE]
    data = numbered_repository(run, numbered_query(native, first, True), {**base, "closed": closed, "since": since})
    found = open_nodes([data.pop(f"i{n}", None) for n in first])
    found += numbered_nodes(run, base, native, asked[OPEN_ISSUES_PAGE:])
    if more is not None:
        extra = [n for n in dict.fromkeys(more(found)) if n not in set(asked)]
        found += numbered_nodes(run, base, native, extra)
    data["open"] = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": found}
    return data


def numbered_nodes(run: Runner, base: Variables, native: bool, numbers: Sequence[int]) -> list[dict[str, Any]]:
    """The open issues of ``numbers``, OPEN_ISSUES_PAGE of them a query"""
    found: list[dict[str, Any]] = []
    for i in range(0, len(numbers), OPEN_ISSUES_PAGE):
        chunk = numbers[i : i + OPEN_ISSUES_PAGE]
        page = numbered_repository(run, numbered_query(native, chunk, False), base)
        found += open_nodes([page.get(f"i{n}") for n in chunk])
    return found


def open_nodes(nodes: Sequence[object]) -> list[dict[str, Any]]:
    """The answers that are open issues, without the state they were asked with: a pull
    request answers no field, and a closed or gone issue drops out"""
    found = []
    for node in nodes:
        if isinstance(node, dict) and node.pop("state", None) == "OPEN":
            found.append(node)
    return found


# #1995: the open issues' numbers alone, a page of NUMBERS_PAGE, in the order the open issues'
# pages read them (newest first), so the issues past the first query's page are read by number
# beside each other rather than one cursor after another (--open-by-number). The oldest page
# is read beside the newest, so up to twice NUMBERS_PAGE less one open issues are listed in one
# round (the two pages must share a number to prove they meet)
NUMBERS_PAGE = 100


def numbers_query(labels: Sequence[str] = (), direction: str = "DESC") -> str:
    return (
        """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    open: issues(states: OPEN"""
        + label_filter(labels)
        + f""", first: {NUMBERS_PAGE}, after: $cursor, orderBy: {{field: CREATED_AT, direction: {direction}}}) {{
      totalCount
      pageInfo {{ hasNextPage endCursor }}
      nodes {{ number }}
    }}
  }}
}}
"""
    )


ListPage = tuple[list[int], str | None, int]  # a list page's numbers, the next page's cursor (None: last), the total


class OpenListing:
    """#1995: the open issues' numbers, listed on two of ahead's threads (the newest page by
    page, and the oldest page beside its first) while the first query runs, each chunk of
    OPEN_ISSUES_PAGE past the first page's started ahead as a numbered read once its numbers
    are in hand. The list only chooses which reads start early and which numbers the run reads
    by number: a list that fails in any way reads as none, and the run then pages the open
    issues by cursor as without it, with that read's own errors"""

    def __init__(self, ahead: Ahead, base: Variables, native: bool, labels: Sequence[str]) -> None:
        self.ahead = ahead
        self.base = base
        self.native = native
        self.newest = numbers_query(labels, "DESC")
        self.future: Future[list[int] | None] = ahead.pool.submit(self.read)
        self.oldest: Future[ListPage | None] = ahead.pool.submit(self.page, numbers_query(labels, "ASC"), None)

    def start_chunks(self, numbers: list[int], done: int, final: bool) -> int:
        """Start the numbered reads of numbers' chunks past the first page from done on, each
        full one, and the last part too when final; the position read up to"""
        while True:
            chunk = numbers[OPEN_ISSUES_PAGE + done : OPEN_ISSUES_PAGE + done + OPEN_ISSUES_PAGE]
            if not chunk or (len(chunk) < OPEN_ISSUES_PAGE and not final):
                return done
            self.ahead.start_graphql(numbered_query(self.native, chunk, False), self.base)
            done += len(chunk)

    def page(self, query: str, cursor: str | None) -> ListPage | None:
        """One page of a list: its numbers, the next page's cursor (None on the last), and how
        many open issues there are; None for any answer but such a page"""
        variables: Variables = dict(self.base) if cursor is None else {**self.base, "cursor": cursor}
        proc = self.ahead.execute(graphql_cmd(query, variables))
        if proc.returncode != 0:
            return None
        try:
            found = dig(json.loads(proc.stdout), "data", "repository", "open")
        except ValueError:
            return None
        nodes = dig(found, "nodes")
        numbers = [dig(n, "number") for n in nodes] if isinstance(nodes, list) else None
        more, after = dig(found, "pageInfo", "hasNextPage"), dig(found, "pageInfo", "endCursor")
        total = dig(found, "totalCount")
        if numbers is None or not all(type(n) is int for n in numbers) or more not in (True, False):
            return None
        if type(total) is not int:
            return None
        if not more:
            return numbers, None, total
        return (numbers, after, total) if isinstance(after, str) and after else None

    def met(self, numbers: list[int], total: int) -> list[int] | bool:
        """The whole list, newest first, once the newest pages and the oldest page overlap: the
        newest pages' oldest number is on the oldest page too. The two are read at different
        moments, so a count alone proves nothing (a close in one and a reopen past the other
        keep it); an overlap does, for every issue open through both reads is in one of them.
        False while they hold too few to meet (or there is no oldest page), True when the totals
        differ or they hold enough but don't overlap, which the run can't tell from a change
        between the reads, so it pages by cursor"""
        oldest = self.oldest.result()
        if oldest is None or not numbers:  # no oldest page: the newest pages are read to the end
            return False
        if oldest[2] != total:
            return True
        if numbers[-1] not in oldest[0]:
            return len(numbers) + len(oldest[0]) >= total
        whole = numbers + oldest[0][: oldest[0].index(numbers[-1])][::-1]
        return whole if len(set(whole)) == len(whole) else True

    def read(self) -> list[int] | None:
        numbers: list[int] = []
        seen: set[str] = set()
        cursor: str | None = None
        done = 0
        while True:
            found = self.page(self.newest, cursor)
            if found is None:
                return None
            numbers += found[0]
            cursor, total = found[1], found[2]
            whole = numbers if cursor is None else self.met(numbers, total)
            if isinstance(whole, list):
                self.start_chunks(whole, done, True)
                return whole
            if whole or cursor is None or cursor in seen:
                return None
            seen.add(cursor)
            done = self.start_chunks(numbers, done, False)

    def rest(self, run: Runner, first: object, sizes: Sizes, since: str) -> list[dict[str, Any]] | None:
        """The open issues past the first page's, first, read by number OPEN_ISSUES_PAGE a query,
        in the list's order, each chunk's follow-up calls started as it is read, as a page's
        are; None when the list failed or GitHub's resource limits reject a read, for the run
        to page by cursor instead"""
        listed = self.future.result()
        if listed is None:
            return None
        had = {n["number"] for n in numbered(first)}
        # the chunks start_chunks started, by position past the first page, so a first page that
        # differs from the list's reruns none of them; the list's first page's numbers the first
        # query lacks are read first, in a chunk of their own
        missed = [n for n in listed[:OPEN_ISSUES_PAGE] if n not in had]
        later = listed[OPEN_ISSUES_PAGE:]
        chunks = [missed] if missed else []
        chunks += [later[i : i + OPEN_ISSUES_PAGE] for i in range(0, len(later), OPEN_ISSUES_PAGE)]
        found: list[dict[str, Any]] = []
        for chunk in chunks:
            response = run(numbered_query(self.native, chunk, False), self.base)
            if resource_limited(response):
                return None

            def answered(_q: str, _v: Variables, answer: dict[str, Any] = response) -> dict[str, Any]:
                return answer

            page = numbered_repository(answered, "", self.base)
            nodes = open_nodes([page.get(f"i{n}") for n in chunk if n not in had])
            self.ahead.follow_ups(self.base, sizes, nodes, None, None, since)
            found += nodes
        return found


def fetch_pages(
    owner: str,
    name: str,
    closed: int,
    stable_pattern: re.Pattern[str],
    run: Runner,
    native: bool,
    since: str,
    labels: Sequence[str] = (),
    ahead: Ahead | None = None,
    numbers: Sequence[int] | None = None,
    more: Context | None = None,
    by_number: bool = False,
) -> dict[str, Any]:
    base: Variables = {"owner": owner, "name": name}
    sizes = dict(SIZES)
    first, later = (QUERY, OPEN_PAGE) if native else (TEXT_QUERY, TEXT_OPEN_PAGE)
    if labels:  # the same queries narrowed, at their page sizes
        sizes[first_query(native, labels)], sizes[open_page(native, labels)] = sizes[first], sizes[later]
        first, later = first_query(native, labels), open_page(native, labels)
    what = "the first query (open issues, tags, recent closes)"
    # #1995: with by_number, the open issues' numbers are listed beside the first query
    listing = OpenListing(ahead, base, native, labels) if by_number and ahead is not None and numbers is None else None
    if numbers is not None:
        data = numbered_open(run, base, closed, since, native, numbers, more)
    else:
        data = sized(run, first, {**base, "closed": closed, "since": since}, sizes, what)

    issues = data["open"]
    # A first query that had to shrink says how heavy this repo's issues are
    sizes[later] = min(sizes[later], sizes[first])
    if ahead is not None:
        ahead.follow_ups(base, sizes, dig(issues, "nodes"), dig(data, "closed", "nodes"), dig(data, "vetoable"), since)
    # #1995: the open issues past the first page read by number, beside each other, unless the
    # first query had to shrink (a page of OPEN_ISSUES_PAGE may not fit) or the list failed
    rest = None
    if listing is not None and issues["pageInfo"]["hasNextPage"] and sizes[first] == OPEN_ISSUES_PAGE:
        rest = listing.rest(run, issues["nodes"], sizes, since)
    if rest is not None:
        issues["nodes"] = issues["nodes"] + rest
        issues["pageInfo"] = {"hasNextPage": False, "endCursor": None}
    seen: set[str] = set()
    while issues["pageInfo"]["hasNextPage"]:
        cursor = advance(issues["pageInfo"]["endCursor"], seen, "open issues")
        what = f"the open issues after the first {len(issues['nodes'])}"
        page = sized(run, later, {**base, "cursor": cursor}, sizes, what)["open"]
        if ahead is not None:
            ahead.follow_ups(base, sizes, dig(page, "nodes"), None, None, since)
        issues["nodes"] = issues["nodes"] + page["nodes"]
        issues["pageInfo"] = page["pageInfo"]
    for issue in issues["nodes"]:
        check_labels(issue)
        complete_comments(run, base, sizes, issue)
        complete_refs(run, TIMELINE_PAGE, base, sizes, issue, "timelineItems")
        for field, query in NATIVE_PAGES.items():
            if issue.get(field) is not None:  # absent when the query didn't ask for it
                complete_refs(run, query, base, sizes, issue, field)
    for issue in data["closed"]["nodes"]:
        check_labels(issue)
        complete_refs(run, REFS_PAGE, base, sizes, issue, "refs")
        complete_closed_comments(run, base, sizes, issue)
    # The closed issues labelled decided in the veto window: every comment, since a veto
    # counts only after the decided marker, however far back that is
    decided = data["vetoable"]
    seen = set()
    while decided["pageInfo"]["hasNextPage"]:
        cursor = advance(decided["pageInfo"]["endCursor"], seen, "closed decided issues")
        variables: Variables = {**base, "cursor": cursor, "since": since}
        page = sized(run, VETOABLE_PAGE, variables, sizes, "the closed decided issues")["vetoable"]
        decided["nodes"] = decided["nodes"] + page["nodes"]
        decided["pageInfo"] = page["pageInfo"]
    for issue in decided["nodes"]:
        complete_comments(run, base, sizes, issue)

    page_tags(run, base, sizes, data["tags"], stable_pattern)
    return data


def page_tags(
    run: Runner, base: Variables, sizes: Sizes, tags: dict[str, Any], stable_pattern: re.Pattern[str]
) -> None:
    """Only the newest stable tag is used: page back until one is in hand, not through every tag"""
    seen: set[str] = set()
    while tags["pageInfo"]["hasPreviousPage"] and latest_stable(tags["nodes"], stable_pattern) is None:
        cursor = advance(tags["pageInfo"]["startCursor"], seen, "tags")
        page = sized(run, TAGS_PAGE, {**base, "cursor": cursor}, sizes, "older tags")["tags"]
        tags["nodes"] = page["nodes"] + tags["nodes"]
        tags["pageInfo"] = page["pageInfo"]


def build_spec(issue: dict[str, Any]) -> str | None:
    """The spec file a build issue builds part of: the `item builds=` pair that opens its body as
    specs.py split writes it (spec 160); None for any other issue, one whose prose merely says
    "Builds part of spec" included"""
    found = item_marks.read(issue.get("body") or "", item_marks.HOME)
    return None if found is None else found.builds


def pr_page(
    run: Runner, query: str, base: Variables, sizes: Sizes, number: int, field: str, cursor: str | None
) -> dict[str, Any]:
    """One page of a pull request's files or comments; with no cursor, its first (for comments,
    the newest)"""
    variables: Variables = {**base, "number": number}
    if cursor is not None:
        variables["cursor"] = cursor
    pull = sized(run, query, variables, sizes, f"the {field} of pull request #{number}").get("pullRequest")
    if pull is None:
        fail(f"pull request #{number} vanished while paging its {field}")
    page: dict[str, Any] = pull[field]
    return page


def accepted_spec_marks(pull: dict[str, Any], bot_login: str | None) -> list[tuple[dict[str, Any], dt.datetime]]:
    """A pull request's decided comments for the zone accepted-spec (spec 067), oldest first,
    each with its until=: it carries the decided marker (question_family.decided), by the
    --bot-login or an OWNER, MEMBER, or COLLABORATOR (D-16); anyone else's never counts"""
    marks = []
    for comment in pull["comments"]["nodes"]:
        # spec 067: a spec approved at notify carries this decided marker on its merged pull request
        decided = question_family.decided(comment["body"])
        until = None if decided is None or decided.zone != "accepted-spec" else decided.until
        author, association = login(comment.get("author")), str(comment.get("authorAssociation") or "NONE")
        if until is not None and trusted(author, association, bot_login):
            marks.append((comment, until))
    return marks


def fetch_decided_prs(
    repo: str, bot_login: str | None, now: dt.datetime, run: Runner = gh_graphql
) -> list[dict[str, Any]]:
    """Spec 067: the merged pull requests labelled decided and updated in the last VETO_WINDOW
    (a merged pull request whose window is still open was updated in its last 168 hours), with
    every comment, and every file of one that carries an accepted-spec decided comment"""
    owner, _, name = repo.partition("/")
    base: Variables = {"owner": owner, "name": name}
    sizes = dict(SIZES)
    since = now - VETO_WINDOW
    pulls: list[dict[str, Any]] = []
    seen: set[str] = set()
    variables: Variables = dict(base)
    while True:
        page = sized(run, DECIDED_PRS_PAGE, variables, sizes, "the merged decided pull requests")["decided"]
        recent = [p for p in page["nodes"] if timestamp(p["updatedAt"]) >= since]
        pulls += recent
        if len(recent) < len(page["nodes"]) or not page["pageInfo"]["hasNextPage"]:
            break
        variables = {**base, "cursor": advance(page["pageInfo"]["endCursor"], seen, "merged decided pull requests")}
    for pull in pulls:
        number = pull["number"]
        if len(pull["comments"]["nodes"]) >= COMMENTS_CAP:
            comments = pr_page(run, PR_COMMENTS_PAGE, base, sizes, number, "comments", None)
            seen = set()
            while comments["pageInfo"]["hasPreviousPage"]:
                cursor = advance(comments["pageInfo"]["startCursor"], seen, f"comments on pull request #{number}")
                page = pr_page(run, PR_COMMENTS_PAGE, base, sizes, number, "comments", cursor)
                comments["nodes"] = page["nodes"] + comments["nodes"]
                comments["pageInfo"] = page["pageInfo"]
            pull["comments"] = comments
        if not accepted_spec_marks(pull, bot_login):
            continue
        files = pull["files"]
        seen = set()
        while files["pageInfo"]["hasNextPage"]:
            cursor = advance(files["pageInfo"]["endCursor"], seen, f"files of pull request #{number}")
            page = pr_page(run, PR_FILES_PAGE, base, sizes, number, "files", cursor)
            files["nodes"] = files["nodes"] + page["nodes"]
            files["pageInfo"] = page["pageInfo"]
    return pulls


# Spec 067's hold of a build issue, as spec 130's start record names it (S-130-11): the spec
# pull request, its window's end as a UTC time (None once vetoed), the vetoing login (None
# while its window runs), and the login of a trusted person's comment after the decided marker
# that waits unread (spec 160 section 1), None for none: it may be a veto, so the window holds
# while it waits, re-read each run, UNREAD_RECHECK ahead
Veto = tuple[int, str | None, str | None, str | None]
UNREAD_RECHECK = dt.timedelta(hours=1)


def veto_hold(
    pull: dict[str, Any], bot_login: str | None, now: dt.datetime, maintainers: Container[str] = frozenset()
) -> Veto | None:
    """What a merged spec pull request approved at notify (an accepted-spec decided comment,
    spec 067) holds its build issues on, or None once nothing does. An unanswered trusted veto
    (a maintainer's relayed one too, D-103) holds them whenever it came: a veto never releases
    them, its take-up closes them. Else its veto window holds them, veto_hours from its merge:
    the newest such comment's until= less its post time is veto_hours, run from the merge, and
    never ending before until= itself"""
    marks = accepted_spec_marks(pull, bot_login)
    if not marks:
        return None  # approved at ask or by a person's merge: nothing to wait for
    number = pull["number"]
    who = vetoed(comment_tuples(pull, bot_login), bot_login, maintainers)
    if who is not None:
        return number, None, who, None
    comment, until = marks[-1]
    span = until - timestamp(comment["createdAt"])
    if not dt.timedelta(0) < span <= LONGEST_WINDOW:
        fail(
            f"pull request #{number}'s decided comment has until={until:%Y-%m-%dT%H:%M:%SZ}, not within 168 hours "
            "after the comment"
        )
    end = max(until, timestamp(pull["mergedAt"]) + span)
    waiting = unread_after_decided(pull, bot_login)
    if waiting is not None:  # spec 160 section 1: it may be a veto, so the window doesn't release
        return number, f"{max(end, now + UNREAD_RECHECK).astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}", None, waiting
    if now >= end:
        return None
    return number, f"{end.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}", None, None


def veto_note(hold: Veto) -> str:
    """A veto_hold as the BLOCKED note names it"""
    number, until, who, waiting = hold
    if who is not None:
        return f"#{number} vetoed by @{who}"
    if waiting is not None:
        return f"veto window of #{number} holds @{waiting}'s unread comment, until it is read"
    return f"veto window of #{number} until {until}"


def window_hold(
    pull: dict[str, Any], bot_login: str | None, now: dt.datetime, maintainers: Container[str] = frozenset()
) -> str | None:
    """veto_hold's hold as its BLOCKED note names it, or None once nothing holds"""
    found = veto_hold(pull, bot_login, now, maintainers)
    return None if found is None else veto_note(found)


def veto_holds(
    repo: str,
    issues: list[dict[str, Any]],
    bot_login: str | None,
    now: dt.datetime | None = None,
    run: Runner = gh_graphql,
    maintainers: Container[str] = frozenset(),
) -> dict[int, list[Veto]]:
    """Spec 067 (S-067-9): each open build issue held by its spec's approval at notify, with each
    veto_hold that holds it. The decided pull requests are read once, and only when an open issue
    is a build issue; ``now`` (default: the clock) is when the windows are read; ``maintainers``,
    whom a relayed veto may name (D-103)"""
    return spec_holds(repo, {issue["number"]: build_spec(issue) for issue in issues}, bot_login, now, run, maintainers)


def spec_holds(
    repo: str,
    builds: Mapping[int, str | None],
    bot_login: str | None,
    now: dt.datetime | None = None,
    run: Runner = gh_graphql,
    maintainers: Container[str] = frozenset(),
) -> dict[int, list[Veto]]:
    """veto_holds over each open issue's spec file (build_spec, or a build issue's facts'
    `builds`, #2923), None for one that is no build issue"""
    if not any(builds.values()):
        return {}
    moment = now if now is not None else dt.datetime.now(UTC)
    holds: dict[str, list[Veto]] = {}
    pulls = fetch_decided_prs(repo, bot_login, moment, run)
    for pull in sorted(pulls, key=lambda p: (p["mergedAt"], p["number"])):
        hold = veto_hold(pull, bot_login, moment, maintainers)
        if hold is None:
            continue
        for path in dict.fromkeys(str(f["path"]) for f in pull["files"]["nodes"]):
            holds.setdefault(path, []).append(hold)
    return {n: holds[path] for n, path in builds.items() if path is not None and path in holds}


def window_notes(holds: Mapping[int, list[Veto]]) -> dict[int, str]:
    """veto_holds as each issue's BLOCKED note"""
    return {n: " | ".join(veto_note(h) for h in found) for n, found in holds.items()}


def veto_windows(
    repo: str,
    issues: list[dict[str, Any]],
    bot_login: str | None,
    now: dt.datetime | None = None,
    run: Runner = gh_graphql,
    maintainers: Container[str] = frozenset(),
) -> dict[int, str]:
    """veto_holds as each open build issue's BLOCKED note"""
    return window_notes(veto_holds(repo, issues, bot_login, now, run, maintainers))


def title_closes(title: str) -> set[int]:
    """The issue numbers a pull request's title closes, outside code spans: the squash commit's
    subject it becomes, which closes them once merged (D-96, #987). A body's closing keyword is
    read by GitHub's closing reference alone (spec 160 E5), never here"""
    return {int(n) for n in TITLE_CLOSER.findall(CODE_SPAN.sub("", title))}


def covers_part(pr: Mapping[str, Any], number: int, bot_login: str | None) -> bool:
    """Whether a pull request covers part of the issue (#1678, spec 160 E1): shipmill's own body
    (own_body) by the `item part_of=` pair opening it, as `shipmill pr open --part-of` writes it; a
    person's by the `read part_of=` reading bound to it (readings.node_reading). A `Part of #N` line
    counts for nothing in either. A timeline read gives a linked pull request's body without its
    comments, so a person's binds none there"""
    if own_body(pr, bot_login):
        return item_marks.part_of(str(pr.get("body") or "")) == number
    reading = readings.node_reading(pr, item_marks.HOME, bot_login)
    named = None if reading is None else reading.values.get("part_of")
    return isinstance(named, model.ItemRef) and named.repo == item_marks.HOME and named.number == number


def linked_prs(issue: dict[str, Any], bot_login: str | None) -> list[tuple[int, str, bool]]:
    """Same-repo PRs that will close the issue (GitHub's closing reference, willCloseTarget, never
    a keyword's text), cover part of it (covers_part), or were linked to it by hand, each with
    whether it closes the whole issue"""
    found: dict[int, tuple[str, bool]] = {}
    for node in issue["timelineItems"]["nodes"]:
        if "subject" in node:
            pr = node["subject"] or {}
            whole = True
        elif node.get("isCrossRepository"):
            continue
        else:
            pr = node.get("source") or {}
            whole = bool(node.get("willCloseTarget"))
            if not (whole or covers_part(pr, issue["number"], bot_login)):
                continue
        if "number" in pr:
            _, before = found.get(pr["number"], ("", False))
            found[pr["number"]] = (pr["state"], whole or before)
    return sorted((n, s, w) for n, (s, w) in found.items())


def spec_for(body: str) -> tuple[str | None, int] | None:
    """The issue a pull request's body is the spec for, its owner/repo (None for a plain #N) and
    number: shipmill's own body (D-62) by the `item spec_for=` pair that opens it, as spec open
    writes it; a person's `Spec for #N` line counts for nothing (spec 160). A person's spec pull
    request is one by its `read spec_for=` reading, which pr_gate.py reads from its thread; the
    timeline read gives a linked pull request's body without its comments, so none here"""
    return item_marks.spec_for(body) if item_marks.signed(body) else None


def spec_prs(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> dict[int, tuple[str, str | None]]:
    """#2248: the same-repo linked PRs that are the issue's spec, not its fix: the `item
    spec_for=` pair that opens its body names the issue (spec_for), as a plain #N or the repo's
    own owner/repo#N; one naming another issue makes none. Each with its state as
    ref_state reads a PR's (OPEN, MERGED, CLOSED_UNMERGED) and when it closed (None while open
    or unread): spec 126 holds the issue on it by that line, whatever a comment says.
    Only a trusted author's PR (D-16: an OWNER, MEMBER, COLLABORATOR, or the --bot-login) is
    one: an outsider's `Spec for #N` neither holds the issue nor refuses its spec (#2478)"""
    found: dict[int, tuple[str, str | None]] = {}
    for node in issue["timelineItems"]["nodes"]:
        if "source" not in node or node.get("isCrossRepository"):
            continue
        pr = node["source"] or {}
        if not trusted(login(pr.get("author")), str(pr.get("authorAssociation") or "NONE"), bot_login):
            continue
        named = spec_for(str(pr.get("body") or ""))
        if named is None or named[1] != issue["number"] or "number" not in pr:
            continue
        if named[0] is None or named[0].lower() == "/".join(repo).lower():
            state = ref_state({**pr, "__typename": "PullRequest"})
            found[int(pr["number"])] = (state, pr.get("closedAt"))
    return found


def merge_times(issue: dict[str, Any], numbers: list[int]) -> list[str]:
    """When each same-repo linked PR among ``numbers`` merged (#1671), linked by a
    cross-reference or by hand (a ConnectedEvent's subject), as linked_prs reads them; a PR
    read without mergedAt adds none"""
    return sorted(
        str(pr["mergedAt"])
        for node in issue["timelineItems"]["nodes"]
        if "subject" in node or ("source" in node and not node.get("isCrossRepository"))
        for pr in [node.get("subject", node.get("source")) or {}]
        if pr.get("number") in numbers and pr.get("mergedAt")
    )


def own_drafts(issue: dict[str, Any], bot_login: str | None) -> dict[int, bool]:
    """D-67 (#914): the linked open PRs that are drafts the --bot-login authored, each with
    whether it is labelled needs-decision (its question may still wait); none without
    --bot-login. A PR read without isDraft is no draft"""
    if bot_login is None:
        return {}
    found: dict[int, bool] = {}
    for node in issue["timelineItems"]["nodes"]:
        pr = (node.get("subject") if "subject" in node else node.get("source")) or {}
        if node.get("isCrossRepository") or pr.get("state") != "OPEN" or pr.get("isDraft") is not True:
            continue
        if not same_login(login(pr["author"]), bot_login):
            continue
        found[int(pr["number"])] = DECISION_LABEL in issue_labels(pr)
    return found


def stack_base(pulls: Pulls) -> int | None:
    """Spec 130 (S-130-11): the one open pull request of the repo that is no draft and closes the
    whole issue, as linked_prs reads a closer, neither its spec pull request nor a revert; None
    with none or several. Read for an issue reading IN_PROGRESS, so a start record names it on a
    blocker of that issue (its `pr`)"""
    skip = set(pulls.specs) | set(pulls.reverts.values())
    found = [n for n, s, whole in pulls.linked if s == "OPEN" and whole and n not in skip | pulls.drafts]
    return found[0] if len(found) == 1 else None


@dataclass(frozen=True)
class Pulls:
    """#2920: what the triage read's state rule reads of an issue's pull requests: the linked
    ones (linked_prs), the reverts the --bot-login recorded (reverts), its spec pull requests
    (spec_prs), every draft of the repo its timeline links, the --bot-login's open drafts
    (own_drafts), and when each linked pull request merged (merge_times). pulls_read reads them
    from an issue's text, pulls_rule from its facts; tests/test_s158_pull_facts.py holds the two
    equal"""

    linked: tuple[tuple[int, str, bool], ...]
    reverts: Mapping[int, int]
    specs: Mapping[int, tuple[str, str | None]]
    drafts: frozenset[int]
    own_drafts: Mapping[int, bool]
    merged: Mapping[int, str]

    def merge_times(self, numbers: Sequence[int]) -> list[str]:
        """merge_times over the pull requests among ``numbers`` that merged, one time each"""
        return sorted(self.merged[n] for n in set(numbers) if n in self.merged)


def timeline_pulls(issue: Mapping[str, Any]) -> list[tuple[dict[str, Any], bool, bool]]:
    """The pull requests of the repo an issue's timeline links, each node's with whether a
    cross-reference gave it (a ConnectedEvent's subject, linked by hand, is none) and whether
    GitHub says it will close the issue (willCloseTarget)"""
    found = []
    for node in issue["timelineItems"]["nodes"]:
        if "subject" in node:
            pr, cross = node["subject"] or {}, False
        elif "source" in node and not node.get("isCrossRepository"):
            pr, cross = node["source"] or {}, True
        else:
            continue
        if "number" in pr:
            found.append((pr, cross, bool(node.get("willCloseTarget"))))
    return found


def pulls_read(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> Pulls:
    """Pulls from an issue's text, as the helpers each read it; for a caller holding a node whose
    facts the model refuses (readable_facts)"""
    merged: dict[int, str] = {}
    for pr, _, _ in timeline_pulls(issue):
        if pr.get("mergedAt"):
            merged[int(pr["number"])] = str(pr["mergedAt"])
    return Pulls(
        tuple(linked_prs(issue, bot_login)),
        reverts(issue, bot_login),
        spec_prs(issue, repo, bot_login),
        frozenset(int(pr["number"]) for pr, _, _ in timeline_pulls(issue) if pr.get("isDraft") is True),
        own_drafts(issue, bot_login),
        merged,
    )


def pulls_rule(facts: model.ItemFacts, bot_login: str | None) -> Pulls:
    """#2920, S-158-6: Pulls over an issue's facts, reading no GitHub and no text: each helper's
    rule over its linked pull requests and its comments' revert marks"""
    ghost = model.Author(GHOST, model.Association.NONE)
    found: dict[int, int] = {}
    for r in facts.comments:
        if r.reverted is not None and bot_login is not None and same_login(r.author.login, bot_login):
            found[r.reverted.pr] = r.reverted.revert
    specs: dict[int, tuple[str, str | None]] = {}
    drafts: dict[int, bool] = {}
    for p in facts.pulls:
        author = p.author or ghost
        if p.spec and trusted(author.login, author.association.value, bot_login):
            state = "CLOSED_UNMERGED" if p.state is model.PullState.CLOSED else p.state.value
            specs[p.number] = (state, p.closed_at)
        own = bot_login is not None and same_login(author.login, bot_login)
        if own and p.state is model.PullState.OPEN and p.draft:
            drafts[p.number] = DECISION_LABEL in p.labels
    return Pulls(
        tuple((p.number, p.state.value, p.link is model.PullLink.WHOLE) for p in facts.pulls if p.link is not None),
        found,
        specs,
        frozenset(p.number for p in facts.pulls if p.draft),
        drafts,
        {p.number: p.merged_at for p in facts.pulls if p.merged_at is not None},
    )


def linked_pulls(
    issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None
) -> tuple[model.LinkedPull, ...]:
    """#2920: the pull requests of the repo an issue's timeline links, as facts with no text, by
    number: how each names the issue (willCloseTarget, covers_part; a hand link closes it whole), whether its
    body's `item spec_for=` pair names it (spec_prs, its trust left to the reader), its
    author (a cross-reference's, with its association), draft, labels, merge and close"""
    number = int(issue["number"])
    own = "/".join(repo).lower()
    rank = {None: 0, model.PullLink.PART: 1, model.PullLink.WHOLE: 2}
    seen: dict[int, dict[str, Any]] = {}
    for pr, cross, will in timeline_pulls(issue):
        n = int(pr["number"])
        was = seen.setdefault(n, {"link": None, "spec": False, "author": None, "draft": False})
        was["state"] = model.PullState(pr["state"])
        link = None
        if not cross or will:
            link = model.PullLink.WHOLE
        elif covers_part(pr, number, bot_login):
            link = model.PullLink.PART
        if rank[link] > rank[was["link"]]:  # a closer by any of its links closes it whole (linked_prs)
            was["link"] = link
        if cross:
            named = spec_for(str(pr.get("body") or ""))
            was["spec"] |= named is not None and named[1] == number and (named[0] is None or named[0].lower() == own)
        if was["author"] is None or (cross and "authorAssociation" in pr):
            was["author"] = author_of(pr)
        was["draft"] |= pr.get("isDraft") is True
        if "labels" in pr:
            was["labels"] = issue_labels(pr)
        for key, field in (("merged_at", "mergedAt"), ("closed_at", "closedAt")):
            if pr.get(field):
                was[key] = str(pr[field])
    return tuple(model.LinkedPull(n, **seen[n]) for n in sorted(seen))


def start_hold(
    kind: str, ref: tuple[str, str, int], state: str | None, until: str | None = None, vetoed: str | None = None
) -> dict[str, Any]:
    """One hold of a start record (spec 130, S-130-11): its kind (blocker, spec, revert, veto),
    the item it is on as owner/repo#N, that item's state as HOLD_STATES names it, the veto
    window's end, the vetoing login, and pr, which stacked fills in"""
    return {
        "kind": kind,
        "on": f"{ref[0]}/{ref[1]}#{ref[2]}",
        "state": HOLD_STATES.get(state or "", "open"),
        "until": until,
        "vetoed": vetoed,
        "pr": None,
    }


def start_record(state: str, unheld: str, holds: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Spec 130 (S-130-11): a candidate's start record, None for an issue that is none. A
    candidate reads NEEDS_PR or UNBLOCKED, or reads BLOCKED where its read without its holds
    (unheld) reads one of them; the record names that state and every hold. Data for the gate:
    the issue's state and note stay as read"""
    if state in CANDIDATES:
        return {"unheld": state, "holds": holds}
    if state == "BLOCKED" and unheld in CANDIDATES:
        return {"unheld": unheld, "holds": holds}
    return None


def stacked(row: dict[str, Any], bases: Mapping[int, int], repo: tuple[str, str]) -> dict[str, Any]:
    """A row whose start record holds on a blocker of the repo that reads IN_PROGRESS through its
    one open non-draft closer (bases, by number, stack_base) with that pull request as the hold's
    pr, `#P`; any other row as it is"""
    start = row.get("start")
    if start is None:
        return row
    own = "/".join(repo).lower()
    holds = []
    for hold in start["holds"]:
        where, _, number = str(hold["on"]).rpartition("#")
        base = bases.get(int(number)) if hold["kind"] == "blocker" and where.lower() == own else None
        holds.append({**hold, "pr": None if base is None else f"#{base}"})
    return {**row, "start": {**start, "holds": holds}}


def merged_mentions(issue: dict[str, Any]) -> list[int]:
    """Same-repo merged PRs that mention the issue at all"""
    return sorted(
        n["source"]["number"]
        for n in issue["refs"]["nodes"]
        if not n.get("isCrossRepository") and n.get("source", {}).get("state") == "MERGED"
    )


def reverts(issue: dict[str, Any], bot_login: str | None) -> dict[int, int]:
    """Spec 079: each merged pull request #N that `shipmill revert open` reopened the issue
    over, with its revert #R, read from the --bot-login's comments the `reverted pull=#N by=#R`
    pair opens (spec 160; a legacy one is unread, D-199), the newest per #N. None without
    --bot-login: the same pair by anyone else counts for nothing"""
    if bot_login is None:
        return {}
    found: dict[int, int] = {}
    for c in issue["comments"]["nodes"]:
        mark = command_marks.reverted(str(c["body"] or ""))
        if mark is not None and same_login(login(c.get("author")), bot_login):
            found[mark.pr] = mark.revert
    return found


def merged_closers(issue: dict[str, Any]) -> list[int]:
    """Same-repo merged PRs that close the issue: GitHub's closing reference (willCloseTarget),
    never a keyword's text, the link DONE_NOT_CLOSED reads too"""
    return sorted(
        n["source"]["number"]
        for n in issue["refs"]["nodes"]
        if not n.get("isCrossRepository") and n.get("source", {}).get("state") == "MERGED" and n.get("willCloseTarget")
    )


def upstream_refs(issue: dict[str, Any], repo: tuple[str, str]) -> list[tuple[str, str, int]]:
    """Issues and pull requests the issue's comments hold it on (hold_refs)"""
    return sorted(hold_refs(issue, repo))


def said(node: Mapping[str, Any]) -> command_marks.Said:
    """One comment node as the hold read takes it: its text, and the databaseId, author and times
    a reading binds to, where the read gave them"""
    created = node.get("createdAt")
    return command_marks.Said(
        str(node.get("body") or ""),
        author_of(node) if node.get("author") is not None or "authorAssociation" in node else None,
        comment_id(node),
        None if not created else timestamp(str(created)).astimezone(UTC),
        edited_at(node),
    )


def hold_refs(
    issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None = None
) -> dict[tuple[str, str, int], int]:
    """S-160-23: each issue or pull request the issue's comments hold it on, with the index of the
    newest comment naming it: a `waits-on` pair without `turn` opening a comment of shipmill's own
    (`shipmill wait`), and the `holds` of the reading bound to a person's comment
    (`read holds=`, from the item's readings comment), never prose: a person's "waits on #12" holds
    once a reading says so, and a status comment's or a relay's prose holds nothing (spec 090,
    #1976). The issue itself is never one, in any spelling (#1005). D-62: where the --bot-login
    names the App, a pair or a readings comment by anyone else holds nothing"""
    refs: dict[tuple[str, str, int], int] = {}
    nodes = issue["comments"]["nodes"]
    app = readings.app_of(bot_login)
    for i, held in sorted(command_marks.holds([said(c) for c in nodes], "/".join(repo), app).items()):
        refs.update((ref_of(r), i) for r in held)
    own = fold((*repo, int(issue["number"])))
    return {r: i for r, i in refs.items() if fold(r) != own}


def trusted_holds(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> dict[Ref, int]:
    """hold_refs over the comments a trusted author wrote (D-16: an OWNER, MEMBER, COLLABORATOR,
    or the --bot-login), each index still the comment's own: an outsider's waits-on pair, or a
    reading of an outsider's text, holds nothing (#2478). The readings comment is read whoever
    wrote it, shipmill's own by its agent marker, as `model.read_marks` reads it"""
    nodes = [
        c if by_trusted(c, bot_login) or is_readings(c["body"]) else {**c, "body": "", "databaseId": None}
        for c in issue["comments"]["nodes"]
    ]
    return hold_refs({"number": issue["number"], "comments": {"nodes": nodes}}, repo, bot_login)


def is_readings(body: str) -> bool:
    """Whether a comment is an item's readings comment: shipmill's own, the `readings` pair
    opening it (spec 160 part 2)"""
    found = marker_text.opening(body, "shipmill/shipmill")
    return bool(found) and isinstance(found[0], model.Marker) and found[0].kind == model.READINGS_KIND


def unlinked_holds(
    issue: dict[str, Any],
    repo: tuple[str, str],
    bot_login: str | None,
    body: Sequence[Ref],
    native: Mapping[Ref, Any],
    states: Mapping[Ref, str],
    issues: Container[Ref],
    home: str | None = None,
) -> list[Ref]:
    """Spec 041 (#1645): the issues the agent's newest word on the issue (its newest comment with
    the agent marker, or by the --bot-login, that is neither a status comment, a needs-decision
    question, nor a relay, the maintainer's answer, D-93, #1976) names as a hold (hold_refs) that
    are still open and that neither a Depends on line of the body nor a native relation records,
    sorted. Only the newest counts, so a hold a later comment or an unlink took up, or a
    question's options, never ask for the link again. Only an item read as an issue (issues)
    counts: a pull request takes no link from an issue (S-017-9), so a hold on one, such as a
    spec pull request's, stays its comment. In a component (home names another repo), only an
    issue of the repo itself, the only link chains.py writes there (S-038-11). A person's
    comment is theirs to word: never unlinked. An outsider's comment carrying the agent marker
    is no agent's word: only a trusted author's counts (D-16, #2478)"""
    return unlinked_of(agent_holds(issue, repo, bot_login), repo, body, native, states, issues, home)


def agent_holds(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """unlinked_holds' agent's newest word (spec 041, #1645): the holds (hold_refs) its newest
    trusted comment with the agent marker, or by the --bot-login, names, save a status comment,
    a needs-decision question, a relay and the readings comment; none without such a comment"""
    agents = [
        c
        for c in issue["comments"]["nodes"]
        if (by_agent(c["body"]) or (bot_login is not None and same_login(login(c.get("author")), bot_login)))
        and by_trusted(c, bot_login)
        and not command_marks.is_status(c["body"])
        and not is_question(c["body"])
        and not is_relay(c["body"])
        and not is_readings(c["body"])  # the readings comment records a person's words, never the agent's
    ]
    return list(hold_refs({"number": issue["number"], "comments": {"nodes": agents[-1:]}}, repo, bot_login))


def unlinked_of(
    named: Sequence[Ref],
    repo: tuple[str, str],
    body: Sequence[Ref],
    native: Mapping[Ref, Any],
    states: Mapping[Ref, str],
    issues: Container[Ref],
    home: str | None = None,
) -> list[Ref]:
    """unlinked_holds over the holds the agent's newest word names (agent_holds, remark_holds)"""
    recorded = {fold(r) for r in (*body, *native)}
    component = home is not None and home.lower() != "/".join(repo).lower()
    own = (repo[0].lower(), repo[1].lower())
    return sorted(
        r
        for r in named
        if r in issues
        and fold(r) not in recorded
        and states.get(r) not in (*CLOSED_STATES, "CLOSED_UNMERGED")
        and not (component and fold(r)[:2] != own)
    )


def depends_lines(body: str) -> list[tuple[int, str, str, bool]]:
    """Each "Depends on" line of a body outside a ``` or ~~~ fence (spec 041): its number
    counted from 1, the line, the text its references are read from, and whether it is
    malformed. A strict line's text stops at its note; a malformed one, naming a reference
    outside the strict shape, is read whole, so nothing it held starts early"""
    found: list[tuple[int, str, str, bool]] = []
    fenced = False
    for n, line in enumerate(body.replace("\r\n", "\n").split("\n"), 1):
        if FENCE.match(line):
            fenced = not fenced
            continue
        depends = None if fenced else DEPENDS.fullmatch(line)
        if depends is None:
            continue
        strict = STRICT_DEPENDS.fullmatch(depends["refs"])
        if strict is not None:
            found.append((n, line, strict["refs"], False))
        else:
            named = DEPENDENCY.search(depends["refs"]) or PLACEHOLDER.search(depends["refs"])
            found.append((n, line, depends["refs"], named is not None))
    return found


def dependency_refs(issue: dict[str, Any], repo: tuple[str, str]) -> list[tuple[str, str, int]]:
    """The issues a "Depends on" line of the issue's body names (depends_lines); a plain #N
    is one of repo's own (owner, name)"""
    found: set[tuple[str, str, int]] = set()
    for _, _, text, _ in depends_lines(issue["body"]):
        for m in DEPENDENCY.finditer(text):
            found.add((m["owner"], m["name"], int(m["num"])) if m["owner"] is not None else (*repo, int(m["num"])))
    return sorted(found)


def unfilled_dependencies(issue: dict[str, Any]) -> list[str]:
    """The placeholders ({B1}) a "Depends on" line of the issue's body still names instead
    of an issue number: specs.py split's keys, never filled in"""
    found = (m["key"] for _, _, text, _ in depends_lines(issue["body"]) for m in PLACEHOLDER.finditer(text))
    keys = (k for k in found if model.PLACEHOLDER_KEY.fullmatch(k) is not None)  # #{foo} is malformed
    return list(dict.fromkeys(keys))


def malformed_dependencies(issue: dict[str, Any]) -> list[str]:
    """Each malformed "Depends on" line of the issue's body as "line <n>: <the line>" (spec 041)"""
    return [f"line {n}: {line.strip()}" for n, line, _, malformed in depends_lines(issue["body"]) if malformed]


def malformed_notes(body: str, numbers: Sequence[int]) -> list[str]:
    """MALFORMED_DEPENDS' note (S-041-3): each of the body's Depends on lines the facts name
    malformed, by its number, as "line <n>: <the line>". The state is the facts' (#2921); the
    note quotes the line for the session that rewrites it, and names a line the body read
    lacks by its number alone, so the facts still hold the issue"""
    quoted = {n: f"line {n}: {line.strip()}" for n, line, _, _ in depends_lines(body)}
    return [quoted.get(n, f"line {n}") for n in numbers]


def body_depends(node: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """S-160-23: the items an item's body says it depends on beyond what the forge holds: shipmill's
    own body (own_body, D-62) by the `item depends=` pair that opens it, which `chains.py link`
    writes where the forge can't hold the blocked-by relation; a person's body by the
    `read depends=` reading bound to it (readings.node_reading). A plain #N is one of repo's own,
    each once in order. A `Depends on` line counts for nothing, and a pair pasted into a person's
    body holds nothing. A node read without its comments binds no reading, so a person's body
    names none then, and neither does a body whose author the model refuses (#2915:
    readable_facts, the issue gated by its text)"""
    if own_body(node, bot_login):
        return list(dict.fromkeys(ref_of(r) for r in item_marks.depends(str(node.get("body") or ""), "/".join(repo))))
    try:
        reading = readings.node_reading(node, "/".join(repo), bot_login)
    except ReleaseError:
        return []
    named = () if reading is None else reading.values.get("depends", ())
    refs = named if isinstance(named, tuple) else ()
    return list(dict.fromkeys(ref_of(r) for r in refs if isinstance(r, model.ItemRef)))


# S-160-23: an item's fields item_depends reads: what tells shipmill's own body from a person's and
# binds a person's body to its reading, and the newest 50 comments, as PULL_FACTS reads them, its
# readings comment and waits-on pairs among them
PULL_DEPENDS = "number body createdAt lastEditedAt " + AUTHOR + " comments(last: 50) { nodes { " + COMMENT + " } }"


def own_waits(
    item: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None, trusted_only: bool = False
) -> list[tuple[Mapping[str, Any], command_marks.WaitMark]]:
    """S-160-23: each comment of shipmill's own (D-62) on an item that a `waits-on` pair opens,
    oldest first, with its pair; with trusted_only, a trusted author's alone (D-16, #2478),
    filtered before the newest is taken, so an outsider's pasted pair can't displace the wait. On
    a pull request the newest is its wait (pull_depends), and `chains.py unlink` deletes them all
    to take it up; on an issue each one without `turn` holds its item (item_depends), and unlink
    deletes those naming the item it takes off"""
    app = readings.app_of(bot_login)
    found: list[tuple[Mapping[str, Any], command_marks.WaitMark]] = []
    for node in item["comments"]["nodes"]:
        # the pair first: a comment that opens with none is no wait, whoever wrote it, so an
        # author the model refuses on it (#2915) leaves the issue read by its text
        wait = command_marks.waits_on(str(node.get("body") or ""), "/".join(repo))
        if wait is None or not said(node).own(app):
            continue
        if not trusted_only or by_trusted(dict(node), bot_login):
            found.append((node, wait))
    return found


def pull_depends(
    pull: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None, trusted_only: bool = False
) -> list[Ref]:
    """S-160-23: the items a pull request depends on, which GitHub's blocked-by relation can't
    hold (it holds issues alone): the `depends=` of the reading bound to a person's body
    (body_depends), and the item of the newest `waits-on` pair that opens a comment of shipmill's
    own (D-62, own_waits), as `shipmill wait` and `chains.py link` post it on shipmill's own pull
    request, where that pair has no `turn`: a newer pair replaces an older one, as walk.waits_on
    reads it, and a newer `turn` pair holds nothing. With trusted_only, that pair holds where a
    trusted author wrote its comment alone (D-16, #2478). A `Depends on #N` line counts for
    nothing, and so does a comment's prose. A plain #N is one of repo's own, each item once in
    order, the pull request itself none. The node carries its body's createdAt and lastEditedAt
    and its comments (PULL_DEPENDS)"""
    found = body_depends(pull, repo, bot_login)
    waits = own_waits(pull, repo, bot_login, trusted_only)
    if waits and waits[-1][1].holds:
        found.append(ref_of(waits[-1][1].item))
    own = fold((*repo, int(pull["number"])))
    return list(dict.fromkeys(r for r in found if fold(r) != own))


# D-62 where the App is set but the reader doesn't know its login (doctor, or `chains.py link`
# without --bot-login): a login no account has, so no text matches it by login; app_texts reads it
ANY_APP = "(the App)[bot]"


def _by_bot(node: Mapping[str, Any]) -> bool:
    author = node.get("author")
    return isinstance(author, Mapping) and author.get("__typename") == "Bot"


def app_texts(node: Mapping[str, Any], bot_login: str | None) -> tuple[Mapping[str, Any], str | None]:
    """D-62, failing closed: with bot_login ANY_APP, the node with a Bot's texts alone, its other
    comments dropped and a body a Bot didn't write emptied, read then as without an App (the agent
    marker alone), so a person's pasted pair or waits-on comment holds nothing, since no person
    writes as a Bot; any other bot_login, the node and the login as they are"""
    if bot_login != ANY_APP:
        return node, bot_login
    found = dict(node)
    comments = node.get("comments")
    if isinstance(comments, Mapping):
        found["comments"] = {**comments, "nodes": [c for c in comments.get("nodes") or [] if _by_bot(c)]}
    if not _by_bot(node):
        found["body"] = ""
    return found, None


def issue_waits(
    issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None
) -> list[tuple[Mapping[str, Any], command_marks.WaitMark]]:
    """S-160-23, D-62, D-16: the waits-on comments that record an issue's waits, oldest first, as
    every reader and `chains.py link` count them: shipmill's own (own_waits: the App's where
    bot_login names it; ANY_APP a Bot's, app_texts; with no login the agent marker) and by a
    trusted author (by_trusted: the --bot-login, or an OWNER, MEMBER or COLLABORATOR) or, read
    with no login, a Bot, since no person writes as one; so an outsider's pasted pair records
    nothing, and where a login is given it alone, not any Bot, is the App"""
    texts, login = app_texts(issue, bot_login)
    unknown = login is None  # no login given, or ANY_APP, whose texts app_texts kept are a Bot's
    return [(c, w) for c, w in own_waits(texts, repo, login) if by_trusted(dict(c), login) or (unknown and _by_bot(c))]


def item_depends(issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """S-160-23: the items an issue depends on beyond what its blocked-by relations hold, where the
    forge refused one or the issue waits on a pull request: the `item depends=` pair that opens
    shipmill's own body (D-62, read with bot_login; ANY_APP a Bot's body, app_texts), or a
    person's reading's `depends=` (body_depends), and each item whose newest `waits-on` pair among
    the comments that record a wait (issue_waits) holds it (holding_waits), as `chains.py link`
    posts one per item through `shipmill wait` on a person's issue. A `Depends on #N` line, an
    outsider's pasted pair, and, with the App set, a pair pasted into a person's body count for
    nothing. A plain #N is one of repo's own, each item once in order, the issue itself none. The
    node carries its body's author, createdAt and lastEditedAt and its comments (PULL_DEPENDS)"""
    texts, login = app_texts(issue, bot_login)
    found = body_depends(texts, repo, login)
    found.extend(ref_of(item) for item in holding_waits(issue_waits(issue, repo, bot_login)))
    own = fold((*repo, int(issue["number"])))
    return list(dict.fromkeys(r for r in found if fold(r) != own))


def holding_waits(waits: Sequence[tuple[Mapping[str, Any], command_marks.WaitMark]]) -> list[model.ItemRef]:
    """S-160-23: the items an issue's waits-on pairs (own_waits, oldest first) hold it on: each
    item's newest pair, where it has no `turn`, as pull_depends judges a pull request's one wait;
    in the order each item was first named"""
    newest: dict[tuple[str, str, int], command_marks.WaitMark] = {}
    for _, wait in waits:
        newest[fold(ref_of(wait.item))] = wait  # a later pair on the item replaces an earlier one
    order = list(dict.fromkeys(fold(ref_of(w.item)) for _, w in waits))
    return [newest[key].item for key in order if newest[key].holds]


def recorded_depends(issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """S-160-23, S-041-23: what records an issue's wait beyond its relations, for HOLD_UNLINKED and
    the issue's facts: its body's (body_depends), and its own waits-on comments (item_depends)
    only while it carries `text-wait`, which `chains.py link` adds with the comment it posts where
    the forge refused the relation (spec 126). A `shipmill wait` hold whose link never ran is the
    same comment with no label: it is the hold to link, not its record. A node read without its
    labels reads by its body alone"""
    labels = (issue.get("labels") or {}).get("nodes")
    if isinstance(labels, list) and TEXT_WAIT in loose_labels(labels):
        return item_depends(issue, repo, bot_login)
    own = fold((*repo, int(issue["number"])))
    return [r for r in body_depends(issue, repo, bot_login) if fold(r) != own]


def depends_facts(
    node: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None, kind: model.Kind
) -> model.DependsLines:
    """#2921: what an item depends on beyond its relations, as facts (item_depends for an issue,
    pull_depends for a pull request). A pair's and a reading's refs are typed by the grammar, so
    no line is malformed and no placeholder unfilled: UNFILLED and MALFORMED_DEPENDS have no source
    since spec 160"""
    read = pull_depends if kind is model.Kind.PULL else recorded_depends
    return model.DependsLines(tuple(model.ItemRef(f"{o}/{n}", k) for o, n, k in read(node, repo, bot_login)))


def upstream_states(
    refs: set[tuple[str, str, int]],
) -> tuple[dict[tuple[str, str, int], str], dict[tuple[str, str, int], str]]:
    """Each upstream issue's or pull request's state as ref_state reads it, and, for one
    that closed, when it closed: a person's hand-off counts only after its newest hold closed"""
    states, closes, _, _ = upstream_reads(refs)
    return states, closes


def upstream_reads(
    refs: set[Ref], labelled: frozenset[Ref] = frozenset()
) -> tuple[dict[Ref, str], dict[Ref, str], frozenset[Ref], frozenset[Ref]]:
    """upstream_states' answer, which of the refs GitHub gave as issues (issue_refs), and which
    of the ``labelled`` ones, the opportunities grouped requests name (#2054), carry the planned
    label: their labels are read in the same query, and no other ref's"""
    if not refs:
        return {}, {}, frozenset(), frozenset()
    ordered = sorted(refs)
    proc = gh_call.run(["gh", "api", "graphql", "-f", f"query={states_query(ordered, labelled)}"])
    data = json.loads(proc.stdout or "{}").get("data") or {}
    states, closes = read_states(data, ordered)
    return states, closes, issue_refs(data, ordered), planned_refs(data, ordered, labelled)


class StateReads:
    """#2923: model.ItemSource over GitHub's states of the items holds name, read with one
    states_query per read: each item's kind, whether it is open, when and how it closed, and,
    for one among ``labelled`` (a grouped request's opportunity, #2054), its labels; one GitHub
    gave no node for is Unread. It lists no repo and keeps nothing between reads"""

    def __init__(self, labelled: frozenset[Ref] = frozenset(), run: Callable[[list[str]], Any] | None = None) -> None:
        self._labelled = labelled
        self._run = run if run is not None else gh_call.run

    def read(
        self, refs: Sequence[model.ItemRef], *, max_age: dt.timedelta
    ) -> Mapping[model.ItemRef, model.Known | model.Unread]:
        ordered = sorted({ref_of(r) for r in refs})
        if not ordered:
            return {}
        labelled = frozenset(r for r in ordered if fold(r) in {fold(x) for x in self._labelled})
        proc = self._run(["gh", "api", "graphql", "-f", f"query={states_query(ordered, labelled)}"])
        at = dt.datetime.now(UTC)
        data = json.loads(proc.stdout or "{}").get("data") or {}
        found: dict[model.ItemRef, model.Known | model.Unread] = {}
        for i, ref in enumerate(ordered):
            item = model.ItemRef(f"{ref[0]}/{ref[1]}", ref[2])
            facts = state_facts(item, (data.get(f"r{i}") or {}).get("issueOrPullRequest") or {})
            found[item] = model.Unread(item, "GitHub gave no state for it") if facts is None else model.Known(facts, at)
        return found

    def listed_at(self, repo: str) -> dt.datetime | None:
        return None

    def forget(self, refs: Iterable[model.ItemRef]) -> None:
        return None


def state_facts(ref: model.ItemRef, node: Mapping[str, Any]) -> model.ItemFacts | None:
    """#2923: states_query's node of an item as its facts: its kind, whether it is open, when it
    closed and how, and the labels it was read with; None for no node, or one without a state"""
    kind = node.get("__typename")
    state = node.get("state")
    if kind not in ("Issue", "PullRequest") or state is None:
        return None
    closed = node.get("closedAt") if state != "OPEN" else None
    if kind == "Issue":
        reason = node.get("stateReason") if state == "CLOSED" else None
        return model.ItemFacts(
            ref,
            model.Kind.ISSUE,
            open=state == "OPEN",
            closed_at=closed,
            closed_as=None if not reason else model.Closed(reason),
            labels=node_labels(dict(node)),
        )
    how = {"MERGED": model.Closed.MERGED, "CLOSED": model.Closed.UNMERGED}.get(state)
    return model.ItemFacts(ref, model.Kind.PULL, open=state == "OPEN", closed_at=closed, closed_as=how)


def upstream_facts(
    refs: set[Ref], labelled: frozenset[Ref], source: model.ItemSource
) -> tuple[dict[Ref, str], dict[Ref, str], frozenset[Ref], frozenset[Ref]]:
    """#2923, S-158-6: upstream_reads' answer from each ref's facts read through the source: its
    state and close time (hold_state), whether it is an issue, and whether one among
    ``labelled`` carries the planned label; one the source couldn't read reads UNKNOWN"""
    if not refs:
        return {}, {}, frozenset(), frozenset()
    found = source.read([model.ItemRef(f"{o}/{n}", k) for o, n, k in sorted(refs)], max_age=CONTEXT_AGE)
    states: dict[Ref, str] = {}
    closes: dict[Ref, str] = {}
    issues: set[Ref] = set()
    planned: set[Ref] = set()
    for ref in sorted(refs):
        answer = found.get(model.ItemRef(f"{ref[0]}/{ref[1]}", ref[2]))
        if answer is None:
            raise ReleaseError(f"the item source answered nothing for {ref[0]}/{ref[1]}#{ref[2]}")
        if isinstance(answer, model.Unread):
            states[ref] = UNREAD_STATE[0]
            continue
        facts = answer.facts
        states[ref], closed = hold_state(facts)
        if facts.closed_at is not None:
            closes[ref] = facts.closed_at
        if facts.kind is model.Kind.ISSUE:
            issues.add(ref)
            if ref in labelled and model.LabelName(PLANNED_LABEL) in facts.labels:
                planned.add(ref)
    return states, closes, frozenset(issues), frozenset(planned)


def planned_refs(data: dict[str, Any], ordered: list[Ref], labelled: frozenset[Ref]) -> frozenset[Ref]:
    """#2054: the ``labelled`` refs states_query answered as issues carrying the planned label,
    an opportunity the maintainer accepted; one with no node, or no labels read, carries none"""
    found = set()
    for i, ref in enumerate(ordered):
        node = (data.get(f"r{i}") or {}).get("issueOrPullRequest") or {}
        names = loose_labels((node.get("labels") or {}).get("nodes") or [])
        if ref in labelled and node.get("__typename") == "Issue" and PLANNED_LABEL in names:
            found.add(ref)
    return frozenset(found)


def issue_refs(data: dict[str, Any], ordered: list[Ref]) -> frozenset[Ref]:
    """states_query's refs GitHub answered as issues: the holds `shipmill link` can record
    (#1645); a pull request, or one it gave no node for, is none"""
    return frozenset(
        ref
        for i, ref in enumerate(ordered)
        if ((data.get(f"r{i}") or {}).get("issueOrPullRequest") or {}).get("__typename") == "Issue"
    )


def states_query(ordered: list[Ref], labelled: frozenset[Ref] = frozenset()) -> str:
    """One query reading each ref's state, the i-th under alias r<i>, and the labels of an issue
    among ``labelled`` (#2054: whether a grouped request's opportunity closed planned)"""
    parts = []
    for i, ref in enumerate(ordered):
        o, n, k = ref
        labels = f" labels(first: {OPPORTUNITY_LABELS_READ}) {{ nodes {{ name }} }}" if ref in labelled else ""
        parts.append(
            f'r{i}: repository(owner: "{o}", name: "{n}") {{ issueOrPullRequest(number: {k}) '
            f"{{ __typename ... on Issue {{ state stateReason closedAt{labels} }}"
            " ... on PullRequest { state closedAt } } }"
        )
    return "{" + " ".join(parts) + "}"


def read_states(data: dict[str, Any], ordered: list[Ref]) -> tuple[dict[Ref, str], dict[Ref, str]]:
    """states_query's answer: each ref's state (UNKNOWN when no node came back) and when it closed"""
    states = {}
    closes = {}
    for i, ref in enumerate(ordered):
        node = (data.get(f"r{i}") or {}).get("issueOrPullRequest") or {}
        states[ref] = ref_state(node)
        if node.get("closedAt"):
            closes[ref] = str(node["closedAt"])
    return states, closes


def product_reads(states: dict[Ref, str], repo: tuple[str, str], home: str | None) -> list[Ref]:
    """The holds a component reads again through `shipmill gh --product` (spec 065): those on
    another repo's item that plain gh read no state for. None without --home, or with --home
    naming the checkout's own repo: there nothing changes (S-065-10)"""
    if home is None or home.lower() == "/".join(repo).lower():
        return []
    own = (repo[0].lower(), repo[1].lower())
    return sorted(r for r, state in states.items() if fold(r)[:2] != own and state == "UNKNOWN")


def product_states(
    refs: list[Ref], home: str, gh: Sequence[str], execute: Execute
) -> tuple[dict[Ref, str], dict[Ref, str]]:
    """The states of holds on other repos' items, read with the read token (spec 065, D-84):
    one `<gh> --product <repo> api graphql` per owner, its repo the home when the owner is the
    home's, else the owner's first repo among the refs. A read that fails (a non-zero exit
    without a GraphQL answer, such as `shipmill gh`'s exit 2 for a repo outside the product)
    leaves its holds UNKNOWN, as before (S-065-9), with one stderr note; a node GitHub doesn't
    return stays UNKNOWN too"""
    owners: dict[str, list[Ref]] = {}
    for ref in sorted(refs):
        owners.setdefault(ref[0].lower(), []).append(ref)
    states: dict[Ref, str] = {}
    closes: dict[Ref, str] = {}
    for owner, group in owners.items():
        via = home if owner == home.partition("/")[0].lower() else f"{group[0][0]}/{group[0][1]}"
        proc = execute([*gh, "--product", via, "api", "graphql", "-f", f"query={states_query(group)}"])
        try:
            response = json.loads(proc.stdout or "")
        except ValueError:
            response = None
        answered = isinstance(response, dict) and (proc.returncode == 0 or bool(response.get("errors")))
        if not answered or not isinstance(response, dict):
            said = (proc.stderr or "").strip().splitlines()
            sys.stderr.write(
                f"note: shipmill gh --product {via} exited {proc.returncode}"
                + (f": {said[0]}" if said else "")
                + f"; {len(group)} hold(s) of {owner} read unknown\n"
            )
            continue
        found, closed = read_states(response.get("data") or {}, group)
        states.update(found)
        closes.update(closed)
    return states, closes


def watch_module() -> ModuleType:
    """github-ship-watch's watch_state.py's logic, for how a skill script runs the CLI: the
    package's shipmill.state.watch (S-148-7), loading no file; imported when first asked, as it
    imports this module"""
    return importlib.import_module("shipmill.state.watch")


def retro_module() -> ModuleType:
    """retro.py's logic: the package's shipmill.scripts.retro (S-148-9), loading no file; a
    script loading retro.py's shim shares its names"""
    return importlib.import_module("shipmill.scripts.retro")


def gh_call_module() -> ModuleType:
    """gh_call.py's logic: the module registered as shipmill_gh_call, which is the package's
    shipmill.scripts.gh_call (S-148-4), loading no file"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    return gh_call_bridge.module()


gh_call = gh_call_module()


def capture(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    proc: subprocess.CompletedProcess[str] = gh_call.run(cmd)
    return proc


AHEAD_WORKERS = 8  # gh calls in flight at once: well under GitHub's limit on concurrent requests


def dig(value: Any, *keys: str) -> Any:
    """``value[k1][k2]...``, or None where a step isn't a dict holding the key"""
    for key in keys:
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def moment_or_none(text: Any) -> dt.datetime | None:
    """``timestamp`` that never fails: None for a time it would refuse"""
    if not isinstance(text, str):
        return None
    try:
        moment = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def ahead_key(cmd: list[str]) -> tuple[object, ...]:
    """A command's key among the started ones: a GraphQL call's variables in any order"""
    if cmd[:3] != ["gh", "api", "graphql"]:
        return tuple(cmd)
    rest = cmd[5:]  # graphql_cmd's flag and name=value pairs
    return (*cmd[:5], *sorted(zip(rest[0::2], rest[1::2], strict=True)))


class Ahead:
    """Calls started early on worker threads (#1469), whose answers the run takes in its own
    order, as an Execute: a command started ahead returns its started call's result, any other
    runs then. A worker only runs the command, so every error, stderr line, and exit code comes
    from the run's own reading of the answer, in the order it reads them; a call started ahead
    that the run never asks for changes nothing it prints"""

    def __init__(self, execute: Execute = capture, workers: int = AHEAD_WORKERS) -> None:
        self.execute = execute
        self.pool = thread_output.Pool(max_workers=workers)  # a worker writes into its run's capture (#2879)
        self.lock = threading.Lock()
        self.started: dict[tuple[object, ...], Future[subprocess.CompletedProcess[str]]] = {}

    def start(self, cmd: list[str], then: Callable[[subprocess.CompletedProcess[str]], None] | None = None) -> None:
        """Start ``cmd`` unless it is started; ``then`` reads its result on the worker, to start more"""

        def work() -> subprocess.CompletedProcess[str]:
            proc = self.execute(cmd)
            if then is not None:
                then(proc)
            return proc

        key = ahead_key(cmd)
        with self.lock:
            if key not in self.started:
                self.started[key] = self.pool.submit(work)

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        with self.lock:
            future = self.started.pop(ahead_key(cmd), None)
        return self.execute(cmd) if future is None else future.result()

    def graphql(self, query: str, variables: Variables) -> dict[str, Any]:
        """A Runner: gh_graphql through the calls started ahead"""
        return gh_graphql(query, variables, self)

    def start_graphql(self, query: str, variables: Variables) -> None:
        self.start(graphql_cmd(query, variables))

    def next_page(self, query: str, base: Variables, sizes: Sizes, issue: Any, field: str) -> None:
        """complete_refs' first call for an issue's connection, when its page says there is more"""
        info = dig(issue, field, "pageInfo")
        cursor = dig(info, "endCursor")
        if dig(info, "hasNextPage") is True and isinstance(cursor, str) and cursor:
            self.start_graphql(query, {**base, "number": issue["number"], "cursor": cursor, "size": sizes[query]})

    def newest_comments(self, base: Variables, sizes: Sizes, issue: Any) -> None:
        """issue_page's first call for an issue's comments, the newest"""
        self.start_graphql(COMMENTS_PAGE, {**base, "number": issue["number"], "size": sizes[COMMENTS_PAGE]})

    def follow_ups(self, base: Variables, sizes: Sizes, opened: Any, closed: Any, vetoable: Any, since: str) -> None:
        """Start the first follow-up call fetch_pages makes for each connection a page reports
        as capped, by the rules it reads them by: an open issue's comments, cross-references,
        and native relations, a closed issue's cross-references and comments since its close,
        and the closed decided issues' next page and comments"""
        for issue in numbered(opened):
            if len(dig(issue, "comments", "nodes") or ()) >= COMMENTS_CAP:
                self.newest_comments(base, sizes, issue)
            self.next_page(TIMELINE_PAGE, base, sizes, issue, "timelineItems")
            for field, query in NATIVE_PAGES.items():
                self.next_page(query, base, sizes, issue, field)
        for issue in numbered(closed):
            self.next_page(REFS_PAGE, base, sizes, issue, "refs")
            if closed_comments_due(issue):
                self.newest_comments(base, sizes, issue)
        for issue in numbered(dig(vetoable, "nodes")):
            if len(dig(issue, "comments", "nodes") or ()) >= COMMENTS_CAP:
                self.newest_comments(base, sizes, issue)
        cursor = dig(vetoable, "pageInfo", "endCursor")
        if dig(vetoable, "pageInfo", "hasNextPage") is True and isinstance(cursor, str) and cursor:
            self.start_graphql(VETOABLE_PAGE, {**base, "cursor": cursor, "since": since, "size": sizes[VETOABLE_PAGE]})


def numbered(nodes: Any) -> list[dict[str, Any]]:
    """The nodes of a page that are issues with a number, for the calls started ahead"""
    if not isinstance(nodes, list):
        return []
    return [n for n in nodes if isinstance(n, dict) and type(n.get("number")) is int]


def closed_comments_due(issue: dict[str, Any]) -> bool:
    """Whether complete_closed_comments reads a closed issue's comments again, read without
    failing: False where it would fail first, or on an answer of another shape"""
    labels = dig(issue, "labels", "nodes")
    if not isinstance(labels, list) or not all(isinstance(n, dict) and "name" in n for n in labels):
        return False
    if "stateReason" not in issue or not isinstance(issue.get("body"), (str, type(None))):
        return False
    if check_due(issue) or reading_due(issue):
        return True
    nodes = dig(issue, "comments", "nodes")
    events = dig(issue, "timelineItems", "nodes")
    if not isinstance(nodes, list) or len(nodes) < CLOSED_COMMENTS_CAP or not isinstance(events, list) or not events:
        return False
    newest, closed = moment_or_none(dig(nodes[0], "createdAt")), moment_or_none(dig(events[0], "createdAt"))
    return newest is not None and closed is not None and newest > closed


def product_gh(here: Path, execute: Execute = capture) -> tuple[list[str], Execute]:
    """`shipmill gh` as upstream_state.py runs it: `uvx shipmill==<the plugin's version>
    --repo <the checkout> gh` (spec 031), each call run once more with uv's index refreshed
    when uv found no such version (#597). A broken plugin.json, or no uvx, exits 2"""
    ws = watch_module()
    try:
        cli: list[str] = ws.shipmill_cli()
    except ws.Refused as refused:
        fail(str(refused).removeprefix("error: "))
    top = next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), here)

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        try:
            proc: subprocess.CompletedProcess[str] = ws.pinned(cmd, execute)
        except FileNotFoundError:
            fail("uvx is not on PATH: --home in a component reads its product's holds with `shipmill gh --product`")
        return proc

    return [*cli, "--repo", str(top), "gh"], run


def ref_state(node: dict[str, Any]) -> str:
    """An upstream issue's state (OPEN, CLOSED, and NOT_PLANNED for one closed as not
    planned: it holds nothing, but its work never landed), or a pull request's (OPEN,
    MERGED, and CLOSED_UNMERGED for one closed without merging, such as a refused spec PR:
    the issue reads SPEC_REFUSED until a newer triage comment decides again). GitHub
    numbers issues and PRs in one sequence, so owner/repo#N may be either"""
    state: str = node.get("state", "UNKNOWN")
    if node.get("__typename") == "Issue" and state == "CLOSED" and node.get("stateReason") == "NOT_PLANNED":
        return "NOT_PLANNED"
    if node.get("__typename") == "PullRequest" and state == "CLOSED":
        return "CLOSED_UNMERGED"
    return state


Ref = tuple[str, str, int]
# An issue's loop on a cycle (cycles), with the issue on it that breaks it, or None (spec 041)
Cycle = tuple[list[Ref], Ref | None]


def native_holds(issue: dict[str, Any]) -> dict[Ref, tuple[str, str, str | None]]:
    """The issues the forge says hold this one, each with its kind ("native" for one it
    is blocked by, "child" for a sub-issue, which wins when it is both), its state as
    ref_state reads it, and when it closed (None while open). An issue fetched without
    them (the forge refused them) has none"""
    holds: dict[Ref, tuple[str, str, str | None]] = {}
    for field, kind in (("blockedBy", "native"), ("subIssues", "child")):
        for node in (issue.get(field) or {}).get("nodes", []):
            owner, _, name = node["repository"]["nameWithOwner"].partition("/")
            ref = (owner, name, int(node["number"]))
            if kind == "child" or ref not in holds:
                holds[ref] = (kind, ref_state({**node, "__typename": "Issue"}), node.get("closedAt"))
    return holds


def relation_states(issue: dict[str, Any]) -> dict[model.ItemRef, tuple[str, str | None]]:
    """#2921: each item the forge relates to the issue (blocked by, sub-issue) with its state as
    ref_state reads it and when it closed, as the issue's read gave them: holds_facts' states"""
    native = native_holds(issue).items()
    return {model.ItemRef(f"{o}/{n}", k): (state, closed) for (o, n, k), (_, state, closed) in native}


HOLD_AGE = dt.timedelta(minutes=10)  # #2921: how old a hold's facts may be when the triage read reads its state
UNREAD_STATE = ("UNKNOWN", None)  # a hold whose facts couldn't be read, as ref_state reads a node with no state


def hold_state(facts: model.ItemFacts) -> tuple[str, str | None]:
    """#2921: a hold's state as ref_state reads its node (OPEN, CLOSED, NOT_PLANNED; a pull
    request's MERGED or CLOSED_UNMERGED), and when it closed, from its own facts. A closed pull
    request whose facts don't say whether it merged is refused"""
    if facts.open:
        return "OPEN", None
    if facts.kind is model.Kind.PULL:
        if facts.closed_as is None:
            raise ReleaseError(f"{facts.ref}: a closed pull request's facts don't say whether it merged")
        return ("MERGED" if facts.closed_as is model.Closed.MERGED else "CLOSED_UNMERGED"), facts.closed_at
    return ("NOT_PLANNED" if facts.closed_as is model.Closed.NOT_PLANNED else "CLOSED"), facts.closed_at


def relation_reads(
    facts: model.ItemFacts, source: model.ItemSource, max_age: dt.timedelta
) -> dict[model.ItemRef, tuple[str, str | None]]:
    """#2921, S-158-6: each item the forge relates to the issue (its blocked-by relations and
    sub-issues) with its state and close time, read from that item's own facts through the
    source; one the source couldn't read reads UNKNOWN, as ref_state reads a node without a
    state. holds_facts' ``relations``"""
    refs = list(dict.fromkeys((*facts.blocked_by, *facts.children)))
    found = source.read(refs, max_age=max_age)
    states: dict[model.ItemRef, tuple[str, str | None]] = {}
    for ref in refs:
        read = found.get(ref)
        if read is None:
            raise ReleaseError(f"{facts.ref}: the item source answered nothing for its relation {ref}")
        states[ref] = UNREAD_STATE if isinstance(read, model.Unread) else hold_state(read.facts)
    return states


def related_facts(node: Mapping[str, Any]) -> model.ItemFacts | None:
    """#2921: a blockedBy, subIssues or parent node's facts, an issue's: whether it is open, when
    it closed and how (its stateReason), and what else the node was read with (#2923): a
    sub-issue's title and whether its body has a ## Check, a parent's milestone; None for a node
    read without its state"""
    state = node.get("state")
    if state is None:
        return None
    ref = model.ItemRef(node["repository"]["nameWithOwner"], int(node["number"]))
    if state not in ("OPEN", "CLOSED"):
        raise ReleaseError(f"{ref}: an issue's state GitHub doesn't give: {state!r}")
    reason = node.get("stateReason") if state == "CLOSED" else None
    return model.ItemFacts(
        ref,
        model.Kind.ISSUE,
        open=state == "OPEN",
        closed_at=node.get("closedAt") if state == "CLOSED" else None,
        closed_as=None if not reason else model.Closed(reason),
        title=None if node.get("title") is None else str(node["title"]),
        check="body" in node and has_check(node, None),  # a sub-issue's body by its item pair alone
        milestone=(node.get("milestone") or {}).get("title"),
    )


class RelationNodes:
    """#2921: model.ItemSource over the forge relations one issue's read gave (blockedBy,
    subIssues): each related item's facts as that read gave them, read at ``read_at``, which is
    no older than any max_age the triage read asks, since they are its own read. An item it
    holds no node for, or a node read without its state, is Unread; it lists no repo"""

    def __init__(self, issue: Mapping[str, Any], read_at: dt.datetime) -> None:
        self._read_at = read_at
        self._known: dict[model.ItemRef, model.ItemFacts | None] = {}
        for field in NATIVE_FIELDS:
            for node in (issue.get(field) or {}).get("nodes", []):
                ref = model.ItemRef(node["repository"]["nameWithOwner"], int(node["number"]))
                self._known.setdefault(ref, related_facts(node))

    def read(
        self, refs: Sequence[model.ItemRef], *, max_age: dt.timedelta
    ) -> Mapping[model.ItemRef, model.Known | model.Unread]:
        found: dict[model.ItemRef, model.Known | model.Unread] = {}
        for ref in refs:
            facts = self._known.get(ref)
            if facts is None:
                why = "the issue's read gave no state for it" if ref in self._known else "no relation of the issue"
                found[ref] = model.Unread(ref, why)
            else:
                found[ref] = model.Known(facts, self._read_at)
        return found

    def listed_at(self, repo: str) -> dt.datetime | None:
        return None

    def forget(self, refs: Iterable[model.ItemRef]) -> None:
        for ref in refs:
            self._known.pop(ref, None)


@dataclass(frozen=True)
class Holds:
    """#2921: an issue's holds as classify_open reads them: the items its Depends on lines name
    (body), those a trusted comment's waits-on pair or reading holds names with its index (named), the
    forge's relations with each one's kind, state and close time (native), the unfilled
    placeholders' keys, the malformed Depends on lines' numbers, and the holds the agent's
    newest word names (spoken), which HOLD_UNLINKED reads"""

    body: list[Ref]
    named: dict[Ref, int]
    native: dict[Ref, tuple[str, str, str | None]]
    unfilled: list[str]
    malformed: list[int]
    spoken: list[Ref]


def holds_text(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> Holds:
    """Holds from an issue's node, its body's and comments' text: holds_facts' reading of the
    issue's facts gives the same (tests/test_s158_triage_holds.py)"""
    return Holds(
        recorded_depends(issue, repo, bot_login),
        trusted_holds(issue, repo, bot_login),
        native_holds(issue),
        [],
        [],
        agent_holds(issue, repo, bot_login),
    )


def ref_of(ref: model.ItemRef) -> Ref:
    """An item reference as the triage read spells one, (owner, name, number)"""
    owner, name = ref.repo.split("/")
    return owner, name, ref.number


def holds_facts(
    facts: model.ItemFacts, bot_login: str | None, relations: Mapping[model.ItemRef, tuple[str, str | None]]
) -> Holds:
    """#2921, S-158-6: Holds from an issue's facts, reading no text: its Depends on lines'
    references, malformed lines and placeholders, each trusted remark's holds (D-16, #2478), the
    agent's newest word's (remark_holds), and its blocked-by relations and sub-issues, a
    sub-issue winning when both, each with its state and close time from ``relations``"""
    named: dict[Ref, int] = {}
    for i, remark in enumerate(facts.comments):
        if trusted(remark.author.login, remark.author.association.value, bot_login):
            named.update((ref_of(r), i) for r in remark.holds)
    native: dict[Ref, tuple[str, str, str | None]] = {}
    for kind, refs in (("native", facts.blocked_by), ("child", facts.children)):
        for ref in refs:
            if ref not in relations:
                raise ReleaseError(f"{facts.ref}: no state was read for its relation {ref}")
            if kind == "child" or ref_of(ref) not in native:
                native[ref_of(ref)] = (kind, *relations[ref])
    return Holds(
        [ref_of(r) for r in facts.depends.refs],
        named,
        native,
        list(facts.depends.unfilled),
        list(facts.depends.malformed),
        remark_holds(facts.comments, bot_login),
    )


def remark_holds(remarks: Sequence[model.Remark], bot_login: str | None) -> list[Ref]:
    """agent_holds over remarks: the holds of the newest trusted remark with the agent marker,
    or by the --bot-login, that is no status comment, question, relay or readings comment"""
    agents = [
        r
        for r in remarks
        if (r.agent or (bot_login is not None and same_login(r.author.login, bot_login)))
        and trusted(r.author.login, r.author.association.value, bot_login)
        and r.mark not in (model.CommentMark.STATUS, model.CommentMark.QUESTION, model.CommentMark.RELAY)
        and not any(m.kind == model.READINGS_KIND for m in r.marks)
    ]
    return [ref_of(r) for r in agents[-1].holds] if agents else []


def fold(ref: Ref) -> Ref:
    """GitHub owner and repo names ignore case: O/R#3 and o/r#3 are one issue"""
    return (ref[0].lower(), ref[1].lower(), ref[2])


def shortest_loop(graph: dict[Ref, list[Ref]], node: Ref) -> list[Ref] | None:
    """The shortest loop through node in graph (each issue's open holds, as folded refs, spec
    041), rotated to start at its least ref, ties broken by the least sequence: the loop's
    refs without the first repeated, or None when node is on no loop. A ref is on a shortest
    loop through node exactly when it is i steps from node and the loop's length less i steps
    back to it. The least loop starts at the least such ref, and is the least shortest path
    from it to node, then the least from node back to it: each walked by taking the least
    next ref one step nearer the end. That is linear per step, where enumerating every
    shortest loop grows exponentially on a dense backlog"""
    back = reverse(graph)
    ahead, behind = distances(graph, node), distances(back, node)
    lengths = [ahead[ref] + 1 for ref in back.get(node, []) if ref in ahead]
    if not lengths:
        return None
    size = min(lengths)
    first = min([node, *(ref for ref, step in ahead.items() if step + behind.get(ref, size) == size and step)])

    def walk(start: Ref, near: dict[Ref, int], steps: int) -> list[Ref]:
        path = [start]
        for left in range(steps - 1, 0, -1):
            path.append(min(ref for ref in graph.get(path[-1], []) if near.get(ref) == left))
        return path

    if first == node:
        return walk(node, behind, size)
    return walk(first, behind, behind[first]) + walk(node, distances(back, first), ahead[first])


def reverse(graph: dict[Ref, list[Ref]]) -> dict[Ref, list[Ref]]:
    """graph with every edge turned round"""
    back: dict[Ref, list[Ref]] = {}
    for ref, holds in graph.items():
        for hold in holds:
            back.setdefault(hold, []).append(ref)
    return back


def distances(graph: dict[Ref, list[Ref]], start: Ref) -> dict[Ref, int]:
    """Each ref graph reaches from start, with the fewest steps it takes"""
    found = {start: 0}
    queue = [start]
    for ref in queue:
        for hold in graph.get(ref, []):
            if hold not in found:
                found[hold] = found[ref] + 1
                queue.append(hold)
    return found


def cycles(
    issues: list[dict[str, Any]], repo: tuple[str, str], marker: str, skipped: set[int], bot_login: str | None
) -> dict[int, list[Ref]]:
    """Each open issue of the repo on a cycle (spec 041), by number, with its loop as
    shortest_loop reads it, each issue in the repo's spelling and the first repeated at the
    end. The links are the holds triage reads, in one graph and with no extra query: an open
    issue's, once triaged or a person's item, on its Depends on lines (a malformed one's
    included) and the forge's blockedBy and sub-issues, kept to the repo's open issues. A
    ``skipped`` issue (read as UNTRUSTED) has none, so no loop runs through one. A comment's
    waits-on pair or reading is no link, as chains.py reads none"""
    return loops_of(
        {int(issue["number"]): cycle_links(issue, repo, marker, bot_login) for issue in issues}, repo, skipped
    )


def cycle_links(issue: dict[str, Any], repo: tuple[str, str], marker: str, bot_login: str | None) -> list[Ref] | None:
    """An issue's links as cycles reads them from its node: its body's reading's depends
    (item_depends) and the forge's relations; None for one neither triaged nor a person's item,
    which has none"""
    triaged = any(verdict_marks.is_verdict(c["body"]) for c in issue["comments"]["nodes"])
    if not (triaged or person_item(issue)):
        return None
    return [*item_depends(issue, repo, bot_login), *native_holds(issue)]


def cycle_facts(facts: model.ItemFacts) -> list[Ref] | None:
    """#2923, S-158-6: cycle_links from an issue's facts, reading no text: triaged is a triage
    remark, a person's item its labels' roles"""
    triaged = any(r.mark is model.CommentMark.TRIAGE for r in facts.comments)
    if not (triaged or label_roles(facts.labels)):
        return None
    return [ref_of(r) for r in (*facts.depends.refs, *facts.blocked_by, *facts.children)]


def loops_of(links: Mapping[int, list[Ref] | None], repo: tuple[str, str], skipped: set[int]) -> dict[int, list[Ref]]:
    """cycles over each open issue's links (None for one with none), kept to the repo's open
    issues; a ``skipped`` issue has none"""
    home = fold((*repo, 0))[:2]
    numbers = set(links)
    graph: dict[Ref, list[Ref]] = {}
    for number, linked in links.items():
        if number in skipped or linked is None:
            continue
        holds = {fold(ref) for ref in linked}
        graph[(*home, number)] = sorted(r for r in holds if r[:2] == home and r[2] in numbers and r[2] != number)
    found: dict[int, list[Ref]] = {}
    for key in graph:
        loop = shortest_loop(graph, key)
        if loop is not None:
            found[key[2]] = [(*repo, ref[2]) for ref in [*loop, loop[0]]]
    return found


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time; tagger dates carry an offset, comment dates a "Z", which
    fromisoformat rejects before Python 3.11"""
    try:
        moment = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        sys.stderr.write(f"error: gh returned a time without a timezone or not ISO 8601: {text!r}\n")
        raise SystemExit(2)
    return moment


def latest_stable(tags: list[dict[str, Any]], pattern: re.Pattern[str] = STABLE) -> tuple[dt.datetime, str] | None:
    stable = []
    for t in tags:
        target = t["target"] or {}
        date = (target.get("tagger") or {}).get("date") or target.get("committedDate")
        if date and pattern.match(t["name"]):
            stable.append((timestamp(date), t["name"]))
    return max(stable) if stable else None


# A postpone comment's line naming the paths its decision depends on (spec 061):
# Revisit on: `src/shipmill/gate.py`, `skills/github-ship-watch/**`
REVISIT_LINE = re.compile(r"^[ \t]*Revisit on:(?P<paths>.*)$")
REVISIT_PATHS = re.compile(r"[ \t]*`[^`]+`(?:[ \t]*,[ \t]*`[^`]+`)*[ \t]*")
BACKTICKED = re.compile(r"`([^`]+)`")
UNREADABLE_CUT = 100  # the unreadable line, as its note quotes it
COMPARE_PAGE = 100  # per_page of GitHub's compare
COMPARE_FILES_CAP = 300  # GitHub's compare lists at most this many changed files


def revisit_line(body: str) -> tuple[list[str] | None, str] | None:
    """The paths a triage comment's ``Revisit on:`` lines name, outside a ``` or ~~~ fence,
    with the first line, or None with no such line. A line that isn't backticked paths
    separated by commas reads unreadable: (None, that line)"""
    paths: list[str] = []
    first = ""
    fenced = False
    for line in body.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        found = None if fenced else REVISIT_LINE.match(line)
        if found is None:
            continue
        first = first or line.strip()
        if not REVISIT_PATHS.fullmatch(found["paths"]):
            return None, line.strip()
        paths += [p for p in BACKTICKED.findall(found["paths"]) if p not in paths]
    return (paths, first) if first else None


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


def glob_match(path: str, filename: str) -> bool:
    return glob_regex(path).fullmatch(filename) is not None


# Spec 111: the direction's paths a postpone names, read by time against the default branch
DIRECTION_PATHS = ("docs/product.md", "docs/product/**")
# The default branch's newest commit changing each direction path; GitHub's history path
# takes a directory, so "docs/product" is any file under it
DIRECTION_HISTORY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef {
      target {
        ... on Commit {
          file: history(first: 1, path: "docs/product.md") { nodes { oid committedDate } }
          folder: history(first: 1, path: "docs/product") { nodes { oid committedDate } }
        }
      }
    }
  }
}
"""


class DirectionHistory:
    """The default branch's newest commit changing docs/product.md or a file under
    docs/product/ (spec 111), read with one GraphQL query the first time it is asked for and
    never again in the run (D-58)"""

    def __init__(self, owner: str, name: str, run: Runner = gh_graphql) -> None:
        self.owner = owner
        self.name = name
        self.run = run
        self.read = False
        self.commit: tuple[dt.datetime, str] | None = None

    def start(self, ahead: Ahead) -> None:
        """#2287: start the history's one query on ``ahead``'s threads; newest reads it, through
        a runner on ``ahead``, where the serial run read it"""
        ahead.start_graphql(DIRECTION_HISTORY, {"owner": self.owner, "name": self.name})

    def newest(self) -> tuple[dt.datetime, str] | None:
        """The newest direction commit's time and oid, or None when no commit changed either path"""
        if not self.read:
            self.commit = self.query()
            self.read = True
        return self.commit

    def query(self) -> tuple[dt.datetime, str] | None:
        variables: Variables = {"owner": self.owner, "name": self.name}
        try:
            data = repository(self.run, DIRECTION_HISTORY, variables)
        except ResourceLimitsExceeded:
            fail(f"{self.owner}/{self.name}: GitHub's resource limits rejected the direction's history")
        if "defaultBranchRef" not in data:
            fail(f"{self.owner}/{self.name}: the direction's history answered no defaultBranchRef")
        ref = data["defaultBranchRef"]
        if ref is None:  # a repository with no default branch has no direction commit
            return None
        target = dig(ref, "target")
        found: list[tuple[dt.datetime, str]] = []
        for alias in ("file", "folder"):
            nodes = dig(target, alias, "nodes")
            if not isinstance(nodes, list):
                fail(f"{self.owner}/{self.name}: the direction's history answered no {alias} history")
            for node in nodes:
                oid, date = dig(node, "oid"), dig(node, "committedDate")
                if not isinstance(oid, str) or not oid or not isinstance(date, str):
                    fail(f"{self.owner}/{self.name}: the direction's history answered a commit without oid or date")
                found.append((timestamp(date), oid))
        return max(found) if found else None


def direction_changed(triaged: list[dict[str, Any]], direction: DirectionHistory, bot_login: str | None) -> str | None:
    """The short oid of the default branch's newest direction commit when it is newer than
    the newest trusted triage comment (D-16) and that comment's ``Revisit on:`` line names a
    direction path; None otherwise, the history then read only when such a line names one"""
    return direction_rule(verdicts_seen(triaged, bot_login), direction)


def direction_rule(verdicts: Sequence[VerdictSeen], direction: DirectionHistory) -> str | None:
    """direction_changed over the triage comments as VerdictSeen reads them"""
    trusted = [v for v in verdicts if v.trusted]
    if not trusted:
        return None
    recorded = trusted[-1].verdict.revisit
    if recorded is None or not recorded.readable or not any(p in DIRECTION_PATHS for p in recorded.paths):
        return None
    commit = direction.newest()
    if commit is None or not commit[0] > trusted[-1].at:
        return None
    return commit[1][:7]


@dataclass(frozen=True)
class VerdictSeen:
    """#2921: one triage comment as the postponed, REVISIT and verdict rules read it, from its
    text (verdicts_seen) or its remark (remark_verdicts) alike: its time, whether its author is
    trusted (D-16), and what it says (model.TriageVerdict: implement, plan, Revisit on lines)"""

    at: dt.datetime
    trusted: bool
    verdict: model.TriageVerdict


def verdict_facts(body: str, marker: str, repo: tuple[str, str] | None = None) -> model.TriageVerdict:
    """A triage comment's verdict as facts, with no text: its word, whether it says implement
    (classify_open's NEEDS_PR), the goals its Serves: names, whether it is product intake's plan
    verdict (S-028-14), and its Revisit on lines (spec 061). #2924: the goals its first line's
    Serves: names and the non-goal its first line's Won't fix hits, as direction_gone reads
    them (spec 111), and the items of ``repo`` its `grouped into` names, as grouped_opportunity
    reads them (#2054); none without ``repo``"""
    serves = VERDICT_SERVES.search(body)
    goals = () if serves is None else tuple(model.GoalRef.parse(g) for g in GOAL_IDS.findall(serves[1]))
    implement = re.search(r"\bimplement\b", body, re.IGNORECASE) is not None
    plan = body.lstrip()[len(marker) :].lstrip().lower().startswith(PLAN_VERDICT)
    recorded = revisit_line(body)
    revisit = None if recorded is None else model.RevisitLine(tuple(recorded[0] or ()), recorded[0] is not None)
    lead = VERDICT_SERVES.search(first_line(body))
    leads = () if lead is None else tuple(model.GoalRef.parse(g) for g in GOAL_IDS.findall(lead[1]))
    grouped = (
        ()
        if repo is None
        else tuple(
            model.ItemRef("/".join(repo), int(m["num"]))
            for m in GROUPED_INTO.finditer(body)
            if int(m["num"]) > 0
            and (m["owner"] is None or f"{m['owner']}/{m['name']}".lower() == "/".join(repo).lower())
        )
    )
    return model.TriageVerdict(
        verdict_word(body, marker),
        implement,
        tuple(dict.fromkeys(goals)),
        plan,
        revisit,
        tuple(dict.fromkeys(leads)),
        declined_on(body, marker),
        tuple(dict.fromkeys(grouped)),
    )


def verdicts_seen(triaged: list[dict[str, Any]], bot_login: str | None, marker: str = "Triage:") -> list[VerdictSeen]:
    """The triage comments, oldest first, as VerdictSeen reads their verdict markers (spec 160);
    their `grouped` items, which these rules don't read, are read against a placeholder repo"""
    return [
        VerdictSeen(timestamp(c["createdAt"]), by_trusted(c, bot_login), marker_verdict(c["body"], verdict_marks.REPO))
        for c in triaged
        if verdict_marks.is_verdict(c["body"])
    ]


def marker_verdict(body: str, repo: str) -> model.TriageVerdict:
    """A triage comment's verdict marker as the cache holds it (spec 160 part 3c), read through
    `verdicts`; a comment no verdict pair opens is refused, so a caller asks is_verdict first"""
    found = verdict_marks.read(body, repo)
    if found is None:
        raise ReleaseError("a triage comment's verdict is read from the verdict pair that opens it, and none does")
    return found.facts()


def remark_verdicts(remarks: Sequence[model.Remark], bot_login: str | None) -> list[VerdictSeen]:
    """verdicts_seen over remarks, reading no text"""
    return [
        VerdictSeen(r.at, trusted(r.author.login, r.author.association.value, bot_login), r.verdict)
        for r in remarks
        if r.mark is model.CommentMark.TRIAGE and r.verdict is not None
    ]


@dataclass(frozen=True)
class Checks:
    """#2921: what classify_open reads of an issue's ## Check, check markers and triage verdicts:
    whether its body has a ## Check section (spec 042), each comment as the ## Check rules read
    it (CheckSeen), and each triage comment as the postponed, REVISIT and verdict rules read it
    (VerdictSeen), oldest first"""

    checked: bool
    seen: tuple[CheckSeen, ...]
    verdicts: tuple[VerdictSeen, ...]


def checks_text(issue: dict[str, Any], marker: str, bot_login: str | None) -> Checks:
    """Checks from an issue's node, its body's and comments' text: checks_facts' reading of the
    issue's facts gives the same (tests/test_s158_triage_checks.py)"""
    comments = issue["comments"]["nodes"]
    return Checks(
        has_check(issue, bot_login),
        tuple(check_seen(comments, bot_login)),
        tuple(verdicts_seen([c for c in comments if verdict_marks.is_verdict(c["body"])], bot_login, marker)),
    )


def checks_facts(facts: model.ItemFacts, bot_login: str | None) -> Checks:
    """#2921, S-158-6: Checks from an issue's facts, reading no text"""
    return Checks(
        facts.check, tuple(remark_checks(facts.comments, bot_login)), tuple(remark_verdicts(facts.comments, bot_login))
    )


# Spec 111: the ids a verdict names, compared with the direction as it is. A verdict line's
# goals, as pr_gate.py's _VERDICT_GOALS reads them; a product home's `<owner/home> G-n` is no match
VERDICT_SERVES = re.compile(r"\bServes:\s*(G-[1-9][0-9]*(?:\s*,\s*G-[1-9][0-9]*)*)")
GOAL_IDS = re.compile(r"G-[1-9][0-9]*")
NON_GOAL_ID = re.compile(r"N-[1-9][0-9]*")
# A Won't fix (non-goal) past the marker, comments.md's `**won't fix**: it hits N-n, "..."`
WONT_FIX_HITS = re.compile(r"\*\*won['’]t fix\*\*:[ \t]*it hits (N-[1-9][0-9]*)(?![\w-])")
GOAL_STATES = ("met", "dropped")  # spec 106: a goal's state in `product show --json`, or null
DROPPED = "dropped"
# The states a verdict naming an id the direction no longer lists reads REVISIT over; every
# other stands (S-111-6), as does product intake's own verdict on its proposal
DIRECTION_REVISITED = frozenset({"NEEDS_PR", "UNBLOCKED", "TRIAGED", "POSTPONED"})
INTAKE_VERDICTS = ("opportunity", "plan")
# Spec 111: the closed requests a Won't fix (non-goal) declined, one search per run
DECLINED_SEARCH = 'repo:{repo} is:issue is:closed reason:"not planned" "it hits"'
DECLINED_FIRST = 100
DECLINED_QUERY = f"""
query($q: String!) {{
  search(query: $q, type: ISSUE, first: {DECLINED_FIRST}) {{
    nodes {{
      ... on Issue {{
        number title state stateReason {AUTHOR}
        comments(last: {COMMENTS_CAP}) {{ nodes {{ {COMMENT} }} }}
      }}
    }}
  }}
}}
"""
DECLINE_RECHECK = "DECLINE_RECHECK"


def product_show(execute: Execute = capture) -> Callable[[], str]:
    """The direction of the checkout in the current directory, as `uvx shipmill==<the plugin's
    version> product show --json --local` prints it (spec 111, as intake_state.py --plans reads
    its goals): --local, so a component reads only its own ids (spec 071). Run once more with
    uv's index refreshed when uv found no such version (#597); no uvx, a broken plugin.json, or
    a failed run exits 2"""

    def read() -> str:
        ws = watch_module()
        try:
            cli: list[str] = ws.shipmill_cli()
        except ws.Refused as refused:
            fail(str(refused).removeprefix("error: "))
        cmd = [*cli, "product", "show", "--json", "--local"]
        try:
            proc: subprocess.CompletedProcess[str] = ws.pinned(cmd, execute)
        except FileNotFoundError:
            fail("uvx is not on PATH: a checkout with docs/product.md reads its direction with `shipmill product show`")
        if proc.returncode != 0:
            fail(f"shipmill product show failed with exit {proc.returncode}: {proc.stderr.strip()}")
        return proc.stdout

    return read


def direction_ids(text: str) -> tuple[dict[str, str | None], frozenset[str]]:
    """`shipmill product show --json`'s goals, each id with its state (spec 106: met, dropped,
    or null, absent read as null), and its non-goal ids, strictly"""
    try:
        record = json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"shipmill product show printed no JSON: {exc}")
    if not isinstance(record, dict):
        fail("shipmill product show --json printed no object")
    for key in ("goals", "non_goals"):
        if not isinstance(record.get(key), list):
            fail(f"shipmill product show --json printed no `{key}` list")
    goals: dict[str, str | None] = {}
    for entry in record["goals"]:
        ident = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(ident, str) or GOAL_IDS.fullmatch(ident) is None:
            fail(f"shipmill product show --json listed a goal without a G-n id: {entry!r}")
        state = entry.get("state")
        if state is not None and state not in GOAL_STATES:
            fail(f"shipmill product show --json listed a goal whose state isn't met, dropped, or null: {entry!r}")
        goals[ident] = state
    non_goals: set[str] = set()
    for entry in record["non_goals"]:
        ident = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(ident, str) or NON_GOAL_ID.fullmatch(ident) is None:
            fail(f"shipmill product show --json listed a non-goal without an N-n id: {entry!r}")
        non_goals.add(ident)
    return goals, frozenset(non_goals)


class DirectionIds:
    """The direction's goal and non-goal ids (spec 111), read with ``read`` (product_show) the
    first time a verdict names one and never again in the run"""

    def __init__(self, read: Callable[[], str]) -> None:
        self.read = read
        self.found: tuple[dict[str, str | None], frozenset[str]] | None = None

    def ids(self) -> tuple[dict[str, str | None], frozenset[str]]:
        if self.found is None:
            self.found = direction_ids(self.read())
        return self.found

    def goal_gone(self, goal: str) -> str | None:
        """The note of a verdict serving ``goal`` when the direction no longer lists it or
        records it as dropped; None while it is listed, met included"""
        goals = self.ids()[0]
        if goal not in goals:
            return f"serves {goal}, which the direction no longer lists"
        if goals[goal] == DROPPED:
            return f"serves {goal}, which the direction records as dropped"
        return None

    def non_goal_gone(self, non_goal: str) -> bool:
        return non_goal not in self.ids()[1]


def trusted_verdict(comments: list[dict[str, Any]], marker: str, bot_login: str | None) -> str | None:
    """The newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the --bot-login
    (D-16), its body; None without one"""
    found = [c["body"] for c in comments if verdict_marks.is_verdict(c["body"]) and by_trusted(c, bot_login)]
    return found[-1] if found else None


def declined_on(body: str, marker: str) -> str | None:
    """The non-goal a Won't fix (non-goal) verdict hits, `<marker> **won't fix**: it hits N-n`
    on its first line; None for any other verdict, or a product home's `<owner/home> N-n`"""
    hit = WONT_FIX_HITS.match(first_line(body)[len(marker) :].lstrip())
    return hit.group(1) if hit else None


def direction_gone(
    comments: list[dict[str, Any]], marker: str, bot_login: str | None, direction: DirectionIds
) -> str | None:
    """Spec 111: why an open issue's newest trusted verdict names an id the direction no longer
    lists, the first goal of its `Serves:` no longer listed or dropped, or the non-goal its
    Won't fix hits no longer listed; None otherwise, and for product intake's own verdict, a
    `plan` or an `opportunity`. The direction is read only when the verdict names an id"""
    body = trusted_verdict(comments, marker, bot_login)
    verdict = None if body is None else verdict_marks.read(body, verdict_marks.REPO)
    if verdict is None or verdict.word in INTAKE_VERDICTS:
        return None
    if verdict.lead:
        for goal in verdict.lead:
            gone = direction.goal_gone(goal.goal)
            if gone is not None:
                return gone
        return None
    hit = verdict.hits
    if hit is not None and direction.non_goal_gone(hit):
        return f"hits {hit}, which the direction no longer lists"
    return None


def direction_revisit(
    issue: dict[str, Any],
    state: tuple[str, str],
    marker: str,
    bot_login: str | None,
    direction: DirectionIds | None,
) -> tuple[str, str]:
    """An open issue's state with spec 111's reading of its verdict's ids: REVISIT, noted
    direction_gone's way, over NEEDS_PR, UNBLOCKED, TRIAGED, or POSTPONED; every other state, and
    every state without ``direction``, as given"""
    if direction is None or state[0] not in DIRECTION_REVISITED:
        return state
    gone = direction_gone(issue["comments"]["nodes"], marker, bot_login, direction)
    return state if gone is None else ("REVISIT", gone)


def declined_rows(
    repo: str,
    marker: str,
    bot_login: str | None,
    direction: DirectionIds,
    trusted_only: bool = False,
    run: Runner = gh_graphql,
) -> list[dict[str, Any]]:
    """Spec 111's DECLINE_RECHECK lines: each closed issue, closed as not planned, whose newest
    trusted triage comment (D-16) is a Won't fix (non-goal) hitting an N-n the direction no
    longer lists, noted `N-n is no longer a non-goal`. Found with one search of at most 100
    issues; with ``trusted_only``, one whose author isn't trusted reads nothing (D-16)"""
    response = run(DECLINED_QUERY, {"q": DECLINED_SEARCH.format(repo=repo)})
    if resource_limited(response):
        fail(f"{repo}: GitHub's resource limits rejected the declined requests' search")
    if response.get("errors"):
        fail(f"GitHub GraphQL errors: {json.dumps(response['errors'])}")
    nodes = dig(response, "data", "search", "nodes")
    if not isinstance(nodes, list):
        fail(f"{repo}: the declined requests' search answered no nodes")
    rows: list[dict[str, Any]] = []
    for issue in nodes:
        number, title, comments = dig(issue, "number"), dig(issue, "title"), dig(issue, "comments", "nodes")
        if type(number) is not int or not isinstance(title, str) or not isinstance(comments, list):
            fail(f"{repo}: the declined requests' search answered an issue without number, title, or comments")
        if issue.get("state") != "CLOSED" or issue.get("stateReason") != "NOT_PLANNED":
            continue
        author, association = login(issue.get("author")), str(issue.get("authorAssociation") or "NONE")
        if trusted_only and not trusted(author, association, bot_login):
            continue
        body = trusted_verdict(comments, marker, bot_login)
        verdict = None if body is None else verdict_marks.read(body, verdict_marks.REPO)
        hit = None if verdict is None else verdict.hits
        if hit is not None and direction.non_goal_gone(hit):
            rows.append(
                {"number": number, "state": DECLINE_RECHECK, "title": title, "note": f"{hit} is no longer a non-goal"}
            )
    return rows


class Revisits:
    """What a postponed issue's ``Revisit on:`` line is read against (spec 061): the newest
    stable tag created before its comment, paging back through older tags only when none is in
    hand, and the files changed from that tag to the newest stable one, one compare per base
    tag in a run, whatever the number of issues that share it"""

    def __init__(
        self,
        owner: str,
        name: str,
        tags: dict[str, Any],
        pattern: re.Pattern[str] = STABLE,
        run: Runner = gh_graphql,
        execute: Execute = capture,
        direction: DirectionHistory | None = None,
    ) -> None:
        self.owner = owner
        self.name = name
        # Spec 111: with it, a line's direction paths are read by time, not by the tags
        self.direction = direction
        self.tags = tags  # the first query's tags connection, oldest first; paged further back here
        self.pattern = pattern
        self.run = run
        self.execute = execute
        self.sizes = dict(SIZES)
        self.seen: set[str] = set()
        self.compares: dict[tuple[str, str], list[str] | None] = {}

    def tagged(self, paths: list[str]) -> list[str]:
        """The paths read against the tags: all of them, or with ``direction`` those other
        than the direction's (spec 111)"""
        return paths if self.direction is None else [p for p in paths if p not in DIRECTION_PATHS]

    def base(self, moment: dt.datetime) -> str | None:
        """The newest stable tag created before ``moment``, or None when there is none"""
        while True:
            before = latest_stable([t for t in self.tags["nodes"] if tag_date(t, moment)], self.pattern)
            if before is not None or not self.tags["pageInfo"]["hasPreviousPage"]:
                return None if before is None else before[1]
            cursor = advance(self.tags["pageInfo"]["startCursor"], self.seen, "tags")
            variables: Variables = {"owner": self.owner, "name": self.name, "cursor": cursor}
            page = sized(self.run, TAGS_PAGE, variables, self.sizes, "older tags")["tags"]
            self.tags["nodes"] = page["nodes"] + self.tags["nodes"]
            self.tags["pageInfo"] = page["pageInfo"]

    def changed(self, base: str, newest: str) -> list[str] | None:
        """The files changed from ``base`` to ``newest``, a renamed file under both names, or
        None when GitHub's compare can't list every one (it lists at most 300)"""
        key = (base, newest)
        if key not in self.compares:
            self.compares[key] = self.compare(base, newest)
        return self.compares[key]

    def compare_url(self, base: str, newest: str, page: int) -> str:
        where = f"{quote(base, safe='')}...{quote(newest, safe='')}"
        return f"repos/{self.owner}/{self.name}/compare/{where}?per_page={COMPARE_PAGE}&page={page}"

    def compare(self, base: str, newest: str) -> list[str] | None:
        files: list[str] = []
        listed = 0
        page = 1
        while True:
            url = self.compare_url(base, newest, page)
            proc = self.execute(["gh", "api", url])
            if proc.returncode != 0:
                sys.stderr.write(proc.stderr)
                fail(f"gh api {url} exited {proc.returncode}")
            try:
                answer = json.loads(proc.stdout)
            except ValueError:
                answer = None
            nodes = answer.get("files", []) if isinstance(answer, dict) else None
            if not isinstance(nodes, list) or not all(isinstance(f, dict) and f.get("filename") for f in nodes):
                fail(f"gh api {url} answered no compare with a list of files")
            listed += len(nodes)
            for f in nodes:
                files += [str(f["filename"])] + ([str(f["previous_filename"])] if f.get("previous_filename") else [])
            if listed >= COMPARE_FILES_CAP:
                return None
            # GitHub lists the files on the first page; a full page may still have more after it
            if len(nodes) < COMPARE_PAGE:
                return files
            page += 1

    def start(
        self, ahead: Ahead, issues: list[dict[str, Any]], marker: str, postponed: str, bot_login: str | None = None
    ) -> None:
        """Start, on ``ahead``'s threads, the compares postponed_state is likely to read (#1469):
        each postponed issue's whose newest triage comment has a readable ``Revisit on:`` line
        and is older than the newest stable tag, from the newest stable tag in hand before it.
        #2287: an issue whose base tag needs older tags paged starts their first page, and its
        compare once that page is in hand; and with ``direction``, a newest trusted triage
        comment whose line names a direction path starts the direction's history. Read without
        failing: an issue whose answer postponed_state would fail on starts none, and is read
        as before"""
        direction = self.direction
        if (
            direction is not None
            and not direction.read
            and any(self.names_direction(issue, marker, postponed, bot_login) for issue in issues)
        ):
            direction.start(ahead)
        stable = stable_in_hand(dig(self.tags, "nodes"), self.pattern)
        if stable is None:
            return
        older: list[dt.datetime] = []  # the comments whose base tag is older than the tags in hand
        for issue in issues:
            labels = dig(issue, "labels", "nodes")
            if not isinstance(labels, list) or postponed not in loose_labels(labels):
                continue
            comments = dig(issue, "comments", "nodes")
            triaged = [
                c
                for c in (comments if isinstance(comments, list) else [])
                if isinstance(dig(c, "body"), str) and verdict_marks.is_verdict(c["body"])
            ]
            newest = verdict_marks.read(triaged[-1]["body"], verdict_marks.REPO) if triaged else None
            recorded = list(newest.revisit) if newest is not None and newest.revisit else None
            when = moment_or_none(dig(triaged[-1], "createdAt")) if triaged else None
            if recorded is None or when is None or not when < stable[0]:
                continue
            if not self.tagged(recorded):  # spec 111: only direction paths, read by time
                continue
            nodes = dig(self.tags, "nodes")
            before = stable_in_hand([t for t in nodes if (tag_moment(t) or when) < when], self.pattern)
            if before is not None:
                self.start_compare(ahead, before[1], stable[1], 1)
            else:
                older.append(when)
        if older:
            self.start_older(ahead, older, stable[1])

    def names_direction(self, issue: Any, marker: str, postponed: str, bot_login: str | None) -> bool:
        """Whether direction_changed reads the direction's history for a postponed issue: its
        newest trusted triage comment's ``Revisit on:`` line names a direction path. Read
        without failing: False on an answer of another shape"""
        labels = dig(issue, "labels", "nodes")
        if not isinstance(labels, list) or postponed not in loose_labels(labels):
            return False
        comments = dig(issue, "comments", "nodes")
        trusted = [
            c
            for c in (comments if isinstance(comments, list) else [])
            if isinstance(dig(c, "body"), str)
            and verdict_marks.is_verdict(c["body"])
            and isinstance(c.get("author"), (dict, type(None)))
            and by_trusted(c, bot_login)
        ]
        newest = verdict_marks.read(trusted[-1]["body"], verdict_marks.REPO) if trusted else None
        return newest is not None and any(p in DIRECTION_PATHS for p in newest.revisit)

    def start_older(self, ahead: Ahead, older: list[dt.datetime], newest: str) -> None:
        """Start the first page of older tags base reads when no stable tag in hand is before a
        comment, and once it is in hand, the compare from each comment's base tag it holds"""
        info = dig(self.tags, "pageInfo")
        cursor = dig(info, "startCursor")
        nodes = dig(self.tags, "nodes")
        if dig(info, "hasPreviousPage") is not True or not isinstance(cursor, str) or not cursor:
            return
        if not isinstance(nodes, list) or cursor in self.seen:
            return
        held = list(nodes)  # the tags in hand now; base adds the page to them on the main thread

        def compares(proc: subprocess.CompletedProcess[str]) -> None:
            if proc.returncode != 0:
                return
            try:
                answer = json.loads(proc.stdout)
            except ValueError:
                return
            page = dig(answer, "data", "repository", "tags", "nodes")
            if not isinstance(page, list):
                return
            for when in older:
                before = stable_in_hand([t for t in page + held if (tag_moment(t) or when) < when], self.pattern)
                if before is not None:
                    self.start_compare(ahead, before[1], newest, 1)

        variables: Variables = {"owner": self.owner, "name": self.name, "cursor": cursor, "size": self.sizes[TAGS_PAGE]}
        ahead.start(graphql_cmd(TAGS_PAGE, variables), then=compares)

    def start_compare(self, ahead: Ahead, base: str, newest: str, page: int) -> None:
        """Start one page of a compare, and its next page once this one is full, as compare reads them"""

        def more(proc: subprocess.CompletedProcess[str]) -> None:
            if proc.returncode != 0:
                return
            try:
                answer = json.loads(proc.stdout)
            except ValueError:
                return
            nodes = dig(answer, "files")
            if isinstance(nodes, list) and len(nodes) >= COMPARE_PAGE and page * COMPARE_PAGE < COMPARE_FILES_CAP:
                self.start_compare(ahead, base, newest, page + 1)

        ahead.start(["gh", "api", self.compare_url(base, newest, page)], then=more)


def tag_moment(tag: Any) -> dt.datetime | None:
    """When a tag was created, as tag_date reads it, or None where it reads no time"""
    target = dig(tag, "target")
    if not isinstance(target, dict):
        return None
    tagger = target.get("tagger")
    date = (tagger.get("date") if isinstance(tagger, dict) else None) or target.get("committedDate")
    return moment_or_none(date)


def stable_in_hand(tags: Any, pattern: re.Pattern[str]) -> tuple[dt.datetime, str] | None:
    """latest_stable read without failing: None also where a stable tag's time doesn't read"""
    if not isinstance(tags, list):
        return None
    stable = []
    for tag in tags:
        name = dig(tag, "name")
        if not isinstance(name, str) or not pattern.match(name):
            continue
        moment = tag_moment(tag)
        if moment is None:
            return None
        stable.append((moment, name))
    return max(stable) if stable else None


def tag_date(tag: dict[str, Any], moment: dt.datetime) -> bool:
    """Whether a tag was created before ``moment``; an undated tag never is"""
    target = tag["target"] or {}
    date: Any = (target.get("tagger") or {}).get("date") or target.get("committedDate")
    return bool(date) and timestamp(date) < moment


def postponed_state(
    triaged: list[dict[str, Any]],
    stable: tuple[dt.datetime, str] | None,
    note: str,
    revisits: Revisits | None,
    bot_login: str | None = None,
) -> tuple[str, str]:
    """A postponed issue's REVISIT or POSTPONED (spec 061). Without revisit paths on its newest
    triage comment's verdict marker (spec 160), REVISIT once that comment is older than the
    newest stable tag; with them, only when a file one names changed between the newest stable
    tag before the comment and the newest one. No such base tag, a compare that can't list every
    file, or no ``revisits`` to read it with, reads REVISIT as without them. With ``revisits``'
    direction (spec 111), the
    direction paths are read by time instead: REVISIT when the default branch's newest
    direction commit is newer than the newest trusted triage comment; its other paths read by
    the tags, and a line of direction paths alone reads no tag"""
    return postponed_rule(verdicts_seen(triaged, bot_login), stable, note, revisits, "")


def revisit_quote(body: str) -> str:
    """REVISIT's note on an unreadable Revisit on line quotes it for the session that rewrites
    it: the line that can't be read, cut; the state is the facts' (#2921)"""
    recorded = revisit_line(body)
    return "" if recorded is None else recorded[1][:UNREADABLE_CUT]


def postponed_rule(
    verdicts: Sequence[VerdictSeen],
    stable: tuple[dt.datetime, str] | None,
    note: str,
    revisits: Revisits | None,
    quote: str,
) -> tuple[str, str]:
    """postponed_state over the triage comments as VerdictSeen reads them; ``quote`` is the
    newest one's unreadable line as revisit_quote gives it, which the note alone reads"""
    recorded = verdicts[-1].verdict.revisit if verdicts else None
    if recorded is not None and not recorded.readable:
        return "REVISIT", f"revisit line unreadable: {quote}"
    direction = revisits.direction if revisits is not None else None
    if direction is not None:
        changed = direction_rule(verdicts, direction)
        if changed is not None:
            return "REVISIT", f"direction changed in {changed} after the postpone"
    # Comments come oldest first: a re-decision after the tag clears REVISIT
    when = verdicts[-1].at if verdicts else None
    # None: read without the line; empty: only direction paths, which no tag reads
    paths = None if recorded is None or revisits is None else revisits.tagged(list(recorded.paths))
    if stable is not None and when is not None and when < stable[0] and paths != []:
        said = f"postponed before {stable[1]}"
        if paths is None or revisits is None:  # paths is None whenever revisits is
            return "REVISIT", said
        base = revisits.base(when)
        files = None if base is None else revisits.changed(base, stable[1])
        if files is None:
            return "REVISIT", said
        hit = next((f for f in files if any(glob_match(p, f) for p in paths)), None)
        if hit is not None:
            return "REVISIT", f"{said}; {hit} changed"
    if recorded is not None:
        waits = f"waits on {', '.join(recorded.paths)}"
        return "POSTPONED", f"{waits} {note}" if note else waits
    return "POSTPONED", note


def open_parent(issue: dict[str, Any]) -> str | None:
    """Spec 094: the open issue this one is a sub-issue of, as owner/repo#N; None without one"""
    parent = issue.get("parent")
    if not parent or parent.get("state") != "OPEN":
        return None
    return f"{parent['repository']['nameWithOwner']}#{parent['number']}"


def off_milestone(issue: dict[str, Any], repo: tuple[str, str]) -> str | None:
    """The note of OFF_MILESTONE (spec 022): a build issue whose feature issue, its sub-issue
    parent in this repository, is in a milestone the build issue isn't in; None when it is
    in that milestone, the parent has none, or it has no parent here (another repo's
    milestones aren't this one's, and an issue fetched without native fields has none)"""
    parent = issue.get("parent")
    if not parent:
        return None
    if parent["repository"]["nameWithOwner"].lower() != "/".join(repo).lower():
        return None
    goal = (parent.get("milestone") or {}).get("title")
    own = (issue.get("milestone") or {}).get("title")
    if goal is None or own == goal:
        return None
    where = f"milestone {own}" if own is not None else "no milestone"
    return f"parent #{parent['number']} is in milestone {goal}, this is in {where}"


def classify_open(
    issue: dict[str, Any] | None,
    marker: str,
    postponed: str,
    states: dict[tuple[str, str, int], str],
    stable: tuple[dt.datetime, str] | None,
    repo: tuple[str, str],
    bot_login: str | None = None,
    closes: dict[tuple[str, str, int], str] | None = None,
    milestone: bool = True,
    roles: Roles | None = None,
    cycle: Cycle | None = None,
    home: str | None = None,
    revisits: Revisits | None = None,
    window: str | None = None,
    issues: Container[Ref] = frozenset(),
    project: str | None = None,
    started: Started | None = None,
    now: dt.datetime | None = None,
    holds: list[dict[str, Any]] | None = None,
    held_by: Holds | None = None,
    pulls: Pulls | None = None,
    person: Person | None = None,
    decisions: Decisions | None = None,
    checks_by: Checks | None = None,
    facts: model.ItemFacts | None = None,
) -> tuple[str, str]:
    """An open issue's state once gated found none; ``issues`` are the holds read as issues,
    the only ones HOLD_UNLINKED names (#1645); ``closes`` says when each closed hold
    closed, which a person's item (labelled human or role:<name>) reads its hand-off against,
    and before which any other issue's newest triage comment takes a hold up (#1493).
    Without ``milestone``, the state OFF_MILESTONE hides (--wip counts one hiding IN_PROGRESS).
    ``roles``, the --role flags (None without them), turns NO_ASSIGNEE into ASSIGN_DUE.
    ``cycle`` is the issue's loop when it is on a cycle (cycles), with the issue on it that
    breaks the loop, if any: it reads CYCLE, or BLOCKED waiting on that issue (spec 041).
    ``home``, the --home, adds the coordinator's note to a BLOCKED one held on an item of the
    home this session can't read (home_hold_note, D-60). ``revisits`` reads a postponed
    issue's ``Revisit on:`` line against the tags' changes (spec 061); without it, such an
    issue reads REVISIT on every stable tag, as one without the line does. ``window``, a build
    issue's hold by its spec's approval at notify (veto_windows, spec 067), reads BLOCKED, its
    note first, whether triaged or not; without it the issue reads as before. A person's item
    whose sub-issue parent closed reads STALE_HANDOFF before any of these (stale_handoff, #1313).
    ``project``, the issue's note in held_projects, reads BLOCKED with it after that (spec 106).
    ``started``, the started project the issue heads or checks (started_projects, #1802): its
    check issue never reads NEW, but BLOCKED until the project's work is done and then by its
    ## Check; its head is never held on its check issue, and reads BLOCKED on it once done.
    ``now``, the time a check-after comment's is read against (spec 133), is the clock's when None.
    ``holds``, a list, makes the read the issue's without its holds (spec 130, S-130-11): a
    standing revert holds nothing and every open blocker or spec pull request reads as cleared
    (closed, or merged), as once it clears, so a feature issue held by its open spec pull request
    reads UNBLOCKED; each is appended to ``holds`` as start_hold gives it (a closed one too), and
    the caller passes no ``window``. ``pulls``, what it reads of the issue's pull requests, is
    pulls_rule's over its facts (#2920); pulls_read's from its text when None. ``held_by``, the
    issue's holds as holds_facts reads its facts (#2921), is read in place of holds_text's
    reading of its text, and ``checks_by``, its ## Check, check markers and triage verdicts as
    checks_facts reads its facts, in place of checks_text's. ``person`` and ``decisions``, a
    person's item and its milestone, and the issue's decisions, are person_facts' and
    decisions_facts' over its facts (#2922); person_text's and decisions_text's from its text
    when None. #2924: with no ``issue``, it reads ``facts`` alone, which then needs every reading
    above (``pulls``, ``held_by``, ``person``, ``decisions``, ``checks_by``): its number,
    labels and newest triage comment's time from the facts, a project's check by
    project_check_rule, and no text, so a MALFORMED_DEPENDS note names each line by its number and
    an unreadable Revisit on line's note quotes nothing"""
    moment = now if now is not None else dt.datetime.now(UTC)
    if issue is None:
        if facts is None:
            raise ValueError("classify_open reads an issue's node or its facts")
        if pulls is None or held_by is None or person is None or decisions is None or checks_by is None:
            raise ValueError(f"{facts.ref}: a read of facts alone takes every reading of them")

    def node() -> dict[str, Any]:
        """The issue's node, which a reading not given reads; a read of facts alone has all of them"""
        if issue is None:
            raise ValueError("classify_open read no node")
        return issue

    if pulls is None:
        pulls = pulls_read(node(), repo, bot_login)
    if person is None:
        person = person_text(node(), repo, bot_login)
    if decisions is None:
        decisions = decisions_text(node(), marker, bot_login)
    if person.stale is not None:
        return "STALE_HANDOFF", person.stale
    if project is not None:  # S-106-16: a held project is not split into issues
        return "BLOCKED", project
    number = int(issue["number"]) if issue is not None else facts.number if facts is not None else 0
    if started is not None and number == started.check:
        if issue is None and held_by is not None and facts is not None:
            return project_check_rule(facts, started, states, held_by, bot_login, moment)
        if issue is None:
            raise ValueError("a project's check issue reads its node or its facts and holds")
        return project_check(issue, started, states, repo, bot_login, moment)
    if started is not None and started.done:  # #1802: the head waits on its check
        return "BLOCKED", started.head_note()
    missed = person.missed if milestone else None
    if missed is not None:
        return "OFF_MILESTONE", missed
    labels = issue_labels(issue) if issue is not None else facts.labels if facts is not None else model.Labels()
    # A person's item (labelled human or role:<name>): its assignees do it, never an
    # implementer, so no PR state applies, and it counts as triaged from the start (spec 017)
    own_roles = list(person.roles)
    human = bool(own_roles)
    read = checks_by if checks_by is not None else checks_text(node(), marker, bot_login)
    verdicts = read.verdicts
    triage = bool(verdicts)
    # #1766: the postponed label holds the issue only once a trusted triage comment gives its
    # reason (D-16), a person's item from the start; labelled without one, it reads NEW below
    labelled = postponed in labels
    reasoned = labelled and (human or any(v.trusted for v in verdicts))

    def postponing() -> tuple[str, str]:
        """Spec 061: a postponed issue's REVISIT or POSTPONED from its verdicts; a verdict
        marker's revisit paths are always readable (spec 160), so no note quotes a text"""
        return postponed_rule(verdicts, stable, note, revisits, "")

    # Spec 079: a merged #N whose revert #R the --bot-login reopened the issue over closes it
    # no more while #R stands (open or merged); once #R closed unmerged, #N counts again
    standing = {
        n: (r, states.get((*repo, r), "UNKNOWN"))
        for n, r in pulls.reverts.items()
        if states.get((*repo, r)) != "CLOSED_UNMERGED"
    }
    # #R, titled Revert "<#N's title>", carries any closing keyword #N's title had: it is no
    # work on the issue, open or merged
    undoing = {r for r, _ in standing.values()}
    prs = [p for p in pulls.linked if p[0] not in undoing]
    # Spec 126: a triaged issue's spec PR (`Spec for #N` first) holds it below, and is no work
    # on it even when it also says "Part of #N", so an open one reads BLOCKED, not IN_PROGRESS
    specs = pulls.specs
    spec_held = specs if triage or human else {}
    open_prs = [n for n, s, _ in prs if s == "OPEN" and n not in spec_held]
    merged = [n for n, s, whole in prs if s == "MERGED" and whole and n not in standing]
    note = " ".join(
        f"#{n}:{'reverted' if s == 'MERGED' and n in standing else s.lower()}" + ("" if whole else "(part)")
        for n, s, whole in prs
    )
    people = list(person.people) if human else []
    teams: tuple[str, ...] = ()
    if human and roles is None and not people:
        return "NO_ASSIGNEE", person.unassigned
    if human and roles is not None:
        # Spec 036: its roles' teams are mentioned at the hand-off; with no assignee, its
        # roles' users are assigned, while it is still held, so the step is theirs at once
        users, teams, undefined = resolve_roles(own_roles, roles)
        if users and not people:
            return "ASSIGN_DUE", assign_note(users, own_roles, undefined)
    drafts = pulls.own_drafts if open_prs and not human else {}
    if open_prs and not human and set(open_prs) <= set(drafts):
        # D-67 (#914): only the App's own drafts are open, and no session owns them any more
        shown = " ".join(f"#{n}:draft" + ("(needs-decision)" if drafts[n] else "") for n in sorted(open_prs))
        return ("AGENT_DRAFT_HELD" if any(drafts[n] for n in open_prs) else "AGENT_DRAFT"), shown
    if open_prs and not human:
        return "IN_PROGRESS", note
    pending = [f"revert #{r} of #{n} {s.lower()}" for n, (r, s) in sorted(standing.items()) if s != "MERGED"]
    if holds is not None:  # S-130-11: the read without its holds records each instead
        holds += [start_hold("revert", (*repo, r), s) for _, (r, s) in sorted(standing.items())]
    elif pending and not human:
        # Spec 079: nothing builds the fix again until the revert lands
        return "BLOCKED", " | ".join(pending)
    # The body's dependencies are older than every comment; a comment naming one too is newer.
    # They hold a triaged issue only, as the forge's own relations do (spec 017): an
    # untriaged one with "Depends on #48", a blockedBy issue, or a sub-issue still reads NEW
    held = bool(triage) or human
    seen = held_by if held_by is not None else holds_text(node(), repo, bot_login)
    body = seen.body if held else []
    named = {**dict.fromkeys(body, -1), **seen.named}
    native = seen.native if held else {}
    own_check = fold((*repo, started.check)) if started is not None else None
    if own_check is not None:
        # #1802, #2162: a head is never held on its own check issue, whether linked as a child,
        # named on a Depends on line (`project check` writes both), or in a waits-on pair or reading
        named = {r: i for r, i in named.items() if fold(r) != own_check}
        native = {r: v for r, v in native.items() if fold(r) != own_check}
    # The forge's relations join the text holds as one set: an issue named both ways counts
    # once, under the text's spelling. The note marks one only the forge records (native)
    # and a sub-issue (child), and a parent's starts with how many of its children closed
    texts = {fold(r): r for r in named}
    states = {**states}
    closes = {**(closes or {})}
    marks: dict[Ref, str] = {}
    children: list[str] = []
    for ref, (kind, state, closed) in native.items():
        key = texts.get(fold(ref), ref)
        named.setdefault(key, -1)
        states[key] = state
        if closed is not None:
            closes[key] = closed
        if kind == "child":
            marks[key] = "(child)"
            children.append(state)
        elif fold(ref) not in texts:
            marks[key] = "(native)"
    # Spec 126 (S-126-13): the spec PR's `Spec for #N` line is the spec gate hold's source; a
    # waits-on pair or reading naming the PR spells the same hold
    spec_refs: set[Ref] = set()
    for number, (state, closed) in spec_held.items():
        key = texts.get(fold((*repo, number)), (*repo, number))
        named.setdefault(key, -1)
        states.setdefault(key, state)
        if closed is not None:
            closes.setdefault(key, closed)
        spec_refs.add(key)
    if issue is not None:
        comments = issue["comments"]["nodes"]
        verdict = max((i for i, c in enumerate(comments) if verdict_marks.is_verdict(c["body"])), default=-1)
        verdict_at = timestamp(comments[verdict]["createdAt"]) if verdict >= 0 else None
    else:
        remarks = facts.comments if facts is not None else ()
        verdict = max((i for i, r in enumerate(remarks) if r.mark is model.CommentMark.TRIAGE), default=-1)
        verdict_at = remarks[verdict].at if verdict >= 0 else None
    # A refused PR named before the newest triage comment was decided again: it holds nothing.
    # So does a hold that closed before that comment (#1493), save a sub-issue, which always
    # counts, a person's item's, whose hand-off starts at its newest hold's close, and one that
    # comment or a later one names, which put the hold on rather than took it up
    decided = verdict_at if not human else None
    taken = {
        r
        for r, i in named.items()
        if decided is not None
        and i < verdict
        and marks.get(r) != "(child)"
        and states.get(r) in CLOSED_STATES
        and r in closes
        and timestamp(closes[r]) < decided
    }

    def refused_holds(ref: Ref, i: int) -> bool:
        """S-126-14: a refused spec PR holds (SPEC_REFUSED) until a triage comment after its
        close decides again; any other refused PR, or one whose close wasn't read, holds while
        the newest triage comment or a later one names it"""
        if ref in spec_refs and ref in closes and verdict_at is not None:
            return timestamp(closes[ref]) > verdict_at
        return i >= verdict

    waits = sorted(
        r for r, i in named.items() if (states.get(r) != "CLOSED_UNMERGED" or refused_holds(r, i)) and r not in taken
    )
    if holds is not None:
        # S-130-11: an open blocker or spec pull request reads as cleared, closed or merged, so the
        # read is the one once it clears (a feature issue's spec PR merging reads it UNBLOCKED)
        holds += [start_hold("spec" if r in spec_refs else "blocker", r, states.get(r)) for r in waits]
        for r in waits:
            if states.get(r) not in (*CLOSED_STATES, "CLOSED_UNMERGED"):
                states[r] = "MERGED" if r in spec_refs else "CLOSED"
    shown = " ".join(f"{o}/{n}#{k}:{states.get((o, n, k), '?').lower()}{marks.get((o, n, k), '')}" for o, n, k in waits)
    if children:
        ended = sum(1 for s in children if s in ("CLOSED", "NOT_PLANNED"))
        shown = f"children {ended}/{len(children)} closed {shown}"
    checked = read.checked
    # #1671: an issue with a ## Check and no sub-issue reads by it only once its own work merged:
    # a linked PR of its own (a closer or "Part of #N", not reverted). A merged hold is no such
    # PR: a feature issue's spec PR merging starts its split. Held only by closed holds, it is
    # work to build (#1027). Its comments are dated against its closed holds' closes and those
    # PRs' merges. Its spec PR (`Spec for #N` first, #2248) is no such PR either, though it
    # says "Part of #N": until a build merges, it reads by its newest triage verdict
    built = [n for n, s, _ in prs if s == "MERGED" and n not in standing and n not in specs]
    own_work = checked and not human and not children and bool(built)
    own_ends = [
        *(closes[r] for r in waits if r in closes and states.get(r) in CLOSED_STATES),
        *pulls.merge_times(built),
    ]
    told = " ".join(t for t in (shown, note) if t)
    if merged and not human and all(states.get(r) in (*CLOSED_STATES, "CLOSED_UNMERGED") for r in waits):
        # #1492: a merged closer finishes the issue only once no hold is still open; a parent
        # with a ## Check runs it first (spec 042), with a hold open it reads as its holds say
        if children and checked:
            return check_rule(read.seen, [closes[r] for r in waits if r in closes], shown, moment)
        if own_work:
            if reasoned:
                return postponing()
            return check_rule(read.seen, own_ends, told, moment)
        return "DONE_NOT_CLOSED", note
    unfilled = seen.unfilled
    if unfilled:
        # Which issue it waits on is unknown, so neither BLOCKED nor ready: someone fills it in
        return "UNFILLED", " ".join([*(f"unfilled dependency {{{k}}}" for k in unfilled), shown]).strip()
    body_text = "" if issue is None else issue.get("body") or ""
    malformed = malformed_notes(body_text, seen.malformed) if held else []
    if malformed:
        # Which of its references are holds is unclear, so nothing starts on it: a session
        # rewrites the line (spec 041). CYCLE is read right after this, before SPEC_REFUSED
        return "MALFORMED_DEPENDS", " | ".join([*malformed, shown] if shown else malformed)
    # #2100: a goal plan's holds are its items, its sub-issues already: a sentence about an item
    # asks for no link, which would edit the plan's accepted body (spec 028)
    linkable = held and not decisions.plan
    unlinked = unlinked_of(seen.spoken, repo, body, native, states, issues, home) if linkable else []
    unlinked = [r for r in unlinked if fold(r) != own_check]  # #2162: the check asks for no link
    if unlinked:
        # A hold is recorded only as a link (#1645): an agent wrote one as prose, so a session
        # runs `shipmill link` for it. It still holds meanwhile, so nothing starts early
        said = " ".join(f"unlinked {o}/{n}#{k}" for o, n, k in unlinked)
        return "HOLD_UNLINKED", " | ".join([said, shown] if shown else [said])
    if cycle is not None:
        # Nothing on the loop can start, so a session asks which link is wrong; when another
        # item on it already waits on a question or a line fix, that one breaks the loop (spec 041)
        loop, breaker = cycle
        said = f"cycle {' -> '.join(f'{o}/{n}#{k}' for o, n, k in loop)}"
        if breaker is not None:
            said += f" waits on {breaker[0]}/{breaker[1]}#{breaker[2]}"
        return ("CYCLE" if breaker is None else "BLOCKED"), " | ".join([said, shown] if shown else [said])
    if window is not None:
        # Spec 067: no implementer starts while a veto of its spec's approval can still stop it
        return "BLOCKED", " | ".join([window, shown] if shown else [window])
    if waits or "blocked" in labels:
        if any(states.get(r) == "CLOSED_UNMERGED" for r in waits):
            return "SPEC_REFUSED", shown
        still = [r for r in waits if states.get(r) not in CLOSED_STATES]
        if still or not waits:
            coordinator = home_hold_note(still, states, repo, home)
            return "BLOCKED", " | ".join([shown, coordinator]) if coordinator else (shown or "labelled blocked")
        if not human and decisions.plan:
            # S-097-5: a plan's work closed is product intake's to close with its outcome, never
            # triage's with the parent's close comment, nor run as a ## Check
            return "TRIAGED", PLAN_WORK_CLOSED
        if not human and children and checked:
            return check_rule(read.seen, [closes[r] for r in waits if r in closes], shown, moment)
        if own_work:
            if reasoned:
                return postponing()
            return check_rule(read.seen, own_ends, told, moment)
        if not human:
            return "UNBLOCKED", shown
    if reasoned:
        return postponing()
    if human:
        # Every hold has closed: the person's turn starts at the newest close
        ends = [timestamp(closes[r]) for r in waits if r in closes and states.get(r) in CLOSED_STATES]
        since = max(ends, default=None)
        # #1871: its own merged PRs (a closer or "Part of #N", not reverted), each with its merge
        merges = [(n, at) for n in built for at in pulls.merge_times([n])]
        return person_state(person, since, shown, teams, merges)
    # An answer relayed from a session after the label came off, no triage comment after it: it
    # still waits to be taken up, as a reply does while the label is on; one out of the relay
    # grammar is not counted (D-93), and with the label off nobody else asks again (#1302)
    relay = decisions.relay
    if relay is not None and relay[0] > verdict:
        refused = relay[2]
        if refused is not None:
            return "RELAY_REFUSED", RELAY_NOT_COUNTED.format(reason=refused)
        return "DECIDED", f"answered by @{relay[1]}, {RELAYED}"
    if own_work:
        # #1671: nothing holds it and no PR is open, and a "Part of #N" PR merged: its ## Check
        # is due, its comments dated against those merges
        return check_rule(read.seen, own_ends, told, moment)
    if labelled:
        # #1766: nobody trusted said why it waits, so a session triages it
        return "NEW", f"{POSTPONED_UNTRIAGED} {note}" if note else POSTPONED_UNTRIAGED
    if not triage and decisions.proposal:
        # Spec 106 (#2047): the maintainer accepts or declines it, triage has nothing to decide;
        # the App's says so, for shipmill queue's read of its opportunity (#2073)
        noted = APP_GOAL_PROPOSAL_NOTE if decisions.app else GOAL_PROPOSAL_NOTE
        return "TRIAGED", f"{noted} {note}" if note else noted
    if not triage and decisions.pool:
        # S-145-16: the record holds proposals the maintainer takes or declines, never work
        return "TRIAGED", f"{POOL_REVIEW_NOTE} {note}" if note else POOL_REVIEW_NOTE
    if not triage:
        return "NEW", note
    if PLAN_LABEL in labels and verdicts[-1].verdict.plan:
        return "TRIAGED", note  # product intake's comment on a goal's plan (S-028-14), never an implement
    if verdicts[-1].verdict.implement:
        return "NEEDS_PR", note
    return "TRIAGED", note


def login(author: dict[str, Any] | None) -> str:
    """An author's login as REST and --bot-login spell it: a Bot's with "[bot]", a deleted
    account's as ghost"""
    if not author:
        return GHOST
    name = str(author.get("login") or GHOST)
    if author.get("__typename") == "Bot" and not name.endswith("[bot]"):
        name += "[bot]"
    return name


def same_login(a: str, b: str) -> bool:
    return a.lower() == b.lower()  # GitHub logins ignore case


def triage_verdict(issue: dict[str, Any], marker: str) -> str | None:
    """Spec 088: the verdict of the issue's newest triage comment, its verdict marker's word
    (spec 160) when it is one of TRIAGE_VERDICTS; None otherwise, implement included"""
    triage = [c["body"] for c in issue["comments"]["nodes"] if verdict_marks.is_verdict(c["body"])]
    found = verdict_marks.word(triage[-1]) if triage else None
    return found if found in TRIAGE_VERDICTS else None


def verdict_word(body: str, marker: str) -> str | None:
    """triage_verdict's reading of one triage comment, its body past leading blanks starting
    with the marker"""
    found = VERDICT_WORD.match(body.lstrip()[len(marker) :].lstrip())
    if found is None:
        return None
    word = " ".join(found.group(1).split()).lower().replace("\u2019", "'")
    return next((v for v in TRIAGE_VERDICTS if word == v or word.startswith(v + " ")), None)


class Comment(NamedTuple):
    """A comment as the decision rules read it: its author's login (a Bot's with "[bot]", as
    --bot-login spells it) and association, its text, which only the marker checks read, the
    reading bound to it (spec 160 section 3, None for none: a person's prose no reading covers
    counts for nothing), and when it was posted, None where the read gave no time"""

    login: str
    association: str
    body: str
    read: model.Marker | None = None
    at: dt.datetime | None = None


def question(comments: Sequence[Comment], bot_login: str | None) -> int | None:
    """The index of an item's question, or None; comments are oldest first. A question's first
    line is the marker. Without --bot-login it is the newest such comment by an OWNER, MEMBER,
    or COLLABORATOR; with it, the newest such comment by that login, unless an OWNER, MEMBER, or
    COLLABORATOR wrote a newer one: a person asked after the bot, so the item has no question. A
    marker comment by any other author never counts, so an outsider can't re-park an answered
    item (#184)"""
    for i in range(len(comments) - 1, -1, -1):
        comment = comments[i]
        if not is_question(comment.body):
            continue
        if bot_login is not None and same_login(comment.login, bot_login):
            return i
        if comment.association in TRUSTED:
            return None if bot_login is not None else i
    return None


def by_agent(body: str) -> bool:
    """Whether a body carries the agent marker (spec 050): any line, stripped, is
    <!-- shipmill:agent --> or the marker with attributes after a space"""
    return any(AGENT_MARKER.fullmatch(line.strip()) for line in body.splitlines())


def by_person(author: str, association: str, body: str, bot_login: str | None) -> bool:
    """Whether a comment can be a person's decision (D-62): by an OWNER, MEMBER, or
    COLLABORATOR other than the --bot-login, with a readable author (a deleted account's
    counts as an agent's) and no agent marker"""
    if same_login(author, GHOST) or (bot_login is not None and same_login(author, bot_login)):
        return False
    return association in TRUSTED and not by_agent(body)


def replies(comment: Comment, bot_login: str | None) -> bool:
    """A reply: a comment without the needs-decision marker by a person, as by_person reads
    one (an OWNER, MEMBER, or COLLABORATOR other than the --bot-login, without the agent
    marker), whose reading records a direct answer to a needs-decision question (S-055-8,
    spec 160 section 3: `question=` with its `option=`, or `own=yes`); a person's comment no
    such reading covers answers nothing"""
    by = by_person(comment.login, comment.association, comment.body, bot_login)
    return by and not is_question(comment.body) and readings.answers(comment.read)


def waits_on_decision(comments: Sequence[Comment], bot_login: str | None) -> bool:
    """Whether a needs-decision item still waits; comments are oldest first. It waits until a
    reply comes after its question; with no question at all, a person parked it, so it waits
    too"""
    asked = question(comments, bot_login)
    if asked is None:
        return True
    return not any(replies(c, bot_login) for c in comments[asked + 1 :])


def relayed(comments: Sequence[Comment], bot_login: str | None) -> tuple[int, str] | None:
    """The newest relay after an item's question, as (its index, who answered), or None;
    comments are oldest first. A relay is a comment by the
    --bot-login that opens with a relay marker (spec 160 section 2), its by= the person: an
    answer given in a session, which carries the agent marker, so it is no reply, and the session
    that posts it removes the label (needs-decision.md). Without --bot-login nothing is a relay"""
    asked = question(comments, bot_login)
    if asked is None or bot_login is None:
        return None
    return relayed_after(comments, bot_login, asked)


def relayed_after(comments: Sequence[Comment], bot_login: str, asked: int) -> tuple[int, str] | None:
    """The newest relay after the question at index asked, as (its index, who answered), or
    None: relayed's reading for a question its caller found, such as a person's asked after the
    bot (#1340); comments are oldest first"""
    if not 0 <= asked < len(comments):
        fail(f"relayed_after wants a question's index, got {asked} for {len(comments)} comments")
    for i in range(len(comments) - 1, asked, -1):
        comment = comments[i]
        mine = same_login(comment.login, bot_login)
        found = question_family.relay(comment.body, question_family.REPO) if mine else None
        if found is not None:  # a relay of a question's answer names no item, so the family's repo reads it
            return i, found.by
    return None


def relay_refused(comments: Sequence[Comment], bot_login: str | None, at: int) -> str | None:
    """Why the relay at index at isn't counted against its question, as pr_gate.py's acceptance
    reads it (D-93): its marker's refused=, a reason such as "format", or None when it counts;
    comments are oldest first, and at is relayed's index, so
    the item has a question"""
    asked = question(comments, bot_login)
    if asked is None:
        fail(f"relay_refused wants a relay after a question, got index {at} with none")
    return relay_refused_to(comments, asked, at)


def relay_refused_to(comments: Sequence[Comment], asked: int, at: int) -> str | None:
    """Why the relay at index at isn't counted against the question at index asked, as
    relay_refused reads it (D-93), for a question its caller found, such as a person's asked
    after the bot (#1340); at is relayed_after's index"""
    if not 0 <= asked < at < len(comments):
        fail(f"relay_refused_to wants a relay after its question, got question {asked} and relay {at}")
    found = question_family.relay(comments[at].body, question_family.REPO)
    return None if found is None else found.refused


def trusted(author: str, association: str, bot_login: str | None) -> bool:
    """D-16: an OWNER, MEMBER, or COLLABORATOR, or the sessions' own bot"""
    return association in TRUSTED or (bot_login is not None and same_login(author, bot_login))


def goal_plan(issue: dict[str, Any], marker: str, bot_login: str | None) -> bool:
    """S-097-5: whether the issue is a goal's plan (spec 028): labelled goal-plan, and its
    newest triage comment by a trusted author (D-16) is product intake's plan verdict, its
    verdict marker's word plan (spec 160). An outsider's triage comment neither makes a plan nor
    takes one away"""
    if PLAN_LABEL not in issue_labels(issue):
        return False
    found = [
        verdict_marks.read(body, verdict_marks.REPO)
        for author, association, body, _, _ in comment_tuples(issue, bot_login)
        if trusted(author, association, bot_login)
    ]
    newest = [v for v in found if v is not None]
    return bool(newest) and newest[-1].plan


def goal_proposal(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Spec 106 (#2047): whether the issue is a proposed goal waiting on the maintainer:
    labelled goal-proposal and opened by an OWNER, MEMBER, or COLLABORATOR or the --bot-login
    (D-16). An outsider's issue with the label is any issue to triage"""
    if GOAL_PROPOSAL_LABEL not in issue_labels(issue):
        return False
    return trusted(login(issue.get("author")), str(issue.get("authorAssociation") or "NONE"), bot_login)


def pool_record(issue: dict[str, Any], bot_login: str | None) -> bool:
    """S-145-16: whether the issue is the pool review's record: labelled shipmill-pool-review and
    opened by the --bot-login or an OWNER, MEMBER, or COLLABORATOR (D-16). An outsider's issue
    with the label is any issue to triage"""
    if POOL_REVIEW_LABEL not in issue_labels(issue):
        return False
    return trusted(login(issue.get("author")), str(issue.get("authorAssociation") or "NONE"), bot_login)


def apps(issue: dict[str, Any], bot_login: str | None) -> bool:
    """#2073: whether the --bot-login opened the issue, the App's, as intake_state.py reads its
    goal proposal (S-106-24); without --bot-login no issue is"""
    return bot_login is not None and same_login(login(issue.get("author")), bot_login)


def vetoes(comment: Comment, bot_login: str | None) -> bool:
    """A veto (spec 030): a comment by an OWNER, MEMBER, or COLLABORATOR other than the
    --bot-login whose reading records `veto=yes` (spec 160 section 3); an outsider's never
    counts (D-16), nor does one carrying the agent marker, a deleted account's (spec 050), or a
    typed "veto" no reading covers"""
    by = by_person(comment.login, comment.association, comment.body, bot_login)
    return by and readings.says(comment.read, "veto")


def relayed_veto(comment: Comment, bot_login: str | None, maintainers: Container[str]) -> str | None:
    """D-103 (#1482): the maintainer a relayed veto names, or None. A relayed veto is a comment by
    the --bot-login that opens with a relay marker (spec 160 section 2) whose by= is a login in
    maintainers (lowercased), with veto=yes and no refused=; a relay refused, naming anyone else,
    or without --bot-login is none"""
    if bot_login is None or not same_login(comment.login, bot_login):
        return None
    relay = question_family.relay(comment.body, question_family.REPO)
    if relay is None or relay.refused is not None or not relay.veto:
        return None
    named = relay.by
    # asked last: pr_gate.py's maintainers may read a permission from GitHub (spec 055)
    return named if named.lower() in maintainers else None


def maintainers_of(roles: Roles | None) -> frozenset[str]:
    """The maintainer's users the --role flags give, lowercased, as relayed_veto reads them; none
    without the flags, so no relay is a veto then"""
    return frozenset() if roles is None else frozenset(u.lower() for u in roles[MAINTAINER][0])


def vetoed(comments: Sequence[Comment], bot_login: str | None, maintainers: Container[str] = frozenset()) -> str | None:
    """Who vetoed a decided item and is still unanswered, or None; comments are oldest first, as
    unhandled_veto reads them. A relayed veto's is the
    maintainer it names, not the bot (D-103)"""
    veto = unhandled_veto(comments, bot_login, maintainers)
    if veto is None:
        return None
    return relayed_veto(comments[veto], bot_login, maintainers) or comments[veto].login


def vetoes_or_relays(comment: Comment, bot_login: str | None, maintainers: Container[str]) -> bool:
    """A veto (vetoes) or a maintainer's relayed veto (relayed_veto, D-103)"""
    return vetoes(comment, bot_login) or relayed_veto(comment, bot_login, maintainers) is not None


def unhandled_veto(
    comments: Sequence[Comment], bot_login: str | None, maintainers: Container[str] = frozenset()
) -> int | None:
    """The index of the newest veto of a decided item still unanswered, or None; comments are
    oldest first. A veto counts after the first decided marker
    (its first line, by the --bot-login or an OWNER, MEMBER, or COLLABORATOR, as D-29's markers),
    until a newer veto-handled marker by such an author answers it; a relay of a maintainer's veto
    counts as theirs (relayed_veto, D-103). pr_gate.py reads it too (#1309)"""
    marks = (i for i, c in enumerate(comments) if is_decided(c.body) and trusted(c.login, c.association, bot_login))
    decided = next(marks, None)
    if decided is None:
        return None
    veto, handled = None, -1
    for i in range(decided + 1, len(comments)):
        comment = comments[i]
        handles = thread_marks.opens(comment.body, thread_marks.VETO_HANDLED)
        if handles and trusted(comment.login, comment.association, bot_login):
            handled = i
        elif vetoes_or_relays(comments[i], bot_login, maintainers):
            veto = i
    if veto is None or handled > veto:
        return None
    return veto


def comment_tuples(issue: Mapping[str, Any], bot_login: str | None) -> list[Comment]:
    """An issue's comments as the decision rules read them, each with the reading bound to it
    from the item's readings comment (readings.node_each, D-16's trust for the --bot-login);
    a comment read without its databaseId has none"""
    nodes = issue["comments"]["nodes"]
    read = readings.node_each(nodes, item_marks.HOME, bot_login)
    return [
        Comment(
            login(c.get("author")),
            str(c.get("authorAssociation") or "NONE"),
            c["body"],
            reading,
            timestamp(str(c["createdAt"])).astimezone(UTC) if c.get("createdAt") else None,
        )
        for c, reading in zip(nodes, read, strict=True)
    ]


# every page of an item's comments through REST, one JSON array a line: its login, association, text,
# databaseId, createdAt, updatedAt (a REST comment's edit time, which a reading binds to) and author type
REST_COMMENT = (
    '.[] | [(.user.login // "ghost"), (.author_association // "NONE"), (.body // ""), .id, .created_at, '
    '.updated_at, (.user.type // "User")] | @json'
)


def rest_comments(out: str, bot_login: str | None) -> list[Comment]:
    """REST_COMMENT's lines as comments, oldest first, each with the reading bound to it
    (comment_tuples over them as GraphQL's nodes; a comment updated since it was posted reads as
    edited then); a line that is no comment raises ValueError"""
    nodes = []
    for line in out.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError("gh's answer isn't JSON") from None
        if not isinstance(row, list) or len(row) != 7:
            raise ValueError(f"gh printed {line[:80]!r}, not a comment")
        name, association, body, number, created, updated, kind = row
        texts = (name, association, body, created, updated, kind)
        if not all(isinstance(t, str) for t in texts) or type(number) is not int:
            raise ValueError(f"gh printed {line[:80]!r}, not a comment")
        author = None if name == GHOST else {"login": name.removesuffix("[bot]"), "__typename": kind}
        nodes.append(
            {
                "author": author,
                "authorAssociation": association,
                "body": body,
                "databaseId": number,
                "createdAt": created,
                "lastEditedAt": None if updated == created else updated,
            }
        )
    return comment_tuples({"comments": {"nodes": nodes}}, bot_login)


def closed_vetoed(
    issue: dict[str, Any], bot_login: str | None, maintainers: Container[str] = frozenset()
) -> tuple[str, str] | None:
    """VETOED for a closed issue labelled decided (the query picks those updated in the veto
    window) that holds an unanswered trusted veto, a maintainer's relayed one too (D-103); None
    otherwise, which reports nothing"""
    who = vetoed(comment_tuples(issue, bot_login), bot_login, maintainers)
    if who is not None:
        return "VETOED", f"closed, vetoed by @{who}"
    waiting = unread_after_decided(issue, bot_login)
    return None if waiting is None else ("VETOED", f"closed, @{waiting}'s comment unread, maybe a veto")


def unread_after_decided(issue: Mapping[str, Any], bot_login: str | None) -> str | None:
    """Spec 160 section 1: the author of the newest comment after a decided item's first decided
    marker, and after its newest trusted veto-handled marker, that is owed a reading none binds
    (readings.node_unread, D-16's owed rule: a trusted person's, never an outsider's or
    shipmill's own), or None. Such a comment may be a veto that no session has read yet, so a
    merged or closed item, which no UNREAD reads, holds on it: it fails closed. One read without
    its databaseId can bind no reading, so a person's (by_person) holds too"""
    nodes = issue["comments"]["nodes"]
    comments = comment_tuples(issue, bot_login)
    marks = (i for i, c in enumerate(comments) if is_decided(c.body) and trusted(c.login, c.association, bot_login))
    decided = next(marks, None)
    if decided is None:
        return None
    owing = readings.node_unread(nodes, item_marks.HOME, bot_login)
    who = None
    for i in range(decided + 1, len(comments)):
        comment = comments[i]
        if thread_marks.opens(comment.body, thread_marks.VETO_HANDLED) and trusted(
            comment.login, comment.association, bot_login
        ):
            who = None
            continue
        owed = owing[i]
        if by_person(comment.login, comment.association, comment.body, bot_login) if owed is None else owed:
            who = comment.login
    return who


def upgrade_id(body: str) -> str | None:
    """The config upgrade an issue proposes, from the upgrade pair that opens its body (spec
    160); None without one"""
    found = config_marks.upgrade(body)
    return None if found is None else found.id


def workflow_upgrade(issue: dict[str, Any]) -> bool:
    """D-30: an issue the release workflow opened for a config upgrade, which an unattended
    session takes up too: authored by the Bot github-actions[bot] (a User of a like name
    never counts), labelled shipmill-upgrade, opened by the upgrade pair. Any other
    github-actions[bot] issue stays untrusted, a legacy one with no pair too"""
    author = issue.get("author")
    if not author or author.get("__typename") != "Bot" or not same_login(login(author), WORKFLOW_BOT):
        return False
    labels = issue_labels(issue)
    return UPGRADE_LABEL in labels and upgrade_id(issue["body"]) is not None


def direction_issue(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Spec 034: shipmill's question for the product's direction, which github-ship-watch
    asks and takes up: labelled shipmill-direction, shipmill's own text (the agent marker,
    D-62: the session opens it through shipmill gh, its direction pair first), and opened by
    an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16). One with no direction pair,
    such as one in the legacy spelling, counts all the same, unread (spec 160 D3): it is the
    question, so no second one is asked, and its decline is kept. A direction line a person
    typed counts for nothing (D18): an issue missing any of the three is any issue to triage"""
    labels = issue_labels(issue)
    if DIRECTION_LABEL not in labels:
        return False
    body = issue["body"] or ""
    if not config_marks.direction(body) and not config_marks.unread(body, config_marks.DIRECTION):
        return False
    return trusted(login(issue.get("author")), str(issue.get("authorAssociation") or "NONE"), bot_login)


def spec_files(body: str) -> list[str]:
    """The spec files an issue's body names, each once, in its order (spec 053)"""
    return list(dict.fromkeys(SPEC_FILE.findall(body)))


def assignees(issue: dict[str, Any]) -> list[str]:
    """The logins a person's item is assigned to"""
    return [str(n["login"]) for n in issue["assignees"]["nodes"]]


def by_trusted(comment: dict[str, Any], bot_login: str | None) -> bool:
    """A comment by an OWNER, MEMBER, or COLLABORATOR, or by the --bot-login (D-16): the
    only authors whose hand-off or verified marker counts"""
    return trusted(login(comment.get("author")), str(comment.get("authorAssociation") or "NONE"), bot_login)


# Spec 144: a maintainer's choice recorded on an item with no needs-decision question, which
# `shipmill decision note` writes as its decision-note marker (spec 160 section 2) and this module
# alone reads (the package loads it to read back). DECISION_NOTE_MARKER and NOTE_* are the legacy
# note's form, read by part 4's migration alone (legacy_decision_note)
DECISION_NOTE_MARKER = "<!-- shipmill:decision-note -->"
NOTE_BY = re.compile(rf"^Decided by `@({model.LOGIN.pattern})`, recorded by (\S.*)$")
NOTE_CHOICE = "Choice: "
NOTE_UNTIL = "Until: "


def decision_note(body: str) -> dict[str, Any] | None:
    """S-144-3, S-160-32: a decision note's `by`, `choice`, and `until` (None without one), its
    decision-note marker's keys as the command was given them: the pair that opens body; None for
    anything else, so a note out of its form counts for nothing"""
    found = question_family.note(body)
    return None if found is None else {"by": found.by, "choice": found.choice, "until": found.until}


def legacy_decision_note(body: str) -> dict[str, Any] | None:
    """The legacy note's `by`, `choice`, and `until` (spec 144 before spec 160): its first line
    the marker and past it exactly the `Decided by` line, one `Choice:` line, and at most one
    `Until:` line, blank lines and the agent marker aside; None for anything else. No reader
    calls it: part 4's migration does (spec 160 section 6)"""
    if first_line(body) != DECISION_NOTE_MARKER:
        return None
    # spec 160 part 3b-1: past the agent marker's visible line; 3b-2 moves the note onto its marker
    lines = [ln.strip() for ln in unsigned(body).lstrip().split("\n")[1:]]
    lines = [ln for ln in lines if ln and AGENT_MARKER.fullmatch(ln) is None]
    if not lines:
        return None
    by = NOTE_BY.fullmatch(lines[0])
    if by is None:
        return None
    choice: str | None = None
    until: str | None = None
    for line in lines[1:]:
        if line.startswith(NOTE_CHOICE) and choice is None:
            choice = line[len(NOTE_CHOICE) :].strip()
        elif line.startswith(NOTE_UNTIL) and until is None and choice is not None:
            until = line[len(NOTE_UNTIL) :].strip()
        else:
            return None
    if not choice or until == "":
        return None
    return {"by": by.group(1), "choice": choice, "until": until}


def decision_notes(issue: dict[str, Any], bot_login: str | None) -> list[dict[str, Any]]:
    """S-144-3: the item's decision notes, oldest first, each with its `at` (createdAt), from
    the comments read: only a trusted author's (D-16), so an outsider's marker counts for nothing"""
    found: list[dict[str, Any]] = []
    for comment in issue["comments"]["nodes"]:
        note = decision_note(comment["body"] or "")
        if note is not None and by_trusted(comment, bot_login):
            found.append({**note, "at": comment.get("createdAt")})
    return found


def decided_note(issue: dict[str, Any], bot_login: str | None) -> dict[str, Any] | None:
    """S-144-4: the newest of decision_notes, a row's `decided`; None without one"""
    notes = decision_notes(issue, bot_login)
    return notes[-1] if notes else None


def decided_text(decided: dict[str, Any]) -> str:
    """S-144-4: what the text output appends to a row's note for its `decided`"""
    until = decided.get("until")
    return f"decided: {decided['choice']}" + (f"; until {until}" if until else "")


# Spec 158: the triage read's facts, apart from its state rule. A read node becomes an
# issue's `model.ItemFacts`: its labels, relations and each comment's markers, never a body's or a
# comment's text. Which comment counts (the newest trusted, a reply after a question) stays the
# rule's (D-16), so a remark keeps every comment's author and time


# Spec 160 part 3d: the comment mark each thread kind's opening pair gives; a close-confirmed
# comment has none, close_confirmed reading its node
THREAD_MARKS: Mapping[str, model.CommentMark] = {
    thread_marks.HANDOFF: model.CommentMark.HANDOFF,
    thread_marks.STILL_WAITS: model.CommentMark.STILL_WAITS,
    thread_marks.VERIFIED: model.CommentMark.VERIFIED,
    thread_marks.CHECK: model.CommentMark.CHECK,
    thread_marks.VETO_HANDLED: model.CommentMark.VETO_HANDLED,
}


def comment_mark(body: str, marker: str) -> model.CommentMark | None:
    """The marker a comment's first line carries, as this read tells them apart; None for a
    plain comment, a person's whatever its first word (a veto is its reading's, spec 160
    section 3)"""
    if verdict_marks.is_verdict(body):
        return model.CommentMark.TRIAGE
    if is_question(body):
        return model.CommentMark.QUESTION
    if is_relay(body):
        return model.CommentMark.RELAY
    if is_decided(body):
        return model.CommentMark.DECIDED
    if decision_note(body) is not None:
        return model.CommentMark.NOTE
    thread = thread_marks.kind(body)
    if thread is not None and thread in THREAD_MARKS:
        return THREAD_MARKS[thread]
    if command_marks.is_status(body):
        return model.CommentMark.STATUS
    return None


def relay_mark(body: str, asked: Sequence[str] = ()) -> model.RelayMark | None:
    """#2915: what a relay's marker names and whether it is a counted veto, as relayed_veto reads
    it (D-103): its by=, and veto=yes with no refused=; None for a body no relay marker opens.
    #2922: bound to ``asked``, the bodies of the question comments before it, oldest first: for
    each, the reason it isn't counted against that question, its refused=, or None, as
    relay_refused_to reads it"""
    relay = question_family.relay(body, question_family.REPO)
    if relay is None:
        return None
    return model.RelayMark(relay.by, relay.refused is None and relay.veto, tuple(relay.refused for _ in asked))


def author_of(node: Mapping[str, Any]) -> model.Author:
    """Spec 158: who wrote a node, its login as login() spells it, its association, and whether
    GitHub gave it as a Bot; an association GitHub doesn't give is refused"""
    association = str(node.get("authorAssociation") or "NONE")
    author = node.get("author") or {}
    try:
        return model.Author(login(author), model.Association(association), author.get("__typename") == "Bot")
    except ValueError as error:
        raise ReleaseError(f"an author association GitHub doesn't give: {association!r}") from error


def remark(
    comment: Mapping[str, Any],
    number: int,
    marker: str,
    repo: tuple[str, str],
    asked: Sequence[str] = (),
    held: Sequence[model.ItemRef] = (),
    app: str | None = None,
) -> model.Remark:
    """Spec 158: one comment as this read parses it: its author, time, agent marker, marker, what
    the marker says, and the items it holds the issue on (``held``, hold_refs' reading of it among
    the item's comments, S-160-23); a person's veto and done report are its reading's
    (readings.remark_readings), never its text's; a relay is bound to ``asked``, the
    bodies of the question comments before it (relay_mark, #2922). D-62: where the App is set
    (``app``, its login), a comment carrying the agent marker by anyone else is a person's, its
    pairs none, so a person who pastes the agent line counts for nothing as shipmill"""
    body = str(comment.get("body") or "")
    author = author_of(comment)
    own = own_text(body, author, app)
    pasted = by_agent(body) and not own
    mark = None if pasted else comment_mark(body, marker)
    verdict = marker_verdict(body, "/".join(repo)) if mark is model.CommentMark.TRIAGE else None
    note = decision_note(body) if mark is model.CommentMark.NOTE else None
    decision = None if note is None else model.DecisionNote(note["by"], note["choice"], note["until"])
    handed = thread_marks.handoff(body, "/".join(repo)) if mark is model.CommentMark.HANDOFF else None
    step = None if handed is None else handed.step
    at = timestamp(str(comment.get("createdAt"))).astimezone(UTC)
    marks, malformed = text_marks(body, author, at, repo, app)
    return model.Remark(
        author,
        at,
        own,  # #2915: the marker on a line of its own, as by_person reads it, by the App where set (D-62)
        mark,
        verdict,
        decision,
        None if step is None else model.HandOff(step),
        tuple(dict.fromkeys(held)),
        relay_mark(body, asked) if mark is model.CommentMark.RELAY else None,
        None if pasted else revert_mark(body),
        thread_marks.check(body) if mark is model.CommentMark.CHECK else None,
        comment_id(comment),
        edited_at(comment),
        marks,
        malformed,
    )


def own_text(body: str, author: model.Author, app: str | None) -> bool:
    """D-62: whether a text is shipmill's own: it carries the agent marker on a line of its own,
    and where the App is set (``app``, its login), the App wrote it"""
    return by_agent(body) and (app is None or author.login.lower() == app.lower())


def text_marks(
    body: str, author: model.Author, at: dt.datetime, repo: tuple[str, str], app: str | None = None
) -> tuple[tuple[model.Marker, ...], tuple[model.Malformed, ...]]:
    """Spec 160 part 3: a text's markers and malformed lines, as the codec parses them (S-160-6:
    a text without the agent marker holds none; D-62: where the App is set, ``app``, a text by
    anyone else holds none either)"""
    found = marker_text.parse(body, author, at, "/".join(repo), app=app)
    return (
        tuple(m for m in found if isinstance(m, model.Marker)),
        tuple(m for m in found if isinstance(m, model.Malformed)),
    )


def comment_id(node: Mapping[str, Any]) -> int | None:
    """A comment's databaseId; None where the read didn't ask for it"""
    found = node.get("databaseId")
    if found is None:
        return None
    if type(found) is not int or found < 1:
        raise ReleaseError(f"a comment's databaseId is a whole number from 1, got {found!r}")
    return found


def edited_at(node: Mapping[str, Any]) -> dt.datetime | None:
    """A text's lastEditedAt in UTC; None when never edited or not read"""
    found = node.get("lastEditedAt")
    return None if not found else timestamp(str(found)).astimezone(UTC)


def body_facts(node: Mapping[str, Any], repo: tuple[str, str], app: str | None = None) -> model.TextFacts | None:
    """Spec 160 part 3: an item's body as the prose rule reads it, its native facts and markers,
    never its text; None for a read that gave no body or no createdAt. D-62: where the App is set
    (``app``), a body by anyone else is a person's, whatever lines it carries"""
    body, created = node.get("body"), node.get("createdAt")
    if not isinstance(body, str) or not created:
        return None
    author = author_of(node)
    at = timestamp(str(created)).astimezone(UTC)
    marks, malformed = text_marks(body, author, at, repo, app)
    own = own_text(body, author, app)
    return model.TextFacts(model.CommentRef(None), author, at, edited_at(node), own, marks, malformed)


def remarks(
    comments: Sequence[Mapping[str, Any]], number: int, marker: str, repo: tuple[str, str], app: str | None = None
) -> tuple[model.Remark, ...]:
    """Spec 158: an item's comments, oldest first, as remark parses each, a relay bound to every
    question comment before it (as question reads one: its first line the marker, #2922), the
    App's login, ``app``, telling shipmill's own from a person's (D-62)"""
    found: list[model.Remark] = []
    asked: list[str] = []
    held = item_holds(comments, number, repo, app)
    for i, comment in enumerate(comments):
        found.append(remark(comment, number, marker, repo, tuple(asked), held.get(i, ()), app))
        if found[-1].mark is model.CommentMark.QUESTION:  # asked_at's question
            asked.append(str(comment.get("body") or ""))
    return tuple(found)


def item_holds(
    comments: Sequence[Mapping[str, Any]], number: int, repo: tuple[str, str], app: str | None = None
) -> dict[int, tuple[model.ItemRef, ...]]:
    """hold_refs by comment: the items each comment of the item holds it on, by its index, the
    App's login, ``app``, telling shipmill's own from a person's (D-62)"""
    own = model.ItemRef("/".join(repo), number)
    found = command_marks.holds([said(c) for c in comments], "/".join(repo), app)
    kept = {i: tuple(r for r in refs if r != own) for i, refs in found.items()}
    return {i: refs for i, refs in kept.items() if refs}


def revert_mark(body: str) -> model.RevertMark | None:
    """#2920: the revert a comment's opening pair records (spec 160, as reverts reads it),
    whoever wrote it; None for any other comment"""
    return command_marks.reverted(body)


def relation_refs(issue: Mapping[str, Any], field: str) -> tuple[model.ItemRef, ...]:
    nodes = (issue.get(field) or {}).get("nodes", [])
    return tuple(dict.fromkeys(model.ItemRef(n["repository"]["nameWithOwner"], int(n["number"])) for n in nodes))


def opened(node: Mapping[str, Any]) -> tuple[bool, str | None]:
    """Whether a node is open, and when it closed: a node read without `state` is an open one,
    as the open issues' connection reads them"""
    state = node.get("state", "OPEN")
    if state not in ("OPEN", "CLOSED", "MERGED"):
        raise ReleaseError(f"#{node.get('number')}: a state GitHub doesn't give: {state!r}")
    closed = node.get("closedAt") if state != "OPEN" else None
    if state != "OPEN" and not isinstance(closed, str):
        raise ReleaseError(f"#{node.get('number')}: a closed item needs its closedAt")
    return state == "OPEN", closed


def served(body: str) -> model.GoalRef | None:
    """The goal a pull request's body's `Serves:` line names first (its `## Plan`, read so until
    #2983); None without one"""
    serves = VERDICT_SERVES.search(body)
    return None if serves is None else model.GoalRef.parse(GOAL_IDS.findall(serves[1])[0])


def issue_goal(issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> model.GoalRef | None:
    """The goal an issue serves first: shipmill's own body (own_body) by its `item serves=` pair
    alone; a person's by the `read serves=` reading bound to it (readings.node_reading), never
    its `Serves:` line"""
    if own_body(issue, bot_login):
        found = item_marks.read(str(issue.get("body") or ""), "/".join(repo))
        return found.serves[0] if found is not None and found.serves else None
    reading = readings.node_reading(issue, "/".join(repo), bot_login)
    goals = () if reading is None else reading.values.get("serves", ())
    first = goals[0] if isinstance(goals, tuple) and goals else None
    return first if isinstance(first, model.GoalRef) else None


def issue_facts(
    issue: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> model.ItemFacts:
    """Spec 158: an issue's facts from the triage read's node: its title, updatedAt, labels,
    author, `Serves:` goal, the items it waits on (its blocked-by relations and its body's
    Depends on lines, whatever their state), its parent, sub-issues and the pull requests that
    close it whole, the pull requests of its repo its timeline links (#2920), each comment's
    remark, its assignees and its milestone (#2922). No body or comment text, no state and no
    trust. D-62: where the --bot-login names the App, only the App's text is shipmill's own"""
    app = readings.app_of(bot_login)
    ref = model.ItemRef("/".join(repo), int(issue["number"]))
    open_, closed = opened(issue)
    lines = tuple(model.ItemRef(f"{o}/{n}", k) for o, n, k in recorded_depends(issue, repo, bot_login))
    blocked = tuple(r for r in relation_refs(issue, "blockedBy") if r != ref)
    waits = tuple(r for r in dict.fromkeys((*blocked, *lines)) if r != ref)
    parent = issue.get("parent")
    pulls = linked_pulls(issue, repo, bot_login)
    closes = tuple(model.ItemRef(ref.repo, p.number) for p in pulls if p.link is model.PullLink.WHOLE)
    children = tuple(r for r in relation_refs(issue, "subIssues") if r != ref)
    body = body_facts(issue, repo, app)
    found = item_marks.of_text(body)  # builds and evidence: the item cache reads them from its marks rows
    return model.ItemFacts(
        ref,
        model.Kind.ISSUE,
        open=open_,
        title=str(issue["title"]),
        updated_at=issue.get("updatedAt"),
        closed_at=closed,
        goal=issue_goal(issue, repo, bot_login),
        waits_on=waits,
        parent=None if not parent else model.ItemRef(parent["repository"]["nameWithOwner"], int(parent["number"])),
        children=children,
        closes=tuple(dict.fromkeys(closes)),
        labels=issue_labels(issue),
        author=author_of(issue),
        comments=remarks(issue["comments"]["nodes"], ref.number, marker, repo, app),
        blocked_by=blocked,
        depends=depends_facts(issue, repo, bot_login, model.Kind.ISSUE),
        pulls=pulls,
        assignees=tuple(str(n["login"]) for n in (issue.get("assignees") or {}).get("nodes", [])),
        milestone=(issue.get("milestone") or {}).get("title"),
        closed_as=None if open_ or not issue.get("stateReason") else model.Closed(issue["stateReason"]),
        check=has_check(issue, bot_login),
        child_count=None if issue.get("subIssues") is None else len(children),
        builds=None if found is None else found.builds,
        evidence=() if found is None else tuple(r for r in found.evidence if r != ref),
        body=body,
    )


def evidence_refs(body: str, ref: model.ItemRef) -> tuple[model.ItemRef, ...]:
    """#2923: the items the `item evidence=` pair that opens an opportunity's body names, as
    product intake writes it (spec 160), a plain #N one of the item's own repo; the item itself
    is none. An `## Evidence` section under it is for people and counts for nothing"""
    found = item_marks.read(body, ref.repo)
    return () if found is None else tuple(r for r in found.evidence if r != ref)


def readable_facts(
    issue: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> model.ItemFacts | None:
    """#2915: issue_facts, or None for an issue whose facts the model refuses (a login GitHub
    gives that model.LOGIN doesn't take, such as an Enterprise managed user's with an
    underscore, or any other value its validation rejects): the triage read gates that issue by
    its text (gated) and writes it no cache row, and reads every other issue as before"""
    try:
        return issue_facts(issue, repo, marker, bot_login)
    except ReleaseError, ValueError:
        return None


def close_event(issue: Mapping[str, Any]) -> model.CloseEvent | None:
    """#2921: a closed issue's last close from the closed issues' read, never its closer's
    message: when, who (as login() spells it), and the pull request or commit that closed it;
    None when the read gave no close event"""
    events = issue["timelineItems"]["nodes"]
    if not events:
        return None
    event = events[0]
    moment = event.get("createdAt")
    closer = event.get("closer")
    pull = commit = None
    if closer is not None:
        kind = closer.get("__typename")
        if kind == "PullRequest":
            pull = int(closer["number"])
        elif kind == "Commit" and isinstance(closer.get("abbreviatedOid"), str):
            commit = closer["abbreviatedOid"]
        else:
            raise ReleaseError(f"#{issue['number']}: a closer the read doesn't take: {closer!r}")
    at = timestamp(moment).astimezone(UTC) if moment else None
    return model.CloseEvent(at, login(event.get("actor")), pull, commit)


def closed_facts(
    issue: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> model.ItemFacts:
    """#2921, spec 158: a closed issue's facts from the closed issues' read: its title, labels,
    how it closed, whether its body has a ## Check, its last close (close_event), the forge's
    count of its sub-issues when the read asked for it, and each comment's remark, back to its
    close. No body, comment or commit text; what that read doesn't give stays empty"""
    ref = model.ItemRef("/".join(repo), int(issue["number"]))
    reason = issue.get("stateReason")
    count = (issue.get("subIssues") or {}).get("totalCount")
    app = readings.app_of(bot_login)
    held = item_holds(issue["comments"]["nodes"], ref.number, repo, app)
    return model.ItemFacts(
        ref,
        model.Kind.ISSUE,
        open=False,
        title=str(issue["title"]),
        labels=issue_labels(issue),
        comments=tuple(
            remark(c, ref.number, marker, repo, held=held.get(n, ()), app=app)
            for n, c in enumerate(issue["comments"]["nodes"])
        ),
        closed_as=None if not reason else model.Closed(reason),
        check=has_check(issue, bot_login),
        close=close_event(issue),
        child_count=None if count is None else int(count),
    )


def readable_closed(
    issue: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> model.ItemFacts | None:
    """closed_facts, or None for a closed issue whose facts the model refuses, as readable_facts:
    classify_closed reads that one by its text"""
    try:
        return closed_facts(issue, repo, marker, bot_login)
    except ReleaseError, ValueError:
        return None


# Spec 158: a pull request's own read, as the item cache reads one in full: the facts the list read
# gives and its head, base, draft, merge state, check rollup, fork, assignees and comments
PULL_FACTS = (
    "number title body createdAt lastEditedAt state closedAt updatedAt "
    + AUTHOR
    + " labels(first: 100) { nodes { name } } headRefOid baseRefName isDraft mergeStateStatus"
    + " isCrossRepository assignees(first: 100) { nodes { login } }"
    + " commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }"
    + " comments(last: 50) { nodes { "
    + COMMENT
    + " } }"
)


def pull_facts(
    pull: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> model.ItemFacts:
    """Spec 158: a pull request's facts from a PULL_FACTS node: its title, updatedAt, labels,
    author, assignees, `Serves:` goal, what it depends on (pull_depends, S-160-23), head, base,
    draft, merge state, check rollup and fork, and each comment's remark. No body or comment text"""
    ref = model.ItemRef("/".join(repo), int(pull["number"]))
    open_, closed = opened(pull)
    commits = (pull.get("commits") or {}).get("nodes") or []
    rollup = ((commits[0].get("commit") or {}).get("statusCheckRollup") or {}).get("state") if commits else None
    # S-160-23: a pull request has no blocked-by relation: its reading's depends= and its waits-on pairs
    waits = tuple(model.ItemRef(f"{o}/{n}", k) for o, n, k in pull_depends(pull, repo, bot_login))
    return model.ItemFacts(
        ref,
        model.Kind.PULL,
        open=open_,
        title=str(pull["title"]),
        updated_at=pull.get("updatedAt"),
        closed_at=closed,
        goal=served(pull.get("body") or ""),
        waits_on=waits,
        labels=issue_labels(pull),
        author=author_of(pull),
        comments=remarks(pull["comments"]["nodes"], ref.number, marker, repo, readings.app_of(bot_login)),
        pull=model.PullFacts(
            str(pull["headRefOid"]),
            str(pull["baseRefName"]),
            pull["isDraft"] is True,
            model.MergeState(pull["mergeStateStatus"]),
            None if rollup is None else model.Rollup(rollup),
            pull["isCrossRepository"] is True,
        ),
        assignees=tuple(str(a["login"]) for a in pull["assignees"]["nodes"]),
        closed_as=None if open_ else model.Closed.MERGED if pull["state"] == "MERGED" else model.Closed.UNMERGED,
        depends=depends_facts(pull, repo, bot_login, model.Kind.PULL),
        body=body_facts(pull, repo, readings.app_of(bot_login)),
    )


def record_facts(
    issues: Sequence[dict[str, Any]],
    repo: tuple[str, str],
    marker: str,
    read_at: dt.datetime,
    bot_login: str | None = None,
) -> None:
    """Spec 158: write the facts of each issue read in full (its native relations read too) to
    the item cache of the checkout this runs in; outside a checkout there is none, and a cache
    that can't be written says why on stderr"""
    from shipmill import item_cache  # the adapter reads this module for its own full reads

    folder = item_cache.state_folder(Path.cwd())
    if folder is None:
        return
    whole: list[model.ItemFacts] = []
    refused: list[model.ItemRef] = []  # #2915: an earlier read's row of each is dropped, never served stale
    for i in issues:
        if not all(field in i for field in NATIVE_SCHEMA):
            continue
        facts = readable_facts(i, repo, marker, bot_login)
        if facts is not None:
            whole.append(facts)
        else:
            refused.append(model.ItemRef("/".join(repo), int(i["number"])))
    why = item_cache.record(folder, whole, read_at, refused)
    if why is not None:
        sys.stderr.write(f"item cache: read-only: {why}\n")


def done_report(
    comment: dict[str, Any], people: Sequence[str], bot_login: str | None, read: model.Marker | None
) -> bool:
    """A comment whose reading, ``read``, records `done=yes` (spec 017, spec 160 section 3), by
    one of the item's assignees or a trusted author: the person says their part is finished. A
    typed "done" no reading covers reports nothing"""
    if not readings.says(read, "done"):
        return False
    author = login(comment.get("author"))
    return any(same_login(author, p) for p in people) or by_trusted(comment, bot_login)


def no_assignee_note(issue: dict[str, Any]) -> str:
    """NO_ASSIGNEE's note: the label that makes it a person's item"""
    return labels_assignee_note(issue_labels(issue))


def labels_assignee_note(labels: model.Labels) -> str:
    """no_assignee_note over an item's labels (#2922)"""
    if HUMAN_LABEL in labels:
        return "labelled human, no assignee"
    shown = " ".join(label.key for label in labels.prefixed(ROLE_PREFIX))
    return f"labelled {shown}, no assignee"


def assign_note(users: tuple[str, ...], roles: list[str], undefined: list[str]) -> str:
    """ASSIGN_DUE's note (spec 036): whom to assign, for which roles, and each role no
    --role flag gives, which fell back to the maintainer"""
    note = " ".join(f"@{u}" for u in users) + " (" + " ".join(f"{ROLE_PREFIX}{r}" for r in roles) + ")"
    return "; ".join([f"assign {note}", *(f"{ROLE_PREFIX}{r} undefined" for r in undefined)])


def person_state(
    person: Person,
    since: dt.datetime | None,
    shown: str,
    teams: tuple[str, ...] = (),
    merges: Sequence[tuple[int, str]] = (),
) -> tuple[str, str]:
    """A person's item with nothing holding it: HANDOFF_DUE until a trusted hand-off comes
    after its newest hold closed (``since``, None when it never had one), then WITH_PERSON
    until a done report follows the newest such hand-off, then VERIFY_DUE. ``teams``, its
    roles' teams (spec 036), are named with its assignees. ``merges``, each merged pull
    request linking it (not reverted) with its mergedAt: one merged after the newest hand-off
    reads STALE_HANDOFF where it would read WITH_PERSON (#1871), until a still-waits comment
    after the newest such merge. ``person`` holds the comments' hand-offs, done reports and
    still-waits comments, as person_text or person_facts read them (#2922)"""
    who = " ".join([*(f"@{p}" for p in person.people), *teams])
    handoffs = [(i, at) for i, at in person.handoffs if since is None or at > since]
    if not handoffs:
        return "HANDOFF_DUE", " ".join(part for part in (f"for {who}", shown) if part)
    newest, handed = handoffs[-1]
    for i, author in reversed(person.done):
        if i > newest:
            return "VERIFY_DUE", f"done reported by @{author}"
    after = {n: timestamp(at) for n, at in merges if timestamp(at) > handed}
    if after and not person.waits_after(max(after.values())):
        # #1871: the handed work may be done on main: a session reads those PRs against its steps
        return "STALE_HANDOFF", " ".join(f"#{n}" for n in sorted(after)) + " merged after the hand-off"
    return "WITH_PERSON", f"with {who} since {handed.strftime(GITHUB_TIME)}"


GITHUB_TIME = "%Y-%m-%dT%H:%M:%SZ"  # a comment's createdAt, as GitHub gives it


@dataclass(frozen=True)
class Parent:
    """#2922: what the triage read gives of an issue's sub-issue parent beside its reference: its
    state, when it closed, and its milestone's title, the parent's own facts, which the person
    readings take as context (parent_read), as holds_facts takes its relations' states"""

    state: str | None
    closed_at: str | None
    milestone: str | None


def parent_read(issue: Mapping[str, Any]) -> Parent | None:
    """#2922: an issue's parent as the read gave it; None without one"""
    parent = issue.get("parent")
    if not parent:
        return None
    return Parent(parent.get("state"), parent.get("closedAt"), (parent.get("milestone") or {}).get("title"))


@dataclass(frozen=True)
class Person:
    """#2922: what classify_open reads of a person's item (spec 017, spec 036) and of a build
    issue's milestone (spec 022): its roles (item_roles), its assignees (a person's item's), NO_ASSIGNEE's note, the
    OFF_MILESTONE note (off_milestone), STALE_HANDOFF's for a closed parent (stale_handoff), and
    its comments' trusted hand-offs (each with its index and time), done reports (index and
    author, done_report) and counted still-waits comments' times (still_waits). person_text reads
    them from an issue's text, person_facts from its facts; tests/test_s158_triage_person.py
    holds the two equal"""

    roles: tuple[str, ...]
    people: tuple[str, ...]
    unassigned: str
    missed: str | None
    stale: str | None
    handoffs: tuple[tuple[int, dt.datetime], ...]
    done: tuple[tuple[int, str], ...]
    still: tuple[dt.datetime, ...]

    def waits_after(self, since: dt.datetime) -> bool:
        """still_waits: a counted still-waits comment created after ``since``"""
        return any(at > since for at in self.still)


def person_text(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> Person:
    """Person from an issue's node, its labels', assignees' and comments' text"""
    comments = issue["comments"]["nodes"]
    read = readings.node_each(comments, "/".join(repo), bot_login)
    roles = item_roles(issue)
    people = assignees(issue) if roles else []  # a person's item's alone, as classify_open reads them
    stale = stale_handoff(issue, bot_login)
    return Person(
        tuple(roles),
        tuple(people),
        no_assignee_note(issue) if roles else "",
        off_milestone(issue, repo),
        None if stale is None else stale[1],
        tuple(
            (i, timestamp(c["createdAt"]).astimezone(UTC))
            for i, c in enumerate(comments)
            if thread_marks.opens(c["body"], thread_marks.HANDOFF) and by_trusted(c, bot_login)
        ),
        tuple(
            (i, login(c.get("author")))
            for i, (c, r) in enumerate(zip(comments, read, strict=True))
            if done_report(c, people, bot_login, r)
        ),
        tuple(
            timestamp(c["createdAt"]).astimezone(UTC)
            for c in comments
            if still_waits([c], bot_login, dt.datetime.min.replace(tzinfo=UTC))
        ),
    )


def person_facts(facts: model.ItemFacts, bot_login: str | None, parent: Parent | None) -> Person:
    """#2922, S-158-6: Person from an issue's facts, reading no text; ``parent``, its parent's
    state, close and milestone as the read gave them (parent_read), is None exactly when the
    facts name no parent"""
    if (parent is None) != (facts.parent is None):
        raise ReleaseError(f"{facts.ref}: its parent's read and its facts' parent disagree")
    roles = label_roles(facts.labels)
    people = facts.assignees if roles else ()
    still = tuple(
        r.at
        for r in facts.comments
        if r.mark is model.CommentMark.STILL_WAITS and trusted(r.author.login, r.author.association.value, bot_login)
    )
    missed = stale = None
    if facts.parent is not None and parent is not None:
        if facts.parent.repo.lower() == facts.ref.repo.lower() and parent.milestone not in (None, facts.milestone):
            where = f"milestone {facts.milestone}" if facts.milestone is not None else "no milestone"
            missed = f"parent #{facts.parent.number} is in milestone {parent.milestone}, this is in {where}"
        closed = parent.closed_at
        waits = closed is not None and any(at > timestamp(closed) for at in still)
        if parent.state == "CLOSED" and roles and not waits:
            stale = f"parent {facts.parent} closed"

    def counts(r: model.Remark) -> bool:
        return trusted(r.author.login, r.author.association.value, bot_login)

    read = readings.remark_readings(facts.comments, bot_login)

    def done(r: model.Remark) -> bool:  # done_report over a remark: its reading's done=yes
        return r.id is not None and readings.says(read.get(r.id), "done")

    return Person(
        tuple(roles),
        people,
        labels_assignee_note(facts.labels) if roles else "",
        missed,
        stale,
        tuple((i, r.at) for i, r in enumerate(facts.comments) if r.mark is model.CommentMark.HANDOFF and counts(r)),
        tuple(
            (i, r.author.login)
            for i, r in enumerate(facts.comments)
            if done(r) and (any(same_login(r.author.login, p) for p in people) or counts(r))
        ),
        still,
    )


@dataclass(frozen=True)
class Decisions:
    """#2922: what classify_open reads of an issue's decisions: whether it is a goal's plan
    (goal_plan), a proposed goal (goal_proposal), the pool review's record (pool_record), opened
    by the App (apps), and the newest relay after its question with who answered and why it is
    not counted against that question, or None when it counts (relayed, relay_refused; D-93).
    decisions_text reads them from an issue's text, decisions_facts from its facts, the relay's
    refusal bound to each question when the facts were extracted"""

    plan: bool
    proposal: bool
    pool: bool
    app: bool
    relay: tuple[int, str, str | None] | None


def decisions_text(issue: dict[str, Any], marker: str, bot_login: str | None) -> Decisions:
    """Decisions from an issue's node, its comments' text"""
    tuples = comment_tuples(issue, bot_login)
    relay = relayed(tuples, bot_login)
    return Decisions(
        goal_plan(issue, marker, bot_login),
        goal_proposal(issue, bot_login),
        pool_record(issue, bot_login),
        apps(issue, bot_login),
        None if relay is None else (*relay, relay_refused(tuples, bot_login, relay[0])),
    )


def decisions_facts(facts: model.ItemFacts, bot_login: str | None) -> Decisions:
    """#2922, S-158-6: Decisions from an issue's facts, reading no text: the question by the
    reader's trust rule (asked_at, D-16), and the relay's refusal against it as its remark holds
    it, bound to the question comments before it when the facts were extracted"""
    author = facts.author or model.Author(GHOST, model.Association.NONE)
    opened_by = trusted(author.login, author.association.value, bot_login)
    verdicts = [
        r.verdict
        for r in facts.comments
        if r.verdict is not None and trusted(r.author.login, r.author.association.value, bot_login)
    ]
    relay = None
    asked = asked_at(facts.comments, bot_login)
    if asked is not None and bot_login is not None:
        for i in range(len(facts.comments) - 1, asked, -1):
            r = facts.comments[i]
            if r.relay is not None and same_login(r.author.login, bot_login):
                # the question's place among the question comments before the relay
                place = sum(1 for q in facts.comments[:asked] if q.mark is model.CommentMark.QUESTION)
                if place >= len(r.relay.refusals):
                    raise ReleaseError(f"{facts.ref}: a relay holds no refusal for its question")
                relay = (i, r.relay.by, r.relay.refusals[place])
                break
    return Decisions(
        PLAN_LABEL in facts.labels and bool(verdicts) and verdicts[-1].plan,
        GOAL_PROPOSAL_LABEL in facts.labels and opened_by,
        POOL_REVIEW_LABEL in facts.labels and opened_by,
        bot_login is not None and same_login(author.login, bot_login),
        relay,
    )


def remark_notes(remarks: Sequence[model.Remark], bot_login: str | None) -> list[dict[str, Any]]:
    """#2922: decision_notes over remarks, each a trusted author's (D-16), with its `at`"""
    return [
        {"by": r.decision.by, "choice": r.decision.choice, "until": r.decision.until, "at": r.at.strftime(GITHUB_TIME)}
        for r in remarks
        if r.decision is not None and trusted(r.author.login, r.author.association.value, bot_login)
    ]


PROJECT_LABEL = "project"
PROJECT_HELD_LABEL = "held"
CHECK_TITLE = "Check: "
CHECK_SECTION = re.compile(r"^##[ \t]+Check[ \t]*$", re.MULTILINE)


def node_labels(node: dict[str, Any]) -> model.Labels:
    return model.Labels.of(str(n["name"]) for n in ((node.get("labels") or {}).get("nodes") or []))


def is_check(node: dict[str, Any]) -> bool:
    """spec 042's check issue, as intake_state.py reads a project's: a title starting `Check: `
    and the `item check=yes` pair that opens shipmill's body (spec 160); its `## Check` section
    is for people"""
    if not str(node.get("title") or "").startswith(CHECK_TITLE):
        return False
    found = item_marks.read(node.get("body") or "", item_marks.HOME)
    return found is not None and found.check


def held_head(node: dict[str, Any]) -> bool:
    """S-106-16: a project's head reading held, as intake_state.py --projects reads it: labelled
    project, and labelled held or with no check issue among its sub-issues (every page read by
    then). Read without sub-issues (a forge that refused them), a head unlabelled held reads as
    any parent: no check issue can be told there"""
    names = node_labels(node)
    if PROJECT_LABEL not in names:
        return False
    if PROJECT_HELD_LABEL in names:
        return True
    subs = node.get("subIssues")
    return subs is not None and not any(is_check(sub) for sub in subs.get("nodes") or [])


def held_projects(issues: list[dict[str, Any]], repo: tuple[str, str]) -> dict[int, str]:
    """S-106-16: the note `project #<head> held` for each open held head of the repo, each of
    its open sub-issues, and each open sub-issue of a check issue under a head labelled held
    (the parts two levels deep), read from the open issues' own sub-issues, so the query reads
    no parent's; every other issue reads as any parent does. The labels aren't checked for
    their author: a hold only stops work, and only someone with write access makes an issue
    another's sub-issue"""
    here = f"{repo[0]}/{repo[1]}".lower()
    by_number = {int(i["number"]): i for i in issues}

    def own_open(node: dict[str, Any]) -> bool:
        where = str((node.get("repository") or {}).get("nameWithOwner") or here).lower()
        return where == here and node.get("state") == "OPEN"

    found: dict[int, str] = {}
    for issue in issues:
        if not held_head(issue):
            continue
        note = f"project #{issue['number']} held"
        found[int(issue["number"])] = note
        labelled = PROJECT_HELD_LABEL in node_labels(issue)
        for sub in (issue.get("subIssues") or {}).get("nodes") or []:
            if not own_open(sub):
                continue
            found.setdefault(int(sub["number"]), note)
            check = by_number.get(int(sub["number"]))
            if labelled and check is not None and is_check(sub):
                for part in (check.get("subIssues") or {}).get("nodes") or []:
                    if own_open(part):
                        found.setdefault(int(part["number"]), note)
    return found


class Started:
    """#1802: a started project, its head open, not held, with an open check issue of this
    repo among its sub-issues. ``done`` once its work is: every part closed (the head's other
    sub-issues and the check issue's), no pull request linked to the head open, and, with no
    part filed, one of them merged (the head built like any issue, its PRs saying
    `Part of #<head>`). ``ends`` are the parts' closes and those PRs' merges"""

    def __init__(self, head: int, check: int, done: bool, ends: list[str], progress: str) -> None:
        self.head, self.check, self.done, self.ends, self.progress = head, check, done, ends, progress

    def head_note(self) -> str:
        return f"project #{self.head}: check #{self.check} due {self.progress}"

    def waits_note(self) -> str:
        return f"project #{self.head}: check waits on its work {self.progress}"


class Work:
    """#1802: a started project's work as project_work reads it: whether it is done, the head's
    merged pull requests that count, whether one linked to it is open, and the note on its progress"""

    def __init__(self, done: bool, merged: list[int], opened: bool, progress: str) -> None:
        self.done, self.merged, self.opened, self.progress = done, merged, opened, progress


def project_work(
    head: dict[str, Any], parts: Sequence[dict[str, Any]], bot_login: str | None, unmerged: Callable[[int], bool]
) -> Work:
    """#1802, S-106-29: a started project's work is done once every part is closed, no pull
    request linked to the head is open, and, with no part filed, one of them merged (the head
    built like any issue, its PRs saying `Part of #<head>`). A merged PR whose revert the
    --bot-login reopened the head over is no merged work while the revert stands, that is
    unless ``unmerged`` says the revert was closed unmerged (spec 079, as classify_open reads
    it), and the revert itself is no work of the head's. Read from the head's timelineItems
    (linked_prs) and comments; intake_state.py --projects reads its heads with it too"""
    opens = [p.get("state") == "OPEN" for p in parts]
    return work_rule(linked_prs(head, bot_login), reverts(head, bot_login), opens, unmerged)


def work_rule(
    linked: Sequence[tuple[int, str, bool]],
    standing: Mapping[int, int],
    opens: Sequence[bool],
    unmerged: Callable[[int], bool],
) -> Work:
    """project_work over the head's linked pull requests (linked_prs), the reverts recorded on
    it (reverts) and whether each part is open"""
    standing = {n: r for n, r in standing.items() if not unmerged(r)}
    prs = [p for p in linked if p[0] not in standing.values()]
    merged = [n for n, s, _ in prs if s == "MERGED" and n not in standing]
    open_parts = sum(1 for o in opens if o)
    parts = opens
    opened = any(s == "OPEN" for _, s, _ in prs)
    done = open_parts == 0 and not opened and bool(parts or merged)
    progress = f"{open_parts} of {len(parts)} parts open"
    if not parts:
        progress = "no part filed, a PR open" if opened else f"no part filed, {len(merged)} PR merged"
    return Work(done, merged, opened, progress)


def started_projects(
    issues: list[dict[str, Any]],
    repo: tuple[str, str],
    bot_login: str | None = None,
    states: Mapping[Ref, str] | None = None,
) -> dict[int, Started]:
    """#1802: each started project, keyed by its head's number and by its check issue's, read
    from the open issues' own sub-issues and linked PRs. A head read without sub-issues (a forge
    that refused them) starts none: no check issue can be told there. A merged PR whose revert
    the --bot-login reopened the head over is no merged work while the revert stands (spec 079,
    as classify_open reads it), and the revert itself is no work of the head's"""
    here = f"{repo[0]}/{repo[1]}".lower()
    by_number = {int(i["number"]): i for i in issues}
    found: dict[int, Started] = {}
    for head in issues:
        if PROJECT_LABEL not in node_labels(head) or held_head(head) or head.get("subIssues") is None:
            continue
        subs = head["subIssues"].get("nodes") or []
        check = next(
            (
                s
                for s in subs
                if is_check(s)
                and s.get("state") == "OPEN"
                and str((s.get("repository") or {}).get("nameWithOwner") or here).lower() == here
            ),
            None,
        )
        if check is None:
            continue
        number = int(check["number"])
        inner = ((by_number.get(number) or {}).get("subIssues") or {}).get("nodes") or []
        parts = [s for s in subs if not is_check(s)] + list(inner)
        work = project_work(head, parts, bot_login, lambda r: (states or {}).get((*repo, r)) == "CLOSED_UNMERGED")
        ends = [str(p["closedAt"]) for p in parts if p.get("closedAt")] + merge_times(head, work.merged)
        started = Started(int(head["number"]), number, work.done, ends, f"({work.progress})")
        found[started.head] = started
        found.setdefault(number, started)
    return found


# #2923, S-158-6: the triage read's cross-issue context (cycles, veto holds, held and started
# projects, grouped requests, a parent's state) read from the facts of the items it needs through
# a model.ItemSource, no body's or comment's text. An open issue whose facts the model refuses
# (readable_facts) is Unread there, and takes part through its text read, never left out


class ReadItems:
    """#2923: model.ItemSource over one triage read: each open issue's facts as readable_facts
    gives them, and each item the read relates to one (blockedBy, subIssues, parent) with the
    facts its node gave (related_facts), an open issue's own facts winning, all read at
    ``read_at``, which is no older than any max_age the triage read asks, since they are its own
    read. An open issue whose facts are refused, an item the read holds no node for, and a node
    read without its state are Unread; it lists no repo"""

    def __init__(
        self,
        issues: Sequence[Mapping[str, Any]],
        facts_of: Mapping[int, model.ItemFacts | None],
        repo: tuple[str, str],
        read_at: dt.datetime,
    ) -> None:
        self._read_at = read_at
        self._known: dict[model.ItemRef, model.ItemFacts | None] = {}
        self._why: dict[model.ItemRef, str] = {}
        # #2923: every node the read gave of one item, merged: a sub-issue's has its title and body,
        # a parent's its milestone, a blocker's neither; each field from the first node that has it
        merged: dict[model.ItemRef, dict[str, Any]] = {}
        nodes = [n for field in NATIVE_FIELDS for i in issues for n in (i.get(field) or {}).get("nodes", [])]
        for node in [*nodes, *(i["parent"] for i in issues if i.get("parent"))]:
            ref = model.ItemRef(node["repository"]["nameWithOwner"], int(node["number"]))
            fields = merged.setdefault(ref, {})
            for key, value in node.items():
                fields.setdefault(key, value)
        for ref, fields in merged.items():
            self._known[ref] = related_facts(fields)
        for number, facts in facts_of.items():
            ref = model.ItemRef("/".join(repo), number)
            self._known[ref] = facts
            if facts is None:
                self._why[ref] = "its facts are refused, it reads its text"

    def read(
        self, refs: Sequence[model.ItemRef], *, max_age: dt.timedelta
    ) -> Mapping[model.ItemRef, model.Known | model.Unread]:
        found: dict[model.ItemRef, model.Known | model.Unread] = {}
        for ref in refs:
            facts = self._known.get(ref)
            if facts is not None:
                found[ref] = model.Known(facts, self._read_at)
            elif ref in self._why:
                found[ref] = model.Unread(ref, self._why[ref])
            else:
                found[ref] = model.Unread(
                    ref, "the read gave no state for it" if ref in self._known else "not in the read"
                )
        return found

    def listed_at(self, repo: str) -> dt.datetime | None:
        return None

    def forget(self, refs: Iterable[model.ItemRef]) -> None:
        for ref in refs:
            self._known.pop(ref, None)
            self._why.pop(ref, None)


CONTEXT_AGE = HOLD_AGE  # #2923: how old an item's facts may be when the triage read reads its context


def read_open(
    issues: Sequence[Mapping[str, Any]], repo: tuple[str, str], source: model.ItemSource
) -> dict[int, model.ItemFacts | None]:
    """#2923: each open issue's own facts through the source, None for one it couldn't read,
    which reads its text"""
    refs = [model.ItemRef("/".join(repo), int(issue["number"])) for issue in issues]
    found = source.read(refs, max_age=CONTEXT_AGE)
    read: dict[int, model.ItemFacts | None] = {}
    for ref in refs:
        if ref not in found:
            raise ReleaseError(f"the item source answered nothing for {ref}")
        answer = found[ref]
        read[ref.number] = answer.facts if isinstance(answer, model.Known) else None
    return read


def each_open[T](
    issues: list[dict[str, Any]],
    repo: tuple[str, str],
    source: model.ItemSource,
    text: Callable[[dict[str, Any]], T],
    facts: Callable[[model.ItemFacts, dict[str, Any]], T],
) -> dict[int, T]:
    """#2923: each open issue's reading from its facts read through the source, or from its
    text when the source couldn't read it, by number"""
    read = read_open(issues, repo, source)
    found: dict[int, T] = {}
    for issue in issues:
        own = read[int(issue["number"])]
        found[int(issue["number"])] = text(issue) if own is None else facts(own, issue)
    return found


def cycles_facts(
    issues: list[dict[str, Any]],
    repo: tuple[str, str],
    marker: str,
    skipped: set[int],
    source: model.ItemSource,
    bot_login: str | None,
) -> dict[int, list[Ref]]:
    """#2923, S-158-6: cycles over each open issue's facts read through the source (cycle_facts);
    one it couldn't read takes part by its text (cycle_links)"""
    links = each_open(
        issues, repo, source, lambda i: cycle_links(i, repo, marker, bot_login), lambda f, _: cycle_facts(f)
    )
    return loops_of(links, repo, skipped)


def builds_facts(
    issues: list[dict[str, Any]], repo: tuple[str, str], source: model.ItemSource
) -> dict[int, str | None]:
    """#2923, S-158-6: each open issue's spec file, a build issue's (spec 067), from its facts'
    `builds`; one the source couldn't read reads its body's first line (build_spec)"""
    return each_open(issues, repo, source, build_spec, lambda f, _: f.builds)


def grouped_in_facts(
    issues: list[dict[str, Any]], repo: tuple[str, str], source: model.ItemSource
) -> dict[int, list[int]]:
    """#2923, S-158-6: grouped_in over each open opportunity's facts (grouped_facts); one the
    source couldn't read reads its Evidence section's text (grouped_text)"""
    return groups_of(each_open(issues, repo, source, lambda i: grouped_text(i, repo), lambda f, _: grouped_facts(f)))


@dataclass(frozen=True)
class Part:
    """#2923: a project's sub-issue as held_projects and started_projects read it: its number,
    whether it is of the repo and open, whether it is spec 042's check issue (titled `Check: `
    with a ## Check section), and when it closed"""

    number: int
    own: bool
    open: bool
    check: bool
    closed_at: str | None


@dataclass(frozen=True)
class Project:
    """#2923: an open issue as a project's head or check issue reads: its number, labels, its
    sub-issues (None when read without them: a forge that refused them) and its pull requests
    (Pulls). project_text reads it from an issue's text, project_facts from its facts and its
    sub-issues' own facts; held_rule and started_rule read it"""

    number: int
    labels: model.Labels
    parts: tuple[Part, ...] | None
    pulls: Pulls


def part_text(node: Mapping[str, Any], repo: tuple[str, str]) -> Part:
    """A sub-issue node as held_projects and started_projects read it"""
    here = "/".join(repo).lower()
    where = str((node.get("repository") or {}).get("nameWithOwner") or here).lower()
    closed = node.get("closedAt")
    return Part(int(node["number"]), where == here, node.get("state") == "OPEN", is_check(dict(node)), closed or None)


def project_text(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> Project:
    """Project from an issue's node: its labels, sub-issue nodes and pull requests' text"""
    subs = issue.get("subIssues")
    parts = None if subs is None else tuple(part_text(n, repo) for n in subs.get("nodes") or [])
    return Project(int(issue["number"]), node_labels(issue), parts, pulls_read(issue, repo, bot_login))


def project_facts(
    facts: model.ItemFacts, issue: Mapping[str, Any], bot_login: str | None, source: model.ItemSource
) -> Project:
    """#2923, S-158-6: Project from an issue's facts, each sub-issue's from its own facts read
    through the source; a sub-issue the source couldn't read (an open one whose facts are
    refused) reads by the node the issue's read gave of it, so it never drops out. Its
    sub-issues are None when the read gave none (child_count None: a forge that refused them)"""
    repo = tuple(facts.ref.repo.split("/"))
    here = facts.ref.repo.lower()
    parts: tuple[Part, ...] | None = None
    if facts.child_count is not None:
        found = source.read(list(facts.children), max_age=CONTEXT_AGE)
        nodes = {
            model.ItemRef(n["repository"]["nameWithOwner"], int(n["number"])): n
            for n in (issue.get("subIssues") or {}).get("nodes") or []
        }
        read: list[Part] = []
        for ref in facts.children:
            answer = found.get(ref)
            if answer is None:
                raise ReleaseError(f"{facts.ref}: the item source answered nothing for its sub-issue {ref}")
            if isinstance(answer, model.Known):
                sub = answer.facts
                check = (sub.title or "").startswith(CHECK_TITLE) and sub.check
                read.append(Part(ref.number, ref.repo.lower() == here, sub.open, check, sub.closed_at))
            elif ref in nodes:
                read.append(part_text(nodes[ref], (repo[0], repo[1])))
            else:
                read.append(Part(ref.number, ref.repo.lower() == here, False, False, None))
        parts = tuple(read)
    return Project(facts.number, facts.labels, parts, pulls_rule(facts, bot_login))


def projects_of(
    issues: list[dict[str, Any]], repo: tuple[str, str], bot_login: str | None, source: model.ItemSource
) -> dict[int, Project]:
    """#2923: each open issue's Project from its facts read through the source; one the source
    couldn't read, from its text"""
    return each_open(
        issues,
        repo,
        source,
        lambda i: project_text(i, repo, bot_login),
        lambda f, i: project_facts(f, i, bot_login, source),
    )


def held_project(project: Project) -> bool:
    """held_head over a Project"""
    if PROJECT_LABEL not in project.labels:
        return False
    if PROJECT_HELD_LABEL in project.labels:
        return True
    return project.parts is not None and not any(p.check for p in project.parts)


def held_rule(projects: Mapping[int, Project]) -> dict[int, str]:
    """held_projects over each open issue's Project (S-106-16)"""
    found: dict[int, str] = {}
    for head in projects.values():
        if not held_project(head):
            continue
        note = f"project #{head.number} held"
        found[head.number] = note
        labelled = PROJECT_HELD_LABEL in head.labels
        for part in head.parts or ():
            if not (part.own and part.open):
                continue
            found.setdefault(part.number, note)
            check = projects.get(part.number)
            if labelled and check is not None and part.check:
                for inner in check.parts or ():
                    if inner.own and inner.open:
                        found.setdefault(inner.number, note)
    return found


def started_rule(
    projects: Mapping[int, Project], repo: tuple[str, str], states: Mapping[Ref, str] | None = None
) -> dict[int, Started]:
    """started_projects over each open issue's Project (#1802)"""
    found: dict[int, Started] = {}
    for head in projects.values():
        if PROJECT_LABEL not in head.labels or held_project(head) or head.parts is None:
            continue
        check = next((p for p in head.parts if p.check and p.open and p.own), None)
        if check is None:
            continue
        inner = projects[check.number].parts or () if check.number in projects else ()
        parts = [p for p in head.parts if not p.check] + list(inner)
        unmerged = lambda r: (states or {}).get((*repo, r)) == "CLOSED_UNMERGED"  # noqa: E731
        work = work_rule(head.pulls.linked, head.pulls.reverts, [p.open for p in parts], unmerged)
        ends = [p.closed_at for p in parts if p.closed_at] + head.pulls.merge_times(work.merged)
        started = Started(head.number, check.number, work.done, ends, f"({work.progress})")
        found[started.head] = started
        found.setdefault(check.number, started)
    return found


def parent_facts(facts: model.ItemFacts, source: model.ItemSource, issue: Mapping[str, Any]) -> Parent | None:
    """#2923, S-158-6: an issue's parent from the parent's own facts read through the source (its
    state, close time and milestone), not beside the issue's facts; None without one. A parent
    the source couldn't read (an open issue whose facts are refused) reads as the issue's read
    gave it (parent_read)"""
    if facts.parent is None:
        return None
    answer = source.read([facts.parent], max_age=CONTEXT_AGE).get(facts.parent)
    if answer is None:
        raise ReleaseError(f"{facts.ref}: the item source answered nothing for its parent {facts.parent}")
    if isinstance(answer, model.Unread):
        return parent_read(issue)
    parent = answer.facts
    return Parent("OPEN" if parent.open else "CLOSED", parent.closed_at, parent.milestone)


def stale_handoff(issue: dict[str, Any], bot_login: str | None) -> tuple[str, str] | None:
    """STALE_HANDOFF (#1313): an open person's item (labelled human or role:<name>) whose
    sub-issue parent, in any repo, is closed, its note "parent owner/repo#N closed": the work
    it was handed for is done or dropped, so a session closes it or says why it still waits.
    None when it has no parent (or the forge reads none), the parent is open, or a still-waits
    comment (still_waits) came after the parent's close; with no close time, no comment can be
    dated after it"""
    parent = issue.get("parent")
    if not parent or parent.get("state") != "CLOSED" or not person_item(issue):
        return None
    closed = parent.get("closedAt")
    if closed and still_waits(issue["comments"]["nodes"], bot_login, timestamp(closed)):
        return None
    return "STALE_HANDOFF", f"parent {parent['repository']['nameWithOwner']}#{parent['number']} closed"


def still_waits(comments: list[dict[str, Any]], bot_login: str | None, since: dt.datetime) -> bool:
    """Whether a comment created after ``since`` opens with the still-waits pair, by the
    --bot-login or an OWNER, MEMBER, or COLLABORATOR, carrying the agent marker (D-16, D-62; a
    person's hand-typed line counts for nothing, D18): it ends STALE_HANDOFF (#1313, #1871)"""
    return any(
        timestamp(c["createdAt"]) > since
        and thread_marks.opens(c["body"], thread_marks.STILL_WAITS)
        and by_trusted(c, bot_login)
        for c in comments
    )


def parent_check(
    comments: list[dict[str, Any]],
    bot_login: str | None,
    ends: list[str],
    shown: str,
    now: dt.datetime | None = None,
) -> tuple[str, str]:
    """A parent with a ## Check whose holds all closed (spec 042), or an issue with one and no
    sub-issue whose own work merged (#1671): WITH_PERSON while a check waits on a person
    (check_waiting, #740), else BLOCKED `check waits until <time>` while a counting
    check-after comment's time is later than ``now`` (check_after, spec 133), else
    CHECK_FAILED when a trusted check-failed comment came after the newest close among its
    holds or merge among those PRs (``ends``), else VERIFY_DUE. A check pair whose time doesn't
    parse, or state=after with none, is no check and MARKER_MALFORMED (spec 160, D7).
    ``shown`` is its holds' note, starting with the children's progress, or its PRs'.
    Without ``now`` no check-after comment is read: upstream_state.py's report reads its
    check as before (spec 133, Out of scope)"""
    return check_rule(check_seen(comments, bot_login), ends, shown, now)


@dataclass(frozen=True)
class CheckSeen:
    """#2921: one comment as the ## Check rules read it, from its text (check_seen) or its remark
    (remark_checks) alike: its time, that time as a note shows it, whether its author is
    trusted (D-16), its check marker, whether it is a verified one, and its author's login"""

    at: dt.datetime
    stamp: str
    trusted: bool
    check: model.CheckMark | None
    verified: bool
    author: str


def check_seen(comments: list[dict[str, Any]], bot_login: str | None) -> list[CheckSeen]:
    """The ## Check rules' reading of comments by their text, oldest first"""
    return [
        CheckSeen(
            timestamp(c["createdAt"]),
            str(c["createdAt"]),
            by_trusted(c, bot_login),
            thread_marks.check(c["body"]),
            thread_marks.opens(c["body"], thread_marks.VERIFIED),
            login(c.get("author")),
        )
        for c in comments
    ]


def remark_checks(remarks: Sequence[model.Remark], bot_login: str | None) -> list[CheckSeen]:
    """check_seen over remarks, reading no text"""
    return [
        CheckSeen(
            r.at,
            r.at.strftime(CHECK_AFTER_FORMAT),
            trusted(r.author.login, r.author.association.value, bot_login),
            r.check,
            r.mark is model.CommentMark.VERIFIED,
            r.author.login,
        )
        for r in remarks
    ]


def check_is(seen: CheckSeen, kind: model.CheckKind) -> bool:
    return seen.check is not None and seen.check.kind is kind


def check_rule(seen: Sequence[CheckSeen], ends: list[str], shown: str, now: dt.datetime | None) -> tuple[str, str]:
    """parent_check over the comments as CheckSeen reads them"""
    newest = max((timestamp(e) for e in ends), default=None)
    waits = waiting_rule(seen, newest)
    if waits is not None:
        return "WITH_PERSON", f"check waiting on @{waits[0]} since {waits[1]} {shown}"
    after = None if now is None else after_rule(seen, newest)
    due = f"{shown}: run its ## Check"
    if now is not None and after is not None:
        # S-133-2: a trusted check-failed comment after it would have ended it, so once its time
        # passed the check is due again whatever failed before it
        if after > now:
            return "BLOCKED", f"check waits until {after.strftime(CHECK_AFTER_FORMAT)} {shown}"
        return "VERIFY_DUE", due
    failed = [
        c for c in seen if check_is(c, model.CheckKind.FAILED) and c.trusted and (newest is None or c.at > newest)
    ]
    if failed:
        return "CHECK_FAILED", f"check failed {failed[-1].stamp} {shown}"
    return "VERIFY_DUE", due


def check_after(
    comments: list[dict[str, Any]], bot_login: str | None, newest: dt.datetime | None
) -> dt.datetime | None:
    """When a ## Check can run (spec 133): of the trusted check-after comments (D-16) after
    ``newest`` (the newest close among its holds or merge among its PRs; None reads them all)
    with no trusted check-failed, verified, or check-waiting comment after it, the newest one's
    time; None when none counts. A check-after pair always names its time (D7)"""
    return after_rule(check_seen(comments, bot_login), newest)


def after_rule(seen: Sequence[CheckSeen], newest: dt.datetime | None) -> dt.datetime | None:
    """check_after over the comments as CheckSeen reads them"""
    at: dt.datetime | None = None
    for c in seen:  # oldest first
        if not c.trusted or (newest is not None and c.at <= newest):
            continue
        if c.check is not None and c.check.kind is model.CheckKind.AFTER:
            at = c.check.after
        elif c.check is not None or c.verified:
            at = None
    return at


def project_check(
    issue: dict[str, Any],
    started: Started,
    states: dict[Ref, str],
    repo: tuple[str, str],
    bot_login: str | None,
    now: dt.datetime,
) -> tuple[str, str]:
    """#1802: a started project's check issue is no work to triage. BLOCKED `project #<head>:
    check waits on its work` until the project's work is done (Started), then BLOCKED on any
    of its own holds still open (its `Depends on` lines and the issues it is blocked by; its
    sub-issues are the project's parts), else by its ## Check as a parent's (parent_check)"""
    if not started.done:
        return "BLOCKED", started.waits_note()
    native = {r: s for r, (kind, s, _) in native_holds(issue).items() if kind == "native"}
    named = {fold(r) for r in item_depends(issue, repo, bot_login)} | {fold(r) for r in native}
    read = {**{fold(r): s for r, s in states.items()}, **{fold(r): s for r, s in native.items()}}
    still = sorted(r for r in named if read.get(r) not in CLOSED_STATES)
    if still:
        shown = " ".join(f"{r[0]}/{r[1]}#{r[2]}:{read.get(r, '?').lower()}" for r in still)
        return "BLOCKED", f"{shown} project #{started.head}"
    return parent_check(issue["comments"]["nodes"], bot_login, started.ends, f"project #{started.head}", now)


def check_waiting(
    comments: list[dict[str, Any]], bot_login: str | None, newest: dt.datetime | None
) -> tuple[str, str] | None:
    """Whom a parent's ## Check waits on and since when (#740): the newest check-waiting
    comment after ``newest`` (the newest close among its holds; None reads them all) with no
    check-failed or verified comment after it, each by a trusted author (D-16), as (login,
    createdAt); None when there is none. Its login is the first @login past the comment's
    first line, or its author's when it names none"""
    return waiting_rule(check_seen(comments, bot_login), newest)


def waiting_rule(seen: Sequence[CheckSeen], newest: dt.datetime | None) -> tuple[str, str] | None:
    """check_waiting over the comments as CheckSeen reads them"""
    found: CheckSeen | None = None
    for c in seen:  # oldest first
        if not c.trusted or (newest is not None and c.at <= newest):
            continue
        if check_is(c, model.CheckKind.WAITING):
            found = c
        elif check_is(c, model.CheckKind.FAILED) or c.verified:
            found = None
    if found is None or found.check is None:
        return None
    return found.check.who or found.author, found.stamp


def upstream_note(home: str | None, asks: bool) -> str:
    """UPSTREAM's note (spec 038): who routes the report, and whether its question to the
    maintainer still waits for a reply"""
    note = f"routed by {home}" if home is not None else "no coordinator: waits for the maintainer"
    return f"{note}, asks the maintainer" if asks else note


UNOWNED_NOTE = "no coordinator: waits for the maintainer to report it where it belongs"


def unowned(issue: dict[str, Any], repo: tuple[str, str], home: str | None, bot_login: str | None) -> bool:
    """Whether an upstream report waits on nobody (#1487): no coordinator (no --home), no
    assignee, and no link to an issue in another repo, by a Depends on line, a blocked-by
    relation, or a sub-issue. A link in its own repo routes it nowhere"""
    if home is not None or assignees(issue):
        return False
    here = fold((*repo, 0))[:2]
    return all(fold(ref)[:2] == here for ref in [*item_depends(issue, repo, bot_login), *native_holds(issue)])


def owned_upstream(
    verdict: tuple[str, str] | None,
    issue: dict[str, Any],
    repo: tuple[str, str],
    home: str | None,
    bot_login: str | None,
) -> tuple[str, str] | None:
    """gated's verdict, with an UPSTREAM report nobody linked or took read as UPSTREAM_UNOWNED
    (#1487), its note keeping whether it asks the maintainer"""
    if verdict is None or verdict[0] != "UPSTREAM" or not unowned(issue, repo, home, bot_login):
        return verdict
    asks = verdict[1].endswith(", asks the maintainer")
    return "UPSTREAM_UNOWNED", f"{UNOWNED_NOTE}, asks the maintainer" if asks else UNOWNED_NOTE


def home_hold_note(still: list[Ref], states: dict[Ref, str], repo: tuple[str, str], home: str | None) -> str | None:
    """BLOCKED's added note in a component (D-60, #773): a hold still open on an item of the
    product's home that this session can't read (no state came back, even through the read
    token, spec 065) is the coordinator's, so the session asks nobody about it and leaves the
    item. None without --home, in the home repo itself, or when every such hold was read"""
    if home is None or home.lower() == "/".join(repo).lower():
        return None
    owner, _, name = home.lower().partition("/")
    unread = [r for r in still if fold(r)[:2] == (owner, name) and states.get(r, "UNKNOWN") == "UNKNOWN"]
    return f"the coordinator's hold on the home {home}: waits for the coordinator, ask nobody" if unread else None


def home_repo(text: str) -> bool:
    """Whether text is owner/name, each side of letters, digits, '.', '-', or '_' and neither
    "." nor "..", as shipmill reads a repo (app.repo_name and its cache segment rule)"""
    parts = text.split("/")
    return len(parts) == 2 and all(p not in {".", ".."} and SEGMENT.fullmatch(p) for p in parts)


def gated(
    issue: dict[str, Any],
    bot_login: str | None,
    trusted_only: bool,
    home: str | None = None,
    maintainers: Container[str] = frozenset(),
) -> tuple[str, str] | None:
    """gate_rule's reading of an issue's node, from its text: the triage read itself reads
    gate_rule over the node's facts (#2915), and this stays for a caller holding a node with no
    facts read from it, such as one read without its comments' times. Each state as gate_rule
    says; tests/test_s158_triage_facts.py holds the two equal"""
    author, association = login(issue.get("author")), str(issue.get("authorAssociation") or "NONE")
    if trusted_only and not trusted(author, association, bot_login) and not workflow_upgrade(issue):
        return "UNTRUSTED", f"opened by @{author} ({association.lower()})"
    labels = issue_labels(issue)
    if UPSTREAM_LABEL in labels or DECISION_LABEL in labels or DECIDED_LABEL in labels:
        comments = comment_tuples(issue, bot_login)
        if UPSTREAM_LABEL in labels:
            asks = DECISION_LABEL in labels and waits_on_decision(comments, bot_login)
            return "UPSTREAM", upstream_note(home, asks)
        if DECISION_LABEL in labels:
            asked = question(comments, bot_login)
            if waits_on_decision(comments, bot_login):
                return "NEEDS_DECISION", "waits on a reply" if asked is not None else "labelled, no question"
            # it no longer waits, so it has a question and a reply after it: the newest reply
            reply = next(c for c in reversed(comments) if replies(c, bot_login))
            return "DECIDED", f"answered by @{reply.login}"
        who = vetoed(comments, bot_login, maintainers)
        if who is not None:
            return "VETOED", f"vetoed by @{who}"
    return None


def gate_rule(
    facts: model.ItemFacts,
    bot_login: str | None,
    trusted_only: bool,
    home: str | None = None,
    maintainers: Container[str] = frozenset(),
) -> tuple[str, str] | None:
    """#2915, S-158-6: the triage read's gate over an issue's facts, reading no GitHub and no
    text. UNTRUSTED (with trusted_only), then UPSTREAM, then NEEDS_DECISION or DECIDED, then
    VETOED, each read before any other state; None when none holds, and the issue reads as
    classify_open says. DECIDED comes first so the reply is acted on, whatever its text links
    (#309). An upstream report waits outside whatever its labels and holds (spec 038); ``home``
    words its note. VETOED is an item labelled decided with an unanswered veto (spec 030), a
    relayed one naming one of ``maintainers`` too (D-103)"""
    author = facts.author if facts.author is not None else model.Author(GHOST, model.Association.NONE)
    association = author.association.value
    if trusted_only and not trusted(author.login, association, bot_login) and not upgrade_issue(facts):
        return "UNTRUSTED", f"opened by @{author.login} ({association.lower()})"
    labels = facts.labels
    if UPSTREAM_LABEL in labels or DECISION_LABEL in labels or DECIDED_LABEL in labels:
        remarks = facts.comments
        if UPSTREAM_LABEL in labels:
            asks = DECISION_LABEL in labels and remarks_wait(remarks, bot_login)
            return "UPSTREAM", upstream_note(home, asks)
        if DECISION_LABEL in labels:
            asked = asked_at(remarks, bot_login)
            if remarks_wait(remarks, bot_login):
                return "NEEDS_DECISION", "waits on a reply" if asked is not None else "labelled, no question"
            # it no longer waits, so it has a question and a reply after it: the newest reply
            read = readings.remark_readings(remarks, bot_login)
            reply = next(r for r in reversed(remarks) if remark_replies(r, bot_login, read))
            return "DECIDED", f"answered by @{reply.author.login}"
        who = remarks_vetoed(remarks, bot_login, maintainers)
        if who is not None:
            return "VETOED", f"vetoed by @{who}"
    return None


# #2915: the gate's comment rules over the remarks the triage read extracts, each as its rule over a
# comment's text reads it above (question, by_person, replies, waits_on_decision, relayed_veto,
# unhandled_veto, workflow_upgrade)


def upgrade_issue(facts: model.ItemFacts) -> bool:
    """workflow_upgrade over facts (D-30): opened by the Bot github-actions[bot], labelled
    shipmill-upgrade, its body opened by an upgrade pair (its marks, S-160-18)"""
    author = facts.author
    if author is None or not author.bot or not same_login(author.login, WORKFLOW_BOT):
        return False
    body = facts.body
    opened = body is not None and any(
        m.kind == config_marks.UPGRADE and m.spot is not None and m.spot.head for m in body.marks
    )
    return UPGRADE_LABEL in facts.labels and opened


def remark_person(remark: model.Remark, bot_login: str | None) -> bool:
    """by_person over a remark (D-62): an OWNER, MEMBER, or COLLABORATOR other than the
    --bot-login, with a readable author and no agent marker"""
    who = remark.author.login
    if same_login(who, GHOST) or (bot_login is not None and same_login(who, bot_login)):
        return False
    return remark.author.association.value in TRUSTED and not remark.agent


def remark_reading(remark: model.Remark, read: Mapping[int, model.Marker]) -> model.Marker | None:
    """The reading bound to a remark among an item's (readings.remark_readings), None for none"""
    return None if remark.id is None else read.get(remark.id)


def remark_replies(remark: model.Remark, bot_login: str | None, read: Mapping[int, model.Marker]) -> bool:
    """replies over a remark: a person's comment that is no question, whose reading records a
    direct answer to a needs-decision question (spec 160 section 3)"""
    person = remark_person(remark, bot_login) and remark.mark is not model.CommentMark.QUESTION
    return person and readings.answers(remark_reading(remark, read))


def asked_at(remarks: Sequence[model.Remark], bot_login: str | None) -> int | None:
    """question over remarks: the index of the item's question, or None"""
    for i in range(len(remarks) - 1, -1, -1):
        remark = remarks[i]
        if remark.mark is not model.CommentMark.QUESTION:
            continue
        if bot_login is not None and same_login(remark.author.login, bot_login):
            return i
        if remark.author.association.value in TRUSTED:
            return None if bot_login is not None else i
    return None


def answer_unread(found: tuple[str, str], facts: model.ItemFacts, bot_login: str | None) -> bool:
    """S-160-21: whether an item waiting on a person has a trusted person's comment that no
    reading covers yet where it may end the wait, so the comment is read before the item waits on
    anyone (spec 160 section 3's Unread): after the question of one waiting on a reply
    (NEEDS_DECISION), or after the newest trusted hand-off of a person's item (WITH_PERSON), where
    it may be the done report (spec 017). Owed as readings.unread_after reads it: a trusted
    person's text, one carrying a pasted agent line too (D-62), and an issue's assignee's after
    its newest hand-off, trusted or not (spec 160 section 1), never another outsider's"""
    remarks = facts.comments
    if found[0] == "NEEDS_DECISION":
        at = asked_at(remarks, bot_login)
    elif found[0] == "WITH_PERSON":
        handoffs = [
            i
            for i, r in enumerate(remarks)
            if r.mark is model.CommentMark.HANDOFF and trusted(r.author.login, r.author.association.value, bot_login)
        ]
        at = handoffs[-1] if handoffs else None
    else:
        return False
    return at is not None and readings.unread_after(facts, at, bot_login)


def remarks_wait(remarks: Sequence[model.Remark], bot_login: str | None) -> bool:
    """waits_on_decision over remarks: it waits until a reply comes after its question, and
    with no question at all"""
    asked = asked_at(remarks, bot_login)
    if asked is None:
        return True
    read = readings.remark_readings(remarks, bot_login)
    return not any(remark_replies(r, bot_login, read) for r in remarks[asked + 1 :])


def remark_relayed_veto(remark: model.Remark, bot_login: str | None, maintainers: Container[str]) -> str | None:
    """relayed_veto over a remark (D-103): the maintainer a counted relayed veto by the
    --bot-login names, or None"""
    relay = remark.relay
    if bot_login is None or not same_login(remark.author.login, bot_login) or relay is None or not relay.veto:
        return None
    # asked last: pr_gate.py's maintainers may read a permission from GitHub (spec 055)
    return relay.by if relay.by.lower() in maintainers else None


def remarks_vetoed(
    remarks: Sequence[model.Remark], bot_login: str | None, maintainers: Container[str] = frozenset()
) -> str | None:
    """vetoed over remarks: who vetoed a decided item and is still unanswered, or None. A veto
    counts after the first trusted decided marker until a newer trusted veto-handled marker"""
    decided = next(
        (
            i
            for i, r in enumerate(remarks)
            if r.mark is model.CommentMark.DECIDED and trusted(r.author.login, r.author.association.value, bot_login)
        ),
        None,
    )
    if decided is None:
        return None
    veto, handled = None, -1
    read = readings.remark_readings(remarks, bot_login)
    for i in range(decided + 1, len(remarks)):
        remark = remarks[i]
        if remark.mark is model.CommentMark.VETO_HANDLED and trusted(
            remark.author.login, remark.author.association.value, bot_login
        ):
            handled = i
        elif (
            readings.says(remark_reading(remark, read), "veto") and remark_person(remark, bot_login)
        ) or remark_relayed_veto(remark, bot_login, maintainers) is not None:
            veto = i
    if veto is None or handled > veto:
        return None
    return remark_relayed_veto(remarks[veto], bot_login, maintainers) or remarks[veto].author.login


def verify_closed(issue: dict[str, Any], bot_login: str | None) -> tuple[str, str] | None:
    """VERIFY_CLOSED for a person's item closed as completed by someone other than the
    --bot-login, with a ## Check section and no trusted verified comment after its close;
    None otherwise. Its comments are the ones fetch read back to its close"""
    if not checkable(issue, bot_login):
        return None
    events = issue["timelineItems"]["nodes"]
    actor = login(events[0].get("actor") if events else None)
    if bot_login is not None and same_login(actor, bot_login):
        return None
    if verified(issue, bot_login):
        return None
    return "VERIFY_CLOSED", f"closed by @{actor}: run its ## Check"


def verified(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Whether a comment after the issue's last close has the verified marker as its first
    line, by an OWNER, MEMBER, or COLLABORATOR or the --bot-login"""
    since = closed_at(issue)
    return any(
        timestamp(c["createdAt"]) > since
        and thread_marks.opens(c["body"], thread_marks.VERIFIED)
        and by_trusted(c, bot_login)
        for c in issue["comments"]["nodes"]
    )


def parent_closed(issue: dict[str, Any], bot_login: str | None) -> tuple[str, str] | None:
    """VERIFY_CLOSED for a closed issue that owes its check (check_closable) when a pull request
    or a commit closed it (D-76), or, for a parent (spec 042), the --bot-login, and no trusted
    verified comment came after the close: never SUSPECT_CLOSE. None when it was verified"""
    events = issue["timelineItems"]["nodes"]
    closer = events[0].get("closer") if events else None
    if verified(issue, bot_login):
        return None
    if closer is None:
        return "VERIFY_CLOSED", f"closed by @{login(events[0].get('actor') if events else None)}: run its ## Check"
    if closer["__typename"] == "PullRequest":
        return "VERIFY_CLOSED", f"closed by #{closer['number']}: run its ## Check"
    return "VERIFY_CLOSED", f"closed by commit {closer.get('abbreviatedOid')}: run its ## Check"


@dataclass(frozen=True)
class Owed:
    """What classify_closed decides of a closed issue that owes its check, or that reads nothing
    further: VERIFY_CLOSED's line, or None"""

    verdict: tuple[str, str] | None


def owed_text(issue: dict[str, Any], bot_login: str | None) -> Owed | None:
    """classify_closed's check rules over the node's text: a person's item closed as completed
    (verify_closed), an upstream report (nothing), and an issue that owes its check closed by a
    pull request, a commit, or for a parent the --bot-login (parent_closed); None for any other
    issue, which close_confirmed and SUSPECT_CLOSE read on"""
    labels = issue_labels(issue)
    if person_item(issue) and issue["stateReason"] == "COMPLETED":
        # A person closes their own item by hand by design: never SUSPECT_CLOSE (spec 017)
        return Owed(verify_closed(issue, bot_login))
    if UPSTREAM_LABEL in labels:
        return Owed(None)  # the coordinator, or the maintainer without one, closes a report by hand (spec 038)
    if check_closable(issue, bot_login):
        # Closed by a pull request or a commit before its check ran, any issue (D-76), or a
        # parent by a session (spec 042); a trusted person's own close by hand is their call and
        # reads as before
        event = (issue["timelineItems"]["nodes"] or [{}])[0]
        by_bot = bot_login is not None and same_login(login(event.get("actor")), bot_login)
        if event.get("closer") is not None or (by_bot and parent_checkable(issue, bot_login)):
            return Owed(parent_closed(issue, bot_login))
    return None


def owed_facts(facts: model.ItemFacts, bot_login: str | None) -> Owed | None:
    """#2921, S-158-6: owed_text over a closed issue's facts (closed_facts), reading no text:
    its labels, how it closed, whether its body has a ## Check, its last close, its sub-issue
    count and its comments' verified markers (tests/test_s158_triage_closed.py)"""
    labels = facts.labels
    completed = facts.closed_as is model.Closed.COMPLETED
    close = facts.close
    actor = GHOST if close is None else close.actor
    if label_roles(labels) and completed:
        if not facts.check or (bot_login is not None and same_login(actor, bot_login)):
            return Owed(None)
        return Owed(
            None if verified_facts(facts, bot_login) else ("VERIFY_CLOSED", f"closed by @{actor}: run its ## Check")
        )
    if UPSTREAM_LABEL in labels:
        return Owed(None)
    if not (completed and facts.check):
        return None
    closer = close is not None and (close.pull is not None or close.commit is not None)
    by_bot = bot_login is not None and same_login(actor, bot_login)
    parent = (facts.child_count or 0) > 0
    if not closer and not (by_bot and parent):
        return None
    if verified_facts(facts, bot_login):
        return Owed(None)
    if close is not None and close.pull is not None:
        return Owed(("VERIFY_CLOSED", f"closed by #{close.pull}: run its ## Check"))
    if close is not None and close.commit is not None:
        return Owed(("VERIFY_CLOSED", f"closed by commit {close.commit}: run its ## Check"))
    return Owed(("VERIFY_CLOSED", f"closed by @{actor}: run its ## Check"))


def verified_facts(facts: model.ItemFacts, bot_login: str | None) -> bool:
    """verified over a closed issue's facts: a trusted verified marker after its last close"""
    if facts.close is None or facts.close.at is None:
        fail(f"closed issue #{facts.number} has no close event to check its close against")
    since = facts.close.at
    return any(
        r.at > since
        and r.mark is model.CommentMark.VERIFIED
        and trusted(r.author.login, r.author.association.value, bot_login)
        for r in facts.comments
    )


def close_confirmed(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Whether a comment after the issue's last close has the close-confirmed marker as its
    first line and comes from an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-29).
    An outsider's marker never counts, and one before the last close (a reopen and a new
    close) is stale; with no dated close event, no marker can be dated after it"""
    events = issue["timelineItems"]["nodes"]
    if not events or not events[0].get("createdAt"):
        return False
    since = closed_at(issue)
    return any(
        timestamp(c["createdAt"]) > since
        and thread_marks.opens(c["body"], thread_marks.CLOSE_CONFIRMED)
        and by_trusted(c, bot_login)
        for c in issue["comments"]["nodes"]
    )


def classify_closed(
    issue: dict[str, Any],
    hold: str,
    incident: str = INCIDENT_LABEL,
    bot_login: str | None = None,
    facts: model.ItemFacts | None = None,
) -> tuple[str, str] | None:
    """A closed issue's line, or None. #2921: with its facts (closed_facts), its check rules
    (VERIFY_CLOSED) read them and no text (owed_facts); close_confirmed and SUSPECT_CLOSE read
    the node as before"""
    labels = issue_labels(issue) if facts is None else facts.labels
    if hold in labels:
        return None
    owed = owed_text(issue, bot_login) if facts is None else owed_facts(facts, bot_login)
    if owed is not None:
        return owed.verdict
    if close_confirmed(issue, bot_login):
        return None  # every path below reads None or SUSPECT_CLOSE, which the marker ends (D-29)
    events = issue["timelineItems"]["nodes"]
    closer = events[0].get("closer") if events else None
    number = issue["number"]
    if closer is None:
        # an incident closes by hand once the environment is healthy again; its follow-up is
        # ship-watch's POSTMORTEM_DUE, not triage
        if issue["stateReason"] == "COMPLETED" and incident not in labels and not merged_mentions(issue):
            return "SUSPECT_CLOSE", "closed as completed by hand, and no merged PR mentions it"
        return None
    if closer["__typename"] == "PullRequest":
        return None if closer["merged"] else ("SUSPECT_CLOSE", f"closer PR #{closer['number']} is not merged")
    message: str = closer.get("message", "")
    trailer = re.compile(rf"^\s*(?:[-*]\s*)?{KEYWORDS}:?\s+#{number}\b", re.IGNORECASE | re.MULTILINE)
    # a commit of a merged PR that closes the issue may name it mid-line: the PR is the closer (#363)
    if trailer.search(message) or merged_closers(issue):
        return None
    return "SUSPECT_CLOSE", f"commit {closer.get('abbreviatedOid')} names #{number} only mid-line"


def closed_rows(
    data: dict[str, Any],
    closed: int,
    hold: str,
    incident: str,
    bot_login: str | None,
    maintainers: Container[str] = frozenset(),
    repo: tuple[str, str] | None = None,
    marker: str = "Triage:",
) -> list[dict[str, Any]]:
    """The lines of closed issues: each closed issue labelled decided in the veto window reads
    VETOED, marked "closed", or nothing (spec 030); VETOED, read right after DECIDED, comes
    before any other state, so such an issue gets no second line. Then the ``closed`` most
    recently updated closed issues as classify_closed reads them, each with its facts when
    ``repo`` is given and the model takes them (#2921), by its text otherwise"""
    rows: list[dict[str, Any]] = []
    vetoed_closed: set[int] = set()
    for issue in data["vetoable"]["nodes"]:
        verdict = closed_vetoed(issue, bot_login, maintainers)
        if verdict is not None:
            vetoed_closed.add(issue["number"])
            row = {"number": issue["number"], "state": verdict[0], "title": issue["title"], "note": verdict[1]}
            rows.append({**row, "closed": True})
    for issue in data["closed"]["nodes"][:closed]:
        if issue["number"] in vetoed_closed:
            continue
        facts = None if repo is None else readable_closed(issue, repo, marker, bot_login)
        verdict = classify_closed(issue, hold, incident, bot_login, facts)
        if verdict is not None:
            rows.append({"number": issue["number"], "state": verdict[0], "title": issue["title"], "note": verdict[1]})
    return rows


# Spec 070: an accepted opportunity (D-10) has a class of service, a label a person adds to it
OPPORTUNITY_LABEL = "opportunity"
PLANNED_LABEL = "planned"
EXPEDITE_LABEL = "expedite"
FIXED_DATE_LABEL = "fixed-date"
CLASS_LABELS = (EXPEDITE_LABEL, FIXED_DATE_LABEL)
LABELED_EVENTS = 100  # an opportunity's newest label events read, for who added its class label
CLASS_CHUNK = 50  # opportunities one label-event query reads
# #1643: product intake's opportunity issue, a goal's plan issue, a proposed goal (spec 106,
# #2047), and the pool review's record (spec 145), which the maintainer accepts or declines
PROPOSAL_LABELS = frozenset({OPPORTUNITY_LABEL, PLAN_LABEL, GOAL_PROPOSAL_LABEL, POOL_REVIEW_LABEL})
MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*$")  # as intake_state.py's HEADING


def proposal(issue: dict[str, Any]) -> bool:
    """#1643: whether the issue is itself one the maintainer accepts or declines: labelled
    opportunity, goal-plan, goal-proposal, or shipmill-pool-review (spec 145)"""
    labels = issue_labels(issue)
    return any(name in labels for name in PROPOSAL_LABELS)


# Spec 092: a TRIAGED issue with nothing new on it for --parked-days goes back to triage
PARKED_DUE = "PARKED_DUE"
PARKED_FIX = "plan, postpone, or close"
MAX_PARKED_DAYS = 90  # shipmill's [agents] parked_days ceiling


def parked_days(text: str) -> int:
    """--parked-days: a whole number of days from 0 to MAX_PARKED_DAYS, as the config's key"""
    if not re.fullmatch(r"[0-9]+", text) or int(text) > MAX_PARKED_DAYS:
        raise argparse.ArgumentTypeError(f"must be a whole number of days from 0 to {MAX_PARKED_DAYS}, got {text!r}")
    return int(text)


def handed_to_intake(issue: dict[str, Any], marker: str, bot_login: str | None) -> bool:
    """Spec 092 (S-092-12): whether the issue is a request triage handed to product intake: the
    verdict of its newest triage comment by a trusted author (D-16), as verdict_word reads it,
    is opportunity. An outsider's triage comment neither hands a request over nor takes it back"""
    found = [
        body
        for author, association, body, _, _ in comment_tuples(issue, bot_login)
        if verdict_marks.is_verdict(body) and trusted(author, association, bot_login)
    ]
    return bool(found) and verdict_marks.word(found[-1]) == "opportunity"


# #2266: an opportunity the maintainer answered "keep it open until <condition>" carries this line
# in a trusted triage comment; its TRIAGED line's note says KEPT_NOTE, which shipmill status reads
KEPT_LINE = re.compile(r"^Kept open until:[ \t]*(\S.*?)\s*$", re.MULTILINE)  # \s: a web comment's CRLF
KEPT_NOTE = "kept open until: "


def kept_open_until(issue: dict[str, Any], marker: str, bot_login: str | None) -> str | None:
    """#2266: the condition an opportunity issue (labelled opportunity, goal-plan, or
    goal-proposal) is kept open on: the `kept` of its newest triage comment's verdict marker
    (spec 160) by a trusted author (D-16), when that verdict is opportunity and the issue's
    body was not edited since (lastEditedAt), as product intake's Evidence update edits it for a
    request grouped in; any other body edit ends it too, early, never late. None otherwise, so a
    later verdict without it ends it and an outsider's counts for nothing"""
    if not proposal(issue):
        return None
    newest = None
    for c in issue["comments"]["nodes"]:
        if verdict_marks.is_verdict(c["body"]) and by_trusted(c, bot_login):
            newest = c
    verdict = None if newest is None else verdict_marks.read(newest["body"], verdict_marks.REPO)
    if newest is None or verdict is None or verdict.word != "opportunity" or verdict.kept is None:
        return None
    edited = issue.get("lastEditedAt")
    if edited and timestamp(edited) >= timestamp(newest["createdAt"]):
        return None
    return verdict.kept


def parked_due(
    issue: dict[str, Any],
    found: tuple[str, str],
    marker: str,
    days: int,
    now: dt.datetime,
    bot_login: str | None = None,
) -> tuple[str, str]:
    """Spec 092 (S-092-11, S-092-12): the issue's state ``found`` as PARKED_DUE when it reads
    TRIAGED, ``days`` is not 0, and its updatedAt is ``days`` days or more before ``now``, its
    note naming the date of its newest triage comment and how long nothing happened on it;
    any other reading as it is. A goal's plan, an opportunity, and a proposed goal (labelled
    goal-plan, opportunity, or goal-proposal), and a request handed to product intake (its
    newest trusted triage verdict opportunity), wait on the maintainer's answer and keep
    reading TRIAGED"""
    returns = parked_returns(issue, found, marker, days, bot_login)
    if returns is None or now < returns:
        return found
    span = now - timestamp(issue["updatedAt"])
    triaged = [c for c in issue["comments"]["nodes"] if verdict_marks.is_verdict(c["body"])]
    on = timestamp(triaged[-1]["createdAt"]).astimezone(UTC).date().isoformat()
    return PARKED_DUE, f"triaged {on}, nothing since ({span.days} d): {PARKED_FIX}"


def parked_returns(
    issue: dict[str, Any],
    found: tuple[str, str],
    marker: str,
    days: int,
    bot_login: str | None = None,
) -> dt.datetime | None:
    """Spec 092 (S-092-15): when an issue that reads ``found`` goes back to triage as
    PARKED_DUE, ``days`` after its updatedAt, should nothing happen on it: None unless it
    reads TRIAGED with a triage comment, ``days`` is not 0, and it is no proposal or request
    handed to product intake, which parked_due keeps TRIAGED"""
    if found[0] != "TRIAGED" or days == 0 or proposal(issue) or handed_to_intake(issue, marker, bot_login):
        return None
    if not any(verdict_marks.is_verdict(c["body"]) for c in issue["comments"]["nodes"]):
        return None
    return timestamp(issue["updatedAt"]) + dt.timedelta(days=days)


def evidence_lines(body: str) -> str:
    """The lines of an opportunity body's Evidence section, the only one intake_state.py reads
    members from (product-intake's references/opportunity.md); other sections link freely"""
    kept: list[str] = []
    inside = False
    for line in body.splitlines():
        heading = MARKDOWN_HEADING.match(line)
        if heading:
            inside = heading.group(1).lower() == "evidence"
        elif inside:
            kept.append(line)
    return "\n".join(kept)


def grouped_in(issues: list[dict[str, Any]], repo: tuple[str, str]) -> dict[int, list[int]]:
    """#1643: each number the Evidence section of an open opportunity issue (labelled
    opportunity) names, as #N, owner/name#N of the repo, or its URL, with the opportunities
    naming it, ascending; an opportunity never groups itself. From the bodies the first query
    already reads"""
    return groups_of({int(issue["number"]): grouped_text(issue, repo) for issue in issues})


def grouped_text(issue: dict[str, Any], repo: tuple[str, str]) -> list[int]:
    """The numbers of the repo an open opportunity's Evidence section names, from its text, as
    grouped_in reads them; none for an issue that is no opportunity"""
    if OPPORTUNITY_LABEL not in issue_labels(issue):
        return []
    ref = model.ItemRef("/".join(repo), int(issue["number"]))
    return [r.number for r in evidence_refs(issue.get("body") or "", ref) if r.repo.lower() == ref.repo.lower()]


def grouped_facts(facts: model.ItemFacts) -> list[int]:
    """#2923, S-158-6: grouped_text from an opportunity's facts, its `evidence`, reading no text"""
    if model.LabelName(OPPORTUNITY_LABEL) not in facts.labels:
        return []
    return [r.number for r in facts.evidence if r.repo.lower() == facts.ref.repo.lower()]


def groups_of(named: Mapping[int, list[int]]) -> dict[int, list[int]]:
    """grouped_in over the numbers each opportunity names: each with the opportunities naming it"""
    found: dict[int, set[int]] = {}
    for opportunity, numbers in named.items():
        for number in numbers:
            found.setdefault(number, set()).add(opportunity)
    return {n: sorted(by) for n, by in found.items()}


# #2054: product intake's verdict on a request it grouped (its references/opportunity.md),
# "Triage: **opportunity**: grouped into #N ...", names the opportunity as #N or owner/name#N
GROUPED_INTO = re.compile(r"\bgrouped into (?:(?P<owner>[\w.-]+)/(?P<name>[\w.-]+))?#(?P<num>\d+)\b", re.IGNORECASE)
OPPORTUNITY_CLOSED = "OPPORTUNITY_CLOSED"
OPPORTUNITY_LABELS_READ = 20  # labels(first: N) of a grouped request's opportunity, for its planned label
# what a request whose opportunity closed would read otherwise: TRIAGED, or UNBLOCKED by a hold on it
CLOSABLE = ("TRIAGED", "UNBLOCKED")


def grouped_opportunity(issue: dict[str, Any], marker: str, bot_login: str | None, repo: tuple[str, str]) -> Ref | None:
    """#2054: the opportunity of this repo a request handed to product intake was grouped into:
    its newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16) has
    the verdict opportunity and its marker's `grouped` names an item of the repo (a verdict holds
    nothing, S-160-23). None for an opportunity issue
    itself (proposal), a newest trusted verdict of another kind, or one naming no such issue;
    an outsider's triage comment names nothing"""
    if proposal(issue):
        return None
    found = [
        c
        for c in issue["comments"]["nodes"]
        if verdict_marks.is_verdict(c["body"])
        and trusted(login(c.get("author")), str(c.get("authorAssociation") or "NONE"), bot_login)
    ]
    verdict = verdict_marks.read(found[-1]["body"], "/".join(repo)) if found else None
    if verdict is None or verdict.word != "opportunity":
        return None
    own = (repo[0].lower(), repo[1].lower())
    for grouped in verdict.grouped:
        if grouped.repo.lower() == "/".join(own):
            return None if grouped.number == issue["number"] else (*repo, grouped.number)
    return None


def opportunity_closed(
    found: tuple[str, str], opportunity: Ref | None, states: Mapping[Ref, str], planned: Container[Ref]
) -> tuple[str, str]:
    """#2054: the issue's state ``found`` as OPPORTUNITY_CLOSED when it reads TRIAGED or
    UNBLOCKED and the opportunity it was grouped into (grouped_opportunity) closed, its note
    "opportunity #N closed planned" when the opportunity closed as completed carrying the
    planned label, "closed declined" otherwise (one closed as not planned shipped nothing, its
    label left on or not); any other reading (POSTPONED, a question, a pull request in flight,
    a hold still open), an open opportunity, or one whose state wasn't read, as it is"""
    state = states.get(opportunity) if opportunity is not None else None
    if found[0] not in CLOSABLE or opportunity is None or state not in ("CLOSED", "NOT_PLANNED"):
        return found
    outcome = "planned" if state == "CLOSED" and opportunity in planned else "declined"
    return OPPORTUNITY_CLOSED, f"opportunity #{opportunity[2]} closed {outcome}"


def added_by_person(events: list[Any], label: str, bot_login: str | None) -> bool:
    """Whether the newest labeled event adding label names a person as its actor: a User, never
    a Bot (the App) or the --bot-login; an event whose actor can't be read, or no such event in
    those read, counts as no label, so choosing a class stays the maintainer's (N-3, D-10;
    github-ship-watch's watch_state.py reads the class by this rule too)"""
    adding = [e for e in events if isinstance(e, dict) and label in loose_labels([e.get("label")])]
    if not adding:
        return False
    actor = adding[-1].get("actor")
    if not isinstance(actor, dict) or actor.get("__typename") != "User":
        return False
    name = actor.get("login")
    if not isinstance(name, str) or not name or name.endswith("[bot]"):
        return False
    bot = (bot_login or "").removesuffix("[bot]")
    return name.lower() != bot.lower()


def expedite_outcomes(
    repo: str, issues: list[dict[str, Any]], bot_login: str | None, run: Runner = gh_graphql
) -> frozenset[int]:
    """Spec 070: the open accepted opportunities of class expedite, an `expedite` label a person
    added (added_by_person) and no counted `fixed-date` beside it (both read as standard). Their
    label events are read in one query per CLASS_CHUNK, and only for the open issues labelled
    opportunity, planned, and expedite; none, no read"""
    wanted = sorted(
        issue["number"]
        for issue in issues
        if all(name in issue_labels(issue) for name in (OPPORTUNITY_LABEL, PLANNED_LABEL, EXPEDITE_LABEL))
    )
    named = {issue["number"]: issue_labels(issue) for issue in issues}
    owner, _, name = repo.partition("/")
    events = (
        f"timelineItems(itemTypes: [LABELED_EVENT], last: {LABELED_EVENTS})"
        " { nodes { ... on LabeledEvent { label { name } actor { __typename login } } } }"
    )
    found: set[int] = set()
    for start in range(0, len(wanted), CLASS_CHUNK):
        chunk = wanted[start : start + CLASS_CHUNK]
        parts = " ".join(f"n{n}: issue(number: {n}) {{ {events} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            nodes = ((data.get(f"n{n}") or {}).get("timelineItems") or {}).get("nodes")
            if not isinstance(nodes, list):
                fail(f"no label events for {repo}#{n} in the GraphQL response")
            counted = {x for x in CLASS_LABELS if x in named[n] and added_by_person(nodes, x, bot_login)}
            if counted == {EXPEDITE_LABEL}:
                found.add(n)
    return frozenset(found)


def expedite_issues(issues: list[dict[str, Any]], outcomes: frozenset[int], repo: str) -> frozenset[int]:
    """The open issues of an expedite outcome: each opportunity of outcomes, and each open issue
    whose sub-issue parent, in this repo, is one"""
    found = set(outcomes)
    for issue in issues:
        parent = issue.get("parent")
        if parent and parent["repository"]["nameWithOwner"].lower() == repo.lower() and parent["number"] in outcomes:
            found.add(issue["number"])
    return frozenset(found)


def wip_room(
    rows: list[dict[str, Any]],
    wip: int,
    people: frozenset[int] = frozenset(),
    busy: frozenset[int] = frozenset(),
    expedite: frozenset[int] = frozenset(),
) -> dict[str, Any]:
    """How many more issues may start under a WIP limit of ``wip``, counting each issue with
    an open PR as in progress, and the issues ready to start (NEEDS_PR or UNBLOCKED), oldest
    first: build issues are filed in build order. The ``expedite`` ones (spec 070) come first,
    oldest first among them, and count in progress like any other, so they take the next free
    slot and never one past the limit. A person's item (one of ``people``) never counts: the
    limit is on agents' work. ``busy`` are issues whose OFF_MILESTONE hides IN_PROGRESS: they
    count as in progress too"""
    agents = [r for r in rows if r["number"] not in people]
    in_progress = sum(1 for r in agents if r["state"] in IN_FLIGHT or r["number"] in busy)
    ready = sorted(
        (r["number"] for r in agents if r["state"] in ("NEEDS_PR", "UNBLOCKED")), key=lambda n: (n not in expedite, n)
    )
    return {"wip": wip, "in_progress": in_progress, "room": max(wip - in_progress, 0), "ready": ready}


# -- the patched read (spec 103, Part 3) ------------------------------------------------------


@dataclass(frozen=True)
class StateRow:
    """Spec 127: one state this script reads, open or closed, and what reads from it. tier is
    the walk tier that hands it and place its place among that tier's triage states, the hand
    order (None for a state the gate never hands); row the watch row that hands it; holder a
    Holder value of shipmill's item_status.py, who takes its next step when nothing else holds
    the item, and step a Step value, the kind of that step; refined whether its note or verdict
    may change the holder; fact the fact on GitHub that produces it and writer who writes that
    fact (session, person, event, or clock). A state is read from facts, never stored and moved:
    fact and writer are its transitions"""

    name: str
    tier: int | None
    place: int | None
    row: str | None
    holder: str
    step: str | None
    refined: bool
    fact: str
    writer: str


ISSUES_ROW = "ISSUES"  # watch_state.py's row of the issue states it hands


def _row(
    name: str,
    tier: int | None,
    place: int | None,
    row: str | None,
    holder: str,
    step: str | None,
    fact: str,
    writer: str,
    refined: bool = False,
) -> StateRow:
    return StateRow(name, tier, place, row, holder, step, refined, fact, writer)


# Spec 127: every state, in the order its lines print (ORDER reads it from here)
STATES = (
    _row(
        "MARKER_MALFORMED",
        6,
        1,
        ISSUES_ROW,
        "agent",
        "triage",
        "a marker line of shipmill's own that breaks the grammar",
        "session",
    ),
    _row(
        "UNREAD",
        6,
        2,
        ISSUES_ROW,
        "agent",
        "triage",
        "a trusted person's text with no reading bound to it",
        "person",
    ),
    _row(
        "SUSPECT_CLOSE",
        6,
        6,
        ISSUES_ROW,
        "agent",
        "triage",
        "closed as completed with no merged closer, or a closer naming it only mid-line",
        "person",
    ),
    _row(
        "VERIFY_CLOSED", 6, 7, ISSUES_ROW, "agent", "triage", "a person's item closed, its `## Check` not run", "person"
    ),
    _row(
        "DONE_NOT_CLOSED",
        6,
        9,
        ISSUES_ROW,
        "agent",
        "triage",
        "a merged pull request that fixes it, the issue still open",
        "event",
    ),
    _row(
        "DECIDED",
        4,
        1,
        ISSUES_ROW,
        "agent",
        "triage",
        "a trusted answer, or a relay, to its needs-decision question",
        "person",
    ),
    _row(
        "RELAY_REFUSED",
        6,
        23,
        ISSUES_ROW,
        "agent",
        "triage",
        "a relay out of its grammar with the label off",
        "session",
    ),
    _row("VETOED", 4, None, "VETOED", "agent", "triage", "a trusted veto of a decision taken at notify", "person"),
    _row(
        "OFF_MILESTONE", 6, 11, ISSUES_ROW, "agent", "triage", "a build issue outside its feature's milestone", "person"
    ),
    _row(
        "VERIFY_DUE",
        6,
        12,
        ISSUES_ROW,
        "agent",
        "triage",
        "done reported on a person's item, or a parent with a `## Check` whose children closed",
        "person",
    ),
    _row("CHECK_FAILED", 6, 13, ISSUES_ROW, "agent", "triage", "a failed `## Check` on a parent", "person"),
    _row(
        "ASSIGN_DUE", 6, 15, ISSUES_ROW, "agent", "triage", "a `role:` item not assigned to its role's users", "session"
    ),
    _row(
        "HANDOFF_DUE",
        6,
        16,
        ISSUES_ROW,
        "agent",
        "triage",
        "a person's item whose waits closed, with no hand-off yet",
        "event",
    ),
    _row(
        "STALE_HANDOFF",
        6,
        14,
        ISSUES_ROW,
        "agent",
        "triage",
        "a person's item whose parent closed or whose pull requests merged after the hand-off",
        "event",
    ),
    _row("NO_ASSIGNEE", 6, 17, ISSUES_ROW, "agent", "triage", "a person's item with no assignee and no role", "person"),
    _row("UNBLOCKED", 6, 4, ISSUES_ROW, "agent", "build", "an implement verdict whose every wait closed", "event"),
    _row(
        "UNFILLED", 6, 18, ISSUES_ROW, "agent", "triage", "a `Depends on` line with an unfilled placeholder", "session"
    ),
    _row(
        "MALFORMED_DEPENDS",
        6,
        19,
        ISSUES_ROW,
        "agent",
        "triage",
        "a `Depends on` line outside the strict shape",
        "person",
    ),
    _row(
        "HOLD_UNLINKED", 6, 20, ISSUES_ROW, "agent", "triage", "an agent's hold comment that no link records", "session"
    ),
    _row("CYCLE", 6, 21, ISSUES_ROW, "agent", "triage", "a cycle of the repo's open waits with no breaker", "person"),
    _row(
        "SPEC_REFUSED",
        6,
        22,
        ISSUES_ROW,
        "agent",
        "triage",
        "a feature verdict whose spec pull request closed unmerged",
        "person",
    ),
    _row(
        "REVISIT",
        6,
        24,
        ISSUES_ROW,
        "agent",
        "triage",
        "a postponed issue whose revisit paths, direction or release changed",
        "event",
    ),
    _row(
        PARKED_DUE, 6, 25, ISSUES_ROW, "agent", "triage", "triaged with nothing new for `[agents] parked_days`", "clock"
    ),
    _row(
        DECLINE_RECHECK,
        6,
        8,
        ISSUES_ROW,
        "agent",
        "triage",
        "a closed won't fix whose non-goal the direction no longer lists",
        "person",
    ),
    _row(
        OPPORTUNITY_CLOSED,
        6,
        10,
        ISSUES_ROW,
        "agent",
        "triage",
        "a request grouped into an opportunity that closed",
        "person",
    ),
    _row("NEW", 6, 3, ISSUES_ROW, "agent", "triage", "an open issue with no triage verdict", "person"),
    _row("NEEDS_PR", 6, 5, ISSUES_ROW, "agent", "build", "an implement verdict with no linked pull request", "session"),
    _row(
        "AGENT_DRAFT",
        3,
        None,
        "AGENT_DRAFT",
        "agent",
        "land",
        "the App's own draft that closes it, nothing it waits on open",
        "session",
    ),
    _row("IN_PROGRESS", None, None, None, "nobody", "build", "an open pull request that closes it", "session"),
    _row(
        "AGENT_DRAFT_HELD",
        None,
        None,
        None,
        "nobody",
        "build",
        "the App's own draft that closes it, with a wait still open",
        "session",
    ),
    _row(
        "WITH_PERSON",
        None,
        None,
        None,
        "people",
        "person",
        "a person's item handed off, or its check waiting on a person",
        "session",
        refined=True,
    ),
    _row(
        "BLOCKED",
        None,
        None,
        None,
        "nobody",
        None,
        "an open wait: a `Depends on`, a hold, sub-issues, a veto window, a held project",
        "session",
        refined=True,
    ),
    _row("TRIAGED", None, None, None, "nobody", None, "a triage verdict with nothing pending", "session", refined=True),
    _row("POSTPONED", None, None, None, "postponed", None, "a postponed verdict or label", "session"),
    _row(
        "UPSTREAM_UNOWNED",
        None,
        None,
        None,
        "maintainer",
        "decide",
        "an upstream report nobody linked or took",
        "person",
    ),
    _row("UPSTREAM", None, None, None, "elsewhere", None, "an upstream report linked to the owning repo", "session"),
    _row("NEEDS_DECISION", None, None, None, "maintainer", "decide", "the needs-decision label", "session"),
    _row(
        "UNTRUSTED",
        None,
        None,
        None,
        "maintainer",
        "triage",
        "an issue opened by an author D-16 doesn't trust",
        "person",
    ),
)
STATE_ROWS = {r.name: r for r in STATES}
# S-127-3: read from STATES, never kept by hand. ACTION: the states a walk tier hands, which
# make the script exit 1; ORDER: the order the lines print in, then by number, newest first
ACTION = {r.name for r in STATES if r.tier is not None}
ORDER = [r.name for r in STATES]


def row_fields(state: str) -> dict[str, Any]:
    """Spec 127: the tier, place, holder and step of a state's row, for its --json issue line"""
    found = STATE_ROWS[state]
    return {"tier": found.tier, "place": found.place, "holder": found.holder, "step": found.step}


def held_by(row: Mapping[str, Any], roles: Roles | None) -> str:
    """#2485, S-094-4, computed here alone: an issue line's holder is its state's, save a line
    held by people (WITH_PERSON) whose assignees or teams include one of the --role maintainer=
    fillers, a login or a team compared case-blind, which is held by the maintainer. Without
    --role flags no maintainer is resolved, so it stays people"""
    found = str(STATE_ROWS[row["state"]].holder)
    if found != "people" or roles is None:
        return found
    users, teams = roles[MAINTAINER]
    mine = {name.lower() for name in (*users, *teams)}
    waits = [*row.get("assignees", []), *row.get("teams", [])]
    return MAINTAINER if any(str(name).lower() in mine for name in waits) else found


def print_states(as_json: bool) -> None:
    """triage_state.py --states: every row of STATES, one line each, or one JSON object each
    with every column; no repo, no GitHub read"""
    if as_json:
        for r in STATES:
            print(json.dumps(asdict(r), sort_keys=True))
        return

    def cell(value: object) -> str:
        return "-" if value is None else "yes" if value is True else "no" if value is False else str(value)

    widths = (18, 4, 5, 11, 10, 7, 7, 7)
    header = ("STATE", "TIER", "PLACE", "ROW", "HOLDER", "STEP", "REFINED", "WRITER")
    print(" ".join(h.ljust(w) for h, w in zip(header, widths, strict=True)) + " FACT")
    for r in STATES:
        cells = (r.name, r.tier, r.place, r.row, r.holder, r.step, r.refined, r.writer)
        print(" ".join(cell(c).ljust(w) for c, w in zip(cells, widths, strict=True)) + " " + r.fact)


TRIAGE_KEY = "triage"  # snapshot.json's tier 6 reading of each open issue, by number
INPUTS_KEY = "inputs"  # a digest of the repo-wide inputs those readings read
RECONCILED_KEY = "reconciled"  # when tier 6 was last read in full
READ_KEY = "read"  # when tier 6 was last read, in full or patched: the patched read's since
FLAGS_KEY = "flags"  # the flags the snapshot's rows and readings were read with (D-16)
PATCH_KEYS = (TRIAGE_KEY, INPUTS_KEY, RECONCILED_KEY, READ_KEY)
# what triage keeps of an issue beside its row; base, an IN_PROGRESS issue's stack_base (S-130-11);
# flight, true on an issue --wip counts in progress (S-130-9)
KEPT = ("links", "due", "updated", "base", "flight")
# S-130-11, S-130-9: the inputs name it, so readings kept before start records, or before flight, are read again
START_READ = 2
RECONCILE = dt.timedelta(hours=24)  # a reading this old or older is read in full again
# the patched read asks for what changed since a little before the last read, so a clock that
# runs behind GitHub's misses nothing; an issue unchanged since its reading is told by updatedAt
PATCH_OVERLAP = dt.timedelta(minutes=5)
CHANGED_FIRST = 100  # changed issues or pull requests one query reads; more read every open issue
DRIFT = "tier 6 patch drift"
WINDOW_UNTIL = re.compile(r"veto window of #\d+ until (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)")
NAMED_NUMBER = re.compile(r"#(\d+)")
HELD_HEAD = re.compile(r"\Aproject #(\d+) held\Z")
MILESTONES = (
    "milestones(first: 100, orderBy: {field: NUMBER, direction: ASC})"
    " { pageInfo { hasNextPage } nodes { number title } }"
)
INPUT_TAGS = (
    'tags: refs(refPrefix: "refs/tags/", last: 50, orderBy: {field: TAG_COMMIT_DATE, direction: ASC})'
    " { pageInfo { hasPreviousPage startCursor } " + TAG_NODES + " }"
)
INPUTS_QUERY = (
    "\nquery($owner: String!, $name: String!) {\n  repository(owner: $owner, name: $name) {\n    "
    + INPUT_TAGS + "\n    " + MILESTONES + "\n  }\n}\n"
)  # fmt: skip
CHANGED_QUERY = (
    "\nquery($owner: String!, $name: String!, $since: DateTime!) {\n  repository(owner: $owner, name: $name) {\n    "
    + INPUT_TAGS + "\n    " + MILESTONES
    + f"\n    changed: issues(first: {CHANGED_FIRST}, filterBy: {{since: $since}},"
    " orderBy: {field: UPDATED_AT, direction: DESC}) { pageInfo { hasNextPage } nodes { number state updatedAt } }"
    + f"\n    pulls: pullRequests(first: {CHANGED_FIRST}, orderBy: {{field: UPDATED_AT, direction: DESC}})"
    " { pageInfo { hasNextPage } nodes { number updatedAt merged labels(first: 50) { nodes { name } } } }\n  }\n}\n"
)  # fmt: skip


def run_flags(args: argparse.Namespace) -> list[str]:
    """The flags a reading depends on, in the order shipmill gate's StateRead.flags() writes
    them and watch_state.py's state_flags reads them: each --role, --trusted-only, --bot-login"""
    roles = [item for role in args.role or [] for item in ("--role", role)]
    trusted = ["--trusted-only"] if args.trusted_only else []
    bot = [] if args.bot_login is None else ["--bot-login", args.bot_login]
    return roles + trusted + bot


class Stored:
    """What snapshot.json keeps of the last tier 6 read: the flags it was read with, each open
    issue's reading by number (its row, links, due, and updated), the inputs digest, and when
    it was last read in full (reconciled) and at all (read)"""

    def __init__(
        self,
        flags: list[str],
        triage: dict[int, dict[str, Any]],
        inputs: str,
        reconciled: dt.datetime,
        read: dt.datetime,
    ) -> None:
        self.flags, self.triage, self.inputs, self.reconciled, self.read = flags, triage, inputs, reconciled, read


def stored_time(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a time")
    moment = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError(f"{what} must name its UTC offset")
    return moment


def stored_row(key: object, row: object) -> tuple[int, dict[str, Any]]:
    """One issue's kept reading: its --json row with links (numbers), due and updated (a time
    or null); ValueError on any other shape"""
    if not isinstance(key, str) or not key.isdigit() or not isinstance(row, dict):
        raise ValueError(f"triage holds {str(key)[:20]!r} as {str(row)[:100]}, not a reading by number")
    if row.get("number") != int(key) or not isinstance(row.get("state"), str) or row["state"] not in ORDER:
        raise ValueError(f"triage's #{key} has no number or state of its own")
    if not isinstance(row.get("title"), str) or not isinstance(row.get("note"), str):
        raise ValueError(f"triage's #{key} has no title or note")
    links = row.get("links")
    if not isinstance(links, list) or not all(type(n) is int for n in links):
        raise ValueError(f"triage's #{key} has no links as numbers")
    for field in ("due", "updated"):
        if field not in row:
            raise ValueError(f"triage's #{key} has no {field}")
        if row[field] is not None:
            stored_time(row[field], f"triage's #{key} {field}")
    base = row.get("base")
    if base is not None and (type(base) is not int or base < 1):
        raise ValueError(f"triage's #{key} has base {str(base)[:20]!r}, not a pull request's number")
    if "flight" in row and row["flight"] is not True:
        raise ValueError(f"triage's #{key} has flight {str(row['flight'])[:20]!r}, not true")
    return int(key), row


def load_stored(path: Path) -> tuple[dict[str, Any], Stored | None]:
    """snapshot.json as a JSON object (empty when it is missing or no object), and what it
    keeps of tier 6 when it keeps it all as triage_state.py writes it; else None, so the read
    is in full (S-103-20). Like the rest of the snapshot it is a cache: an unreadable one is
    read again, never an error"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:  # a missing file too
        return {}, None
    except ValueError:  # UnicodeDecodeError and a JSON error are ValueErrors
        return {}, None
    if not isinstance(data, dict):
        return {}, None
    if any(key not in data for key in (FLAGS_KEY, *PATCH_KEYS)):
        return data, None
    try:
        flags = data[FLAGS_KEY]
        if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
            raise ValueError("flags must be a list of strings")
        if not isinstance(data[TRIAGE_KEY], dict) or not isinstance(data[INPUTS_KEY], str):
            raise ValueError("triage must be an object and inputs a digest")
        triage = dict(stored_row(k, v) for k, v in data[TRIAGE_KEY].items())
        reconciled = stored_time(data[RECONCILED_KEY], RECONCILED_KEY)
        read = stored_time(data[READ_KEY], READ_KEY)
    except ValueError:
        return data, None
    return data, Stored(flags, triage, data[INPUTS_KEY], reconciled, read)


class Changed:
    """What changed on the forge since a time: each issue updated since, open or closed, with
    its state and updatedAt, and the pull requests updated since"""

    def __init__(self, issues: dict[int, tuple[str, str]], pulls: set[int]) -> None:
        self.issues, self.pulls = issues, pulls


def changed_of(data: dict[str, Any], since: dt.datetime) -> Changed | None:
    """CHANGED_QUERY's issues and pull requests; None when more changed than one query reads,
    or a merged pull request labelled decided changed, which may open a veto window (spec 067)
    over build issues whose links don't name it yet: either reads every open issue instead"""
    issues = data["changed"]
    if issues["pageInfo"]["hasNextPage"]:
        return None
    found = {int(n["number"]): (str(n["state"]), str(n["updatedAt"])) for n in issues["nodes"]}
    pulls = [n for n in data["pulls"]["nodes"] if timestamp(n["updatedAt"]) >= since]
    if data["pulls"]["pageInfo"]["hasNextPage"] and len(pulls) == len(data["pulls"]["nodes"]):
        return None
    if any(n["merged"] and DECIDED_LABEL in issue_labels(n) for n in pulls):
        return None
    return Changed(found, {int(n["number"]) for n in pulls})


def inputs_of(
    data: dict[str, Any], stable_pattern: re.Pattern[str], args: argparse.Namespace, direction: str | None
) -> str:
    """The digest of the repo-wide inputs tier 6 reads (spec 103): the newest stable tag, the
    milestones, the roles, the --home and the markers and labels the readings name,
    --parked-days, and the newest direction commit of a checkout with the direction"""
    stable = latest_stable(data["tags"]["nodes"], stable_pattern)
    milestones = data["milestones"]
    read = {
        "stable": None if stable is None else [stable[1], stable[0].isoformat()],
        "milestones": [[m["number"], m["title"]] for m in milestones["nodes"]],
        "more_milestones": bool(milestones["pageInfo"]["hasNextPage"]),
        "roles": sorted(args.role or []),
        "home": args.home,
        "marker": args.marker,
        "postponed": args.postponed_label,
        "stable_tags": args.stable_tag_regex,
        "parked_days": args.parked_days,  # spec 092: when a TRIAGED reading turns PARKED_DUE
        "direction": direction,
        "start": START_READ,
    }
    return hashlib.sha256(json.dumps(read, sort_keys=True).encode()).hexdigest()[:16]


def plan_reread(stored: Stored, changed: Changed, now: dt.datetime) -> tuple[set[int], set[int]]:
    """S-103-17 to S-103-19: the open issues a patched read reads again, and the ones that
    closed since. Again: each issue updated since its reading (a new one too), each whose
    links name an issue or pull request updated since (the reverse index, so a blocker's close
    reads its dependents again), and each whose due has passed; an issue whose updatedAt is
    the one its reading kept is unchanged"""
    opened: set[int] = set()
    closed: set[int] = set()
    for number, (state, updated) in changed.issues.items():
        kept = stored.triage.get(number)
        if kept is not None and kept["updated"] == updated:
            continue
        (opened if state == "OPEN" else closed).add(number)
    touched = opened | closed | changed.pulls
    reread = set(opened)
    for number, row in stored.triage.items():
        if number in closed:
            continue
        if touched & set(row["links"]):
            reread.add(number)
        if row["due"] is not None and stored_time(row["due"], "due") <= now:
            reread.add(number)
    return reread, closed


def same_repo(ref: Ref, repo: tuple[str, str]) -> bool:
    return fold(ref)[:2] == fold((*repo, 0))[:2]


def direct_refs(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> set[int]:
    """The repo's numbers an issue's reading reads only the state of, never the issue itself:
    its Depends on lines, hold comments, blockedBy, linked pull requests, and reverts"""
    refs = [*item_depends(issue, repo, bot_login), *hold_refs(issue, repo, bot_login)]
    refs += [r for r, (kind, _, _) in native_holds(issue).items() if kind == "native"]
    found = {r[2] for r in refs if same_repo(r, repo)}
    found |= {n for n, _, _ in linked_prs(issue, bot_login)}
    for merged, revert in reverts(issue, bot_login).items():
        found |= {merged, revert}
    return found


def in_repo(node: Mapping[str, Any], repo: tuple[str, str]) -> bool:
    """Whether a parent or sub-issue node is one of the repo's own"""
    return str(node["repository"]["nameWithOwner"]).lower() == "/".join(repo).lower()


def relatives(issue: Mapping[str, Any], repo: tuple[str, str], opened: bool) -> set[int]:
    """The repo's issues that are an issue's parent or sub-issues; with opened, the open ones"""
    nodes = [issue.get("parent"), *((issue.get("subIssues") or {}).get("nodes") or [])]
    return {int(n["number"]) for n in nodes if n and in_repo(n, repo) and (not opened or n.get("state") == "OPEN")}


def structural(issue: Mapping[str, Any], repo: tuple[str, str]) -> set[int]:
    """The repo's open issues an issue's reading reads whole: its parent and its sub-issues"""
    return relatives(issue, repo, opened=True)


def context_of(
    stored: Stored, reread: set[int], closed: set[int], repo: tuple[str, str], bot_login: str | None
) -> Context:
    """The open issues read beside the ones read again, whose own fields their readings need:
    the parent and sub-issues, and the other issues their links name that they don't read only
    the state of (a grandparent, an opportunity grouping it, its project's head)"""

    def more(nodes: list[dict[str, Any]]) -> list[int]:
        found: set[int] = set()
        for issue in nodes:
            number = int(issue["number"])
            found |= structural(issue, repo)
            kept = stored.triage.get(number)
            if kept is not None:
                found |= {n for n in kept["links"] if n in stored.triage} - direct_refs(issue, repo, bot_login)
        return sorted(found - reread - closed)

    return more


def issue_links(
    issue: dict[str, Any],
    repo: tuple[str, str],
    bot_login: str | None,
    by_number: Mapping[int, dict[str, Any]],
    loop: Sequence[Ref],
    grouped: Sequence[int],
    window: str | None,
    started: Started | None,
    held: str | None,
) -> list[int]:
    """The repo's numbers an open issue's reading depends on (spec 103): its Depends on lines,
    hold comments, blockedBy, parent (and the parent's own) and sub-issues, the members of a
    cycle through it, the pull requests that name it or revert one that did, the opportunities
    grouping it, the pull requests whose veto window holds it, and its project's head and check"""
    number = int(issue["number"])
    found = direct_refs(issue, repo, bot_login) | relatives(issue, repo, opened=False)
    parent = issue.get("parent")
    if parent and in_repo(parent, repo):
        above = (by_number.get(int(parent["number"])) or {}).get("parent")
        if above and in_repo(above, repo):
            found.add(int(above["number"]))
    found |= {ref[2] for ref in loop if same_repo(ref, repo)}
    found |= set(grouped)
    found |= {int(n) for n in NAMED_NUMBER.findall(window or "")}
    if started is not None:
        found |= {started.head, started.check}
    head = HELD_HEAD.match(held or "")
    if head is not None:
        found.add(int(head.group(1)))
    found.discard(number)
    return sorted(found)


def window_due(window: str | None) -> str | None:
    """When a veto window that holds an issue ends, its reading's change by the clock alone;
    the earliest of several"""
    ends = sorted(WINDOW_UNTIL.findall(window or ""))
    return ends[0] if ends else None


def parked_at(issue: dict[str, Any], state: str, marker: str, days: int, bot_login: str | None) -> str | None:
    """Spec 092: when a TRIAGED reading turns PARKED_DUE by the clock alone (parked_due), its
    updatedAt plus --parked-days; None for any reading that never does"""
    if state != "TRIAGED" or days == 0 or proposal(issue) or handed_to_intake(issue, marker, bot_login):
        return None
    moment = timestamp(issue["updatedAt"]) + dt.timedelta(days=days)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_after_due(state: str, note: str) -> str | None:
    """Spec 133: when a BLOCKED `check waits until <time>` reading (parent_check's) turns
    VERIFY_DUE by the clock alone, that time; None for any other reading"""
    found = CHECK_WAITS_UNTIL.match(note) if state == "BLOCKED" else None
    return None if found is None else found.group(1)


def kept_due(dues: Sequence[str | None]) -> str | None:
    """A kept reading's due (spec 103): the earliest of the times the clock alone changes it at"""
    return min((d for d in dues if d is not None), default=None)


def printed_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """A kept reading as --json prints it, without what triage keeps beside it"""
    return {k: v for k, v in row.items() if k not in KEPT}


class Patch:
    """One --patch read (spec 103, Part 3): the file, what it kept, this run's flags and inputs,
    and the issues read again with the ones that closed (reread None: every open issue is read).
    bases: each reading's base after rows, the kept ones' too, for stacked (S-130-11).
    patched: the read is by number; compare: a full read with a patched one to compare against"""

    def __init__(
        self,
        path: Path,
        data: dict[str, Any],
        stored: Stored | None,
        flags: list[str],
        inputs: str,
        reread: set[int] | None,
        closed: set[int],
        now: dt.datetime,
    ) -> None:
        self.path, self.data, self.stored, self.flags, self.inputs = path, data, stored, flags, inputs
        self.reread, self.closed, self.now = reread, closed, now
        self.bases: dict[int, int] = {}  # rows' readings' stack_base by number (S-130-11), once rows ran
        self.flight: set[int] = set()  # the readings --wip counts in progress (S-130-9), once rows ran
        self.patched = stored is not None and reread is not None and now - stored.reconciled < RECONCILE
        self.compare = stored is not None and reread is not None and not self.patched

    def numbers(self) -> list[int] | None:
        return None if not self.patched or self.reread is None else sorted(self.reread)

    def rows(self, fresh: dict[int, dict[str, Any]], drift: Callable[[str], object]) -> list[dict[str, Any]]:
        """Every open issue's reading after this read: the fresh ones, with each other kept from
        triage when the read was patched; a full read compares each kept one it would have
        kept with its own (S-103-21), drift taking one line for each that differs. snapshot.json
        then keeps them, with the inputs, reconciled, and read"""
        stored = self.stored
        if self.patched and stored is not None:
            reread = self.reread or set()
            readings = {n: r for n, r in stored.triage.items() if n not in reread and n not in self.closed}
            readings.update(fresh)
            reconciled = stored.reconciled
        else:
            if self.compare and stored is not None:
                self.drifted(stored, fresh, drift)
            readings, reconciled = dict(fresh), self.now
        self.save(readings, reconciled)
        self.bases = {n: int(r["base"]) for n, r in readings.items() if r.get("base") is not None}
        self.flight = {n for n, r in readings.items() if r.get("flight") is True}
        return [printed_row(r) for r in readings.values()]

    def drifted(self, stored: Stored, fresh: dict[int, dict[str, Any]], drift: Callable[[str], object]) -> None:
        skip = (self.reread or set()) | self.closed
        for number in sorted(set(stored.triage) | set(fresh)):
            kept, read = stored.triage.get(number), fresh.get(number)
            if number in skip or (kept is not None and read is not None and printed_row(kept) == printed_row(read)):
                continue
            patched = "none" if kept is None else kept["state"]
            found = "none" if read is None else read["state"]
            drift(f"{DRIFT}: #{number} {patched} != {found}\n")

    def save(self, readings: dict[int, dict[str, Any]], reconciled: dt.datetime) -> None:
        """snapshot.json with the readings, written to a temporary file and moved into place, as
        the gate writes it; the rest of the file stays when it was read with the same flags,
        and goes otherwise, so nothing in it was read with other flags (D-16)"""
        same = self.data.get(FLAGS_KEY) == self.flags
        data = {k: v for k, v in self.data.items() if same and k not in PATCH_KEYS}
        data[FLAGS_KEY] = list(self.flags)
        data[TRIAGE_KEY] = {str(n): readings[n] for n in sorted(readings)}
        data[INPUTS_KEY] = self.inputs
        data[RECONCILED_KEY] = reconciled.isoformat()
        data[READ_KEY] = self.now.isoformat()
        temp = self.path.with_name(f".{self.path.name}.patch.tmp")
        try:
            temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            os.replace(temp, self.path)
        except OSError as exc:  # exit 2: an uncaught one exits 1, which reads as a tier 6 with no rows
            fail(f"--patch can't write {self.path}: {exc.strerror or exc}; make it a writable file or remove it")


def begin_patch(
    path: Path,
    args: argparse.Namespace,
    run: Runner,
    stable_pattern: re.Pattern[str],
    direction: DirectionHistory | None,
    now: dt.datetime,
) -> Patch:
    """S-103-17, S-103-20: what a --patch read reads. With a triage read with this run's flags,
    one query reads the inputs and what changed since its last read; else one reads the inputs
    alone. The read is patched when that triage was read in full under RECONCILE ago, with the
    same inputs, and no more changed than one query reads"""
    owner, _, name = args.repo.partition("/")
    base: Variables = {"owner": owner, "name": name}
    data, stored = load_stored(path)
    flags = run_flags(args)
    usable = stored if stored is not None and stored.flags == flags else None
    if usable is None:
        answer = repository(run, INPUTS_QUERY, base)
    else:
        since = (usable.read - PATCH_OVERLAP).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        answer = repository(run, CHANGED_QUERY, {**base, "since": since})
    page_tags(run, base, dict(SIZES), answer["tags"], stable_pattern)
    newest = None if direction is None else direction.newest()
    inputs = inputs_of(answer, stable_pattern, args, None if newest is None else newest[1])
    reread: set[int] | None = None
    closed: set[int] = set()
    if usable is not None and usable.inputs == inputs:
        changed = changed_of(answer, usable.read - PATCH_OVERLAP)
        if changed is not None:
            reread, closed = plan_reread(usable, changed, now)
    return Patch(path, data, usable, flags, inputs, reread, closed, now)


# #2924, S-158-6: the triage read's state rule as one function over an issue's facts and its read's
# context, which the run calls with the context its reads give and model.derive calls, through
# TriageRules, with the context the facts it holds give. Nothing below reads GitHub but the repo
# reads a reader hands in (RepoReads: tags, decided spec pull requests, the direction)


def project_check_rule(
    facts: model.ItemFacts,
    started: Started,
    states: Mapping[Ref, str],
    seen: Holds,
    bot_login: str | None,
    now: dt.datetime,
) -> tuple[str, str]:
    """project_check over a check issue's facts and its holds as holds_facts reads them: its
    Depends on lines and the issues it is blocked by (not its sub-issues, the project's parts)"""
    if not started.done:
        return "BLOCKED", started.waits_note()
    native = {r: s for r, (kind, s, _) in seen.native.items() if kind == "native"}
    named = {fold(ref_of(r)) for r in facts.depends.refs} | {fold(r) for r in native}
    read = {**{fold(r): s for r, s in states.items()}, **{fold(r): s for r, s in native.items()}}
    still = sorted(r for r in named if read.get(r) not in CLOSED_STATES)
    if still:
        shown = " ".join(f"{r[0]}/{r[1]}#{r[2]}:{read.get(r, '?').lower()}" for r in still)
        return "BLOCKED", f"{shown} project #{started.head}"
    return check_rule(remark_checks(facts.comments, bot_login), started.ends, f"project #{started.head}", now)


def unowned_facts(facts: model.ItemFacts, home: str | None) -> bool:
    """unowned over an issue's facts: no --home, no assignee, and no Depends on line, blocked-by
    relation or sub-issue naming an item of another repo"""
    if home is not None or facts.assignees:
        return False
    here = facts.ref.repo.casefold()
    return all(r.repo.casefold() == here for r in (*facts.depends.refs, *facts.blocked_by, *facts.children))


def owned_rule(verdict: tuple[str, str] | None, facts: model.ItemFacts, home: str | None) -> tuple[str, str] | None:
    """owned_upstream over an issue's facts"""
    if verdict is None or verdict[0] != "UPSTREAM" or not unowned_facts(facts, home):
        return verdict
    asks = verdict[1].endswith(", asks the maintainer")
    return "UPSTREAM_UNOWNED", f"{UNOWNED_NOTE}, asks the maintainer" if asks else UNOWNED_NOTE


def newest_trusted(facts: model.ItemFacts, bot_login: str | None) -> model.TriageVerdict | None:
    """The verdict of an issue's newest triage comment by a trusted author (D-16); None without one"""
    found = [
        r.verdict
        for r in facts.comments
        if r.mark is model.CommentMark.TRIAGE
        and r.verdict is not None
        and trusted(r.author.login, r.author.association.value, bot_login)
    ]
    return found[-1] if found else None


def opportunity_rule(facts: model.ItemFacts, bot_login: str | None) -> Ref | None:
    """grouped_opportunity over an issue's facts: the item of its repo its newest trusted verdict,
    an opportunity, says it was grouped into (a verdict holds nothing, S-160-23)"""
    if any(name in facts.labels for name in PROPOSAL_LABELS):
        return None
    newest = [
        r
        for r in facts.comments
        if r.mark is model.CommentMark.TRIAGE and trusted(r.author.login, r.author.association.value, bot_login)
    ]
    if not newest or newest[-1].verdict is None or newest[-1].verdict.word != "opportunity":
        return None
    grouped = newest[-1].verdict.grouped
    if grouped:
        return None if grouped[0].number == facts.number else ref_of(grouped[0])
    return None


def direction_rule_facts(
    facts: model.ItemFacts, state: tuple[str, str], bot_login: str | None, direction: DirectionIds | None
) -> tuple[str, str]:
    """direction_revisit over an issue's facts: its newest trusted verdict's first line's goals,
    or the non-goal its Won't fix hits"""
    if direction is None or state[0] not in DIRECTION_REVISITED:
        return state
    verdict = newest_trusted(facts, bot_login)
    if verdict is None or verdict.word in INTAKE_VERDICTS:
        return state
    for goal in verdict.lead:
        gone = direction.goal_gone(goal.goal)
        if gone is not None:
            return "REVISIT", gone
    if verdict.lead:
        return state
    if verdict.hits is not None and direction.non_goal_gone(verdict.hits):
        return "REVISIT", f"hits {verdict.hits}, which the direction no longer lists"
    return state


def parked_back(facts: model.ItemFacts, found: tuple[str, str], days: int, bot_login: str | None) -> dt.datetime | None:
    """parked_returns over an issue's facts"""
    if found[0] != "TRIAGED" or days == 0 or any(name in facts.labels for name in PROPOSAL_LABELS):
        return None
    verdict = newest_trusted(facts, bot_login)
    if verdict is not None and verdict.word == "opportunity":
        return None
    if not any(r.mark is model.CommentMark.TRIAGE for r in facts.comments):
        return None
    if facts.updated_at is None:
        raise ReleaseError(f"{facts.ref}: its facts carry no updatedAt to park it by")
    return timestamp(facts.updated_at) + dt.timedelta(days=days)


def parked_rule(
    facts: model.ItemFacts, found: tuple[str, str], days: int, now: dt.datetime, bot_login: str | None
) -> tuple[str, str]:
    """parked_due over an issue's facts"""
    returns = parked_back(facts, found, days, bot_login)
    if returns is None or now < returns or facts.updated_at is None:
        return found
    span = now - timestamp(facts.updated_at)
    triaged = [r for r in facts.comments if r.mark is model.CommentMark.TRIAGE]
    on = triaged[-1].at.astimezone(UTC).date().isoformat()
    return PARKED_DUE, f"triaged {on}, nothing since ({span.days} d): {PARKED_FIX}"


@dataclass(frozen=True)
class Setup:
    """#2924: the triage read's flags its state rule reads: --marker, --postponed-label,
    --bot-login, --trusted-only, --home, the --role flags and --parked-days"""

    marker: str = "Triage:"
    postponed: str = "postponed"
    bot_login: str | None = None
    trusted_only: bool = False
    home: str | None = None
    roles: Roles | None = None
    parked_days: int = 0

    def maintainers(self) -> frozenset[str]:
        return maintainers_of(self.roles)


@dataclass(frozen=True)
class ReadContext:
    """#2924: what one read gives the state rule beside an issue's own facts: each open issue's
    gate, the loops it is on, the states and close times of the items its holds name, which of
    them are issues and which opportunities closed planned, build issues' veto windows, held and
    started projects, each request's opportunity, the newest stable tag, the Revisit on reader,
    the direction's ids, and the source a parent's facts are read through"""

    repo: tuple[str, str]
    gates: Mapping[int, tuple[str, str] | None]
    loops: Mapping[int, list[Ref]]
    states: dict[Ref, str]
    closes: dict[Ref, str]
    issues: Container[Ref]
    planned: Container[Ref]
    windows: Mapping[int, str]
    held: Mapping[int, str]
    started: Mapping[int, Started]
    opportunities: Mapping[int, Ref | None]
    stable: tuple[dt.datetime, str] | None
    revisits: Revisits | None
    ids: DirectionIds | None
    items: model.ItemSource


def read_state(
    setup: Setup,
    context: ReadContext,
    number: int,
    facts: model.ItemFacts | None,
    issue: dict[str, Any] | None,
    relations: model.ItemSource,
    now: dt.datetime,
    cycle: Cycle | None = None,
) -> tuple[str, str]:
    """#2924, S-158-6: an open issue's state and note: its gate, else classify_open, then spec 111's
    direction, its opportunity's close (#2054) and parking (spec 092). With facts, each reading
    comes from them, the items its holds and relations name through ``relations``, and its
    parent's through the context's source; with no node (``issue`` None) it reads no text at all.
    An issue whose facts are refused (facts None) reads its node's text, as before spec 158"""
    gate = context.gates[number]
    if gate is not None:
        return prose_held(gate, facts, setup.bot_login, None)
    bot = setup.bot_login
    if facts is None and issue is None:
        raise ValueError(f"#{number}: the state rule reads an issue's facts or its node")
    held_by = None if facts is None else holds_facts(facts, bot, relation_reads(facts, relations, HOLD_AGE))
    parent = None if facts is None else parent_facts(facts, context.items, issue or {})
    found = classify_open(
        issue,
        setup.marker,
        setup.postponed,
        context.states,
        context.stable,
        context.repo,
        bot,
        context.closes,
        roles=setup.roles,
        cycle=cycle,
        home=setup.home,
        revisits=context.revisits,
        window=context.windows.get(number),
        issues=context.issues,
        project=context.held.get(number),
        started=context.started.get(number),
        now=now,
        held_by=held_by,
        pulls=None if facts is None else pulls_rule(facts, bot),
        person=None if facts is None else person_facts(facts, bot, parent),
        decisions=None if facts is None else decisions_facts(facts, bot),
        checks_by=None if facts is None else checks_facts(facts, bot),
        facts=facts,
    )
    return prose_held(settle(setup, context, number, facts, issue, found, now), facts, bot, context.windows.get(number))


# S-160-13: the holders whose hold a text owed a reading waits behind: the maintainer's, a
# person's, and one outside the repo's (spec 141's waiting holders a person or the world holds)
PERSON_HOLDERS = frozenset({"maintainer", "people", "elsewhere"})


def prose_held(
    found: tuple[str, str], facts: model.ItemFacts | None, bot_login: str | None, window: str | None
) -> tuple[str, str]:
    """S-160-13, S-160-14 (spec 160 section 3): an open issue's reading with its texts read once:
    MARKER_MALFORMED or UNREAD, held by the agent (readings.item_rule), in place of every state
    the agent or nobody would otherwise hold, so no lifecycle move closes, files, builds or lands
    it while a trusted person's text waits unread; a person's hold (a state the maintainer, a
    person or the world holds) and a build issue's veto window stay, as they rank above it, save a
    question a trusted person's unread comment follows: it may be the answer, so it is read first
    (S-160-21). An issue whose facts are refused, read by its text, reads as before"""
    if facts is None:
        return found
    if STATE_ROWS[found[0]].holder in PERSON_HOLDERS and not answer_unread(found, facts, bot_login):
        return found
    if window is not None and found[0] == "BLOCKED" and found[1].startswith(window):
        return found
    prose = readings.item_rule(facts, bot_login)
    return found if prose is None else (prose.state, prose.note or "")


def settle(
    setup: Setup,
    context: ReadContext,
    number: int,
    facts: model.ItemFacts | None,
    issue: dict[str, Any] | None,
    found: tuple[str, str],
    now: dt.datetime,
) -> tuple[str, str]:
    """classify_open's reading of an open issue with spec 111's direction, its opportunity's
    close (#2054) and parking (spec 092), from its facts, or its node's text when they are refused"""
    bot = setup.bot_login
    opportunity = context.opportunities.get(number)
    if facts is None:
        if issue is None:
            raise ValueError(f"#{number}: the state rule reads an issue's facts or its node")
        revisited = direction_revisit(issue, found, setup.marker, bot, context.ids)
        ended = opportunity_closed(revisited, opportunity, context.states, context.planned)
        return parked_due(issue, ended, setup.marker, setup.parked_days, now, bot)
    revisited = direction_rule_facts(facts, found, bot, context.ids)
    ended = opportunity_closed(revisited, opportunity, context.states, context.planned)
    return parked_rule(facts, ended, setup.parked_days, now, bot)


def breaking(
    loops: Mapping[int, list[Ref]], labels: Mapping[int, model.Labels], read: Callable[[int], tuple[str, str]]
) -> set[int]:
    """Spec 041: the issues on a loop that break it, one waiting on a question (labelled
    needs-decision) or reading MALFORMED_DEPENDS (read before CYCLE, so whatever its loop)"""
    return {n for n in loops if DECISION_LABEL in labels[n] or read(n)[0] == "MALFORMED_DEPENDS"}


def cycle_of(number: int, loops: Mapping[int, list[Ref]], breakers: set[int]) -> Cycle | None:
    """An issue's loop and the issue on it that breaks it, if any (spec 041); None off any loop"""
    loop = loops.get(number)
    if loop is None:
        return None
    return loop, next((r for r in loop if r[2] in breakers - {number}), None)


class KnownItems:
    """#2924: model.ItemSource over the facts a reader holds, all read at ``read_at``: an item it
    holds no facts for is Unread; it lists no repo and reads no GitHub"""

    def __init__(self, known: Mapping[model.ItemRef, model.ItemFacts], read_at: dt.datetime) -> None:
        self._known = known
        self._read_at = read_at

    def read(
        self, refs: Sequence[model.ItemRef], *, max_age: dt.timedelta
    ) -> Mapping[model.ItemRef, model.Known | model.Unread]:
        return {
            ref: model.Known(self._known[ref], self._read_at)
            if ref in self._known
            else model.Unread(ref, "not among the facts held")
            for ref in refs
        }

    def listed_at(self, repo: str) -> dt.datetime | None:
        return None

    def forget(self, refs: Iterable[model.ItemRef]) -> None:
        return None


class RepoReads(Protocol):
    """#2924: what the triage state rule reads of a repo that is no item's facts, each read only
    when an issue needs it: its newest stable tag (a postponed issue), the Revisit on reader
    over its tags, the merged decided pull requests (a build issue's veto window, spec 067) and
    the direction's ids (spec 111, None in a repo with no direction)"""

    def stable(self, repo: str) -> tuple[dt.datetime, str] | None: ...

    def revisits(self, repo: str) -> Revisits | None: ...

    def decided(self, repo: str, now: dt.datetime) -> Sequence[dict[str, Any]]: ...

    def direction(self, repo: str) -> DirectionIds | None: ...


@dataclass(frozen=True)
class Releases:
    """#2924: RepoReads over what a read already holds: the run's own reads, or a test's"""

    tag: tuple[dt.datetime, str] | None = None
    reader: Revisits | None = None
    pulls: Sequence[dict[str, Any]] = ()
    ids: DirectionIds | None = None

    def stable(self, repo: str) -> tuple[dt.datetime, str] | None:
        return self.tag

    def revisits(self, repo: str) -> Revisits | None:
        return self.reader

    def decided(self, repo: str, now: dt.datetime) -> Sequence[dict[str, Any]]:
        return self.pulls

    def direction(self, repo: str) -> DirectionIds | None:
        return self.ids


TAGS_FIRST = TAGS_PAGE.replace(", $cursor: String!", "").replace(", before: $cursor", "")


class LiveReads:
    """#2924: RepoReads from GitHub, each read once per repo and only when asked: the tags as
    the triage read's first query reads them (paged back to the newest stable one), the decided
    pull requests as fetch_decided_prs reads them, and in a checkout holding the direction
    (``top``'s docs/product.md) its ids from `shipmill product show` and its history"""

    def __init__(
        self,
        top: Path,
        bot_login: str | None,
        pattern: re.Pattern[str] = STABLE,
        run: Runner = gh_graphql,
        execute: Execute = capture,
    ) -> None:
        self.top, self.bot_login, self.pattern, self.run, self.execute = top, bot_login, pattern, run, execute
        self._tags: dict[str, dict[str, Any]] = {}
        self._revisits: dict[str, Revisits] = {}
        self._decided: dict[str, list[dict[str, Any]]] = {}
        self._ids: DirectionIds | None = None

    def steered(self) -> bool:
        return (self.top / "docs" / "product.md").is_file()

    def tags(self, repo: str) -> dict[str, Any]:
        if repo not in self._tags:
            owner, _, name = repo.partition("/")
            base: Variables = {"owner": owner, "name": name}
            sizes = {**SIZES, TAGS_FIRST: SIZES[TAGS_PAGE]}
            tags: dict[str, Any] = sized(self.run, TAGS_FIRST, base, sizes, "the tags")["tags"]
            page_tags(self.run, base, sizes, tags, self.pattern)
            self._tags[repo] = tags
        return self._tags[repo]

    def stable(self, repo: str) -> tuple[dt.datetime, str] | None:
        return latest_stable(self.tags(repo)["nodes"], self.pattern)

    def revisits(self, repo: str) -> Revisits | None:
        if repo not in self._revisits:
            owner, _, name = repo.partition("/")
            history = DirectionHistory(owner, name, self.run) if self.steered() else None
            self._revisits[repo] = Revisits(
                owner, name, self.tags(repo), self.pattern, run=self.run, execute=self.execute, direction=history
            )
        return self._revisits[repo]

    def decided(self, repo: str, now: dt.datetime) -> Sequence[dict[str, Any]]:
        if repo not in self._decided:
            self._decided[repo] = fetch_decided_prs(repo, self.bot_login, now, self.run)
        return self._decided[repo]

    def direction(self, repo: str) -> DirectionIds | None:
        if not self.steered():
            return None
        if self._ids is None:
            self._ids = DirectionIds(product_show(self.execute))
        return self._ids


def decided_holds(
    pulls: Sequence[dict[str, Any]],
    builds: Mapping[int, str | None],
    bot_login: str | None,
    now: dt.datetime,
    maintainers: Container[str] = frozenset(),
) -> dict[int, list[Veto]]:
    """spec_holds over the merged decided pull requests already read"""
    holds: dict[str, list[Veto]] = {}
    for pull in sorted(pulls, key=lambda p: (p["mergedAt"], p["number"])):
        hold = veto_hold(pull, bot_login, now, maintainers)
        if hold is None:
            continue
        for path in dict.fromkeys(str(f["path"]) for f in pull["files"]["nodes"]):
            holds.setdefault(path, []).append(hold)
    return {n: holds[path] for n, path in builds.items() if path is not None and path in holds}


def named_refs(facts: model.ItemFacts, bot_login: str | None) -> set[Ref]:
    """The items an open issue's holds name whose state the run reads (upstream_refs,
    dependency_refs and the reverts the --bot-login recorded), as Refs"""
    found = {ref_of(r) for remark in facts.comments for r in remark.holds}
    found |= {ref_of(r) for r in facts.depends.refs}
    found |= {(*ref_of(facts.ref)[:2], r) for r in pulls_rule(facts, bot_login).reverts.values()}
    return found


def facts_context(
    known: Mapping[model.ItemRef, model.ItemFacts], repo: str, setup: Setup, reads: RepoReads, now: dt.datetime
) -> tuple[ReadContext, dict[int, model.ItemFacts]]:
    """#2924: the context the triage read's run gives its open issues, from the facts a reader
    holds instead of its reads: the open issues of ``repo`` among them, and every other item's
    state and close time from its own facts (UNKNOWN for one it holds none of, as a read GitHub
    gave no state for). Also those open issues' facts, by number"""
    owner, _, name = repo.partition("/")
    here = (owner, name)
    source = KnownItems(known, now)
    opens = {
        f.number: f
        for f in known.values()
        if f.kind is model.Kind.ISSUE and f.open and f.ref.repo.casefold() == repo.casefold()
    }
    bot = setup.bot_login
    gates = {
        n: owned_rule(gate_rule(f, bot, setup.trusted_only, setup.home, setup.maintainers()), f, setup.home)
        for n, f in opens.items()
    }
    untrusted = {n for n, g in gates.items() if g is not None and g[0] == "UNTRUSTED"}
    loops = loops_of({n: cycle_facts(f) for n, f in opens.items()}, here, untrusted)
    builds = {n: f.builds for n, f in opens.items()}
    decided = reads.decided(repo, now) if any(builds.values()) else ()
    windows = window_notes(decided_holds(decided, builds, bot, now, setup.maintainers()))
    projects = {n: project_facts(f, {}, bot, source) for n, f in opens.items()}
    opportunities = {n: opportunity_rule(f, bot) for n, f in opens.items()}
    named = {r for f in opens.values() for r in named_refs(f, bot)}
    named |= {r for r in opportunities.values() if r is not None}
    # the forge's relations are issues, as the run reads their nodes, whether held or not
    issues = {ref_of(r) for f in opens.values() for r in (*f.blocked_by, *f.children)}
    states: dict[Ref, str] = {}
    closes: dict[Ref, str] = {}
    planned: set[Ref] = set()
    for key in named:
        facts = known.get(model.ItemRef(f"{key[0]}/{key[1]}", key[2]))
        if facts is None:
            states[key] = UNREAD_STATE[0]  # as a read GitHub gave no state for
            continue
        states[key] = hold_state(facts)[0]
        if facts.closed_at is not None:
            closes[key] = facts.closed_at
        if facts.kind is model.Kind.ISSUE:
            issues.add(key)
            if model.LabelName(PLANNED_LABEL) in facts.labels:
                planned.add(key)
    postponed = any(setup.postponed in f.labels for f in opens.values())
    context = ReadContext(
        here,
        gates,
        loops,
        states,
        closes,
        frozenset(issues),
        frozenset(planned),
        windows,
        held_rule(projects),
        started_rule(projects, here, states),
        opportunities,
        reads.stable(repo) if postponed else None,
        reads.revisits(repo) if postponed else None,
        reads.direction(repo),
        source,
    )
    return context, opens


READY_LABEL = "shipmill-ready"  # watch_state.py's: a pull request a person may merge (S-061-11)
ROLE_MAINTAINER = f"{ROLE_PREFIX}{MAINTAINER}"  # D-153's label
LANDS = ("observe", "propose", "act")  # the [autonomy] land levels
HOLD_CLOSED = frozenset({*CLOSED_STATES, "CLOSED_UNMERGED"})  # a hold on one of these holds nothing


def still_open(refs: Iterable[model.ItemRef], known: Mapping[model.ItemRef, model.ItemFacts]) -> list[model.ItemRef]:
    """#2939: the items among refs still open, by their own facts, sorted; one whose facts the
    reader doesn't hold holds, as a state watch_state.py couldn't read does"""
    return sorted(r for r in set(refs) if r not in known or hold_state(known[r])[0] not in HOLD_CLOSED)


def pull_row(
    facts: model.ItemFacts,
    known: Mapping[model.ItemRef, model.ItemFacts],
    setup: Setup,
    land: str | None = None,
) -> model.PullRow:
    """#2939, S-141-4: an open pull request's waiting row from its facts, as watch_state.py's
    intake rows place it and `status --item` reads the row that names it (walk's pull_row):
    UNTRUSTED (with --trusted-only, a fork's), NEEDS_DECISION (labelled, its question
    unanswered), none when vetoed (VETOED is no waiting row), an agent's draft AGENT_DRAFT_HELD
    while a trusted hold or a Depends on line names an item still open (else AGENT_DRAFT, no
    waiting row), none for a person's draft, PRS_PARKED WAITS_ON while its Depends on lines name
    an item still open, PRS_PARKED WITH_PERSON when a person's item with an assignee, PRS_PARKED
    TO_MERGE under land propose when labelled shipmill-ready, else none. The land window's
    queue (LAND_QUEUED) is the gate's and waits on nobody, as no row does. ``known`` gives the
    states of the items it waits on; one read without its head reads as no draft and no fork"""
    if facts.kind is not model.Kind.PULL or not facts.open:
        raise ValueError(f"{facts.ref}: a waiting row is an open pull request's")
    if land is not None and land not in LANDS:
        raise ValueError(f"land must be None or one of {list(LANDS)}, got {land!r}")
    bot = setup.bot_login
    labels = facts.labels
    author = facts.author or model.Author(GHOST, model.Association.NONE)
    here = facts.ref.repo.casefold()
    lines = still_open((r for r in facts.waits_on if r != facts.ref), known)
    draft = facts.pull is not None and facts.pull.draft

    def parked(row: str, held: Sequence[model.ItemRef] = ()) -> model.PullRow:
        return model.PullRow(row, elsewhere=any(r.repo.casefold() != here for r in held))

    if setup.trusted_only and facts.pull is not None and facts.pull.fork:
        return model.PullRow("UNTRUSTED")
    if DECISION_LABEL in labels and remarks_wait(facts.comments, bot):
        return model.PullRow("NEEDS_DECISION")
    if DECIDED_LABEL in labels and remarks_vetoed(facts.comments, bot) is not None:
        return model.PullRow(None)
    if bot is not None and draft and same_login(author.login, bot):  # D-67: the App's own draft
        named = (
            r
            for c in facts.comments
            if trusted(c.author.login, c.author.association.value, bot)
            for r in c.holds
            if r != facts.ref
        )
        held = lines or still_open(named, known)
        return model.PullRow("AGENT_DRAFT_HELD") if held else model.PullRow(None, draft=True)
    if draft:
        return model.PullRow(None, draft=True)  # a person's draft is theirs until marked ready (D-67)
    if lines:
        return parked("PRS_PARKED WAITS_ON", lines)
    if label_roles(labels) and facts.assignees:
        mine = {name.casefold() for name in maintainer_fillers(setup.roles)}
        assigned = {a.casefold() for a in facts.assignees}
        return model.PullRow("PRS_PARKED WITH_PERSON", maintainers=ROLE_MAINTAINER in labels and bool(assigned & mine))
    if land == "propose" and READY_LABEL in labels:
        return model.PullRow("PRS_PARKED TO_MERGE")
    return model.PullRow(None)


def maintainer_fillers(roles: Roles | None) -> tuple[str, ...]:
    """The --role maintainer= fillers, its users then its teams; none without --role flags"""
    return () if roles is None else (*roles[MAINTAINER][0], *roles[MAINTAINER][1])


class TriageRules:
    """#2924, S-158-6, S-158-21: model.Rules of this version: an open issue's reading by the
    triage read's state rule (read_state) over the facts a reader holds, each issue's context
    from those facts (facts_context, once per derivation), its holder as the triage read's
    --json line gives it (held_by) and its state's watch row and tier (spec 127); a pull
    request's waiting row from its facts (pull_row, #2939), under the [autonomy] land level
    ``land``; and the gate's retry_hours. S-160-25: an open goal plan that waits on the
    maintainer's answer reads its plan row instead (plan_rule.open_plan, intake's rule)"""

    def __init__(self, setup: Setup, reads: RepoReads, retry: dt.timedelta, land: str | None = None) -> None:
        if land is not None and land not in LANDS:
            raise ValueError(f"land must be None or one of {list(LANDS)}, got {land!r}")
        self.setup = setup
        self.reads = reads
        self._retry = retry
        self.land = land
        self._last: (
            tuple[
                Mapping[model.ItemRef, model.ItemFacts], dt.datetime, str, ReadContext, Callable[[int], tuple[str, str]]
            ]
            | None
        ) = None

    @property
    def retry(self) -> dt.timedelta:
        return self._retry

    def reader(
        self, known: Mapping[model.ItemRef, model.ItemFacts], repo: str, now: dt.datetime
    ) -> tuple[ReadContext, Callable[[int], tuple[str, str]]]:
        """The context of ``repo``'s open issues among ``known`` and the read of each, by number,
        kept while derive asks with the same facts and clock"""
        last = self._last
        if last is not None and last[0] is known and last[1] == now and last[2] == repo.casefold():
            return last[3], last[4]
        context, opens = facts_context(known, repo, self.setup, self.reads, now)
        source = context.items

        def plain(n: int) -> tuple[str, str]:
            return read_state(self.setup, context, n, opens[n], None, source, now)

        breakers = breaking(context.loops, {n: f.labels for n, f in opens.items()}, plain)
        read_of: dict[int, tuple[str, str]] = {}

        def read(n: int) -> tuple[str, str]:
            if n not in read_of:
                cycle = cycle_of(n, context.loops, breakers)
                read_of[n] = read_state(self.setup, context, n, opens[n], None, source, now, cycle)
            return read_of[n]

        self._last = (known, now, repo.casefold(), context, read)
        return context, read

    def issue(
        self, facts: model.ItemFacts, known: Mapping[model.ItemRef, model.ItemFacts], now: dt.datetime
    ) -> model.Triaged:
        if facts.kind is not model.Kind.ISSUE or not facts.open:
            raise ValueError(f"{facts.ref}: the triage state rule reads an open issue")
        if known.get(facts.ref) is not facts:
            known = {**known, facts.ref: facts}
        plan = plan_rule.open_plan(
            facts,
            known,
            bot_login=self.setup.bot_login,
            maintainers=self.setup.maintainers(),
            trusted_only=self.setup.trusted_only,
            now=now,
        )
        if plan is not None:
            # S-160-25, S-149-8: PLAN_OPEN or PLAN_OVERDUE, on the watch's PLAN_OPEN row, which no
            # tier hands and only the maintainer answers, as the walk reads a plan intake reads so
            return model.Triaged(
                plan.state, plan.note, model.Holder.MAINTAINER, model.PLAN_ROW, None, plan.day.isoformat()
            )
        _, read = self.reader(known, facts.ref.repo, now)
        state, note = read(facts.number)
        row: dict[str, Any] = {"number": facts.number, "state": state}
        bot = self.setup.bot_login
        roles = self.setup.roles
        human = bool(label_roles(facts.labels))
        if state == "WITH_PERSON":
            waits = None if human else waiting_rule(remark_checks(facts.comments, bot), None)
            row["assignees"] = list(facts.assignees) if waits is None else [waits[0]]
        if roles is not None and state in ("HANDOFF_DUE", "WITH_PERSON") and human:
            row["assignees"] = list(facts.assignees)
            row["teams"] = list(resolve_roles(label_roles(facts.labels), roles)[1])
        found = STATE_ROWS[state]
        return model.Triaged(state, note, model.Holder(held_by(row, roles)), found.row, found.tier)

    def pull(
        self, facts: model.ItemFacts, known: Mapping[model.ItemRef, model.ItemFacts], now: dt.datetime
    ) -> model.PullRow:
        return pull_row(facts, known, self.setup, self.land)


def rules_of(
    flags: Sequence[str],
    top: Path,
    retry: dt.timedelta,
    run: Runner = gh_graphql,
    execute: Execute = capture,
    land: str | None = None,
) -> TriageRules:
    """#2924: this version's model.Rules for a reader of facts such as `items show`, set as the
    triage read is with the same flags (--marker, --postponed-label, --bot-login, --trusted-only,
    --home, --role, --parked-days, --stable-tag-regex; any other is refused), the gate's
    retry_hours, and LiveReads in the checkout ``top``: the tags, decided pull requests and
    direction it reads only when an issue needs them, through ``run`` and ``execute`` (a reader
    of the item cache passes item_cache.StoredReads', so a warm one reads no GitHub, #2939, D-196).
    ``land`` is the effective [autonomy] land level a pull request's waiting row reads (pull_row)"""
    parser = argparse.ArgumentParser(prog="triage rules", add_help=False, exit_on_error=False)
    parser.add_argument("--marker", default="Triage:")
    parser.add_argument("--postponed-label", default="postponed")
    parser.add_argument("--bot-login")
    parser.add_argument("--trusted-only", action="store_true")
    parser.add_argument("--home")
    parser.add_argument("--role", action="append")
    parser.add_argument("--parked-days", type=parked_days, default=0)
    parser.add_argument("--stable-tag-regex", default=STABLE.pattern)
    try:
        args, rest = parser.parse_known_args(list(flags))
        roles = None if args.role is None else parse_roles(args.role)
        pattern = re.compile(args.stable_tag_regex)
    except (argparse.ArgumentError, argparse.ArgumentTypeError, ValueError, re.error) as error:
        raise ReleaseError(f"the triage rules' flags: {error}") from error
    if rest:
        raise ReleaseError(f"the triage rules take no {' '.join(rest)}")
    if args.home is not None and not home_repo(args.home):
        raise ReleaseError(f"the triage rules' --home must be owner/name, got {args.home!r}")
    if args.bot_login is not None and not args.bot_login.strip():
        raise ReleaseError("the triage rules' --bot-login must not be empty")
    setup = Setup(
        args.marker, args.postponed_label, args.bot_login, args.trusted_only, args.home, roles, args.parked_days
    )
    return TriageRules(setup, LiveReads(top, args.bot_login, pattern, run, execute), retry, land)


def main(argv: Sequence[str] | None = None) -> int:
    """triage_state.py's command line: argv the words after the program, None for sys.argv's"""
    parser = argparse.ArgumentParser(
        prog="triage_state.py",  # the usage and errors name the script, as when it ran as one
        description=__doc__.splitlines()[0],
        epilog=(
            "States: MARKER_MALFORMED UNREAD NEW NEEDS_PR IN_PROGRESS AGENT_DRAFT AGENT_DRAFT_HELD DONE_NOT_CLOSED "
            "BLOCKED UNFILLED "
            "MALFORMED_DEPENDS HOLD_UNLINKED CYCLE SPEC_REFUSED "
            "UNBLOCKED POSTPONED REVISIT TRIAGED PARKED_DUE OPPORTUNITY_CLOSED NEEDS_DECISION DECIDED RELAY_REFUSED "
            "VETOED UNTRUSTED "
            "UPSTREAM UPSTREAM_UNOWNED OFF_MILESTONE; "
            "for an issue labelled human or role:<name> "
            "(a person's item) STALE_HANDOFF (its parent closed, or a linked PR merged after its hand-off) "
            "NO_ASSIGNEE ASSIGN_DUE HANDOFF_DUE WITH_PERSON VERIFY_DUE; "
            "for a closed issue "
            "SUSPECT_CLOSE VERIFY_CLOSED VETOED DECLINE_RECHECK; for a parent with a ## Check VERIFY_DUE CHECK_FAILED "
            "WITH_PERSON BLOCKED (check waits until a time it names), closed VERIFY_CLOSED. The module docstring "
            "defines each."
        ),
    )
    parser.add_argument("repo", nargs="?", help="owner/name; none with --states")
    parser.add_argument("--marker", default="Triage:", help="prefix of a triage comment")
    parser.add_argument("--postponed-label", default="postponed")
    parser.add_argument(
        "--stable-tag-regex",
        default=STABLE.pattern,
        help="tags that count as stable releases, e.g. '^\\d{4}\\.\\d{2}' for CalVer",
    )
    parser.add_argument(
        "--hold-label", default="release-blocker", help="closed issues with this label were closed by hand on purpose"
    )
    parser.add_argument(
        "--incident-label",
        default=INCIDENT_LABEL,
        help="the repo's [operate] incident_label: an incident closed by hand is not SUSPECT_CLOSE",
    )
    parser.add_argument("--closed", type=int, default=20, help="recently closed issues to check")
    parser.add_argument("--json", action="store_true", help="JSON lines instead of a table")
    parser.add_argument("--wip", type=int, help="at most N issues in progress at once: report the room left")
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="write no facts to the item cache (spec 158); the gate's tick passes it, as it writes no row",
    )
    parser.add_argument(
        "--label",
        action="append",
        default=[],
        help="read only the open issues carrying this label, or any of several (repeatable, spec 046)",
    )
    parser.add_argument("--bot-login", help="the login shipmill's sessions write as, such as <slug>[bot]")
    parser.add_argument(
        "--trusted-only", action="store_true", help="report issues by untrusted authors as UNTRUSTED (D-16)"
    )
    parser.add_argument(
        "--home",
        metavar="OWNER/NAME",
        help=(
            "the config's [product] home, which routes upstream reports (spec 038) and clears its own holds"
            " (D-60); in a component, holds on the product's other repos are read with `shipmill gh --product`"
        ),
    )
    parser.add_argument(
        "--role",
        action="append",
        metavar="NAME=FILLER[,FILLER...]",
        help="a role's resolved fillers (logins or @org/team), one flag per role, maintainer included (spec 036)",
    )
    parser.add_argument(
        "--parked-days",
        type=parked_days,
        default=0,
        metavar="N",
        help=(
            "read a TRIAGED issue whose updatedAt is N days or more ago as PARKED_DUE, save one labelled"
            " goal-plan, goal-proposal, or opportunity or handed to product intake (its newest trusted triage verdict"
            " opportunity): the config's [agents] parked_days (spec 092); 0, the default, never"
        ),
    )
    parser.add_argument(
        "--patch",
        type=Path,
        metavar="FILE",
        help=(
            "the gate's snapshot.json (spec 103): read again only the open issues that changed since the"
            " readings it keeps, keep the rest, and write them back; with --json, never with --label or --wip"
        ),
    )
    parser.add_argument(
        "--open-by-number",
        action="store_true",
        help=(
            "list the open issues' numbers beside the first query and read those past its page by number,"
            " beside each other, rather than page after page (#1995): the same output, sooner, for the list's"
            " reads of 100 numbers each, its oldest page read beside its newest"
        ),
    )
    parser.add_argument(
        "--states",
        action="store_true",
        help=(
            "print the state table (spec 127): each state's tier, place, watch row, holder, step, whether its"
            " holder is refined, the fact that produces it and who writes it; with --json one object per state."
            " Takes no repo and reads nothing of GitHub"
        ),
    )
    args = parser.parse_args(argv)
    if args.states:
        if args.repo is not None:
            parser.error("--states takes no repo")
        print_states(args.json)
        return 0
    if args.repo is None:
        parser.error("the repo owner/name is required, except with --states")
    if args.patch is not None and (not args.json or args.label):
        parser.error("--patch goes with --json, and without --label")
    roles: Roles | None = None
    if args.role is not None:
        try:
            roles = parse_roles(args.role)
        except ValueError as exc:
            parser.error(str(exc))
    if args.home is not None and not home_repo(args.home):
        parser.error(f"--home must be owner/name of letters, digits, '.', '-', or '_', got {args.home!r}")
    if not 0 <= args.closed <= 100:
        parser.error("--closed must be 0..100")
    if args.wip is not None and args.wip < 1:
        parser.error("--wip must be at least 1")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login must not be empty")
    if any(not label.strip() for label in args.label):
        parser.error("--label must not be empty")
    try:
        stable_pattern = re.compile(args.stable_tag_regex)
    except re.error as exc:
        parser.error(f"--stable-tag-regex: {exc}")

    # #1469: the follow-up calls each answer makes start on threads as soon as it is in hand;
    # the run still reads every answer in its own order
    ahead = Ahead()
    owner, _, name = args.repo.partition("/")
    if not owner or not name or "/" in name:
        fail(f"repo must be owner/name, got {args.repo!r}")
    # Spec 111: a checkout with the direction reads a postpone's direction paths by time, the
    # ids a verdict names against the direction itself, and the closed requests declined on one
    steered = Path("docs/product.md").is_file()
    direction = DirectionHistory(owner, name, ahead.graphql) if steered else None
    # Spec 103, Part 3: with --patch, the open issues that changed since the readings it keeps
    # are read by number, with the ones their readings read whole beside them; --parked-days
    # is counted back from now too (spec 092)
    now = dt.datetime.now(UTC)
    patch = None if args.patch is None else begin_patch(args.patch, args, ahead.graphql, stable_pattern, direction, now)
    numbers = None if patch is None else patch.numbers()
    more = None
    if patch is not None and patch.stored is not None and numbers is not None:
        more = context_of(patch.stored, set(numbers), patch.closed, (owner, name), args.bot_login)
    data = fetch(
        args.repo,
        max(args.closed, 1),
        stable_pattern,
        labels=args.label,
        run=ahead.graphql,
        ahead=ahead,
        numbers=numbers,
        more=more,
        by_number=args.open_by_number,
    )
    ids = DirectionIds(product_show()) if steered else None
    # a --label run reads only the open issues carrying one, so no closed request's search
    declines = steered and not args.label
    if declines:  # declined_rows' one search, started early (#1469)
        ahead.start_graphql(DECLINED_QUERY, {"q": DECLINED_SEARCH.format(repo=args.repo)})
    # #2287: its older tags' pages too through ahead, which may have started them
    revisits = Revisits(
        owner, name, data["tags"], stable_pattern, run=ahead.graphql, execute=ahead, direction=direction
    )
    # the issues whose readings print: every open one, or those a patched read reads again
    printed = [i for i in data["open"]["nodes"] if numbers is None or i["number"] in set(numbers)]
    if not args.no_cache:  # Spec 158: the facts of each issue this run read in full, for the item cache
        record_facts(printed, (owner, name), args.marker, now, args.bot_login)
    revisits.start(ahead, printed, args.marker, args.postponed_label, args.bot_login)
    issues: list[dict[str, Any]] = data["open"]["nodes"]
    facts_of = {issue["number"]: readable_facts(issue, (owner, name), args.marker, args.bot_login) for issue in issues}
    # #2923, S-158-6: the read's cross-issue context reads each item's facts through this source
    items = ReadItems(issues, facts_of, (owner, name), now)
    builds = builds_facts(issues, (owner, name), items)  # spec 067: each build issue's spec file
    if any(builds.values()):
        # veto_windows' first call (fetch_decided_prs), made only when an open issue is a build issue
        ahead.start_graphql(DECIDED_PRS_PAGE, {"owner": owner, "name": name, "size": SIZES[DECIDED_PRS_PAGE]})
    rows: list[dict[str, Any]] = []
    refs = {r for issue in data["open"]["nodes"] for r in upstream_refs(issue, (owner, name))}
    # S-160-23: what a body's reading says it depends on, from its facts; an issue whose facts are
    # refused is gated by its text, and its reading is never bound (readable_facts)
    refs |= {ref_of(r) for facts in facts_of.values() if facts is not None for r in facts.depends.refs}
    # Spec 079: the reverts the --bot-login reopened an issue over, whose state decides its reading
    refs |= {(owner, name, r) for issue in data["open"]["nodes"] for r in reverts(issue, args.bot_login).values()}
    # The forge's relations came with their states: ask only for the others
    holds = {r: h for issue in data["open"]["nodes"] for r, h in native_holds(issue).items()}
    native = {r: s for r, (_, s, _) in holds.items()}

    def opportunity_of(issue: dict[str, Any], facts: model.ItemFacts | None) -> Ref | None:
        """#2054, #2924: the opportunity a grouped request names, from its facts, or its text when
        they are refused"""
        if facts is None:
            return grouped_opportunity(issue, args.marker, args.bot_login, (owner, name))
        return opportunity_rule(facts, args.bot_login)

    # #2054: the opportunity each grouped request names; one read open here is open, and the
    # others' states and labels come in the holds' one query
    opportunities = {
        issue["number"]: opportunity_of(issue, facts_of[issue["number"]]) for issue in data["open"]["nodes"]
    }
    open_numbers = {issue["number"] for issue in data["open"]["nodes"]}
    outcomes = frozenset(r for r in opportunities.values() if r is not None and r[2] not in open_numbers)
    # #2923, S-158-6: each hold's state and close time from its facts, read through an ItemSource
    upstream, closes, read_issues, planned = upstream_facts(
        (refs - set(native)) | outcomes, outcomes, StateReads(outcomes)
    )
    # A component reads again, with the read token, the holds on other repos' items plain gh
    # couldn't (spec 065); without --home, or in the home, no `shipmill gh` runs
    unread = product_reads(upstream, (owner, name), args.home)
    if unread:
        gh, execute = product_gh(Path.cwd().resolve())
        product_read, read_closes = product_states(unread, args.home, gh, execute)
        upstream.update(product_read)
        closes.update(read_closes)
    states = {**upstream, **native}
    # with each one's close time too: a person's hand-off is dated against it
    closes = {**closes, **{r: c for r, (_, _, c) in holds.items() if c is not None}}
    stable = latest_stable(data["tags"]["nodes"], stable_pattern)
    people: set[int] = set()
    busy: set[int] = set()  # OFF_MILESTONE over an open PR: still in progress under --wip
    maintainers = maintainers_of(roles)  # whom a relayed veto may name (D-103)

    def gate_of(issue: dict[str, Any]) -> tuple[str, str] | None:
        """#2915, S-158-6: the gate reads each issue's facts, never its node's text; an issue whose
        facts the model refuses reads by its text instead, and the read goes on"""
        facts = facts_of[issue["number"]]
        if facts is None:
            sys.stderr.write(f"#{issue['number']}: its facts are refused, its gate reads its text\n")
            verdict = gated(issue, args.bot_login, args.trusted_only, args.home, maintainers)
            return owned_upstream(verdict, issue, (owner, name), args.home, args.bot_login)
        return owned_rule(gate_rule(facts, args.bot_login, args.trusted_only, args.home, maintainers), facts, args.home)

    def pulls_of(issue: dict[str, Any]) -> Pulls:
        """#2920, S-158-6: what the state rule reads of an issue's pull requests, from its facts; an
        issue whose facts the model refuses reads them from its text, as its gate does"""
        facts = facts_of[issue["number"]]
        return pulls_read(issue, (owner, name), args.bot_login) if facts is None else pulls_rule(facts, args.bot_login)

    gates = {issue["number"]: gate_of(issue) for issue in issues}
    untrusted = {n for n, verdict in gates.items() if verdict is not None and verdict[0] == "UNTRUSTED"}
    loops = cycles_facts(issues, (owner, name), args.marker, untrusted, items, args.bot_login)
    # Spec 067: the build issues of a spec approved at notify wait out its veto window
    vetoes = spec_holds(args.repo, builds, args.bot_login, run=ahead.graphql, maintainers=maintainers)
    windows = window_notes(vetoes)
    grouped = grouped_in_facts(issues, (owner, name), items)  # #1643: the requests open opportunities name
    projects = projects_of(issues, (owner, name), args.bot_login, items)
    held = held_rule(projects)  # spec 106: a held project's issues wait
    started = started_rule(projects, (owner, name), states)  # #1802: a started project's head and check
    # #2924: the state rule's setup and this read's context, which model.derive's TriageRules
    # gives from facts alone (facts_context)
    setup = Setup(
        args.marker, args.postponed_label, args.bot_login, args.trusted_only, args.home, roles, args.parked_days
    )
    context = ReadContext(
        (owner, name),
        gates,
        loops,
        states,
        closes,
        read_issues | frozenset(native),
        planned,
        windows,
        held,
        started,
        opportunities,
        stable,
        revisits,
        ids,
        items,
    )

    def person_of(issue: dict[str, Any]) -> Person | None:
        """#2922, S-158-6: a person's item and its milestone from its facts, its parent's state, close
        and milestone from the parent's own facts (#2923); None for an issue whose facts are
        refused, read by text"""
        facts = facts_of.get(issue["number"])
        return None if facts is None else person_facts(facts, args.bot_login, parent_facts(facts, items, issue))

    def decisions_of(issue: dict[str, Any]) -> Decisions | None:
        """#2922, S-158-6: an issue's decisions from its facts; None for one whose facts are refused"""
        facts = facts_of.get(issue["number"])
        return None if facts is None else decisions_facts(facts, args.bot_login)

    def holds_of(issue: dict[str, Any]) -> Holds | None:
        """#2921, S-158-6: an issue's holds from its facts, each relation's state and close time
        from that item's own facts, read through an ItemSource over the read's relation nodes;
        None for an issue whose facts are refused, whose holds read its text"""
        facts = facts_of.get(issue["number"])
        if facts is None:
            return None
        return holds_facts(facts, args.bot_login, relation_reads(facts, RelationNodes(issue, now), HOLD_AGE))

    def checks_of(issue: dict[str, Any]) -> Checks | None:
        """#2921, S-158-6: an issue's ## Check, check markers and verdicts from its facts; None for
        an issue whose facts are refused, which reads its text"""
        facts = facts_of.get(issue["number"])
        return None if facts is None else checks_facts(facts, args.bot_login)

    def read(issue: dict[str, Any], cycle: Cycle | None = None) -> tuple[str, str]:
        """#2924: the state rule model.derive reads too, over this read's context"""
        number = int(issue["number"])
        return read_state(setup, context, number, facts_of[number], issue, RelationNodes(issue, now), now, cycle)

    def settled(issue: dict[str, Any], found: tuple[str, str]) -> tuple[str, str]:
        # #2054: a request whose opportunity closed is triage's to close
        number = int(issue["number"])
        return settle(setup, context, number, facts_of[number], issue, found, now)

    def start_of(issue: dict[str, Any], state: str, cycle: Cycle | None) -> dict[str, Any] | None:
        """S-130-11: a candidate's start record, from its read without its holds, read as read
        reads it but with no veto window and no Revisit on: line, which only a postponed issue,
        never a candidate, reads"""
        if state not in (*CANDIDATES, "BLOCKED") or gates[issue["number"]] is not None:
            return None
        holds: list[dict[str, Any]] = []
        unheld = classify_open(
            issue,
            args.marker,
            args.postponed_label,
            states,
            stable,
            (owner, name),
            args.bot_login,
            closes,
            roles=roles,
            cycle=cycle,
            home=args.home,
            issues=read_issues | frozenset(native),
            project=held.get(issue["number"]),
            started=started.get(issue["number"]),
            now=now,
            holds=holds,
            held_by=holds_of(issue),
            pulls=pulls_of(issue),
            person=person_of(issue),
            decisions=decisions_of(issue),
            checks_by=checks_of(issue),
        )
        holds += [
            start_hold("veto", (owner, name, pull), "MERGED", until, who)
            for pull, until, who, _ in vetoes.get(issue["number"], [])
        ]
        return start_record(state, settled(issue, unheld)[0], holds)

    # An issue on a loop that waits on a question, or reads MALFORMED_DEPENDS (read before
    # CYCLE, so it reads so whatever its loop), breaks the loop: the others wait on it (spec 041)
    breakers = {
        issue["number"]
        for issue in issues
        if issue["number"] in loops and (DECISION_LABEL in issue_labels(issue) or read(issue)[0] == "MALFORMED_DEPENDS")
    }
    by_number = {int(i["number"]): i for i in issues}
    kept: dict[int, dict[str, Any]] = {}  # with --patch, each printed reading as triage keeps it
    bases: dict[int, int] = {}  # S-130-11: each IN_PROGRESS issue's stack_base, by number
    flight: set[int] = set()  # S-130-9: each agents' issue --wip counts in progress, by number
    for issue in printed:
        if person_item(issue):
            people.add(issue["number"])
        loop = loops.get(issue["number"])
        breaker = None if loop is None else next((r for r in loop if r[2] in breakers - {issue["number"]}), None)
        cycle = None if loop is None else (loop, breaker)
        state, note = read(issue, cycle)
        if state == "OFF_MILESTONE":
            usual = classify_open(
                issue,
                args.marker,
                args.postponed_label,
                states,
                stable,
                (owner, name),
                args.bot_login,
                closes,
                False,
                revisits=revisits,
                now=now,
                held_by=holds_of(issue),
                pulls=pulls_of(issue),
                person=person_of(issue),
                decisions=decisions_of(issue),
                checks_by=checks_of(issue),
            )
            if usual[0] in IN_FLIGHT:
                busy.add(issue["number"])
        if not person_item(issue) and (state in IN_FLIGHT or issue["number"] in busy):
            flight.add(int(issue["number"]))  # S-130-9: as wip_room counts it
        row: dict[str, Any] = {"number": issue["number"], "state": state, "title": issue["title"], "note": note}
        start = start_of(issue, state, cycle)
        if start is not None:  # S-130-11: data for the gate's start predicate, beside the state as read
            row["start"] = start
        base = stack_base(pulls_of(issue)) if state == "IN_PROGRESS" else None
        if base is not None:  # S-130-11: the stack base a candidate's blocker names, kept beside the row
            bases[int(issue["number"])] = base
        if state == "TRIAGED":  # spec 088: what it was triaged as, for shipmill status
            verdict = triage_verdict(issue, args.marker)
            if verdict is not None:
                row["verdict"] = verdict
            if verdict in ("opportunity", "plan") and proposal(issue):  # #1643: the maintainer's to accept
                row["proposal"] = True
                # #2266: held on the condition the maintainer named, last in its note; not `kept`,
                # which holds the --patch readings below
                held_on = kept_open_until(issue, args.marker, args.bot_login) if verdict == "opportunity" else None
                if held_on is not None:
                    row["note"] = f"{note}; {KEPT_NOTE}{held_on}" if note else f"{KEPT_NOTE}{held_on}"
            elif verdict is None and pool_record(issue, args.bot_login):  # S-145-16: proposals, not work
                row["proposal"] = True
            elif verdict == "opportunity" and issue["number"] in grouped:  # #1643: intake grouped it
                row["grouped"] = grouped[issue["number"]]
            returns = parked_returns(issue, (state, note), args.marker, args.parked_days, args.bot_login)
            if returns is not None:  # S-092-15: the day it goes back to triage, for shipmill status --item
                row["parked"] = returns.astimezone(UTC).date().isoformat()
        if direction_issue(issue, args.bot_login):  # spec 034: github-ship-watch's, never in its issue rows
            row["direction"] = True
        own_facts = facts_of.get(issue["number"])
        notes = (
            decision_notes(issue, args.bot_login)
            if own_facts is None
            else remark_notes(own_facts.comments, args.bot_login)
        )
        decided = notes[-1] if notes else None  # #2922: decided_note over its facts
        if decided is not None:  # S-144-4: the maintainer's choice with no question, not proposed again
            row["decided"] = decided
        parent = open_parent(issue)
        if parent is not None:  # spec 094: shipmill queue's parent, with no read of its own
            row["parent"] = parent
        linked = spec_files(issue["body"] or "")
        if linked:  # spec 053: the specs it follows, for github-ship-watch's SPEC_UNSPLIT
            row["specs"] = linked
        if state == "WITH_PERSON":  # whom it waits on, for github-ship-watch's ISSUES_OPEN row
            # a parent's check waits on the person its check-waiting comment names (#740)
            waits = None if person_item(issue) else check_waiting(issue["comments"]["nodes"], args.bot_login, None)
            row["assignees"] = assignees(issue) if waits is None else [waits[0]]
        if roles is not None and state == "ASSIGN_DUE":
            row["assign"] = list(resolve(issue, roles)[0])
        if roles is not None and state in ("HANDOFF_DUE", "WITH_PERSON") and person_item(issue):
            # Spec 036: whom the hand-off mentions, its assignees (maybe none) and its roles' teams
            row["assignees"] = assignees(issue)
            row["teams"] = list(resolve(issue, roles)[1])
        rows.append(row)
        if patch is not None:  # spec 103: what its reading depends on, and when the clock alone changes it
            number = int(issue["number"])
            window = windows.get(number)
            # #2054: the opportunity its triage verdict says it was grouped into, Evidence or not
            into = opportunities[number]
            links = issue_links(
                issue,
                (owner, name),
                args.bot_login,
                by_number,
                loop or [],
                [*grouped.get(number, []), *([] if into is None else [into[2]])],
                window,
                started.get(number),
                held.get(number),
            )
            parked = parked_at(issue, state, args.marker, args.parked_days, args.bot_login)
            # spec 133: a check waiting until a time is read again then, with nothing changed on GitHub
            due = kept_due([window_due(window), parked, check_after_due(state, note)])
            kept[number] = {**row, "links": links, "due": due, "updated": issue.get("updatedAt")}
            if base is not None:
                kept[number]["base"] = base
            if number in flight:
                kept[number]["flight"] = True
    if patch is not None:  # every open issue's reading, the kept ones' beside those read now
        rows = patch.rows(kept, sys.stderr.write)
        bases = patch.bases
        flight = patch.flight
    rows = [stacked(r, bases, (owner, name)) for r in rows]
    rows += closed_rows(
        data, args.closed, args.hold_label, args.incident_label, args.bot_login, maintainers, (owner, name), args.marker
    )
    if ids is not None and declines:
        # Spec 111: a closed issue VETOED reads nothing else, so it gets no second line
        vetoed_closed = {r["number"] for r in rows if r.get("closed")}
        declined = declined_rows(args.repo, args.marker, args.bot_login, ids, args.trusted_only, ahead.graphql)
        rows += [r for r in declined if r["number"] not in vetoed_closed]

    rows.sort(key=lambda r: (ORDER.index(r["state"]), -r["number"]))
    for r in rows:
        if args.json:  # spec 127: with its state's tier, place, holder and step; #2485: S-094-4's holder
            flying = {"in_flight": True} if args.wip is not None and r["number"] in flight else {}  # S-130-9
            print(json.dumps({**r, **row_fields(r["state"]), "holder": held_by(r, roles), **flying}, sort_keys=True))
        else:
            note = "; ".join(
                part for part in (r["note"], decided_text(r["decided"]) if r.get("decided") else "") if part
            )
            print(f"#{r['number']:<5} {r['state']:<16} {r['title'][:70]}" + (f"  [{note}]" if note else ""))
    if args.wip is not None:
        # spec 070: the expedite outcomes' issues go first among the ready ones
        expedite = expedite_issues(issues, expedite_outcomes(args.repo, issues, args.bot_login), args.repo)
        # S-130-9: flight is every reading's, a patched read's kept ones too: an IN_FLIGHT one not in it is a person's
        unflown = {r["number"] for r in rows if r["state"] in IN_FLIGHT and r["number"] not in flight}
        room = wip_room(rows, args.wip, frozenset(people | unflown), frozenset(busy | flight), expedite)
        if args.json:
            print(json.dumps(room, sort_keys=True))
        else:
            ready = " ".join(f"#{n}" for n in room["ready"]) or "none"
            print(f"WIP {room['wip']}: {room['in_progress']} in progress, room for {room['room']}; ready: {ready}")
    return 1 if any(r["state"] in ACTION for r in rows) else 0
