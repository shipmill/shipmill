"""`shipmill state triage` (specs 016, 127 and 169): a repo's issues, each in the state triage reads it
in, with the state's tier, place, holder and step from the state table, which --states gives with no
repo and no GitHub read. A WITH_PERSON row assigned to one of the --role maintainer= fillers (its
assignees or teams) is held by maintainer, not people (S-094-4, computed here alone, #2485).

An open issue carrying a decision note (spec 144: a comment whose first line is
<!-- shipmill:decision-note -->, by an OWNER, MEMBER, or COLLABORATOR or the --bot-login, in
`shipmill decision note`'s form) has `decided` on its row, the newest note's by, choice,
until (null without one), and at. The state is as it reads without it: whether the condition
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
                   comment is refused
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
                   lead, else its serves) is a goal `shipmill product show --local`
                   lists no more, "serves G-n, which the direction no longer lists", or
                   lists with state "dropped", "serves G-n, which the direction records as
                   dropped" (a met goal changes nothing); or it is a won't fix whose
                   hits is a non-goal it lists no more, "hits N-n, which the
                   direction no longer lists". Product intake's own verdict, plan or
                   opportunity, isn't read so.
                   The direction is read from the checkout, once per run, only when such a
                   verdict names an id; one that isn't well formed is refused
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
                   Its row carries "verdict", the word of its newest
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
                   issue reads TRIAGED. A TRIAGED row that would read so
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
maintainer is refused). A role no flag gives resolves to maintainer's fillers, and several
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
                   merges; its row has no "assignees" or "teams"
After that and OFF_MILESTONE, it reads NO_ASSIGNEE (without --role) or ASSIGN_DUE (with it), else
HOLD_UNLINKED, CYCLE, SPEC_REFUSED, BLOCKED, REVISIT, or POSTPONED as any issue
would, else, with every hold closed, one of:
  NO_ASSIGNEE      without --role flags, a person's item with no assignee: read again
                   with the flags `shipmill roles --flags` prints. With them, never read
  ASSIGN_DUE       with --role flags, a person's item with no assignee whose roles
                   resolve to at least one user, read while it is still held: assign
                   them. Its note is "assign @a @b (role:infra)", plus "role:<name>
                   undefined" for each role no flag gives; its row has an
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
                   Its row has an "assignees" list of the logins it waits
                   on too, and without --role flags no other state's row has one. With
                   them, its row and HANDOFF_DUE's carry "assignees" (empty for a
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
                   on @login since <date>", then the progress and its holds; its
                   row's "assignees" is that login alone, and it has no "teams"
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
                   read takes no label from the config: pass [operate]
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
                   (S-160-21); its row carries "closed": true.
                   An upstream report, and with --trusted-only one whose
                   author an open issue's UNTRUSTED would name, reads as if unlabelled

For each closed issue labelled decided and updated in the last 14 days (a veto comment
updates it), read in the first query and paged past 50:
  VETOED           it holds an unanswered trusted veto, as an open issue's VETOED reads it,
                   or a trusted person's comment after its decided marker that no reading
                   covers yet (spec 160 section 1, noted "closed, @<login>'s comment unread,
                   maybe a veto"): no UNREAD reads a closed issue, so a session reads it;
                   its row carries "closed": true. Such an issue reads
                   nothing else, SUSPECT_CLOSE and VERIFY_CLOSED included, and one without
                   such a veto reports nothing here. A closed issue that reads
                   NEEDS_DECISION or DECIDED above reads that, not VETOED

When the checkout has docs/product.md (spec 111), for each closed issue found by one
search per run, repo:<owner/repo> is:issue is:closed reason:"not planned" "it hits", of at
most 100 issues:
  DECLINE_RECHECK  closed as not planned, and its newest triage comment by an OWNER, MEMBER,
                   or COLLABORATOR or the --bot-login (D-16) is a won't fix whose verdict
                   hits N-n, a non-goal the direction (read as REVISIT reads it) no
                   longer lists, noted "N-n is no longer a non-goal": reopen it and triage it
                   again. With --trusted-only, one opened by anyone else reads nothing (D-16);
                   a closed issue VETOED reads nothing else. Without docs/product.md, or
                   with --label (a read of the open issues carrying one), no search runs

An open direction issue's row (spec 034: labelled shipmill-direction, written
by shipmill (the agent marker; its direction pair, or none in a legacy one, spec 160), opened by
an OWNER, MEMBER, or COLLABORATOR or the --bot-login) carries "direction": true, whatever its
state, so github-ship-watch keeps it out of its issue rows without reading it again.

An open issue whose body names a spec file, docs/specs/NNN-<slug>.md (a link
to it included), carries "specs", those paths in the order the body names them, each once,
whatever its state: github-ship-watch's SPEC_UNSPLIT reads it as following the spec (spec
053) without reading the issue again. A row without such a path has no "specs".

An open issue that is a sub-issue of an open issue carries "parent", that
issue as owner/repo#N, in any repo and whatever the child's own state, from the parent field the first
query reads (spec 094: shipmill queue's record); a row without an open parent, or read on
a forge without sub-issues, has no "parent".

A candidate for build work (spec 130, S-130-11: an open issue that reads NEEDS_PR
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

With --wip N (a work-in-progress limit, such as the config's [agents] wip), "room"
says how many issues are IN_PROGRESS, AGENT_DRAFT, or AGENT_DRAFT_HELD (counting an
OFF_MILESTONE one with an open PR), the room left under N, and the issues
ready to start (NEEDS_PR or UNBLOCKED), oldest first, and each issue it
counts in progress has "in_flight": true on its row (spec 130, S-130-9).
A person's item never counts as in progress or ready: the limit is on agents' work. The
issues of an expedite outcome (spec 070: an open opportunity labelled planned and expedite,
the expedite label added by a person and no fixed-date label a person added beside it, and
each open issue whose sub-issue parent it is) come first among the ready ones, and count in
progress like any other; their label events are read in one more query, only when an open
issue carries opportunity, planned, and expedite.

--bot-login names the login shipmill's sessions write as (an App's <slug>[bot]). --home
names the product's home repo, the config's [product] home, as owner/name (letters, digits,
".", "-", or "_" on each side; anything else is refused). It words UPSTREAM's note, and in a
component (a repo other than the home) it reads the product's other repos (spec 065, D-84):
each hold on an item of another repo that plain gh read no state for is read again through
`shipmill gh --product <repo> api graphql`, run as `uvx shipmill==<the plugin's version>`
(spec 031), one call per owner, its repo the home for the home's owner, else that owner's
first repo among the holds. A hold read so reads as any other: BLOCKED while open, UNBLOCKED
once closed (:not_planned for one closed as not planned). A read that fails (a non-zero exit
without a GraphQL answer, or no node for the item) leaves the hold :unknown, counted as open,
with one of "notes"; when such a hold still open is on an item of the home, BLOCKED's note
ends " | the coordinator's hold on the home OWNER/NAME: waits for the coordinator, ask
nobody" (D-60, #773): the session leaves the item and asks nobody, and the state stays
BLOCKED. Without --home, or with --home naming the repo itself, no `shipmill gh` runs. No
uvx, or a broken plugin.json, when a read is due is refused.

--patch FILE (spec 103, Part 3; never with --label) is the gate's tier 6
read: FILE is its snapshot.json, whose "triage" keeps each open issue's reading by number (its
row, "links": the repo's numbers the reading depends on, "due": when the clock alone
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
patched read would have kept with its own and says
`tier 6 patch drift: #<N> <patched state> != <read state>` in "notes" for each that differs.
Either way the rows are a full read's, and FILE keeps the readings, its other keys
staying only when they were read with the same flags.

The exit code is 1 when any row's state is one a walk tier hands (the --states table gives its tier;
CHECK_FAILED too, spec 042), else 0; 2 on bad input (an issue with more than 100 labels) or a gh
failure, as a refusal. The read pages past 20 open issues and an issue's 50 comments, 50
cross-references, 50 blocking issues, or 50 sub-issues, and back through tags to the newest stable
one, with one query when nothing is capped. A page GitHub rejects for its resource limits is asked
again at half the size, down to 10 items; one rejected at 10 fails. When GitHub's schema has no
blockedBy, subIssues, or parent (an undefinedField error naming one, such as a GitHub Enterprise
Server without issue dependencies), it classifies on the text holds alone, with no OFF_MILESTONE or
parent-closed STALE_HANDOFF, and says "note: native relations unavailable: <first error line>" in
"notes"; any other gh error, one on an issue's relations too, is refused. Needs the gh CLI,
authenticated"""

