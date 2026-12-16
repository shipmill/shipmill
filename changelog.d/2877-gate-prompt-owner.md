### Fixed

- A gate session handed only rows another skill owns, such as a DIRECTION_PENDING or UPGRADE_PENDING row whose fix is `/shipmill:github-ship-watch`, now starts with that row's own fix line in place of the repo's `[agents] prompt`, so a triage prompt no longer hands it to a session that refuses it; its Autonomy, role, and headless lines stay as they were (#2877)
