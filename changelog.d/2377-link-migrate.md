### Added

- `shipmill link --migrate [--dry-run]`: gives each strict `Depends on` line of the repo's open issues the blocked-by relation it lacks, through `chains.py link`, prints `linked:`, `text only:`, `skipped:` and `prose only:` lines and a summary, and sets `text-wait` on each issue from the lines no relation records (spec 126) (#2377)
