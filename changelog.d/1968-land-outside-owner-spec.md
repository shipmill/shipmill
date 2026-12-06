### Changed

- Spec 121 (land as the App from a repository outside shipmill's owner) specifies a local land job: `shipmill init --caller --land-as-app` writes `.github/workflows/shipmill-land.yml`, a marked copy of `land.yml`, for a repository whose owner isn't `shipmill`, so it lands as the App with the key still in `land-environment`, and `doctor`'s `landing` row fails when the copy's `land.yml` digest or text no longer matches (#1968)
