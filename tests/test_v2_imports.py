"""Spec 166 section 3: the import test. It reads the imports of every module of the v2 packages,
`views/` included, with an AST walk (type-only imports under `TYPE_CHECKING` and imports
inside functions included), and holds the layer rules of `docs/v2-architecture.md` section 2.

A top-level name is a v2 layer only once it is a package: a flat module of the name is a module of
the old tree, which a v2 module imports through `ALLOWED` alone.

The three lists only shrink: an entry no import uses fails the test. A build pull request that
needs another entry adds it with its reason and the phase that removes it"""

import ast
import dataclasses
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill import commands, domain, errors

SRC = Path(__file__).resolve().parent.parent / "src" / "shipmill"

LAYERS = ("domain", "ops", "policy", "forge", "store", "host", "present", "commands", "views")
"""The v2 layers, each a package"""

ALLOWED: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    (
        "shipmill.forge.gh_call",
        "shipmill.gh_call",
        (),
        "gh_call.py's rules hand a gh call with no runner of its own to gh_call.run, which passes the host's"
        " state folder to forge.call (F-5), inside a function as before the lift; removed when the old"
        " tree's callers of gh_call.run call forge.call with the folder, 4.1 to 4.5 (F-8)",
    ),
    (
        "shipmill.policy.agents",
        "shipmill.cli_command",
        (),
        "the CLI's form a [product] refusal names (#236), the package root's; removed when the hint's form"
        " moves with setup's commands, 4.5",
    ),
    (
        "shipmill.commands.script_plans",
        "shipmill.cli_command",
        (),
        "the CLI's form a broken direction's refusal names (#223), the package root's; removed when the hint's"
        " form moves with setup's commands, 4.5",
    ),
    (
        "shipmill.policy.settings",
        "shipmill.cli_command",
        (),
        "the CLI's form of `upgrade`, which an unknown key's refusal names; removed when the hint's form moves"
        " with setup's commands, 4.5",
    ),
    (
        "shipmill.forge.product_home",
        "shipmill.cli_command",
        (),
        "the CLI's form a broken direction's refusal names (#223), the package root's; removed when the hint's"
        " form moves with setup's commands, 4.5",
    ),
    (
        "shipmill.host.git",
        "shipmill.config",
        ("branch_in",),
        "the `branch` a config's text sets, read with no `requires` check (#694), which `config.policy_branch`"
        " reads too. Removed by 4.4, when the releases' readers of one key move to `policy`",
    ),
    (
        "shipmill.host.checkout",
        "shipmill.cli_command",
        (),
        "the same, for the checkout's own direction. Removed by 4.5",
    ),
    (
        "shipmill.host.merge_base",
        "shipmill.cli_command",
        (),
        "the same, for the merge gate's stop on a broken direction. Removed by 4.5",
    ),
    (
        "shipmill.commands.script_retro_proposal",
        "shipmill.cli_command",
        (),
        "the CLI's form a proposal's malformed pair names, the package root's; removed when the hint's form"
        " moves with setup's commands, 4.5",
    ),
    (
        "shipmill.policy.legacy",
        "shipmill.refused",
        (),
        "the old reader's wrapper (spec 166 section 6): `Settings.load` and `.parse`, `AgentsConfig.parse` and"
        " `.load`, `read_prompt` and `SOAK_REMOVED` hand to it inside functions, so `policy/` holds no catalogued"
        " key. Removed by 4.6, with the old reader",
    ),
    *(
        (
            "shipmill.forge.person_reads",
            f"shipmill.{old}",
            names,
            "the read token a person's read commands mint (spec 112): the App's id, its key and API, and the"
            " tick's settling, shared with the gate and `status`. Removed when those move, 4.4 and 4.5",
        )
        for old, names in (
            ("agents", ("app_id_of",)),
            ("app", ("APP_KEY", "Api", "Openssl", "Signer", "UrllibApi")),
            ("tick_read", ("TickReads", "no_state", "reads_line", "settle")),
        )
    ),
    (
        "shipmill.commands.states",
        "shipmill.walk",
        ("TIERS",),
        "the walk's tiers, whose sixth lists the kinds `states` prints a row for (S-129-8). Removed by 4.3, the gate",
    ),
    (
        "shipmill.store.gates",
        "shipmill.launchd",
        ("SANDBOX_FLAG", "gate_repos", "loaded", "read_job"),
        "the host's gate jobs, read from their plists as `launchd install` writes them, and the flag that"
        " gives a job the sandbox; it imports no gate. Removed by 4.5, with setup's `launchd`",
    ),
    *(
        (
            "shipmill.store.gates",
            "shipmill.claude_token",
            names,
            "the credential a gate job's sessions read (specs 035 and 100), which status and doctor show and the"
            " tick reads; lifted from `gate` (spec 169, slice 20). Removed by 4.4, the gate's pass",
        )
        for names in (
            ("HOST",),
            ("KEY_FLAG", "ApiKey", "Credential", "KeySource", "TokenFs", "TokenRefused", "inspect", "job_source"),
        )
    ),
    *(
        (
            "shipmill.forge.milestone_reads",
            f"shipmill.{old}",
            names,
            "the release planner's milestone findings at the branch releases land on, which `milestones` prints"
            " (spec 022), some imported inside the function that needs them; moved out of `status` (spec 169,"
            " slice 20). Removed by 4.4, the releases",
        )
        for old, names in (
            ("github", ("GitHub",)),
            ("planner", ("MilestoneFinding",)),
            ("planner", ("MilestoneMissing", "MilestoneOvertaken", "MilestoneReleased", "MilestoneWaiting")),
            ("planner", ("Planner",)),
            ("agents", ("app_id_of",)),
        )
    ),
    *(
        (
            "shipmill.commands.status",
            f"shipmill.{old}",
            names,
            f"{why}. Removed by {phase}",
        )
        for old, names, why, phase in (
            ("cli_command", (), "the CLI's form a fix names (#236), the package root's", "4.5"),
            ("agent_as_person", ("NAME",), "spec 012's check of agent-marked items under a person's login", "4.5"),
            ("agent_as_person", ("Flagged",), "spec 012's check of agent-marked items under a person's login", "4.5"),
            ("agent_as_person", ("read",), "spec 012's check of agent-marked items under a person's login", "4.5"),
            (
                "app",
                ("Identity", "default_key"),
                "the App check's identity and the key it reads, the App reader's (spec 005)",
                "4.5, with setup's App commands",
            ),
            (
                "app",
                ("BOT_IDS", "BotIds", "Openssl", "UrllibApi", "app_check", "app_login"),
                "the App check and the bot's login, signed at the call (#694) with the gate's cached bot ids"
                " (#1034), imported inside the function that needs them",
                "4.5, with setup's App commands",
            ),
            ("catch_up", ("Main",), "the landing branch against GitHub's, as the gate's catch-up reads it", "4.3"),
            ("catch_up", ("read_main",), "the same", "4.3"),
            ("plugin", ("GateCli",), "the version the gate last ran as, with its fix (S-031-17)", "4.4, the gate"),
            (
                "upgrades",
                ("Offer", "Proposals", "offers", "pending"),
                "spec 014's pending config upgrades and the last sweep's proposal",
                "4.5, with `upgrade`",
            ),
            (
                "github",
                ("UPGRADE_LABEL", "labelled_command", "parse_labelled"),
                "the shipmill-upgrade issues' read, imported inside the function",
                "4.5, with `upgrade`",
            ),
        )
    ),
    *(
        (f"shipmill.{module}", f"shipmill.{old}", names, f"{why}. Removed by {phase}")
        for module, old, names, why, phase in (
            ("policy.gate_job", "app", ("Identity",), "the App check's identity (spec 005)", "4.5"),
            (
                "policy.gate_job",
                "claude_token",
                ("Credential",),
                "the credential the gate's sessions read",
                "4.4, the gate's pass",
            ),
            ("policy.gate_job", "plugin", ("GateCli",), "the version the gate last ran as (S-031-17)", "4.4, the gate"),
            ("policy.gate_job", "upgrades", ("Proposals",), "the last sweep's config-upgrade proposal", "4.5"),
            (
                "ops.host_checks",
                "catch_up",
                ("Main",),
                "the landing branch against GitHub's, as the gate's catch-up reads it",
                "4.3",
            ),
            ("ops.host_checks", "claude_auth", ("FIX",), "the fix a gate log's CLAUDE_AUTH line names", "4.4"),
            ("ops.host_checks", "claude_auth", ("MISSING_FIX",), "the same", "4.4"),
            ("ops.host_checks", "claude_token", ("FIX_SHAPE",), "the fixes a gate log's token lines name", "4.4"),
            ("ops.host_checks", "claude_token", ("REJECTED",), "the same", "4.4"),
            (
                "ops.host_checks",
                "claude_token",
                ("KeySource", "shown"),
                "the credential's kind and path, as the gate check shows them",
                "4.4",
            ),
            ("ops.host_checks", "launchd", ("label",), "the gate job's launchd label, which a fix names", "4.5"),
            ("ops.host_checks", "plugin", ("GateCli",), "the version the gate last ran as, with its fix", "4.4"),
            (
                "store.gate_job",
                "app",
                ("Identity", "default_key"),
                "the App check's identity and the key it reads (spec 005)",
                "4.5, with setup's App commands",
            ),
            (
                "store.gate_job",
                "claude_token",
                ("HOST", "TokenFs"),
                "the files the gate's credential is read from",
                "4.4, the gate's pass",
            ),
            ("store.gate_job", "launchd", ("label",), "the gate job's label, which names its plist", "4.5"),
            (
                "store.gate_job",
                "launchd",
                ("gate_cli", "read_job"),
                "the gate's own CLI's install, read from its job (S-031-17), imported inside the function",
                "4.5, with setup's `launchd`",
            ),
            ("store.gate_job", "plugin", ("GateCli",), "the version the gate last ran as, with its fix", "4.4"),
            (
                "store.gate_job",
                "plugin",
                ("CLI_RECORD", "load_cli"),
                "the gate's record of that version, imported inside the function that reads it",
                "4.4, the gate's pass",
            ),
            (
                "store.launches",
                "claude_pause",
                ("NAMED",),
                "the pauses a session's end names, which a launch's record holds",
                "4.3, the gate",
            ),
            ("commands.factory", "cli_command", (), "the CLI's form a fix names (#236), the package root's", "4.5"),
            (
                "commands.factory",
                "catch_up",
                ("Main", "read_main"),
                "the landing branch against GitHub's, as the gate's catch-up reads it",
                "4.3",
            ),
            ("commands.factory", "plugin", ("GateCli",), "the version the gate last ran as, with its fix", "4.4"),
            (
                "commands.factory",
                "worktrees",
                ("Judged", "Verdict"),
                "`shipmill worktrees`'s judging, which the worktrees check reads",
                "4.3, the gate",
            ),
            (
                "commands.factory",
                "worktrees",
                ("ClaudeSessions", "judge"),
                "the same, imported inside the function that reads it",
                "4.3, the gate",
            ),
            (
                "commands.factory",
                "github",
                ("GhCli",),
                "the pull requests the judging asks for, imported inside the function that needs it",
                "4.3, the gate",
            ),
        )
    ),
    (
        "shipmill.store.gates",
        "shipmill.app",
        ("default_key",),
        "where the App's key lives when the gate's job names none, imported inside the function that needs it."
        " Removed by 4.5, with setup's App commands",
    ),
    (
        "shipmill.store.walk_records",
        "shipmill.upgrades",
        ("Proposals",),
        "what `sweep.json` keeps of the weekly config upgrade (spec 047). Removed by 4.3, spec 173's slice 13,"
        " which moves the proposal",
    ),
    (
        "shipmill.store.walk_records",
        "shipmill.permission_notice",
        ("Notice",),
        "what `sweep.json` keeps of the permission notice (spec 060). Removed by 4.3, spec 173's slice 13, which"
        " moves the notice",
    ),
    (
        "shipmill.store.gate_snapshot",
        "shipmill.item_status",
        ("parse_issues",),
        "the triage lines `snapshot.json` keeps, one issue each. Removed by 4.3, spec 173's slice 22",
    ),
    (
        "shipmill.host.spec_tree",
        "shipmill.scripts",
        ("specs",),
        "a spec's format, as `specs.py check` reads it, and the module its checks run as in a child. Removed by 4.6,"
        " with the old tree",
    ),
    (
        "shipmill.commands.marker_render",
        "shipmill.cli_command",
        (),
        "the CLI's form a refusal names (#236), the package root's, as `policy.agents` reads it. Removed by 4.5",
    ),
    (
        "shipmill.ops.item_answer",
        "shipmill.start",
        (),
        "the start predicate, whose record is `domain.gate.start_record`'s and whose clauses the gate's walk asks too"
        " (spec 130). Removed by 4.3, the gate",
    ),
    (
        "shipmill.ops.item_answer",
        "shipmill.item_records",
        ("note_waits",),
        "what an issue's state note says it waits on, as the gate's walk reads it (S-094-3). Removed by 4.3, the gate",
    ),
    (
        "shipmill.ops.item_answer",
        "shipmill.cli_command",
        (),
        "the CLI's form a refusal names (#236), the package root's, as `policy.agents` reads it. Removed by 4.5",
    ),
    (
        "shipmill.commands.claim",
        "shipmill.commands.items_show",
        ("live",),
        "the issue's graph read live, which `--build` starts by (S-161-37). Removed by 4.3, when the read leaves"
        " `items_show` for a shared place",
    ),
    (
        "shipmill.commands.progress",
        "shipmill.commands.items_show",
        ("live",),
        "the item's graph read live, which `--holds` lists from (S-161-39). Removed by 4.3, when the read leaves"
        " `items_show` for a shared place",
    ),
    (
        "shipmill.commands.items_show",
        "shipmill.item_cache",
        (),
        "the item cache with the triage read's extraction of a text and its runners' kept answers, which the gate's"
        " tick and the settling writes open too. Removed by 4.3, the gate",
    ),
    (
        "shipmill.commands.items_show",
        "shipmill.state.triage",
        ("LiveWork", "roles_table"),
        "the reads that tell accepted work (spec 165) and the roles as the triage rules take them, imported inside the"
        " function that sets the rules. Removed by 4.6, with the old tree",
    ),
    (
        "shipmill.store.plugin_pin",
        "shipmill.bundle",
        ("skills_dir",),
        "the shipped skills' folder, beside which the plugin's plugin.json names its release. Removed by 4.5, setup",
    ),
    (
        "shipmill.host.pull_ci",
        "shipmill.workflows",
        ("events",),
        "a workflow's events, as the release workflows' reader has them. Removed by 4.4, the releases",
    ),
    (
        "shipmill.commands.script_pr__gate",
        "shipmill.item_cache",
        ("source_checkout",),
        "whether this shipmill runs from a source checkout, which keeps no verdict (S-159-3), imported inside the"
        " function that keeps one. Removed by 4.3, the gate",
    ),
    (
        "shipmill.commands.items_show",
        "shipmill.app",
        ("Openssl", "UrllibApi", "app_login"),
        "the App's own login, `GET /app` signed with its key, imported inside the function that needs it. Removed by"
        " 4.5, with setup's App commands",
    ),
    *(
        (
            module,
            "shipmill.cli_command",
            (),
            "the CLI's form a refusal names (#236), as `ops.item_answer`. Removed by 4.5",
        )
        for module in (
            "shipmill.ops.effect",
            "shipmill.ops.relay",
            "shipmill.ops.decision_answer",
            "shipmill.ops.decision_ask",
            "shipmill.ops.decision_decide",
            "shipmill.ops.decision_note",
            "shipmill.ops.decision_veto",
            "shipmill.ops.moves",
            "shipmill.ops.opportunity_moves",
            "shipmill.ops.project_moves",
            "shipmill.ops.label_move",
            "shipmill.ops.text_write",
            "shipmill.ops.progress",
            "shipmill.ops.claim",
            "shipmill.ops.readings",
            "shipmill.ops.pr_open",
            "shipmill.ops.pull_rules",
            "shipmill.ops.spec_open",
            "shipmill.ops.spec_adopt",
            "shipmill.ops.link",
            "shipmill.ops.wait",
            "shipmill.ops.project_check",
            "shipmill.ops.pool_record",
            "shipmill.ops.pool_take",
            "shipmill.ops.merge",
            "shipmill.forge.writer",
            "shipmill.forge.gh_merge",
            "shipmill.forge.gh_landing",
            "shipmill.forge.gh_product",
            "shipmill.commands.gh",
        )
    ),
    (
        "shipmill.commands.gh",
        "shipmill.UVX",
        (),
        "the pinned CLI a refused merge's fix names (S-154-2), the package root's. Removed by 4.5, with its form",
    ),
    (
        "shipmill.commands.gh",
        "shipmill.refused",
        (),
        "the config's refused keys, said once per command with those the old reader says. Removed by 4.6, with it",
    ),
    (
        "shipmill.commands.gh",
        "shipmill.github",
        ("GhCli", "find_gh"),
        "gh found on PATH, and the reads of the pull request a merge names and of who decided it. Removed by 4.4,"
        " with the last caller of `GhCli`",
    ),
    (
        "shipmill.forge.gh_product",
        "shipmill.app",
        (
            "HELPERS",
            "NotInstalled",
            "cached_read_token",
            "contents",
            "mint_read",
            "read_cache",
            "require_key",
            "resolve_gh",
            "save_product_token",
            "session_key",
            "with_home",
        ),
        "the tokens over a product's repos (specs 038 and 065), and the gh behind the session's helper. Removed by"
        " 4.5, with setup's App commands",
    ),
    *(
        ("shipmill.forge.writer", f"shipmill.{old}", names, f"{why}. Removed by {phase}")
        for old, names, why, phase in (
            (
                "agents",
                ("GhIdentity", "gh_identity_of", "identity_choices"),
                "whom the repo's config lets agents write as (specs 012 and 037), read by the old reader",
                "4.5, with setup's commands",
            ),
            (
                "app",
                (
                    "APP_KEY",
                    "CACHE",
                    "Api",
                    "NotInstalled",
                    "Openssl",
                    "Signer",
                    "UrllibApi",
                    "app_login",
                    "app_token",
                    "bot_id",
                    "product_cache",
                    "product_token",
                    "require_key",
                    "session_key",
                    "with_home",
                ),
                "the App's key, its login and the installation token a write goes out with (spec 005)",
                "4.5, with setup's App commands",
            ),
            (
                "app_login",
                ("AsApp", "UrllibWeb", "UserLogin", "Web", "decider_token"),
                "the decider's own token (spec 051)",
                "4.5, with `app-login`",
            ),
            ("app_login", ("Writer",), "the same", "4.5, with `app-login`"),
        )
    ),
    (
        "shipmill.forge.item_hub",
        "shipmill.github",
        ("comment_edited", "commented", "created", "item_closed", "write_answer"),
        "how GitHub's answer to a write reads, which `GhCli`'s own writes read too. Removed by 4.4, the releases",
    ),
    (
        "shipmill.forge.pool_hub",
        "shipmill.github",
        ("item_closed",),
        "how GitHub gives an issue's close, as `forge.item_hub` reads it. Removed by 4.4, the releases",
    ),
    (
        "shipmill.commands.entry",
        "shipmill.cli",
        (),
        "the entry point hands a command that hasn't moved to `cli.run`, imported inside the function so a moved"
        " command never loads it (D-224 (5)). Removed by 4.6, with the old CLI",
    ),
    (
        "shipmill.policy.change_base",
        "shipmill.workflows",
        ("WORKFLOWS_DIR",),
        "the workflows' folder, as the release workflows' reader has it. Removed by 4.4, the releases",
    ),
    (
        "shipmill.host.change_base",
        "shipmill.cli_command",
        (),
        "the CLI's form the refusal of a broken REVIEW.md or a missing ref names. Removed when the hint's form"
        " moves with setup's commands, 4.5",
    ),
    (
        "shipmill.host.change_base",
        "shipmill.review",
        ("parse",),
        "whether a REVIEW.md parses, as the review commands say (D-28). Removed by 4.5",
    ),
    (
        "shipmill.host.change_base",
        "shipmill.workflows",
        ("is_workflow",),
        "which paths are workflows, as the release workflows' reader has it. Removed by 4.4, the releases",
    ),
    (
        "shipmill.ops.area_record",
        "shipmill.github",
        ("AuthoredIssue", "Deployment", "DeploymentState", "DeploymentStatus"),
        "the incident and deployment records `GhCli` returns. Removed by 4.4, with operate",
    ),
    (
        "shipmill.ops.area_record",
        "shipmill.release_marks",
        ("incident",),
        "the incident pair's reader, which operate writes and reads. Removed by 4.4, with operate",
    ),
    (
        "shipmill.ops.classify",
        "shipmill.workflows",
        ("has_environment", "is_workflow"),
        "whether a workflow deploys, as the release workflows' reader has it. Removed by 4.4, the releases",
    ),
    (
        "shipmill.ops.deploy_step",
        "shipmill.workflows",
        ("Job", "is_workflow", "jobs"),
        "a workflow's jobs, as the release workflows' reader has them. Removed by 4.4, the releases",
    ),
    (
        "shipmill.ops.spec_approval",
        "shipmill.github",
        ("Missing",),
        "the 404 `GhCli` raises for an issue that is gone. Removed by 4.4, with the last caller of `GhCli`",
    ),
    (
        "shipmill.commands.decide_classify",
        "shipmill.merge_checks",
        (),
        "the required checks' reading, which `merge-checks` prints (spec 080). Removed by 4.5, with that command",
    ),
    (
        "shipmill.commands.decide_classify",
        "shipmill.landing",
        ("GhRules", "RulesReader"),
        "the branch rules' reader, which `merge-checks` shares. Removed by 4.5, with that command",
    ),
    (
        "shipmill.commands.decide_classify",
        "shipmill.github",
        ("GhCli",),
        "the pull request's and the production record's reads. Removed by 4.4, with operate's",
    ),
    (
        "shipmill.commands.decide_record",
        "shipmill.github",
        ("GhCli",),
        "the incidents' and deployments' reads, which operate makes too. Removed by 4.4, with operate",
    ),
    (
        "shipmill.commands.usage",
        "shipmill.claude_auth",
        ("EnvAuthRunner", "run_auth_in"),
        "the runner of `claude` with a chosen environment, the gate's. Removed by 4.4, the gate's pass",
    ),
    (
        "shipmill.commands.usage",
        "shipmill.claude_pause",
        ("Fanout", "Window", "usage_text", "usage_windows"),
        "the `/usage` probe and its windows, which the gate's credential pause reads (spec 089). Removed by 4.4,"
        " the gate's pass",
    ),
    (
        "shipmill.forge.product_home",
        "shipmill.app",
        (
            "APP_KEY",
            "Api",
            "NotInstalled",
            "Openssl",
            "Signer",
            "UrllibApi",
            "cached_read_token",
            "contents",
            "install_fix",
            "mint_read",
            "read_cache",
            "require_key",
            "save_product_token",
            "session_key",
        ),
        "the App's token over the product's home, minted and cached by the App's reader (spec 065). Removed by"
        " 4.5, setup and the rest",
    ),
    (
        "shipmill.forge.product_gh",
        "shipmill.plugin_pin",
        ("plugin_version",),
        "the release the plugin pins, whose `gh --product` reads the product's other repos (spec"
        " 065). Removed by 4.5, setup and the rest",
    ),
    (
        "shipmill.commands.state_watch",
        "shipmill.bundle",
        ("skills_dir",),
        "the shipped skills' folder, whose scripts a row's fix names and whose names a shadowing copy has. Removed"
        " by 4.5, setup and the rest",
    ),
    (
        "shipmill.commands.state_watch",
        "shipmill.release_marks",
        ("incident", "proposal"),
        "the pairs an incident's and a proposal's body opens with, whose writers it holds too. Removed by 4.4, the"
        " releases",
    ),
    (
        "shipmill.commands.state_watch",
        "shipmill.script_commands",
        ("CHAINS_SCRIPT", "TRENDS_SCRIPT", "child_failure"),
        "why a child command failed, and the scripts' paths a row's fix names. Removed by 4.6, with the old CLI",
    ),
    (
        "shipmill.commands.state_watch",
        "shipmill.thread_output",
        ("Pool", "captured"),
        "a thread's own output, for the scripts the watch still runs in this process. Removed by 4.6, with the"
        " last of them",
    ),
    (
        "shipmill.commands.state_watch",
        "shipmill.scripts",
        ("precheck", "specs"),
        "the pre-check that tells whether a snapshot is fresh, and `script specs`. Removed as each moves: `precheck`"
        " by 4.3, with the tick, and `specs` by 4.5, with the checks of a repo's own files",
    ),
    (
        "shipmill.forge.fleet_reads",
        "shipmill.plugin_pin",
        ("shipmill_cli",),
        "the CLI the plugin pins, which reads a clone's roles (#1409). Removed by 4.5, setup",
    ),
    (
        "shipmill.forge.fleet_reads",
        "shipmill.script_commands",
        ("SCRIPT", "STATE", "child", "child_failure"),
        "the command line of a shipmill command run in a child, and why one failed. Removed by 4.6, with the old CLI",
    ),
)
"""`(v2 module, old module, names, reason)`: an old flat module a v2 module still imports, each
named with the phase that removes it (spec 166 section 3)"""

