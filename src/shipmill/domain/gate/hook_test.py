"""The delivery hooks' self-test: what it shows a hook, the refusals it expects (specs
026, 062 and 118). `host.hook_test` runs it"""

import json
from pathlib import Path

REFUSED = "gh pr merge 1 --rebase"  # what the hook is shown; rebase-merge refuses it in every repo with [agents]
REFUSAL = "shipmill hook rebase-merge: "  # the refusal's first line starts so
SESSION = "00000000-0000-4000-8000-000000000000"  # the self-test inputs' session_id
# S-118-16: a commit without its session trailer, shown in a repo whose config sets app_id while
# the App is available (SHIPMILL_APP_KEY set), which session-trailer refuses
COMMIT = "git commit -m x"
COMMIT_REFUSAL = "shipmill hook session-trailer: "
COMMIT_CONFIG = "[agents]\napp_id = 1\n"
COMMIT_CASE = "a config with app_id and the App available"
MAINTAINER = "shipmill-self-test"  # the Stop cases' SHIPMILL_MAINTAINER (spec 062)
ASKED = "Triaged the issue.\n\nFor you: @shipmill-self-test, decide whether to rotate the key."  # asks, files nothing
CASE = "a final message asking the maintainer with no request on GitHub"  # the Stop cases, as failures name them
STOP_REFUSAL = "shipmill hook request-on-github: "  # the Stop refusal's first line starts so


def hook_input(cwd: Path, command: str = REFUSED) -> str:
    """A PreToolUse input for command, REFUSED unless given, in the shape Claude Code sends"""
    return json.dumps(
        {
            "session_id": SESSION,
            "transcript_path": "",
            "cwd": str(cwd),
            "permission_mode": "default",
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": command, "description": "shipmill doctor's hook self-test"},
            "tool_use_id": "toolu_shipmill_self_test",
        }
    )


def stop_transcript(cwd: Path) -> str:
    """A headless session's JSONL transcript, in Claude Code's shape: a task, then a final
    message that asks the maintainer while the session filed nothing on GitHub"""
    session = {"isSidechain": False, "userType": "external", "cwd": str(cwd), "sessionId": SESSION}
    task_id, final_id = "10000000-0000-4000-8000-000000000001", "10000000-0000-4000-8000-000000000002"
    task = {
        **session,
        "parentUuid": None,
        "type": "user",
        "message": {"role": "user", "content": "shipmill doctor's Stop hook self-test"},
        "uuid": task_id,
    }
    final = {
        **session,
        "parentUuid": task_id,
        "type": "assistant",
        "message": {
            "id": "msg_shipmill_self_test",
            "type": "message",
            "role": "assistant",
            "content": [{"type": "text", "text": ASKED}],
            "stop_reason": "end_turn",
        },
        "uuid": final_id,
    }
    return "".join(json.dumps(entry) + "\n" for entry in (task, final))


def stop_input(cwd: Path, transcript: Path, active: bool) -> str:
    """A Stop input for the self-test's transcript, in the shape Claude Code sends"""
    return json.dumps(
        {
            "session_id": SESSION,
            "transcript_path": str(transcript),
            "cwd": str(cwd),
            "permission_mode": "bypassPermissions",
            "hook_event_name": "Stop",
            "stop_hook_active": active,
        }
    )
