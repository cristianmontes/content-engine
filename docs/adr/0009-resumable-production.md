# ADR 0009 — Resume single-episode production from verified evidence

Implemented for the E.8.I experimental workflow. Pending architectural review.

## Context

[ADR 0007](0007-transactional-creative-package-import.md) and
[ADR 0008](0008-batch-preparation-and-external-narration.md) give imports,
exports and associations local identities. Two imports of identical text
can have different script IDs and different downstream report digests.
Replaying a previous issue ID would break the review boundary.

## Decision

Run the existing services sequentially for one selected episode. Record
immutable, numbered JSON checkpoints under a private per-episode directory.
Each invocation reconciles from the beginning, verifying service artifacts
even when logs are missing. Choose a runtime by engine revision, exact
timeline digest and subtitle planner inputs. Publish a compiled runtime
by no-replace rename. Video Engine checks the plan and owns incremental
rendering. On restoration, a private copy of base scene cache candidates
for the same WAV can save rendering. Video Engine checks dependencies and
bytes before reuse. Never import another run's output as a completed stage.

Require a trusted source workspace and a separately selected SHA-256 of
its registered effective review. Verify the workspace, historical association,
canonical export and complete chain. Rebuild alignment and classification
with the installed algorithms and reproduce the pinned report. Compare the
following canonical evidence under pcm-v1/asr-v1/align-v1/review-v1.

- Episode, canonical export digest, script document except generated script ID,
  ordered scene and segment identities, provisional timings and text.
- Source hash, size and type, WAV hash, size, samples, processing settings,
  measurements and tool versions.
- Entire transcription including timestamps, probabilities, model, runtime
  and tool hashes. Compare the complete raw alignment and every group in order.

Replace local registration, cache and serialized wrapper identities with
their verified content. A change to algorithm semantics requires bumping
the corresponding cache and equivalence versions. No fuzzy comparison.
Only direct human decisions from a fully matched report can project.
Reject mixed histories and chained projections. Validate the complete set
before the first write and allow identical partial projections to resume.
A derived-decision contains the original decision with operator, reason,
UTC time and context, source review digest, equivalence digest and local
issue binding. HUMAN denotes the origin of the judgment. The CLI identifies
the derivation. No new attestation, licensing or approval is implied.

## Consequences

A digest protects integrity, not operator authenticity. Obtain the pin from
trusted review records. Keep workspaces, runtime parents and installed
tools trusted. Cooperative locks serialize producers per studio and per
episode runtime. Individual services retain their own writer locks.
An external edit can invalidate a running selection. Verify it again at
completion. Interrupted jobs can leave private temporary files. Preserve
unknown publications and investigate conflicts before using a fresh runs
directory. Reassociation still invalidates ASR. Full unattended release,
cross-host locking and batch orchestration remain outside this decision.
