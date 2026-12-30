"""The part of the command naming rule a test can judge by form (D-260, #3834): a group is named in the singular, and
`script` takes no new command. Whether two names are too close in meaning is the review's to say"""

from collections.abc import Collection, Iterable, Mapping

import pytest

from shipmill.commands import MOVED, Words

RULE = "the naming rule, D-260 (`<entity> <verb>`, the entity in the singular)"
BEFORE = "there before the rule"

PLURAL_GROUPS: Mapping[str, str] = {
    "goals": BEFORE,
    "items": BEFORE,
    "leaks": BEFORE,
    "readings": BEFORE,
    "script chains": BEFORE,
    "script ids": BEFORE,
}
"""The groups with a plural name, each with the reason it keeps it"""

SCRIPT_COMMANDS: Mapping[str, str] = {
    "script base-red": BEFORE,
    "script chains impact": BEFORE,
    "script chains link": BEFORE,
    "script chains path": BEFORE,
    "script chains show": BEFORE,
    "script chains stalled": BEFORE,
    "script chains unlink": BEFORE,
    "script changelog-guard check": BEFORE,
    "script changelog-guard move": BEFORE,
    "script changelog-guard union": BEFORE,
    "script failed-tests": BEFORE,
    "script fleet overview": BEFORE,
    "script fleet queue": BEFORE,
    "script fleet report": BEFORE,
    "script ids check": BEFORE,
    "script ids reserve": BEFORE,
    "script landed": BEFORE,
    "script metrics": BEFORE,
    "script plans": BEFORE,
    "script pr-gate": BEFORE,
    "script precheck": BEFORE,
    "script release-ready": BEFORE,
    "script retro dedupe": BEFORE,
    "script retro findings": BEFORE,
    "script retro gather": BEFORE,
    "script retro proposal": BEFORE,
    "script shipped": BEFORE,
    "script suite-lock": BEFORE,
    "script test-proof": BEFORE,
    "script trends": BEFORE,
}
"""The commands under `script`, each with the reason it is there"""


def groups(commands: Iterable[Words]) -> set[str]:
    """Every group: the words a longer command starts with"""
    return {" ".join(words[:n]) for words in commands for n in range(1, len(words))}


def is_plural(word: str) -> bool:
    return word.endswith("s") and not word.endswith(("ss", "us", "is"))


def problems(commands: Collection[Words], plural: Collection[str], script: Collection[str]) -> list[str]:
    """What breaks the rule, each with what to do; plural and script are the names that may stay"""
    named = groups(commands)
    under_script = {" ".join(words) for words in commands if words[0] == "script"}
    found = [
        f"the group `{group}` has a plural name, against {RULE}: rename it, or add it to PLURAL_GROUPS with a reason"
        for group in sorted(named - set(plural))
        if is_plural(group.split()[-1])
    ]
    found += [
        f"`{name}` is a new command under `script`, which holds only what the skills and the gate call, by {RULE}: "
        "rename it into its entity's group, or add it to SCRIPT_COMMANDS with a reason"
        for name in sorted(under_script - set(script))
    ]
    found += [f"PLURAL_GROUPS lists `{name}`, which is no group: take it off" for name in sorted(set(plural) - named)]
    found += [
        f"SCRIPT_COMMANDS lists `{name}`, which is no command: take it off"
        for name in sorted(set(script) - under_script)
    ]
    return found


def test_every_command_is_named_by_the_rule() -> None:
    assert problems(MOVED, PLURAL_GROUPS, SCRIPT_COMMANDS) == []


@pytest.mark.parametrize(
    ("made_up", "said"),
    [
        (("lanes", "show"), "the group `lanes` has a plural name"),
        (("release", "notes", "show"), "the group `release notes` has a plural name"),
        (("script", "lane"), "`script lane` is a new command under `script`"),
    ],
)
def test_a_new_name_that_breaks_the_rule_says_what_to_do(made_up: Words, said: str) -> None:
    (problem,) = problems([*MOVED, made_up], PLURAL_GROUPS, SCRIPT_COMMANDS)
    assert problem.startswith(said) and RULE in problem
    assert "rename it" in problem and "with a reason" in problem


@pytest.mark.parametrize("made_up", [("lane", "show"), ("process", "list"), ("status", "show"), ("lanes",)])
def test_a_singular_group_and_a_command_of_one_word_pass(made_up: Words) -> None:
    assert problems([*MOVED, made_up], PLURAL_GROUPS, SCRIPT_COMMANDS) == []


def test_a_listed_name_that_is_gone_has_to_come_off() -> None:
    assert problems(MOVED, [*PLURAL_GROUPS, "lanes"], [*SCRIPT_COMMANDS, "script lane"]) == [
        "PLURAL_GROUPS lists `lanes`, which is no group: take it off",
        "SCRIPT_COMMANDS lists `script lane`, which is no command: take it off",
    ]
