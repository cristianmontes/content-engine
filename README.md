# Content Engine

Content Engine will transform a creative brief into a validated episode package
consumable by Video Engine. Content preparation and audiovisual rendering have
separate ownership and repositories.

## Current status

Phase 5.1.C adds local workspace storage, registration and verification
to the 0.1.0 CLI. Content generation and episode packaging remain future work.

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

## Contract workflow

Run from the repository root in the activated environment.

```bash
content-engine validate brief examples/brief.json
content-engine schema export script
for name in artifact brief profile provenance script workspace manifest
do
    content-engine validate "$name" "examples/$name.json" || exit 1
    content-engine schema export "$name" | diff - "schemas/$name.schema.json" || exit 1
done
```

Validation reads one local JSON file without resolving references or invoking
providers. Success returns 0, a document or read error returns 1 and invalid
command usage returns 2. Export prints a schema to stdout. Redirect to a fresh
file to review changes. The checked-in [schemas](schemas/) come from Pydantic
2.14.4. Review generated diffs after changing Pydantic versions.

| Name | Model | Illustrative input |
| --- | --- | --- |
| brief | EpisodeBrief | [Prometheus request](examples/brief.json) |
| profile | ContentProfile | [Editorial preferences](examples/profile.json) |
| script | ScriptDocument | [Two-segment excerpt](examples/script.json) |
| artifact | ArtifactReference | [Script bytes](examples/artifact.json) |
| provenance | GenerationProvenance | [Manual preparation](examples/provenance.json) |
| workspace | WorkspaceMetadata | [Editorial snapshots](examples/workspace.json) |
| manifest | ArtifactManifest | [Registered script](examples/manifest.json) |

All examples are illustrative and unapproved. The Spanish excerpt combines
the first sentence of voice laboratory Script C with Script A. It does not
attempt to fill 60 seconds. The manual timestamp is illustrative. Tests check
the brief checksum, joined narrative checksum and script file size and hash.

See [architecture](docs/architecture.md) for validation conventions and
[ADR-0002](docs/adr/0002-core-contracts.md) for the integration decisions.
No sibling checkout, voice runtime or renderer is required for these commands.

## Workspace workflow

Use a fresh workspace name under a trusted, local, case-sensitive root.
The default name comes from the brief. Pass `--workspace another-draft`
to init to create a separate workspace for the same episode.

```bash
content-engine workspace init --root ./workspaces \
  --brief examples/brief.json --profile examples/profile.json
content-engine workspace inspect --root ./workspaces prometheus --json
content-engine artifact register --root ./workspaces --workspace prometheus \
  --id script-v1 --kind script --source examples/script.json \
  --destination artifacts/scripts/script-v1.json --media-type application/json
content-engine workspace verify --root ./workspaces prometheus --json
content-engine validate script workspaces/prometheus/artifacts/scripts/script-v1.json
```

After registration the layout is

```text
workspaces/prometheus/
    workspace.json
    brief.json
    profile.json
    manifest.json
    artifacts/scripts/script-v1.json
    reports/
```

Git ignores `workspaces/`. Keep custom roots outside Git or ignore them
explicitly. Root and source paths must avoid symlinks and parent components.
Choose a filesystem supporting hard links and atomic renames. Use one writer
at a time and keep inputs stable. Run verification after writes finish.

Registration copies a regular file byte for byte. The declared kind and
media type are descriptive. Validate JSON separately. For typed canonical
JSON, pass a validated domain document as the Python `register` source.
New versions require a fresh artifact ID and path under `artifacts/`.
Inspection reports recorded totals. Verification reads actual bytes and
returns 1 on any issue, including unexpected files. Neither command repairs
files. Inspect and preserve unregistered files before deciding whether to
register a copy under a fresh path. See [recovery details](docs/adr/0003-workspace-storage.md).

Phase 5.2 awaits human review.
