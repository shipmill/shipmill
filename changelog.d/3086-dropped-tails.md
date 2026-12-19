### Fixed

- `shipmill queue`'s refusal names the checkout's own repo in `gate <owner/name> --dry-run --walk` when no slug follows `queue`, not the `owner/name` placeholder; the code `status --item` and `queue` left with no caller is gone
