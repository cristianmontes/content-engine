# ADR 0007 — Publish a fully verified episode workspace once

Accepted for Phase 5.1.E.4.A, including the refinements from Phase 5.1.E.4.A.1.
Implementation status for E.4.B is recorded in the
[architecture guide](../architecture.md#transactional-import).

## Context

The [storage audit](../research/transactional-import-storage-audit.md)
documents the gap between linking a file and replacing its manifest.
[ADR 0003](0003-workspace-storage.md) assumes a single trusted writer.
[ADR 0005](0005-creative-package-planning.md) and
[ADR 0006](0006-editorial-policy.md) define the in-memory eligibility gate.
A reader of the final episode name must never see a half-imported episode.

## Alternatives

All three options assume trusted local storage and a fresh full plan.

| Criterion | A. Direct population | B. Stage then publish | C. Immutable revisions and active selector |
| --- | --- | --- | --- |
| Complexity | Low write complexity, difficult rollback | Moderate, one commit point | High, revision and selector protocols |
| Storage reuse | Existing public calls | Same calls under private root plus stream adapter | Adapt lookup, dependency and selection |
| Atomic visibility | Partial until last registration | One complete directory appears | Requires atomic selector and consistent readers |
| Crash recovery | Ambiguous partial production state | Private leftovers or published receipt | Reconcile orphan revisions and selector |
| Idempotency | Incomplete history complicates retry | Verify receipt and imported inventory | Stable revision keys plus active selection |
| Concurrent imports | Long exclusion and reader coordination | Short publication lock, duplicate staging possible | Coordinate selectors and revision creation |
| Disk | One growing tree | One growing tree plus temporary ZIP | Multiple retained trees without deduplication |
| Future revisions | Manual migration | Explicit later migration | Native |
| Portability | Current filesystem constraints | Adds lock and no-replace directory rename | Adds selector durability and reader rules |
| Testability | Many observable intermediate states | Inject failures around one boundary | Cross-product of revisions and readers |
| Operations | Manual partial-state repair | Inspect leftovers and retry | Retention, activation and garbage collection |
| Local WSL | Fails visibility requirement | Preferred after mount qualification | Excess operational scope |
| Future batch | Partial jobs visible | Independent per-episode commits | Useful if revision selection becomes required |

## Decision

Use alternative B with sequential execution on local Linux under WSL.
Reuse and extend existing storage, preserving the workspace format and
registration history. Prepare and verify the complete workspace in private staging.
Use ~/workspace/content-engine-workspaces/ for episodes. Creative Studio
retains transport ownership. Store byte-identical members independently,
retain ZIP hash and size in the immutable registered receipt and keep ZIPs
outside the episode. Publish only from a verified READY plan. Require native local Linux no-replace rename on the same
mount and advisory coordination shared by all writers. Fail closed on
unsupported mounts. Never auto-replace a destination. Require explicit synchronization of files and directories.

For reuse, require a fresh READY plan, compatible
versions, matching episode, source member inventory, profile and normalized
identities, and a verified existing workspace and receipt. Following ADR 0006,
equivalent editorial provenance changes and ZIP repackaging permit read-only
ALREADY_IMPORTED with EDITORIAL_PROVENANCE_CHANGED and ARCHIVE_REPACKAGED
respectively. Both warnings can apply. Preserve first-import evidence and
downstream work. Return storedProvenance and incomingProvenance separately
in ImportResult. Changed source members conflict even when semantic hashes
match. See the [coverage audit](../research/transactional-import-storage-audit.md#fingerprint-coverage).

Report publicationState for this attempt independently of status and
destinationState. Derive retryable from recoveryAction. Only RETRY permits
a direct retry. Successful reuse is NOT_PUBLISHED.
A failed operation can be PUBLISHED. UNKNOWN requires reconciliation before
another publication. Preserve a pending operation marker outside the episode
across the commit window so another writer can enforce that rule after a crash.
A killed process provides no result.
Reconsider C only after a concrete revision requirement.

## Consequences

Readers using the final workspace path see one commit. Staging consumes
temporary space and failures can require operator inspection. Filesystem
visibility alone cannot promise survival of host or guest power loss.
The [design](../research/transactional-import-design.md) specifies identities,
layout and contract evolution. The [failure matrix](../research/transactional-import-failure-matrix.md)
defines recovery and acceptance tests.

Known limitation for future evaluation. The current profileFingerprint
includes ContentProfile.displayName. Changing only that label also changes
normalizedFingerprint and would cause CONFLICT under this decision.
Any future exclusion requires a separate compatibility review.

E.4.B covers implementation and synthetic testing.
Before E.4.C qualify the selected mount and authorize an isolated Icarus
trial. Prometheus remains under REVIEW for its external references.
