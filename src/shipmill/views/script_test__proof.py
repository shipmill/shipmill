"""`script test-proof`'s view: the verdict, then a line per check, with a run's last lines under it"""

from shipmill.commands.script_test__proof import TestProof
from shipmill.domain.gate.proof import Verdict
from shipmill.views.base import Exits, View


def lines(answer: TestProof, _: tuple[str, ...]) -> list[str]:
    found = [f"test_proof: {answer.verdict} ({answer.kind})"]
    if answer.verdict is Verdict.NO_TEST:
        found.append("note: the change touches no test file; nothing to prove from its history")
    for check in answer.checks:
        found.append(f"{'ok' if check.ok else 'fail'}: {check.name}: {check.detail}")
        found += [f"    {line}" for line in check.output]
    return found


VIEWS = (
    View(
        TestProof,
        text=("verdict", "kind", "first_commit", "test_files", "checks"),
        exception=lines,
        exits=Exits("verdict", {Verdict.PROVEN: 0, Verdict.NO_TEST: 0, Verdict.UNPROVEN: 1, Verdict.BASELINE_RED: 1}),
    ),
)
