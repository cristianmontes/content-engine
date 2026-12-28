# Production readiness audit — Phase 5.1.F.1

**Decision for operators.** The current CLI can check the entire sample
one package at a time. Thirteen plans are eligible for a future import attempt.
Prometheus still needs three external references. No batch command, managed
text handoff or external audio intake exists. Keep unattended runs disabled.

See the [measured compatibility and credit tables](creative-package-batch-compatibility.md),
[accepted handoff](external-narration-readiness-design.md),
[failure matrix](production-readiness-failure-matrix.md) and
[accepted ADR 0008](../adr/0008-batch-preparation-and-external-narration.md).

## Baseline and scope

On 2026-12-27 the clean branch `feature/production-preparation` pointed at
`645528bfe1de0d26a4adf4b7fdebcb45907a5d5b`, tag `v0.1.0-alpha.2`.
The editable distribution still identifies itself as 0.1.0. The tag,
application version and contract versions have distinct purposes.
Python 3.12.3 ran in `.venv` with Pydantic 2.14.4 and Typer 0.29.3.
Development tools were pytest 9.2.0, Ruff 0.17.7 and mypy 1.20.2.
Doctor reported FFmpeg and FFprobe 6.1.1-3ubuntu5 available. The dependency
check, 430 baseline tests, Ruff checks and strict type checking passed.

The CLI exposes version, doctor, schema export, contract validation,
workspace init/inspect/verify, artifact register, script budget/prompt/validate/import
and package inspect/validate/plan/import. Only read-only services touched
the real inputs. Test imports used isolated fixtures. No external calls,
audio processing, transcription or rendering were part of the audit.

The Creative Studio root had inbox, narrations, processing, processed,
failed, archive and diagnostics. The inbox contained 14 ZIPs. Narrations,
processing, processed, failed and archive were empty. Diagnostics held
prior phase directories. The planned narration-scripts directory was absent.
No candidate matching or audio quality conclusion can be drawn from an
empty drop directory. No production directory was provisioned.

## Component assessment

Paths below are relative to [the implementation](../../src/content_engine/).
Verified means exercised in this audit or its automated suite. Prior real
import evidence is explicitly identified.

| Area | Classification | Evidence and reuse boundary |
| --- | --- | --- |
| Contracts and CLI | Implemented and verified | contracts.py registers 11 typed documents. package_cli.py delegates to the public services. Keep presentation outside application logic. |
| Inspection and validation | Implemented and verified | creative_packages/archive.py bounds ZIP reads. service.py differentiates headers and full decoding. integrity.py checks inventory. All 14 completed both passes. |
| Editorial intent and planning | Implemented and verified | editorial.py resolves exact explicit and policy values per field. planning.py requires complete verification for READY. ImportPlan.normalized is in-memory only. Never treat report JSON as a write permit. |
| Mapping and fingerprints | Implemented and verified | mapping.py scopes IDs. normalization.py preserves narrative and hashes the semantic projection. Archive bytes, inflated member inventory, validated profile, policy and normalized content answer different identity questions. Keep all existing algorithms including profile displayName. |
| Script extraction | Implemented and verified | domain/script.py joins segment text in array order. script_generation/budget.py counts words. Use verified selected ScriptDocument bytes rather than prompts or a second parser. |
| Deep verification | Implemented and verified | storage/verify.py checks snapshots, references and unregistered files. creative_packages/receipt.verify_workspace adds import prefix, metadata, source inventory and semantic verification. The existing Icarus episode passed. |
| Transactional publication, conflict and reuse | Implemented but not verified for this workflow | importer.import_package accepts ImportRequest and returns ImportResult. Private capture, fresh plan, early and final locked decisions, no-replace rename, parent sync and pending reconciliation are tested individually. Only the [prior Icarus benchmark](icarus-transactional-import-benchmark.md) exercised real publication. No F.1 real writes. |
| Locking and recovery | Implemented but not verified for this workflow | storage/linux.py and creative_packages/transaction.py coordinate writers and leases. Preserve publicationState, destinationState, recoveryAction and retryable. No multi-episode or cross-root atomicity. |
| Artifact lineage | Partially implemented | storage/workspace.py, artifacts.py and manifest.py provide canonical snapshots, measured copies, ordered input IDs and optional provenance. Manual script import registers another script. Explicit active selection, external bindings, approvals and stale detection are missing. |
| Batch, export and audio | Missing | No discovery coordinator, aggregate report, safe export service, stable audio matcher, media acceptance, rights gate or downstream readiness projection. Doctor availability does not establish media validity. |

## Narration evidence

All 14 in-memory proposals preserved the complete original narrative after
reversing only the segment separators. The application checks ordered text
equality while normalizing. Repeated UTF-8 extraction matched each reported
internal SHA-256. Each script had 12 segments and 22 LF characters. The
sample included Spanish accents, 13 opening question marks, four opening
exclamations and four pairs of guillemets. The method emits only segment
text. It excludes separate IDs, roles, titles, instructions, visual guidance
and prompts. It cannot detect instructions embedded in spoken text itself.

