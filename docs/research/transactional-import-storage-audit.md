# Transactional import storage audit

Phase 5.1.E.4.A.1. Observed at 120f4ae. The final column describes future work under
[accepted ADR 0007](../adr/0007-transactional-creative-package-import.md).
No import was performed.

## Evidence and history

Links below point to the inspected baseline. In the matrix, S means
[storage tests](../../tests/test_storage.py), C [contract tests](../../tests/test_contracts.py),
Z [ZIP tests](../../tests/test_creative_packages.py), P [planning tests](../../tests/test_package_planning.py)
and E [editorial tests](../../tests/test_editorial_policy.py). Test names omit
the test_ prefix. A related test establishes only the behavior named in the
observation, never coverage of the gap.

| Commit | Boundary and evidence |
| --- | --- |
| b76c031 | [ADR 0003](../adr/0003-workspace-storage.md) and S specify single-writer initialization and registration. Comparing that commit with HEAD under storage shows only [workspace.py](../../src/content_engine/storage/workspace.py) changed. 5f5f11f exposed read_editorial and retained read_metadata as a wrapper. |
| 6293d9e | [Discovery audit](creative-package-contract-audit.md), [field matrix](creative-package-field-matrix.md) and [early proposal](creative-package-importer-proposal.md) document external variants. [Discovery tests](../../tests/test_creative_audit.py) exercise tooling, outside the production boundary. |
| 82e351f | [ADR 0004](../adr/0004-creative-package-validation.md), [validator](../../src/content_engine/creative_packages/service.py) and Z distinguish inspection from full validation. |
| abd855f | [ADR 0005](../adr/0005-creative-package-planning.md), [planning](../../src/content_engine/creative_packages/planning.py) and P define in-memory proposals and READY eligibility. |
| 120f4ae | [ADR 0006](../adr/0006-editorial-policy.md), [resolver](../../src/content_engine/creative_packages/editorial.py) and E separate field origins from episode identity. |

Source keys in the matrix refer to [W workspace](../../src/content_engine/storage/workspace.py),
[A artifacts](../../src/content_engine/storage/artifacts.py),
[M manifest](../../src/content_engine/storage/manifest.py),
[V verify](../../src/content_engine/storage/verify.py),
[L paths](../../src/content_engine/storage/paths.py),
[D domain references](../../src/content_engine/domain/artifacts.py),
[G generation provenance](../../src/content_engine/domain/provenance.py),
[B bounded reader](../../src/content_engine/creative_packages/archive.py),
[R mapping](../../src/content_engine/creative_packages/mapping.py),
[T plan types](../../src/content_engine/creative_packages/plan_models.py),
[U storage CLI](../../src/content_engine/storage_cli.py) and
[K package CLI](../../src/content_engine/package_cli.py).

## Compatibility matrix

REUSE keeps the primitive. EXTEND adds a guarantee around it. MISSING needs
new behavior. INCOMPATIBLE rejects a particular use. UNKNOWN needs a target
environment check.

