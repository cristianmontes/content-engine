# External narration readiness — accepted design

Accepted in Phase 5.1.F.1.A under [ADR 0008](../adr/0008-batch-preparation-and-external-narration.md).
Only the existing individual services described in the [audit](production-readiness-audit.md)
are available today. The paths, commands and records below describe future work.

## Ownership and identities

Use independent sibling roots under the workspace parent.

```text
creative-studio/
  inbox/                   original ZIPs, read only
  narration-scripts/       published external copies, planned
    <episodeId>/<exportSha256>.txt
  narrations/              operator-supplied files, read only
  processing/              reserved to transport
  processed/
  failed/
  archive/
  diagnostics/             optional operator-saved reports
content-engine-workspaces/
  .locks/
  .transactions/
  <episodeId>/
    workspace.json  brief.json  profile.json  manifest.json
    artifacts/
      source/  scripts/  import/
      narration/           future versioned evidence and audio
    reports/
```

Always protect the complete studio tree with the importer's transport root.
Pre-provision and qualify each writable root separately. A dedicated exporter
alone writes to narration-scripts. Keep its private staging on that mount.
Reject overlap, links, traversal, untrusted components, devices, unexpected
mounts and collisions before writing. Never infer managed destinations from
ZIP filenames. Keep integration runs and production separate.

Retain existing archive SHA-256 and size, package type, document version,
external ID, mapped episode ID, content/profile/normalized fingerprints,
mapping versions and receipt checksum. Record a distinct producer revision
only if supplied. A schema version cannot identify a revision. Reuse
[ADR 0007](../adr/0007-transactional-creative-package-import.md) comparison
and provenance warnings. Quarantine incompatible requests logically for human
review. Preserve the workspace and ZIP. A new approved package revision needs
a separately designed destination or migration before import.

## Text export and repeatability

1. Require a successful import or verified reuse. Acquire the stable episode
   writer lock again for export, reject pending markers and reverify the receipt,
   manifest and selected script bytes. The receipt's `scriptId` names the
   registration `import-script`. Resolve its path and checksum from the manifest.
   Require explicit validated selection for any later script, never the newest mtime.
2. Parse the registered ScriptDocument. Canonical content is exactly
   `narrative_text()` in array order. Accepted neutral format v1 is those
   Unicode code points encoded in UTF-8, no BOM, two LF characters between
   segments, no appended newline, labels, title, stage directions or markup.
   Preserve internal punctuation, spaces and newlines. Do not trim or normalize.
   Reject incompatible text for review rather than silently changing it.
   Count and hash actual bytes separately from the script JSON. Provider-specific
   markup, if ever needed, belongs in a new derivative with its own digest.
   Exclude editorial annotations and provider instructions. Count words with
   [count_words](../../src/content_engine/script_generation/budget.py) using
   NFC only for counting and Python Unicode matches of
   `[^\W_]+(?:[-'’][^\W_]+)*`. Internal hyphens and straight or curly
   apostrophes join alphanumeric runs. Underscores separate them.
   Count characters as code points in the unmodified string including
   whitespace, punctuation, combining marks and both LFs per boundary.
   Count bytes as the length of that exact UTF-8 encoding. Compute SHA-256
   over those bytes without platform newline conversion.
3. Bind the selected artifact ID, JSON SHA-256, script ID, language, receipt,
   canonical text SHA-256, format version, exported SHA-256 and size in immutable
   workspace evidence. For v1 both text hashes must agree. Use distinct versioned
   artifact IDs with earlier input IDs, keeping the import prefix intact.
4. Write a private exclusive temporary file, verify its bytes, sync it, publish
   by same-directory no-replace rename and sync the directory. Under contention
   re-open the winner safely. Reuse identical regular files only after complete
   comparison. Reject changed content, case/NFC aliases and file/directory
   collisions. Preserve manual edits and require operator resolution.
5. Verify publication before recording export evidence. The two roots do not
   share a transaction. After interruption re-derive the expected bytes under
   lock, recheck and sync the destination, then complete missing evidence only
   on exact agreement. Never adopt temporary files. Preserve ambiguous residue.
   An orphan from artifact registration requires inspection under
   [storage recovery](../adr/0003-workspace-storage.md). Repeated runs reuse
   matching evidence without new registrations. A changed text produces a new
   hash path. A different script with identical text may share bytes but needs
   a separate binding. Never overwrite the previous revision.

