# ADR 0008 — Prepare episodes sequentially for external narration

Accepted for Phase 5.1.F.1.A following the Phase 5.1.F.1 audit.
Batch preparation and narration handoff remain unimplemented.

## Context

External narration is the selected MVP direction. A human recording, a
locally processed recording or an external service such as ElevenLabs can
supply the same input. Operators need copyable text and a safe way to drop
off audio without editing Creative Studio ZIPs. A matching filename cannot
establish what was spoken or who approved it.

The [audit](../research/production-readiness-audit.md) and
[compatibility measurements](../research/creative-package-batch-compatibility.md)
establish read-only readiness. [ADR 0007](0007-transactional-creative-package-import.md)
already owns publication and recovery for one episode.

## Decision

- Accept provider-independent external narration. Keep transport separate
  from qualified workspace storage. Reuse ADR 0007 services for independent
  episode transactions. No persistent watchers, databases or message brokers.
- Run explicit sequential CLI jobs over a deterministic inventory. Group by
  validated mapped episode ID before writing. Isolate ambiguous groups.
  Preserve each importer's result and recovery instructions independently.
- Keep the managed workspace authoritative. Publish verified script text
  separately under transport using immutable, hash-addressed revisions.
  Leave source ZIPs, supplied audio and existing exports in place.
- Start with one selected script, language and narration per episode.
  Match a safe filename only to discover candidates. Require explicit
  association to a particular export and independent correspondence review. Keep
  technical validation, human review, usage rights and release decisions separate.
- Derive readiness from current observations and verified immutable evidence.
  Persist facts and decisions with their input hashes. A prior batch report
  never authorizes a write. Missing audio is an ordinary waiting condition.
- Adopt the [service boundaries and CLI](../research/external-narration-readiness-design.md)
  and [recovery rules](../research/production-readiness-failure-matrix.md)
  including aggregate exit precedence 1 > 4 > 3 > 0 after parsing (usage 2).
  Keep costs and optional provider details out of core identity.

## Alternatives and consequences

| Alternative | Benefit | Reason to defer or reject |
| --- | --- | --- |
| Single transaction across a batch | One apparent commit | One invalid episode would hold back all others. There is no atomic commit across workspace and transport mounts. |
| Parallel workers or a watcher | Lower latency for new files | More decoder contention, transfer races and operational complexity on the measured laptop |
| Mutable lifecycle flag | Cheap status reads | Goes stale when files change outside the application. Rechecking hashes costs I/O but detects replacements. |
| Replace a flat episode text file | Easy to locate | Destroys evidence of edits and obscures which version a narrator received |
| Put audio inside the ZIP or invoke a provider directly | One delivery or generation path | Changes source identity or couples preparation to a service and its credentials |

Sequential jobs can repeat validation and leave an imported episode waiting
for export. Independent recovery and predictable resource use justify the
extra work. Operators must select revisions and resolve conflicting files.

## Implementation roadmap

| Phase | Scope |
| --- | --- |
| 5.1.F.2.A | Correct [F-01 and F-02](../research/production-readiness-audit.md#f2a-importer-corrections) independently of new functionality |
| 5.1.F.2.B | Define versioned readiness, association and reporting contracts |
| 5.1.F.2.C | Implement deterministic discovery and strictly read-only dry-run |
| 5.1.F.3 | Prepare sequentially with private snapshot preconditions and independent transactional imports |
| 5.1.F.4 | Publish managed canonical v1 narration exports with no-replace recovery |
| 5.1.F.5 | Discover external recordings, associate them explicitly and detect stale evidence |
| 5.1.F.6 | Validate real integration and narration readiness against the MVP gates |

Test concurrency, interruption and partial success on disposable inputs
before real integration. Qualify actual storage before production writes.
Immutable audio ingestion, media checks and approval workflows require
separate implementation review. Audio normalization, transcription,
alignment and rendering integration each remain separate downstream
milestones. Acceptance grants no permission to run imports or process media.
