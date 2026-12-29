"""The rows of the repository's labels and of the open items they mark: holds, incidents, issues no reader
reads"""

import shlex

from shipmill.commands._doctor.decision_rows import DECIDED_LABEL
from shipmill.commands._doctor.reads import Hub
from shipmill.commands._doctor.row import Row, Status
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import label_registry
from shipmill.domain.items.label import LabelName
from shipmill.domain.items.label_registry import BLOCKED, Prefix, Registry
from shipmill.domain.marks import config_marks
from shipmill.domain.release import release_marks
from shipmill.policy.settings import Settings
from shipmill.policy.wanted_labels import wanted_labels


def blocked_rows(hub: Hub | None, cli: str) -> list[Row]:
    """A WARN per open item labelled blocked, the deprecated reading (D-249), naming the fix (S-126-16).
    None (no gh) checks none, as the hold row already says gh isn't installed; a failed read is a WARN"""
    if hub is None:
        return []
    try:
        held = hub.open_labelled(BLOCKED)
    except ShipmillError as exc:
        return [Row(Status.WARN, BLOCKED, f"can't read the open items labelled {BLOCKED}: {exc}")]
    link = f"{cli} link"
    rows = [
        Row(
            Status.WARN,
            BLOCKED,
            f"#{number} carries the {BLOCKED} label, a deprecated way to mark a hold (D-249, spec 126):"
            f" link the wait with `{link} #{number} --blocked-by <owner/repo#M>`, then remove the label",
        )
        for number in sorted(held.numbers)
    ]
    if (more := held.total - len(held.numbers)) > 0:
        rows.append(Row(Status.WARN, BLOCKED, f"{more} more open items carry the {BLOCKED} label, not read"))
    return rows


INCIDENTS_ROW = "incidents"  # doctor's row for an open incident shipmill operate doesn't read (spec 160 D3)


def incident_rows(settings: Settings, hub: Hub | None) -> list[Row]:
    """Spec 160 D3: a WARN per open issue with `[operate] incident_label` whose body opens with
    no `incident` pair, which shipmill operate doesn't read, so it stops neither a second
    incident nor a second rollback: one opened before spec 160 reads so (D-199), and the fix is
    to close it once resolved. Only with [environments], whose incidents operate opens; None (no
    gh) checks none, as the hold row already says gh isn't installed; a failed read is a WARN"""
    if hub is None or not settings.environments:
        return []
    label = settings.operate.incident_label
    try:
        found = hub.open_labelled_issues(label)
    except ShipmillError as exc:
        return [Row(Status.WARN, INCIDENTS_ROW, f"can't read the open issues labelled {label}: {exc}")]
    return [
        Row(
            Status.WARN,
            INCIDENTS_ROW,
            f"#{issue.number} is open with the {label} label and no incident pair, so shipmill operate doesn't"
            " read it: it opens another incident, and may roll back again, while this one stands. Close it once"
            " resolved (an incident opened before spec 160 reads so)",
        )
        for issue in sorted(found, key=lambda i: i.number)
        if release_marks.incident(issue.body) is None
    ]


LEGACY_ROW = "legacy issues"  # doctor's row for an open upgrade or permission issue no reader reads (#3010)


# Each label shipmill files a config issue under, the kind of the pair that says what it asks, and
# the reader of that pair (spec 160 section 2)
LEGACY_KINDS = (
    (label_registry.UPGRADE, config_marks.UPGRADE, config_marks.upgrade),
    (label_registry.PERMISSION, config_marks.PERMISSION, config_marks.permission),
)


