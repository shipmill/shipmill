### Changed

- shipmill reads `triage_state.py`'s state table through one loader and refuses a row whose holder or step it doesn't know (spec 127). An open issue's `status` line and `status --item` bucket now come from its state's holder and step, with the same buckets as before; an issue reading AGENT_DRAFT is in the land stage, the gate's turn on it shown unless `[autonomy] land` is observe; and an issue reading UNTRUSTED names a condition the maintainer clears by triaging it in an interactive session, so `queue` lists it under waits on you (#2432)
