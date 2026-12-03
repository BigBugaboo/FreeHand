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
- **Sub-sessions** (`src/freehand/subsessions.py`, `freehand sub ...`): background child sessions with
  `parent`/`depth` metadata, a Freehand backend and a Cursor Agent backend. Tests in `tests/test_subsessions.py`.

## Sub-sessions

A parent session can start background children, each with its own context:

```bash
freehand sub spawn "fix the failing test"            # Freehand child
freehand sub spawn "audit the API" --backend cursor  # local Cursor Agent
freehand sub list
freehand sub wait <id>
freehand sub result <id>
freehand sub logs <id> --lines 80
freehand sub stop <id>
```

- The parent is `FREEHAND_SESSION` when run from a bash tool, or `--parent <id>`.
- Children are normal sessions with `parent`/`depth` in `session.json`; `freehand sessions` indents them.
- Registry and logs live in `<parent>/.state/sub-sessions/`.
- Limits: depth 2, 8 running children per parent. `--cwd` overrides the child's working directory.
- Freehand children use the same config and credentials as the parent; Cursor children run
  `cursor-agent -p ... --output-format json --workspace <cwd> --force` and do not create a Freehand session.

### Cursor backend

`cursor-agent` is installed at `~/.local/bin/cursor-agent`. Headless runs currently need auth:

```bash
cursor-agent login          # browser
# or export CURSOR_API_KEY=...
```

Then `freehand sub spawn "task" --backend cursor`. Cursor's own MCP config (`~/.cursor/mcp.json`) is separate;
on this machine it only contains a local `slack` URL (`http://127.0.0.1:8778/mcp`) that was not running. Once
it is, add it to Freehand with `freehand mcp add slack --url http://127.0.0.1:8778/mcp`.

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