RE_ALLOWED: tuple[tuple[str, str], ...] = (
    ("shipmill.domain.marks.codec", "the marker codec: keys' value shapes and the visible lines' templates (M-3)"),
    ("shipmill.domain.grammar", "refs, ids, logins, SHAs, times, dates, owner/name (M-2, R-7)"),
    ("shipmill.domain.gate.decision_log", "the decisions log's lines, a repo file and not GitHub text"),
    ("shipmill.domain.gate.patch", "git's patch of the checkout, a pin in its lines (S-122-1)"),
    ("shipmill.domain.gate.same_spec", "a spec file's headings, criteria and placeholders (D-81)"),
    (
        "shipmill.domain.gate.spec_text",
        "a spec file's lines and the names of the tests that prove it, files of the repo (spec 030)",
    ),
    (
        "shipmill.domain.items.closing",
        "a closing keyword in a commit, a title or a body to be sent (D-79, D-227)",
    ),
    (
        "shipmill.domain.items.plan_section",
        "a body's `## ` headings and fences: a pull request's `## Plan`, a goal's plan (D-224)",
    ),
    (
        "shipmill.domain.items.pool_text",
        "an item's prose, compared and never read for a state: its phrases, code spans and sentences (S-145-3)",
    ),
    ("shipmill.domain.items.pool_record", "the pool review's own record: its event lines and a decline's choice"),
    ("shipmill.domain.gate.claim", "the claim ref's commit message, a git object and not GitHub text (C-8)"),
    ("shipmill.commands.state_triage", "the pattern `--stable-tag-regex` gives"),
    ("shipmill.commands.state_intake", "the pattern `--stable-tag-regex` gives"),
    ("shipmill.commands._script_fleet.waiting", "the watch's and the triage read's own printed details (S-069-1)"),
    ("shipmill.forge.chain_reads", "GitHub's error naming a relation its schema lacks, and gh's `HTTP 404`"),
    ("shipmill.ops.host_checks", "a gate log's lines, as the gate check reads them (spec 009)"),
    ("shipmill.store.gate_job", "a gate log's lines and launchd's (spec 009)"),
    ("shipmill.host.repo_checkout", "the origin's URL against the repo named"),
    ("shipmill.host.git", "git's own text: its errors, a subject's `(#N)`, the branch `git ls-remote --symref` names"),
    ("shipmill.host.pull_branch", "the branch `git ls-remote --symref` names (#1091)"),
    (
        "shipmill.commands.status",
        "a row's `#N` and parked parts, a dropped flag's item (spec 009)",
    ),
    ("shipmill.forge.pinned_cli", "uv's error for a version its index doesn't list (#597)"),
    ("shipmill.domain.release.version", "version strings (spec 166 section 3)"),
    ("shipmill.host.gitleaks", "gitleaks' version line (S-081-7)"),
    ("shipmill.forge.triage_answers", "GitHub's GraphQL errors: a field its schema lacks, an alias that is gone"),
    ("shipmill.host.push", "git's patch hunks and remote URLs (S-081-9)"),
    ("shipmill.policy.private_file", "a TOML key's first part, to name an unknown key's line (S-081-4)"),
    ("shipmill.store.files", "the cache's file name, its folder's path, `mount`'s lines (S-9)"),
    (
        "shipmill.forge.gh_output",
        "gh's and GitHub's text: a rate limit, a transient failure, a status line, and the words of a gh"
        " call the budget and the kinds read, an endpoint (F-9)",
    ),
    *(
        (
            f"shipmill.policy.{module}",
            f"a value of the config file's own grammar: {kind} (R-1)",
        )
        for module, kind in (
            ("agents", "a role's name, a team"),
            ("autonomy", "an environment's name"),
            ("direction", "a line of `docs/product.md`, a file of its own (spec 024, D-224)"),
            ("downstream", "a downstream's name, its owner/name"),
            ("environments", "an environment's name, a probe's name and path, a health URL, a JSON pointer"),
            ("land_window", "a land window's entry"),
            ("release", "a version line's pattern, a notice's placeholder"),
            ("requires", "a version bound"),
            ("sandbox", "a host, a user, a port"),
            ("schedule", "a lane's window"),
        )
    ),
)
"""`(module, kind of text)`: the v2 modules that import `re`, each naming the kind of text it
reads (spec 166 section 3 and 11.2)"""