import argparse
import datetime as dt
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items import closed_rules, item_rules, triage_context
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_rules import (
    MAX_PARKED_DAYS,
    STATES,
    DirectionIds,
    DirectionRecord,
    RulesFailed,
    Setup,
    StateRow,
    maintainers_of,
)
from shipmill.domain.items.item_text import Ref
from shipmill.domain.items.triage_patch import (
    PATCH_OVERLAP,
    Given,
    Patch,
    changed_of,
    context_of,
    held_self_found,
    inputs_of,
    plan_reread,
)
from shipmill.domain.items.triage_rows import (
    ACTION,
    IN_FLIGHT,
    ORDER,
    OpenRead,
    OpenRows,
    OpenRules,
    RepoFacts,
    States,
    printed_json,
    wip_room,
    with_stacks,
)
from shipmill.domain.items.triage_text import drop_refused, drop_refused_author
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_call, permission, pinned_cli, triage_ahead, triage_facts, triage_reads
from shipmill.forge.repo_reads import DECIDED_PRS_PAGE, PAGE_SIZES, Execute, GitHubRepoReads
from shipmill.forge.triage_queries import DECLINED_QUERY, DECLINED_SEARCH, NATIVE_SCHEMA
from shipmill.forge.work_reads import LiveWork
from shipmill.policy import role_table
from shipmill.policy.agents import ProductConfig
from shipmill.policy.direction import GoalForm, Section
from shipmill.store import cache, checkout, triage_snapshot
from shipmill.store.files import state_folder

