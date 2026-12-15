# Content Engine architecture

## Implemented: Phase 5.1.A

The current application contains package metadata, Typer CLI commands (`version`
and `doctor`), and Pydantic diagnostic results. Diagnostic logic has no Typer
dependency. It reads the local Python environment and invokes FFmpeg/FFprobe with
bounded timeouts, without network requests or artifact writes. Tests isolate these
external boundaries. No production stages, domain contracts, persistence layer or
provider integrations have been implemented.

## Responsibility boundary

Content Engine will own creative brief interpretation, structured scripts,
editorial and visual profiles, character consistency, storyboards, image and
narration preparation, transcription and word alignment, timeline planning,
semantic subtitles, package validation and incremental content orchestration.

Video Engine owns audiovisual rendering. It remains independent of AI providers
and consumes prepared inputs. Content Engine must not embed its rendering
implementation or require its checkout for bootstrap diagnostics. video-tools is
an experimental sibling, not a bootstrap dependency. Both siblings are read-only.

## Proposed integration boundary (not a contract)

Content Engine will emit an explicitly versioned episode package with validated
assets and metadata that Video Engine can consume. The producer and consumer
must agree on supported versions and validation responsibilities. Application
release versions and episode contract versions are distinct concerns.
No filenames, schemas, field requirements, migration policy or compatibility with
Video Engine v0.3.0 are finalized here. Phase 5.1.B will establish these through
review of the integration requirements.

## Proposed stage dependency graph

This graph describes possible dependencies, not an implemented execution plan:

```mermaid
flowchart TD
    B[Creative brief] --> P[Editorial and visual profiles]
    B --> S[Structured script]
    P --> S
    P --> C[Character consistency]
    S --> SB[Storyboard planning]
    C --> SB
    SB --> I[Manual or generated images]
    S --> N[Manual or generated narration]
    N --> A[Transcription and word alignment]
    S --> T[Timeline planning]
    I --> T
    A --> T
    A --> U[Semantic subtitles]
    T --> U
    I --> E[Episode validation and packaging]
    N --> E
    T --> E
    U --> E
    E --> V[Video Engine rendering]
```

Human review must remain possible at stage boundaries and before package handoff.
Manual mode supplies authored assets; assisted mode combines human decisions and
generation; automatic mode executes approved policies. All modes must share the
same domain contracts and validation rather than separate incompatible pipelines.

## Proposed artifact lifecycle

Filesystem-based persistence is sufficient for the MVP. Intermediate artifacts
must eventually support provenance, validation, selective regeneration and explicit
reuse. Reuse selects an existing validated artifact; regeneration performs work
again and creates a newly attributable result. Generative AI outputs are not
assumed deterministic, even for identical input. A future orchestrator must not
silently equate an input match with equivalent generated content.

Future provenance should connect artifacts to input identities, stage and tool
versions, relevant generation settings, validation results and human decisions.
Generation costs must eventually be observable, with estimates distinguished from
reported actual usage. Secrets must never enter artifacts, provenance or reports.
Storage structure, invalidation, retention and accounting schemas remain open.

## Proposed provider strategy

Introduce typed provider interfaces only alongside approved concrete use cases.
Provider-specific SDKs, response mapping and failure handling belong in adapters;
domain logic and Video Engine remain independent of them. Business logic must
also remain independent of CLI implementation. Do not add provider frameworks,
registries or speculative interfaces during bootstrap.

## MVP direction and non-goals

Prefer local CLI execution, filesystem artifacts and explicit human controls.
Avoid premature abstractions and infrastructure. The bootstrap excludes script or
storyboard generation, image or narration generation, voice cloning, transcription,
subtitles, episode packaging, artifact storage engines, caching and orchestration.
It also excludes HTTP APIs, databases, queues, Docker and web interfaces.
These exclusions are scope boundaries, not promises about future implementation.

See [ADR-0001](adr/0001-architecture.md) for the initial decisions and trade-offs.
