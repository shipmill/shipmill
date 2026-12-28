"""#3178: `start` and `agents` read a claim, its lease bounds and the plain-repo rule from the model
(`domain.gate.claim`, `domain.grammar`), so importing them loads neither the claims' operation nor the App's API,
nor the gate and the walk"""

import subprocess
import sys

from shipmill import agents, claim_lease, model
from shipmill.domain import grammar
from shipmill.domain.gate import claim

HEAVY = (
    "shipmill.forge.app_api",
    "shipmill.ops.claim",
    "shipmill.commands.gate",
    "shipmill.domain.gate.listing",
    "shipmill.reconcile.walk",
)


def loaded(*modules: str) -> set[str]:
    """The shipmill modules a fresh interpreter holds after importing modules"""
    code = f"import sys, {', '.join(modules)}; print(' '.join(m for m in sys.modules if m.startswith('shipmill')))"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    return set(done.stdout.split())


def test_start_and_agents_load_no_claims_app_gate_or_walk() -> None:
    found = loaded("shipmill.domain.gate.start", "shipmill.agents")
    assert {"shipmill.domain.gate.start", "shipmill.agents", "shipmill.domain.gate.claim"} <= found
    assert found.isdisjoint(HEAVY), sorted(found & set(HEAVY))


def test_the_moved_names_are_the_same_objects_from_their_old_modules() -> None:
    for name in ("Claim", "ClaimNumber", "Holder", "Until", "PREFIX", "CLAIM_MINUTES", "MINUTES_MIN", "MINUTES_MAX"):
        assert getattr(claim, name) is getattr(claim_lease, name), name
    assert (claim.CLAIM_MINUTES, claim.MINUTES_MIN, claim.MINUTES_MAX) == (60, 15, 24 * 60)
    assert agents.AgentsConfig("work {repo}", None, 24).claim_minutes == claim.CLAIM_MINUTES
    assert grammar.is_plain_repo is model.is_plain_repo


def test_a_claim_reads_as_before_the_move() -> None:
    message = "shipmill claim #3178\nholder: gate d09b\nuntil: 2026-12-20T13:14Z"
    found = claim.Claim.parse(message)
    assert found is not None and isinstance(found, claim_lease.Claim)
    assert found.message == message and found.number.ref == "refs/shipmill/claims/3178"
    assert claim.Claim.parse("shipmill claim #3178\nholder: gate\nuntil: 2026-13-01T00:00Z") is None


def test_the_plain_repo_rule_reads_as_before_the_move() -> None:
    assert model.is_plain_repo("other-org/sdk.js")
    assert not any(model.is_plain_repo(r) for r in ("acme", "/api", "acme/", "a/b/c", "./api", "acme/..", "a b/c"))