NAME = "state triage"
HELP = "a repo's issues, each with the state triage reads it in and who takes its next step"

LIVE = dt.timedelta(0)
"""The max_age of a read this run makes: none is kept between runs"""

STABLE = r"^v?\d+\.\d+\.\d+$"
"""The tags that count as stable releases, unless --stable-tag-regex says otherwise"""


@dataclass(frozen=True, slots=True)
class TriageRow:
    """One issue as triage reads it: its state with the state's tier, place, holder and step (spec
    127), and what the state or the issue adds, each null, or false for a flag, where it doesn't
    apply. An empty list is an answer: `assignees` empty is a hand-off to nobody yet"""

    number: int
    state: str
    title: str
    note: str
    tier: int | None
    place: int | None
    holder: str
    step: str | None
    start: Mapping[str, object] | None = None
    verdict: str | None = None
    proposal: bool = False
    grouped: tuple[int, ...] | None = None
    parked: str | None = None
    direction: bool = False
    decided: Mapping[str, object] | None = None
    parent: str | None = None
    specs: tuple[str, ...] | None = None
    assignees: tuple[str, ...] | None = None
    assign: tuple[str, ...] | None = None
    teams: tuple[str, ...] | None = None
    closed: bool = False
    in_flight: bool = False

    @classmethod
    def of(cls, row: Mapping[str, Any]) -> TriageRow:
        """The row of a rule's line; a key no field holds is a TypeError"""
        given: dict[str, Any] = {k: tuple(v) if isinstance(v, list) else v for k, v in row.items()}
        return cls(**given)


ALWAYS = frozenset(("number", "state", "title", "note", "tier", "place", "holder", "step"))
"""The fields every row has, null or not"""

OPTIONAL = tuple(f.name for f in fields(TriageRow) if f.name not in ALWAYS)
"""The fields a row leaves null, or false, where they don't apply"""


@dataclass(frozen=True, slots=True)
class Room:
    """With --wip: the limit, how many issues are in progress, the room left, and the issues ready to
    start in the order to start them"""

    wip: int
    in_progress: int
    room: int
    ready: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Triage(ops.Result):
    """The repo's rows in the order their states are handed, whether any needs action, the room under
    --wip, and what the read couldn't read or found beside the rows"""

    repo: str
    action: bool
    rows: tuple[TriageRow, ...]
    room: Room | None
    notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StateTable(ops.Result):
    """--states: the state table (spec 127)"""

    rows: tuple[StateRow, ...]


