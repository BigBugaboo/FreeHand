# Personal fork

A desktop-focused personal fork of [microsoft/FreeHand](https://github.com/microsoft/FreeHand). The goal is to
iterate on features and configuration for daily desktop use faster than upstream.

## Branches

- `main` — untouched mirror of `upstream/main` (fast-forward only).
- `personal` — my changes. Work happens here.

## Sync with upstream

```bash
git fetch upstream --tags
git switch main
git merge --ff-only upstream/main
git push origin main
git switch personal
git rebase upstream/main
# resolve conflicts, run tests, then:
git push --force-with-lease origin personal
```

## Changes on `personal`

- **Direct Claude Code OAuth login**: `freehand login anthropic` accepts an `sk-ant-oat...` token. The provider
  sends it as `Authorization: Bearer` (not `x-api-key`) and adds the billing attestation below, so no local
  proxy is needed. Console API keys (`sk-ant-api...`) keep using `x-api-key`.
- **Claude Code OAuth billing attestation** (`src/freehand/runtime/providers.py`): when the Anthropic token
  starts with `sk-ant-oat` (a Claude Code OAuth token), prepend
  `x-anthropic-billing-header: cc_version=2.1.330.d01; cc_entrypoint=sdk-cli;` to the system prompt. Without
  it Anthropic returns a generic `429 rate_limit_error` even with a valid token and quota. API keys
  (`sk-ant-api...`) are untouched. Update `BILLING_HEADER` when Claude Code's version changes.
- Tests in `tests/test_providers.py`.

## Run

```bash
uv sync --extra dev
uv run freehand
uv run pytest -q
```

## Desktop

The desktop app is built from `desktop/` (Node 22.12 or later):

```bash
cd desktop
npm install
npm run app     # builds desktop/dist/mac-arm64/Freehand.app
# npm start     # runs without building
```

`/Applications/Freehand.app` is upstream's build. Build the desktop app from this checkout to use the
personal changes there; `uv run freehand` uses the checkout directly for the CLI.
