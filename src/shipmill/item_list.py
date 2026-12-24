"""Spec 123: the open items' state in one list query.

Spec 166 (S-1, build 8) lifted the list read into `forge.item_list` and its listing's types into
`domain.items.listing`; this module imports each name back, so its importers keep working until each
moves. It keeps pool's reference and fence patterns, which read a body's prose and no list read.
"""

import re

from shipmill.domain.items.listing import Blocker as Blocker
from shipmill.domain.items.listing import Listed as Listed
from shipmill.domain.items.listing import Listing as Listing
from shipmill.domain.items.listing import Source as Source
from shipmill.forge.item_list import BLOCKERS as BLOCKERS
from shipmill.forge.item_list import CONNECTIONS as CONNECTIONS
from shipmill.forge.item_list import DECISION_LABEL as DECISION_LABEL
from shipmill.forge.item_list import DEFAULT_HEAD as DEFAULT_HEAD
from shipmill.forge.item_list import ISSUE_NODES as ISSUE_NODES
from shipmill.forge.item_list import ISSUE_RECORDS as ISSUE_RECORDS
from shipmill.forge.item_list import ITEM_STATE as ITEM_STATE
from shipmill.forge.item_list import LABELS as LABELS
from shipmill.forge.item_list import PAGE as PAGE
from shipmill.forge.item_list import PULL_NODES as PULL_NODES
from shipmill.forge.item_list import TEXT_WAIT as TEXT_WAIT
from shipmill.forge.item_list import GraphQL as GraphQL
from shipmill.forge.item_list import blocker as blocker
from shipmill.forge.item_list import branch_head as branch_head
from shipmill.forge.item_list import connection as connection
from shipmill.forge.item_list import default_head as default_head
from shipmill.forge.item_list import line_blocker as line_blocker
from shipmill.forge.item_list import listed as listed
from shipmill.forge.item_list import moment as moment
from shipmill.forge.item_list import names as names
from shipmill.forge.item_list import page_of as page_of
from shipmill.forge.item_list import pull_branch as pull_branch
from shipmill.forge.item_list import pull_head as pull_head
from shipmill.forge.item_list import query as query
from shipmill.forge.item_list import read as read
from shipmill.forge.item_list import refused as refused
from shipmill.forge.item_list import repository as repository
from shipmill.forge.item_list import resolved as resolved
from shipmill.forge.item_list import resources as resources
from shipmill.forge.item_list import whole as whole
from shipmill.forge.item_list import with_lines as with_lines

# A reference a text names, owner/name#N, an issue or pull request URL or a #N, and a ``` or ~~~
# fence: pool's duplicate check reads a body's prose with them (S-145-3)
REFERENCE = re.compile(  # a number of 18 digits at most, as `domain.grammar`'s NUMBER
    r"(?:(?:https://github\.com/)?(?P<owner>[\w.-]+)/(?P<name>[\w.-]+)(?:#|/issues/|/pull/)|(?<![\w/])#)"
    r"(?P<num>\d{1,18})\b"
)
FENCE = re.compile(r"^[ \t]*(?:```|~~~)")
