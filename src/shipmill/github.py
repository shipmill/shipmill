"""Lifted into `forge.issue_gh` (spec 175, slice 9); this module gives its names, and the labels' older ones, to
the importers that still take them here, until 4.6 (spec 176)"""

from shipmill.domain.items.label_registry import PROPOSAL, UPGRADE, UPGRADE_LATER
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.marks.agent_marker import BODY_LIMIT as BODY_LIMIT
from shipmill.domain.release.workflow_run import Forbidden as Forbidden
from shipmill.domain.release.workflow_run import Missing as Missing
from shipmill.forge.issue_gh import GhCli as GhCli
from shipmill.forge.issue_gh import WriteThrough as WriteThrough
from shipmill.forge.labelled_issues import labelled_command as labelled_command
from shipmill.forge.labelled_issues import parse_labelled as parse_labelled

Issue = LabelledIssue
PROPOSAL_LABEL = PROPOSAL
UPGRADE_LABEL = UPGRADE
UPGRADE_LATER_LABEL = UPGRADE_LATER
