"""The rows of what agents and releases may decide: [decisions], [autonomy], the hold and the vetoes"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from shipmill.commands._doctor.reads import Hub
from shipmill.commands._doctor.row import Row, Status
from shipmill.commands._doctor.texts import job_grants, says_land
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import Labels
from shipmill.domain.items.label_registry import DECIDED
from shipmill.domain.release.caller import CALLER
from shipmill.domain.release.lane import Lane
from shipmill.policy.autonomy import AGENT_STAGES, HOLD_LABEL, Autonomy, Hold, Stage, StageKind
from shipmill.policy.decide import PART_ZONES, VETO_HOURS_KEY, DecisionPolicy, Zone, zones
from shipmill.policy.settings import Settings

DECISIONS_SECTION = "decisions"  # the config's [decisions] section, and doctor's block for it (spec 030)


DECIDED_LABEL = DECIDED  # a notify decision's label, as triage_state.py reads it (spec 030)


BREAKING = "the stable lane can hold a breaking change ([bump] major), which waits for the maintainer"


def decision_rows(settings: Settings, raw: Mapping[str, Any], hub: Hub | None, cli: str) -> list[Row]:
    """S-030-19: the decision policy's block, for a config with [agents]: the veto window and
    one PASS per zone with its level and source; a WARN for each zone [decisions] sets below
    its default, for an unset [agents] app_id (the hooks block's app-writes off: shipmill gh
    refuses a never zone's merge only as the App), and for a repo without the decided label,
    read in one call. Without [agents], one WARN when [decisions] is set, as nothing reads it
    then (D-9: no line otherwise)"""
    section = raw.get(DECISIONS_SECTION)
    agents = settings.agents
    if agents is None:
        if section is None:
            return []
        detail = (
            f"[{DECISIONS_SECTION}] is set, but nothing reads it without [agents]: the levels apply to agent"
            f" sessions only; add [agents] or delete [{DECISIONS_SECTION}]"
        )
        return [Row(Status.WARN, DECISIONS_SECTION, detail)]
    decisions = settings.decisions
    set_hours = isinstance(section, Mapping) and VETO_HOURS_KEY in section
    hours = int(decisions.veto_hours)
    rows = [
        Row(
            Status.PASS,
            DECISIONS_SECTION,
            f"{VETO_HOURS_KEY} {hours} ({'config' if set_hours else 'default'}):"
            f" the maintainer may veto a notify decision for {hours} hours",
        )
    ]
    lowered = []
    for zone, rule in zones().items():
        level = decisions.level(zone)
        fixed = zone is Zone.DECISION_POLICY  # [decisions] can't set it (D-48)
        source = "fixed" if fixed else "config" if decisions.is_configured(zone) else "default"
        rows.append(Row(Status.PASS, DECISIONS_SECTION, f"{zone} {level} ({source})"))
        if level.below(rule.default):
            lowered.append((zone, level, rule.default))
    for zone, level, default in lowered:
        detail = (
            f'[{DECISIONS_SECTION}] {zone} = "{level}" is below its default {default}, so agents involve you'
            " less there than shipmill ships; delete the key to restore the default"
        )
        rows.append(Row(Status.WARN, DECISIONS_SECTION, detail))
    rows.extend(part_rows(decisions))
    if agents.app_id is None:
        detail = (
            "no [agents] app_id (hooks: app-writes off), so a never zone holds by the skills and pr_gate.py only:"
            f" `{cli} gh` refuses its merge only as the App (D-40); connect one with shipmill-setup's"
            " step 3 (app-create)"
        )
        rows.append(Row(Status.WARN, DECISIONS_SECTION, detail))
    rows.append(decided_label_row(hub, agents.app_id is not None, cli))
    return rows


def part_rows(decisions: DecisionPolicy) -> list[Row]:
    """S-057-11: one PASS per part of a zone, naming its zone, glob, and level, then a WARN for
    each part set below its zone's default, naming both levels; nothing without parts (D-9)"""
    parts = [part for zone in PART_ZONES for part in decisions.parts_of(zone)]
    rows = [
        Row(Status.PASS, DECISIONS_SECTION, f'part [{DECISIONS_SECTION}.paths.{part.zone}] "{part.glob}" {part.level}')
        for part in parts
    ]
    for part in parts:
        default = zones()[part.zone].default
        if part.level.below(default):
            detail = (
                f'[{DECISIONS_SECTION}.paths.{part.zone}] "{part.glob}" = "{part.level}" is below {part.zone}\'s'
                f" default {default}, so agents involve you less on those paths than shipmill ships; delete the"
                " glob to give them the zone's level"
            )
            rows.append(Row(Status.WARN, DECISIONS_SECTION, detail))
    return rows


def decided_label_row(hub: Hub | None, app: bool, cli: str) -> Row:
    """The decided label a notify decision adds (spec 030); one read of the repo's labels"""
    if hub is None:
        return Row(Status.WARN, DECISIONS_SECTION, f"can't read the labels for {DECIDED_LABEL}: gh isn't installed")
    try:
        have = hub.label_names()
    except ShipmillError as exc:
        return Row(Status.WARN, DECISIONS_SECTION, f"can't read the labels for {DECIDED_LABEL}: {exc}")
    if DECIDED_LABEL in Labels.of(have):  # spec 151: case-blind, as GitHub compares names
        return Row(Status.PASS, DECISIONS_SECTION, f"the {DECIDED_LABEL} label exists")
    create = f"{cli} gh label create {DECIDED_LABEL}" if app else f"gh label create {DECIDED_LABEL}"
    detail = (
        f"no {DECIDED_LABEL} label, which a notify decision adds with its decided comment: create it with"
        f" `{create}`, or run shipmill-setup's setup_state.py --fix"
    )
    return Row(Status.WARN, DECISIONS_SECTION, detail)


def veto_lanes_row(settings: Settings) -> Row | None:
    """S-059-11: one gates line for a config that sets [gates] veto_lanes, PASS naming the
    lanes, or WARN without [agents] app_id, since only a member's own decided marker can then
    hold a lane; none for a config that doesn't set it (D-9)"""
    if not settings.veto_lanes:
        return None
    lanes = ", ".join(lane for lane in Lane if lane in settings.veto_lanes)
    if settings.agents is None or settings.agents.app_id is None:
        detail = (
            f"veto_lanes {lanes}, but no [agents] app_id: only an OWNER, MEMBER, or COLLABORATOR's own decided"
            " marker can hold a release, not an agent's; connect an App with shipmill-setup's step 3 (app-create)"
        )
        return Row(Status.WARN, "gates", detail)
    return Row(
        Status.PASS,
        "gates",
        f"veto_lanes {lanes}: a release waits for the veto window of each notify decision it ships",
    )


def autonomy_rows(settings: Settings, hub: Hub | None, caller: Path, cli: str) -> tuple[list[Row], Hold]:
    """The effective autonomy per stage, and the stop switch: an open hold is a WARN, and so
    is a caller that can't open the issue a hold or propose leads to, when one can"""
    rows = []
    if hub is None:
        hold = Hold()
        rows.append(Row(Status.WARN, "hold", f"can't read issues for {HOLD_LABEL}: gh isn't installed"))
    else:
        try:
            hold = Hold.read(hub)
        except ShipmillError as exc:
            hold = Hold()
            rows.append(Row(Status.WARN, "hold", f"can't read issues for {HOLD_LABEL}: {exc}"))
        else:
            if hold.on:
                detail = (
                    f"{hold.reason}: no release, deploy, or rollback acts by itself, and only a hotfix can be"
                    " started by hand; close it to resume"
                )
                rows.append(Row(Status.WARN, "hold", detail))
            else:
                rows.append(Row(Status.PASS, "hold", f"no open {HOLD_LABEL} issue"))
    levels = [f"{stage} {settings.autonomy.effective(stage, hold)}" for stage in settings.autonomy.stages()]
    default = Autonomy.PROPOSE if hold.on else Autonomy.ACT
    other = "any other" if settings.autonomy.deploy else "every"
    detail = ", ".join(levels) + f"; {other} deploy environment {default}"
    if hold.on:
        detail += f" ({hold.reason})"
    detail += "; deploy and rollback act in shipmill operate"
    agent_stages = [Stage(kind) for kind in AGENT_STAGES]
    detail += "; " + ", ".join(f"{stage} {settings.autonomy.effective(stage, hold)}" for stage in agent_stages)
    detail += " in agent sessions"
    detail += f"; intake {settings.autonomy.intake} in the product-intake skill"
    detail += f"; upgrade {settings.autonomy.upgrades(hold)} for config upgrades"
    detail += f"; revert {settings.autonomy.reverts(hold)} for a red default branch"
    rows.append(Row(Status.PASS, "autonomy", detail))
    if settings.agents is not None and not settings.autonomy.sets_agent_stage() and says_land(settings.agents.prompt):
        land = Stage(StageKind.LAND)
        level = settings.autonomy.configured(land)
        detail = (  # D-232: a prompt's words set no level
            f'{land} is {level}: "merge when green" or "land" in [agents] prompt sets no level any more.'
            f' For the gate to merge, add {land} = "act" to [autonomy]; to keep {level}, run'
            f" `{cli} upgrade --apply agent-autonomy`"
        )
        rows.append(Row(Status.WARN, "autonomy", detail))
    unread = [str(stage) for stage in agent_stages if settings.autonomy.is_set(stage)]
    if unread and settings.agents is None:  # S-040-17: as decisions_checks does for [decisions]
        them = "it" if len(unread) == 1 else "them"
        detail = (
            f"[autonomy] sets {', '.join(unread)}, but nothing reads {them} without [agents]: the agent stages"
            f" bound agent sessions only; add [agents] or delete {them}"
        )
        rows.append(Row(Status.WARN, "autonomy", detail))
    proposes = any(settings.autonomy.configured(stage) is Autonomy.PROPOSE for stage in settings.autonomy.stages())
    breaks = settings.can_break  # S-029-7: a breaking stable candidate is proposed, whatever the autonomy
    if (
        (proposes or hold.on or breaks)
        and caller.is_file()
        and job_grants(caller.read_text("utf-8"), "prepare.yml", "issues") is False
    ):
        why = hold.reason if hold.on else "the config sets a stage to propose" if proposes else BREAKING
        detail = (
            f"{why}, so a run opens a proposal issue, but the prepare job in {CALLER} grants no"
            " `issues: write`: change its `issues: read` to `issues: write`"
        )
        rows.append(Row(Status.WARN, "permissions", detail))
    return rows, hold
