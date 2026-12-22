# Repository Guidelines

## Project Structure

DeskPilot is a Python MCP server for macOS desktop and browser automation. In `src/deskpilot/`, `server.py` registers tools, `native.py` and `browser.py` implement execution backends, and `backends.py` contains the sandbox and Freefall adapter. Use `flows.py` for linear workflows, `routines.py` for reusable recordings, and `runtime.py` for durable goals and evidence.

Keep unit tests in `tests/`, integration checks in `scripts/`, and guides in `docs/`. The Swift test window lives in `native/Fixture.swift`. Treat `research/freefall/` and its assets as an upstream reference snapshot, not active DeskPilot source.

## Development Commands

Run from the repository root:

- `uv sync --locked --python 3.12` installs the locked environment in `.venv/`.
- `.venv/bin/deskpilot --backend sandbox` starts the stdio MCP server without real desktop access.
- `.venv/bin/python -m unittest discover -s tests -v` runs the unit suite.
- `.venv/bin/python scripts/check_browser.py` exercises isolated Chrome profiles against a local site. Install Google Chrome first.
- `swiftc native/Fixture.swift -o .venv/bin/DeskPilotFixture` builds the window for `.venv/bin/python scripts/check_native.py`. See `docs/verification.md` for permissions.

## Coding Style

Use four-space Python indentation, `snake_case` functions and modules, and `PascalCase` classes. Prefix MCP tools with `computer_` and annotate their arguments. Run `uvx ruff format` and `uvx ruff check` on changed Python files only.

## Testing Guidelines

Name files `test_*.py` and methods `test_*`. Use `unittest.IsolatedAsyncioTestCase` for async behavior. No numeric coverage threshold is configured. Add regression tests for changed behavior. For recovery changes, simulate a lost receipt and verify that resuming does not repeat the write. Run `.venv/bin/python scripts/check_goals.py` for end-to-end goal verification.

## Commits and Pull Requests

Recent milestone commits use a short Chinese summary after a prefix such as `DeskPilot P8：`. Describe the behavior changed, not just the files edited. In pull requests, link relevant issues, list verification commands and results, and flag permission or compatibility changes. Include redacted screenshots for visible changes. Never commit browser profiles, credentials, or local evidence databases.
