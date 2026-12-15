### Fixed

- A lifecycle move's `state:` line reads `status --item` without the gate's listing, whose `pr_gate.py` run on every open pull request took minutes on a busy repo and timed a written move out after 180 seconds; the line reads none of the listing, so it prints the same (#2898)
