"""Lifted into `domain.marks.question_family` (spec 169, slice 4a); this module imports each name back as the same
object, so its importers keep working until each moves."""

from shipmill.domain.grammar import DECISION_BY_NAMED as DECISION_BY_NAMED
from shipmill.domain.marks.question_family import AGENT_LINE as AGENT_LINE
from shipmill.domain.marks.question_family import DECIDED_KIND as DECIDED_KIND
from shipmill.domain.marks.question_family import KINDS as KINDS
from shipmill.domain.marks.question_family import NOTE_KIND as NOTE_KIND
from shipmill.domain.marks.question_family import QUESTION_KIND as QUESTION_KIND
from shipmill.domain.marks.question_family import REFUSED_KIND as REFUSED_KIND
from shipmill.domain.marks.question_family import RELAY_KIND as RELAY_KIND
from shipmill.domain.marks.question_family import REPO as REPO
from shipmill.domain.marks.question_family import WITHDRAWN_KIND as WITHDRAWN_KIND
from shipmill.domain.marks.question_family import Decided as Decided
from shipmill.domain.marks.question_family import Note as Note
from shipmill.domain.marks.question_family import Relay as Relay
from shipmill.domain.marks.question_family import decided as decided
from shipmill.domain.marks.question_family import first_line as first_line
from shipmill.domain.marks.question_family import head as head
from shipmill.domain.marks.question_family import is_decided as is_decided
from shipmill.domain.marks.question_family import is_question as is_question
from shipmill.domain.marks.question_family import is_relay as is_relay
from shipmill.domain.marks.question_family import note as note
from shipmill.domain.marks.question_family import note_of as note_of
from shipmill.domain.marks.question_family import of_relay as of_relay
from shipmill.domain.marks.question_family import pair as pair
from shipmill.domain.marks.question_family import question as question
from shipmill.domain.marks.question_family import recheck as recheck
from shipmill.domain.marks.question_family import refused as refused
from shipmill.domain.marks.question_family import relay as relay
from shipmill.domain.marks.question_family import relay_pair as relay_pair
from shipmill.domain.marks.question_family import stated_answer as stated_answer
from shipmill.domain.marks.question_family import withdrawn as withdrawn
from shipmill.domain.marks.question_family import zone as zone
