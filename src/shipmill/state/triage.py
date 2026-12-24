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
                   as an issue: never a pull request, S-017-9) that no reading's depends=, no
                   waits-on comment of shipmill's own and no native relation records
                   (spec 041, #1645; none does today, since that comment is the
                   record of its hold, spec 169): it still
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
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Container, Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from dataclasses import field as default_field
from functools import wraps
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn

from shipmill import command_marks as command_marks  # #3114: read by the item rules; readers find it here
from shipmill import gh_call as gh_call_bridge
from shipmill import (
    item_facts,
    item_rules,
    model,
    thread_output,
)
from shipmill.domain import closed_rules, triage_context
from shipmill.domain import question_family as question_family
from shipmill.domain import thread_marks as thread_marks
from shipmill.domain.closed_rules import CLOSED_COMMENTS_CAP as CLOSED_COMMENTS_CAP
from shipmill.domain.closed_rules import INCIDENT_LABEL as INCIDENT_LABEL
from shipmill.domain.closed_rules import checkable as checkable
from shipmill.domain.closed_rules import closed_comments_due as closed_comments_due
from shipmill.domain.closed_rules import reading_due as reading_due
from shipmill.domain.closed_rules import shipmills_reading as shipmills_reading
from shipmill.domain.item_rules import DirectionIds as RuleDirectionIds
from shipmill.domain.item_rules import DirectionRecord, direction_record
from shipmill.domain.question_family import is_question as is_question
from shipmill.domain.repo_reads import RepoReads
from shipmill.domain.triage_context import accepted_by_maintainer as accepted_by_maintainer
from shipmill.domain.triage_context import builds_facts as builds_facts
from shipmill.domain.triage_context import cycles_facts as cycles_facts
from shipmill.domain.triage_context import expedite_issues as expedite_issues
from shipmill.domain.triage_context import grouped_in_facts as grouped_in_facts
from shipmill.domain.triage_context import groups_of as groups_of
from shipmill.domain.triage_context import product_reads as product_reads
from shipmill.domain.triage_context import projects_of as projects_of
from shipmill.domain.triage_context import self_found_candidates as self_found_candidates
from shipmill.domain.triage_context import upstream_facts as upstream_facts
from shipmill.domain.triage_context import with_accepted as with_accepted
from shipmill.domain.triage_patch import PATCH_KEYS as PATCH_KEYS
from shipmill.domain.triage_patch import PATCH_OVERLAP as PATCH_OVERLAP
from shipmill.domain.triage_patch import Changed as Changed
from shipmill.domain.triage_patch import Context as Context
from shipmill.domain.triage_patch import Given as Given
from shipmill.domain.triage_patch import Patch as PatchRead
from shipmill.domain.triage_patch import Stored as Stored
from shipmill.domain.triage_patch import changed_of as changed_of
from shipmill.domain.triage_patch import check_after_due as check_after_due
from shipmill.domain.triage_patch import context_of as context_of
from shipmill.domain.triage_patch import held_self_found as held_self_found
from shipmill.domain.triage_patch import inputs_of as inputs_of
from shipmill.domain.triage_patch import kept_due as kept_due
from shipmill.domain.triage_patch import plan_reread as plan_reread
from shipmill.domain.triage_patch import stored_of as stored_of
from shipmill.domain.triage_patch import stored_row as stored_row
from shipmill.domain.triage_rows import ACTION as ACTION
from shipmill.domain.triage_rows import IN_FLIGHT as IN_FLIGHT
from shipmill.domain.triage_rows import ORDER as ORDER
from shipmill.domain.triage_rows import OpenRead as OpenRead
from shipmill.domain.triage_rows import OpenRules as OpenRules
from shipmill.domain.triage_rows import RepoFacts as RepoFacts
from shipmill.domain.triage_rows import States as States
from shipmill.domain.triage_rows import printed_json as printed_json
from shipmill.domain.triage_rows import wip_room as wip_room
from shipmill.domain.triage_rows import with_stacks as with_stacks
from shipmill.domain.triage_text import DIRECTION_LABEL as DIRECTION_LABEL
from shipmill.domain.triage_text import TRIAGE_VERDICTS as TRIAGE_VERDICTS
from shipmill.domain.triage_text import added_by_person as added_by_person
from shipmill.domain.triage_text import build_spec as build_spec
from shipmill.domain.triage_text import check_waiting as check_waiting
from shipmill.domain.triage_text import closed_vetoed as closed_vetoed
from shipmill.domain.triage_text import cycle_links as cycle_links
from shipmill.domain.triage_text import decided_note as decided_note
from shipmill.domain.triage_text import decided_text as decided_text
from shipmill.domain.triage_text import decision_note as decision_note
from shipmill.domain.triage_text import decision_notes as decision_notes
from shipmill.domain.triage_text import direction_issue as direction_issue
from shipmill.domain.triage_text import drop_refused as drop_refused
from shipmill.domain.triage_text import drop_refused_author as drop_refused_author
from shipmill.domain.triage_text import evidence_refs as evidence_refs
from shipmill.domain.triage_text import gated as gated
from shipmill.domain.triage_text import grouped_opportunity as grouped_opportunity
from shipmill.domain.triage_text import grouped_text as grouped_text
from shipmill.domain.triage_text import kept_open_until as kept_open_until
from shipmill.domain.triage_text import node_labels as node_labels
from shipmill.domain.triage_text import owned_upstream as owned_upstream
from shipmill.domain.triage_text import remark_notes as remark_notes
from shipmill.domain.triage_text import replies as replies
from shipmill.domain.triage_text import spec_status_of as spec_status_of
from shipmill.domain.triage_text import triage_verdict as triage_verdict
from shipmill.domain.triage_text import unowned as unowned
from shipmill.domain.triage_text import upgrade_id as upgrade_id
from shipmill.domain.triage_text import upstream_refs as upstream_refs
from shipmill.domain.triage_text import waits_on_decision as waits_on_decision
from shipmill.domain.triage_text import workflow_upgrade as workflow_upgrade
from shipmill.errors import ReleaseError
from shipmill.forge import permission, triage_ahead, triage_answers, triage_facts, triage_reads
from shipmill.forge.graphql_pages import MIN_PAGE as MIN_PAGE
from shipmill.forge.repo_reads import DECIDED_PRS_PAGE as DECIDED_PRS_PAGE
from shipmill.forge.repo_reads import DIRECTION_HISTORY as DIRECTION_HISTORY
from shipmill.forge.repo_reads import PAGE_SIZES as PAGE_SIZES
from shipmill.forge.repo_reads import PR_COMMENTS_PAGE as PR_COMMENTS_PAGE
from shipmill.forge.repo_reads import PR_FILES_PAGE as PR_FILES_PAGE
from shipmill.forge.repo_reads import TAG_NODES as TAG_NODES
from shipmill.forge.repo_reads import TAGS_PAGE as TAGS_PAGE
from shipmill.forge.repo_reads import GitHubRepoReads
from shipmill.forge.triage_answers import gone_only as gone_only
from shipmill.forge.triage_answers import native_refused as native_refused
from shipmill.forge.triage_facts import ReadItems as ReadItems
from shipmill.forge.triage_facts import RelationNodes as RelationNodes
from shipmill.forge.triage_facts import readable_closed as readable_closed
from shipmill.forge.triage_facts import state_facts as state_facts
from shipmill.forge.triage_queries import CHANGED_QUERY as CHANGED_QUERY
from shipmill.forge.triage_queries import COMMENTS_PAGE as COMMENTS_PAGE
from shipmill.forge.triage_queries import DECLINED_QUERY as DECLINED_QUERY
from shipmill.forge.triage_queries import DECLINED_SEARCH as DECLINED_SEARCH
from shipmill.forge.triage_queries import NATIVE_PAGES as NATIVE_PAGES
from shipmill.forge.triage_queries import NATIVE_SCHEMA as NATIVE_SCHEMA
from shipmill.forge.triage_queries import OPEN_PAGE as OPEN_PAGE
from shipmill.forge.triage_queries import QUERY as QUERY
from shipmill.forge.triage_queries import REFS_PAGE as REFS_PAGE
from shipmill.forge.triage_queries import SIZES as SIZES
from shipmill.forge.triage_queries import TEXT_OPEN_PAGE as TEXT_OPEN_PAGE
from shipmill.forge.triage_queries import TEXT_QUERY as TEXT_QUERY
from shipmill.forge.triage_queries import TIMELINE_PAGE as TIMELINE_PAGE
from shipmill.forge.triage_queries import VETOABLE_FIRST as VETOABLE_FIRST
from shipmill.forge.triage_queries import VETOABLE_PAGE as VETOABLE_PAGE
from shipmill.forge.triage_queries import accepted_query as accepted_query
from shipmill.forge.triage_queries import first_query as first_query
from shipmill.forge.triage_queries import numbered_query as numbered_query
from shipmill.forge.triage_queries import numbers_query as numbers_query
from shipmill.forge.triage_queries import open_page as open_page
from shipmill.forge.triage_queries import states_query as states_query
from shipmill.forge.triage_reads import VETO_WINDOW as VETO_WINDOW
from shipmill.forge.triage_reads import gh_thread_read as gh_thread_read
from shipmill.forge.triage_reads import issue_refs as issue_refs
from shipmill.forge.triage_reads import numbered_repository as numbered_repository
from shipmill.forge.triage_reads import planned_refs as planned_refs
from shipmill.forge.triage_reads import read_states as read_states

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
from shipmill.item_rules import RuleReads, RulesFailed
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