TOML_ALLOWED: tuple[tuple[str, str], ...] = ()
"""`(module, reason)`: the v2 modules outside `policy` that import `tomllib` (R-14). Empty"""

MAY_IMPORT: dict[str, frozenset[str]] = {
    "domain": frozenset({"domain"}),
    "policy": frozenset({"domain", "policy"}),
    "ops": frozenset({"domain", "policy", "ops"}),
    "forge": frozenset({"domain", "policy", "forge", "host"}),
    "store": frozenset({"domain", "policy", "store"}),
    "host": frozenset({"domain", "policy", "host"}),
    "views": frozenset({"domain", "ops", "commands", "views"}),
    "present": frozenset({"present", "views"}),
    "commands": frozenset({"domain", "ops", "policy", "forge", "store", "host", "commands"}),
}
"""The v2 layers each layer may import (spec 166 section 3). `views` imports result types
(`ops`'s, a command's, and the graph's `domain` types) and declares `View`; `present` imports only
its own `Result` and `views.View`, which `PRESENT_NAMES` holds; `commands` never imports `views`,
`present`, `cli` or `gate`, save its entry point (spec 169 section 2, `RUNNER`)"""

RUNNER = "shipmill.commands.entry"
"""The one module of `commands` that prints: it may import `views`, `present` and, through
`ALLOWED`, `cli`"""

FRAME = "shipmill.commands.frame"
"""The frame of a write (spec 171 section 2), no command: every command that writes imports it"""

NEVER_IN_COMMANDS = ("shipmill.cli", "shipmill.gate")
"""The old modules no command imports, not even through an `ALLOWED` entry (S-169-1)"""

PRESENT_NAMES = frozenset({"View"})
"""The one name `present` may import from `views`"""

DOMAIN_BANNED = ("subprocess", "asyncio.subprocess", "socket", "urllib", "http", "sqlite3", "importlib")
"""What `domain` never imports, nor any module under it (`importlib`, so no import by name gets
round the rest)"""

CLOCK_AND_ENVIRONMENT = frozenset(
    {
        "os.environ",
        "os.environb",
        "os.getenv",
        "os.getenvb",
        "os.system",
        "os.popen",
        "os.fork",
        "time.time",
        "time.time_ns",
        "time.monotonic",
        "time.monotonic_ns",
        "time.perf_counter",
        "time.perf_counter_ns",
        "time.process_time",
        "time.process_time_ns",
        "time.localtime",
        "time.gmtime",
        "time.ctime",
        "time.asctime",
        "time.strftime",
        "datetime.datetime.now",
        "datetime.datetime.utcnow",
        "datetime.datetime.today",
        "datetime.date.today",
    }
)
"""A read of the clock, the environment or a process `domain` never makes, by its full dotted
name: as an import (`from os import environ`) or an attribute through any alias (`os.environ`,
`o.environ` after `import os as o`, `D.now` after `from datetime import datetime as D`)"""

CLOCK_AND_ENVIRONMENT_PREFIXES = ("os.exec", "os.spawn", "os.posix_spawn")
"""The families of process calls named by prefix (`os.execv`, `os.spawnl`)"""

PROCESS_STARTS = frozenset(
    {
        "subprocess.run",
        "subprocess.Popen",
        "subprocess.call",
        "subprocess.check_call",
        "subprocess.check_output",
        "subprocess.getoutput",
        "subprocess.getstatusoutput",
        "asyncio.create_subprocess_exec",
        "asyncio.create_subprocess_shell",
        "asyncio.subprocess.create_subprocess_exec",
        "asyncio.subprocess.create_subprocess_shell",
        "os.system",
        "os.popen",
        "os.fork",
        "os.forkpty",
    }
)
"""What starts a process, by its full dotted name, which no v2 module outside `host` does save the two
lists below (D-237); the families of `CLOCK_AND_ENVIRONMENT_PREFIXES` count too"""

GH_STARTS: tuple[tuple[str, str], ...] = (
    ("shipmill.forge.budget", "probe"),
    ("shipmill.forge.budget", "run_relayed"),
    ("shipmill.forge.budget", "spawn"),
    ("shipmill.forge.gh_call", "spawn"),
    ("shipmill.forge.gh_run", "_spawn"),
    ("shipmill.forge.gh_run", "feed_gh"),
    ("shipmill.forge.gh_run", "run_gh"),
    ("shipmill.forge.gh_run", "tee_gh"),
)
"""`(module, function)`: `forge`'s calls of gh (D-237), each with its reason in
`tests/test_s166_forge_spawns.py`"""

