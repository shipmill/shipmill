"""A value a test knows is there"""

from shipmill.domain.items import plan_answers, plan_rule


def some[Value](found: Value | None) -> Value:
    assert found is not None
    return found


def kept_of(found: plan_rule.Answer) -> tuple[str, ...]:
    """The Work ids an accept keeps of a plan of W-1 to W-4"""
    read = plan_answers.accept_of(found, ("W-1", "W-2", "W-3", "W-4"))
    assert isinstance(read, plan_answers.Accept), read
    return read.kept
