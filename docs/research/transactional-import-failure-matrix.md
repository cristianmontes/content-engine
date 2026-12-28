# Transactional import failure and acceptance matrix

Recovery rules accepted in [ADR 0007](../adr/0007-transactional-creative-package-import.md).
See [E.4.B synthetic evidence](../architecture.md#transactional-import). Production validation remains E.4.C work. Read with the
[lifecycle](transactional-import-design.md#lifecycle-and-byte-binding) and
[current limitations](transactional-import-storage-audit.md#compatibility-matrix).
The following outcomes guide synthetic regression tests and later integration.

## Result invariants

This table constrains [ImportResult](transactional-import-design.md#importresult-10).
Each row lists permitted combinations. Reject all others. Only RETRY sets
retryable to true. HUMAN_REVIEW needs correction or a human decision.
RECONCILE requires a locked inspection before any new commit, even if the
caller could otherwise retry. An action describes the import outcome,
independently of optional housekeeping warnings.

| Observed event | status | publicationState | destinationState | recoveryAction | retryable |
| --- | --- | --- | --- | --- | --- |
| First commit confirmed, synced and verified | IMPORTED | PUBLISHED | VERIFIED | NONE | false |
| Verified reuse, with or without warnings | ALREADY_IMPORTED | NOT_PUBLISHED | VERIFIED | NONE | false |
| Validation rejection or unsupported capability | BLOCKED | NOT_PUBLISHED | UNCHECKED | HUMAN_REVIEW | false |
| Editorial dispute or unresolved package finding | REVIEW | NOT_PUBLISHED | UNCHECKED | HUMAN_REVIEW | false |
| Valid but different workspace or confirmed damage | CONFLICT | NOT_PUBLISHED | VERIFIED or INVALID | HUMAN_REVIEW | false |
| Lock timeout or transient pre-commit failure with no unresolved intent | FAILED | NOT_PUBLISHED | UNCHECKED or ABSENT | RETRY | true |
| Disk exhausted before commit, unsafe configuration or definitive rename rejection needing correction | FAILED | NOT_PUBLISHED | UNCHECKED or ABSENT | HUMAN_REVIEW | false |
| Existing destination unreadable, earlier pending operation or marker failure before commit | FAILED | NOT_PUBLISHED | Any observation | RECONCILE | false |
| Rename outcome cannot be established | FAILED | UNKNOWN | Any observation | RECONCILE | false |
| Rename succeeded, parent sync failed | FAILED | PUBLISHED | PRESENT or UNCHECKED | RECONCILE | false |
| Rename succeeded, final verification failed or marker resolution failed | FAILED | PUBLISHED | INVALID, PRESENT, VERIFIED, ABSENT or UNCHECKED | RECONCILE | false |

For the last row use ABSENT only on confirmed subsequent disappearance,
VERIFIED only if verification finished before a control failure, and
PRESENT for incomplete verification with a known occupant. UNKNOWN describes
the syscall outcome, not uncertainty about the integrity of an existing
destination. Definite EEXIST never publishes. Resolve the current marker
after confirming refusal under lock and classify the occupant independently.
If marker handling fails, require reconciliation. FAILED alone conveys
neither absence nor permission to retry. Reject IMPORTED with UNKNOWN,
ALREADY_IMPORTED with PUBLISHED, VERIFIED reuse without full evidence,
and every PUBLISHED or UNKNOWN result carrying RETRY.

## Reconciliation

All managed writers must honor the per-episode pending marker specified in
[filesystem guarantees](transactional-import-design.md#filesystem-guarantees-and-trust).
A released lock alone cannot distinguish an interrupted rename. Preserve
the destination, private evidence and control record on ambiguous outcomes.
No automatic deletion or replacement. A killed process emits no ImportResult.

1. A later attempt acquires the same lock. Check the pending record and
   operation ownership before allowing a new commit. Reject unreadable,
   malformed or inconsistent evidence. If the filesystem suffered a suspected
   loss of durable state, require explicit inspection even if markers are
   absent. The recovery mechanism cannot recover lost evidence by inference.
2. With an occupied destination, verify the original operation's expected
   receipt digest, episode, directory identity, stored inventory, snapshots
   and registrations. Recheck and sync affected parent directories and
   complete outstanding verification. Do not use new inputs to rewrite
   historical evidence. Clear only a proven resolved marker and sync its
   directory. Then apply the semantic comparison against a fresh READY
   request. A matching later invocation returns ALREADY_IMPORTED with
   NOT_PUBLISHED. A different verified input conflicts. Neither result
   retroactively changes what the earlier process returned.
3. With confirmed absence and the intact unpublished child at the recorded
   identity, establish nonpublication under the trusted writer model,
   resolve the marker and release the lock. End this invocation without
   publishing, with FAILED, NOT_PUBLISHED, ABSENT and RETRY if safe.
   Start any later attempt from scratch. Never adopt abandoned staging.
4. If neither outcome can be proved, or any reconciliation sync fails,
   preserve all remaining evidence and any unresolved marker. Report FAILED, NOT_PUBLISHED, RECONCILE
   for this later attempt and request operator inspection. A confirmed
   corrupt occupant is a CONFLICT when there is no outstanding commit
   uncertainty. Never declare reuse on inaccessible or incomplete evidence.

A crash before the marker leaves only private scratch. A crash after marker
creation but before rename follows step 3 when evidence is intact. A crash
after rename and before marker resolution follows step 2 or 4. A lost
response after resolution uses normal existing-workspace verification.
None of these histories creates a synthetic response for the dead process.

## Recovery protocol

**Clean** means resolve any proven pending state under lock, release the
episode lock, then remove only this live operation's private files,
including captured ZIP and unpublished child,
while holding its operation lease. Verify the pinned parent, exact marker,
UID, inode, operation token and expected contents before descriptor-relative
cleanup. Refuse to traverse links or mounts. Never compute cleanup targets
from a ZIP name or final path. Unexpected entries, missing proof or cleanup
errors leave evidence for inspection and a warning. Never delete the final
destination, production assets, control locks or inbox files.

**Keep** adds preservation of any occupied destination to Clean. **Inspect**
means stop automatic cleanup where ownership or commit state is uncertain.
An operator should exclude writers, verify the root, owner and lease, compare
both names and the receipt with trusted inputs and backups, and run read-only
workspace verification. Existing verification alone cannot validate the
future import receipt. Require explicit authorization for any separate recovery
action. Never promote a stale stage or remove a directory based on age.
Retry means a fresh plan and locked destination decision, never resuming
partially written files. For abrupt termination the table gives the observed
state or next invocation, since the original process cannot return a result.

## Failure modes

| Failure and detection point | Result | Sanitized operator diagnostic | Cleanup | Retry | Human action |
| --- | --- | --- | --- | --- | --- |
| Invalid profile at load | BLOCKED | PROFILE_INVALID, select valid profile | Clean | Correct input | Yes |
| Invalid or missing selected policy at load | BLOCKED | POLICY_INVALID, check selected policy | Clean | Correct input | Yes |
| Blank explicit value at resolution | BLOCKED | EDITORIAL_VALUE_INVALID, supply text | Clean | Correct input | Yes |
| Missing brief field at planning | REVIEW | BRIEF_FIELD_REQUIRED, supply named field | Clean | Complete input | Yes |
| Editorial disagreement at resolution | REVIEW | EDITORIAL_VALUE_CONFLICT, reconcile named field | Clean | Resolve disagreement | Yes |
| External reference at semantic validation | REVIEW | REFERENCE_EXTERNAL_UNVERIFIED, verify source | Clean | Resolve evidence | Yes |
| Missing or unreadable input ZIP at capture | BLOCKED | ARCHIVE_UNREADABLE, check source access | Clean | Restore access | Yes |
| Invalid ZIP, unsafe path, bad size, CRC or coverage at validation | BLOCKED | Preserve validator code, request intact package | Clean | Correct source | Yes |
| ZIP changed during capture | BLOCKED | ARCHIVE_CHANGED, obtain stable input | Clean | Once stable | If repeated |
| Captured ZIP or member differs during replay | FAILED | SNAPSHOT_MISMATCH, stop publication | Inspect | After investigation | Yes |
| Decoder absent or timed out in validation | REVIEW | IMAGE_DECODER_UNAVAILABLE or IMAGE_DECODE_TIMEOUT | Clean | Restore decoder | If persistent |
| Decoder returns nonzero in validation | BLOCKED | IMAGE_DECODE_FAILED, check PNG and local decoder | Clean | Verify input and tool | Yes |
| Unexpected decoder infrastructure exception outside validated outcomes | FAILED | DECODER_FAILURE, inspect runtime | Clean | After diagnosis | Yes |
| Unsupported mount or no-replace primitive at preflight | BLOCKED | STORAGE_UNSUPPORTED, select qualified root | Clean | Change root | Yes |
| Destination permissions fail during setup or writes | FAILED | DESTINATION_ACCESS, check owner and permissions | Clean if safe | Restore access | Yes |
| Disk or inode exhaustion before commit | FAILED | STORAGE_FULL, free capacity safely | Clean | After space check | Yes |
| Duplicate generated ID or destination at preflight | BLOCKED | IMPORT_MAPPING_COLLISION, review plan | Clean | Correct mapping | Yes |
| Original copy, short write, hard link or manifest replacement fails in staging | FAILED | ARTIFACT_WRITE_FAILED, private copy incomplete | Clean | Retry after transient failure | If repeated |
| Brief, profile, policy or normalized script cannot be serialized or written | FAILED | NORMALIZED_WRITE_FAILED, check storage and serializer | Clean | After diagnosis | If persistent |
| Receipt creation or registration fails | FAILED | RECEIPT_WRITE_FAILED, commit withheld | Clean | Retry after transient failure | If repeated |
| Staged checksum or semantic mismatch | FAILED | STAGE_VERIFY_FAILED, commit withheld | Clean if safe | Diagnose first | Yes |
| Pre-commit sync fails | FAILED | STAGE_SYNC_FAILED, check filesystem | Clean | After diagnosis | Yes |
| Lock timeout with a visible pending marker | FAILED, NOT_PUBLISHED, UNCHECKED, RECONCILE | IMPORT_BUSY, allow active writer to finish | Preserve marker | Reconcile | If persistent |
| Private mkdir definitively refused | FAILED | STORAGE_FULL for ENOSPC, no CLEANUP_PENDING | No new directory | After correction | Yes |
| Episode lock release fails after verified reuse or publication | FAILED, VERIFIED, RECONCILE | LOCK_RELEASE_FAILED, preserve publication state | Clean owned scratch only | Reconcile | Yes |
| Unproven initial ownership | FAILED | CLEANUP_PENDING with primary diagnostic | Inspect | After inspection | Yes |
| Competing import at lock | ALREADY_IMPORTED or CONFLICT after recheck, FAILED on timeout | IMPORT_BUSY on timeout | Keep | Bounded fresh retry | Only conflict or persistent timeout |
| Existing incomplete workspace, corrupt receipt, mismatched identity or modified registered bytes | CONFLICT | DESTINATION_CONFLICT, preserve existing episode | Keep | Only after explicit resolution | Yes |
| Destination symlink, file or special object on final lookup | CONFLICT | UNSAFE_DESTINATION, do not follow | Keep | Inspect first | Yes |
| Race creates destination at rename | Reclassify under lock or FAILED if unstable | DESTINATION_CHANGED, verify occupant | Keep | Reconcile if unstable | If unstable |
| Cross-device or definite publication failure | FAILED | PUBLISH_FAILED, check mount and access | Clean after confirmed refusal and marker resolution | After correction | Yes |
| Process dies before rename | No response, final name unchanged by this attempt | On detection report abandoned staging | Inspect | Resolve any marker first | For remnants |
| Process dies after rename or response lost | No response, verified equivalent reuse after reconciliation | Reconcile receipt and sync | Inspect | Fresh reconciliation | If ambiguous |
| Parent sync, disk or verification failure after rename | FAILED, PUBLISHED | POST_COMMIT_CHECK_FAILED, preserve visible episode | Inspect | Reconcile before reuse | Yes |
| Host power loss or unknown rename outcome | No response if killed, otherwise FAILED with UNKNOWN only for ambiguous rename | COMMIT_UNCERTAIN, inspect both locations | Inspect | Reconcile before new publication | Yes |
| Orphan stage discovered | Independent episode may proceed if isolated, otherwise FAILED | STAGE_OWNERSHIP_UNKNOWN, inspect lease | Inspect | Independent stage only | For recovery |
| Stale lock name | Acquire existing safe inode normally, FAILED if busy or unsafe | LOCK_UNAVAILABLE, check live holder | Leave file | After bounded wait | If unsafe or stuck |
| Cleanup failure following verified commit | IMPORTED with WARNING | CLEANUP_PENDING, inspect owned scratch | Inspect | Verify on retry | For leftovers |

Preserve the existing [decoder classification](../../src/content_engine/creative_packages/images.py)
and [editorial codes](../../src/content_engine/creative_packages/planning.py).
Expose unexpected programming defects to developers. Do not hide them behind
a successful result or log sensitive source data.

## E.4.B minimum acceptance

Use synthetic [ZIP fixtures](../../tests/test_creative_packages.py), isolated
temporary roots and mocked decoder calls. Keep the [storage regressions](../../tests/test_storage.py),
[plan tests](../../tests/test_package_planning.py) and
[policy tests](../../tests/test_editorial_policy.py) independent of production data.

1. Exercise strict request validation, result and receipt round trips, missing
   and extra fields, wrong versions, unsupported algorithms, inconsistent
   origins, dependency order, duplicate IDs and paths, and schema regeneration.
   Confirm legacy workspaces still verify and cannot be adopted silently.
2. Import one- and multi-scene packages. Check all member bytes, canonical
   normalized documents, manifest self-coverage exception, stored narration,
   registry prefix and recomputed semantic identity. Test manual, policy and
   agreeing inputs, conflicts, external references and missing decoding.
   Assert zero published workspace for every non-READY plan.
3. Repeat with identical evidence and moved paths. Assert no changes to the
   workspace including mtimes. Recompress or reorder the ZIP, change policy
   metadata, origin, profile, editorial values and images individually.
   Verify the [semantic reuse table](transactional-import-design.md#identity-and-decision-order)
   and preserve recorded narration, renders and reports byte for byte.
   Require ARCHIVE_REPACKAGED for equal members in a different container,
   EDITORIAL_PROVENANCE_CHANGED for ID, display name, origin or equivalent
   manual/policy switches in both directions, both warnings together and
   neither for a path-only move. Assert the two returned evidence projections
   retain the correct archive sizes, digests, policy fields and origins.
   Preserve original receipt, policy presence or absence, snapshots, history,
   narration and rendered outputs including mtimes across every reuse.
4. Corrupt each snapshot, source, script, receipt, hash, ID and dependency.
   Delete entries, add orphans, alter registered bytes without changing size
   and add legitimate downstream registrations. Require correct distinction
   between valid suffixes, corruption and inaccessible state.
   Independently rebuild the sorted member payload. Omit, rename, duplicate,
   add and change members including manifest, metadata and quality report.
   Reject incomplete coverage, missing fingerprints, incompatible versions
   and a matching normalized hash paired with changed source-only evidence.
   Verify unknown versions and a changed effective profile never permit reuse.
5. Cover traversal, absolute and drive paths, reserved devices, NFC/case
   collisions, duplicate ZIP names, special files, hard links, linked roots,
   linked destinations, unsafe ancestors and swaps at open and commit.
   Substitute the inbox during capture and after capture. Assert detection
   during capture and exclusive use of snapshot bytes thereafter.
6. Use separate processes and barriers around final lookup and rename.
   Exercise identical and divergent contenders, simultaneous ordinary
   initialize/register, held and released locks, an empty directory created
   at commit, EXDEV and unsupported primitives. Poll the final path for
   absence or a complete tree. Require exactly one winning publication.
7. Inject each matrix failure at creation, writes, close, link, replacement,
   sync, rename, post-check and cleanup. Kill child processes immediately
   before and after commit. Verify retry results, scoped cleanup, no deletion
   of foreign sentinels, preservation of ambiguous stages and safe handling
   of stale names. Simulated exceptions do not establish power-loss durability.
   Distinguish failure before commit from successful rename followed by
   fsync or verification failure. Simulate unknown rename outcomes with and
   without an occupant. Exercise missing or conflicting marker evidence,
   marker sync failure, process death before and after rename with no response,
   and subsequent reconciliation by a separate process. Assert all writers
   refuse new publication until resolution. Require no replay writes to the
   episode and exactly one original receipt.
8. Test human summaries, every status, exit codes 0 through 4, single JSON
   output on expected errors, redaction, unchanged input hashes, absence of
   inbox writes and one full decoding pass per invocation. Require all prior
   tests and repository quality gates plus new tests to pass. Exercise
   the complete [result matrix](#result-invariants), rejecting contradictory
   status, publication, observation, retryability and recovery combinations.

## E.4.C minimum acceptance

Only after separate approval, qualify hard links, directory sync, locks,
same-mount exclusive rename and ownership in a disposable Linux test root.
Use a fresh isolated integration root outside production and Creative Studio.
Start with Icarus and the exact profile and policy from the
[benchmark](editorial-policy-benchmark.md#sha-256-identities). Require its
recorded ZIP and normalized digests, 19 byte-identical source registrations,
three derived registrations, successful workspace and receipt verification,
and a second invocation returning ALREADY_IMPORTED with NOT_PUBLISHED,
VERIFIED and no workspace modification. Compare equivalent manual input
with the stored policy, verify the warning and compare receipt and policy
bytes before and after.
Measure disk allocation, peak memory, elapsed validation, extraction, hash,
sync and retry costs. Exercise a conflicting request without mutation.

Verify Prometheus still produces REVIEW for all three historical references
and no workspace. Only with explicit scope for the remaining sample, repeat
single-episode trials against the unchanged dataset. Compare all identities
to the benchmark, investigate discrepancies and verify original SHA-256
before and after. Expected distribution is 13 eligible and one review,
never an acceptance shortcut. Do not depend on real inputs in CI.
