"""v2's host (spec 173, D-237): git on the checkout and the machine shipmill runs on, an adapter beside
`forge` and `store`. What it reads is decided on in `domain`, and what it keeps is written by `store`.
It imports `domain`, `policy` and itself, never `store` nor `forge`; `host.git` imports no other module
of it"""
