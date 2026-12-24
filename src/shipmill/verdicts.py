"""Lifted into `domain.marks.verdicts` (spec 169, slice 4a); this module imports each name back as the same
object, so its importers keep working until each moves."""

from shipmill.domain.marks.verdicts import KIND as KIND
from shipmill.domain.marks.verdicts import REPO as REPO
from shipmill.domain.marks.verdicts import Verdict as Verdict
from shipmill.domain.marks.verdicts import is_verdict as is_verdict
from shipmill.domain.marks.verdicts import of as of
from shipmill.domain.marks.verdicts import pair as pair
from shipmill.domain.marks.verdicts import read as read
from shipmill.domain.marks.verdicts import word as word
from shipmill.domain.marks.verdicts import written as written
