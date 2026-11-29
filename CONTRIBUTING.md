# Contributing

- Branch from `main`, open a pull request, and keep CI (`pytest`) green.
- **Templates**: follow `docs/adding-a-template.md`. Every template needs a synthetic source
  and a self-benchmark test.
- **Frontend**: lives in `frontend/`; API contract in `frontend/README.md`.
- **Never commit secrets** (`.env` is git-ignored) or large raw data (`data/raw/` is
  git-ignored; commit a fetch script instead).
- **Numbers in docs or answers must come from a logged run.** Put the run id next to any
  result you quote.

## Who owns what

| Area | Owner |
|---|---|
| Frontend UI | Əli Hüseynli |
| _fill in_ | |