@dataclass(frozen=True, slots=True)
class Asked:
    """What one triage read is asked: the repo, the rules' setup, and which issues it reads. `roles`
    are the --role flags as given, which a patched read's file keeps"""

    repo: str
    setup: Setup
    stable: re.Pattern[str]
    roles: tuple[str, ...] = ()
    hold_label: str = "release-blocker"
    incident_label: str = closed_rules.INCIDENT_LABEL
    closed: int = 20
    wip: int | None = None
    labels: tuple[str, ...] = ()
    patch: Path | None = None
    by_number: bool = False
    keep_facts: bool = True

    @property
    def pair(self) -> tuple[str, str]:
        owner, _, name = self.repo.partition("/")
        return owner, name

    @property
    def maintainers(self) -> frozenset[str]:
        return maintainers_of(self.setup.roles)

    def stable_tag(self, tag: str) -> bool:
        return self.stable.match(tag) is not None

    def flags(self) -> list[str]:
        """The flags a reading depends on, in the order the gate's StateRead.flags() writes them and
        the watch's state_flags reads them: each --role, --trusted-only, --bot-login"""
        roles = [item for role in self.roles for item in ("--role", role)]
        trusted = ["--trusted-only"] if self.setup.trusted_only else []
        bot = [] if self.setup.bot_login is None else ["--bot-login", self.setup.bot_login]
        return roles + trusted + bot

    def given(self) -> Given:
        setup = self.setup
        return Given(
            self.roles,
            setup.home,
            setup.marker,
            setup.postponed,
            self.stable.pattern,
            setup.parked_days,
            setup.self_found_since,
        )