## Manual audio discovery and provenance

Scan immediate entries only. Require an exact canonical episode stem and
ASCII extension matched case-insensitively among `.wav`, `.mp3`, `.m4a`
and `.flac`. Thus `icarus.MP3` can match. A differently cased stem needs
review. Group normalized NFC/case-folded names before choosing. Multiple
formats, aliases or duplicate inventory entries conflict even with equal
hashes. Never choose by freshness, size or extension. List unknown stems
as unmatched, unsupported types separately. Never use a supplied path
component to locate a workspace.

Operators copy to a temporary suffix outside the candidate set, close and
atomically rename within the drop directory. Ignore and report hidden files,
partial suffixes and temporary names. For direct copies require explicit
completion or matching stable observations across separate invocations.
Check regular single-link files through pinned descriptors, type and size
before reading, then compare path, device, inode, size, mtime and ctime
before and after bounded hashing. Reject symlinks, empty, unreadable or
changing files and recheck immediately before use. Stability cannot establish
that a truncated file is playable. A missing directory is a configuration
issue. An existing empty directory is an ordinary wait.

Use separate immutable records for export, candidate binding, validation
and approval. Bind external audio SHA-256 and size to the exact export evidence,
script and episode. Require operator confirmation of the intended export or
a trusted handoff record. Record source category (human, processed recording,
external provider or other), optional provider/model/job reference, source
recording hash and processing details if known, optional rights evidence
reference, reviewer, decision scope and timestamp. Keep secrets and sensitive
documents outside reports. Unknown rights remain unknown.

Identical audio for the same binding reuses prior verified evidence. Changed
bytes create a new candidate revision and invalidate prior checks for that
selection. Preserve earlier evidence. A different script selection, text,
format or receipt makes an old binding stale until explicitly reconciled.
An unbound file has unknown correspondence even if named correctly. Recheck
hashes before validating, copying or approving. Later ingestion must preserve
external bytes independently and register immutable dependencies. Future
multiple languages, narrators or takes can add explicit selection keys
(language, narrator ID, revision) to the binding. Keep one active selection
per episode for the MVP.

## Association and revision rules

Show operators the episode name, script selection, text preview and friendly
audio filename. Compute and verify all digests automatically. Confirmation
records which recording the operator intended to pair with which export.
Listening against that text requires a separate recorded decision. A name,
association or successful decode proves neither speech accuracy nor commercial rights.

| Identity | Immutable reference |
| --- | --- |
| Episode | Validated mapped ID within its workspace root, with receipt digest for the imported revision |
| Selected script | Episode revision, registration ID, script ID, language and artifact SHA-256 |
| Canonical narration | SHA-256 of exact narrative UTF-8, independent of script metadata |
| Export | Format version, output SHA-256 and byte length, linked to selection |
| Recording | SHA-256 and length of the external bytes, independent of filename |
| Association | Immutable record ID and digest binding selection, export and recording with actor or handoff evidence and time |
| Optional license | Separate evidence reference and digest when available, applicable recording, usage scope and validity period |
| Human approval | Decision ID, reviewer, time, scope, verdict and exact evidence references, including applicable rights for release |

Before export, report any audio as unbound. After export require explicit
association even if the file predates the script. A manual export edit blocks
use until resolved, without changing the canonical text. A competing package
revision with equal narration still passes through ADR 0007 conflict checks.
Equivalent reuse retains the stored receipt and current binding if all inputs
still verify. A newly authorized receipt or changed script requires fresh
association and dependent decisions even when the text bytes are reusable.
Supersede decisions with new records. Expired or revoked rights block release
without invalidating audio measurements.

## Derived readiness

Evaluate each row independently. MVP preparation requires the first three
gates. MVP handoff also requires discovery and explicit association to reach
READY_FOR_AUDIO_VALIDATION. Report deferred gates as unknown until evidenced.
These labels summarize observations without enumerating combinations.

