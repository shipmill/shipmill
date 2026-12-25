"""`pool propose cluster`'s view: the proposal and what it wrote"""

from shipmill.ops.pool_propose_cluster import ClusterProposed
from shipmill.views.base import View
from shipmill.views.pool_review import proposal_line, write_lines


def _lines(answer: ClusterProposed, asked: tuple[str, ...]) -> list[str]:
    return [proposal_line(answer.proposal), *write_lines(answer.writes, answer.dry_run)]


VIEWS = (View(ClusterProposed, ("proposal", "dry_run", "writes"), _lines),)
