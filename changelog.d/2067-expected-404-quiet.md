### Fixed

- `shipmill gh` writes no longer print a `gh: Not Found (HTTP 404)` line for each path in their text the leak check reads as an owner/name reference, such as `tests/test_x.py`: that read's 404 is an expected answer and stays off stderr, while any other failure of it, and a 404 on the write's own repo, still print as before (#2067)