STARTS_ALLOWED: tuple[tuple[str, str, str], ...] = (
    (
        "shipmill.commands.state_watch",
        "spawn",
        "a child script whose gh calls go through `forge.gh_call`. Removed by 4.6, with the last of them",
    ),
    ("shipmill.forge.gate_gh", "tool_run", "`uvx shipmill` at a pinned version. Removed by 4.6, with the old tree"),
    ("shipmill.store.files", "mounts", "`mount`, which tells a network disk. Removed by 4.3, the gate's state folder"),
    ("shipmill.store.files", "state_folder", "git's common folder, where the state sits. Removed by 4.3, the same"),
    ("shipmill.store.gate_job", "host_run", "launchctl and sysctl. Removed by 4.5, with setup's `launchd`"),
    ("shipmill.store.gates", "origin_repo", "a gate checkout's origin. Removed by 4.5, with setup's `launchd`"),
    ("shipmill.store.launches", "start_time", "`ps`, a session's start. Removed by 4.3, with the live sessions"),
    ("shipmill.store.watch_host", "answer_version", "`<program> --version`. Removed by 4.5, setup"),
    ("shipmill.store.watch_host", "launchctl_print", "launchctl. Removed by 4.5, with setup's `launchd`"),
)
"""`(module, function, reason)`: the v2 functions outside `host` that start a process other than gh. The
list only shrinks: an entry whose function starts none fails (D-237)"""

HOST_GIT = "shipmill.host.git"
"""The module of `host` that imports no other of it, so a release job loads git alone (D-237)"""

HELPER_MAY_IMPORT = ("domain", "policy")
"""The v2 layers a helper module of `commands/_<owner>/` imports beside its own package (spec 170
section 3, D-226 (3)); it keeps `domain`'s bans too"""

BASE = frozenset({"errors", "grammar", "reference", "author", "leaks"})
"""The modules at the top level of `domain/` beside its `__init__.py`, what every area names
(spec 170 section 1, D-226)"""

AREAS = ("items", "marks", "gate", "measures", "release")
"""The areas of `domain/`, each a subpackage one level deep whose `__init__.py` is its docstring
alone (spec 170 section 1)"""

AREA_MAY_IMPORT: dict[str, frozenset[str]] = {
    "marks": frozenset(),
    "items": frozenset({"marks"}),
    "gate": frozenset({"items", "release"}),
    "measures": frozenset({"marks", "items"}),
    "release": frozenset(),
}
"""The areas each area imports beside itself and the base (spec 170 section 2): the item's
readers read marks; `gate_records` names a holder, a step and a version; `measured` reads
`agent_marker`, `deciders` reads `label_registry` and `weekly` reads `plan_section`. A row grows
only in a pull request that says why, and a row's area no import uses fails, as `ALLOWED`'s
entries do"""


@dataclass(frozen=True)
class Import:
    """One import a v2 module makes: its dotted target and the names it takes from it, empty for
    `import x`"""

    module: str
    target: str
    names: tuple[str, ...]
    line: int


def module_name(root: Path, path: Path) -> str:
    """`shipmill.domain.errors` for `<root>/domain/errors.py`; a package's `__init__.py` is the
    package"""
    parts = path.relative_to(root).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(("shipmill", *parts))


def v2_files(root: Path) -> Iterator[Path]:
    """Every module of the v2 layers under `root`"""
    for layer in LAYERS:
        package = root / layer
        if (package / "__init__.py").is_file():
            yield from sorted(package.rglob("*.py"))


def is_v2(root: Path, top: str) -> bool:
    """Whether `shipmill.<top>` is a v2 layer under `root`: a layer name that is a package"""
    return top in LAYERS and (root / top / "__init__.py").is_file()


def imports(root: Path, path: Path) -> Iterator[Import]:
    """Every import of the module at `path`, at any depth: a function's body and a
    `TYPE_CHECKING` block included. `from shipmill import x` names the module `shipmill.x`, and a
    relative import resolves against the module's package"""
    module = module_name(root, path)
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield Import(module, alias.name, (), node.lineno)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                anchor = package.split(".")
                if node.level > len(anchor):
                    raise ValueError(f"{path}:{node.lineno}: a relative import climbs past the shipmill package")
                anchor = anchor[: len(anchor) - (node.level - 1)]
                base = ".".join([*anchor, base]) if base else ".".join(anchor)
            names = tuple(alias.name for alias in node.names)
            if base == "shipmill":
                for name in names:
                    yield Import(module, f"shipmill.{name}", (), node.lineno)
            else:
                yield Import(module, base, names, node.lineno)


def dotted(node: ast.expr) -> tuple[str, ...]:
    """`("dt", "datetime", "now")` for `dt.datetime.now`; empty for anything but names and
    attributes"""
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        owner = dotted(node.value)
        return (*owner, node.attr) if owner else ()
    return ()


def is_clock_read(name: str) -> bool:
    """Whether the full dotted `name` reads the clock, the environment or a process"""
    return name in CLOCK_AND_ENVIRONMENT or name.startswith(CLOCK_AND_ENVIRONMENT_PREFIXES)


def clock_reads(path: Path) -> Iterator[tuple[int, str]]:
    """Each read of the clock or the environment in the module at `path`"""
    return uses(path, is_clock_read)


def is_process_start(name: str) -> bool:
    """Whether the full dotted `name` starts a process"""
    return name in PROCESS_STARTS or name.startswith(CLOCK_AND_ENVIRONMENT_PREFIXES)


def function_at(path: Path, line: int) -> str:
    """The name of the innermost function around `line` of the module at `path`; `<module>` for none"""
    around = [
        node
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path)))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.lineno <= line <= (node.end_lineno or 0)
    ]
    return max(around, key=lambda node: node.lineno).name if around else "<module>"


def host_faults(
    root: Path,
    gh_starts: Sequence[tuple[str, str]] = GH_STARTS,
    starts_allowed: Sequence[tuple[str, str, str]] = STARTS_ALLOWED,
) -> list[str]:
    """S-173-4: every break of D-237's own rules under `root`, one line each: a process started outside
    `host` by a function neither list names, an entry whose function starts none, and an import of
    another module of `host` by `host.git`"""
    found: list[str] = []
    listed = {*gh_starts, *((module, function) for module, function, _ in starts_allowed)}
    used: set[tuple[str, str]] = set()
    for path in v2_files(root):
        module = module_name(root, path)
        if layer_of(module) == "host":
            continue
        for line, name in uses(path, is_process_start):
            site = (module, function_at(path, line))
            used.add(site)
            if site not in listed:
                found.append(f"{path.relative_to(root.parent)}:{line}: {'.'.join(site)} starts a process ({name})")
    found += [f"{'.'.join(site)} is listed and starts no process" for site in sorted(listed - used)]
    git = root / "host" / "git.py"
    if git.is_file():
        for imp in imports(root, git):
            if under(imp.target, ("shipmill.host",)):
                found.append(f"{git.relative_to(root.parent)}:{imp.line}: {HOST_GIT} imports {imp.target}")
    return found


def uses(path: Path, wanted: Callable[[str], bool]) -> Iterator[tuple[int, str]]:
    """Each use in the module at `path` of a full dotted name `wanted` takes, as an import of the
    name or an attribute naming it, the attribute's first name resolved through the module's
    import aliases (one table for the whole module, which errs strict)"""
    nodes = list(ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))))
    bound: dict[str, str] = {}
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bound[alias.asname] = alias.name
                else:
                    top = alias.name.partition(".")[0]
                    bound[top] = top
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                bound[alias.asname or alias.name] = full
                if wanted(full):
                    yield node.lineno, full
    for node in nodes:
        if isinstance(node, ast.Attribute):
            chain = dotted(node)
            if len(chain) >= 2:
                full = ".".join((bound.get(chain[0], chain[0]), *chain[1:]))
                if wanted(full):
                    yield node.lineno, full


def layer_of(module: str) -> str:
    """`domain` for `shipmill.domain.errors`, `views` for `shipmill.views.base`"""
    return module.split(".")[1]


def under(target: str, roots: Sequence[str]) -> bool:
    """Whether the dotted `target` is one of `roots` or a module under one"""
    return any(target == root or target.startswith(f"{root}.") for root in roots)


def covers(names: tuple[str, ...], imported: tuple[str, ...]) -> bool:
    """Whether an `ALLOWED` entry naming `names` covers an import taking `imported`: an entry with
    no names covers the whole module's import alone, and one with names covers only an import of
    some of them, never the whole module"""
    if not names:
        return not imported
    return bool(imported) and set(imported) <= set(names)


def beyond_results(root: Path, imp: Import) -> str | None:
    """S-169-8: what an import of `commands` takes beyond what its importer may: a view takes
    result types alone, another command those and `read`, by name; None when it is within. The
    package `shipmill.commands` itself holds what every command shares"""
    within = imp.target.split(".")[2:]
    if not within:  # `from shipmill.commands import arguments`, or a command's module taken whole
        if layer_of(imp.module) == "views":
            return "more than a result type of its command's module"
        whole = [name for name in imp.names if (root / "commands" / f"{name}.py").is_file()]
        return f"the module {whole[0]} whole" if whole else None
    if imp.target == FRAME and layer_of(imp.module) == "commands":
        return None
    if imp.target == RUNNER:
        return "the runner"
    if not imp.names:
        return "the module whole"
    beyond = [name for name in imp.names if not is_type_name(name)]
    if layer_of(imp.module) == "commands":
        beyond = [name for name in beyond if name != "read"]
    return ", ".join(beyond) or None


def is_type_name(name: str) -> bool:
    """`BudgetSpend`, a type by its spelling, and not `read` or `NAME`"""
    return name[0].isupper() and not name.isupper()


def helper_owner(module: str) -> str | None:
    """S-170-6: `history` for `shipmill.commands._history` or a module under it, the owner of the
    helper package it is in; None for any other module"""
    parts = module.split(".")
    if len(parts) > 2 and parts[1] == "commands" and parts[2].startswith("_") and len(parts[2]) > 1:
        return parts[2][1:]
    return None


def helpers_taken(imp: Import) -> tuple[str, ...]:
    """The owners of the helper packages an import takes: `history` for an import of
    `shipmill.commands._history.chart` or `from shipmill.commands import _history`"""
    owner = helper_owner(imp.target)
    if owner is not None:
        return (owner,)
    if imp.target == "shipmill.commands":
        return tuple(name[1:] for name in imp.names if name.startswith("_") and len(name) > 1)
    return ()


def owns(module: str, owner: str) -> bool:
    """S-170-6: whether `module` may import the helper package of `owner`: a module of that package,
    or a command whose module name is the owner or starts with the owner and `_`"""
    if helper_owner(module) is not None:
        return helper_owner(module) == owner
    parts = module.split(".")
    if len(parts) != 3 or parts[1] != "commands":
        return False
    return parts[2] == owner or parts[2].startswith(f"{owner}_")


def folder_faults(root: Path) -> list[str]:
    """S-170-5: each top-level module of `commands/` whose name starts with `_`, `__init__.py`
    aside, and each subpackage not named `_<owner>` for an owner that begins at least one command's
    module name, word for word"""
    folder = root / "commands"
    if not (folder / "__init__.py").is_file():
        return []
    names = [name for name in commands.modules(folder).values() if not name.startswith("_")]
    found = []
    for path in sorted(folder.iterdir()):
        rel = path.relative_to(root.parent)
        if path.is_file() and path.suffix == ".py" and path.stem.startswith("_") and path.stem != "__init__":
            found.append(f"{rel}: a top-level module of commands/ named with a leading _; a helper is a package")
        elif path.is_dir() and path.name != "__pycache__":
            owner = path.name[1:] if path.name.startswith("_") else ""
            if not owner or not any(name == owner or name.startswith(f"{owner}_") for name in names):
                found.append(f"{rel}: a subpackage of commands/ not named _<owner> for an owner of a command's name")
    return found


