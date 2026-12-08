### Fixed

- A failed deploy run that `land` dispatched for an `[environments.<name>]` table no longer reads as a red default branch: `pr_gate.py` holds no merge on it and `base_red.py` neither counts nor re-runs it, as for a lane's release workflow; the same workflow on a push, a pull request, or a schedule still reads red (#2198)