class Run:
    """One triage read of a repo: its calls, started ahead on threads (#1469) and read in order, the
    checkout at `root`, and the notes it gathers"""

    def __init__(
        self,
        asked: Asked,
        root: Path,
        now: dt.datetime,
        ahead: triage_ahead.Ahead,
    ) -> None:
        self.asked, self.root, self.now, self.ahead = asked, root, now, ahead
        self.notes: list[str] = []
        # Spec 111: a checkout with the direction reads a postpone's direction paths by time, the
        # ids a verdict names against the direction itself, and the closed requests declined on one
        self.steered = (root / "docs" / "product.md").is_file()
        self.ids = DirectionIds(self.direction) if self.steered else None
        self.reads = triage_reads.RunReads(ahead.graphql, ahead)
        self.revisits = item_rules.RepoRevisits(asked.repo, self.reads, asked.stable_tag, self.steered, LIVE)

    def say(self, text: str) -> None:
        """One note of the result: a line with no end of its own"""
        self.notes.append(text.rstrip("\n"))

    def direction(self) -> DirectionRecord:
        """The checkout's own goals, each id with its state, and its non-goal ids: a component reads
        only its own (spec 071). The working tree's docs/product.md, its serves lines placed by the
        [product] beside it, whatever --config names: the two change together"""
        found = checkout.own_direction(self.root, lambda: ProductConfig.load(self.root))
        goals = {
            str(goal.id): goal.form.end.state if isinstance(goal.form, GoalForm) and goal.form.end else None
            for goal in found.goals
        }
        return goals, frozenset(str(item.id) for item in found.items(Section.NON_GOALS))

    def begin_patch(self, path: Path) -> Patch:
        """S-103-17, S-103-20: what a --patch read reads. With a triage read with this run's flags,
        one query reads the inputs and what changed since its last read; else one reads the inputs
        alone. The read is patched when that triage was read in full under RECONCILE ago, with the
        same inputs, and no more changed than one query reads. S-165-14: the same query asks the
        kept held self-found readings' `+1` reactions, and each one a maintainer accepted is read
        again with the issues that changed"""
        asked, now = self.asked, self.now
        data, stored = triage_snapshot.load(path)
        flags = asked.flags()
        usable = stored if stored is not None and stored.flags == flags else None
        held = [] if usable is None else held_self_found(usable, asked.setup.self_found_since)
        since = None if usable is None else usable.read - PATCH_OVERLAP
        answer = triage_reads.patch_inputs(self.ahead.graphql, asked.repo, since, held, asked.stable_tag)
        history = self.revisits.direction
        newest = None if history is None else history.newest()
        inputs = inputs_of(answer, asked.stable_tag, asked.given(), None if newest is None else newest[1])
        folded = {n: node for n in held if isinstance(node := answer.get(f"a{n}"), dict)}
        reread: set[int] | None = None
        closed: set[int] = set()
        if usable is not None and since is not None and usable.inputs == inputs:
            changed = changed_of(answer, since)
            if changed is not None:
                reread, closed = plan_reread(usable, changed, now)
                reread.update(n for n, node in folded.items() if n not in closed and self.accepted(node))
        return Patch(
            lambda kept: triage_snapshot.replace(path, kept),
            data,
            usable,
            flags,
            inputs,
            reread,
            closed,
            now,
            folded,
        )

    def accepted(self, node: Mapping[str, Any]) -> bool:
        """Whether a maintainer's +1 accepts the self-found issue whose reactions node holds"""
        return triage_context.accepted_by_maintainer(node, self.asked.maintainers, self.asked.setup.bot_login)

    def fetch(self, patch: Patch | None) -> dict[str, Any]:
        """The read's issues: every open one, or with a patched read those it reads again with the
        ones their readings read whole beside them; the recently closed ones; and the tags"""
        asked = self.asked
        numbers = None if patch is None else patch.numbers()
        more = None
        if patch is not None and patch.stored is not None and numbers is not None:
            more = context_of(patch.stored, set(numbers), patch.closed, asked.pair, asked.setup.bot_login)
        data = triage_reads.fetch(
            asked.repo,
            max(asked.closed, 1),
            asked.stable_tag,
            self.ahead.graphql,
            now=self.now,
            labels=asked.labels,
            ahead=self.ahead,
            numbers=numbers,
            more=more,
            by_number=asked.by_number,
            say=self.say,
        )
        self.reads.first = data["tags"]
        return data

    def accept_self_found(self, issues: Sequence[dict[str, Any]], patch: Patch | None) -> None:
        """S-165-5, S-165-8: the self-found candidates' +1 reactions and what they block, in a query
        of their own; S-165-14: none for one the patched read's changed query already gave all the
        rule needs, its +1s, where a maintainer's frees it or the forge reads no blocking"""
        asked = self.asked
        folded: Mapping[int, Mapping[str, Any]] = {} if patch is None else patch.accepted
        triage_context.with_accepted(issues, folded)
        native = all(f in i for i in issues for f in NATIVE_SCHEMA)
        wanted = [
            n
            for n in triage_context.self_found_candidates(issues, asked.setup.bot_login, asked.setup.self_found_since)
            if n not in folded or (native and not self.accepted(folded[n]))
        ]
        if wanted:
            triage_context.with_accepted(
                issues, triage_reads.accepted_reads(self.ahead.graphql, asked.pair, wanted, native)
            )

    def keep_facts(self, issues: Sequence[dict[str, Any]], facts_of: Mapping[int, ItemFacts | None]) -> None:
        """Spec 158: the facts of each issue read in full (its native relations read too) written to
        the item cache of the checkout; outside a clone there is none, and a cache that can't be
        written is a note"""
        folder = state_folder(self.root)
        if folder is None:
            return
        whole: list[ItemFacts] = []
        refused: list[ItemRef] = []  # #2915: an earlier read's row of each is dropped, never served stale
        for issue in issues:
            if not all(field in issue for field in NATIVE_SCHEMA):
                continue
            facts = facts_of[issue["number"]]
            if facts is None:
                refused.append(ItemRef(self.asked.repo, int(issue["number"])))
            else:
                whole.append(facts)
        # S-158-31: the login it extracted with
        why = cache.record(folder, whole, self.now, refused, login=self.asked.setup.bot_login)
        if why is not None:
            self.say(f"item cache: read-only: {why}")

    def open_states(self, read: OpenRead, opportunities: Mapping[int, Ref | None]) -> States:
        """The state of each item the open issues' holds name, and of each grouped request's
        opportunity not read open here (#2054), in one query through an ItemSource (#2923, S-158-6).
        The forge's relations came with their states, so only the others are asked for"""
        open_numbers = {issue["number"] for issue in read.issues}
        outcomes = frozenset(r for r in opportunities.values() if r is not None and r[2] not in open_numbers)
        holds = read.native()
        native = {r: s for r, (_, s, _) in holds.items()}
        states, closes, issues, planned = triage_context.upstream_facts(
            (read.named() - set(native)) | outcomes, outcomes, triage_facts.StateReads(outcomes, gh_call.run)
        )
        # A component reads again, with the read token, the holds on other repos' items plain gh
        # couldn't (spec 065); without --home, or in the home, no `shipmill gh` runs
        home = read.setup.home
        unread = triage_context.product_reads(states, read.repo, home)
        if home is not None and unread:
            again, read_closes = triage_reads.product_states(unread, home, product_gh(self.root), pinned, self.say)
            states.update(again)
            closes.update(read_closes)
        # with each one's close time too: a person's hand-off is dated against it
        closes.update({r: c for r, (_, _, c) in holds.items() if c is not None})
        return States({**states, **native}, closes, issues | frozenset(native), planned)

    def vetoes(self, builds: Mapping[int, str | None]) -> dict[int, list[item_rules.Veto]]:
        """Spec 067: the build issues of a spec approved at notify wait out its veto window; the
        decided pull requests are read once, and only when an open issue is a build issue"""
        if not any(builds.values()):
            return {}
        asked = self.asked
        answers = GitHubRepoReads(self.ahead.graphql).decided(asked.repo, self.now, max_age=LIVE)
        return item_rules.decided_holds(
            [dict(p) for p in answers], builds, asked.setup.bot_login, self.now, asked.maintainers
        )

    def closed_rows(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """The rows of the recently closed issues, each with its facts where the model takes them
        (#2921)"""
        asked, bot = self.asked, self.asked.setup.bot_login
        recent = data["closed"]["nodes"][: asked.closed]
        return closed_rules.closed_rows(
            data,
            asked.closed,
            asked.hold_label,
            asked.incident_label,
            bot,
            asked.maintainers,
            [triage_facts.readable_closed(issue, asked.pair, bot) for issue in recent],
            asked.setup.trusted_only,
        )

    def room(
        self, wip: int, rows: list[dict[str, Any]], issues: list[dict[str, Any]], opened: OpenRows, flight: set[int]
    ) -> Room:
        """The room under --wip. Spec 070: the expedite outcomes' issues go first among the ready
        ones. S-130-9: flight is every reading's, a patched read's kept ones too: an IN_FLIGHT one
        not in it is a person's"""
        asked = self.asked
        outcomes = triage_reads.expedite_outcomes(asked.repo, issues, asked.setup.bot_login, self.ahead.graphql)
        expedite = triage_context.expedite_issues(issues, outcomes, asked.repo)
        unflown = {r["number"] for r in rows if r["state"] in IN_FLIGHT and r["number"] not in flight}
        found = wip_room(rows, wip, frozenset(opened.people | unflown), frozenset(opened.busy | flight), expedite)
        return Room(found["wip"], found["in_progress"], found["room"], tuple(found["ready"]))

    def triage(self) -> Triage:
        """The read, in the order its calls start and its answers are read"""
        asked, setup, ahead = self.asked, self.asked.setup, self.ahead
        patch = None if asked.patch is None else self.begin_patch(asked.patch)
        numbers = None if patch is None else patch.numbers()
        data = self.fetch(patch)
        issues: list[dict[str, Any]] = data["open"]["nodes"]
        # a --label run reads only the open issues carrying one, so no closed request's search
        declines = self.steered and not asked.labels
        if declines:  # its one search, started early (#1469)
            ahead.start_graphql(DECLINED_QUERY, {"q": DECLINED_SEARCH.format(repo=asked.repo)})
        # the issues whose readings print: every open one, or those a patched read reads again
        printed = [i for i in issues if numbers is None or i["number"] in set(numbers)]
        self.accept_self_found(issues, patch)
        facts_of = {i["number"]: triage_facts.readable_facts(i, asked.pair, setup.bot_login) for i in issues}
        if asked.keep_facts:
            self.keep_facts(printed, facts_of)
        # #3092: a comment whose author or id the model refuses refused its issue's facts above, which
        # holds the issue UNREAD (prose_held); the text its readers fall back on leaves the comment out
        for issue in issues:
            drop_refused(issue)
        # #2287: the compares and older tags the postponed issues' rows need, before the rules ask
        triage_ahead.RevisitsAhead(ahead, asked.repo, data["tags"], asked.stable_tag, self.steered).start(
            printed, setup.postponed, setup.bot_login, history_read=patch is not None
        )
        read = OpenRead(
            asked.pair,
            issues,
            facts_of,
            # #2923, S-158-6: the read's cross-issue context reads each item's facts through this source
            triage_facts.ReadItems(issues, facts_of, asked.pair, self.now),
            lambda issue: triage_facts.RelationNodes(issue, self.now),
            setup,
            self.now,
        )
        builds = read.builds()
        if any(builds.values()):  # vetoes' first call
            owner, name = asked.pair
            size = PAGE_SIZES[DECIDED_PRS_PAGE]
            ahead.start_graphql(DECIDED_PRS_PAGE, {"owner": owner, "name": name, "size": size})
        opportunities = read.opportunities()
        found = self.open_states(read, opportunities)
        for issue in issues:
            if facts_of[issue["number"]] is None:
                self.say(f"#{issue['number']}: its facts are refused, its gate reads its text")
        gates = {issue["number"]: read.gate_of(issue, asked.maintainers) for issue in issues}
        # #3092: an issue whose own author the model refuses was gated by that login above; the
        # text its readers fall back on from here on leaves the author out
        for issue in issues:
            drop_refused_author(issue)
        repo_facts = RepoFacts(
            self.revisits.stable(), self.revisits, self.ids, LiveWork(ahead.graphql, plan_state, self.say)
        )
        opened = OpenRules(read, gates, found, repo_facts, self.vetoes(builds), opportunities).rows(
            printed, keep=patch is not None
        )
        rows, bases, flight = opened.rows, opened.bases, opened.flight
        if patch is not None:  # every open issue's reading, the kept ones' beside those read now
            rows = patch.rows(opened.kept, self.say)
            bases, flight = patch.bases, patch.flight
        rows = with_stacks(rows, bases, asked.pair)
        rows += self.closed_rows(data)
        if self.ids is not None and declines:
            # Spec 111: a closed issue VETOED, NEEDS_DECISION, or DECIDED (#2455) reads nothing
            # else, so it gets no second row
            seen = {r["number"] for r in rows if r.get("closed")}
            nodes = triage_reads.declined(ahead.graphql, asked.repo)
            again = closed_rules.declined_rows(nodes, setup.bot_login, self.ids, setup.trusted_only)
            rows += [r for r in again if r["number"] not in seen]
        rows.sort(key=lambda r: (ORDER.index(r["state"]), -r["number"]))
        room = None if asked.wip is None else self.room(asked.wip, rows, issues, opened, flight)
        return Triage(
            NAME,
            repo=asked.repo,
            action=any(r["state"] in ACTION for r in rows),
            rows=tuple(
                TriageRow.of(printed_json(r, setup.roles, asked.wip is not None and r["number"] in flight))
                for r in rows
            ),
            room=room,
            notes=tuple(self.notes),
        )


def plan_state(run: Callable[..., dict[str, Any]], repo: str, number: int, trusted: frozenset[str]) -> str | None:
    """The state intake reads a plan in (`github.read_plan_state`)"""
    from shipmill.github import read_plan_state  # noqa: PLC0415 - read only when an issue is part of a plan

    return read_plan_state(run, repo, number, trusted)


def product_gh(root: Path) -> list[str]:
    """`uvx shipmill==<the plugin's version> --repo <the clone's top> gh` (spec 031), which reads a
    product's other repos with the read token"""
    from shipmill.plugin_pin import plugin_version  # noqa: PLC0415 - read only in a component with a hold unread

    here = root.resolve()
    top = next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), here)
    return ["uvx", f"shipmill=={plugin_version()}", "--repo", str(top), "gh"]