def cycles(edges: dict[str, set[str]]) -> list[str]:
    """Each command module that imports itself through others, with the way round"""
    found = []
    for start in sorted(edges):
        ways: list[tuple[str, ...]] = [(start, target) for target in sorted(edges[start])]
        seen: set[str] = set()
        while ways:
            way = ways.pop()
            if way[-1] == start:
                found.append(f"commands import each other in a cycle: {' -> '.join(way)}")
                break
            if way[-1] not in seen:
                seen.add(way[-1])
                ways += [(*way, target) for target in sorted(edges.get(way[-1], ()))]
    return found


def violations(
    root: Path,
    allowed: Sequence[tuple[str, str, tuple[str, ...], str]] = ALLOWED,
    re_allowed: Sequence[tuple[str, str]] = RE_ALLOWED,
    toml_allowed: Sequence[tuple[str, str]] = TOML_ALLOWED,
) -> list[str]:
    """Every break of section 3's rules in the v2 modules under `root`, and every list entry no
    import uses, one line each"""
    found: list[str] = []
    used_allowed: set[int] = set()
    re_users: set[str] = set()
    toml_users: set[str] = set()
    edges: dict[str, set[str]] = {}
    for path in v2_files(root):
        rel = path.relative_to(root.parent)
        helper = helper_owner(module_name(root, path))
        pure = "domain" if layer_of(module_name(root, path)) == "domain" else "helper" if helper else None
        for imp in imports(root, path):
            layer = layer_of(imp.module)
            where = f"{rel}:{imp.line}"
            if under(imp.target, ("re",)):
                re_users.add(imp.module)
                if imp.module not in {module for module, _ in re_allowed}:
                    found.append(f"{where}: {imp.module} imports re, and RE_ALLOWED doesn't name it")
            if under(imp.target, ("tomllib",)):
                toml_users.add(imp.module)
                if layer != "policy" and imp.module not in {module for module, _ in toml_allowed}:
                    found.append(f"{where}: {imp.module} imports tomllib outside policy and TOML_ALLOWED")
            if pure and under(imp.target, DOMAIN_BANNED):
                found.append(f"{where}: {pure} module {imp.module} imports {imp.target}")
            if not under(imp.target, ("shipmill",)):
                continue
            parts = imp.target.split(".")
            top = parts[1] if len(parts) > 1 else ""
            taken = helpers_taken(imp)
            if helper is not None:  # S-170-6: domain, policy and its own package alone; no command, no cycle edge
                own = bool(taken) and set(taken) == {helper}
                own = own and (helper_owner(imp.target) is not None or all(n.startswith("_") for n in imp.names))
                if not own and not (is_v2(root, top) and top in HELPER_MAY_IMPORT):
                    found.append(
                        f"{where}: helper module {imp.module} imports {imp.target}, beyond domain, policy and its own"
                        " package"
                    )
                continue
            if taken:  # S-170-6: only its owners' commands take a helper, never through beyond_results
                for owner in taken:
                    if not owns(imp.module, owner):
                        found.append(
                            f"{where}: {layer} module {imp.module} imports the helper shipmill.commands._{owner},"
                            f" which only a command named {owner} or {owner}_* and its own package import"
                        )
                rest = tuple(n for n in imp.names if not n.startswith("_"))
                if helper_owner(imp.target) is not None or not rest:
                    continue
                imp = dataclasses.replace(imp, names=rest)
            if layer == "commands" and imp.module != RUNNER and under(imp.target, NEVER_IN_COMMANDS):
                found.append(f"{where}: command module {imp.module} imports {imp.target}, which no command may")
            if is_v2(root, top):
                if imp.module == RUNNER and top in ("views", "present"):
                    continue
                if top not in MAY_IMPORT[layer]:
                    found.append(f"{where}: {layer} module {imp.module} imports {imp.target} ({top})")
                elif layer == "present" and top == "views" and not (imp.names and set(imp.names) <= PRESENT_NAMES):
                    found.append(f"{where}: present module {imp.module} imports {imp.target} beyond views.View")
                elif top == "commands" and imp.module != RUNNER:
                    beyond = beyond_results(root, imp)
                    named = {  # an entry between two commands names each function taken
                        index
                        for index, (module, old, names, _) in enumerate(allowed)
                        if beyond and names and (module, old) == (imp.module, imp.target)
                        if layer == "commands" and set(beyond.split(", ")) <= set(names)
                    }
                    used_allowed |= named
                    if beyond is not None and not named:
                        found.append(f"{where}: {layer} module {imp.module} imports {imp.target}, taking {beyond}")
                    if layer == "commands" and len(parts) > 2:
                        edges.setdefault(imp.module, set()).add(imp.target)
                continue
            entries = [
                index
                for index, (module, old, names, _) in enumerate(allowed)
                if module == imp.module and old == imp.target and covers(names, imp.names)
            ]
            if not entries:
                found.append(f"{where}: {imp.module} imports the old module {imp.target}, and ALLOWED doesn't name it")
            used_allowed.update(entries)
        if pure:
            for line, read in clock_reads(path):
                found.append(f"{rel}:{line}: {pure} module {module_name(root, path)} reads {read}")
    found += folder_faults(root)
    found += cycles(edges)
    for index, (module, old, names, _) in enumerate(allowed):
        if index not in used_allowed:
            found.append(f"ALLOWED entry ({module}, {old}, {names}) matches no import")
    for module, _ in re_allowed:
        if module not in re_users:
            found.append(f"RE_ALLOWED entry {module} imports no re")
    for module, _ in toml_allowed:
        if module not in toml_users:
            found.append(f"TOML_ALLOWED entry {module} imports no tomllib")
    return found


def areas_taken(imp: Import, areas: Sequence[str]) -> tuple[str, ...]:
    """The areas of `domain` an import takes: `items` for `shipmill.domain.items.item` or
    `from shipmill.domain import items`; empty for the base, the package and any other module"""
    parts = imp.target.split(".")
    if parts[:2] != ["shipmill", "domain"]:
        return ()
    if len(parts) > 2:
        return (parts[2],) if parts[2] in areas else ()
    return tuple(name for name in imp.names if name in areas)


def area_faults(
    root: Path,
    base: frozenset[str] = BASE,
    areas: Sequence[str] = AREAS,
    may_import: dict[str, frozenset[str]] = AREA_MAY_IMPORT,
) -> list[str]:
    """Every break of spec 170's rules for `domain/` under `root`, one line each. S-170-1: a flat
    module outside `base`, a folder that is no area, a package inside an area, an area's
    `__init__.py` that imports. S-170-2: a base module that imports an area, an area that imports
    one its `may_import` row doesn't name, and a row's area no import uses"""
    folder = root / "domain"
    if not (folder / "__init__.py").is_file():
        return []
    found: list[str] = []
    for path in sorted(folder.iterdir()):
        rel = path.relative_to(root.parent)
        if path.is_file() and path.suffix == ".py" and path.stem != "__init__" and path.stem not in base:
            found.append(f"{rel}: a flat module of domain/ outside BASE; it belongs in an area")
        elif path.is_dir() and path.name != "__pycache__":
            if path.name not in areas:
                found.append(f"{rel}: a folder of domain/ that is no area of AREAS")
                continue
            for inner in sorted(path.iterdir()):
                if inner.is_dir() and inner.name != "__pycache__":
                    found.append(f"{inner.relative_to(root.parent)}: a package inside an area; an area is one level")
            init = path / "__init__.py"
            if init.is_file():
                for imp in imports(root, init):
                    found.append(f"{rel}/__init__.py:{imp.line}: an area's __init__.py imports {imp.target}")
    used: set[tuple[str, str]] = set()
    for path in sorted(folder.rglob("*.py")):
        module = module_name(root, path)
        parts = module.split(".")
        if len(parts) == 2:  # domain/__init__.py may import any area
            continue
        own = parts[2] if parts[2] in areas and len(parts) > 3 else None
        if own is None and parts[2] in areas:  # an area's __init__.py, held above
            continue
        for imp in imports(root, path):
            where = f"{path.relative_to(root.parent)}:{imp.line}"
            for area in areas_taken(imp, areas):
                if own is None:
                    found.append(f"{where}: base module {module} imports the area {area}")
                elif area != own:
                    if area in may_import.get(own, frozenset()):
                        used.add((own, area))
                    else:
                        found.append(f"{where}: {own} module {module} imports the area {area}, beyond AREA_MAY_IMPORT")
    for own, allowed in sorted(may_import.items()):
        for area in sorted(allowed - {a for o, a in used if o == own}):
            found.append(f"AREA_MAY_IMPORT row {own} names {area}, which no import of {own} uses")
    return found


def tree(tmp_path: Path, files: dict[str, str]) -> Path:
    """A `shipmill` source tree under `tmp_path` holding `files`, each package with its
    `__init__.py`"""
    root = tmp_path / "shipmill"
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        for parent in path.relative_to(root).parents:
            if parent != Path("."):
                init = root / parent / "__init__.py"
                if not init.exists():
                    init.write_text("", encoding="utf-8")
        path.write_text(text, encoding="utf-8")
    return root


def test_s166_3_s166_4_s166_5_s166_6_the_v2_packages_hold_the_layer_rules() -> None:
    """S-166-3, S-166-4, S-166-5, S-166-6: the real tree breaks no rule and every list entry is
    used"""
    assert violations(SRC) == []


def test_s166_1_the_packages_exist() -> None:
    """S-166-1, reworded by D-224 (1): each v2 layer is a package, `views` among them"""
    for package in LAYERS:
        assert (SRC / package / "__init__.py").is_file(), package