def legacy_rows(hub: Hub | None) -> list[Row]:
    """Spec 160 section 4, #3010: a WARN per open issue with the `shipmill-upgrade` or
    `shipmill-permission` label whose body opens with no pair of its kind, as the incidents row
    warns of an incident: one filed before spec 160 (or before spec 050's agent marker) reads so,
    since no legacy reader is kept (D-199), so a decline recorded on it may be asked again. The fix
    is to close it; the next run files one in the grammar. None (no gh) checks none; a failed read
    is a WARN"""
    if hub is None:
        return []
    rows: list[Row] = []
    for label, kind, read in LEGACY_KINDS:
        try:
            found = hub.open_labelled_issues(label)
        except ShipmillError as exc:
            rows.append(Row(Status.WARN, LEGACY_ROW, f"can't read the open issues labelled {label}: {exc}"))
            continue
        rows.extend(
            Row(
                Status.WARN,
                LEGACY_ROW,
                f"#{issue.number} is open with the {label} label and no {kind} pair, so no reader reads it (a"
                f" {kind} issue filed before spec 160 reads so): a decline recorded on it isn't kept. Close it;"
                " the next run files one shipmill reads",
            )
            for issue in sorted(found, key=lambda i: i.number)
            if read(issue.body) is None
        )
    return rows


LABELS_ROW = "labels"  # doctor's block for the labels the registry wants (spec 128)


def label_rows(settings: Settings, hub: Hub | None, registry: Registry, cli: str) -> list[Row]:
    """Spec 128: one read of the repository's labels with their descriptions, and one search of
    the open items per deprecated label. A WARN per label the registry wants under the config
    and the repository lacks, naming the create command with the registry's color and
    description (shipmill gh with [agents] app_id, the person's gh without, D-54); one per label
    whose description is one of its record's former ones, naming the edit command; and one per
    deprecated label open items carry, naming its spec and up to ten of them. decided is the
    decisions block's (S-030-19), so it is never warned here too. Otherwise one PASS. None (no
    gh) checks none, as the hold row already says gh isn't installed; a failed read is a WARN"""
    if hub is None:
        return []
    try:
        have = {LabelName(label.name): label for label in hub.described_labels()}
    except ShipmillError as exc:
        return [Row(Status.WARN, LABELS_ROW, f"can't read the labels: {exc}")]
    app = settings.agents is not None and settings.agents.app_id is not None
    gh = f"{cli} gh" if app else "gh"
    rows: list[Row] = []
    wanted = [label for label in wanted_labels(settings, registry) if label.name != LabelName(DECIDED_LABEL)]
    for label in wanted:
        if label.name in have:
            continue
        create = shlex.join(
            [
                *gh.split(),
                "label",
                "create",
                str(label.name),
                "--color",
                label.color,
                "--description",
                label.description,
            ]
        )
        detail = (
            f"no {label.name} label, which shipmill reads or writes: create it with `{create}`,"
            " or run shipmill-setup's setup_state.py --fix"
        )
        rows.append(Row(Status.WARN, LABELS_ROW, detail))
    for held in sorted(have.values(), key=lambda h: LabelName(h.name).key):
        known = registry.covering(held.name)
        if known is None or isinstance(known.identity, Prefix):
            continue
        if held.description not in {str(former) for former in known.former}:
            continue
        edit = shlex.join([*gh.split(), "label", "edit", held.name, "--description", str(known.description)])
        detail = (
            f"the {held.name} label's description {held.description!r} is one shipmill wrote before; the registry's"
            f" is {str(known.description)!r}: update it with `{edit}`"
        )
        rows.append(Row(Status.WARN, LABELS_ROW, detail))
    for record in registry:
        if record.deprecated is None:
            continue
        for name in record.names:
            try:
                found = hub.open_labelled(name)
            except ShipmillError as exc:
                rows.append(Row(Status.WARN, LABELS_ROW, f"can't read the open items labelled {name}: {exc}"))
                continue
            if not found.total:
                continue
            shown = ", ".join(f"#{n}" for n in found.numbers)
            more = found.total - len(found.numbers)
            detail = (
                f"{found.total} open {'item carries' if found.total == 1 else 'items carry'} the {name} label,"
                " deprecated by spec"
                f" {record.deprecated.spec} (#{record.deprecated.issue}, D-249): {shown}"
                + (f" and {more} more" if more > 0 else "")
            )
            rows.append(Row(Status.WARN, LABELS_ROW, detail))
    if not rows:
        rows.append(Row(Status.PASS, LABELS_ROW, f"all {len(wanted)} wanted labels exist"))
    return rows
