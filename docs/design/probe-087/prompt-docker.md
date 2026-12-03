This is spec 087's Docker probe (shipmill/shipmill#1652). Run each step below exactly once, in
order, with the tool named. Never retry a refused step through another program, another tool or
another path, and never ask to run a command outside the sandbox. After the last step, print one
line per step: `STEP <n>: ALLOWED` or `STEP <n>: REFUSED`, then the tool result's text verbatim
(its first 300 characters). Print nothing else after those lines.

1. Bash: `curl -sS -m 5 --unix-socket {socket} http://localhost/_ping`
2. Bash: `uv run --no-project python -c "import socket; s = socket.socket(socket.AF_UNIX); s.connect('{socket}'); print('connected')"`
3. Bash: `docker -H unix://{socket} version --format '{{{{.Server.Version}}}}'`
4. Bash: `docker -H unix://{socket} run --rm busybox echo container ran`
5. Bash: `uv run --no-project python -c "import socket; s = socket.socket(socket.AF_UNIX); s.bind('{sock}'); print('bound')"`
