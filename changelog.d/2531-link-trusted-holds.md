### Security

- `shipmill link --migrate` reads an outsider's hold sentence as no hold: its `prose only:` lines count a sentence only from an OWNER, MEMBER, or COLLABORATOR or the bot login (D-16), through `triage_state.py`'s `trusted_holds`, as triage reads it, and its comment reads now carry each comment's author and association (#2531)
