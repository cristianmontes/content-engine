# ADR-0003 — Local workspace storage

Phase 5.1.C, pending human review.

## Decision

Use one directory per workspace with one trusted writer and ordinary local
filesystem operations. The workspace owns canonical editorial snapshots.
Storage alone updates the manifest. Registration assigns a logical ID to a
copy and measures its SHA-256 and byte count in a streaming pass. Independent
IDs may have identical content. Keeping both copies costs disk space but
preserves separate provenance and avoids global cache invalidation rules.
Defer content-addressable caching until there is a measured need.

Future stages should verify inputs, select approved IDs explicitly and register
fresh results with their dependencies. Regeneration requires a fresh ID and
destination. No replacement, automatic reuse or resumable orchestration exists.

## Publication and recovery

| Boundary | Behavior |
| --- | --- |
| Initialization | Write all documents and directories in a temporary sibling, then rename into a previously absent workspace. Failure before rename leaves the final name unused. |
| Before publishing an artifact | Stream into a temporary file in its destination directory, close it and validate the proposed manifest. A failed copy or link leaves the previous manifest intact. Empty parent directories may remain. |
| Publishing an artifact | Hard-link the completed temporary file to a fresh name, then remove the temporary name. Existing files cannot be replaced by this link. The source is never linked. |
| Publishing the manifest | Close a temporary sibling and atomically replace manifest.json. Failure before replacement preserves the previous manifest and the new unregistered artifact. |

These operations provide individual atomic visibility on supported local
filesystems. There is a window between artifact and manifest publication.
Readers can see a transient unregistered file. Run verification after the
writer stops. There is no multi-file transaction, locking or power-loss
durability guarantee. Normal cleanup targets only temporary names created
by the operation. Abrupt termination can leave staging directories or temporary
files. Inspect those manually. Verification reports extra files under artifacts.
If metadata or manifest validation fails, preserve the workspace and review
trusted backups before further writes. Never infer approval from an orphan.

## Trust boundary

Use a case-sensitive filesystem with hard links and atomic rename within
each destination directory. Validate portable artifact names, reject links
including linked ancestors, resolve containment and require regular files.
Only artifacts/ accepts registrations. Metadata, reports and editorial
snapshots are outside this namespace. External input paths are selected by
the caller. Keep the root and its ancestors stable. Path checks and file
operations are separate and susceptible to concurrent mutation. This design
assumes trusted local paths and stable mount points. It offers no isolation
against malicious writers or coordinated edits to files and checksums.
