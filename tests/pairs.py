"""The pairs a session writes with `shipmill marker render`, composed as that command prints them, for
the tests that read a comment, an issue or a pull request opening with one"""

from shipmill.domain.marks import codec, config_marks, plan_marks, thread_marks
from shipmill.domain.marks.codec import Marker


def pair(kind: str, repo: str = plan_marks.REPO, **keys: object) -> str:
    """The visible line and the marker line of a kind, its refs written as items of repo"""
    visible, line = codec.render(Marker.of(kind, repo, **keys))
    return f"{visible}\n{line}"


def direction_pair() -> str:
    """The pair the direction issue opens with"""
    return pair(config_marks.DIRECTION)


def handoff_pair(mark: thread_marks.HandOffMark, repo: str) -> str:
    """The pair a hand-off opens with, against the item's repo"""
    keys: dict[str, object] = {}
    if mark.check:
        keys["check"] = True
    if mark.step is not None:
        keys["step"] = mark.step
    if mark.waits:
        keys["waits"] = mark.waits
    return pair(thread_marks.HANDOFF, repo, **keys)


def check_pair(mark: thread_marks.CheckMark) -> str:
    """The pair a check comment opens with: its state, a check-after's time, a check-waiting's
    login when it names one"""
    keys: dict[str, object] = {"state": mark.kind.value}
    if mark.after is not None:
        keys["after"] = mark.after
    if mark.who is not None:
        keys["who"] = mark.who
    return pair(thread_marks.CHECK, plan_marks.REPO, **keys)


def veto_handled_pair(zone: str) -> str:
    """The pair a veto's take-up opens with, naming the zone of the decision it reverses"""
    return pair(thread_marks.VETO_HANDLED, zone=zone)