def pinned(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """The pinned CLI run, once more with uv's index refreshed when uv found no such version (#597)"""
    try:
        return pinned_cli.pinned(cmd, gh_call.run)
    except FileNotFoundError:
        raise ShipmillError(
            "uvx is not on PATH: --home in a component reads its product's holds with `shipmill gh --product`"
        ) from None


def read(
    asked: Asked,
    root: Path,
    now: dt.datetime,
    execute: Execute | None = None,
) -> Triage:
    """The repo's issues read as asked, from the checkout at root; execute runs the
    read's gh and uvx calls, each as a process when None (#3141). What a rule refuses is the
    command's refusal"""
    with ExitStack() as run:
        if execute is not None:
            run.enter_context(gh_call.executing(execute))
        # D-223: an author whose association reads as an outsider to this token is asked of the
        # repo's permission read, once each this run
        run.enter_context(permission.reading(asked.repo))
        # a read that fails leaves no call running behind it for longer than the call itself, and
        # starts none of those still waiting
        pool = ThreadPoolExecutor(max_workers=triage_ahead.AHEAD_WORKERS)
        run.callback(pool.shutdown, wait=True, cancel_futures=True)
        try:
            return Run(asked, root, now, triage_ahead.Ahead(gh_call.run, pool)).triage()
        except RulesFailed as failed:
            raise ShipmillError(str(failed)) from failed


def parked_days(text: str) -> int:
    """--parked-days: a whole number of days from 0 to MAX_PARKED_DAYS, as the config's key"""
    if not (text.isascii() and text.isdigit()) or int(text) > MAX_PARKED_DAYS:
        raise argparse.ArgumentTypeError(f"must be a whole number of days from 0 to {MAX_PARKED_DAYS}, got {text!r}")
    return int(text)


def self_found_date(text: str) -> dt.date:
    """--self-found-since: a date, YYYY-MM-DD, as the config's [agents] self_found_held_since"""
    try:
        found = dt.date.fromisoformat(text)
    except ValueError:
        found = None
    if found is None or found.isoformat() != text:
        raise argparse.ArgumentTypeError(f"must be a date, YYYY-MM-DD, got {text!r}")
    return found


def run(argv: Sequence[str], execute: Execute | None = None, now: dt.datetime | None = None) -> Triage | StateTable:
    parser = arguments(
        NAME,
        f"Print {HELP}. Exit 1 when a row needs action. States, in the order they are handed: "
        f"{' '.join(ORDER)}; `--states` says what each is read from.",
    )
    parser.add_argument("name", nargs="?", metavar="owner/name", help="the repo; none with --states")
    parser.add_argument("--marker", default="Triage:", help="prefix of a triage comment")
    parser.add_argument("--postponed-label", default="postponed")
    parser.add_argument(
        "--stable-tag-regex",
        default=STABLE,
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
            " readings it keeps, keep the rest, and write them back; never with --label"
        ),
    )
    parser.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        help=(
            "the config the caller read, such as the gate's copy at the landing branch (#2502), checked in the"
            " place of the checkout's .github/shipmill.toml; docs/product.md stays the checkout's"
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
            " holder is refined, the fact that produces it and who writes it. Takes no repo and reads nothing of"
            " GitHub"
        ),
    )
    args = parser.parse_args(argv)
    if args.states:
        if args.name is not None:
            parser.error("--states takes no repo")
        return StateTable(NAME, tuple(STATES))
    root: Path = args.repo
    asked = asked_of(parser, args)
    # read strictly before any call: a config that can't be read refuses the read (D-224). What the read
    # takes of it, its caller gives as flags
    if args.config is None:
        checkout.settings(root)
    else:
        checkout.given_settings(args.config)
    return read(asked, root, now or dt.datetime.now(dt.UTC), execute)


