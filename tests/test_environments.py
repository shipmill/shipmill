"""[[environments.<name>.probes]] (spec 084): the requests operate compares between the new
release and the previous one"""

import tomllib

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.policy import Policy, read_settings
from shipmill.policy.environments import Pointer, Probe

from .conftest import POLICY

STAGING = '\n[environments.staging]\nlane = "rc"\nworkflow = "deploy.yml"\n'
ITEMS = '\n[[environments.staging.probes]]\nname = "items"\npath = "/api/items?limit=100"\n'
TABLE = r"policy \[environments\] \[staging\]"


def load(text: str) -> Policy:
    return read_settings(tomllib.loads(POLICY + STAGING + text), "policy")


def probe(**keys: object) -> str:
    lines = "".join(f"{key} = {value!r}\n".replace("'", '"') for key, value in keys.items())
    return f"\n[[environments.staging.probes]]\n{lines}"


def test_s084_1_probes_load_with_their_name_path_and_ignore_pointers() -> None:
    text = ITEMS + 'ignore = ["/generated_at", "/items/*/updated_at", "/a~1b/c~0d"]\n'
    text += probe(name="home", path="/")
    [items, home] = load(text).environments["staging"].probes
    assert (items.name, items.path) == ("items", "/api/items?limit=100")
    assert [p.text for p in items.ignore] == ["/generated_at", "/items/*/updated_at", "/a~1b/c~0d"]
    assert items.ignore[2].segments == ("a/b", "c~d")  # RFC 6901: ~1 is '/', ~0 is '~'
    assert home == Probe("home", "/", ())


def test_s084_1_an_environment_without_probes_has_none() -> None:
    assert load("").environments["staging"].probes == ()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (ITEMS + 'method = "POST"\n', rf"{TABLE} \[\[probes\]\]\[0\]: unknown keys \['method'\]"),
        (ITEMS + probe(name="items", path="/other"), rf"{TABLE} \[\[probes\]\]\[1\]: name 'items' names another"),
        (probe(name="items", path="api/items"), rf"{TABLE} \[\[probes\]\]\[0\]: path starts with '/'"),
        (probe(name="items", path="/api items"), rf"{TABLE} \[\[probes\]\]\[0\]: path .* holds no whitespace"),
        (probe(name="items", path="/", ignore=["items"]), rf"{TABLE} \[\[probes\]\]\[0\]: ignore holds 'items'"),
        (probe(name="items", path="/", ignore=["/a~2"]), r"ignore holds '/a~2': '~' in a JSON pointer is"),
        (probe(name="items", path="/", ignore="/a"), r"ignore must be a list of strings"),
        (probe(path="/"), rf"{TABLE} \[\[probes\]\]\[0\]: name is required"),
        (probe(name="items"), rf"{TABLE} \[\[probes\]\]\[0\]: path is required"),
        (probe(name="a b", path="/"), r"name is letters, digits"),
        ('probes = "items"\n', r"probes must be an array of tables"),
    ],
)
def test_s084_1_a_malformed_probe_names_its_table_and_key(text: str, message: str) -> None:
    with pytest.raises(ShipmillError, match=message):
        load(text)


def test_s084_1_a_21st_probe_is_refused() -> None:
    twenty = "".join(probe(name=f"p{i}", path=f"/{i}") for i in range(20))
    assert len(load(twenty).environments["staging"].probes) == 20
    with pytest.raises(ShipmillError, match=rf"{TABLE}: probes holds 21 tables; at most 20"):
        load(twenty + probe(name="p20", path="/20"))


PUSH = '\n[environments.web]\ndeploy = "push"\nworkflow = "deploy.yml"\nhealth = "https://example.com/health"\n'
WEB = r"policy \[environments\] \[web\]"


def test_s125_1_a_push_environment_loads_with_its_workflow_and_health() -> None:
    environments = load(PUSH).environments
    web = environments["web"]
    assert web.push and (web.workflow, web.health) == ("deploy.yml", "https://example.com/health")
    assert (web.lane, web.source, web.bake_minutes, web.probes) == (None, None, 0, ())
    assert not environments["staging"].push


def test_s125_1_a_config_without_deploy_loads_every_environment_as_a_tag_one() -> None:
    text = '\n[environments.production]\nfrom = "staging"\nworkflow = "deploy.yml"\nbake_minutes = 30\n'
    environments = load(text).environments
    assert [e.push for e in environments.values()] == [False, False]
    assert load('deploy = "tag"\n').environments["staging"] == load("").environments["staging"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (PUSH + 'lane = "rc"\n', rf'{WEB}: lane does not apply to deploy = "push"'),
        (PUSH + 'from = "staging"\n', rf'{WEB}: from does not apply to deploy = "push"'),
        (PUSH + "bake_minutes = 10\n", rf'{WEB}: bake_minutes does not apply to deploy = "push"'),
        (
            PUSH + '\n[[environments.web.probes]]\nname = "home"\npath = "/"\n',
            rf'{WEB}: probes does not apply to deploy = "push"',
        ),
        (PUSH.replace('"push"', '"branch"'), rf'{WEB}: deploy must be "tag" or "push", got \'branch\''),
        (PUSH.replace('"push"', "1"), rf"{WEB}: deploy must be a string"),
        (PUSH.replace('workflow = "deploy.yml"\n', ""), rf"{WEB}: workflow is required"),
        (
            PUSH + '\n[environments.later]\nfrom = "web"\nworkflow = "deploy.yml"\n',
            r"policy \[environments\] \[later\]: from names 'web', which sets deploy = \"push\"",
        ),
    ],
)
def test_s125_1_a_misdeclared_push_environment_names_its_table_and_key(text: str, message: str) -> None:
    with pytest.raises(ShipmillError, match=message):
        load(text)


def test_a_pointer_star_matches_any_one_segment() -> None:
    star = Pointer.parse("/items/*/updated_at")
    assert star.matches(("items", "3", "updated_at"))
    assert not star.matches(("items", "updated_at"))
    assert not star.matches(("items", "3", "updated_at", "x"))
    assert Pointer.parse("/").segments == ("",)  # the key "", as RFC 6901 reads it
