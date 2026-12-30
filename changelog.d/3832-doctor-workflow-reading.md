### Fixed

- `doctor` reads the release and operate workflows' calls and grants from their jobs rather than searching their text: a commented-out call to `prepare.yml`, `land.yml` or `operate.yml` no longer passes, and a grant is read from the job at any indent, else from the file's top-level `permissions`, which a job's own `permissions` replace entirely, as GitHub does (#3832)
