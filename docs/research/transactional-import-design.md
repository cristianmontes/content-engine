# Transactional Creative Package import design

Architecture accepted for E.4.A including E.4.A.1. [ADR 0007](../adr/0007-transactional-creative-package-import.md)
compares alternatives. The [compatibility audit](transactional-import-storage-audit.md)
maps the pre-implementation baseline to code and tests. This document
records the design. See [E.4.B implementation](../architecture.md#transactional-import)
for tested behavior and production limitations.

## Ownership and layout

Use the approved pre-provisioned, user-owned local Linux root
~/workspace/content-engine-workspaces, outside both checkouts and Creative
Studio. The conceptual creative-studio/episodes destination couples transport
permissions, cleanup and production lifetime. Keep inbox, processing,
processed, failed and archive under transport ownership. The importer never
creates or changes them. Reject roots overlapping transport or the input
files' protected areas. Keep workspace IDs unique within one managed root.

Illustrative committed tree for a policy-based import, following
[workspace initialization](../../src/content_engine/storage/workspace.py),
[source mappings](../../src/content_engine/creative_packages/mapping.py)
and [script storage](../../src/content_engine/script_generation/service.py).

```text
content-engine-workspaces/
  .locks/icarus.lock
  .locks/icarus.pending                (only while commit needs resolution)
  .transactions/<private-operation>/    (transient, outside final tree)
    owner.json
    source.zip
    icarus/                            (moves as a unit)
  icarus/
    workspace.json
    brief.json
    profile.json
    manifest.json
    reports/
    artifacts/
      source/
        manifest.json
        research.json
        script.json
        character-bible.json
        storyboard.json
        metadata.json
        quality-report.json
        images/scene-01.png
        ...                            (all remaining planned PNGs)
      scripts/import-script.json
      import/editorial-policy.json     (only with a selected policy)
      import/receipt.json
```

Provision private control parents on first authorized use. Never enumerate
them as workspaces. At commit require all four root files, reports and
artifacts, all planned source files, the normalized script and receipt.
Create future narration, transcription, subtitles, timeline and export
paths lazily through later storage registrations. Keep reports outside
the artifact namespace. No parallel content/ or assets/ index.

Strip only the validated single ZIP root. For each planned member store
its exact bytes under artifacts/source/ plus memberPath, preserving JSON
encoding and PNG bytes. Retain the external episode ID and relative paths
to resolve storyboard, catalog and character links. The source manifest
gets its measured hash. The root manifest remains the workspace history.
Source script and normalized script have independent IDs and paths.
Preserve original narration in the former. Rebuild scene and character
projections from retained documents with the recorded mapping version.
Defer any new persisted timeline or scene schema.

One copy per original member keeps the episode usable if inbox moves.
Referencing inbox, symlinking or hard-linking external assets makes future
reads depend on external lifetime or mutation. Keeping another ZIP in every
workspace adds approximately 433 MiB for the [sample](transactional-import-storage-audit.md#resource-evidence).
Retain ZIP hash and size only. Exact container reproduction and independent
archive verification require a separately retained original. Content-addressed
storage could share identical images but introduces reference ownership,
garbage collection and cross-episode recovery. Defer it.

## Contracts for transactional import

Use the [common domain conventions](../../src/content_engine/domain/common.py)
and [canonical storage serialization](../../src/content_engine/storage/paths.py).
Persistent and result roots require schemaVersion string 1.0. Use strict
types, camelCase aliases, UTF-8, sorted keys, two-space indentation, explicit
nulls and a final LF for persisted bytes. IDs use Identifier, hashes use
64 lowercase hex characters, sizes are nonnegative integers. Reject extra
keys and unsupported versions. Required nullable values are always serialized.
The examples are synthetic design illustrations, with dummy digests.

| Type | Fields and constraints |
| --- | --- |
| ImportRequest | Internal typed call only. Required archive, profile, workspaceRoot as explicit local Paths. Optional transportRoot Path protecting an existing ancestor of the ZIP directory (default that directory itself), policy Path and audience, objective, format as nonblank text, default absent. Reuse plan_package keyword format_name. No wire version, implicit discovery, persistence, episode override or prior report argument. Paths never identify content. |
| ImportStatus | Literal result.status, six values in the decision table. No extra document. |
| ImportFinding | Reuse [Finding](../../src/content_engine/creative_packages/report.py) with code, severity, sanitized message and nullable document, field and identifier. Add stable operational codes within its existing vocabulary. Preserve plan warnings and review evidence. |
| ImportResult | Public versioned outcome for one responding invocation. Required fields and invariants below. No absolute paths or raw inputs. |
| ImportedArtifact | Reuse [ArtifactReference](../../src/content_engine/domain/artifacts.py) and [Registration](../../src/content_engine/storage/manifest.py) directly. One authoritative ID, path, kind, MIME, SHA-256, size, UTC registration time and earlier dependencies per registered file. |
| ImportManifest | New immutable versioned receipt, registered last as import-receipt, kind import-receipt, application/json. Store at artifacts/import/receipt.json. Rules below. No additional root manifest or mutable import status file. |

### ImportManifest 1.0

All listed keys are required. An array can vary in length with the package.

| Fields | Type and invariant |
| --- | --- |
| episodeId, externalEpisodeId | Identifier and external wire ID. Reapply the recorded mapping. Internal ID must equal folder name, workspaceId and brief/script episodeId. |
| packageType, archiveSha256, archiveBytes, contentFingerprint | Supported wire type string, hash, positive integer and hash from this full validation. Follow [member identity](../adr/0004-creative-package-validation.md). |
| profileFingerprint, normalizedFingerprint | Non-null hashes from the READY plan. Verify profile ID via workspace metadata. |
| editorial | Required [EditorialProvenance](../../src/content_engine/creative_packages/plan_models.py). policyId and policyFingerprint both null for manual, both populated with a policy. Origins explicit for manual, policy or both with policy. Empty conflicts. Effective values reside in brief.json. |
| normalizationVersion, mappingPolicyVersion | Supported version strings from the plan. Select the exact semantic algorithm before verification. |
| sourceIds | Distinct earlier artifact IDs ordered by original member path, covering exactly seven documents and every verified approved image. Recover member names by removing the fixed source prefix. |
| scriptId, policyArtifactId | Earlier artifact IDs for the canonical script and optional canonical policy. policyArtifactId null iff policy absent. scriptId denotes a registration, distinct from the script document's internal scriptId. |
| registrationPrefixSha256 | Hash canonical ArtifactManifest containing exactly the registrations preceding the receipt with original order and times. Bind the complete original and derived reference set without self-reference. |
| workspaceMetadataSha256 | Hash exact workspace.json bytes. Its verified hashes bind canonical brief and profile. |
| importerVersion | Nonblank installed application version string captured at creation. Operational only. Reuse receipt registeredAt in UTC as recording time, never assert an exact commit or generation time. |

Reserve import-script, import-policy when used and import-receipt. Reject
collisions with planned IDs before writing. Register sources in path order,
then policy if present, then script with source script ID as input, then
receipt with all previous IDs as inputs. Use null generation provenance
unless separately evidenced. Record the receipt's own size and hash only
in the enclosing registration. For Icarus expect 19 originals plus three
registrations with policy. A growing downstream suffix cannot invalidate
the fixed prefix. Never hash the entire mutable current manifest into
its own receipt.

Illustrative receipt with one image, manual input and eight source IDs.

```json
{
  "archiveBytes": 8192,
  "archiveSha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "contentFingerprint": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "editorial": {
    "audience": "explicit",
    "conflicts": [],
    "format": "explicit",
    "objective": "explicit",
    "policyFingerprint": null,
    "policyId": null
  },
  "episodeId": "sample",
  "externalEpisodeId": "sample",
  "importerVersion": "0.1.0",
  "mappingPolicyVersion": "1.0",
  "normalizationVersion": "1.0",
  "normalizedFingerprint": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
  "packageType": "creative-package-v1",
  "policyArtifactId": null,
  "profileFingerprint": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
  "registrationPrefixSha256": "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
  "schemaVersion": "1.0",
  "scriptId": "import-script",
  "sourceIds": [
    "character-bible",
    "scene-01",
    "source-manifest",
    "metadata",
    "quality-report",
    "research",
    "script",
    "storyboard"
  ],
  "workspaceMetadataSha256": "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
}
```

### ImportResult 1.0

All keys are required. Use schemaVersion, status and findings as defined
above. episodeId (Identifier) and normalizedFingerprint (SHA-256) describe
the incoming plan and are null individually when unavailable. A complete
incoming identity alone cannot prove existing integrity.

* publicationState records this attempt only. NOT_PUBLISHED means no rename
  succeeded in this call, including reuse. PUBLISHED means rename succeeded
  even if later work failed. UNKNOWN means the call cannot establish its
  rename outcome. Never infer publication from the destination name.
* destinationState is the last reliable observation under coordination.
  UNCHECKED means no reliable observation, ABSENT a confirmed free name,
  PRESENT an occupied name without completed checks, VERIFIED a workspace
  that passed its own integrity checks, INVALID a confirmed integrity or
  structure failure. VERIFIED does not imply compatibility with the request.
  This field also encodes observed existence, so omit a second boolean.
* recoveryAction is NONE, RETRY, RECONCILE or HUMAN_REVIEW. Derive the
  required boolean retryable as true exactly for RETRY, meaning a bounded
  fresh retry without prior corrective action. Validate the serialized
  value against the action. See the [allowed combinations](transactional-import-failure-matrix.md#result-invariants).
* storedProvenance and incomingProvenance are nullable projections with
  archiveSha256, archiveBytes and editorial in the receipt format above.
  The former is from a verified pre-existing receipt only, the latter from
  this invocation's complete plan. Null means evidence unavailable or
  inapplicable. Both must be present for reuse. Preserve all three origins
  and policy ID and digest, including manual nulls. Findings carry stable
  difference codes. Return this comparison only to the caller.

Illustrative first publication corresponding to the manual receipt above.

```json
{
  "destinationState": "VERIFIED",
  "episodeId": "sample",
  "findings": [],
  "incomingProvenance": {
    "archiveBytes": 8192,
    "archiveSha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "editorial": {
      "audience": "explicit",
      "conflicts": [],
      "format": "explicit",
      "objective": "explicit",
      "policyFingerprint": null,
      "policyId": null
    }
  },
  "normalizedFingerprint": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
  "publicationState": "PUBLISHED",
  "recoveryAction": "NONE",
  "retryable": false,
  "schemaVersion": "1.0",
  "status": "IMPORTED",
  "storedProvenance": null
}
```

Illustrative subsequent reuse after changing only ZIP packaging.

```json
{
  "destinationState": "VERIFIED",
  "episodeId": "sample",
  "findings": [
    {
      "code": "ARCHIVE_REPACKAGED",
      "document": null,
      "field": null,
      "identifier": null,
      "message": "Verified member inventory matches a different ZIP.",
      "severity": "WARNING"
    }
  ],
  "incomingProvenance": {
    "archiveBytes": 8000,
    "archiveSha256": "1111111111111111111111111111111111111111111111111111111111111111",
    "editorial": {
      "audience": "explicit",
      "conflicts": [],
      "format": "explicit",
      "objective": "explicit",
      "policyFingerprint": null,
      "policyId": null
    }
  },
  "normalizedFingerprint": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
  "publicationState": "NOT_PUBLISHED",
  "recoveryAction": "NONE",
  "retryable": false,
  "schemaVersion": "1.0",
  "status": "ALREADY_IMPORTED",
  "storedProvenance": {
    "archiveBytes": 8192,
    "archiveSha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "editorial": {
      "audience": "explicit",
      "conflicts": [],
      "format": "explicit",
      "objective": "explicit",
      "policyFingerprint": null,
      "policyId": null
    }
  }
}
```

Keep all existing schemas unchanged. A registered receipt remains an ordinary
artifact to existing verification. Older tools cannot validate its import
semantics. Strict readers can reject even an extra optional field. Version
any key or meaning change on the wire, dispatch by explicit supported
versions, preserve older readers for verification and require a separately
approved migration. Unknown versions prevent reuse. Operational times,
prefix and metadata digests, paths and importer version never enter
normalizedFingerprint or comparisons of independent transactions.

## Lifecycle and byte binding

```mermaid
flowchart TD
  A[Check inputs and privately capture ZIP] --> B[Validate once and plan]
  B --> C{READY?}
  C -->|No| D[Return findings and clean owned scratch]
  C -->|Yes| E{Destination observed?}
  E -->|Absent| F[Stage child and verify]
  E -->|Present| G[Acquire episode lock and recheck]
  F --> G
  G --> N{Pending operation?}
  N -->|Yes| O[Reconcile under lock without publishing]
  N -->|No| H{Occupied?}
  H -->|Yes| I[Verify existing and classify]
  H -->|No and staged| Q[Persist pending marker]
  Q -->|Failure| V
  Q -->|Synced| J{No-replace rename}
  J -->|Uncertain| R[UNKNOWN preserve and reconcile]
  J -->|Definite rejection| T[No publication and recheck occupant]
  H -->|Disappeared without stage| K[Fail and retry]
  J -->|Success| L{Sync and verify final}
  L -->|Failure| S[PUBLISHED preserve and reconcile]
  I --> M[Release and clean private leftovers]
  L -->|Success| U[Clear pending marker and sync]
  U -->|Success| M
  U -->|Failure| S
  O -->|Resolved| M
  O -->|Unresolved| V[Release lock and retain evidence]
  R --> V
  S --> V
```

1. Parse explicit inputs. Check the managed root and control directories,
   permissions, filesystem capability and disjoint input locations. Read
   profile and optional policy once with the [planner guards](../../src/content_engine/creative_packages/planning.py).
   Keep those typed values for planning and canonical persistence. Reject
   invalid inputs before workspace creation.
2. Create an exclusive private 0700 transaction parent on that mount. Hold
   an operation-specific ownership lease throughout, independent of the
   later episode lock. Record an exclusive owner marker outside the child
   with operation token, UID and directory identity. Open regular ZIP input
   through trusted ancestors without following links. Compare opened file
   identity, size, mtime and ctime against initial and final descriptor and
   pathname observations. Copy with a hard byte limit, short-write checks
   and streaming SHA-256 into a fresh 0600 private file. Close its writer.
   Reject observed replacement, truncation or mutation during capture.
3. Use the private snapshot as the authoritative input from capture onward.
   Run the [full validator](../../src/content_engine/creative_packages/service.py),
   editorial resolution and planning once in process. Refactor the internal
   entry point to accept the already validated profile and policy. Compare
   archive digest and size with capture. Require complete READY evidence,
   typed brief, script, normalized identity and source plan. Never authorize
   writes from serialized JSON. Changes to the inbox after capture cannot
   redirect extraction. A new invocation captures the new file.
4. Preflight all IDs, portable destinations, storage dependencies, capacity
   and source inventory. After fresh validation take the episode lock,
   reconcile a pending marker first and verify an occupied destination.
   If absent release the lock before checking staging capacity and writing
   the workspace. Repeat the authoritative checks in step 8.
5. Call existing initialize with the private parent as root and the exact
   episode ID. Moving this child later preserves the folder-name bindings.
   Replay [members](../../src/content_engine/creative_packages/archive.py)
   over the protected ZIP through EOF, including its final stat checks.
   Match every member path, size and digest one-to-one against the plan
   before registration. Reject missing, repeated or additional members,
   root changes and final archive digest drift. No second decode or weaker
   ZIP parser. Extend register internally to accept the current bounded
   member stream while keeping its temporary-file and manifest checks.
6. Register the normalized inputs and receipt in the specified order.
   Serialize canonical documents from validated models. Measure actual
   written bytes. Any orphan inside a failed stage invalidates that stage.
7. Run the verification procedure below on the child. Sync completed files
   and directories bottom-up, including the private parent. Stop before
   commit on failure. Exclude control data and the transient ZIP from the
   child. Keep validation, FFmpeg and stage writes outside the episode lock.
8. Acquire a bounded exclusive advisory lock on a stable per-episode file
   outside the child. Recheck root, ownership, mount, stage identity and
   destination using pinned directories. First check for unresolved markers
   and follow the [reconciliation protocol](transactional-import-failure-matrix.md#reconciliation)
   if one exists. Otherwise verify an occupied destination
   under lock before classifying. This may cost a full scan but prevents
   cooperative downstream edits during replay. If a previously occupied
   destination vanished without a staged child, fail and retry.
9. For a fresh target persist the pending marker described below, then
   publish the verified child once with no replacement. A definite refusal
   permits marker resolution under lock. An uncertain outcome preserves
   the marker and forbids a second rename. On confirmed success proceed.
   Immediately record PUBLISHED in memory. Sync both affected parent
   directories. Reopen via the final root, check the published inode and
   repeat verification under lock. Resolve the marker only after success.
   A post-commit failure preserves the tree and recovery evidence.
10. Release the episode lock, retain unresolved evidence, clean only safe owned scratch and
    report the terminal result. A scratch cleanup problem after marker resolution
    adds a warning. Never roll back a visible episode by deleting it.

### Verification procedure

Require [verify](../../src/content_engine/storage/verify.py) success and
[read_editorial and read_manifest](../../src/content_engine/storage/workspace.py).
Reject links, unexpected types, unsafe names, untracked artifacts, invalid
registrations or receipt ambiguity. Check exact initial root layout and
closed artifact set at staging. At replay allow valid later registrations
and regular reports. Flag unexpected root entries for manual review as
CONFLICT. Never follow or remove them.

Locate exactly one receipt by reserved ID, path, kind and MIME. Verify its
own checksum, strict version and fields, metadata hash, registration prefix,
earlier dependency lists, complete inventory and absence of later entries
in reserved import/source paths. Compare actual original bytes to recorded
references and recompute contentFingerprint including manifest.json. Parse
retained originals with the same typed document and relationship checks.
Verify source manifest coverage and the preserved narrative. Rebuild the
versioned projection with stored profile, policy if any and effective brief
values according to origins. Recompute semantic and profile/policy hashes,
compare canonical script, brief and profile, and compare with the fresh
plan on replay. Reuse validated PNG evidence only for matching hashes from
this invocation. A future offline deep check would need its own decoding.
At initial publication bind the exact captured archive digest and size.
On replay verify each side against its own evidence. Recompute the stored
policy hash from its own snapshot and require values consistent with the
stored brief. Manual imports must have no policy registration. Never require
the incoming policy file to exist in the stored workspace or substitute it
for the original. A repackaged input cannot independently recheck historical
container bytes. No local receipt authenticates coordinated edits.

## Identity and decision order

Use the [fingerprint coverage audit](transactional-import-storage-audit.md#fingerprint-coverage).
Require a fresh full READY plan even for reuse. Under the episode lock,
reconcile any previous unresolved publication first. For an existing
destination verify the entire stored workspace independently, then compare
the external and internal episode IDs, package type, supported contracts,
normalizationVersion and mappingPolicyVersion, contentFingerprint,
profileFingerprint and normalizedFingerprint. Require exact supported
algorithm versions until an explicit compatibility rule can validate both
projections. Compare the actual complete set of root-relative original
paths, byte sizes and SHA-256 values against the incoming verified inventory
and stored registrations. Recompute the member digest using creative-members-v1.
Require identical effective brief fields and canonical normalized script.
Never compare receipt prefix hashes across attempts. Each binds its own
registrations including operational times.

| Condition in decision order | Result |
| --- | --- |
| Invalid input or hard planning error | BLOCKED |
| Unresolved plan review including missing decoding | REVIEW |
| I/O or verification cannot finish | FAILED, never presume equivalence |
| Confirmed absent after coordination and no unresolved operation | Only successful commit, sync and verification yield IMPORTED |
| Missing, malformed or unsupported receipt, invalid workspace, missing, modified or extra source artifacts, damaged derived or downstream registrations | CONFLICT |
| Changed episode binding, source bytes, logical path or inventory, effective profile, editorial values, normalized identity, unsupported or incompatible versions | CONFLICT, even if another hash matches |
| All checks pass and evidence matches, including an identical policy moved elsewhere | ALREADY_IMPORTED without a difference warning |
| Same verified members and all checks pass but ZIP hash differs | ALREADY_IMPORTED with ARCHIVE_REPACKAGED |
| Same effective values and all checks pass but policy ID, display name, digest, presence or field origins differ, including manual versus policy in either direction | ALREADY_IMPORTED with EDITORIAL_PROVENANCE_CHANGED |
| Both permitted differences | ALREADY_IMPORTED with both warnings in the order above |

Apply the same rules to concurrent losers and valid registered narration
or render suffixes. Preserve all downstream files, reports, receipt, policy,
metadata and registrations without workspace writes. Return differences
only in ImportResult. A size discrepancy with an identical archive digest
is inconsistent evidence and conflicts. Missing stored coverage conflicts.
Inconsistent fresh validation evidence blocks the request. A rejected ZIP
never becomes eligible through these rules. Changed metadata or quality
report bytes count as changed originals even if normalization ignores them.
The first two rejection rules apply before storage comparison.

## Filesystem guarantees and trust

Target a tested case-sensitive Linux filesystem inside WSL. Require hard
links, directory sync, stable advisory locks and same-mount
[renameat2 with RENAME_NOREPLACE](https://man7.org/linux/man-pages/man2/rename.2.html).
Use a narrow storage adapter with directory descriptors. An occupied name
including an empty directory or link must never be replaced. Recheck on
EEXIST. Reject EXDEV or missing support. No copy fallback or check followed
by ordinary rename. Do not assume equivalent behavior on /mnt/c or network
shares. Atomic visibility concerns lookup of the final name only.

Use [flock](https://man7.org/linux/man-pages/man2/flock.2.html) with bounded
waiting, non-inherited descriptors and stable files that are never unlinked
to break a lock. Make initialize, register, manual script ingestion and
future writers participate for managed roots through a shared storage
boundary. Avoid recursive acquisition. Private staging has one owner.
Older uncoordinated writers must be excluded operationally. Create or
open the stable owner-only regular lock file safely, check its inode,
release on completion and close descriptors on every exit. Retain the
unlocked file across invocations. A stale filename proves no active lock.
All managed writers check the separate pending marker under this lock.

Qualify case sensitivity, hard links, independent-process lock exclusion,
same-mount no-replace success and refusal against an occupied empty directory,
and file and directory fsync in a disposable area on the target mount.
Recheck device and mount identity at commit. Unsupported guarantees block
admission. Unexpected runtime failures follow the outcome matrix.
Sync new control directories and their parents, operation marker, private
ZIP, final staged files, then nested directories bottom-up through the
staging parent and its parent. Under lock create an exclusive per-episode
pending marker with operation token, expected receipt digest, stage identity
and episode ID. Sync it and its parent before rename. This minimal
control record survives process exit independently of the lock. After rename
sync both the old private parent and destination root, verify, then remove
only the matching resolved marker and sync its parent. Marker maintenance
errors require reconciliation. If unlink succeeded but directory sync failed,
the previously verified commit remains PUBLISHED. Treat a reappearing
marker as pending. If absent, recheck the existing destination under lock
and sync the control parent before completing reconciliation. An unknown
rename never initiates marker removal. Never remove a marker to bypass uncertainty.

Require trusted user-controlled ancestors and stable mounts. Pin directory
descriptors, check UID, permissions and device/inode, reject symlink and
special-file substitution at every component, reject unexpected hard-linked
files, and use exclusive creation. Check regular type before blocking reads.
Preflight case-folded NFC and file-versus-directory collisions across all
paths, including control names. Retain the ASCII allowlist, device-name,
drive, absolute and traversal rejection, ZIP budgets, CRC and bounded
inflation from the [audited primitives](transactional-import-storage-audit.md#compatibility-matrix).
No generic extraction. Bound derived JSON and receipt reads too. Avoid raw
paths, prompts, tracebacks and decoder output in expected diagnostics.
This MVP excludes malicious same-UID writers, compromised ancestors and
mount changes outside the trust model.

Process death before rename leaves private scratch. Death after rename
requires verification on retry even when the caller received no result.
[File and directory sync](https://man7.org/linux/man-pages/man2/fsync.2.html)
requests persistence separately from namespace visibility. A host crash,
storage fault or power loss during the rename/sync interval can leave
uncertain state. No absolute durability claim across WSL, host and hardware.
See the [recovery matrix](transactional-import-failure-matrix.md).

## Single-package CLI

```bash
content-engine package import \
  ~/workspace/creative-studio/inbox/icarus-creative-package-v1.zip \
  --profile examples/profiles/mythology-cinematic-v1.json \
  --policy examples/policies/mythology-shorts-v1.json \
  --root ~/workspace/content-engine-workspaces \
  --json
```

Prefer the existing [--root option](../../src/content_engine/cli_common.py)
over a second --workspace-root spelling. Require ZIP, profile and root.
Allow policy and the existing --audience, --objective and --format rules.
The existing [package plan](../../src/content_engine/package_cli.py) suffices
for semantic preview. It does not reserve names or establish destination
safety. No force, override, replacement, inbox movement or batch mode.

Return 0 for IMPORTED and ALREADY_IMPORTED, 1 for BLOCKED or FAILED, 2 for
usage, 3 for REVIEW and 4 for CONFLICT. One JSON object for parsed calls.
Human output should show episode, status, publication state, verified counts,
identity and actionable codes. Show destinationState and recoveryAction.
A known rename followed by failure
must report PUBLISHED. An uncertain rename reports UNKNOWN. Both require
reconciliation.