| Capability | Classification | Observed behavior and implementation | Test evidence | Gap and future action |
| --- | --- | --- | --- | --- |
| Root ownership | EXTEND | U and [Root](../../src/content_engine/cli_common.py) take --root. L.workspace_path validates the workspace name. W.initialize may create parents. | S cli, invalid_init | No ownership policy. Require an explicit trusted existing production root. |
| Layout and directories | REUSE | W.initialize creates artifacts and reports plus four root files. A.register creates nested parents lazily. | S initialize, streaming_copy | Keep exact layout under a private parent until complete. |
| Episode identity | EXTEND | W.initialize defaults to episode ID but permits another workspace name. W.read_editorial checks folder name, metadata, brief and profile. | S initialize, invalid_init | Enforce equality of workspace ID and mapped episode ID for imports. Preserve external spelling separately. |
| Editorial snapshots | REUSE | L.canonical_json revalidates sorted indented alias JSON with defaults and final LF. W records raw hashes. | S initialize, json_and_dependencies | Use existing canonical bytes for normalized data only. |
| Artifact identity | REUSE | D.ArtifactReference stores ID, kind, portable path, media type, size and digest. M checks distinct IDs, paths and earlier inputs. | S json_and_dependencies, unknown_input_rejected_before_publication | Equal bytes may have different IDs. Preflight generated IDs against the whole plan. |
| Registration | EXTEND | A.register takes Path or Contract. A.measure hashes chunks of up to 1 MiB while copying. | S streaming_copy, json_and_dependencies | Accept a bounded binary stream internally and compare expected size and digest before linking. |
| Artifact file creation | REUSE | A.register closes a sibling temporary file then hard-links it to a fresh target. | S artifact_failure, no_overwrite | Requires hard links. Keep this operation private during import. |
| Atomic manifest replacement | REUSE | A._publish_manifest closes a sibling temporary file then replaces manifest.json. | S manifest_failure | Separate from linking. Use only inside staging for initial import. |
| Whole episode publication | MISSING | W.initialize renames a temporary sibling with an empty registration history. A publishes each later entry separately. | S initialize, manifest_failure | Stage the entire populated child and commit with one exclusive directory rename. |
| Existing workspace | EXTEND | W.initialize rejects an existing target before ordinary rename. | S initialize, init_failure | Check and rename are separate. Add no-replace publication and verified replay. |
| Existing file and overwrite | REUSE | A.register rejects an occupied target, used ID or destination, including conflicting file prefixes in history. | S no_overwrite, missing_artifact_cannot_become_directory | Never repair or replace an occupied target during import. |
| Duplicate names | EXTEND | B._directory checks NFC plus case folding. R.source_artifacts folds proposed destinations. M checks exact path equality and ancestor collisions. | Z collisions, duplicates_and_special, P collisions | Check the combined generated and original namespace before writes. |
| Containment and devices | REUSE | D.PortablePath restricts ASCII components and rejects reserved devices. L.contained requires a strict descendant. | C unsafe_paths, S invalid_destination | Apply to every generated destination and validate the episode directory as portable too. |
| Links and special files | EXTEND | L.checked rejects parent traversal and linked components. L.regular checks file type. B checks entry types. | S links, manifest_link, bad_sources, Z duplicates_and_special | Path checks and opens are separate. Pin roots and reject changes, special files and unsafe ownership. |
| Checksums and scan | EXTEND | V.verify checks snapshots, registered sizes and hashes, then scans artifacts for extras. W.inspect_workspace reads only recorded totals. | S integrity, invalid_manifest_and_metadata, manifest_failure | Reports and arbitrary root entries are outside the artifact scan. Add receipt, closed import inventory and semantic checks. |
| Temporary files and cleanup | EXTEND | W uses TemporaryDirectory. A uses NamedTemporaryFile. Empty parents or an unregistered target can remain. | S init_failure, artifact_failure, manifest_failure | Add per-operation ownership evidence and manual orphan recovery. No abrupt termination coverage. |
| Concurrent writers | MISSING | A.register reads then replaces a complete manifest. ADR 0003 assumes one trusted writer. | S no_overwrite is sequential only | Serialize cooperating mutations by root and workspace ID. Test processes, including ordinary storage writers. |
| Failure recovery | EXTEND | V detects an artifact left after manifest failure. A raises StorageError. | S manifest_failure, integrity | Detection alone cannot decide commit state. Verify final receipt on retry. |
| Durability | UNKNOWN | W and A close files without explicit sync barriers. | S init_failure tests exceptions only | Measure filesystem capabilities and exercise sync failures. No power-loss claim. |
| Provenance | EXTEND | M.Registration has UTC time, optional G and input IDs. T.EditorialProvenance describes input origins. | S json_and_dependencies, C configuration_and_zero_measurements, E resolution | Add ingestion receipt. Never invent provider evidence. |
| Persisted contracts | EXTEND | [Registry](../../src/content_engine/contracts.py), [workspace example](../../examples/workspace.json), [manifest example](../../examples/manifest.json), [schemas](../../schemas/) bind snapshots and ordered registrations. | C examples_and_export, S invalid_manifest_and_metadata | Add one versioned receipt as an artifact. Keep existing strict documents unchanged. |
| Serialized planning as write authorization | INCOMPATIBLE | T.ImportPlan excludes normalized objects from serialization. The validator releases member bytes. | P incomplete, replaced_input, cli | Run a fresh internal plan bound to a private source snapshot. |
| CLI | EXTEND | U offers workspace init, inspect, verify and artifact register. K offers package inspect, validate and plan. | S cli, Z package_cli, E cli | Add the single-package operation in E.4.B. |
| Target mount | UNKNOWN | ADR 0003 requires case sensitivity, hard links and local rename. | S streaming_copy exercises the test volume only | Verify the actual production mount independently before enabling publication. |

