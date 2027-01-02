### Added

- Spec 162 (`shipmill items show`) is amended with `items show --schema`, which prints the answer's JSON Schema and reads nothing: every field described, every closed set of values an enum with each value's meaning, what null means in each field that can be null, built from the answer's types by the code `status --schema` uses, and the words both schemas mean alike defined once; the skills that read the answer name it; the spec is `approved` again until built (#4047)
