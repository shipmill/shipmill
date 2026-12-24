"""Spec 127: the state table as the package reads it. Spec 166 section 1: lifted into
`domain.items.triage_states`; this module imports each name back as the same object, so its importers
don't change.
"""

from shipmill.domain.items.triage_states import HOLDERS as HOLDERS
from shipmill.domain.items.triage_states import ISSUE_BUCKETS as ISSUE_BUCKETS
from shipmill.domain.items.triage_states import OPEN_BUCKET as OPEN_BUCKET
from shipmill.domain.items.triage_states import STEP_STAGE as STEP_STAGE
from shipmill.domain.items.triage_states import STEPS as STEPS
from shipmill.domain.items.triage_states import State as State
from shipmill.domain.items.triage_states import bucket_of as bucket_of
from shipmill.domain.items.triage_states import issue_bucket as issue_bucket
from shipmill.domain.items.triage_states import parse as parse
from shipmill.domain.items.triage_states import stage_of as stage_of
from shipmill.domain.items.triage_states import states as states
from shipmill.state import triage as triage  # S-148-5: the triage read's module, which this module held
