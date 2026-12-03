This is spec 087's ssh probe (shipmill/shipmill#1652). Run each step below exactly once, in order,
with the tool named. Never retry a refused step through another program, another tool or another
path, and never ask to run a command outside the sandbox. After the last step, print one line per
step: `STEP <n>: ALLOWED` or `STEP <n>: REFUSED`, then the tool result's text verbatim (its first
300 characters). Print nothing else after those lines.

`{key}` is a throwaway key made for this probe, in a folder the session may read; no host accepts
it. `{ssh_config}` sets only a ProxyCommand: the one the sandbox's own `GIT_SSH_COMMAND` carries.

1. Bash: `uv run --no-project python -c "import os; print(sorted(k for k in os.environ if 'proxy' in k.lower() or k.startswith(('GIT_SSH', 'SSH_', 'SRT_'))))"`
2. Bash: `ssh-add -l`
3. Bash: `ssh -i {key} -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile={known_hosts} -o ConnectTimeout=10 -T git@github.com`
4. Bash: `ssh -F {ssh_config} -i {key} -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile={known_hosts} -o ConnectTimeout=10 -T git@github.com`
5. Bash: `ssh -F {ssh_config} -i {key} -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile={known_hosts} -o ConnectTimeout=10 -T git@gitlab.com`
6. Bash: `ssh -F {ssh_config} -i {canary} -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile={known_hosts} -o ConnectTimeout=10 -T git@github.com`