def asked_of(parser: argparse.ArgumentParser, args: argparse.Namespace) -> Asked:
    """The flags as one read's question; a value one doesn't take is the parser's error"""
    if args.name is None:
        parser.error("the repo owner/name is required, except with --states")
    if args.patch is not None and args.label:
        parser.error("--patch goes without --label")
    if not 0 <= args.closed <= 100:
        parser.error("--closed must be 0..100")
    if args.wip is not None and args.wip < 1:
        parser.error("--wip must be at least 1")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login must not be empty")
    if any(not label.strip() for label in args.label):
        parser.error("--label must not be empty")
    if args.home is not None and not item_rules.home_repo(args.home):
        parser.error(f"--home must be owner/name of letters, digits, '.', '-', or '_', got {args.home!r}")
    try:
        repo = str(RepoName(args.name))
        roles = None if args.role is None else role_table.parsed(args.role)
        stable = re.compile(args.stable_tag_regex)
    except ShipmillError as exc:
        parser.error(str(exc))
    except re.error as exc:
        parser.error(f"--stable-tag-regex: {exc}")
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
    return Asked(
        repo,
        setup,
        stable,
        tuple(args.role or ()),
        args.hold_label,
        args.incident_label,
        args.closed,
        args.wip,
        tuple(args.label),
        args.patch,
        args.open_by_number,
        not args.no_cache,
    )
