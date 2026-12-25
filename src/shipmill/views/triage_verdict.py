"""`triage verdict`'s view: the verdict's URL, or on a dry run the verdict it would write"""

from shipmill.ops.triage_verdict import VerdictRecorded
from shipmill.views.base import RECORDED, View

VIEWS = (View(VerdictRecorded, (*RECORDED.text, "label_added", "files"), RECORDED.exception),)
