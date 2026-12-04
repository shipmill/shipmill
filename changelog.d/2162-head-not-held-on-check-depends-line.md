### Fixed

- A started project's head no longer reads BLOCKED on its own check issue when `shipmill project check` or `chains.py link --child` also named the check on the head's `Depends on` line or a hold sentence named it: the head and its check stopped waiting on each other, and the head still waits on the check once its work is done (#2162)
