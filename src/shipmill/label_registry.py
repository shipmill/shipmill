"""Spec 128: the label registry, lifted into `domain.items.label_registry` (spec 166 section 1), which
declares every record; this module imports each name back as the same object, so no importer
changes, and keeps the docs' entry point, `python -m shipmill.label_registry docs`.
"""

from shipmill.domain.items.label import BLOCKER as BLOCKER
from shipmill.domain.items.label import HOLD as HOLD
from shipmill.domain.items.label import HUMAN as HUMAN
from shipmill.domain.items.label import INCIDENT as INCIDENT
from shipmill.domain.items.label import NEEDS_DECISION as NEEDS_DECISION
from shipmill.domain.items.label import QUEUED as QUEUED
from shipmill.domain.items.label import ROLE as ROLE
from shipmill.domain.items.label import TEXT_WAIT as TEXT_WAIT
from shipmill.domain.items.label import LabelName as LabelName
from shipmill.domain.items.label_registry import BLOCKED as BLOCKED
from shipmill.domain.items.label_registry import DECIDED as DECIDED
from shipmill.domain.items.label_registry import DESCRIPTION_LIMIT as DESCRIPTION_LIMIT
from shipmill.domain.items.label_registry import DIRECTION as DIRECTION
from shipmill.domain.items.label_registry import EXPEDITE as EXPEDITE
from shipmill.domain.items.label_registry import FIXED_DATE as FIXED_DATE
from shipmill.domain.items.label_registry import FOCUS as FOCUS
from shipmill.domain.items.label_registry import GOAL_PLAN as GOAL_PLAN
from shipmill.domain.items.label_registry import GOAL_PROPOSAL as GOAL_PROPOSAL
from shipmill.domain.items.label_registry import GOAL_REVIEW as GOAL_REVIEW
from shipmill.domain.items.label_registry import HELD as HELD
from shipmill.domain.items.label_registry import NAME_LIMIT as NAME_LIMIT
from shipmill.domain.items.label_registry import NOBODY as NOBODY
from shipmill.domain.items.label_registry import OPPORTUNITY as OPPORTUNITY
from shipmill.domain.items.label_registry import PERMISSION as PERMISSION
from shipmill.domain.items.label_registry import PLANNED as PLANNED
from shipmill.domain.items.label_registry import POOL_REVIEW as POOL_REVIEW
from shipmill.domain.items.label_registry import POSTPONED as POSTPONED
from shipmill.domain.items.label_registry import PROJECT as PROJECT
from shipmill.domain.items.label_registry import PROPOSAL as PROPOSAL
from shipmill.domain.items.label_registry import READY as READY
from shipmill.domain.items.label_registry import REGISTRY as REGISTRY
from shipmill.domain.items.label_registry import REVERT as REVERT
from shipmill.domain.items.label_registry import RULE_PROPOSAL as RULE_PROPOSAL
from shipmill.domain.items.label_registry import UPGRADE as UPGRADE
from shipmill.domain.items.label_registry import UPGRADE_LATER as UPGRADE_LATER
from shipmill.domain.items.label_registry import UPSTREAM as UPSTREAM
from shipmill.domain.items.label_registry import WRITTEN as WRITTEN
from shipmill.domain.items.label_registry import Color as Color
from shipmill.domain.items.label_registry import ConfigKey as ConfigKey
from shipmill.domain.items.label_registry import Deprecation as Deprecation
from shipmill.domain.items.label_registry import Description as Description
from shipmill.domain.items.label_registry import Identity as Identity
from shipmill.domain.items.label_registry import Label as Label
from shipmill.domain.items.label_registry import Prefix as Prefix
from shipmill.domain.items.label_registry import Registry as Registry
from shipmill.domain.items.label_registry import Wanted as Wanted
from shipmill.domain.items.label_registry import Writer as Writer
from shipmill.domain.items.label_registry import WriterKind as WriterKind
from shipmill.domain.items.label_registry import color as color
from shipmill.domain.items.label_registry import description as description
from shipmill.domain.items.label_registry import look as look
from shipmill.domain.items.label_registry import record as record

if __name__ == "__main__":  # `python -m shipmill.label_registry docs` (spec 128, S-128-9)
    from shipmill.label_docs import main

    raise SystemExit(main())
