### Fixed

- Every reader now takes the `land` level from `[autonomy]` alone. The gate, `doctor`, the change classifier and `shipmill upgrade` read `land = "act"` from "merge when green" or "land" in `[agents] prompt` when the config set no agent stage, even from "do not land anything"; they now give the default, `propose`. A repo that relied on those words adds `land = "act"` to `[autonomy]`, and `doctor` warns until a level is set (#3490)