The prior integration root `content-engine-integration/phase-5.1-e-4-c/`
contained one Icarus workspace. Its verified registered script equalled
the fresh normalized model. The canonical extraction and
`reports/icarus-narration-review.txt` matched semantically and byte for byte,
519 code points and 544 UTF-8 bytes, SHA-256
`554bca9ed920643e6d921c27485bfbc397339f8709ae55d4eeb5d2038ca29e46`.
The original single-space narrative instead hashes to
`418f185bbeaa8c4f1b4fad6b7bf7b2c578641e43c57cd87da8896731cc1a5bcd`.
That difference is SEPARATORS_ONLY. Plain text is suitable for manual copying.
Check pasted content for collapsed blank lines, changed quotation marks,
normalization or added whitespace before generation. Clipboard and provider
behavior were not tested.

## Operational decision

The environment exposed four logical processors and about 11 GiB RAM.
Start with explicit sequential runs, bounded per-package processing and
independent recovery. Avoid overlapping decoders and large private copies.
The measured service calls do not predict batch throughput. Keep the existing
five-second lock timeout pending production evidence. Qualify actual mounts
and preserve the trusted-owner model. A process crash test cannot establish
power-loss durability. Prior review observations F-01 (late lock release
can break JSON after reuse warnings) and F-02 (false cleanup warning when
allocation failed) were open at audit time. See the [F.2.A resolution](#f2a-resolution).

Before and after inventories matched for the inbox (14 ZIPs plus its root)
and the entire prior integration run (117 entries including its root).
Comparison covered relative paths, type, size, permissions, inode, mtime,
ctime and SHA-256 for regular files. Access times were excluded because
reading may update them. Raw inventories stayed outside the repository.

## F.2.A importer corrections

The [original review findings recorded in the Icarus benchmark](icarus-transactional-import-benchmark.md#limits-and-outstanding-technical-debt)
were open at the audit baseline. Neither occurred naturally in that run.
Both were non-blocking for isolated validation. The audit required these
corrections before unattended automation, independently of batch features,
in the following order.

1. **F-01, higher priority, loss of structured failure output.**
   [Importer](../../src/content_engine/creative_packages/importer.py)
   comparison adds provenance warnings to shared attempt findings before
   [writer release](../../src/content_engine/storage/linux.py). A late close
   error sends them into the failure result. The
   [result validator](../../src/content_engine/creative_packages/import_models.py)
   permits those differences only for ALREADY_IMPORTED, so construction can
   fail and leave CLI stdout empty. Scope comparison warnings to successful
   reuse while preserving both provenances, primary errors and cleanup findings.
   Inject a post-close I/O error on the episode lock with repackaging,
   changed editorial origin and both together. Assert parseable JSON, exit 1,
   FAILED, NOT_PUBLISHED, VERIFIED, RECONCILE, no success-only warnings and
   unchanged destination. Verify normal reuse still returns exact warnings
   after reconciliation.
2. **F-02, lower priority, misleading recovery diagnostic.**
   The importer sets allocating before
   [transaction.start](../../src/content_engine/creative_packages/transaction.py)
   calls mkdir. A definite refusal can therefore report CLEANUP_PENDING
   without any allocated directory. Distinguish confirmed refusal from
   successful creation and uncertain ownership. Preserve the original failure
   and avoid deleting uncertain residue. Inject ENOSPC at private mkdir and
   assert STORAGE_FULL, no private directory, no publication and no cleanup
   warning. Contrast with stat or open failure after creation and ambiguous
   allocation, where the warning and conservative recovery must remain.

## F.2.A resolution

Both findings above were open at the F.1 audit baseline. F.2.A resolves
them in the single-episode importer. The original integration measurements
remain unchanged. The [regression tests](../../tests/test_import_corrections.py)
use disposable roots, synthetic packages and injected local failures.

- **F-01.** Before correction, a close error after either provenance
  difference or both produced a validation error and empty JSON output.
  The importer now derives comparison warnings only for ALREADY_IMPORTED.
  A failed lock release after a completed decision reports LOCK_RELEASE_FAILED,
  exit 1 and one validated FAILED document. Verified reuse retains both
  provenances and NOT_PUBLISHED for this attempt. A completed rename retains
  PUBLISHED. Both tested cases retain VERIFIED and require RECONCILE.
  Tests cover unchanged reuse, each difference, both together, publication,
  subsequent verified reuse and coexistence with a real cleanup warning.
- **F-02.** Tracking allocation before token generation caused a false
  CLEANUP_PENDING on token failure, ENOSPC at mkdir and collision with a
  foreign directory. The transaction now records possible residue at mkdir.
  Definite local refusals retain the primary error alone. Ambiguous I/O and
  failure after creation still require inspection. Tests distinguish these
  cases, preserve unrelated files and check that cleanup never runs before
  ownership verification.

These checks assume cooperative writers and the existing qualified local
filesystem model. Simulating an error after closing a descriptor does not
prove release after every possible kernel failure. Unknown allocation
outcomes may still require manual inspection. Production mount qualification
and unattended batch execution remain outside this correction.