def test_s166_7_release_error_is_the_domain_error_base() -> None:
    """S-166-7 (A-1): `errors.ReleaseError` is `domain.ShipmillError`, so every `except
    ReleaseError` catches it, and no v2 module imports `errors`"""
    assert errors.ReleaseError is domain.ShipmillError
    error = errors.ReleaseError("bad", fix="run this")
    assert (str(error), error.fix) == ("bad", "run this")
    for path in v2_files(SRC):
        assert not [imp for imp in imports(SRC, path) if under(imp.target, ("shipmill.errors",))], path


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("from shipmill import config\n", "imports the old module shipmill.config"),
        ("import shipmill.cli\n", "imports the old module shipmill.cli"),
        ("from shipmill.ops import Code\n", "domain module shipmill.domain.item imports shipmill.ops (ops)"),
        ("def f():\n    from shipmill.forge import call\n", "imports shipmill.forge (forge)"),
        (
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from shipmill import model\n",
            "imports the old module shipmill.model",
        ),
        ("import subprocess\n", "imports subprocess"),
        ("import asyncio.subprocess\n", "imports asyncio.subprocess"),
        ("from urllib.request import urlopen\n", "imports urllib.request"),
        ("import http.client\n", "imports http.client"),
        ("def f():\n    import sqlite3\n", "imports sqlite3"),
        ("import socket\n", "imports socket"),
        ("import importlib\nm = importlib.import_module('subprocess')\n", "imports importlib"),
        ("import os\nX = os.environ['A']\n", "reads os.environ"),
        ("import os as o\nX = o.environ\n", "reads os.environ"),
        ("import os\nos.system('ls')\n", "reads os.system"),
        ("import os\nos.execv('a', [])\n", "reads os.execv"),
        ("from os import getenv\n", "reads os.getenv"),
        ("import time\nX = time.time()\n", "reads time.time"),
        ("import time as t\nX = t.time()\n", "reads time.time"),
        ("import time\nX = time.monotonic_ns()\n", "reads time.monotonic_ns"),
        ("import time\nX = time.perf_counter()\n", "reads time.perf_counter"),
        ("import time\nX = time.strftime('%Y')\n", "reads time.strftime"),
        ("from datetime import datetime\nX = datetime.now()\n", "reads datetime.datetime.now"),
        ("from datetime import datetime as D\nX = D.now()\n", "reads datetime.datetime.now"),
        ("import datetime as dt\nX = dt.datetime.now()\n", "reads datetime.datetime.now"),
        ("from datetime import date\nX = date.today()\n", "reads datetime.date.today"),
        ("from .. import cli\n", "imports the old module shipmill.cli"),
    ],
)
def test_s166_3_a_domain_module_reaching_outside_fails(tmp_path: Path, text: str, reason: str) -> None:
    """S-166-3: a `domain` module importing shipmill outside `domain`, a process, socket, URL,
    HTTP or database module, or reading the clock or the environment fails, type-only and
    function-level imports and aliases included"""
    root = tree(tmp_path, {"domain/item.py": text, "ops/__init__.py": "", "forge/__init__.py": ""})
    found = violations(root, (), (), ())
    assert len(found) == 1
    assert found[0].startswith("shipmill/domain/item.py:")
    assert reason in found[0]


def test_s166_3_a_relative_import_past_the_package_fails_fast(tmp_path: Path) -> None:
    """S-166-3: a relative import that climbs past `shipmill` is an error, not an import the
    test skips"""
    root = tree(tmp_path, {"domain/item.py": "from ... import cli\n"})
    with pytest.raises(ValueError, match="climbs past the shipmill package"):
        violations(root, (), (), ())


def test_s166_3_a_domain_module_importing_domain_passes(tmp_path: Path) -> None:
    """S-166-3: `domain` importing itself, absolutely or relatively, and the clock as an
    argument, break nothing"""
    root = tree(
        tmp_path,
        {
            "domain/errors.py": "import datetime as dt\ndef late(now: dt.datetime) -> bool:\n    return now.hour > 1\n",
            "domain/item.py": (
                "from shipmill.domain.errors import late\nfrom . import errors\nfrom .errors import late as l\n"
            ),
        },
    )
    assert violations(root, (), (), ()) == []


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("ops/base.py", "from shipmill.forge import call\n", "ops module shipmill.ops.base imports shipmill.forge"),
        ("ops/base.py", "from shipmill.store import Kept\n", "ops module shipmill.ops.base imports shipmill.store"),
        ("ops/base.py", "from shipmill import views\n", "ops module shipmill.ops.base imports shipmill.views"),
        ("ops/base.py", "from shipmill import operations\n", "imports the old module shipmill.operations"),
        (
            "forge/reads.py",
            "from shipmill.ops import Refused\n",
            "forge module shipmill.forge.reads imports shipmill.ops",
        ),
        (
            "forge/reads.py",
            "from shipmill.store import Kept\n",
            "forge module shipmill.forge.reads imports shipmill.store",
        ),
        ("store/cache.py", "from shipmill import forge\n", "store module shipmill.store.cache imports shipmill.forge"),
        ("store/cache.py", "from shipmill.host.git import Git\n", "store.cache imports shipmill.host.git (host)"),
        ("ops/base.py", "from shipmill.host.git import Git\n", "ops.base imports shipmill.host.git (host)"),
        ("policy/load.py", "from shipmill import host\n", "policy.load imports shipmill.host (host)"),
        ("host/tree.py", "from shipmill.store import Kept\n", "host module shipmill.host.tree imports shipmill.store"),
        ("host/tree.py", "from shipmill.forge import call\n", "host module shipmill.host.tree imports shipmill.forge"),
        ("host/tree.py", "from shipmill.ops import Code\n", "host module shipmill.host.tree imports shipmill.ops"),
        (
            "store/cache.py",
            "from shipmill.ops.answer import run\n",
            "store module shipmill.store.cache imports shipmill.ops",
        ),
        (
            "policy/load.py",
            "from shipmill.ops import Code\n",
            "policy module shipmill.policy.load imports shipmill.ops",
        ),
        (
            "present/__init__.py",
            "from shipmill.ops import Result\n",
            "present module shipmill.present imports shipmill.ops",
        ),
        (
            "present/__init__.py",
            "from shipmill.domain import ItemGraph\n",
            "present module shipmill.present imports shipmill.domain",
        ),
        ("present/__init__.py", "from shipmill.views import GraphView\n", "beyond views.View"),
        ("present/__init__.py", "from shipmill import views\n", "beyond views.View"),
        (
            "views/__init__.py",
            "from shipmill.forge import call\n",
            "views module shipmill.views imports shipmill.forge",
        ),
        (
            "views/__init__.py",
            "from shipmill.store import Kept\n",
            "views module shipmill.views imports shipmill.store",
        ),
        (
            "views/__init__.py",
            "from shipmill.policy import Settings\n",
            "views module shipmill.views imports shipmill.policy",
        ),
        (
            "views/__init__.py",
            "from shipmill.present import Result\n",
            "views module shipmill.views imports shipmill.present",
        ),
    ],
)
def test_s166_4_a_layer_importing_outside_its_rule_fails(tmp_path: Path, name: str, text: str, reason: str) -> None:
    """S-166-4: `ops` imports only `domain`, `policy` and itself; `forge` and `store` never
    `ops` nor each other, and `host` none of the three (D-237); `present` only its own `Result`
    and `views.View`; `views` only result types"""
    root = tree(
        tmp_path,
        {
            "domain/__init__.py": "",
            "ops/__init__.py": "",
            "forge/__init__.py": "",
            "store/__init__.py": "",
            "host/__init__.py": "",
            "policy/__init__.py": "",
            "present/__init__.py": "",
            "views/__init__.py": "",
        }
        | {name: text},
    )
    found = violations(root, (), (), ())
    assert len(found) == 1
    assert reason in found[0]


def test_s166_4_each_layer_importing_within_its_rule_passes(tmp_path: Path) -> None:
    """S-166-4: the imports section 3 allows break nothing"""
    root = tree(
        tmp_path,
        {
            "domain/__init__.py": "",
            "policy/__init__.py": "from shipmill import domain\n",
            "ops/__init__.py": "from shipmill import domain, policy\nfrom shipmill.ops import base\n",
            "ops/base.py": "",
            "forge/__init__.py": "from shipmill.policy import x\nfrom shipmill.domain import y\n",
            "forge/writer.py": "from shipmill.host import git\n",
            "host/__init__.py": "from shipmill import domain, policy\nfrom shipmill.host.git import Git\n",
            "host/git.py": "",
            "store/__init__.py": "from shipmill.policy import x\nfrom shipmill.domain import y\n",
            "views/__init__.py": "from shipmill.ops import Result\n",
            "present/__init__.py": "from shipmill.views import View\nfrom shipmill.present.result import Result\n",
            "present/result.py": "",
            "commands/__init__.py": "from shipmill import ops, forge, store, host, policy, domain\n",
        },
    )
    assert violations(root, (), (), ()) == []


def test_s166_5_an_old_module_is_imported_only_through_allowed(tmp_path: Path) -> None:
    """S-166-5: an old flat module (`cli` included) imported with no `ALLOWED` entry fails; an
    entry naming the import and its names passes; an entry no import uses fails"""
    files = {
        "forge/facts.py": "from shipmill.readings import app_of\n",
        "commands/entry.py": "import shipmill.cli\n",
    }
    root = tree(tmp_path, files)
    entry = ("shipmill.forge.facts", "shipmill.readings", ("app_of",), "moves with readings, 4.1")
    cli = ("shipmill.commands.entry", "shipmill.cli", (), "test")
    assert len(violations(root, (), (), ())) == 2
    assert violations(root, (entry,), (), ()) == [
        "shipmill/commands/entry.py:1: shipmill.commands.entry imports the old module shipmill.cli,"
        " and ALLOWED doesn't name it"
    ]
    assert violations(root, (entry, cli), (), ()) == []
    narrower = ("shipmill.forge.facts", "shipmill.readings", ("other",), "a name it doesn't import")
    assert violations(root, (narrower, cli), (), ())
    whole = tree(tmp_path / "whole", {"forge/facts.py": "from shipmill import readings\nimport shipmill.readings\n"})
    assert len(violations(whole, (entry,), (), ())) == 3
    module = ("shipmill.forge.facts", "shipmill.readings", (), "the whole module")
    assert violations(whole, (module,), (), ()) == []
    stale = ("shipmill.forge.facts", "shipmill.lanes", ("Lane",), "no import uses it")
    assert violations(root, (entry, cli, stale), (), ()) == [
        "ALLOWED entry (shipmill.forge.facts, shipmill.lanes, ('Lane',)) matches no import"
    ]


def test_s166_5_a_flat_module_with_a_v2_name_is_an_old_module(tmp_path: Path) -> None:
    """S-166-5: until `policy.py` becomes the package `policy`, importing it is importing an old
    module"""
    root = tree(tmp_path, {"ops/__init__.py": "from shipmill.policy import Policy\n", "policy.py": ""})
    assert violations(root, (), (), ())
    (root / "policy.py").unlink()
    tree(tmp_path, {"policy/__init__.py": ""})
    assert violations(root, (), (), ()) == []


def test_s166_6_re_and_tomllib_only_where_listed(tmp_path: Path) -> None:
    """S-166-6: `re` only in `RE_ALLOWED`'s modules, `tomllib` only in `policy` and
    `TOML_ALLOWED`'s; an entry whose module imports neither fails"""
    root = tree(
        tmp_path,
        {
            "domain/grammar.py": "import re\n",
            "forge/conf.py": "def f():\n    import tomllib\n",
            "policy/__init__.py": "import tomllib\n",
            "present/__init__.py": "from re import compile\n",
            "store/parse.py": "import re._parser\nfrom tomllib import _parser\n",
        },
    )
    assert len(violations(root, (), (), ())) == 5
    root = tree(tmp_path, {"store/parse.py": ""})
    grammar = ("shipmill.domain.grammar", "refs and ids")
    conf = ("shipmill.forge.conf", "a raw read")
    assert len(violations(root, (), (grammar,), (conf,))) == 1
    stale = ("shipmill.store.files", "the cache's file name")
    assert violations(root, (), (grammar, stale), (conf,)) == [
        "shipmill/present/__init__.py:1: shipmill.present imports re, and RE_ALLOWED doesn't name it",
        "RE_ALLOWED entry shipmill.store.files imports no re",
    ]


