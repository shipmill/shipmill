"""#4032, section 2: the notice of the hands in backoff or set aside says each one's time and names each by its number,
and an item it says waits on the maintainer isn't the gate's work in `next`"""

from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.status_report import TakenBy
from shipmill.domain.gate.taken_again import Again, AgainOn
from shipmill.domain.gate.watch_row import made
from shipmill.domain.items.holder import Holder
from shipmill.ops.status_report import Issue, Row, report
from tests.test_4028_gate_waits import FIRST, SECOND, ref, timed
from tests.test_status_picture import OPEN_PULL, REPO, facts, gate

BOT = made("BOT_FAILED", "release.yml", "run 123 failed", "gh run rerun 123 -R acme/web")
DUE = made("LAND_DUE", "#8", "queued", "land it")
OPEN = made("PRS_OPEN", REPO, "#8", "land it", named=(8,))
INCIDENT = made("INCIDENT_OPEN", "#9", "the site is down; open 1 h, no PR links it", "resolve it")


def retry(key: str, at: str = "2026-10-08 02:00") -> Row:
    return Row("GATE_RETRY", key, f"after {at} UTC: 1 error ends in a row", False)


def test_a_hand_with_no_number_keeps_its_time_beside_a_pull_requests() -> None:
    bot = item_key(BOT)
    held = gate(again={bot: timed(FIRST), "PRS_OPEN #8": timed(SECOND)})
    rows = (BOT, OPEN, retry(bot), retry("PRS_OPEN #8", "2026-10-08 08:00"))
    found = report(facts(*rows, pulls=[OPEN_PULL], gate=held)).machinery.notices
    (notice,) = [n for n in found if n.refs == (ref(8),)]
    assert "after 2026-10-08 02:00 UTC" in notice.what and "after 2026-10-08 08:00 UTC" in notice.what
    assert notice.retry_at == FIRST


def test_a_landing_hand_that_isnt_the_last_launch_is_named_by_its_number() -> None:
    key = item_key(DUE)
    found = report(facts(DUE, retry(key), pulls=[OPEN_PULL], gate=gate(again={key: timed(FIRST)}))).machinery.notices
    (notice,) = [n for n in found if n.refs == (ref(8),)]
    assert key not in notice.what and "#8 after 2026-10-08 02:00 UTC" in notice.what


def test_an_incident_the_maintainer_holds_is_no_work_of_the_gates() -> None:
    held = gate(again={"ISSUES NEW #9": Again(AgainOn.MAINTAINER)})
    issue = Issue(9, "WITH_PERSON", holder=Holder.MAINTAINER)
    done = report(facts(INCIDENT, retry("ISSUES NEW #9"), issues=[issue], gate=held))
    (notice,) = [n for n in done.machinery.notices if n.refs == (ref(9),)]
    assert "once the maintainer answers or acts" in notice.what
    assert [w for w in done.next.items if w.ref == ref(9) and w.taken_by is TakenBy.GATE] == []
    assert ref(9) in {w.ref for w in done.waits_on_you.items}
