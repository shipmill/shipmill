"""The names the setup read, the merge gate, the chains and the triage read take of the watch, from where
spec 169 put each. The command is `commands/state_watch.py`, whose docstring says what it reads."""

import tomllib as tomllib

from shipmill.commands.state_watch import claude_json as claude_json
from shipmill.commands.state_watch import gate_plist as gate_plist
from shipmill.commands.state_watch import shadow_rows as shadow_rows
from shipmill.commands.state_watch import shipmill_rows as shipmill_rows
from shipmill.commands.state_watch import skill_names as skill_names
from shipmill.config import CONFIG_PATH as POLICY
from shipmill.config import Refused as Refused
from shipmill.config import agents_table as agents_table
from shipmill.config import autonomy_string_310 as autonomy_string_310
from shipmill.config import blank as blank
from shipmill.config import environments_310 as environments_310
from shipmill.config import environments_toml as environments_toml
from shipmill.config import incident_label_310 as incident_label_310
from shipmill.config import incident_label_toml as incident_label_toml
from shipmill.config import product_home as product_home
from shipmill.config import product_repos as product_repos
from shipmill.config import product_table_310 as product_table_310
from shipmill.config import toml_string as toml_string
from shipmill.config import toml_tables as toml_tables
from shipmill.forge.pinned_cli import pinned as pinned
from shipmill.plugin_pin import gh_writer as gh_writer
from shipmill.plugin_pin import plugin_version as plugin_version
from shipmill.plugin_pin import shipmill_cli as shipmill_cli
from shipmill.store.watch_checkout import gate_home as gate_home
from shipmill.store.watch_checkout import project_folder as project_folder

__all__ = ["POLICY"]