## Fingerprint coverage

Observed in 120f4ae. All five digests are SHA-256. The last three use
[normalization.fingerprint](../../src/content_engine/creative_packages/normalization.py)
with compact sorted-key UTF-8 JSON, unescaped Unicode, no nonfinite values
or trailing newline. Model dumps include defaults and nulls with aliases.
These digests differ in purpose from hashes of indented files on disk.

| Evidence | Included | Excluded or separate |
| --- | --- | --- |
| archiveSha256 | [archive.members](../../src/content_engine/creative_packages/archive.py) reads every container byte, including headers, member order, compressed data and ZIP metadata. | Host path, external filename and host stat fields. Size is also recorded independently. Detectable in-read changes invalidate the digest. |
| contentFingerprint | [verify_manifest](../../src/content_engine/creative_packages/integrity.py) hashes the full ordered list of root-relative names and actual inflated byte digests, including the source manifest. | ZIP root prefix, compression, ZIP metadata and entry order. No separate size, MIME, ID or dimension in the tuple. Declarations in the original manifest are themselves covered as bytes. |
| profileFingerprint | [planning](../../src/content_engine/creative_packages/planning.py) hashes the entire validated [profile](../../src/content_engine/domain/profile.py), including schema version, ID, display name, language, narrative style, tone, WPM, visual style, orientation, narration ID and ordered constraints. | File location, JSON whitespace and key order, editorial policy and separately supplied validation geometry. Even a profile display-name change is material today. |
| policyFingerprint | [resolver](../../src/content_engine/creative_packages/editorial.py) hashes the full [policy](../../src/content_engine/domain/editorial.py), including version, ID, display name, audience, objective and format. Null when absent. | File location, JSON formatting, explicit argument origins and episode or profile data. Editorial text is compared exactly. |
| normalizedFingerprint | [semantic_identity](../../src/content_engine/creative_packages/normalization.py) hashes both algorithm versions, profile digest, full proposed brief and script, neutral segment IDs, original narrative UTF-8 digest, all planned scene fields with normalized fixed-point seconds, character and visual reference models and sorted approved image ID/digest pairs. Arrays retain the order built by the mapper. Issued only for READY. | Neither ZIP nor member fingerprint enters directly. Excludes the editorial policy object, ID, digest, display name and origins, host paths, diagnostic wording, source generation time and unmapped research, metadata, prompts and quality fields. Mapped logical references can contain member paths. |
| normalizationVersion and mappingPolicyVersion | The same module defines NORMALIZATION_VERSION and POLICY_VERSION as 1.0 strings. Planning publishes them and semantic_identity embeds them under normalization and policy respectively. | These are algorithm selectors, independent of application, document and EditorialPolicy versions. No compatibility translator exists. |

### Membership proof and limits

B rejects duplicate normalized names before forming an inventory. It strips
the single root component and measures every inflated member. The
[service](../../src/content_engine/creative_packages/service.py) checks root
against document episode IDs. The manifest verifier rejects duplicate IDs,
self-listing, absent files, orphans and mismatched measurements. It marks
manifest.json NOT_APPLICABLE for self-coverage but retains it in the digest.
The precise payload is the compact UTF-8 JSON array
`["creative-members-v1",[[path,sha256],...]]` sorted by logical path.
Membership and count follow from the entire array. A rename, insertion,
deletion or byte change, even JSON whitespace, changes its input. All
[required documents](../../src/content_engine/creative_packages/contracts.py)
including metadata.json and quality-report.json and every approved PNG
participate. A valid change to source-only data can leave normalized identity
unchanged, as exercised by P identity. Manifest success alone cannot prove
full validation. The service can clear the digest on later failures and
inspection or review can still carry one.

E.4.A.1 read-only cross-check using the prior reports listed below.
Rebuilding the array from artifacts[].memberPath and reference.sha256
reproduced 14 of 14 recorded fingerprints. Each report contained 19 distinct
names including manifest, metadata and quality report. Removing one pair
at a time in memory changed all 266 corresponding digests. This checks
recorded inventory coverage without revalidating ZIPs or stored workspaces.

