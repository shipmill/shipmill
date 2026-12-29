"""Spec 148: every skill script runs with the shipmill package beside it.

Each script in skills/*/scripts/ calls check() first, with its own path, its command's words
(`state triage`, `script pr-gate`) and whether it runs as a program. On Python 3.14 or newer with
the package beside it, the wheel's own (the script in the wheel's skills folder) or the src/shipmill
of the checkout or plugin folder it sits in, check() imports that package and returns. Otherwise a
script run as a program becomes `uvx shipmill==<the version in .claude-plugin/plugin.json> <its
command> <its arguments>`, and one loaded as a module raises ImportError naming that command.

Each keeps that check and command() alone, which runs its command as the CLI does (spec 169).

This file and the few lines in each script stay Python 3.10 compatible and standard library only.
"""

import importlib
import json
import os
import re
import shlex
import shutil
import sys
from pathlib import Path

PACKAGE_PYTHON = (3, 14)  # the package's requires-python
UV_INSTALL = "https://docs.astral.sh/uv/"
VERSION = re.compile(r"\d+\.\d+\.\d+")


def package_beside(skills):
    """The shipmill package beside a skills folder: the wheel's, whose skills/ sits in the package,
    or the checkout's or plugin folder's src/shipmill; None when neither is there"""
    if skills.parent.name == "shipmill" and (skills.parent / "__init__.py").is_file():
        return skills.parent
    source = skills.parent / "src" / "shipmill"
    return source if (source / "__init__.py").is_file() else None


def imports(package):
    """Whether `import shipmill` gives package: the shipmill the path already finds, else the
    package's parent folder added after the standard library's entries, so it shadows none of
    them; never on an interpreter older than the package's"""
    if sys.version_info < PACKAGE_PYTHON:
        return False
    if "shipmill" not in sys.modules:
        try:
            import shipmill  # noqa: F401
        except ImportError:
            sys.path.append(str(package.parent))
            try:
                import shipmill  # noqa: F401
            except ImportError:
                sys.path.remove(str(package.parent))
                return False
    found = getattr(sys.modules["shipmill"], "__file__", None)
    return found is not None and Path(found).resolve().parent == package.resolve()


def plugin_version(plugin, script, main):
    """The X.Y.Z version in plugin.json; a missing or unreadable file, or another version, stops
    the script naming the path: exit 2 as a program, ImportError as a module"""
    try:
        version = json.loads(plugin.read_text(encoding="utf-8")).get("version")
        problem = None if isinstance(version, str) and VERSION.fullmatch(version) else f"version {version!r}"
    except (OSError, ValueError, AttributeError) as exc:
        problem = f"{type(exc).__name__}: {exc}"
    if problem is None:
        return version
    said = f"{Path(script).name} needs the shipmill package or an X.Y.Z version in {plugin}: {problem}"
    if not main:
        raise ImportError(said)
    sys.stderr.write(said + "\n")
    raise SystemExit(2)


def check(script, command, main):
    """Return when the package beside script runs it; else hand the run to the pinned release"""
    skills = Path(script).resolve().parents[2]
    package = package_beside(skills)
    if package is not None and imports(package):
        return
    plugin = skills.parent / ".claude-plugin" / "plugin.json"
    pinned = ["uvx", "shipmill==" + plugin_version(plugin, script, main), *command]
    if not main:
        raise ImportError(f"{Path(script).name} needs the shipmill package beside it: run `{shlex.join(pinned)}`")
    uvx = shutil.which("uvx")
    if uvx is None:
        sys.stderr.write(
            f"{Path(script).name} needs the shipmill package or uv: run `{shlex.join(pinned + sys.argv[1:])}`;"
            f" uv installs from {UV_INSTALL}\n"
        )
        raise SystemExit(2)
    sys.stdout.flush()
    sys.stderr.flush()
    os.execvp(uvx, [*pinned, *sys.argv[1:]])


def command(namespace, words):
    """S-169-2: the script whose globals are namespace runs the CLI command words name, such as
    ("state", "triage"), with its arguments, through the CLI's own entry point, and
    exits with its code. Such a script holds no name to read, so one loaded as a module raises
    ImportError naming the command"""
    if namespace["__name__"] != "__main__":
        raise ImportError(f"{namespace.get('__file__')} only runs `shipmill {shlex.join(words)}`: it holds no names")
    entry = importlib.import_module("shipmill.commands.entry")
    entry.run([*words, *sys.argv[1:]])