def test_s166_6_present_is_on_neither_list() -> None:
    """S-166-6: `present` is on neither `RE_ALLOWED` nor `TOML_ALLOWED`"""
    listed = {module for module, _ in (*RE_ALLOWED, *TOML_ALLOWED)}
    assert not {module for module in listed if under(module, ("shipmill.present",))}


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("commands/a.py", "from shipmill import views\n", "imports shipmill.views (views)"),
        ("commands/a.py", "from shipmill.present import render\n", "imports shipmill.present (present)"),
        ("commands/a.py", "from shipmill import gate\n", "imports shipmill.gate, which no command may"),
        (
            "commands/a.py",
            "def f():\n    from shipmill.cli import main\n",
            "imports shipmill.cli, which no command may",
        ),
        ("commands/a.py", "from shipmill.commands.b import run\n", "taking run"),
        ("commands/a.py", "from shipmill.commands.b import NAME, read\n", "taking NAME"),
        ("commands/a.py", "import shipmill.commands.b\n", "taking the module whole"),
        ("commands/a.py", "from shipmill.commands import b\n", "taking the module b whole"),
        ("commands/a.py", "from shipmill.commands import entry\n", "taking the module entry whole"),
        ("commands/a.py", "from shipmill.commands.entry import execute\n", "taking the runner"),
        ("views/a.py", "from shipmill.commands.b import read\n", "taking read"),
        ("views/a.py", "from shipmill.commands import b\n", "taking more than a result type"),
        ("commands/entry.py", "from shipmill import gate\n", "imports the old module shipmill.gate"),
    ],
)
def test_s169_8_a_command_or_a_view_importing_outside_its_rule_fails(
    tmp_path: Path, name: str, text: str, reason: str
) -> None:
    """S-169-8 (D-224 (1), (4)): a command imports no `views`, `present`, `cli` or `gate`, an
    `ALLOWED` entry or not, and of another command its `read` and result types alone; a view
    imports a command's result types alone"""
    layers = {f"{layer}/__init__.py": "" for layer in LAYERS}
    root = tree(tmp_path, layers | {"commands/b.py": "", "commands/entry.py": ""} | {name: text})
    assert reason in violations(root, (), (), ())[0]
    if "which no command may" in reason:
        allowed = tuple(
            ("shipmill.commands.a", old, names, "") for old in NEVER_IN_COMMANDS for names in ((), ("main",))
        )
        assert any(reason in line for line in violations(root, allowed, (), ()))


def test_s169_8_an_entry_lets_one_command_take_one_function_of_another(tmp_path: Path) -> None:
    """S-169-8: an `ALLOWED` entry between two commands holds for its command, its target and its names
    alone, and one no import uses is stale"""
    layers = {f"{layer}/__init__.py": "" for layer in LAYERS} | {"commands/b.py": ""}
    entry = ("shipmill.commands.a", "shipmill.commands.b", ("live",), "why")
    taking = "from shipmill.commands.b import Sources, live\n"
    assert violations(tree(tmp_path / "listed", layers | {"commands/a.py": taking}), (entry,), (), ()) == []
    for name, text in (
        ("commands/c.py", taking),
        ("commands/a.py", "from shipmill.commands.b import live, run\n"),
        ("commands/a.py", "from shipmill.commands import b\n"),
        ("views/a.py", taking),
    ):
        root = tree(tmp_path / f"{name[0]}{len(text)}{name[-4]}", layers | {name: text})
        assert any("taking" in line for line in violations(root, (entry,), (), ())), (name, text)
    assert len(violations(tree(tmp_path / "unused", layers), (entry,), (), ())) == 1


def test_s169_8_commands_importing_each_other_in_a_cycle_fail(tmp_path: Path) -> None:
    """S-169-8: a command may read another's result, and no way leads back to it"""
    files = {f"{layer}/__init__.py": "" for layer in LAYERS} | {
        "commands/a.py": "from shipmill.commands import arguments\nfrom shipmill.commands.b import Found, read\n",
        "commands/b.py": "from shipmill.commands.c import Row\n",
        "commands/c.py": "",
        "commands/entry.py": "from shipmill import commands, present\nfrom shipmill.views import View\n",
        "views/a.py": "from shipmill.commands.a import Answer\n",
    }
    assert violations(tree(tmp_path / "straight", files), (), (), ()) == []
    back = files | {"commands/c.py": "def f():\n    from shipmill.commands.a import read\n"}
    found = violations(tree(tmp_path / "round", back), (), (), ())
    assert len(found) == 3 and all("in a cycle" in line for line in found)
    assert "shipmill.commands.a -> shipmill.commands.b -> shipmill.commands.c -> shipmill.commands.a" in found[0]


# -- S-170-5, S-170-6: helper packages commands/_<owner>/ --------------------------------------

HELPERS = {f"{layer}/__init__.py": "" for layer in LAYERS} | {
    "commands/entry.py": "",
    "commands/history.py": "",
    "commands/states.py": "",
    "commands/plans_check.py": "",
    "commands/plans_compare.py": "",
    "commands/_history/chart.py": "",
    "commands/_plans/suite.py": "",
    "commands/_plans/run.py": "",
}
"""A tree with three commands' helper packages, each module empty"""


def test_s170_5_moved_names_no_module_of_a_helper_package(tmp_path: Path) -> None:
    """S-170-5: `MOVED` reads the folder's own files, so a helper's module is never a command, on
    the real tree and on one built under `tmp_path`"""
    assert all("." not in name and not name.startswith("_") for name in commands.MOVED.values())
    assert not {"chart", "counts"} & set(commands.MOVED.values())
    root = tree(tmp_path, HELPERS)
    assert dict(commands.modules(root / "commands")) == {
        ("plans", "check"): "plans_check",
        ("plans", "compare"): "plans_compare",
        ("history",): "history",
        ("states",): "states",
    }
    assert folder_faults(SRC) == []
    assert violations(root, (), (), ()) == []


@pytest.mark.parametrize(
    ("name", "fault"),
    [
        ("commands/_util.py", "commands/_util.py: a top-level module of commands/ named with a leading _"),
        ("commands/helpers/x.py", "commands/helpers: a subpackage of commands/ not named _<owner>"),
        ("commands/_hist/x.py", "commands/_hist: a subpackage of commands/ not named _<owner>"),
        ("commands/_plans_che/x.py", "commands/_plans_che: a subpackage"),
        ("commands/__plans/x.py", "commands/__plans: a subpackage"),
        ("commands/_/x.py", "commands/_: a subpackage"),
    ],
)
def test_s170_5_a_leading_underscore_module_or_a_subpackage_no_owner_begins_fails(
    tmp_path: Path, name: str, fault: str
) -> None:
    """S-170-5: a top-level module of `commands/` whose name starts with `_`, `__init__.py` aside,
    fails, and so does a subpackage not named `_<owner>` for an owner that begins a command's module
    name word for word (`_hist` begins no `history`, `_plans_che` no `plans_check`)"""
    found = violations(tree(tmp_path, HELPERS | {name: ""}), (), (), ())
    assert len(found) == 1 and found[0].startswith(f"shipmill/{fault}"), found


def test_s170_5_an_owner_of_a_whole_command_name_or_its_first_words_passes(tmp_path: Path) -> None:
    """S-170-5: `_plans` begins `plans check` and `plans compare`, `_plans_check` is one command's
    own name"""
    files = HELPERS | {"commands/_plans_check/x.py": "", "commands/_states/counts.py": ""}
    assert violations(tree(tmp_path, files), (), (), ()) == []


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        (
            "commands/states.py",
            "from shipmill.commands._history.chart import svg\n",
            "commands module shipmill.commands.states imports the helper shipmill.commands._history",
        ),
        ("commands/states.py", "from shipmill.commands import _plans\n", "imports the helper shipmill.commands._plans"),
        (
            "commands/history.py",
            "import shipmill.commands._plans.suite\n",
            "imports the helper shipmill.commands._plans",
        ),
        ("commands/entry.py", "from shipmill.commands._history import chart\n", "imports the helper"),
        ("commands/__init__.py", "from shipmill.commands._history import chart\n", "imports the helper"),
        (
            "views/history.py",
            "from shipmill.commands._history.chart import Gate\n",
            "views module shipmill.views.history imports the helper shipmill.commands._history",
        ),
        ("domain/item.py", "from shipmill.commands._plans.suite import CasePath\n", "imports the helper"),
        (
            "commands/_plans/suite.py",
            "from shipmill.commands._history import chart\n",
            "helper module shipmill.commands._plans.suite imports shipmill.commands._history, beyond domain, policy",
        ),
        ("commands/_history/chart.py", "from shipmill.commands.history import Charted\n", "beyond domain, policy"),
        ("commands/_history/chart.py", "from shipmill.commands import arguments\n", "beyond domain, policy"),
        ("commands/_history/chart.py", "from shipmill import commands\n", "beyond domain, policy"),
        ("commands/_history/chart.py", "from shipmill.ops import Code\n", "imports shipmill.ops, beyond"),
        (
            "commands/_history/chart.py",
            "def f():\n    from shipmill.store import x\n",
            "imports shipmill.store, beyond",
        ),
        ("commands/_history/chart.py", "from shipmill.forge import call\n", "imports shipmill.forge, beyond"),
        ("commands/_history/chart.py", "from shipmill.views import View\n", "imports shipmill.views, beyond"),
        ("commands/_history/chart.py", "from shipmill import host\n", "imports shipmill.host, beyond"),
        ("commands/_history/chart.py", "import subprocess\n", "helper module shipmill.commands._history.chart imports"),
        ("commands/_history/chart.py", "import socket\n", "imports socket"),
        ("commands/_history/chart.py", "from urllib.request import urlopen\n", "imports urllib.request"),
        ("commands/_history/chart.py", "import http.client\n", "imports http.client"),
        ("commands/_history/chart.py", "def f():\n    import sqlite3\n", "imports sqlite3"),
        ("commands/_history/chart.py", "import importlib\n", "imports importlib"),
        ("commands/_history/chart.py", "import os\nX = os.environ['A']\n", "reads os.environ"),
        ("commands/_history/chart.py", "from os import getenv\n", "reads os.getenv"),
        ("commands/_history/chart.py", "import time\nX = time.time()\n", "reads time.time"),
        ("commands/_history/chart.py", "import datetime as dt\nX = dt.datetime.now()\n", "reads datetime.datetime.now"),
    ],
)
def test_s170_6_a_helper_imported_or_importing_outside_its_rule_fails(
    tmp_path: Path, name: str, text: str, reason: str
) -> None:
    """S-170-6: a module of `commands/_<owner>/` imported by a command its owner doesn't begin, by
    the runner, by a view, by `domain` or by another helper fails; so does a helper that imports a
    command module, a layer other than `domain`, `policy` and its own package or an old module,
    or that breaks one of `domain`'s bans"""
    found = violations(tree(tmp_path, HELPERS | {name: text}), (), (), ())
    assert len(found) == 1 and reason in found[0], found


def test_s170_6_an_owner_takes_its_helper_whole_and_a_helper_takes_domain_policy_and_its_package(
    tmp_path: Path,
) -> None:
    """S-170-6: an owner's import of its helper whole, which `beyond_results` refuses for a command
    module, passes, by any spelling; a helper imports `domain`, `policy` and its own package,
    absolutely or relatively, and reads the clock only as an argument"""
    files = HELPERS | {
        "commands/history.py": (
            "from shipmill.commands._history import chart\nimport shipmill.commands._history.chart\n"
            "from shipmill.commands import _history, arguments\nfrom shipmill.commands._history.chart import svg\n"
        ),
        "commands/plans_check.py": "from shipmill.commands._plans.suite import CASE, is_name, CasePath\n",
        "commands/plans_compare.py": "from shipmill.commands._plans import run, suite\n",
        "commands/_plans/run.py": (
            "from shipmill.commands._plans.suite import CasePath\nfrom . import suite\n"
            "from .suite import CasePath as C\nfrom shipmill.commands import _plans\n"
            "from shipmill.domain.errors import ShipmillError\nfrom shipmill import domain, policy\nimport json\n"
        ),
        "commands/_history/chart.py": (
            "import datetime as dt\ndef late(now: dt.datetime) -> bool:\n    return now.hour > 1\n"
        ),
    }
    assert violations(tree(tmp_path, files), (), (), ()) == []
    assert owns("shipmill.commands.plans_check", "plans") and owns("shipmill.commands.plans", "plans")
    assert not owns("shipmill.commands.plansx", "plans") and not owns("shipmill.commands", "plans")
    assert not owns("shipmill.views.plans_check", "plans") and not owns("shipmill.commands._plans_x.a", "plans")


