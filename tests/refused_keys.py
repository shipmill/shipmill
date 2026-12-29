"""Two removed keys as a tick of an older release recorded them, each with its own spec and fix. The settings
name such a key as any other they don't know (spec 176); its record is still read, and still shown"""

from shipmill.policy.refused_key import NOTHING, RefusedKey

MIN_SOAK_DAYS = RefusedKey(
    table="[lanes.stable]",
    key="min_soak_days",
    spec="029",
    off="the stable lane",
    fix="delete it, or run shipmill upgrade --apply stable-every-batch",
)
PLUGIN_UPDATE = RefusedKey(
    table="[agents]",
    key="plugin_update",
    spec="031",
    off=f"{NOTHING}: gate sessions load the installed plugin",
    fix="delete it",
)


def unread(table: str, key: str) -> RefusedKey:
    """A key no parser of the settings declares, as they name it; `top level` for one of no table"""
    return RefusedKey(table, key, "166", NOTHING, "delete it", why="is no key shipmill reads")
