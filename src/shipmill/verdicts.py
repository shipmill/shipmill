"""Lifted into `domain.verdicts` (spec 169, slice 4a); this module imports each name back as the same
object, so its importers keep working until each moves."""

from shipmill.domain.verdicts import KIND as KIND
from shipmill.domain.verdicts import REPO as REPO
from shipmill.domain.verdicts import Verdict as Verdict
from shipmill.domain.verdicts import is_verdict as is_verdict
from shipmill.domain.verdicts import of as of
from shipmill.domain.verdicts import pair as pair
from shipmill.domain.verdicts import read as read
from shipmill.domain.verdicts import word as word
from shipmill.domain.verdicts import written as written