def test_s170_6_no_import_of_or_by_a_helper_is_a_cycle_edge(tmp_path: Path) -> None:
    """S-170-6: a helper that reaches back to its owner breaks the helper rule once, and adds no
    edge that closes a cycle of commands"""
    files = HELPERS | {
        "commands/history.py": "from shipmill.commands._history.chart import svg\n",
        "commands/_history/chart.py": "def f():\n    from shipmill.commands.history import read\n",
    }
    found = violations(tree(tmp_path, files), (), (), ())
    assert len(found) == 1 and "beyond domain, policy and its own package" in found[0], found
    assert not [line for line in found if "in a cycle" in line]


# -- S-170-1, S-170-2: the base and the five areas of domain/ ----------------------------------

DOCSTRING = '"""An area"""\n'

AREA_TREE = {
    "domain/__init__.py": "from shipmill.domain.items.item import Item\n",
    "domain/errors.py": "",
    "domain/grammar.py": "from shipmill.domain import errors\n",
    "domain/reference.py": "",
    "domain/author.py": "",
    "domain/leaks.py": "",
    "domain/marks/__init__.py": DOCSTRING,
    "domain/marks/codec.py": "from shipmill.domain.author import Author\nfrom . import agent_marker\n",
    "domain/marks/agent_marker.py": "",
    "domain/items/__init__.py": DOCSTRING,
    "domain/items/item.py": "from shipmill.domain.marks.codec import Marker\nfrom shipmill.domain.items import step\n",
    "domain/items/step.py": "",
    "domain/gate/__init__.py": DOCSTRING,
    "domain/gate/gate_records.py": (
        "from shipmill.domain.items.step import Step\nfrom shipmill.domain.release import version\n"
    ),
    "domain/measures/__init__.py": DOCSTRING,
    "domain/measures/weekly.py": "from shipmill.domain.items import item\nfrom shipmill.domain import marks\n",
    "domain/release/__init__.py": DOCSTRING,
    "domain/release/version.py": "from shipmill.domain.grammar import SEMVER\n",
}
"""A `domain/` with the base and five areas, each row of `AREA_MAY_IMPORT` used once"""


def test_s170_1_s170_2_the_real_domain_holds_the_base_and_five_areas() -> None:
    """S-170-1, S-170-2: the top level of `domain/` holds `__init__.py` and `BASE`'s modules alone,
    every other module is in one of the five areas, none of which holds a package, and the real
    tree passes section 2's table with every row used"""
    folder = SRC / "domain"
    assert {path.stem for path in folder.glob("*.py")} == BASE | {"__init__"}
    assert {path.name for path in folder.iterdir() if path.is_dir() and path.name != "__pycache__"} == set(AREAS)
    for area in AREAS:
        assert not [p for p in (folder / area).iterdir() if p.is_dir() and p.name != "__pycache__"], area
    assert area_faults(SRC) == []


def test_s170_1_s170_2_a_domain_with_the_base_and_five_areas_passes(tmp_path: Path) -> None:
    """S-170-1, S-170-2: a tree built by section 1's rules, relative imports within an area and an
    area taken whole included, breaks no rule; `domain/__init__.py` may import any area"""
    assert area_faults(tree(tmp_path, AREA_TREE)) == []


@pytest.mark.parametrize(
    ("name", "text", "fault"),
    [
        ("domain/item.py", "", "shipmill/domain/item.py: a flat module of domain/ outside BASE"),
        ("domain/codec.py", "", "shipmill/domain/codec.py: a flat module of domain/ outside BASE"),
        ("domain/model/item.py", "", "shipmill/domain/model: a folder of domain/ that is no area"),
        ("domain/items/rules/__init__.py", "", "shipmill/domain/items/rules: a package inside an area"),
        ("domain/gate/watch/tiers.py", "", "shipmill/domain/gate/watch: a package inside an area"),
        (
            "domain/items/__init__.py",
            '"""Items"""\nfrom shipmill.domain.items.item import Item\n',
            "shipmill/domain/items/__init__.py:2: an area's __init__.py imports shipmill.domain.items.item",
        ),
        (
            "domain/marks/__init__.py",
            "import re\n",
            "shipmill/domain/marks/__init__.py:1: an area's __init__.py imports re",
        ),
    ],
)
def test_s170_1_a_flat_module_a_package_in_an_area_or_an_importing_init_fails(
    tmp_path: Path, name: str, text: str, fault: str
) -> None:
    """S-170-1: a flat module of `domain/` outside `BASE`, a folder that is no area, a package
    inside an area and an area's `__init__.py` that imports each fail"""
    found = area_faults(tree(tmp_path, AREA_TREE | {name: text}))
    assert len(found) == 1 and found[0].startswith(fault), found


@pytest.mark.parametrize(
    ("name", "text", "fault"),
    [
        ("domain/leaks.py", "from shipmill.domain.items.item import Item\n", "base module shipmill.domain.leaks"),
        ("domain/leaks.py", "from shipmill.domain import gate\n", "base module shipmill.domain.leaks imports the area"),
        ("domain/author.py", "def f():\n    import shipmill.domain.marks.codec\n", "imports the area marks"),
        (
            "domain/marks/agent_marker.py",
            "from shipmill.domain.items.item import Item\n",
            "marks module shipmill.domain.marks.agent_marker imports the area items, beyond AREA_MAY_IMPORT",
        ),
        ("domain/items/step.py", "from shipmill.domain.gate import gate_records\n", "items module"),
        ("domain/items/step.py", "from shipmill.domain.release.version import V\n", "imports the area release"),
        ("domain/release/version.py", "from shipmill.domain.items import step\n", "release module"),
        ("domain/gate/claim.py", "from shipmill.domain.marks import codec\n", "gate module"),
        ("domain/measures/drift.py", "from shipmill.domain.gate.gate_records import R\n", "measures module"),
        (
            "domain/measures/drift.py",
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from shipmill.domain.release import version\n",
            "imports the area release",
        ),
    ],
)
def test_s170_2_a_base_module_or_an_area_importing_beyond_its_row_fails(
    tmp_path: Path, name: str, text: str, fault: str
) -> None:
    """S-170-2: a base module that imports an area, and an area that imports an area its
    `AREA_MAY_IMPORT` row doesn't name, fail, type-only and function-level imports included"""
    found = area_faults(tree(tmp_path, AREA_TREE | {name: text}))
    assert len(found) == 1 and fault in found[0], found


def test_s170_2_a_row_no_import_uses_fails(tmp_path: Path) -> None:
    """S-170-2: a row's area no import of the row's area uses fails, as `ALLOWED`'s entries do"""
    root = tree(tmp_path, AREA_TREE)
    assert area_faults(root, may_import=AREA_MAY_IMPORT | {"release": frozenset({"marks"})}) == [
        "AREA_MAY_IMPORT row release names marks, which no import of release uses"
    ]
    (root / "domain" / "gate" / "gate_records.py").write_text("from shipmill.domain.items.step import Step\n")
    assert area_faults(root) == ["AREA_MAY_IMPORT row gate names release, which no import of gate uses"]


# proves: S-171-10
def test_s171_10_policy_decide_takes_nothing_from_the_old_tree() -> None:
    """[decisions] has one parser, `policy.decide`, which stands on no old module"""
    assert [target for module, target, *_ in ALLOWED if module == "shipmill.policy.decide"] == []


# proves: S-171-44
def test_s171_44_no_entry_waits_on_the_operations_and_the_page_names_the_one_that_stays() -> None:
    assert [entry[:2] for entry in ALLOWED if re.search(r"\b4\.2\b", entry[3])] == []
    page = (Path(__file__).resolve().parent.parent / "docs" / "v2-architecture.md").read_text(encoding="utf-8")
    section = page.split("### 4.2 Operations", 1)[1].split("### 4.3", 1)[0]
    assert "`commands.state_watch` still imports `scripts.precheck` and `scripts.specs`" in section
    size = page.split("## 5. Estimate and risks", 1)[1].split("### Risks", 1)[0]
    assert "| 4.2 operations, spec 171 | 28 | 67,627 | 50,049 | 31,670 and 32,285 |" in size


# -- S-173-4: `host`, D-237's rules -------------------------------------------------------------

LIFTED = (
    *("area_log", "change_base", "checkout", "git", "gitleaks", "merge_base", "origin_head", "pull_branch", "pull_ci"),
    *("push", "release_tree", "repo_checkout", "revert_tree", "same_change", "spec_tree", "watch_checkout"),
)


# proves: S-173-4
def test_s173_4_the_16_modules_are_in_host_and_no_old_one_is_left() -> None:
    old = ("gitrepo.py", "forge/push.py", "forge/gitleaks.py", *(f"store/{name}.py" for name in LIFTED))
    assert len(LIFTED) == 16
    assert [name for name in LIFTED if not (SRC / "host" / f"{name}.py").is_file()] == []
    assert [name for name in old if (SRC / name).exists()] == []


# proves: S-173-4
def test_s173_4_no_v2_module_outside_host_starts_a_process_but_those_listed() -> None:
    assert host_faults(SRC) == []


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("store/a.py", "import subprocess\ndef f():\n    subprocess.run(['git'])\n", "store.a.f starts a process"),
        ("ops/a.py", "import subprocess as s\nX = s.Popen\n", "ops.a.<module> starts a process (subprocess.Popen)"),
        ("forge/a.py", "from subprocess import check_output\n", "forge.a.<module> starts a process"),
        ("commands/a.py", "import os\ndef f():\n    os.execv('a', [])\n", "commands.a.f starts a process (os.execv)"),
        ("host/git.py", "from shipmill.host import push\n", "shipmill.host.git imports shipmill.host"),
        ("host/git.py", "def f():\n    from .push import Push\n", "shipmill.host.git imports shipmill.host.push"),
    ],
)
def test_s173_4_a_break_of_the_hosts_own_rules_fails(tmp_path: Path, name: str, text: str, reason: str) -> None:
    [found] = host_faults(tree(tmp_path, {name: text}), (), ())
    assert reason in found


def test_s173_4_a_listed_function_and_host_may_start_one_and_an_unused_entry_fails(tmp_path: Path) -> None:
    start = "import subprocess\ndef f(done: subprocess.CompletedProcess[str]):\n    subprocess.run([])\n"
    root = tree(tmp_path, {"store/a.py": start, "forge/a.py": start, "host/a.py": start})
    gh, listed = ("shipmill.forge.a", "f"), ("shipmill.store.a", "f", "why")
    assert host_faults(root, (gh,), (listed,)) == []
    gone = ("shipmill.store.b", "f", "why")
    assert host_faults(root, (gh,), (listed, gone)) == ["shipmill.store.b.f is listed and starts no process"]
