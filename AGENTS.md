# Content Engine contributor guidance

## Purpose and scope

Content Engine turns a creative brief into a validated episode package for Video
Engine. Phase 5.1.A implements only packaging, a CLI, local diagnostics, tests and
architecture documentation. Future stages are proposals, not existing features.
Do not proceed to Phase 5.1.B until bootstrap review and explicit approval.
Do not create empty future modules or speculative frameworks.

## Architectural boundaries

- Content generation and audiovisual rendering are separate responsibilities.
- Video Engine owns rendering and remains independent of AI providers.
- Communication will use explicit, versioned episode package contracts; their
  schemas and compatibility rules belong to Phase 5.1.B.
- Never modify sibling projects, including video-engine and video-tools, or copy
  their implementations during bootstrap.
- Business logic must not depend on Typer or CLI presentation. Keep the CLI thin.
- When approved, isolate provider-specific implementations behind typed interfaces.
  No provider integrations or new infrastructure without explicit approval.
- Filesystem persistence is sufficient for the MVP. Do not introduce databases,
  queues, HTTP APIs, Docker or web interfaces without an approved scope change.
- Manual, assisted and automatic modes must share domain contracts and permit
  human review. Do not implement production modes during bootstrap.

## Python and development conventions

- Support Python 3.12; the initial package range is >=3.12,<3.13.
- Use the src layout and existing local .venv. Install editable with the dev extra.
- Give public interfaces explicit parameter and return annotations. Type internal
  business logic too; no untyped business logic or unnecessary Any annotations.
- Keep strict mypy enabled. No blanket type-check suppression; any narrow exception
  must have a documented, specific technical justification.
- Prefer small functions, explicit data flow and standard-library facilities.
  Use Pydantic v2 for validated models when needed, not speculative schemas.
- Follow Ruff linting and formatting. Use descriptive snake_case names and
  docstrings for public behavior. Avoid import-time work beyond package metadata.

## Testing and validation

- Add focused behavioral tests for new behavior and error paths. Regular tests
  must not require network access, providers, real media or installed FFmpeg.
- Mock executable discovery and execution at the boundary. Keep actual environment
  smoke tests separate. Use explicit subprocess timeouts and never shell=True.
- Run pytest, Ruff check, Ruff format --check, strict mypy on src and tests, and
  pip check before reporting completion. Run the CLI smoke commands after changes
  to packaging or diagnostics. Report failures and any checks not performed.
- Inspect git status and git diff --check. In a repository without commits, also
  inspect every untracked deliverable for whitespace and accidental artifacts.

## Dependencies

- Declare runtime dependencies in project.dependencies and development tools in
  the dev optional extra in pyproject.toml. Use compatible version bounds.
- Add dependencies only for current requirements; explain their necessity and
  record resolved versions in implementation reports. Do not install globally.
- No AI SDKs, models, GPU frameworks or multimedia Python libraries in bootstrap.
  Do not introduce dotenv before configuration actually needs it.
- pyproject.toml is the authoritative package version. Runtime code reads installed
  distribution metadata; do not add a second hardcoded runtime version.

## Security and filesystem safety

- Never hardcode credentials or commit secrets. Keep .env.example free of real
  values and speculative provider settings. Local .env files remain ignored.
- Never include secrets in logs, reports, test fixtures or exception messages.
  Do not dump environment variables or raw external tool stderr into diagnostics.
- Never commit generated media, local workspaces, virtual environments, caches or
  build metadata. Review untracked files before staging.
- Doctor must remain read-only: no network, provider calls, artifact writes or
  requirement for a sibling checkout. Report only needed environment information.
- Future artifact writers must validate paths, stay within explicit workspace
  roots, and avoid destructive overwrite or deletion without authorization.
- Preserve user-authored and existing artifacts. Reuse is different from explicit
  regeneration. AI outputs are not assumed to be deterministic.
- Future intermediate artifacts must support provenance, validation, selective
  regeneration and explicit reuse. External generation costs must be observable.

## Contracts and errors

- Version package contracts explicitly when introduced. Document producers,
  consumers, validation and compatibility before changing a shared contract.
  Do not equate application version with a future episode contract version.
- Phase 5.1.A diagnostic models are local bootstrap output, not episode schemas.
- Handle expected boundary errors explicitly with actionable, sanitized messages.
  Never silently swallow exceptions or return success for required check failures.
- Keep typed results separate from CLI exit handling. Unexpected programming
  errors must remain observable; avoid blanket exception catches.

## Documentation and Git workflow

- Update README for setup, commands and limitations; architecture docs for
  boundaries; ADRs for significant decisions and trade-offs.
- Clearly label proposed behavior. Do not claim compatibility that was not tested.
- Keep changes focused and inspect the final diff, including new files. Do not
  overwrite user changes, reset history or modify sibling repositories.
- During bootstrap work on the existing master branch. Do not create a remote
  repository, commit, push or tag unless the user explicitly changes that scope.
- Stop at the requested phase. Avoid premature abstractions and infrastructure.
