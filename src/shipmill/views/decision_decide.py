"""`decision decide`'s view: the decided comment's URL, or on a dry run the decided comment it would write"""

from shipmill.ops.decision_decide import DecideRecorded
from shipmill.views.base import RECORDED, View

VIEWS = (View(DecideRecorded, (*RECORDED.text, "label_added", "until", "head"), RECORDED.exception),)
