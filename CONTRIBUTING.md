# Contributing & Governance

## Sole Maintainer & Merge Policy
This repository is created and maintained exclusively by **David Skřeček**.
Only the maintainer has write and merge access. No third-party or automated merges are permitted; any Pull Request must be explicitly reviewed and approved by the maintainer.

## Reporting Issues & Contact
- **GitHub users**: Please open an issue in the [GitHub Issues tracker](https://github.com/davidskrecek/mcp-is-muni/issues) for bug reports or feature requests.
- **Non-GitHub users**: You can reach out directly by email at `davidskrecek@gmail.com`.

## Forking
You are welcome to fork this repository for your own use, provided that you clearly credit it as a fork of `davidskrecek/mcp-is-muni` by David Skřeček.

## Local Development
1. Clone the repository and install dev dependencies:
   ```bash
   uv sync --extra dev
   ```
2. Run checks before opening a PR:
   ```bash
   uv run ruff check mcp_is_muni tests
   uv run mypy mcp_is_muni
   uv run pytest
   ```
   All tests use mocked HTTP (`respx`); never run live requests against `is.muni.cz` in tests.
