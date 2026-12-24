"""Lifted into `domain.items.command_marks` (spec 169, slice 4a); this module imports each name back as the same
object, so its importers keep working until each moves."""

from shipmill.domain.items.command_marks import KINDS as KINDS
from shipmill.domain.items.command_marks import REVERTED as REVERTED
from shipmill.domain.items.command_marks import STATUS as STATUS
from shipmill.domain.items.command_marks import STATUS_LINE as STATUS_LINE
from shipmill.domain.items.command_marks import STATUS_PAIR as STATUS_PAIR
from shipmill.domain.items.command_marks import WAITS_ON as WAITS_ON
from shipmill.domain.items.command_marks import RevertMark as RevertMark
from shipmill.domain.items.command_marks import Said as Said
from shipmill.domain.items.command_marks import WaitMark as WaitMark
from shipmill.domain.items.command_marks import holds as holds
from shipmill.domain.items.command_marks import is_status as is_status
from shipmill.domain.items.command_marks import opening as opening
from shipmill.domain.items.command_marks import pair as pair
from shipmill.domain.items.command_marks import remark_holds as remark_holds
from shipmill.domain.items.command_marks import reverted as reverted
from shipmill.domain.items.command_marks import reverted_of as reverted_of
from shipmill.domain.items.command_marks import reverted_pair as reverted_pair
from shipmill.domain.items.command_marks import wait_of as wait_of
from shipmill.domain.items.command_marks import wait_pair as wait_pair
from shipmill.domain.items.command_marks import waits_on as waits_on
