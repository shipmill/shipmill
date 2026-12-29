"""Opening a pull request by hand is refused by its command, in every mode, before any token or read, and
gh never runs (S-156-8, S-171-42). No test reaches the network: gh is a stand-in, GitHub MintApi"""

import importlib
import importlib.util
import io
from pathlib import Path

import pytest

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks.agent_marker import PAIR
from shipmill.forge.gh_text import text_call
from shipmill.ops.refusal import Code, Refused

from .conftest import guarded_home
from .gh_main import main
from .test_app import REPO, FakeSigner, key_file
from .test_app_gh import HAND, WITH_APP, Host, Runner, checkout, default_branch
from .test_app_token import FAKE_GH, MintApi, executable
from .test_pr_gate import DIRECTION
from .test_pr_gate import PLAN as GATE_PLAN

PLAN = f"{GATE_PLAN}\n{HAND}\n\n{PAIR}"
PULLS = f"repos/{REPO}/pulls"
AS_HOST = '[agents]\nprompt = "/t"\nidentity = "host"\n'
MUTATION = "mutation { createPullRequest(input: {}) { clientMutationId } }"


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes, record, home = tmp_path / "fakes", tmp_path / "record", tmp_path / "home"
    for folder in (fakes, record, home):
        folder.mkdir()
    executable(fakes / "gh", FAKE_GH)
    return Host(fakes, record, guarded_home(home))


def refused(tmp_path: Path, host: Host, args: list[str], config: str | None = WITH_APP) -> ShipmillError:
    """What `shipmill gh` refuses args with: no token, no read of GitHub, and gh never ran"""
    root = checkout(tmp_path, config)
    default_branch(root, {"docs/product.md": DIRECTION})
    key = ["--app-key", str(key_file(tmp_path))] if config == WITH_APP else []
    api, signer, runner = MintApi(), FakeSigner(), Runner()
    with pytest.raises(ShipmillError) as raised:
        main(
            ["--repo", str(root), "gh", *key, *args],
            api=api,
            signer=signer,
            stdin=io.StringIO(PLAN),
            environ=host.env(),
            home=host.home,
            gh_runner=runner,
        )
    assert (runner.calls, api.calls, api.posts, signer.signed) == ([], [], [], [])
    return raised.value


FORMS = {
    "a valid plan": ["pr", "create", "--title", "t", "--body", PLAN],
    "no plan": ["pr", "create", "--title", "t", "--body", "x"],
    "a spec": ["pr", "create", "--title", "t", "--body", "Spec for #3"],
    "no body": ["pr", "create"],
    "a body on stdin": ["pr", "create", "--body-file", "-"],
    "a body file that is gone": ["pr", "create", "--body-file", "gone.md"],
    "both body flags": ["pr", "create", "--body", "x", "--body-file", "-"],
    "from the commits": ["pr", "create", "--fill"],
    "in the browser": ["pr", "create", "--web"],
    "in the editor": ["pr", "create", "-e"],
    "a dry run": ["pr", "create", "--dry-run", "--body", "x"],
    "gh's alias": ["pr", "new", "-t", "t", "-b", "x"],
    "after -R": ["pr", "-R", REPO, "create", "--body", "x"],
    "rest": ["api", PULLS, "-f", "title=t", "-f", f"body={PLAN}"],
    "rest, the method named": ["api", "-X", "POST", PULLS],
    "rest, the method in small letters": ["api", "--method=post", f"{PULLS}/", "--field", "body=x"],
    "rest, a body file": ["api", PULLS, "-F", "body=@gone.md"],
    "rest, --input": ["api", PULLS, "--input", "-"],
    "rest, its url": ["api", f"https://api.github.com/{PULLS}?x=1", "-f", "title=t"],
    "rest, a fragment": ["api", f"{PULLS}#x", "-f", "title=t"],
    "rest, a body in the query": ["api", "-X", "POST", f"{PULLS}?body=x"],
    "rest, in capitals": ["api", f"REPOS/{REPO}/Pulls", "-f", "title=t"],
    "rest, encoded": ["api", f"repos/{REPO}/pull%73", "-f", "title=t"],
    "rest, encoded twice": ["api", f"repos/{REPO}/pull%2573", "-f", "title=t"],
    "rest, dot and empty parts": ["api", f"/repos//{REPO}/issues/.././pulls", "-f", "title=t"],
    "rest, placeholders": ["api", "repos/{owner}/{repo}/pulls", "-f", "title=t"],
    "rest, by the repo's id": ["api", "repositories/1/pulls", "-f", "title=t"],
    "graphql": ["api", "graphql", "-f", f"query={MUTATION}"],
}


