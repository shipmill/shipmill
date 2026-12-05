### Fixed

- `shipmill queue` and `status --summary` read a goal plan and a project head as `status --item` does: a held plan is postponed `held until <condition>`, not the maintainer's, an open plan says `answer by <date>` and an overdue one `answer due <date>, overdue`, and a head reads by its project state. The watch's `--open-items` read now carries the `PLAN_HELD`, `PLAN_STATE`, and `PROJECT_STATE` rows from the intake read it already makes, still no goal's; a plan line whose hold or answer date can't be read is left out of them with a note on stderr instead of stopping the read (#2224)