| Dimension | Scope | Evidence and gate |
| --- | --- | --- |
| Package eligibility | MVP | Preserve validation, editorial intent and plan separately. READY permits an attempt. REVIEW, INVALID or conflict blocks it. |
| Workspace integrity | MVP | Verify destination and receipt after IMPORTED or ALREADY_IMPORTED. Pending or inconclusive recovery blocks export. |
| Narration script availability | MVP | SCRIPT_READY needs verified selection. Handoff also needs matching published export and evidence. |
| Audio discovery | MVP | WAITING_FOR_AUDIO is normal. Report AUDIO_CONFLICT for multiple candidates, AUDIO_CANDIDATE_FOUND for one and AUDIO_STALE for outdated binding. Require stable bytes and current association for validation. |
| Audio technical validation | Deferred | Record probe and decode results against recording digest and validation rules. AUDIO_INVALID blocks use. |
| Semantic correspondence | Deferred | Require independent listening review against the exact associated text. Future alignment can support review. |
| Editorial approval | Deferred | Require explicit human decision on the selected content. Policy resolution and technical success grant no approval. |
| Publication authorization | Deferred | Require scoped release decision, current rights clearance and all required prior checks. Missing evidence blocks publication. |

Persist immutable artifacts, receipts, selections, export and association
records, measurements and scoped decisions as their stages become available.
Derive current availability, conflicts, staleness and permissions at runtime.
Recheck dependencies after recovery. Missing or unreadable evidence grants
no permission. Transcription needs a verified immutable recording and its
own authorization. Missing audio never implies a failed import.

## Validation within one execution

The [audit measurements](creative-package-batch-compatibility.md) include
two full passes over 168 PNGs. In preflight use one full plan per distinct
input and project its validation findings where equivalent. Retain separate
checks for any missing coverage. Release decoded data per episode.
Reuse only immutable results in memory for the same verified archive digest,
mapped ID, profile, policy, explicit intent, mapping and validator versions,
decoder configuration and check depth. Discard on change, unstable input,
uncertainty or run end. Never promote header checks to full validation.
No persistent cache is justified. Even a match requires fresh transactional
capture, validation, planning and locked destination checks.

## Batch CLI and service boundary

Illustrative syntax only. Paths are relative to a common workspace parent.

```text
content-engine batch inspect --transport-root creative-studio --json
content-engine batch prepare --transport-root creative-studio --root content-engine-workspaces --profile content-engine/examples/profiles/mythology-cinematic-v1.json --policy content-engine/examples/policies/mythology-shorts-v1.json --dry-run --json
content-engine batch status --transport-root creative-studio --root content-engine-workspaces --episode icarus --json
```

Inspect inventories and runs header checks. Prepare validates and plans with
the existing profile and policy rules, with explicit field options as in
`package plan`. Require a profile and complete intent for eligibility.
Dry-run writes nothing, including scratch files, directories, locks, caches
or saved reports. Emit projections to stdout only. Exclude imports, marker
resolution, exports or evidence writes. Omit dry-run only for explicit writes.
Status recomputes verified workspace, export and drop observations read-only.
Report pending or unstable snapshots as inconclusive. Support repeated
`--episode` selectors on all commands, reporting missing IDs. Scan the whole
inventory for collisions before restricting execution.

Use a thin Typer adapter over typed application services for inventory,
preflight, per-episode preparation, export and status. Sort paths deterministically
by normalized name then original UTF-8 bytes. Group all verified identities
by mapped ID including external spelling collisions. Process groups sequentially
by ID, report unidentifiable paths separately. Keep per-episode exceptions
isolated for expected failures. Abort on unsafe global roots or programming defects.

A preview cannot authorize writes. Freeze the selected discovery inventory
for the run. Before mutation require the importer to compare its private
snapshot digest, mapped ID and effective configuration to that selection.
This precondition needs a future extension to ImportRequest. A path-only
recheck can race replacement. Reject drift and rediscover. Use the existing
fresh plan and publication protocol inside import_package. Never nest the
episode lock around that call. Recheck under lock for subsequent writes.
Concurrent runs may duplicate planning but cannot elect a different winner
by overwriting. No cross-episode rollback, polling or daemon.

Emit one versioned JSON report or a human summary. Include run scope and
dry-run flag, ordered input and episode rows, hashes, inspection depth,
validation, plan, original import result with both provenances and recovery,
verification, export, candidate observations, independent readiness dimensions,
sanitized findings, durations and totals by outcome. Distinguish skipped,
unchanged, published and incomplete operations. Include successful rows on
partial failure. Aggregate exit precedence after argument parsing is 1 for
any invalid, blocked or operational failure, 4 for conflicts, 3 for review
and 0 for completed requested checks including ordinary waiting. Usage errors
return 2. An empty unfiltered inventory reports zero work. A missing explicit
selection requires review. See the [failure matrix](production-readiness-failure-matrix.md).
