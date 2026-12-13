### Fixed

- Decisions: the merge gate, `status --item`, and `decision answer` skip a withdrawn needs-decision question; the gate reads a question that asks again what the maintainer already answered by that answer while it covers the head, `shipmill gh` refuses such a repeat at the same head, and `decision answer` answers an open question without the `needs-decision` label (#2737)
