"""`pool review`'s view: the open proposals, what became of the earlier ones, and what it wrote"""

from collections.abc import Sequence

from shipmill.domain.items.pool_proposal import ProposalRow
from shipmill.ops.pool_review import PoolReviewed
from shipmill.views.base import View


def proposal_line(p: ProposalRow) -> str:
    return f"{p['id']} {p['kind']} {', '.join(p['items'])} ({p['state']}, fingerprint {p['fingerprint']})"


def write_lines(writes: Sequence[str], dry_run: bool) -> list[str]:
    return [f"{'would write' if dry_run else 'wrote'}: {line}" for line in writes]


def _lines(answer: PoolReviewed, asked: tuple[str, ...]) -> list[str]:
    lines = [proposal_line(p) for p in answer.proposals]
    if answer.unchanged:
        lines.append("unchanged since the last run: nothing read past the list, nothing written")
    lines += [f"event: {event}" for event in answer.events]
    lines.append(f"seeds: {len(answer.references)} references, {len(answer.near)} near pairs")
    return lines + write_lines(answer.writes, answer.dry_run)


SHOWN = ("proposals", "unchanged", "events", "references", "near", "dry_run", "writes")
VIEWS = (View(PoolReviewed, SHOWN, _lines),)
