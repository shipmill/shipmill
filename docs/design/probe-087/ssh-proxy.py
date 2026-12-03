"""#1652's ssh probe: run, for `%h %p`, the ProxyCommand the sandbox's own GIT_SSH_COMMAND carries.

Claude Code sets GIT_SSH_COMMAND in a sandboxed command's environment, with a ProxyCommand that
reaches the sandbox's proxy; its form differs by platform and version. Usage, as an ssh
ProxyCommand: python3 ssh-proxy.py %h %p
"""

import os
import subprocess
import sys

host, port = sys.argv[1:3]
# split as git does, by the shell: shlex leaves a \$ inside double quotes as it is
split = 'eval "set -- $GIT_SSH_COMMAND"; printf "%s\\0" "$@"'
args = subprocess.run(["/bin/sh", "-c", split], check=True, capture_output=True, text=True).stdout.split("\0")[:-1]
prefix = "ProxyCommand="
command = next(
    value[len(prefix) :]
    for flag, value in zip(args, args[1:])  # noqa: B905 (the system python3 may predate strict=)
    if flag == "-o" and value.startswith(prefix)
)
os.execv("/bin/sh", ["/bin/sh", "-c", command.replace("%h", host).replace("%p", port)])
