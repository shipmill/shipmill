"""The asks a session files, for tests (spec 160 part 3d): a base-red ask and a rule proposal,
each opening with its pair as `shipmill marker render` prints it, a visible line over its marker
line through `marker_text.render`. `filed` marks a body as `shipmill gh` marks the issue it
files, so a reader counts it (D-62); a rule proposal's body file is checked unmarked"""

from shipmill.domain.marks import codec, pool_marks
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import Marker
from shipmill.domain.marks.rule_proposal import KIND as RULE_KIND


def pair(kind: str, **keys: object) -> str:
    """One pair of the asks' or the pool's kinds, its visible line over its marker line"""
    visible, line = codec.render(Marker.of(kind, pool_marks.REPO, **keys))
    return f"{visible}\n{line}"


def base_red(branch: str) -> str:
    """A base-red ask's pair"""
    return pair(pool_marks.BASE_RED_KIND, branch=branch)


def rule_proposal(pulls: str, place: str) -> str:
    """A rule proposal's pair; pulls as `41,57`"""
    return pair(RULE_KIND, pulls=pulls.split(","), place=place)


def filed(head: str, text: str) -> str:
    """An ask's body as filed: its pair, the text under it, marked"""
    return marked(f"{head}\n{text}")