# proves: S-171-42, S-156-8
@pytest.mark.parametrize("args", FORMS.values(), ids=FORMS)
def test_s156_8_opening_a_pull_request_by_hand_is_refused_by_its_command(
    tmp_path: Path, host: Host, args: list[str]
) -> None:
    raised = refused(tmp_path, host, args)
    assert isinstance(raised, Refused)
    [refusal] = raised.refusals
    assert (refusal.code, refusal.code.rule) == (Code("PULL_REQUEST_BY_OPERATION"), "S-156-8")
    assert f"`{cli_command()} pr open`" in refusal.message and f"`{cli_command()} spec open`" in refusal.message
    assert refusal.fix is not None and refusal.fix.startswith(f"{cli_command()} pr open ")


# proves: S-171-42, S-156-8
@pytest.mark.parametrize("args", [FORMS["a valid plan"], FORMS["rest"]], ids=["gh", "rest"])
@pytest.mark.parametrize(("config", "leading"), [(AS_HOST, []), ("[release]\n", ["--as-host"])])
def test_s156_8_the_hosts_login_opens_none_by_hand_either(
    tmp_path: Path, host: Host, args: list[str], config: str, leading: list[str]
) -> None:
    raised = refused(tmp_path, host, [*leading, *args], config)
    assert isinstance(raised, Refused) and raised.refusals[0].code == "PULL_REQUEST_BY_OPERATION"


# proves: S-171-42, S-156-8
@pytest.mark.parametrize("config", [None, "[release]\n", '[agents]\nprompt = "/t"\nidentity = "none"\n'])
def test_s156_8_a_checkout_with_no_identity_is_refused_for_that_first(
    tmp_path: Path, host: Host, config: str | None
) -> None:
    raised = refused(tmp_path, host, FORMS["a valid plan"], config)
    assert not isinstance(raised, Refused) and "PULL_REQUEST_BY_OPERATION" not in str(raised)


# proves: S-156-10
@pytest.mark.parametrize("args", FORMS.values(), ids=FORMS)
def test_s156_10_no_body_is_read_and_the_plan_reader_is_gone(args: list[str]) -> None:
    def read(flag: str, path: str) -> str:
        raise AssertionError(f"read {flag} {path}")

    call = text_call(args, REPO, read)
    assert call is not None and call.write.opens_pull and call.write.body is None
    assert importlib.util.find_spec("shipmill.pr_plan") is None and not hasattr(
        importlib.import_module("shipmill.cli"), "hold_plan"
    )


PASSED = {
    "help": ["pr", "create", "--help"],
    "a list": ["api", PULLS],
    "a list with a field": ["api", "-X", "GET", PULLS, "-f", "state=open"],
    "an edit": ["api", "-X", "PATCH", f"{PULLS}/7", "-f", "title=t"],
    "a review comment": ["api", f"{PULLS}/7/comments", "-f", "body=x"],
    "a branch named pulls": ["api", f"repos/{REPO}/git/refs/heads/pulls", "-f", "x=y", "-X", "GET"],
    "an issue in a repo named pulls": ["api", "repos/romamo/pulls/issues", "-f", "title=t"],
    "an issue of an owner named pulls": ["api", "repos/pulls-inc/demo/issues", "-f", "title=t"],
    "a graphql read": ["api", "graphql", "-f", "query=query { viewer { login } }"],
}


# proves: S-156-8
@pytest.mark.parametrize("args", PASSED.values(), ids=PASSED)
def test_s156_8_every_other_call_on_pull_requests_still_reaches_gh(tmp_path: Path, host: Host, args: list[str]) -> None:
    runner = Runner()
    code = main(
        ["--repo", str(checkout(tmp_path, WITH_APP)), "gh", "--app-key", str(key_file(tmp_path)), *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
    )
    assert code == 7 and len(runner.calls) == 1