No digest change is needed for the current wire layout. A future verifier
must independently enumerate and measure the complete stored source tree,
match path, size and digest tuples to both receipt registrations and fresh
plan, and recompute the versioned payload. Bind the algorithm tag to receipt
1.0. Missing coverage, unknown hash rules or an unverified receipt cannot
authorize reuse. Current planning and storage alone lack that receipt,
reconciliation state and verifier. Historical ZIP metadata and manual input
origin cannot be reconstructed from normalized values. Preserve the first
receipt and check its integrity rather than inferring history from new inputs.
Neither these hashes nor the future local receipt authenticate an adversary
able to rewrite all evidence.

## Resource evidence

The [E.3.B measurement](editorial-policy-benchmark.md) records 13 READY,
one REVIEW with three external references, 168 decoded images, 1,267 words,
43.966 seconds including CLI startup and 13 complete identities. Summing the
verified column yields 266 sources. This phase reused those results.

Read-only E.4.A sample on 14 matching ZIPs under ~/workspace/creative-studio/inbox.
For each, compare hashlib.file_digest SHA-256 to the benchmark and the
archiveSha256 in the corresponding prior creative-studio diagnostics file
under phase-5.1.e.3/plans. All matched. Sum stat sizes and the sizeBytes of
each proposed artifact reference in those reports, filtering image/png for
the image subtotal. No inflation or media processing was needed.

| Logical bytes | ZIP | All members | PNG subset |
| --- | ---: | ---: | ---: |
| Sample | 454322458 | 462196867 | 461512357 |
| Largest individual value | 34881545 | 35409454 | 35362828 |
| Icarus | 31730659 | 32424935 | 32376301 |

One timed sequential open, read and SHA-256 pass summed to 1.386 s for the
archives, approximately 313 MiB/s. Cache state was uncontrolled. This is
a checksum proxy, not a disk write or crash experiment.

## Capacity projections

Use the requested WSL2 Ubuntu 24.04 target with two physical cores, four
threads, about 11 GiB and CPU only. Start serially. Assume the sample mix,
one copy of each member and a provisional 0.25 MiB per episode for canonical
documents and indexes. Count all episodes for sizing even though one is
currently ineligible. Exclude downstream products and filesystem allocation.

| Episodes | Separate inbox MiB | Members MiB | Estimated permanent workspace MiB | Full plan s | One extra member hash pass s |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 14 | 433.3 | 440.8 | 444.3 | 44.0 | 1.4 |
| 30 | 928.4 | 944.5 | 952.0 | 94.2 | 3.0 |
| 100 | 3094.8 | 3148.5 | 3173.5 | 314.0 | 10.1 |

Plan time scales as 43.966 × N / 14. Two independent full plans would
approximately double that component. One fresh validation per import is
mandatory even after a preview. Replaying the bounded member reader adds
inflation, hashing and copies without another FFmpeg pass. Pre/post checks
add roughly two member reads. Small files, repeated manifest rewrites, disk
contention and sync latency remain unmeasured. These are component estimates,
not end-to-end import timings.

With the [accepted staging design](transactional-import-design.md), peak
additional space from an empty target is roughly 67.3 MiB for the largest
sample bounds combined, including the provisional allowance. Rename reuses
the staged tree. Relative to final usage, temporary excess is one ZIP plus
small control files. Hard-link publication shares the temporary inode.
Allow at least the configured compressed plus expanded bounds (128 MiB
each by default in [Limits](../../src/content_engine/creative_packages/report.py))
plus separately bounded derived outputs, metadata, filesystem slack and
recovery space. Check free blocks and inodes but handle ENOSPC regardless.

Memory is per active job. Budget a provisional 512 MiB working allowance
to measure in E.4.C, not an enforced bound. Stream the ZIP copy, process one
member at a time and allow overlapping buffers, parsed JSON objects, PNG
inflation and FFmpeg memory. Limits include 16 MiB per image, 8 MiB combined
JSON and 16 million pixels. One hypothetical RGBA8 frame alone can use
about 61 MiB. Encoded limits cannot predict decoder or Python peak RSS.