LIVE = dt.timedelta(0)  # the max_age of a read this run makes: none is kept between runs
Variables = dict[str, str | int]
# Runs one GraphQL query with its variables and returns the parsed JSON response
Runner = Callable[[str, Variables], dict[str, Any]]
Sizes = dict[str, int]
# Runs one command, such as `shipmill gh --product ... api graphql`, and returns its result
Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]


ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")
# An organization's login in @org/team keeps the sign-up grammar: the shapes GitHub serves past it
# (#2926) are users' logins, which model.LOGIN reads (#2934)
LOGIN_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
USER = model.PERSON  # a role is filled by people, never an App's bot
TEAM = re.compile(r"@" + LOGIN_PATTERN + r"/[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
STABLE = re.compile(r"^v?\d+\.\d+\.\d+$")
KEYWORDS = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
# A PR title's closing keyword outside code spans (#987): the squash commit's subject the title
# becomes, which closes the issue once merged (D-96), as pr_gate.py and shipped.py read it. A body's
# keyword links only by GitHub's closing reference, never its text (spec 160 E5)
TITLE_CLOSER = re.compile(rf"\b{KEYWORDS}:?\s+#(\d+)\b", re.IGNORECASE)
CODE_SPAN = re.compile(r"`+[^`]*`+")


def gh_graphql(query: str, variables: Variables, execute: Execute | None = None) -> dict[str, Any]:
    """The default runner: one ``gh api graphql`` call, run by ``execute`` (default: capture)"""
    try:
        return triage_answers.gh_graphql(query, variables, execute or capture)
    except triage_answers.GhFailed as failed:
        sys.stderr.write(str(failed))
        raise SystemExit(2) from None


# A skill script loads this module by its path under this name: one run in this process finds it
sys.modules.setdefault("shipmill_triage_state", sys.modules[__name__])


def classify_open(*args: Any, now: dt.datetime | None = None, **kwargs: Any) -> tuple[str, str]:
    """`domain.item_rules.classify_open`, at the clock's time when ``now`` names none: `domain` reads
    no clock (spec 166 section 3)"""
    return item_rules.classify_open(*args, now=dt.datetime.now(UTC) if now is None else now, **kwargs)


def fail(message: str) -> NoReturn:
    sys.stderr.write(f"error: {message}\n")
    raise SystemExit(2)


def exiting[**Given, Found](moved: Callable[Given, Found]) -> Callable[Given, Found]:
    """A function `forge` or `domain` holds, as this read's callers know it: what it refuses is one
    `error: <message>` line on stderr and exit 2"""

    @wraps(moved)
    def call(*args: Given.args, **kwargs: Given.kwargs) -> Found:
        with failing():
            return read_or_fail(lambda: moved(*args, **kwargs))

    return call


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time, as item_facts.timestamp reads it; one it refuses fails the read
    (exit 2) with its line"""
    try:
        return item_facts.timestamp(text)
    except ReleaseError as error:
        fail(str(error))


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
    answers = read_or_fail(lambda: GitHubRepoReads(run).decided(repo, moment, max_age=LIVE))
    with failing():
        return item_rules.decided_holds([dict(p) for p in answers], builds, bot_login, moment, maintainers)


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


class StateReads(triage_facts.StateReads):
    """forge.triage_facts.StateReads, through gh_call.run when no run is given"""

    def __init__(self, labelled: frozenset[Ref] = frozenset(), run: Execute | None = None) -> None:
        super().__init__(labelled, run if run is not None else capture)


class Ahead(triage_ahead.Ahead):
    """forge.triage_ahead.Ahead on this run's threads: a worker writes into its run's capture
    (#2879), and a failed GraphQL call ends the run as gh_graphql does"""

    def __init__(self, execute: Execute = capture, workers: int = triage_ahead.AHEAD_WORKERS) -> None:
        super().__init__(execute, thread_output.Pool(max_workers=workers))

    def graphql(self, query: str, variables: Variables) -> dict[str, Any]:
        return gh_graphql(query, variables, self)


def fetch(
    repo: str,
    closed: int,
    stable_pattern: re.Pattern[str] = STABLE,
    run: Runner = gh_graphql,
    now: dt.datetime | None = None,
    labels: Sequence[str] = (),
    ahead: triage_ahead.Ahead | None = None,
    numbers: Sequence[int] | None = None,
    more: Context | None = None,
    by_number: bool = False,
) -> dict[str, Any]:
    """`forge.triage_reads.fetch`, its note on stderr, and what it refuses as this read's fail"""
    return exiting(triage_reads.fetch)(
        repo,
        closed,
        lambda name: stable_pattern.match(name) is not None,
        run,
        now=now,
        labels=labels,
        ahead=ahead,
        numbers=numbers,
        more=more,
        by_number=by_number,
        say=sys.stderr.write,
    )


def product_states(
    refs: list[Ref], home: str, gh: Sequence[str], execute: Execute
) -> tuple[dict[Ref, str], dict[Ref, str]]:
    """`forge.triage_reads.product_states`, its notes on stderr"""
    return triage_reads.product_states(refs, home, gh, execute, sys.stderr.write)


def expedite_outcomes(
    repo: str, issues: list[dict[str, Any]], bot_login: str | None, run: Runner = gh_graphql
) -> frozenset[int]:
    """`forge.triage_reads.expedite_outcomes`, and what it refuses as this read's fail"""
    return exiting(triage_reads.expedite_outcomes)(repo, issues, bot_login, run)


def latest_stable(tags: list[dict[str, Any]], pattern: re.Pattern[str] = STABLE) -> tuple[dt.datetime, str] | None:
    """`domain.triage_context.latest_stable`, a stable tag being one ``pattern`` matches"""
    return exiting(triage_context.latest_stable)(tags, lambda name: pattern.match(name) is not None)


def relation_states(issue: dict[str, Any]) -> dict[model.ItemRef, tuple[str, str | None]]:
    """#2921: each item the forge relates to the issue (blocked by, sub-issue) with its state as
    ref_state reads it and when it closed, as the issue's read gave them: holds_facts' states"""
    native = native_holds(issue).items()
    return {model.ItemRef(f"{o}/{n}", k): (state, closed) for (o, n, k), (_, state, closed) in native}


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


def direction_ids(text: str) -> DirectionRecord:
    """`shipmill product show --json`'s goals and non-goal ids, as the rules read its record
    (item_rules.direction_record); one they refuse fails the read, exit 2"""
    with failing():
        return direction_record(json_record(text))


def json_record(text: str) -> dict[str, object]:
    """The record `shipmill product show --json` printed"""
    try:
        record = json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"shipmill product show printed no JSON: {exc}")
    if not isinstance(record, dict):
        fail("shipmill product show --json printed no object")
    return record


class DirectionIds(RuleDirectionIds):
    """The direction's goal and non-goal ids (spec 111) from the text ``read`` (product_show) gives,
    read the first time a verdict names one and never again in the run"""

    def __init__(self, read: Callable[[], str]) -> None:
        super().__init__(lambda: direction_ids(read()))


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
    nodes = read_or_fail(lambda: triage_reads.declined(run, repo))
    with failing():
        return closed_rules.declined_rows(nodes, bot_login, direction, trusted_only)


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


def readable_facts(
    issue: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> model.ItemFacts | None:
    """`forge.triage_facts.readable_facts`, with the `marker` its old callers pass and it never read"""
    return triage_facts.readable_facts(issue, repo, bot_login)


def closed_facts(
    issue: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> model.ItemFacts:
    """`forge.triage_facts.closed_facts`, with the `marker` its old callers pass and it never read"""
    return exiting(triage_facts.closed_facts)(issue, repo, bot_login)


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


# `domain.closed_rules.classify_closed`, and what it refuses as this read's fail
classify_closed = exiting(closed_rules.classify_closed)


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
    """`domain.closed_rules.closed_rows`, each recent closed issue with its facts when ``repo`` is
    given and the model takes them (#2921)"""
    recent = data["closed"]["nodes"][:closed]
    facts = None if repo is None else [triage_facts.readable_closed(i, repo, bot_login) for i in recent]
    with failing():
        return closed_rules.closed_rows(data, closed, hold, incident, bot_login, maintainers, facts, trusted_only)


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


def grouped_in(issues: list[dict[str, Any]], repo: tuple[str, str]) -> dict[int, list[int]]:
    """#1643: each number the Evidence section of an open opportunity issue (labelled
    opportunity) names, as #N, owner/name#N of the repo, or its URL, with the opportunities
    naming it, ascending; an opportunity never groups itself. From the bodies the first query
    already reads"""
    return groups_of({int(issue["number"]): grouped_text(issue, repo) for issue in issues})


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


def run_flags(args: argparse.Namespace) -> list[str]:
    """The flags a reading depends on, in the order shipmill gate's StateRead.flags() writes
    them and watch_state.py's state_flags reads them: each --role, --trusted-only, --bot-login"""
    roles = [item for role in args.role or [] for item in ("--role", role)]
    trusted = ["--trusted-only"] if args.trusted_only else []
    bot = [] if args.bot_login is None else ["--bot-login", args.bot_login]
    return roles + trusted + bot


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
    return data, stored_of(data)


class Patch(PatchRead):
    """domain.triage_patch.Patch over the snapshot.json at ``path``, written to a temporary file and
    moved into place, as the gate writes it"""

    def __init__(self, path: Path, *read: Any) -> None:
        self.path = path
        super().__init__(self.replace, *read)

    def replace(self, data: dict[str, Any]) -> None:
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
    stable_tag: Callable[[str], bool],
    direction: item_rules.DirectionHistoryReads | None,
    now: dt.datetime,
    maintainers: frozenset[str] = frozenset(),
) -> Patch:
    """S-103-17, S-103-20: what a --patch read reads. With a triage read with this run's flags,
    one query reads the inputs and what changed since its last read; else one reads the inputs
    alone. The read is patched when that triage was read in full under RECONCILE ago, with the
    same inputs, and no more changed than one query reads. S-165-14: the same query asks the
    kept held self-found readings' `+1` reactions, and each one a maintainer (of ``maintainers``)
    accepted is read again with the issues that changed"""
    data, stored = load_stored(path)
    flags = run_flags(args)
    usable = stored if stored is not None and stored.flags == flags else None
    held = [] if usable is None else held_self_found(usable, args.self_found_since)
    since = None if usable is None else usable.read - PATCH_OVERLAP
    answer = read_or_fail(lambda: triage_reads.patch_inputs(run, args.repo, since, held, stable_tag))
    newest = None if direction is None else direction.newest()
    given = Given(
        args.role or [],
        args.home,
        args.marker,
        args.postponed_label,
        args.stable_tag_regex,
        args.parked_days,
        args.self_found_since,
    )
    inputs = inputs_of(answer, stable_tag, given, None if newest is None else newest[1])
    folded = {n: node for n in held if isinstance(node := answer.get(f"a{n}"), dict)}
    reread: set[int] | None = None
    closed: set[int] = set()
    if usable is not None and since is not None and usable.inputs == inputs:
        changed = changed_of(answer, since)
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
# reads a reader hands in (RuleAnswers: tags, decided spec pull requests, the direction)


@dataclass(frozen=True)
class Releases:
    """#2924: RuleAnswers over what a read already holds: the run's own reads, or a test's"""

    tag: tuple[dt.datetime, str] | None = None
    reader: item_rules.RevisitReads | None = None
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

    def revisits(self, repo: str) -> item_rules.RevisitReads | None:
        return self.reader

    def decided(self, repo: str, now: dt.datetime) -> Sequence[dict[str, Any]]:
        return self.pulls

    def direction(self, repo: str) -> DirectionIds | None:
        return self.ids


class LiveWork:
    """Spec 165: item_rules.WorkReads from GitHub, each spec file and plan read once"""

    def __init__(self, run: Runner = gh_graphql) -> None:
        self.run = run
        self._specs: dict[tuple[str, str], str | None] = {}
        self._plans: dict[tuple[str, int], str | None] = {}

    def spec_status(self, repo: str, path: str) -> str | None:
        """Spec 165: the status line of the spec file at path on repo's default branch; None for
        none or no such file"""
        key = (repo.casefold(), path)
        if key not in self._specs:
            text = read_or_fail(lambda: triage_reads.spec_text(self.run, repo, path))
            self._specs[key] = None if text is None else spec_status_of(text)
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


def repo_reads(
    run: Runner = gh_graphql,
    execute: Execute = capture,
    direction: Callable[[], str] | None = None,
    viewer: Callable[[], str] | None = None,
) -> GitHubRepoReads:
    """S-169-15: the live repo reads through this read's runners. The direction is ``direction``'s
    `product show --json` record, or product_show's uvx run in the current folder (#3096)"""
    return GitHubRepoReads(run, loud(execute), lambda: json_record((direction or product_show(execute))()), viewer)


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
    reads: RepoReads | None = None,
    max_age: dt.timedelta = LIVE,
) -> TriageRules:
    """#2924: this version's model.Rules for a reader of facts such as `items show`, set as the
    triage read is: by ``setup`` (#3114: a Setup its caller built from typed values, read as it
    is, with no flag parsed; or the triage read's flags, which setup_of parses), the gate's
    retry_hours, and RuleReads in the checkout ``top``: the tags, decided pull requests and
    direction it reads only when an issue needs them, live through ``run`` and ``execute``, or
    through ``reads``, none older than ``max_age`` (a reader of the item cache passes
    store.answers.KeptRepoReads, so a warm one reads no GitHub, #2939, D-196), a stable tag
    being one ``pattern`` matches (or the flags' --stable-tag-regex).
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
    steered = (top / "docs" / "product.md").is_file()
    answers = RuleReads(
        reads or repo_reads(run, execute, direction),
        LiveWork(run),
        lambda name: pattern.match(name) is not None,
        steered,
        max_age,
    )
    return TriageRules(setup, answers, retry, land)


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


def loud(execute: Execute) -> Execute:
    """execute, with a failed command's stderr written as it came, above this read's own line"""

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        proc = execute(cmd)
        if proc.returncode == 0:
            return proc
        sys.stderr.write(proc.stderr)
        return subprocess.CompletedProcess(cmd, proc.returncode, proc.stdout, "")

    return run


def read_or_fail[Found](read: Callable[[], Found]) -> Found:
    """A repo read forge makes, whose refusal fails this read: `error: <message>`, exit 2"""
    try:
        return read()
    except ReleaseError as error:
        fail(str(error))


@contextlib.contextmanager
def failing() -> Iterator[None]:
    """#3114: the item rules' refusal (item_rules.RulesFailed) as this read's fail: `error:
    <message>` on stderr and exit 2, as when the rules lived here and called fail themselves"""
    try:
        yield
    except RulesFailed as failed:
        fail(str(failed))


def open_states(read: OpenRead, opportunities: Mapping[int, Ref | None], here: Path) -> States:
    """The state of each item the open issues' holds name, and of each grouped request's opportunity
    not read open here (#2054), in one query through an ItemSource (#2923, S-158-6). The forge's
    relations came with their states, so only the others are asked for"""
    open_numbers = {issue["number"] for issue in read.issues}
    outcomes = frozenset(r for r in opportunities.values() if r is not None and r[2] not in open_numbers)
    holds = read.native()
    native = {r: s for r, (_, s, _) in holds.items()}
    states, closes, issues, planned = upstream_facts(
        (read.named() - set(native)) | outcomes, outcomes, StateReads(outcomes)
    )
    # A component reads again, with the read token, the holds on other repos' items plain gh
    # couldn't (spec 065); without --home, or in the home, no `shipmill gh` runs
    home = read.setup.home
    unread = product_reads(states, read.repo, home)
    if home is not None and unread:
        gh, execute = product_gh(here.resolve())
        product_read, read_closes = product_states(unread, home, gh, execute)
        states.update(product_read)
        closes.update(read_closes)
    # with each one's close time too: a person's hand-off is dated against it
    closes.update({r: c for r, (_, _, c) in holds.items() if c is not None})
    return States({**states, **native}, closes, issues | frozenset(native), planned)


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
        default=closed_rules.INCIDENT_LABEL,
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

    def stable_tag(tag: str) -> bool:
        return stable_pattern.match(tag) is not None

    # Spec 111: a checkout with the direction reads a postpone's direction paths by time, the
    # ids a verdict names against the direction itself, and the closed requests declined on one
    steered = (here / "docs" / "product.md").is_file()
    reads = triage_reads.RunReads(ahead.graphql, loud(ahead))
    revisits = item_rules.RepoRevisits(args.repo, reads, stable_tag, steered, LIVE)
    # Spec 103, Part 3: with --patch, the open issues that changed since the readings it keeps
    # are read by number, with the ones their readings read whole beside them; --parked-days
    # is counted back from now too (spec 092)
    now = dt.datetime.now(UTC)
    # S-165-14: a held self-found issue a maintainer's +1 accepted is read again, its +1 asked in the changed query
    maintainers = maintainers_of(roles)
    patch = (
        None
        if args.patch is None
        else begin_patch(args.patch, args, ahead.graphql, stable_tag, revisits.direction, now, maintainers)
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
    reads.first = data["tags"]
    issues: list[dict[str, Any]] = data["open"]["nodes"]
    ids = DirectionIds(product_show()) if steered else None
    # a --label run reads only the open issues carrying one, so no closed request's search
    declines = steered and not args.label
    if declines:  # declined_rows' one search, started early (#1469)
        ahead.start_graphql(DECLINED_QUERY, {"q": DECLINED_SEARCH.format(repo=args.repo)})
    # the issues whose readings print: every open one, or those a patched read reads again
    printed = [i for i in issues if numbers is None or i["number"] in set(numbers)]
    # S-165-5, S-165-8: the self-found candidates' +1 reactions and what they block, in a query of their
    # own; S-165-14: none for one the patched read's changed query already gave all the rule needs, its
    # +1s, where a maintainer's frees it or the forge reads no blocking
    folded = {} if patch is None else patch.accepted
    with_accepted(issues, folded)
    candidates = self_found_candidates(issues, args.bot_login, args.self_found_since)
    if candidates:
        forge_native = all(f in i for i in issues for f in NATIVE_SCHEMA)
        asked = [
            n
            for n in candidates
            if n not in folded or (forge_native and not accepted_by_maintainer(folded[n], maintainers, args.bot_login))
        ]
        if asked:
            with_accepted(
                issues,
                read_or_fail(lambda: triage_reads.accepted_reads(ahead.graphql, (owner, name), asked, forge_native)),
            )
    if not args.no_cache:  # Spec 158: the facts of each issue this run read in full, for the item cache
        record_facts(printed, (owner, name), args.marker, now, args.bot_login, here)
    facts_of = {i["number"]: triage_facts.readable_facts(i, (owner, name), args.bot_login) for i in issues}
    # #3092: a comment whose author or id the model refuses refused its issue's facts above, which
    # holds the issue UNREAD (prose_held); the text its readers fall back on leaves the comment out
    for issue in issues:
        drop_refused(issue)
    # #2287: the compares and older tags the postponed issues' lines need, before the rules ask
    triage_ahead.RevisitsAhead(ahead, args.repo, data["tags"], stable_tag, steered).start(
        printed, args.postponed_label, args.bot_login, history_read=patch is not None
    )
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
    read = OpenRead(
        (owner, name),
        issues,
        facts_of,
        # #2923, S-158-6: the read's cross-issue context reads each item's facts through this source
        triage_facts.ReadItems(issues, facts_of, (owner, name), now),
        lambda issue: triage_facts.RelationNodes(issue, now),
        setup,
        now,
    )
    builds = read.builds()
    if any(builds.values()):
        # spec_holds' first call, made only when an open issue is a build issue
        ahead.start_graphql(DECIDED_PRS_PAGE, {"owner": owner, "name": name, "size": PAGE_SIZES[DECIDED_PRS_PAGE]})
    opportunities = read.opportunities()
    found = open_states(read, opportunities, here)
    for issue in issues:
        if facts_of[issue["number"]] is None:
            sys.stderr.write(f"#{issue['number']}: its facts are refused, its gate reads its text\n")
    gates = {issue["number"]: read.gate_of(issue, maintainers) for issue in issues}
    # #3092: an issue whose own author the model refuses was gated by that login above; the
    # text its readers fall back on from here on leaves the author out
    for issue in issues:
        drop_refused_author(issue)
    # Spec 067: the build issues of a spec approved at notify wait out its veto window
    vetoes = spec_holds(args.repo, builds, args.bot_login, now, ahead.graphql, maintainers)
    repo_facts = RepoFacts(revisits.stable(), revisits, ids, LiveWork(ahead.graphql))
    opened = OpenRules(read, gates, found, repo_facts, vetoes, opportunities).rows(printed, keep=patch is not None)
    rows, bases, flight = opened.rows, opened.bases, opened.flight
    if patch is not None:  # every open issue's reading, the kept ones' beside those read now
        rows = patch.rows(opened.kept, sys.stderr.write)
        bases = patch.bases
        flight = patch.flight
    rows = with_stacks(rows, bases, (owner, name))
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
        if args.json:
            print(json.dumps(printed_json(r, roles, args.wip is not None and r["number"] in flight), sort_keys=True))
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
        room = wip_room(rows, args.wip, frozenset(opened.people | unflown), frozenset(opened.busy | flight), expedite)
        if args.json:
            print(json.dumps(room, sort_keys=True))
        else:
            ready = " ".join(f"#{n}" for n in room["ready"]) or "none"
            print(f"WIP {room['wip']}: {room['in_progress']} in progress, room for {room['room']}; ready: {ready}")
    return 1 if any(r["state"] in ACTION for r in rows) else 0
