# ADR-0001: Independent CLI-first Content Engine bootstrap

- Status: Accepted for Phase 5.1.A bootstrap; future contracts remain undecided
- Date: 2026-12-14

## Context

Video Engine is a stable audiovisual renderer. Creative content preparation will
have different dependencies, nondeterministic generation behavior, review needs
and external costs. Coupling these concerns would complicate the renderer and
its release lifecycle. The initial working environment is Ubuntu on WSL2 with
Python 3.12.3 and an existing local virtual environment.

## Decision

1. Maintain Content Engine in an independent repository and package.
2. Support Python >=3.12,<3.13 initially, matching the verified environment.
3. Use CLI-first execution with Typer and a separate typed logic layer.
4. Use filesystem-based persistence for the future MVP; implement no storage
   engine in this phase.
5. Keep generation separate from Video Engine rendering. Plan an explicit,
   versioned episode package boundary, to be defined in Phase 5.1.B.
6. Use setuptools with a src layout, Pydantic v2 for validated models, pytest,
   Ruff and strict mypy. Runtime version reads installed package metadata.

## Alternatives considered

- Put generation inside Video Engine: fewer repositories, but mixes rendering
  with provider dependencies, costs and changing creative workflows.
- Copy experiments from video-tools: quick access to prototypes, but imports
  implementation assumptions before contracts and responsibilities are agreed.
- Build a service or web application first: supports remote collaboration, but
  adds deployment, authentication and operational needs before the local workflow
  is established.
- Introduce a database or orchestration platform immediately: stronger centralized
  querying and scheduling, but unnecessary infrastructure for the bootstrap.
- Support multiple Python minors immediately: broader installation reach, but
  requires a tested compatibility matrix beyond the current environment.

## Consequences and trade-offs

Separate repositories allow independent releases and protect rendering from AI
provider coupling. They require explicit contract ownership and integration tests
later. A narrow Python range simplifies initial validation but excludes other
runtimes until support is deliberately extended. CLI-first execution makes local
automation straightforward but does not provide a collaborative UI.

Filesystem persistence is inspectable and simple but will need deliberate path,
concurrency and artifact lifecycle rules. Those mechanisms are not implemented
now. Nondeterministic generation makes explicit reuse, provenance and human review
necessary future concerns. A versioned handoff must be designed before claiming
compatibility with any renderer release.

No episode schemas or provider interfaces are finalized by this ADR. Bootstrap
approval is required before Phase 5.1.B begins.
