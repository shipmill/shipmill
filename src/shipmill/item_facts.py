"""The GitHub-JSON-to-ItemFacts codec (spec 158, #3113).

Spec 166 (S-1, build 8) lifted it into `forge.item_facts`; this module imports each name back, so
its importers (the triage read, which re-exports each, and the rules) keep working until each
moves. S-8 dropped the codec's unused `marker` parameter in `forge`: `issue_facts` and
`pull_facts` here keep it in their signatures for the old tree's callers, which pass it
positionally, and read nothing of it.
"""

from typing import Any

from shipmill.domain.items.item import ItemFacts
from shipmill.forge import item_facts as _facts
from shipmill.forge.item_facts import ACCEPTED as ACCEPTED
from shipmill.forge.item_facts import AGENT_MARKER as AGENT_MARKER
from shipmill.forge.item_facts import ANY_APP as ANY_APP
from shipmill.forge.item_facts import AUTHOR as AUTHOR
from shipmill.forge.item_facts import COMMENT as COMMENT
from shipmill.forge.item_facts import COMMENTS_CAP as COMMENTS_CAP
from shipmill.forge.item_facts import FIELD_NODES as FIELD_NODES
from shipmill.forge.item_facts import GHOST as GHOST
from shipmill.forge.item_facts import HUMAN_LABEL as HUMAN_LABEL
from shipmill.forge.item_facts import MAINTAINER as MAINTAINER
from shipmill.forge.item_facts import NATIVE as NATIVE
from shipmill.forge.item_facts import NATIVE_FIELDS as NATIVE_FIELDS
from shipmill.forge.item_facts import NATIVE_NODES as NATIVE_NODES
from shipmill.forge.item_facts import OPEN_TIMELINE as OPEN_TIMELINE
from shipmill.forge.item_facts import PARENT as PARENT
from shipmill.forge.item_facts import PR_DRAFT as PR_DRAFT
from shipmill.forge.item_facts import PULL_DEPENDS as PULL_DEPENDS
from shipmill.forge.item_facts import PULL_FACTS as PULL_FACTS
from shipmill.forge.item_facts import RELATION_PAGE as RELATION_PAGE
from shipmill.forge.item_facts import RELATION_WORDS as RELATION_WORDS
from shipmill.forge.item_facts import ROLE_PREFIX as ROLE_PREFIX
from shipmill.forge.item_facts import SUB_NODES as SUB_NODES
from shipmill.forge.item_facts import THREAD_PAGE as THREAD_PAGE
from shipmill.forge.item_facts import THREAD_WINDOW as THREAD_WINDOW
from shipmill.forge.item_facts import TRUSTED as TRUSTED
from shipmill.forge.item_facts import UTC as UTC
from shipmill.forge.item_facts import WINDOW_INFO as WINDOW_INFO
from shipmill.forge.item_facts import Parent as Parent
from shipmill.forge.item_facts import Person as Person
from shipmill.forge.item_facts import Ref as Ref
from shipmill.forge.item_facts import ThreadRead as ThreadRead
from shipmill.forge.item_facts import _by_bot as _by_bot
from shipmill.forge.item_facts import accepted_fields as accepted_fields
from shipmill.forge.item_facts import accepted_logins as accepted_logins
from shipmill.forge.item_facts import app_texts as app_texts
from shipmill.forge.item_facts import author_of as author_of
from shipmill.forge.item_facts import body_depends as body_depends
from shipmill.forge.item_facts import body_facts as body_facts
from shipmill.forge.item_facts import by_agent as by_agent
from shipmill.forge.item_facts import by_trusted as by_trusted
from shipmill.forge.item_facts import child_count as child_count
from shipmill.forge.item_facts import comment_id as comment_id
from shipmill.forge.item_facts import complete_relations as complete_relations
from shipmill.forge.item_facts import complete_thread as complete_thread
from shipmill.forge.item_facts import covers_part as covers_part
from shipmill.forge.item_facts import dig as dig
from shipmill.forge.item_facts import edited_at as edited_at
from shipmill.forge.item_facts import fold as fold
from shipmill.forge.item_facts import held_items as held_items
from shipmill.forge.item_facts import holding_waits as holding_waits
from shipmill.forge.item_facts import issue_fields as issue_fields
from shipmill.forge.item_facts import issue_labels as issue_labels
from shipmill.forge.item_facts import issue_waits as issue_waits
from shipmill.forge.item_facts import item_depends as item_depends
from shipmill.forge.item_facts import label_roles as label_roles
from shipmill.forge.item_facts import labels_assignee_note as labels_assignee_note
from shipmill.forge.item_facts import later_page as later_page
from shipmill.forge.item_facts import linked_pulls as linked_pulls
from shipmill.forge.item_facts import login as login
from shipmill.forge.item_facts import loose_labels as loose_labels
from shipmill.forge.item_facts import older_page as older_page
from shipmill.forge.item_facts import opened as opened
from shipmill.forge.item_facts import opening_kind as opening_kind
from shipmill.forge.item_facts import opens_as as opens_as
from shipmill.forge.item_facts import own_body as own_body
from shipmill.forge.item_facts import own_text as own_text
from shipmill.forge.item_facts import own_waits as own_waits
from shipmill.forge.item_facts import person_facts as person_facts
from shipmill.forge.item_facts import pull_depends as pull_depends
from shipmill.forge.item_facts import recorded_depends as recorded_depends
from shipmill.forge.item_facts import ref_of as ref_of
from shipmill.forge.item_facts import relation_refs as relation_refs
from shipmill.forge.item_facts import remark as remark
from shipmill.forge.item_facts import remarks as remarks
from shipmill.forge.item_facts import said as said
from shipmill.forge.item_facts import same_login as same_login
from shipmill.forge.item_facts import spec_for as spec_for
from shipmill.forge.item_facts import text_marks as text_marks
from shipmill.forge.item_facts import thread_cursor as thread_cursor
from shipmill.forge.item_facts import timeline_pulls as timeline_pulls
from shipmill.forge.item_facts import timestamp as timestamp
from shipmill.forge.item_facts import trusted as trusted
from shipmill.forge.item_facts import whole_thread as whole_thread


def issue_facts(
    issue: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> ItemFacts:
    """`forge.item_facts.issue_facts`, with the `marker` its old callers pass and it never read"""
    return _facts.issue_facts(issue, repo, bot_login)


def pull_facts(
    pull: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> ItemFacts:
    """`forge.item_facts.pull_facts`, with the `marker` its old callers pass and it never read"""
    return _facts.pull_facts(pull, repo, bot_login)
