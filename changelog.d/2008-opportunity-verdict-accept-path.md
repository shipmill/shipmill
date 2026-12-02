### Fixed

- Product intake: the opportunity verdict's `Serves: G-n` names only an open goal of kind goal, and its accept is `shipmill opportunity accept <n> G-<n>|new --by <login>` and its decline `shipmill opportunity decline <n> --by <login> --reason "<why>"`, in place of the bare `planned` label, which read NEEDS_GOAL; an opportunity that serves no such goal is accepted with `new` (#2008)
