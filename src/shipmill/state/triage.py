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
  LEGACY           a text of shipmill's own written before spec 160's markers (its agent
                   marker with no visible line above it, before model.LEGACY_CUTOFF, D-199)
                   and no verdict pair of shipmill's own after it (S-160-33): it holds no
                   marker, so triage reads the issue afresh and records its verdict, asking
                   again where a legacy question stood; ranks as UNREAD does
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
  BLOCKED          with --self-found-since DATE (spec 165), an issue the --bot-login
                   filed with the agent marker on or after DATE, its body's `filed`
                   pair origin=gate or none, outside accepted work (an `item builds=`
                   spec approved or built on the default branch, a `plan-item` under
                   a PLAN_ACCEPTED or PLAN_FILED plan, a sub-issue of a head labelled
                   project and focus, an open issue of another repo blocked by it, or
                   a label of shipmill's machinery or a person's step) and with no +1
                   on its body by a --role maintainer= login, noted "self-found, held
                   until the maintainer accepts it" where it would read NEW, NEEDS_PR,
                   UNBLOCKED, PARKED_DUE or REVISIT, added to the note of one BLOCKED
                   already; the +1 reactions are asked of those issues alone, in a
                   query of their own. Or,
                   labelled blocked, or held on an upstream issue that is still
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
  HOLD_UNLINKED    once triaged (or a person's item), a comment with the agent marker, or
                   by the --bot-login (its newest such comment, neither a status comment nor
                   a question; in a component, of the repo itself), names a hold on an issue
                   still open (GitHub gave it
                   as an issue: never a pull request, S-017-9) that no reading's depends= and
                   no native relation records (spec 041, #1645): it still
                   holds on it, and its note is "unlinked <owner/repo#M>" for each, then
                   the holds. Read before CYCLE: run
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
                   o/r#5 -> o/r#3", then the holds. Read right after HOLD_UNLINKED,
                   before SPEC_REFUSED, BLOCKED, UNBLOCKED, and HANDOFF_DUE: ask which link
                   is wrong. When another issue on its loop is labelled needs-decision, it
                   reads BLOCKED instead, its note "cycle <loop> waits on owner/repo#N"
                   naming that issue (the first on the loop), then the holds: that
                   question breaks the loop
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
HOLD_UNLINKED, CYCLE, SPEC_REFUSED, BLOCKED, REVISIT, or POSTPONED as any issue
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
  NEEDS_DECISION   labelled needs-decision (#2455), such as a question about a check the
  DECIDED          session couldn't run: read as an open issue's NEEDS_DECISION and DECIDED
                   read, before VETOED and every other state here, so it reads nothing
                   else, VERIFY_CLOSED included; one whose question a trusted person's
                   reply no reading covers yet follows reads UNREAD, as an open one does
                   (S-160-21); its line carries "closed": true (with
                   --json). An upstream report, and with --trusted-only one whose
                   author an open issue's UNTRUSTED would name, reads as if unlabelled

For each closed issue labelled decided and updated in the last 14 days (a veto comment
updates it), read in the first query and paged past 50:
  VETOED           it holds an unanswered trusted veto, as an open issue's VETOED reads it,
                   or a trusted person's comment after its decided marker that no reading
                   covers yet (spec 160 section 1, noted "closed, @<login>'s comment unread,
                   maybe a veto"): no UNREAD reads a closed issue, so a session reads it;
                   its line carries "closed": true (with --json). Such an issue reads
                   nothing else, SUSPECT_CLOSE and VERIFY_CLOSED included, and one without
                   such a veto reports nothing here. A closed issue that reads
                   NEEDS_DECISION or DECIDED above reads that, not VETOED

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

Exit 0 when nothing needs action, 1 when any issue is NEW, NEEDS_PR, UNBLOCKED,
HOLD_UNLINKED, CYCLE, SPEC_REFUSED, REVISIT, DONE_NOT_CLOSED, DECIDED, RELAY_REFUSED, VETOED,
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
import contextlib
import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
from collections.abc import Callable, Container, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import Future
from dataclasses import asdict, dataclass, replace
from dataclasses import field as default_field
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn
from urllib.parse import quote

from shipmill import command_marks as command_marks  # #3114: read by the item rules; readers find it here
from shipmill import (
    config_marks,
    item_facts,
    item_marks,
    item_rules,
    model,
    question_family,
    readings,
    thread_marks,
    thread_output,
)
from shipmill import gh_call as gh_call_bridge
from shipmill import verdicts as verdict_marks
from shipmill.errors import ReleaseError
from shipmill.forge import permission

# #3113: the item codec moved to item_facts; each name re-exported for the triage read's callers
from shipmill.item_facts import AGENT_MARKER as AGENT_MARKER
from shipmill.item_facts import ANY_APP as ANY_APP
from shipmill.item_facts import AUTHOR as AUTHOR
from shipmill.item_facts import COMMENT as COMMENT
from shipmill.item_facts import COMMENTS_CAP as COMMENTS_CAP
from shipmill.item_facts import FIELD_NODES as FIELD_NODES
from shipmill.item_facts import GHOST as GHOST
from shipmill.item_facts import HUMAN_LABEL as HUMAN_LABEL
from shipmill.item_facts import MAINTAINER as MAINTAINER
from shipmill.item_facts import NATIVE as NATIVE
from shipmill.item_facts import NATIVE_FIELDS as NATIVE_FIELDS
from shipmill.item_facts import NATIVE_NODES as NATIVE_NODES
from shipmill.item_facts import OPEN_TIMELINE as OPEN_TIMELINE
from shipmill.item_facts import PARENT as PARENT
from shipmill.item_facts import PR_DRAFT as PR_DRAFT
from shipmill.item_facts import PULL_DEPENDS as PULL_DEPENDS
from shipmill.item_facts import PULL_FACTS as PULL_FACTS
from shipmill.item_facts import ROLE_PREFIX as ROLE_PREFIX
from shipmill.item_facts import SUB_NODES as SUB_NODES
from shipmill.item_facts import THREAD_PAGE as THREAD_PAGE
from shipmill.item_facts import THREAD_WINDOW as THREAD_WINDOW
from shipmill.item_facts import TRUSTED as TRUSTED
from shipmill.item_facts import UTC as UTC
from shipmill.item_facts import WINDOW_INFO as WINDOW_INFO
from shipmill.item_facts import Parent as Parent
from shipmill.item_facts import Person as Person
from shipmill.item_facts import Ref as Ref
from shipmill.item_facts import ThreadRead as ThreadRead
from shipmill.item_facts import _by_bot as _by_bot
from shipmill.item_facts import accepted_fields as accepted_fields
from shipmill.item_facts import accepted_logins as accepted_logins
from shipmill.item_facts import app_texts as app_texts
from shipmill.item_facts import author_of as author_of
from shipmill.item_facts import body_depends as body_depends
from shipmill.item_facts import body_facts as body_facts
from shipmill.item_facts import by_agent as by_agent
from shipmill.item_facts import by_trusted as by_trusted
from shipmill.item_facts import comment_id as comment_id
from shipmill.item_facts import complete_thread as complete_thread
from shipmill.item_facts import covers_part as covers_part
from shipmill.item_facts import dig as dig
from shipmill.item_facts import edited_at as edited_at
from shipmill.item_facts import fold as fold
from shipmill.item_facts import held_items as held_items
from shipmill.item_facts import holding_waits as holding_waits
from shipmill.item_facts import issue_facts as issue_facts
from shipmill.item_facts import issue_fields as issue_fields
from shipmill.item_facts import issue_labels as issue_labels
from shipmill.item_facts import issue_waits as issue_waits
from shipmill.item_facts import item_depends as item_depends
from shipmill.item_facts import label_roles as label_roles
from shipmill.item_facts import labels_assignee_note as labels_assignee_note
from shipmill.item_facts import linked_pulls as linked_pulls
from shipmill.item_facts import login as login
from shipmill.item_facts import loose_labels as loose_labels
from shipmill.item_facts import older_page as older_page
from shipmill.item_facts import opened as opened
from shipmill.item_facts import opening_kind as opening_kind
from shipmill.item_facts import opens_as as opens_as
from shipmill.item_facts import own_body as own_body
from shipmill.item_facts import own_text as own_text
from shipmill.item_facts import own_waits as own_waits
from shipmill.item_facts import person_facts as person_facts
from shipmill.item_facts import pull_depends as pull_depends
from shipmill.item_facts import pull_facts as pull_facts
from shipmill.item_facts import recorded_depends as recorded_depends
from shipmill.item_facts import ref_of as ref_of
from shipmill.item_facts import relation_refs as relation_refs
from shipmill.item_facts import remark as remark
from shipmill.item_facts import remarks as remarks
from shipmill.item_facts import said as said
from shipmill.item_facts import same_login as same_login
from shipmill.item_facts import spec_for as spec_for
from shipmill.item_facts import text_marks as text_marks
from shipmill.item_facts import thread_cursor as thread_cursor
from shipmill.item_facts import timeline_pulls as timeline_pulls
from shipmill.item_facts import trusted as trusted
from shipmill.item_facts import whole_thread as whole_thread

# #3114: the item rules moved to item_rules; each name this read uses, as its readers find it
from shipmill.item_rules import CANDIDATES as CANDIDATES
from shipmill.item_rules import CONTEXT_AGE as CONTEXT_AGE
from shipmill.item_rules import DECIDED_LABEL as DECIDED_LABEL
from shipmill.item_rules import DECISION_LABEL as DECISION_LABEL
from shipmill.item_rules import DECLINE_RECHECK as DECLINE_RECHECK
from shipmill.item_rules import DIRECTION_PATHS as DIRECTION_PATHS
from shipmill.item_rules import GITHUB_TIME as GITHUB_TIME
from shipmill.item_rules import HOLD_AGE as HOLD_AGE
from shipmill.item_rules import MAX_PARKED_DAYS as MAX_PARKED_DAYS
from shipmill.item_rules import OPPORTUNITY_LABEL as OPPORTUNITY_LABEL
from shipmill.item_rules import PLANNED_LABEL as PLANNED_LABEL
from shipmill.item_rules import PROJECT_HELD_LABEL as PROJECT_HELD_LABEL
from shipmill.item_rules import PROJECT_LABEL as PROJECT_LABEL
from shipmill.item_rules import SELF_FOUND_NOTE as SELF_FOUND_NOTE
from shipmill.item_rules import STATE_ROWS as STATE_ROWS
from shipmill.item_rules import STATES as STATES
from shipmill.item_rules import UNOWNED_NOTE as UNOWNED_NOTE
from shipmill.item_rules import UNREAD_STATE as UNREAD_STATE
from shipmill.item_rules import UPGRADE_LABEL as UPGRADE_LABEL
from shipmill.item_rules import UPSTREAM_LABEL as UPSTREAM_LABEL
from shipmill.item_rules import WORKFLOW_BOT as WORKFLOW_BOT
from shipmill.item_rules import Checks as Checks
from shipmill.item_rules import Comment as Comment
from shipmill.item_rules import Cycle as Cycle
from shipmill.item_rules import Decisions as Decisions
from shipmill.item_rules import Holds as Holds
from shipmill.item_rules import Project as Project
from shipmill.item_rules import Pulls as Pulls
from shipmill.item_rules import ReadContext as ReadContext
from shipmill.item_rules import Roles as Roles
from shipmill.item_rules import RulesFailed
from shipmill.item_rules import Setup as Setup
from shipmill.item_rules import Started as Started
from shipmill.item_rules import TriageRules as TriageRules
from shipmill.item_rules import Veto as Veto
from shipmill.item_rules import Work as Work
from shipmill.item_rules import accepted_spec_marks as accepted_spec_marks
from shipmill.item_rules import after_rule as after_rule
from shipmill.item_rules import agent_holds as agent_holds
from shipmill.item_rules import answer_unread as answer_unread
from shipmill.item_rules import assignees as assignees
from shipmill.item_rules import by_person as by_person
from shipmill.item_rules import check_seen as check_seen
from shipmill.item_rules import checks_facts as checks_facts
from shipmill.item_rules import comment_tuples as comment_tuples
from shipmill.item_rules import cycle_facts as cycle_facts
from shipmill.item_rules import decisions_facts as decisions_facts
from shipmill.item_rules import direction_rule as direction_rule
from shipmill.item_rules import found_hold as found_hold
from shipmill.item_rules import gate_rule as gate_rule
from shipmill.item_rules import handed_to_intake as handed_to_intake
from shipmill.item_rules import has_check as has_check
from shipmill.item_rules import held_by as held_by
from shipmill.item_rules import held_rule as held_rule
from shipmill.item_rules import hold_refs as hold_refs
from shipmill.item_rules import hold_state as hold_state
from shipmill.item_rules import holds_facts as holds_facts
from shipmill.item_rules import home_repo as home_repo
from shipmill.item_rules import is_check as is_check
from shipmill.item_rules import item_roles as item_roles
from shipmill.item_rules import linked_prs as linked_prs
from shipmill.item_rules import live as live
from shipmill.item_rules import loops_of as loops_of
from shipmill.item_rules import maintainers_of as maintainers_of
from shipmill.item_rules import native_holds as native_holds
from shipmill.item_rules import opportunity_rule as opportunity_rule
from shipmill.item_rules import owned_rule as owned_rule
from shipmill.item_rules import parent_facts as parent_facts
from shipmill.item_rules import parked_returns as parked_returns
from shipmill.item_rules import part_text as part_text
from shipmill.item_rules import person_item as person_item
from shipmill.item_rules import pool_record as pool_record
from shipmill.item_rules import postponed_rule as postponed_rule
from shipmill.item_rules import project_facts as project_facts
from shipmill.item_rules import proposal as proposal
from shipmill.item_rules import pulls_read as pulls_read
from shipmill.item_rules import pulls_rule as pulls_rule
from shipmill.item_rules import question as question
from shipmill.item_rules import read_state as read_state
from shipmill.item_rules import recorded_facts as recorded_facts
from shipmill.item_rules import ref_state as ref_state
from shipmill.item_rules import relation_reads as relation_reads
from shipmill.item_rules import relay_refused_to as relay_refused_to
from shipmill.item_rules import relayed_after as relayed_after
from shipmill.item_rules import resolve_roles as resolve_roles
from shipmill.item_rules import reverts as reverts
from shipmill.item_rules import self_found as self_found
from shipmill.item_rules import settle as settle
from shipmill.item_rules import stack_base as stack_base
from shipmill.item_rules import stacked as stacked
from shipmill.item_rules import start_hold as start_hold
from shipmill.item_rules import start_record as start_record
from shipmill.item_rules import started_rule as started_rule
from shipmill.item_rules import trusted_verdict as trusted_verdict
from shipmill.item_rules import unique as unique
from shipmill.item_rules import unlinked_of as unlinked_of
from shipmill.item_rules import unread_after_decided as unread_after_decided
from shipmill.item_rules import upstream_note as upstream_note
from shipmill.item_rules import verdicts_seen as verdicts_seen
from shipmill.item_rules import veto_hold as veto_hold
from shipmill.item_rules import vetoed as vetoed
from shipmill.item_rules import vetoes as vetoes
from shipmill.item_rules import waiting_rule as waiting_rule
from shipmill.item_rules import window_notes as window_notes
from shipmill.item_rules import work_rule as work_rule
from shipmill.question_family import first_line as first_line
from shipmill.question_family import is_question

CLOSED_REFS = """
          nodes {
            ... on CrossReferencedEvent {
              willCloseTarget isCrossRepository
              source { ... on PullRequest { number state title body } }
            }
          }
"""
TAG_NODES = "nodes { name target { ... on Tag { tagger { date } } ... on Commit { committedDate } } }"
# The fields only a forge with sub-issues and dependencies has: refusing one falls back
NATIVE_SCHEMA = (*NATIVE_FIELDS, "parent")
# A closed issue labelled decided (item_rules.DECIDED_LABEL) is read back over this window, in the
# first query, never with a call per issue
VETO_WINDOW = dt.timedelta(days=14)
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
    return "\n      nodes {" + issue_fields(native, accepted=False) + "\n      }\n"  # S-165-8: as it was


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
        f"\n    i{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ state{issue_fields(native, False)}\n    }} }}"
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
# shipmill's question for a repo's missing direction (spec 034), by its label; github-ship-watch
# asks it, so triage posts no verdict on it
DIRECTION_LABEL = "shipmill-direction"
# A spec file an issue's body names (spec 053), specs.py's NAME under docs/specs/: a link to
# it reads too, a longer word around it doesn't
SPEC_FILE = re.compile(r"(?<![\w.-])docs/specs/\d{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md(?![\w-]|\.\w)")
ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")
# An organization's login in @org/team keeps the sign-up grammar: the shapes GitHub serves past it
# (#2926) are users' logins, which model.LOGIN reads (#2934)
LOGIN_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
USER = model.PERSON  # a role is filled by people, never an App's bot
TEAM = re.compile(r"@" + LOGIN_PATTERN + r"/[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
# parent_check's BLOCKED note, whose time --patch keeps as the reading's due (spec 133): triage's
# own output, no text on GitHub
CHECK_WAITS_UNTIL = re.compile(r"check waits until (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)(?: |$)")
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
IN_FLIGHT = ("IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD")  # an open PR does its work: in progress under --wip
STABLE = re.compile(r"^v?\d+\.\d+\.\d+$")
KEYWORDS = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
# A PR title's closing keyword outside code spans (#987): the squash commit's subject the title
# becomes, which closes the issue once merged (D-96), as pr_gate.py and shipped.py read it. A body's
# keyword links only by GitHub's closing reference, never its text (spec 160 E5)
TITLE_CLOSER = re.compile(rf"\b{KEYWORDS}:?\s+#(\d+)\b", re.IGNORECASE)
CODE_SPAN = re.compile(r"`+[^`]*`+")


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


# A skill script loads this module by its path under this name: one run in this process finds it
sys.modules.setdefault("shipmill_triage_state", sys.modules[__name__])


def classify_open(*args: Any, now: dt.datetime | None = None, **kwargs: Any) -> tuple[str, str]:
    """`domain.item_rules.classify_open`, at the clock's time when ``now`` names none: `domain` reads
    no clock (spec 166 section 3)"""
    return item_rules.classify_open(*args, now=dt.datetime.now(UTC) if now is None else now, **kwargs)


def fail(message: str) -> NoReturn:
    sys.stderr.write(f"error: {message}\n")
    raise SystemExit(2)


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time, as item_facts.timestamp reads it; one it refuses fails the read
    (exit 2) with its line"""
    try:
        return item_facts.timestamp(text)
    except ReleaseError as error:
        fail(str(error))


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


def older_comments(run: Runner, base: Variables, sizes: Sizes, issue: dict[str, Any]) -> None:
    """Page an issue's comments back from the page its read gave, with its pageInfo, keeping them
    oldest first: a read that asks for the newest comments alone never decides on part of a
    thread (#2960)"""
    comments = dig(issue, "comments")
    if not isinstance(comments, dict) or dig(comments, "pageInfo", "hasPreviousPage") is not True:
        return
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


def resolve(issue: dict[str, Any], roles: Roles) -> tuple[tuple[str, ...], tuple[str, ...], list[str]]:
    """A person's item's roles resolved through the --role flags: the union of their users,
    of their teams, and the roles no flag gives, which resolve to the maintainer's fillers"""
    return resolve_roles(item_roles(issue), roles)


def parse_roles(values: list[str]) -> Roles:
    """The --role NAME=FILLER[,FILLER...] flags, one per role, which must include maintainer;
    ValueError names what is wrong"""
    pairs: list[tuple[str, list[str]]] = []
    for value in values:
        name, sep, fillers = value.partition("=")
        if not sep or not ROLE_NAME.fullmatch(name):
            raise ValueError(
                f"--role wants NAME=FILLER[,FILLER...] with NAME matching {ROLE_NAME.pattern}, got {value!r}"
            )
        pairs.append((name, fillers.split(",") if fillers else []))
    return roles_table(pairs)


def roles_table(given: Iterable[tuple[str, Sequence[str]]]) -> Roles:
    """#3114: the roles from each role's name and its fillers (logins or @org/team), as typed
    values with no --role flag between, checked as parse_roles checks its flags: each name once
    and well formed, each with fillers, each filler a login or a team, maintainer among them;
    ValueError names what is wrong"""
    roles: Roles = {}
    for name, fillers in given:
        if not ROLE_NAME.fullmatch(name):
            raise ValueError(f"a role's NAME must match {ROLE_NAME.pattern}, got {name!r}")
        if name in roles:
            raise ValueError(f"--role {name} is given twice")
        if not fillers:
            raise ValueError(f"--role {name} has no fillers")
        users: list[str] = []
        teams: list[str] = []
        for filler in fillers:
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
    return bot or trusted(login(author if isinstance(author, dict) else None), str(node.get("authorAssociation")), None)


def reading_due(issue: dict[str, Any]) -> bool:
    """fetch's read of whether a closed issue's comments are read back to its readings comment
    (spec 160): one that may owe a check (closed as completed, a person's item or neither one
    nor an upstream report) whose body is a person's, so its `read check=yes` lives in the
    readings comment, written at triage's first read, most often before the close; read back
    only when the closed read's comments(last: 5) are full and hold no readings comment, as
    fewer hold every comment there is. #2455: so is one labelled needs-decision, whatever its
    close reason or body, save an upstream report (closed_decision): the reading of a reply to
    its question lives there too"""
    labels = issue_labels(issue)
    asks = DECISION_LABEL in labels and UPSTREAM_LABEL not in labels
    if not asks and (issue["stateReason"] != "COMPLETED" or by_agent(str(issue.get("body") or ""))):
        return False
    if not asks and not person_item(issue) and UPSTREAM_LABEL in labels:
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
    `builds`, #2923), None for one that is no build issue. A decided comment whose until= the
    rules refuse fails the read, exit 2 (failing, #3114)"""
    if not any(builds.values()):
        return {}
    moment = now if now is not None else dt.datetime.now(UTC)
    holds: dict[str, list[Veto]] = {}
    pulls = fetch_decided_prs(repo, bot_login, moment, run)
    for pull in sorted(pulls, key=lambda p: (p["mergedAt"], p["number"])):
        with failing():
            hold = veto_hold(pull, bot_login, moment, maintainers)
        if hold is None:
            continue
        for path in dict.fromkeys(str(f["path"]) for f in pull["files"]["nodes"]):
            holds.setdefault(path, []).append(hold)
    return {n: holds[path] for n, path in builds.items() if path is not None and path in holds}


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


def merged_mentions(issue: dict[str, Any]) -> list[int]:
    """Same-repo merged PRs that mention the issue at all"""
    return sorted(
        n["source"]["number"]
        for n in issue["refs"]["nodes"]
        if not n.get("isCrossRepository") and n.get("source", {}).get("state") == "MERGED"
    )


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
    are still open and that neither the body's recorded depends nor a native relation records,
    sorted. Only the newest counts, so a hold a later comment or an unlink took up, or a
    question's options, never ask for the link again. Only an item read as an issue (issues)
    counts: a pull request takes no link from an issue (S-017-9), so a hold on one, such as a
    spec pull request's, stays its comment. In a component (home names another repo), only an
    issue of the repo itself, the only link chains.py writes there (S-038-11). A person's
    comment is theirs to word: never unlinked. An outsider's comment carrying the agent marker
    is no agent's word: only a trusted author's counts (D-16, #2478)"""
    return unlinked_of(agent_holds(issue, repo, bot_login), repo, body, native, states, issues, home)


def gh_thread_read(read: Callable[[list[str]], str]) -> ThreadRead:
    """A ThreadRead over a read that runs a gh command and gives its output: `gh api graphql`
    with the query and its $owner and $name"""
    return lambda query, variables: json.loads(read(graphql_cmd(query, dict(variables))))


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
        self, refs: Sequence[model.ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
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


def relation_states(issue: dict[str, Any]) -> dict[model.ItemRef, tuple[str, str | None]]:
    """#2921: each item the forge relates to the issue (blocked by, sub-issue) with its state as
    ref_state reads it and when it closed, as the issue's read gave them: holds_facts' states"""
    native = native_holds(issue).items()
    return {model.ItemRef(f"{o}/{n}", k): (state, closed) for (o, n, k), (_, state, closed) in native}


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
    owner, name = ref.repo.split("/")
    return model.ItemFacts(
        ref,
        model.Kind.ISSUE,
        open=state == "OPEN",
        closed_at=node.get("closedAt") if state == "CLOSED" else None,
        closed_as=None if not reason else model.Closed(reason),
        title=None if node.get("title") is None else str(node["title"]),
        # a sub-issue's body by its item pair alone, which needs no reading (facts_check)
        body=body_facts(node, (owner, name), None),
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
        self, refs: Sequence[model.ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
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


def cycles(
    issues: list[dict[str, Any]], repo: tuple[str, str], marker: str, skipped: set[int], bot_login: str | None
) -> dict[int, list[Ref]]:
    """Each open issue of the repo on a cycle (spec 041), by number, with its loop as
    shortest_loop reads it, each issue in the repo's spelling and the first repeated at the
    end. The links are the holds triage reads, in one graph and with no extra query: an open
    issue's, once triaged or a person's item, in its `item depends=` pair or reading
    and the forge's blockedBy and sub-issues, kept to the repo's open issues. A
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


def latest_stable(tags: list[dict[str, Any]], pattern: re.Pattern[str] = STABLE) -> tuple[dt.datetime, str] | None:
    stable = []
    for t in tags:
        target = t["target"] or {}
        date = (target.get("tagger") or {}).get("date") or target.get("committedDate")
        if date and pattern.match(t["name"]):
            stable.append((timestamp(date), t["name"]))
    return max(stable) if stable else None


COMPARE_PAGE = 100  # per_page of GitHub's compare
COMPARE_FILES_CAP = 300  # GitHub's compare lists at most this many changed files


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


GOAL_IDS = re.compile(r"G-[1-9][0-9]*")
NON_GOAL_ID = re.compile(r"N-[1-9][0-9]*")
GOAL_STATES = ("met", "dropped")  # spec 106: a goal's state in `product show --json`, or null
DROPPED = "dropped"
# Spec 111: the closed requests a Won't fix (non-goal) declined, one search per run
DECLINED_SEARCH = 'repo:{repo} is:issue is:closed reason:"not planned" "it hits"'
DECLINED_FIRST = 100
DECLINED_QUERY = f"""
query($q: String!) {{
  search(query: $q, type: ISSUE, first: {DECLINED_FIRST}) {{
    nodes {{
      ... on Issue {{
        number title state stateReason {AUTHOR}
        comments(last: {COMMENTS_CAP}) {{ pageInfo {{ hasPreviousPage startCursor }} nodes {{ {COMMENT} }} }}
      }}
    }}
  }}
}}
"""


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
    owner, _, name = repo.partition("/")
    sizes = dict(SIZES)
    for issue in nodes:
        older_comments(run, {"owner": owner, "name": name}, sizes, issue)  # the newest verdict may be older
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
    return postponed_rule(verdicts_seen(triaged, bot_login), stable, note, revisits)


def open_parent(issue: dict[str, Any]) -> str | None:
    """Spec 094: the open issue this one is a sub-issue of, as owner/repo#N; None without one"""
    parent = issue.get("parent")
    if not parent or parent.get("state") != "OPEN":
        return None
    return f"{parent['repository']['nameWithOwner']}#{parent['number']}"


def triage_verdict(issue: dict[str, Any], marker: str) -> str | None:
    """Spec 088: the verdict of the issue's newest triage comment, its verdict marker's word
    (spec 160) when it is one of TRIAGE_VERDICTS; None otherwise, implement included"""
    triage = [c["body"] for c in issue["comments"]["nodes"] if verdict_marks.is_verdict(c["body"])]
    found = verdict_marks.word(triage[-1]) if triage else None
    return found if found in TRIAGE_VERDICTS else None


def replies(comment: Comment, bot_login: str | None) -> bool:
    """A reply: a comment without the needs-decision marker by a person, as by_person reads
    one (an OWNER, MEMBER, or COLLABORATOR other than the --bot-login, without the agent
    marker), whose reading records a direct answer to a needs-decision question (S-055-8,
    spec 160 section 3: `question=` with its `option=`, or `own=yes`); a person's comment no
    such reading covers answers nothing"""
    by = by_person(comment.login, comment.association, comment.body, bot_login)
    return by and not is_question(comment.body) and readings.answers(comment.read)


def answered(comments: Sequence[Comment], bot_login: str | None) -> str | None:
    """Who answered an item's open question, or None while it waits; comments are oldest first,
    each withdrawn question left out (live, D-182): the newest reply's author. After a
    withdrawal, a counted relay answers too (D-93): the session that posted it took the label off,
    so the label is back for the withdrawn question alone"""
    kept = live(comments, bot_login)
    asked = question(kept, bot_login)
    if asked is None:
        return None
    reply = next((c for c in reversed(kept[asked + 1 :]) if replies(c, bot_login)), None)
    if reply is not None:
        return reply.login
    if bot_login is None or len(kept) == len(comments):
        return None
    relay = relayed_after(kept, bot_login, asked)
    return relay[1] if relay is not None and relay_refused_to(kept, asked, relay[0]) is None else None


def waits_on_decision(comments: Sequence[Comment], bot_login: str | None) -> bool:
    """Whether a needs-decision item still waits; comments are oldest first. It waits until its
    open question is answered (answered); with no question at all, a person parked it, so it
    waits too"""
    return answered(comments, bot_login) is None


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


def decision_note(body: str) -> dict[str, Any] | None:
    """S-144-3, S-160-32: a decision note's `by`, `choice`, and `until` (None without one), its
    decision-note marker's keys as the command was given them: the pair that opens body; None for
    anything else, so a note out of its form counts for nothing"""
    found = question_family.note(body)
    return None if found is None else {"by": found.by, "choice": found.choice, "until": found.until}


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


# Spec 160 part 3e-4 (S-160-18): what a comment of an item's facts says is its opening marker's
# kind and keys (`model.Remark.opening`), read through each kind's reader module; a facts reader
# reads no comment's text and no field per kind


def refused_author(node: Mapping[str, Any]) -> bool:
    """#3092: whether the model refuses a node's author (author_of): a login model.LOGIN doesn't
    take, or an association GitHub doesn't give"""
    try:
        author_of(node)
    except ReleaseError:
        return True
    return False


def drop_refused(issue: dict[str, Any]) -> None:
    """#3092: drop from an open issue's comments, in place, each one whose author the model
    refuses, so the text readers an issue whose facts are refused falls back on (hold_refs,
    trusted_holds, checks_text, gated and the rest) read on. Such a comment already refuses the
    issue's facts (readable_facts), so prose_held holds the issue UNREAD (REFUSED_UNREAD); dropped,
    it holds nothing, lifts no hold, and gives no verdict, answer, veto or check (D-62: a failure is
    a missed decision, never an invented one)"""
    comments = issue.get("comments")
    if not isinstance(comments, dict) or not isinstance(comments.get("nodes"), list):
        return
    kept = [c for c in comments["nodes"] if not refused_author(c)]
    if len(kept) != len(comments["nodes"]):
        issue["comments"] = {**comments, "nodes": kept}


def drop_refused_author(issue: dict[str, Any]) -> None:
    """#3092: drop, in place, an open issue's own author when the model refuses it, once its gate
    has read it (gated names the login as GitHub gave it): the issue keeps its body and its
    author's association, so its body reads as a deleted account's (never the App's, whose login
    the model takes) and the body's readers (own_body, has_check, node_reading) read on. Its facts
    are refused too (readable_facts), so prose_held holds it UNREAD (REFUSED_UNREAD) all the same.
    An association GitHub doesn't give, which no gate stops without --trusted-only, reads as NONE,
    trusting nothing (never dropped: a node with neither reads by the agent marker alone)"""
    if refused_author(issue):
        issue["author"] = None
    if refused_author(issue):
        issue["authorAssociation"] = "NONE"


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
    return model.ItemFacts(
        ref,
        model.Kind.ISSUE,
        open=False,
        title=str(issue["title"]),
        labels=issue_labels(issue),
        comments=remarks(issue["comments"]["nodes"], repo, app),
        closed_as=None if not reason else model.Closed(reason),
        close=close_event(issue),
        child_count=None if count is None else int(count),
        body=body_facts(issue, repo, app),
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


def record_facts(
    issues: Sequence[dict[str, Any]],
    repo: tuple[str, str],
    marker: str,
    read_at: dt.datetime,
    bot_login: str | None = None,
    here: Path | None = None,
) -> None:
    """Spec 158: write the facts of each issue read in full (its native relations read too) to
    the item cache of the checkout this runs in (here, the current folder when None, D-208);
    outside a checkout there is none, and a cache that can't be written says why on stderr"""
    from shipmill import item_cache  # the adapter reads this module for its own full reads

    folder = item_cache.state_folder(here if here is not None else Path.cwd())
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
    why = item_cache.record(folder, whole, read_at, refused, login=bot_login)  # S-158-31: the login it extracted with
    if why is not None:
        sys.stderr.write(f"item cache: read-only: {why}\n")


def remark_notes(remarks: Sequence[model.Remark], bot_login: str | None) -> list[dict[str, Any]]:
    """#2922: decision_notes over remarks, each a trusted author's (D-16), with its `at`"""
    return [
        {"by": note.by, "choice": note.choice, "until": note.until, "at": r.at.strftime(GITHUB_TIME)}
        for r in remarks
        if (note := question_family.note_of(r.opening)) is not None
        and trusted(r.author.login, r.author.association.value, bot_login)
    ]


def node_labels(node: dict[str, Any]) -> model.Labels:
    return model.Labels.of(str(n["name"]) for n in ((node.get("labels") or {}).get("nodes") or []))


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
        self, refs: Sequence[model.ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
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
        issues, repo, source, lambda i: cycle_links(i, repo, marker, bot_login), lambda f, _: cycle_facts(f, bot_login)
    )
    return loops_of(links, repo, skipped)


def builds_facts(
    issues: list[dict[str, Any]], repo: tuple[str, str], source: model.ItemSource
) -> dict[int, str | None]:
    """#2923, S-158-6: each open issue's spec file, a build issue's (spec 067), from its facts'
    `builds`; one the source couldn't read reads its body's first line (build_spec)"""
    return each_open(issues, repo, source, build_spec, lambda f, _: item_marks.builds_of(f))


def grouped_in_facts(
    issues: list[dict[str, Any]], repo: tuple[str, str], source: model.ItemSource
) -> dict[int, list[int]]:
    """#2923, S-158-6: grouped_in over each open opportunity's facts (grouped_facts); one the
    source couldn't read reads its Evidence section's text (grouped_text)"""
    return groups_of(each_open(issues, repo, source, lambda i: grouped_text(i, repo), lambda f, _: grouped_facts(f)))


def project_text(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> Project:
    """Project from an issue's node: its labels, sub-issue nodes and pull requests' text"""
    subs = issue.get("subIssues")
    parts = None if subs is None else tuple(part_text(n, repo) for n in subs.get("nodes") or [])
    return Project(int(issue["number"]), node_labels(issue), parts, pulls_read(issue, repo, bot_login))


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


def check_after(
    comments: list[dict[str, Any]], bot_login: str | None, newest: dt.datetime | None
) -> dt.datetime | None:
    """When a ## Check can run (spec 133): of the trusted check-after comments (D-16) after
    ``newest`` (the newest close among its holds or merge among its PRs; None reads them all)
    with no trusted check-failed, verified, or check-waiting comment after it, the newest one's
    time; None when none counts. A check-after pair always names its time (D7)"""
    return after_rule(check_seen(comments, bot_login), newest)


def check_waiting(
    comments: list[dict[str, Any]], bot_login: str | None, newest: dt.datetime | None
) -> tuple[str, str] | None:
    """Whom a parent's ## Check waits on and since when (#740): the newest check-waiting
    comment after ``newest`` (the newest close among its holds; None reads them all) with no
    check-failed or verified comment after it, each by a trusted author (D-16), as (login,
    createdAt); None when there is none. Its login is the first @login past the comment's
    first line, or its author's when it names none"""
    return waiting_rule(check_seen(comments, bot_login), newest)


def unowned(issue: dict[str, Any], repo: tuple[str, str], home: str | None, bot_login: str | None) -> bool:
    """Whether an upstream report waits on nobody (#1487): no coordinator (no --home), no
    assignee, and no link to an issue in another repo, by an `item depends=` pair, a blocked-by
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
            return decision(comments, bot_login)
        who = vetoed(comments, bot_login, maintainers)
        if who is not None:
            return "VETOED", f"vetoed by @{who}"
    return None


def decision(comments: Sequence[Comment], bot_login: str | None) -> tuple[str, str]:
    """An item labelled needs-decision, open or closed (#2455): NEEDS_DECISION while its
    question waits on a reply (or it has no question), else DECIDED, by the newest reply"""
    by = answered(comments, bot_login)
    if by is not None:
        return "DECIDED", f"answered by @{by}"
    asked = question(live(comments, bot_login), bot_login)
    return "NEEDS_DECISION", "waits on a reply" if asked is not None else "labelled, no question"


def closed_decision(
    issue: dict[str, Any], bot_login: str | None, trusted_only: bool, facts: model.ItemFacts | None = None
) -> tuple[str, str] | None:
    """#2455: a closed issue labelled needs-decision reads as an open one does (decision), so a
    question about its check waits on the maintainer instead of reading VERIFY_CLOSED; None
    without the label, for an upstream report, which gated reads as UPSTREAM before its label
    (spec 038), or with trusted_only for an author gated reads as UNTRUSTED (D-16), whose issue
    reads as classify_closed says. As prose_held reads an open one (S-160-21), one waiting on a
    reply whose facts hold a trusted person's comment after the question that no reading covers
    yet reads by its texts (readings.item_rule, UNREAD), an agent's row, so a session reads what
    may be the answer instead of the maintainer holding what they already answered"""
    labels = issue_labels(issue)
    if DECISION_LABEL not in labels or UPSTREAM_LABEL in labels:
        return None
    author, association = login(issue.get("author")), str(issue.get("authorAssociation") or "NONE")
    if trusted_only and not trusted(author, association, bot_login) and not workflow_upgrade(issue):
        return None
    found = decision(comment_tuples(issue, bot_login), bot_login)
    if found[0] != "NEEDS_DECISION" or facts is None or not answer_unread(found, facts, bot_login):
        return found
    prose = readings.item_rule(facts, bot_login)
    return found if prose is None else (prose.state, prose.note or "")


# #2915: the gate's comment rules over the remarks the triage read extracts, each as its rule over a
# comment's text reads it above (question, by_person, replies, waits_on_decision, relayed_veto,
# unhandled_veto, workflow_upgrade)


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
        if not item_marks.check_of(facts, bot_login) or (bot_login is not None and same_login(actor, bot_login)):
            return Owed(None)
        return Owed(
            None if verified_facts(facts, bot_login) else ("VERIFY_CLOSED", f"closed by @{actor}: run its ## Check")
        )
    if UPSTREAM_LABEL in labels:
        return Owed(None)
    if not (completed and item_marks.check_of(facts, bot_login)):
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
        and opens_as(r, thread_marks.VERIFIED)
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
    trusted_only: bool = False,
) -> list[dict[str, Any]]:
    """The lines of closed issues: each of the ``closed`` most recently updated closed issues
    labelled needs-decision reads NEEDS_DECISION or DECIDED, or UNREAD while a trusted reply to
    its question waits unread, marked "closed" (closed_decision, #2455); then each closed issue
    labelled decided in the veto window reads VETOED, marked "closed", or nothing (spec 030).
    Each comes before any other state, as on an open issue, so such an issue gets no second line.
    Then the other ``closed`` most recently updated closed issues as classify_closed reads them,
    each with its facts when ``repo`` is given and the model takes them (#2921), by its text
    otherwise"""
    rows: list[dict[str, Any]] = []
    read: set[int] = set()  # the closed issues that have their line already
    recent = data["closed"]["nodes"][:closed]
    facts = [None if repo is None else readable_closed(i, repo, marker, bot_login) for i in recent]
    for issue, its in zip(recent, facts, strict=True):
        verdict = closed_decision(issue, bot_login, trusted_only, its)
        if verdict is not None:
            read.add(issue["number"])
            row = {"number": issue["number"], "state": verdict[0], "title": issue["title"], "note": verdict[1]}
            rows.append({**row, "closed": True})
    for issue in data["vetoable"]["nodes"]:
        verdict = None if issue["number"] in read else closed_vetoed(issue, bot_login, maintainers)
        if verdict is not None:
            read.add(issue["number"])
            row = {"number": issue["number"], "state": verdict[0], "title": issue["title"], "note": verdict[1]}
            rows.append({**row, "closed": True})
    for issue, its in zip(recent, facts, strict=True):
        if issue["number"] in read:
            continue
        verdict = classify_closed(issue, hold, incident, bot_login, its)
        if verdict is not None:
            rows.append({"number": issue["number"], "state": verdict[0], "title": issue["title"], "note": verdict[1]})
    return rows


# Spec 070: an accepted opportunity's (D-10) class of service, a label a person adds to it
EXPEDITE_LABEL = "expedite"
FIXED_DATE_LABEL = "fixed-date"
CLASS_LABELS = (EXPEDITE_LABEL, FIXED_DATE_LABEL)
LABELED_EVENTS = 100  # an opportunity's newest label events read, for who added its class label
CLASS_CHUNK = 50  # opportunities one label-event query reads


def parked_days(text: str) -> int:
    """--parked-days: a whole number of days from 0 to MAX_PARKED_DAYS, as the config's key"""
    if not re.fullmatch(r"[0-9]+", text) or int(text) > MAX_PARKED_DAYS:
        raise argparse.ArgumentTypeError(f"must be a whole number of days from 0 to {MAX_PARKED_DAYS}, got {text!r}")
    return int(text)


def self_found_date(text: str) -> dt.date:
    """--self-found-since: a date, YYYY-MM-DD, as the config's [agents] self_found_held_since"""
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text) is None:
        raise argparse.ArgumentTypeError(f"must be a date, YYYY-MM-DD, got {text!r}")
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be a date, YYYY-MM-DD, got {text!r}") from None


# Spec 165 (S-165-5, S-165-8): the self-found candidates' `+1` reactions, and what each blocks,
# read in a query of their own, an alias a<N> each, so the open issues' query stays as it was
ACCEPTED_PAGE = 50  # candidates a query


def accepted_query(numbers: Sequence[int], native: bool) -> str:
    """The `+1` reactions, and with ``native`` the open issues it blocks, of each of numbers"""
    fields = accepted_fields(native)
    aliases = "".join(f"\n    a{n}: issue(number: {n}) {{ {fields} }}" for n in numbers)
    head = "\nquery($owner: String!, $name: String!) {\n  repository(owner: $owner, name: $name) {"
    return head + aliases + "\n  }\n}\n"


def self_found_candidates(
    issues: Sequence[Mapping[str, Any]], bot_login: str | None, since: dt.date | None
) -> list[int]:
    """S-165-8: the open issues whose acceptance the read asks for: those the --bot-login authored
    on or after since (UTC), by number; none without both"""
    if bot_login is None or since is None:
        return []
    return [
        int(i["number"])
        for i in issues
        if same_login(login(i.get("author")), bot_login)
        and timestamp(str(i["createdAt"])).astimezone(UTC).date() >= since
    ]


def accepted_reads(
    run: Runner, repo: tuple[str, str], numbers: Sequence[int], native: bool
) -> dict[int, dict[str, Any]]:
    """Spec 165: each of numbers' `reactions` (and `blocking`) as GitHub gives them, ACCEPTED_PAGE a
    query; an issue GitHub answers no node for gives none, and any other error fails the read"""
    base: Variables = {"owner": repo[0], "name": repo[1]}
    found: dict[int, dict[str, Any]] = {}
    for at in range(0, len(numbers), ACCEPTED_PAGE):
        chunk = numbers[at : at + ACCEPTED_PAGE]
        data = numbered_repository(run, accepted_query(chunk, native), base)
        for n in chunk:
            node = data.get(f"a{n}")
            if isinstance(node, dict):
                found[n] = node
    return found


def with_accepted(issues: Sequence[dict[str, Any]], read: Mapping[int, Mapping[str, Any]]) -> None:
    """Each issue read its acceptance gets its `reactions` and `blocking`, which issue_facts reads
    as accepted_by and blocking"""
    for issue in issues:
        node = read.get(int(issue["number"]))
        if node is not None:
            issue.update({k: v for k, v in node.items() if k in ("reactions", "blocking")})


def accepted_by_maintainer(node: Mapping[str, Any], maintainers: frozenset[str], bot_login: str | None) -> bool:
    """S-165-5, as item_rules.accepted reads the facts: a `+1` by a maintainer's login, never the bot's"""
    return any(
        name.casefold() in maintainers and not (bot_login is not None and same_login(name, bot_login))
        for name in accepted_logins(node)
    )


def spec_status_of(text: str) -> str | None:
    """A spec's status line as specs.py reads it: the first `status:` line under its title and
    before its first section; None for none"""
    titled = False
    for line in text.splitlines():
        if line.startswith("## "):
            return None
        if not titled:
            titled = re.match(r"^# S-\d{3,}: \S", line) is not None
            continue
        found = re.match(r"^status: (\S+)$", line)
        if found is not None:
            return found.group(1)
    return None


SPEC_TEXT = (
    "query($owner: String!, $name: String!, $at: String!) { repository(owner: $owner, name: $name) {"
    " object(expression: $at) { ... on Blob { text } } } }"
)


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
    return [r.number for r in item_marks.evidence_of(facts) if r.repo.lower() == facts.ref.repo.lower()]


def groups_of(named: Mapping[int, list[int]]) -> dict[int, list[int]]:
    """grouped_in over the numbers each opportunity names: each with the opportunities naming it"""
    found: dict[int, set[int]] = {}
    for opportunity, numbers in named.items():
        for number in numbers:
            found.setdefault(number, set()).add(opportunity)
    return {n: sorted(by) for n, by in found.items()}


OPPORTUNITY_LABELS_READ = 20  # labels(first: N) of a grouped request's opportunity, for its planned label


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


# S-127-3: read from STATES, never kept by hand. ACTION: the states a walk tier hands, which
# make the script exit 1; ORDER: the order the lines print in, then by number, newest first
ACTION = {r.name for r in STATES if r.tier is not None}
ORDER = [r.name for r in STATES]


def row_fields(state: str) -> dict[str, Any]:
    """Spec 127: the tier, place, holder and step of a state's row, for its --json issue line"""
    found = STATE_ROWS[state]
    return {"tier": found.tier, "place": found.place, "holder": found.holder, "step": found.step}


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
    if getattr(args, "self_found_since", None) is not None:  # spec 165: only where set, so no other digest moves
        read["self_found"] = args.self_found_since.isoformat()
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
    its `item depends=` pair or reading, hold comments, blockedBy, linked pull requests, and reverts"""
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
    """The repo's numbers an open issue's reading depends on (spec 103): its `item depends=` pair,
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
        accepted: Mapping[int, Mapping[str, Any]] | None = None,
    ) -> None:
        self.path, self.data, self.stored, self.flags, self.inputs = path, data, stored, flags, inputs
        self.reread, self.closed, self.now = reread, closed, now
        # S-165-14: the kept held self-found readings' `+1` reactions, as the changed query gave them
        self.accepted: Mapping[int, Mapping[str, Any]] = accepted or {}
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


def held_self_found(stored: Stored, args: argparse.Namespace) -> list[int]:
    """S-165-14: the kept readings the self-found hold holds, by number; none without
    --self-found-since"""
    if getattr(args, "self_found_since", None) is None:
        return []
    return sorted(n for n, row in stored.triage.items() if SELF_FOUND_NOTE in str(row.get("note") or ""))


def changed_query(held: Sequence[int]) -> str:
    """CHANGED_QUERY, with each of held's `+1` reactions beside it as an alias a<N> (S-165-14): a
    +1 leaves an issue's updatedAt as it was, so the patched read asks it in the query it sends
    anyway, and sends no query of its own for it. Without held, CHANGED_QUERY as it is (S-165-8)"""
    if not held:
        return CHANGED_QUERY
    tail = "\n  }\n}\n"
    aliases = "".join(f"\n    a{n}: issue(number: {n}) {{ {accepted_fields(False)} }}" for n in held)
    return CHANGED_QUERY.removesuffix(tail) + aliases + tail


def begin_patch(
    path: Path,
    args: argparse.Namespace,
    run: Runner,
    stable_pattern: re.Pattern[str],
    direction: DirectionHistory | None,
    now: dt.datetime,
    maintainers: frozenset[str] = frozenset(),
) -> Patch:
    """S-103-17, S-103-20: what a --patch read reads. With a triage read with this run's flags,
    one query reads the inputs and what changed since its last read; else one reads the inputs
    alone. The read is patched when that triage was read in full under RECONCILE ago, with the
    same inputs, and no more changed than one query reads. S-165-14: the same query asks the
    kept held self-found readings' `+1` reactions, and each one a maintainer (of ``maintainers``)
    accepted is read again with the issues that changed"""
    owner, _, name = args.repo.partition("/")
    base: Variables = {"owner": owner, "name": name}
    data, stored = load_stored(path)
    flags = run_flags(args)
    usable = stored if stored is not None and stored.flags == flags else None
    held: list[int] = []
    if usable is None:
        answer = repository(run, INPUTS_QUERY, base)
    else:
        since = (usable.read - PATCH_OVERLAP).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        held = held_self_found(usable, args)
        read = numbered_repository if held else repository  # a held issue since gone reads as null
        answer = read(run, changed_query(held), {**base, "since": since})
    page_tags(run, base, dict(SIZES), answer["tags"], stable_pattern)
    newest = None if direction is None else direction.newest()
    inputs = inputs_of(answer, stable_pattern, args, None if newest is None else newest[1])
    folded = {n: node for n in held if isinstance(node := answer.get(f"a{n}"), dict)}
    reread: set[int] | None = None
    closed: set[int] = set()
    if usable is not None and usable.inputs == inputs:
        changed = changed_of(answer, usable.read - PATCH_OVERLAP)
        if changed is not None:
            reread, closed = plan_reread(usable, changed, now)
            reread.update(
                n
                for n, node in folded.items()
                if n not in closed and accepted_by_maintainer(node, maintainers, args.bot_login)
            )
    return Patch(path, data, usable, flags, inputs, reread, closed, now, folded)


# #2924, S-158-6: the triage read's state rule as one function over an issue's facts and its read's
# context, which the run calls with the context its reads give and model.derive calls, through
# TriageRules, with the context the facts it holds give. Nothing below reads GitHub but the repo
# reads a reader hands in (RepoReads: tags, decided spec pull requests, the direction)


@dataclass(frozen=True)
class Releases:
    """#2924: RepoReads over what a read already holds: the run's own reads, or a test's"""

    tag: tuple[dt.datetime, str] | None = None
    reader: Revisits | None = None
    pulls: Sequence[dict[str, Any]] = ()
    ids: DirectionIds | None = None
    specs: Mapping[str, str] = default_field(default_factory=dict)  # spec 165: a spec file's status, by path
    plans: Mapping[int, str] = default_field(default_factory=dict)  # spec 165: a plan's intake state, by number

    def spec_status(self, repo: str, path: str) -> str | None:
        return self.specs.get(path)

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        return self.plans.get(number)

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
    (``top``'s docs/product.md) its ids from `shipmill product show` and its history. #3096:
    ``direction``, when given, reads the ids' `product show --json` record in its place"""

    def __init__(
        self,
        top: Path,
        bot_login: str | None,
        pattern: re.Pattern[str] = STABLE,
        run: Runner = gh_graphql,
        execute: Execute = capture,
        direction: Callable[[], str] | None = None,
    ) -> None:
        self.top, self.bot_login, self.pattern, self.run, self.execute = top, bot_login, pattern, run, execute
        self.read_direction = direction
        self._tags: dict[str, dict[str, Any]] = {}
        self._revisits: dict[str, Revisits] = {}
        self._decided: dict[str, list[dict[str, Any]]] = {}
        self._ids: DirectionIds | None = None
        self._specs: dict[tuple[str, str], str | None] = {}
        self._plans: dict[tuple[str, int], str | None] = {}

    def spec_status(self, repo: str, path: str) -> str | None:
        """Spec 165: the status line of the spec file at path on repo's default branch; None for
        none or no such file"""
        key = (repo.casefold(), path)
        if key not in self._specs:
            owner, _, name = repo.partition("/")
            found = dig(repository(self.run, SPEC_TEXT, {"owner": owner, "name": name, "at": f"HEAD:{path}"}), "object")
            text = found.get("text") if isinstance(found, dict) else None
            self._specs[key] = spec_status_of(text) if isinstance(text, str) else None
        return self._specs[key]

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        """Spec 165: the state intake reads plan repo#number in (github.read_plan_state); None for
        no plan, and for one it can't read, with one stderr line: the issue stays held"""
        key = (repo.casefold(), number)
        if key not in self._plans:
            from shipmill.github import read_plan_state  # noqa: PLC0415 - its imports reach back to this module

            try:
                self._plans[key] = read_plan_state(self.run, repo, number, maintainers)
            except ReleaseError as error:
                sys.stderr.write(f"plan {repo}#{number} can't be read, so its items stay held: {error}\n")
                self._plans[key] = None
        return self._plans[key]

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
            self._ids = DirectionIds(self.read_direction or product_show(self.execute))
        return self._ids


def rules_of(
    setup: Setup | Sequence[str],
    top: Path,
    retry: dt.timedelta,
    run: Runner = gh_graphql,
    execute: Execute = capture,
    land: str | None = None,
    direction: Callable[[], str] | None = None,
    pattern: re.Pattern[str] = STABLE,
    self_found: Callable[[Path], dt.date | None] | None = None,
) -> TriageRules:
    """#2924: this version's model.Rules for a reader of facts such as `items show`, set as the
    triage read is: by ``setup`` (#3114: a Setup its caller built from typed values, read as it
    is, with no flag parsed; or the triage read's flags, which setup_of parses), the gate's
    retry_hours, and LiveReads in the checkout ``top``: the tags, decided pull requests and
    direction it reads only when an issue needs them, through ``run`` and ``execute`` (a reader
    of the item cache passes item_cache.StoredReads', so a warm one reads no GitHub, #2939, D-196),
    a stable tag being one ``pattern`` matches (or the flags' --stable-tag-regex).
    ``land`` is the effective [autonomy] land level a pull request's waiting row reads (pull_row).
    ``direction``, when given, reads the direction's `product show --json` record in place of
    product_show's uvx run in the current folder (#3096). Spec 165: a setup with no self-found
    date takes the one ``self_found`` reads of ``top`` (configured_self_found: its config's
    [agents] self_found_held_since), so `items show` holds a self-found issue as the gate's read
    does"""
    if not isinstance(setup, Setup):
        setup, pattern = setup_of(setup, pattern)
    since = None if setup.self_found_since is not None else (self_found or configured_self_found)(top)
    if since is not None:  # spec 165: the checkout's [agents] self_found_held_since; else the setup as it is
        setup = replace(setup, self_found_since=since)
    reads = LiveReads(top, setup.bot_login, pattern, run, execute, direction)
    return TriageRules(setup, reads, retry, land)


def configured_self_found(top: Path) -> dt.date | None:
    """Spec 165: the checkout's [agents] self_found_held_since (S-165-1), None without the
    config, its [agents] or the key, or when the config refuses the key (no app_id)"""
    from shipmill.agents import AgentsConfig  # noqa: PLC0415 - the config reader stays off this module's import
    from shipmill.config import CONFIG_PATH  # noqa: PLC0415
    from shipmill.config import read as read_config  # noqa: PLC0415

    path = top / CONFIG_PATH
    if not path.is_file() or "agents" not in read_config(path):
        return None
    return AgentsConfig.load(top).self_found_held_since


def setup_of(flags: Sequence[str], pattern: re.Pattern[str] = STABLE) -> tuple[Setup, re.Pattern[str]]:
    """The triage rules' Setup and stable-tag pattern from the triage read's flags (--marker,
    --postponed-label, --bot-login, --trusted-only, --home, --role, --parked-days,
    --self-found-since, --stable-tag-regex, its default ``pattern``; any other is refused): a ReleaseError names
    what is wrong. A caller holding typed values builds the Setup itself (#3114)"""
    parser = argparse.ArgumentParser(prog="triage rules", add_help=False, exit_on_error=False)
    parser.add_argument("--marker", default="Triage:")
    parser.add_argument("--postponed-label", default="postponed")
    parser.add_argument("--bot-login")
    parser.add_argument("--trusted-only", action="store_true")
    parser.add_argument("--home")
    parser.add_argument("--role", action="append")
    parser.add_argument("--parked-days", type=parked_days, default=0)
    parser.add_argument("--self-found-since", type=self_found_date)
    parser.add_argument("--stable-tag-regex", default=pattern.pattern)
    try:
        args, rest = parser.parse_known_args(list(flags))
        roles = None if args.role is None else parse_roles(args.role)
        if args.stable_tag_regex != pattern.pattern:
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
        args.marker,
        args.postponed_label,
        args.bot_login,
        args.trusted_only,
        args.home,
        roles,
        args.parked_days,
        args.self_found_since,
    )
    return setup, pattern


def main(argv: Sequence[str] | None = None, cwd: Path | None = None, execute: Execute | None = None) -> int:
    """triage_state.py's command line: argv the words after the program, None for sys.argv's; cwd,
    the checkout it reads (its docs/product.md, its item cache, the `shipmill gh` it runs), the
    working folder when None; execute runs its gh and `uvx shipmill` calls, each as a process when
    None (gh_call.executing, #3141). #3114: input the item rules refuse fails the read as fail
    does (failing)"""
    with (
        contextlib.nullcontext() if execute is None else gh_call.executing(execute),
        failing(),
        contextlib.ExitStack() as run,
    ):
        return command_line(argv, Path.cwd() if cwd is None else cwd, run)


@contextlib.contextmanager
def failing() -> Iterator[None]:
    """#3114: the item rules' refusal (item_rules.RulesFailed) as this read's fail: `error:
    <message>` on stderr and exit 2, as when the rules lived here and called fail themselves"""
    try:
        yield
    except RulesFailed as failed:
        fail(str(failed))


def command_line(argv: Sequence[str] | None, here: Path, run: contextlib.ExitStack) -> int:
    """main's run, reading the checkout here; run holds what lasts the run, the repo's permission
    read among it (D-223)"""
    parser = argparse.ArgumentParser(
        prog="triage_state.py",  # the usage and errors name the script, as when it ran as one
        description=__doc__.splitlines()[0],
        epilog=(
            "States: MARKER_MALFORMED UNREAD LEGACY NEW NEEDS_PR IN_PROGRESS AGENT_DRAFT AGENT_DRAFT_HELD "
            "DONE_NOT_CLOSED "
            "BLOCKED HOLD_UNLINKED CYCLE SPEC_REFUSED "
            "UNBLOCKED POSTPONED REVISIT TRIAGED PARKED_DUE OPPORTUNITY_CLOSED NEEDS_DECISION DECIDED RELAY_REFUSED "
            "VETOED UNTRUSTED "
            "UPSTREAM UPSTREAM_UNOWNED OFF_MILESTONE; "
            "for an issue labelled human or role:<name> "
            "(a person's item) STALE_HANDOFF (its parent closed, or a linked PR merged after its hand-off) "
            "NO_ASSIGNEE ASSIGN_DUE HANDOFF_DUE WITH_PERSON VERIFY_DUE; "
            "for a closed issue "
            "SUSPECT_CLOSE VERIFY_CLOSED NEEDS_DECISION DECIDED VETOED DECLINE_RECHECK; "
            "for a parent with a ## Check VERIFY_DUE CHECK_FAILED "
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
        "--self-found-since",
        type=self_found_date,
        metavar="DATE",
        help=(
            "read an open issue the --bot-login filed itself on or after DATE (YYYY-MM-DD), outside accepted"
            " work and with no +1 by the maintainer on its body, as BLOCKED, self-found (spec 165): the config's"
            " [agents] self_found_held_since; none, the default, never"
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
    # D-223: an author whose association reads as an outsider to this token is asked of the
    # repo's permission read, once each this run
    run.enter_context(permission.reading(args.repo))
    # Spec 111: a checkout with the direction reads a postpone's direction paths by time, the
    # ids a verdict names against the direction itself, and the closed requests declined on one
    steered = (here / "docs" / "product.md").is_file()
    direction = DirectionHistory(owner, name, ahead.graphql) if steered else None
    # Spec 103, Part 3: with --patch, the open issues that changed since the readings it keeps
    # are read by number, with the ones their readings read whole beside them; --parked-days
    # is counted back from now too (spec 092)
    now = dt.datetime.now(UTC)
    # S-165-14: a held self-found issue a maintainer's +1 accepted is read again, its +1 asked in the changed query
    maintainers = maintainers_of(roles)
    patch = (
        None
        if args.patch is None
        else begin_patch(args.patch, args, ahead.graphql, stable_pattern, direction, now, maintainers)
    )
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
    # S-165-5, S-165-8: the self-found candidates' +1 reactions and what they block, in a query of their
    # own; S-165-14: none for one the patched read's changed query already gave all the rule needs, its
    # +1s, where a maintainer's frees it or the forge reads no blocking
    folded = {} if patch is None else patch.accepted
    with_accepted(data["open"]["nodes"], folded)
    candidates = self_found_candidates(data["open"]["nodes"], args.bot_login, args.self_found_since)
    if candidates:
        forge_native = all(f in i for i in data["open"]["nodes"] for f in NATIVE_SCHEMA)
        asked = [
            n
            for n in candidates
            if n not in folded or (forge_native and not accepted_by_maintainer(folded[n], maintainers, args.bot_login))
        ]
        if asked:
            with_accepted(data["open"]["nodes"], accepted_reads(ahead.graphql, (owner, name), asked, forge_native))
    if not args.no_cache:  # Spec 158: the facts of each issue this run read in full, for the item cache
        record_facts(printed, (owner, name), args.marker, now, args.bot_login, here)
    issues: list[dict[str, Any]] = data["open"]["nodes"]
    facts_of = {issue["number"]: readable_facts(issue, (owner, name), args.marker, args.bot_login) for issue in issues}
    # #3092: a comment whose author the model refuses refused its issue's facts above, which holds
    # the issue UNREAD (prose_held); the text its readers fall back on leaves the comment out
    for issue in issues:
        drop_refused(issue)
    revisits.start(ahead, printed, args.marker, args.postponed_label, args.bot_login)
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
    refs |= {
        ref_of(r) for facts in facts_of.values() if facts is not None for r in recorded_facts(facts, args.bot_login)
    }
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
        gh, execute = product_gh(here.resolve())
        product_read, read_closes = product_states(unread, args.home, gh, execute)
        upstream.update(product_read)
        closes.update(read_closes)
    states = {**upstream, **native}
    # with each one's close time too: a person's hand-off is dated against it
    closes = {**closes, **{r: c for r, (_, _, c) in holds.items() if c is not None}}
    stable = latest_stable(data["tags"]["nodes"], stable_pattern)
    people: set[int] = set()
    busy: set[int] = set()  # OFF_MILESTONE over an open PR: still in progress under --wip
    # maintainers, read above, are whom a relayed veto may name (D-103)

    def gate_of(issue: dict[str, Any]) -> tuple[str, str] | None:
        """#2915, S-158-6: the gate reads each issue's facts, never its node's text; an issue whose
        facts the model refuses reads by its text instead, and the read goes on"""
        facts = facts_of[issue["number"]]
        if facts is None:
            sys.stderr.write(f"#{issue['number']}: its facts are refused, its gate reads its text\n")
            verdict = gated(issue, args.bot_login, args.trusted_only, args.home, maintainers)
            return owned_upstream(verdict, issue, (owner, name), args.home, args.bot_login)
        return owned_rule(
            gate_rule(facts, args.bot_login, args.trusted_only, args.home, maintainers),
            facts,
            args.home,
            args.bot_login,
        )

    def pulls_of(issue: dict[str, Any]) -> Pulls:
        """#2920, S-158-6: what the state rule reads of an issue's pull requests, from its facts; an
        issue whose facts the model refuses reads them from its text, as its gate does"""
        facts = facts_of[issue["number"]]
        return pulls_read(issue, (owner, name), args.bot_login) if facts is None else pulls_rule(facts, args.bot_login)

    gates = {issue["number"]: gate_of(issue) for issue in issues}
    # #3092: an issue whose own author the model refuses was gated by that login above; the
    # text its readers fall back on from here on leaves the author out
    for issue in issues:
        drop_refused_author(issue)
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
        args.marker,
        args.postponed_label,
        args.bot_login,
        args.trusted_only,
        args.home,
        roles,
        args.parked_days,
        args.self_found_since,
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
        LiveReads(here, args.bot_login, stable_pattern, ahead.graphql),  # spec 165: accepted work's reads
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
        unheld = item_rules.classify_open(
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
        facts = facts_of[issue["number"]]
        if state == "BLOCKED" and facts is not None and self_found(facts, setup, context):  # S-165-6
            holds.append(found_hold(facts))
        return start_record(state, settled(issue, unheld)[0], holds)

    # An issue on a loop that waits on a question breaks the loop: the others wait on it (spec 041)
    breakers = {
        issue["number"] for issue in issues if issue["number"] in loops and DECISION_LABEL in issue_labels(issue)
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
            usual = item_rules.classify_open(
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
    # #3176: each open parent's sub-issues of the repo, from their rows' parent, which no stack builds on
    home = f"{owner}/{name}".casefold()
    children: dict[int, set[int]] = {}
    for r in rows:
        where, _, of = str(r.get("parent") or "").rpartition("#")
        if where.casefold() == home and of.isdigit():
            children.setdefault(int(of), set()).add(int(r["number"]))
    rows = [stacked(r, bases, (owner, name), children.get(int(r["number"]), set())) for r in rows]
    rows += closed_rows(
        data,
        args.closed,
        args.hold_label,
        args.incident_label,
        args.bot_login,
        maintainers,
        (owner, name),
        args.marker,
        args.trusted_only,
    )
    if ids is not None and declines:
        # Spec 111: a closed issue VETOED, NEEDS_DECISION, or DECIDED (#2455) reads nothing
        # else, so it gets no second line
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
