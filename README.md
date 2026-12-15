# Content Engine

Content Engine will transform a creative brief into a validated episode package
consumable by Video Engine. Content preparation and audiovisual rendering have
separate ownership and repositories.

## Current status

Phase 5.1.A bootstrap, version 0.1.0: installable Python package, CLI version and
local doctor commands, typed diagnostic models, isolated tests and architecture
documentation. No content generation or episode packaging exists yet.

Supported Python: **>=3.12,<3.13** (initial environment: Python 3.12.3 on Ubuntu
under WSL2). FFmpeg and FFprobe must be on PATH for doctor to pass. Their versions
are reported; multimedia compatibility policies are not yet defined.

## Setup

Use the existing .venv. For a fresh checkout without one, create it first:

```bash
python3.12 -m venv .venv
```

Install runtime and development dependencies in editable mode:

```bash
.venv/bin/python -m pip install -e ".[dev]"
source .venv/bin/activate
```

No environment variables or credentials are required. [.env.example](.env.example)
is informational; the application does not load dotenv files.

## CLI usage

```bash
content-engine --help
content-engine version
content-engine doctor
content-engine doctor --json
python -m content_engine --help
```

Without activation, prefix commands with `.venv/bin/`.
The version comes from installed distribution metadata, authored in
[pyproject.toml](pyproject.toml). Reinstall after changing package metadata.

Doctor checks Python 3.12 compatibility and FFmpeg/FFprobe discovery and successful
version invocation. It reports the active interpreter and virtual environment
status (informational), returning 0 on success or 1 on required check failure.
JSON includes an overall `ok` boolean and structured executable results.
It uses no network or provider calls, does not create or modify artifacts, and
does not require Video Engine. Each executable invocation has a five-second timeout.
It omits environment variables, raw errors and multimedia build configuration.

## Development and quality gates

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy src tests
.venv/bin/python -m pip check
git status --short
git diff --check
```

To format deliberately, run `.venv/bin/python -m ruff format .`.
Run all five CLI commands above separately as environment smoke tests. Regular
tests mock multimedia discovery and execution and need no installed FFmpeg,
network, services or media. Also inspect untracked files before the first commit:
`git diff --check` alone cannot check them.

Runtime dependencies are Pydantic v2 and Typer. pytest, Ruff and mypy belong only
to the dev extra. setuptools builds the src-layout package. Follow [AGENTS.md](AGENTS.md)
for typing, security, filesystem and scope requirements.

## Repository structure

```text
src/content_engine/
    __init__.py       Installed package version
    __main__.py       Python module entry point
    cli.py            CLI presentation
    diagnostics.py    Typed local diagnostics
tests/
    test_cli.py
    test_diagnostics.py
docs/
    architecture.md
    adr/0001-architecture.md
AGENTS.md
README.md
pyproject.toml
.gitignore
.env.example
```

## Related projects and next phase

Video Engine is the independent renderer (related stable release: v0.3.0).
video-tools contains experimental transcription and semantic subtitle tools.
Neither is imported, required, modified or copied by this bootstrap.

See [architecture](docs/architecture.md) and [ADR-0001](docs/adr/0001-architecture.md).
Generation, transcription, narration, subtitles, orchestration, persistence engines
and provider integrations are not implemented. There is no finalized episode
schema, integration compatibility guarantee, cost tracking or provenance store.

After review and approval of Phase 5.1.A, the next step is Phase 5.1.B: define
domain schemas and the explicit episode package compatibility boundary.
