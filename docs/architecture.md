# Content Engine architecture

## Implemented capabilities

The current application contains package metadata, Typer CLI commands (`version`
and `doctor`), and Pydantic diagnostic results. Diagnostic logic has no Typer
dependency. It reads the local Python environment and invokes FFmpeg/FFprobe with
bounded timeouts, without network requests or artifact writes. Tests isolate these
external boundaries. Local storage is described below. No production stages or
provider integrations have been implemented.

## Creative Package boundary

Phase 5.1.E.2 implements an anti-corruption layer in
`content_engine.creative_packages`. The external producer is Creative Studio.
The read-only checks also supply the transactional importer. This is distinct from the experimental
renderer handoff. The historical [audit](research/creative-package-contract-audit.md)
describes the sample. The development tool remains independent of the CLI.

```python
from pathlib import Path
from content_engine.creative_packages import (
    Limits,
    PackageReport,
    VisualProfile,
    inspect_package,
    validate_package,
)

source = Path("episode.zip")
preview = inspect_package(source)
report = validate_package(
    source,
    limits=Limits(entries=128, decode_seconds=10.0),
    profile=VisualProfile(target_width=1080, target_height=1920),
)
payload = report.model_dump_json(by_alias=True)
assert PackageReport.model_validate_json(payload) == report
```

Each call reads the supplied file independently. Callers should compare
archive_sha256 when correlating separate calls. The API returns a typed
report without document bodies. The planner uses the private validator result
from its own full read. No package storage API exists here.

1. archive.py checks bounded ZIP metadata and streams verified members.
2. parsing.py dispatches supported wire versions. contracts.py defines seven
   Pydantic roots and their nested types. No internal model accepts new aliases.
3. images.py measures native geometry and optionally checks complete PNGs.
4. integrity.py relates raw member hashes to the manifest and computes identity.
5. semantics.py checks ordered relationships, source catalogs, quality and
   editorial measurements. It reuses only the local approximate word counter.
6. service.py coordinates these operations. report.py defines the versioned
   response. package_cli.py handles terminal presentation and process exits.

The `variants` list reports observed shapes such as structured timing,
framing and attempt metadata. It does not identify a workflow or infer a
producer from filenames. The external wire models and report remain separate
from the registered local contracts and their schema export command.
See [ADR-0004](adr/0004-creative-package-validation.md) for policies.

## Read-only import planning

Phase 5.1.E.3 adds a local consumer of the validation boundary.

```python
from pathlib import Path
from content_engine.creative_packages import plan_package

plan = plan_package(
    Path("episode.zip"),
    profile=Path("examples/profiles/mythology-cinematic-v1.json"),
)
public_json = plan.model_dump_json(by_alias=True)
if plan.normalized is not None:
    script = plan.normalized.script
    original = plan.normalized.original_narrative
    proposed_brief = plan.normalized.brief  # None while incomplete
```

Pass audience, objective and format_name explicitly or supply
`policy=Path("examples/policies/mythology-shorts-v1.json")` to plan_package.
The optional EditorialPolicy supplies the intended audience, communication
objective and narrative format independently of ContentProfile style, tone
and production preferences. The resolver in creative_packages/editorial.py
records the origin of each value. Disagreements require review and leave
the corresponding draft field empty. The effective brief determines episode
identity regardless of input channel. The policy digest belongs to the
separate editorial evidence. See [ADR 0006](adr/0006-editorial-policy.md)
for all combinations and report compatibility.

The application
service in planning.py checks the validation snapshot and profile and computes
eligibility. mapping.py resolves IDs and verified members. normalization.py
constructs proposals and semantic hashes. plan_models.py separates ImportPlan
with its excluded working data from the exportable PlanReport. Treat serialized
plans as diagnostics only. Even a structurally valid report provides no
authority to read or write a workspace.

The [planning ADR](adr/0005-creative-package-planning.md) defines source
retention, role and language compatibility, identity and the transaction
boundary. The [CLI](../README.md#plan-a-creative-package) exposes the same
policy without a bypass. There is no renderer or provider dependency.

## Responsibility boundary

Content Engine will own creative brief interpretation, structured scripts,
editorial and visual profiles, character consistency, storyboards, image and
narration preparation, transcription and word alignment, timeline planning,
semantic subtitles, package validation and incremental content orchestration.

Video Engine owns audiovisual rendering. It remains independent of AI providers
and consumes prepared inputs. Content Engine must not embed its rendering
implementation or require its checkout for bootstrap diagnostics. video-tools is
an experimental sibling, not a bootstrap dependency. Both siblings are read-only.

## Experimental Video Engine handoff

Content Engine emits an isolated episode tree and a versioned provenance file. The producer and consumer
must agree on supported versions and validation responsibilities. Application
release versions and episode contract versions are distinct concerns.
The [adapter](../src/content_engine/audiovisual/adapter.py) targets Video Engine v0.3.0. Its
`src/schemas/episodeConfig.ts` and demo and cronos examples use
`public/episodes/<id>/episode.json`, even video dimensions, fps and ordered
scenes with unique IDs, PNG/JPEG images, positive durationSeconds and camera
motion. Audio paths use WAV or MP3. Media paths stay inside the episode.
The incremental renderer preflights assets and timeline and checks narration
length during mixing. Its subtitle contracts under `scripts/subtitles/contracts`
use numeric version 1. Enabled subtitles require a document with millisecond
cue and word timing and a separate style with font, placement and layout.
Optional layout hints specify preferred or required breaks. Check source
duration and any declared narration hash against the delivered audio.
The [materializer](../README.md#isolated-video-engine-render) requires the
current effective review and registered timeline. It verifies image and WAV
bytes, stores hashes, scene ranges and cue ownership in `provenance.json`,
then publishes the private directory with atomic no-replace. Only equal
snapshots can be reused. Each duration is the exact integer frame count
divided by FPS. Engine planning must reproduce every original boundary.

The video-tools planner groups canonical acoustic units per scene with
episode-specific substitutions disabled. An approved fusion stays one
semantic unit with the original interval. Unsupported tokenizations fail
closed. The adapter writes native v1 cues and required breaks directly.
The existing cinematic profile uppercases display text. Engine preflight
compiles ASS, validates glyphs and maps cues onto the frame grid.
Acercamiento and alejamiento select zoom-in and zoom-out, pan is horizontal,
and fijo selects static. Unsupported descending motion approximates a
centered push-in unless it repeats a push-in. Other unknowns hold still.
Remotion applies cover and motion at display time. Originals stay intact.

The dedicated runtime contains the pinned sources and dependency copy,
including the demo configuration imported by Remotion. The engine owns
cache keys, media, locking and stage reports. Content Engine checks the
planned fingerprint and final MP4 hash. This is an experimental local
handoff for trusted tools, without a cross-version compatibility guarantee.

## Local contracts

Editors supply EpisodeBrief and ContentProfile to script preparation.
The profile selects an external narration profile by ID. Target duration is a
positive whole number of seconds without an MVP ceiling. Target words per
minute are a positive planning estimate. ScriptDocument carries the approved
or draft display text. Array order is authoritative and segment IDs must be
unique. `narrative_text()` joins unchanged text with two LF characters.
Review status and cross-document consistency belong to future workflows.

All registered root documents require string schemaVersion `1.0`. Reject other
versions and unknown fields, including nested segment extras. Changes that
break existing readers require a new version and explicit migration review.
Use `model_validate_json` and `model_dump_json(by_alias=True)`. Python uses
snake_case. Canonical JSON and exported schemas use camelCase. Pydantic
also accepts Python field names as input, rejecting duplicate aliases.
Use canonical names for interchange. Runtime validation adds checks beyond
JSON Schema, including segment identity, UTC offset and reserved filenames.
Validation raises Pydantic ValidationError. The CLI reports the first issue.

Stable IDs match `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`. Language tags use two or
three lowercase ASCII letters with an optional hyphen and two uppercase
region letters or three ASCII digits. This checks syntax only. Required text must contain a
non-whitespace character. SHA-256 uses 64 lowercase hex digits.

ArtifactReference describes existing bytes and their media type. Paths are
relative slash-separated components of ASCII letters, digits, underscores
and hyphens with optional single interior dots. No device names, drive
prefixes or traversal. Workspace verification checks existence, containment, size and digest.

GenerationProvenance records a provider (use `manual` for human work),
prepared input digest, optional dependency hashes, public JSON settings and
an explicit UTC timestamp (Z or +00:00). Model details and seed may be absent.
Null seconds or USD cost mean unknown, while zero records a measurement.
Adapters must allowlist public settings, exclude credentials and headers and
avoid secrets in free text. Recursive key checks catch common sensitive names
but cannot identify arbitrary sensitive values. Treat nested configuration as
read-only and revalidate changes before saving.

## Script preparation and review

The script service asks storage for the same typed brief and profile whose
identities and checksums it verified. The workspace name can differ from
the episode ID. The brief determines language even when the profile default
differs. The service reads snapshots without modifying them.

### Narrative planning

Multiply targetDurationSeconds by targetWordsPerMinute, divide by 60,
round to nearest integer with halves rounded up and use a minimum of one.
Use the ceiling of 90% and the floor of 110% of that rounded target as
inclusive limits. Integer arithmetic avoids floating-point drift. Count only
ordered segment text after Unicode NFC normalization. A word is a run of
Unicode letters or numbers, allowing internal ASCII hyphens and straight or
curly apostrophes. Punctuation alone contributes zero. Numerals count as
written even when spoken as several words. This approximate count neither
measures model tokens nor predicts exact spoken duration.

### Request and identity

ScriptRequest is an in-memory value. The narrative-script template v1.0
embeds both snapshots as sorted, two-space-indented Unicode JSON with
camelCase aliases and explicit defaults. Editorial values are untrusted data.
Prompt instructions cannot guarantee resistance to injected text or ensure
factual accuracy. The template appends the exact script schema export.
The request also exposes the parsed schema and the editorial budget.

promptSha256 hashes the rendered prompt alone, encoded in UTF-8 without
a BOM, using LF line endings including the final LF from the schema. The
template header carries its ID and version. Increment the template version
for instruction or rendering changes and regenerate the illustrative prompt.
Snapshot and schema changes also affect the digest. The JSON wrapper and
workspace timestamps are outside the hash. A matching digest establishes
input identity only. It never triggers caching or automatic reuse.

### Validation and registration

Parse responses with ScriptDocument, then check episode and language
against the request. Malformed JSON, unsupported versions, duplicate IDs,
empty narrative and context mismatches block import. The existing brief
has no hook or closing switches. The default template requests both.
A first role other than hook or a final role other than closing or resolution
causes a warning after trimming and case folding. These checks cannot assess
the quality of the hook. Budget deviation outside the inclusive range also
warns. Historical claims, topic coverage, exclusions and narrative quality
require human review. A valid import has no implied approval.

The service passes the validated document to storage for canonical registration
under artifacts/scripts/&lt;artifact-id&gt;.json. The scriptId identifies editorial
work and the artifact ID identifies one stored version. Select an existing
artifact explicitly for reuse. Regeneration or revision requires a new ID.
The manifest uses manual-import as the producer of the canonical copy.
Its generatedAt is the ingestion time and preparedInputSha256 identifies
the original candidate bytes. The reference digest covers canonical bytes.
No model, usage, cost or generation time is inferred. Embedded provenance is
preserved as an unverified source claim, never promoted to verified provider
attribution. A supplied matching prompt hash records a caller association
with template ID and version. It cannot establish actual model use.

### Provider boundary

ScriptProvider.generate accepts ScriptRequest and returns ProviderResult
or raises a sanitized ProviderFailure. A future adapter must parse the
response as ScriptDocument and supply provenance and token counts only
when known. Apply the same assess function before allowing registration.
Only tests supply a fake. Runtime adapters, retries, automated execution
and approval tracking remain deferred.

## Proposed stage dependency graph

```mermaid
flowchart TD
    B[EpisodeBrief] --> S[ScriptDocument]
    P[ContentProfile] --> S
    S --> C[CharacterBible]
    C --> SB[StoryboardDocument]
    S --> SB
    SB --> I[ImageManifest]
    S --> N[NarrationPlan]
    N --> M[NarrationManifest]
    M --> A[TranscriptionDocument]
    A --> T[TimelineDocument]
    M --> T
    I --> T
    T --> U[SubtitleDocument]
    A --> U
    U --> E[EpisodePackage]
    M --> E
    I --> E
    T --> E
    E --> V[Video Engine]
```

CharacterBible maintains character continuity. StoryboardDocument describes
visual scenes. ImageManifest associates selected images with those scenes.
Image work and narration can proceed independently after script approval.
NarrationPlan prepares spoken text and synthesis units while preserving
display text. NarrationManifest records audio references and measured duration,
the primary synchronization input for TimelineDocument. TranscriptionDocument
aligns recognized words. TimelineDocument schedules rendered scenes and
SubtitleDocument groups words into timed cues. Editorial segments, visual
scenes, synthesis units, words, cues and rendered scenes can each span or
subdivide the others. EpisodePackage adapts validated assets and metadata
for rendering. GenerationReport will summarize stage outcomes, review,
usage, warnings and failures across the graph.

Human review must remain possible at stage boundaries and before package handoff.
Manual mode supplies authored assets; assisted mode combines human decisions and
generation; automatic mode executes approved policies. All modes must share the
same domain contracts and validation rather than separate incompatible pipelines.

## Local storage boundary

Storage owns initialization, registration and read-only checks. The CLI
parses options and handles exit status. Domain models perform no I/O.
WorkspaceMetadata binds an independent workspace ID (defaulting to episode
ID) to one episode and profile. Multiple workspaces can explore the same
episode under distinct names. Metadata records explicit UTC creation time,
fixed snapshot paths and hashes. Inspection checks these bindings and
summarizes the manifest without reading artifact bytes.

ArtifactManifest binds an ordered list of registrations to that workspace.
Each entry has a reference, UTC registration time, optional generation
provenance and distinct input IDs pointing only to earlier registrations.
IDs and case-sensitive relative paths are unique. File paths cannot double
as directories. The Python register function accepts provenance and input_ids.
CLI registration preserves source bytes and uses empty dependency metadata.

For a Pydantic contract, storage.paths.canonical_json uses JSON-mode aliases,
all defaults and explicit nulls, sorted keys recursively, two spaces of
indentation, UTF-8 without a BOM, unescaped Unicode and one trailing LF.
SHA-256 includes that final LF. Serialization revalidates the result and
adds no timestamps. This is a local format for the current serializer.
Registration timestamps and creation times are explicit operation inputs
to serialization. The illustrative workspace and manifest use fixed UTC
timestamps and hashes of canonical snapshots and the raw example script.

Verification checks metadata and manifest before checking individual files.
A malformed manifest, including unsafe lexical references, stops the scan.
Physical link and special-file violations produce invalid_path. Size mismatch
takes precedence over checksum mismatch. Unexpected regular files under
artifacts are unregistered. Reports are outside this scan. Hashes detect
changes against the recorded manifest. They cannot authenticate a rewritten
manifest or establish media semantics.

See [ADR-0003](adr/0003-workspace-storage.md) for failure boundaries and
the [CLI guide](../README.md#workspace-workflow) for operation.

## Transactional import

E.4.B implements [ADR 0007](adr/0007-transactional-creative-package-import.md)
for one episode at a time. The read-only planner and its fingerprint
algorithms remain unchanged in meaning. See the [CLI and recovery guide](../README.md#transactional-package-import).
The Python entry point takes a typed request.

```python
from pathlib import Path
from content_engine.creative_packages import ImportRequest, import_package

request = ImportRequest(
    archive=Path("/path/to/synthetic.zip"),
    workspace_root=Path("/path/to/private-workspaces"),
    profile=Path("examples/profiles/mythology-cinematic-v1.json"),
    policy=Path("examples/policies/mythology-shorts-v1.json"),
)
result = import_package(request)
```

[Importer](../src/content_engine/creative_packages/importer.py) reads validated
inputs once, captures the archive and builds a fresh full plan. Private
[transactions](../src/content_engine/creative_packages/transaction.py) have
0700 directories, an owner record bound to the directory inode and a live
lease. The bounded member reader replays the private ZIP. Each stream must
match its planned reference before registration. Temporary episode storage
uses ordinary initialization and registrations with separate private locks.

[Receipt verification](../src/content_engine/creative_packages/receipt.py)
checks storage integrity, the hash of workspace metadata, canonical snapshots,
earlier dependencies, the receipt registration and a hash of the ordered
initial registration prefix. It reconstructs the original member fingerprint
and normalization from stored bytes. Stored header checks reuse the document
and semantic pipeline without claiming fresh media decoding. Import compares
these original hashes and sizes with freshly decoded and validated input.
Read-only offline verification cannot recheck absent historical ZIP bytes,
recover an erased receipt and history, or authenticate coordinated tampering.

[Linux primitives](../src/content_engine/storage/linux.py) use stable per-ID
flock files across initialization, registration, manual script import and
the transactional commit. A fresh READY plan precedes the first locked
check for pending publication and existing destinations. Only an absent
episode needs private materialization. Release the episode lock during
that work and repeat both checks under the final lock.
All managed writers respect pending markers. Under lock recheck the root,
mount IDs, owner evidence, stage identity and tree observations. Sync files
and directories bottom up and persist .locks/&lt;episode&gt;.pending before
renameat2(RENAME_NOREPLACE). Sync both affected parents after rename and
verify the visible episode before clearing and syncing the marker directory.
The marker carries a safe token, expected identities and inode evidence.
Reconciliation verifies the historical transaction independently and never
promotes an abandoned stage. Retain old private evidence for inspection.
The [result invariants](research/transactional-import-failure-matrix.md#result-invariants)
separate this attempt from an already occupied name.

### Corrective implementation in E.4.B.1

The optional ImportRequest.transport_root (CLI `--transport-root`) extends
protection from the ZIP directory to a specified existing ancestor.
Reject overlap before root creation. Check path components and existing
directory identities. Workspace ancestors must belong to the caller or
root. Reject group/world writable ancestors except sticky directories
such as /tmp. Keep ancestors and mounts stable and exclude bind aliases
into protected subtrees. Inode comparisons cannot discover every alternate
mount of a deeper subtree. Provision a dedicated root for each installation.

New managed directories request 0700 and files 0600, including intermediate
parents. Existing permissions are never repaired automatically. Admission
checks registered prefixes and physical components using the same NFC and
case folding as deep verification. Apply the same depth and import history
size bounds before registering additional artifacts.

Incomplete owner setup leaves private remnants for inspection with
CLEANUP_PENDING. Explicit verification errors distinguish invalid evidence
from incomplete reads. Operational decoder errors yield FAILED with
DECODER_FAILURE. Missing FFmpeg and timeouts still require REVIEW.
Reused results validate archive sizes and require exactly the applicable
provenance warnings. These cross-field checks run in the typed validator.

In a temporary synthetic experiment, three pairs of processes reused one
episode with a 64 MiB downstream file and a mocked decoder. Entry through
the writer context took 3–4 ms uncontended and 180–205 ms for the second
process. Lock sections lasted 196–218 ms, including 195–217 ms for deep
verification. End-to-end reuse took 239–435 ms. This small cached sample
supports keeping the five-second timeout for now. Large renders, slow disks
and sustained contention require separate measurements.

Manual ingestion calls _register under an existing writer lock. Receipt
verification depends on _normalize and _check_members. Changes to these
internal interfaces must preserve lock ownership and compatibility with
historical receipt versions.

### Verified scope and residual risks

Synthetic tests on temporary WSL2 ext4 storage exercised exclusive rename,
hard links, file and directory fsync, independent-process locks, races and
process exit on both sides of rename. See [failure tests](../tests/test_import_recovery.py)
and [import tests](../tests/test_package_import.py). The importer checks
mount IDs using procfs and admits ext4, xfs, btrfs, tmpfs and overlay for
local capability probes. Admission alone does not qualify a production
mount. Volatile or layered filesystems are unsuitable for durable masters.

Keep the owner, ancestors and mount stable. Descriptor-relative operations
protect control files, capture and publication. Existing workspace helpers
also use path-based calls under the cooperative writer model. Unmanaged
same-user changes can race those calls. Do not mix older writers with a
managed root. Sync requests cannot guarantee host power-loss recovery.
Suspected storage loss or ambiguous evidence requires operator review.
No production root or real package import was tested in E.4.B.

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
Invalidation, retention and accounting schemas remain open.

## Proposed provider strategy

The script protocol is the only current generation boundary.
Provider-specific SDKs, response mapping and failure handling belong in adapters;
domain logic and Video Engine remain independent of them. Business logic must
also remain independent of CLI implementation. Do not add provider frameworks,
registries or speculative interfaces during bootstrap.

## Batch preparation and external narration

[ADR 0008](adr/0008-batch-preparation-and-external-narration.md) is accepted
for Phase 5.1.F.1.A. Phase 5.1.F.2.B implements the in-memory contracts.
Explicit sequential jobs in F.3 and F.4
reuse [transactional import](#transactional-import) per episode and
publish immutable canonical text separately in transport storage.
Provider-independent audio filenames identify candidates only.
The [readiness design](research/external-narration-readiness-design.md)
separates verified technical evidence, explicit association, human review
and publication rights. Missing audio is expected. The
[rollout](adr/0008-batch-preparation-and-external-narration.md#implementation-roadmap)
started with the [importer corrections](research/production-readiness-audit.md#f2a-resolution).
Production storage still requires qualification.

### Evidence and readiness contracts

The [registry](../src/content_engine/contracts.py) exposes six local v1
documents to the generic validation and schema commands. See the
[synthetic examples](../README.md#contract-workflow). The producer
supplies observations and evidence. A report consumer must recheck actual
resources before acting. Validation never opens referenced paths, computes
file digests, signs decisions or executes a batch.

[Readiness models](../src/content_engine/readiness.py) describe one selection
per episode. Export and candidate paths are relative to the transport root.
The selected script reference is relative to its workspace.

- NarrationScriptExport binds an episode and receipt digest to the registered
  JSON script, its document ID and language. The script reference carries
  the document hash. The canonical and exported hashes must agree for
  format 1.0. The path includes that hash and episode ID. Follow the
  [exact encoding and count rules](research/external-narration-readiness-design.md#text-export-and-repeatability).
  The contract checks UTF-8 length bounds and permits zero words. Word
  count cannot exceed the original code point count. Equal byte and
  character counts imply ASCII, where distinct word runs require separators,
  so at most `(characterCount + 1) // 2` words fit. The tighter bound does
  not generalize to Unicode. For example, NFC expands each character in
  `क़क़` into a letter and combining mark, yielding two word runs from two
  original code points. Exact counts and digests require the original bytes.
  Reports omit spoken text.
- NarrationCandidate records a UTC observation of one direct entry under
  `narrations/`. The exact stem identifies a possible episode. Derive the
  suffix from the path and compare WAV, MP3, M4A and FLAC ignoring case.
  STABLE requires a positive measured length and digest. Even stable bytes
  provide no codec or speech evidence. Report empty, incomplete, unsafe,
  ambiguous, unmatched or unsupported observations separately. Use sanitized
  findings for names outside the portable path grammar. A status operation
  can complete while observing INCOMPLETE. This transient observation
  counts as a candidate, distinct from missing audio. Even matching size
  and digest cannot make that association current or support any downstream
  assessment. Preserve historical intent until a fresh stable observation.
  Empty, unsafe or unsupported entries require explicit handling.
- NarrationAssociation records immutable intent using an operator ID or a
  trusted handoff digest, the full export identity, audio digest and length,
  origin and UTC time. Provider ID and license reference are optional.
  Resolve an association ID to one immutable record. The producer is
  responsible for ID uniqueness, authenticating actors and checking rights.
- EpisodeReadiness represents the MVP observations independently. Eligibility
  preserves the package decision. Workspace verification precedes selection
  and export. Discovery distinguishes a checked empty inventory from an
  unavailable check. Multiple candidates conflict even with equal bytes.
  A READY package with verified export and missing audio waits normally.
  A candidate may precede an export. Only a unique stable match to current
  export and audio evidence gives a current association. Changed receipt,
  script, export or recording makes the previous pairing stale. Uncertain
  observations cannot establish currency. Waiting, association status and
  readiness for audio validation are derived properties. REVIEW cannot pass
  the eligibility gate.
- The four downstream dimensions reference distinct scoped assessments
  against the current pairing. Technical and semantic checks and editorial
  approval remain independent. Publication PASS requires all three prior
  passes, eligibility, a rights reference and its own decision. This scope
  covers approval of the paired narration. Each assessment identifies an
  actor, evidence and UTC time. UNKNOWN means inconclusive, NOT_EVALUATED
  means no check and UNAVAILABLE means a missing prerequisite. No automatic
  approvals, full media validation or commercial clearance are implemented.

### Batch report consistency

[BatchEpisodeResult and BatchReport](../src/content_engine/batch.py) carry
inspect, prepare or status observations. Each row identifies a source path
or a selected episode. A malformed source can omit readiness and therefore
has no invented episode ID. Executed preparation can embed the original
ImportResult with both provenances, publication state and recovery action.
A later failure preserves earlier publication. Existing verified resources
can appear in previews. Only prepare supports dry-run, which forbids import
results and newly created exports. PLANNED requires dry-run.

Order identified rows by mapped ID, then case-folded portable source path
and original spelling. Unidentified rows follow. Retain distinct paths
for every duplicate episode as untouched conflicts. Reject repeated paths.
Within each readiness snapshot reject repeated exact candidate paths,
even with different metadata. Retain distinct spellings such as
`sample.WAV` and `sample.wav` as separate conflicting candidates even
when hashes match. Sort by lowercase path then original spelling without
consulting the filesystem. Preserve diagnostic order.

Row validation considers findings from the row, all its candidates and
the embedded import result. Freeze copies of those diagnostics so that
later severity changes cannot invalidate the report. COMPLETED, PLANNED
and WAITING reject ERROR and REVIEW findings. A REVIEW row permits REVIEW
but rejects ERROR. Report operational errors as FAILED. CONFLICT can carry
ERROR findings describing the conflict, including an importer's destination
conflict. Its recovery evidence remains intact. The producer must report
independent operational failures separately, using a global ERROR when
the conflict row must be retained. Diagnostic codes are open strings, so
classification relies on outcome and scope. Global ERROR always takes
precedence and global REVIEW requires at least review.

The pure `summarize` function recomputes totals and outcome on validation.

| Counter | Unit |
| --- | --- |
| inputs | Rows with a source path, including malformed inputs |
| episodes | Distinct known IDs, including duplicate groups once |
| eligible, verifiedWorkspaces, candidates | READY episodes, verified workspaces and individual candidate entries respectively, excluding ambiguous duplicate episode groups |
| completed, planned, waiting, review, invalid, blocked, conflicts, failures | Mutually exclusive row outcomes, one per row. Each conflicting source counts separately. |

Inventory measures overlap with outcome counts. For example, a waiting
episode may also be eligible and verified. Global findings add no input
or failure rows. The report retains partial successes. Operational failure,
invalid or blocked input (including inside a duplicate group) or global
ERROR takes precedence (1), then conflict (4), then row or global review
(3), then completed checks including ordinary waits and empty inventory
(0). Usage error 2 belongs to argument parsing. The derived exit code
describes the reported operation. Generic validation checks the document
itself.

### Read-only batch evaluation

Phase 5.1.F.2.C adds a [thin CLI](../src/content_engine/batch_cli.py)
over [sequential evaluation](../src/content_engine/batch_service.py).
In dry-run mode no transaction, staging,
writer lock, control file, recovery, export or audio discovery runs.
The service assumes stable, cooperative local Linux storage. It pins the
inbox without following links, sorts names by normalized spelling and
original bytes, then records identity, length, mtime and ctime before
opening regular single-link ZIPs. Nonportable names become global errors
with a name digest because v1 cannot represent them as source paths.
Such names and unrelated regular files are outside row counts.

The existing bounded reader hashes each ZIP once. Inspection checks headers.
Preparation validates PNGs once and passes that same internal snapshot to
the planner. With selectors, a preliminary directory and layout read lets
unselected roots skip frame decoding. The authoritative identity still
requires a parsed manifest agreeing with the archive root, mapped using
the existing episode ID rules. Retain typed documents and inventory metadata
for grouping, never a batch of image buffers. Process identified plans in
mapped ID order, skipping ambiguous groups. Filtered totals describe retained
rows, including unidentified inputs and all duplicate groups. Missing IDs
appear in global findings. Final input checks withdraw changed projections
and signal inventory drift. This cannot exclude changes after the last read.

A READY plan still needs namespace preflight. Inspect the destination only
for an unambiguous eligible plan. Missing gives PLANNED. Verified equivalent
imports give COMPLETED with applicable provenance warnings. Changed content
or confirmed incomplete evidence gives CONFLICT. An inaccessible destination
or pending marker requires intervention and yields FAILED. Deep receipt
verification rechecks stored originals independently. Missing workspaces
never trigger initialization. Script selection, export, audio observations
and downstream decisions remain unevaluated. No row claims a new import,
export or narration wait.

The deterministic operation ID hashes mode, selectors, loaded editorial
inputs and reported evidence. It identifies a projection, not a unique
invocation or a write permit. Timings and narrative counts stay outside the
v1 report. See the [benchmark](research/batch-discovery-dry-run-benchmark.md).

### Workspace checks in Phase 5.1.F.2.C.2

**F-07 corrected.** Independent preview checks missed equivalent Linux
paths, unsafe ancestors and configuration files inside managed storage.
After loading the configuration, both callers now use the read-only
[workspace boundary](../src/content_engine/creative_packages/boundaries.py).
It treats leading `//` as `/` on Linux, rejects traversal and linked
components, checks containment in both directions against Studio and its
inbox, and excludes profile and policy files under the destination.
Device and inode comparisons supplement path comparisons. Existing
ancestors require root or caller ownership and the sticky bit if writable
by group or others. The closest existing directory is pinned and checked
for local storage, identity and applicable trust, including the stricter
existing root policy. Overlap remains ROOT_OVERLAP. Preview reports unsafe
storage globally as WORKSPACE_ROOT_UNSAFE before scanning packages.

Only execution can create the root, relative to an existing pinned parent.
Missing intermediate directories allow a preview but prevent initialization.
The importer still synchronizes the parent, opens and validates the root
even after competing creation, and independently checks the source, plan
and destination under transaction coordination. Publication and recovery
remain importer responsibilities.

**F-08 corrected.** An early return on an absent episode previously skipped
the second pending check. Preview now retains the boundary during scanning,
checks for pending intent again after observing absence, repeats the episode
lookup relative to the pinned root and verifies the directory binding.
An observed marker yields PENDING_PUBLICATION. A changed binding, a newly
visible path component or an episode appearing between reads yields
DESTINATION_UNVERIFIABLE. Both fail the row. Existing imports still require
receipt verification. Observation takes no writer lock and performs no
recovery. Changes between samples or after a final read can escape detection.
Execution revalidates under transaction coordination.

The [batch tests](../tests/test_batch_service.py) compare both callers
against explicit configuration outcomes and inject changes at observation
boundaries, checking filesystem preservation. F-09 remains open pending
progressively larger synthetic inventory and metadata benchmarks.

### Executed preparation and narration export

Without `--dry-run`, F.3 discovers and groups inputs afresh. It skips
ambiguous, ineligible and conflicting rows. Each selected import compares
the reloaded profile and policy, private archive digest and freshly mapped
episode with the selection before publication. ADR 0007 owns locked
destination checks and pending reconciliation. Each row retains its import
result independently of later failures. Successful episodes stay published.

The [F.4 exporter](../src/content_engine/narration_export.py) reacquires
the episode lock, verifies the receipt and reads its registered script.
It encodes `narrative_text()` unchanged as UTF-8, with double LF between
segments, no BOM and no final newline. It syncs a private file, renames
without replacement, checks the winner and syncs the directory. Only then
does it register immutable v1 evidence against the receipt and script.
A retry can complete missing evidence for identical bytes. Conflicts and
orphan registrations require inspection. The roots share no atomic commit.
Preparation leaves external recording discovery NOT_EVALUATED.

### Editorial revisions

The editor supplies [v1 JSON](../src/content_engine/editorial_history.py)
with `schemaVersion`, `batchId`, `language`, `revisions` and `unchanged`.
Each episode occurs once with its `episodeId` and original `baseExportSha256`.
A revision adds `source`, `exportSha256`, `targetDurationSeconds` and ordered
`segments`. Each segment retains its `segmentId` and mapped `sceneId`, with
new `text` and positive `suggestedDurationSeconds`. V1 requires one segment
per scene. Durations must total the target. Approved timings stay independent
of generation budgets. The original storyboard remains immutable.

[Application](../src/content_engine/editorial.py) preflights the batch and
rechecks each change under the episode lock. The batch ID identifies a
revision per episode. Its evidence binds exact input bytes by SHA-256,
the import receipt, the original export and the supplied edits. A changed
input needs a fresh ID. Register the derived script and F.4 export before
appending a selection linked to its predecessor. Atomic manifest publication
makes that choice visible. Status, association and preparation resolve the
same chain. An episode with no selection uses its imported script.

Commit scope is one episode. Rerun identical input to resume after completed
registrations or a published text without evidence. An orphan inside the
workspace blocks automatic adoption under [ADR 0003](adr/0003-workspace-storage.md).
Inspect interrupted storage before retrying. Rollback adds a choice and
retains all texts. No Video Engine configuration or media is produced.

### External recording intake and status

F.5 and F.6 [status](../src/content_engine/batch_status.py) checks the
inbox against verified import content and registered export bytes. It
[groups immediate drop entries](../src/content_engine/narration_intake.py)
before filtering. Noncanonical aliases are reported separately from exact
episode candidates. The snapshot uses filesystem change time in UTC for
`observedAt` so unchanged files yield repeatable reports. Pinned SHA-256
reads and an FFprobe stream and packet check reject unsafe or unreadable
inputs. This limited check cannot establish complete decodability.

An operator confirms the recording digest and the complete F.4 export ID
under the episode writer lock. Recheck inputs before registering a single
immutable association dependent on that export. Reuse an identical pairing.
Keep stale evidence for manual reconciliation. CURRENT permits subsequent
validation only. Technical, semantic, editorial, rights and release decisions
remain separate. Production storage qualification and F-09 remain open.

## Single-episode audio and timing

[Explicit stages](../README.md#audio-and-scene-timing) hold the episode
writer, verify import integrity, active script, canonical export and recording,
and recheck evidence before registration. Replacement associations depend on
the current export and immediate predecessor. The manifest orders the chain.
Only the last association is current. Evidence stays under `artifacts/av/`.
Rerun after interruption to reuse completed registrations. Unregistered
orphans require inspection under ADR 0003. Private scratch lives in `.av/`
under the workspace root. No automatic cleanup of abandoned runs is assumed.

* [Prepared audio](../examples/prepared-audio.json) retains original bytes
  and a 48 kHz signed 16-bit PCM WAV. FFprobe checks a single mono or stereo
  audio stream up to one hour. FFmpeg fully decodes with error detection.
  Duration comes from resampled frames. Integrated LUFS, dBTP and silence
  below −50 dB for at least 250 ms are measured before and after conversion.
  Optional gain targets −40 to −5 LUFS capped by −1.5 dBTP headroom.
  Silence, speed and pitch remain intact.
* [Transcript](../examples/audio-transcript.json) uses the video-tools
  interpreter offline, small CPU INT8, Spanish, beam 5 and word probabilities.
  The adapter verifies structure, timing and duration. Cache keys include
  association, configuration, algorithm version and upstream document hashes.
  Preparation includes tool versions. Recognition adds script, local model
  and runtime fingerprints. Changing FPS invalidates only the timeline.
* [Alignment](../examples/editorial-alignment.json) preserves editorial
  strings and provisional durations. Global unit-cost edits compare words
  ignoring case, surrounding punctuation and acute accents while retaining ñ.
  WER counts all edits per canonical word. Coverage counts exact normalized
  matches per canonical word. Any edit, probability below 0.6, overlap,
  zero-length word or missing scene anchor flags the raw alignment. Matching does
  not establish semantic equivalence, approval or clearance.
* [Timeline](../examples/scene-timeline.json) uses one segment per scene.
  Cumulative cuts split interior pauses at the midpoint, rounded half up.
  Outer scenes include leading and trailing silence. The final exclusive
  frame is the ceiling of WAV frames times FPS divided by 48000.
  Unresolved or collapsed cuts yield REVIEW without usable scene ranges.

### Alignment decisions

The [review CLI](../README.md#review-alignment-before-timing) derives an
effective report from immutable edits. WER, coverage, ASR probabilities,
editorial text and original word intervals stay unchanged.

* Compare contiguous runs of nonmatching edits using the existing token
  normalization. Require identical concatenation of the complete run.
  Split only at matching cumulative lengths on the raw path. Each group
  needs a single segment and scene and one word on exactly one side.
  Repeated competing neighbors, mixed unresolved edits and many-to-many
  partitions block automatic equivalence. A fusion shares one interval.
  A separation retains the observed intervals. No internal times are inferred.
* Group recognition requires every probability to reach 0.6. A lower
  probability on an exact single-word match is diagnostic only when both
  immediate neighbors are reliable exact matches in that same scene.
  Boundary words and weak groups require listening. Missing anchors,
  overlapping or empty intervals and ambiguous mappings cannot be waived.
* Decisions bind one issue to the episode, active export identity and hash,
  WAV hash, transcript, raw alignment and exact edits with observed times.
  A missing word has no observed interval. The episode writer appends the
  operator ID, reason and UTC time. Only explicit confirmation of a weak
  match or an isolated recognition substitution can clear that issue.
  A spoken defect requires correction of the recording. No decision grants
  rights, publication approval or general editorial approval.
* Timeline registers the effective report against raw alignment and its
  decisions. Its alignment hash identifies that report. Old timelines and
  decisions remain historical. Content-addressed transcript reuse across
  reassociations is deferred. A new association still changes cache keys.

## MVP direction and non-goals

Prefer local CLI execution, filesystem artifacts and explicit human controls.
Avoid premature abstractions and infrastructure. This phase excludes automated script or
storyboard generation, image or narration generation, voice cloning,
production packaging, batch rendering and publication orchestration.
It also excludes HTTP APIs, databases, queues, Docker and web interfaces.
These exclusions are scope boundaries, not promises about future implementation.

See [ADR-0001](adr/0001-architecture.md) for the initial decisions and trade-offs.

## Resumable production

The experimental [single-episode coordinator](adr/0009-resumable-production.md)
calls preparation, optional editorial activation, discovery and explicit
association, AV stages, materialization and the incremental Video Engine.
The journal records evidence and elapsed time. Service checks determine
reuse. A review pause ends the command. Resolve locally or supply a trusted
pinned equivalent review and repeat with the same paths. The output is a
technically verified experimental MP4 without publication approval.

## Cinematic direction planning

[ADR 0010](adr/0010-cinematic-direction.md) defines the optional sidecars
and execution plan. The read-only CLI loads registered historical evidence
and verifies local sound assets. The pure resolver in
`audiovisual/resolver.py` projects scene and word anchors onto independent
sample and frame grids. It preserves the narration timeline. Presentation
holds extend the last shot without affecting earlier cuts. A REVIEW plan
is diagnostic evidence only. With an explicit cinematic configuration,
the producer resolves this plan after the existing association, approval
and timing checks. Without the option the legacy runtime pin still applies.

E-B uses Video Engine `1da14842ae532af68065efa935307626c5e51901`
with its installed Node modules and browser. The isolated archive includes
the pinned font manifest and fonts. The supported environment uses Node
24.22.3, Remotion 4.0.547, TypeScript 5.9.3, Zod 4.6.7, FFmpeg and FFprobe
6.1.1-3ubuntu5, Python 3.12 and NumPy 2.3.5 with SciPy 1.17.0 for DSP and
opencv-python-headless 4.13.0.92 for motion. Use trusted local executables,
stable input paths and the existing offline AV and subtitle tools.

A guide pins the complete serialized plan. An explicit origin allows
replaying a registered source snapshot only after both reviews independently
pass, recognition evidence matches under ADR 0009, decisions trace to the
same originals and the resolved plans agree in every field except the
alignment and timeline wrapper hashes. The producer records both identities
and the evidence fingerprint. It materializes the original registered clock
and PCM against current verified package images. It never edits guides or
transfers approvals. Changed timing, sound or layout needs compatible guides.

The producer publishes immutable plan bytes and checkpoints under the
episode lock. The private runtime depends on revision, timeline and
subtitle tooling. The shared per-episode output lets Video Engine verify
and reuse composition and assembly keys across compatible changes to the
mix. Audio buses and final mux remain renderer responsibilities. Node
inherits a separate output lock. Retry checks the compiled inventory,
snapshot, renderer manifest, packet evidence, sample count and MP4 hash.
A failed integrity check preserves the conflicting files. Inspect them
and use a new private runs root if recovery requires a clean build.

## Automatic visual proposals

[ADR 0011](adr/0011-portable-visual-guides.md) separates scoped decision
reuse from rendered object identity. The approval path is opt-in. The
existing explicit path remains authoritative, including approved parallax.

The inspection service reconstructs PlannedScene relationships from verified
source members and the active editorial selection. It obtains current text
and timing via the AV scene mapping. It never executes prompt text or
rewrites narration. Structured data must identify the episode, active export,
scene and image. Callable policies use a closed motion dictionary, profile
limits and a rest after two repeated non-explicit movements. The visual-v1
clock follows the E1 integration grid. Unresolved timing uses provisional
seconds and labels the complete output as a proposal.

For cover, the original rectangle is scaled by max(canvas width/image width,
canvas height/image height). A pose scales that cover and translates by
fractions of canvas dimensions. Each protected edge is affine in the shared
interpolation phase, so checking both endpoints bounds the whole path,
including the extra dissolve handles and final hold or continuation. An
unknown subject location stays unverified. An unprotected pan becomes static.
An unverified cover ratio above 1.10 or clipped base protection needs review.
These are conservative planning rules, not computer vision. A reviewed
near-plane path also needs valid region and protected geometry. Do not infer
a mask from a prompt. The renderer checks actual paths and pixels separately.

The compiler proposes a CreativeDirection visual subset and unbound tracks.
Do not pass a provisional proposal as an execution plan. Caption groups and
sound still require explicit direction. Cut is the default. A justified
travel cue may dissolve and a matching revelation may use warm light. All
windows occupy existing frames. Conflicting explicit windows require review.

### Automatic typography inspection

[ADR 0012](adr/0012-typography.md) extends visual planning using the same
active-script inventory, verified clock and caption resolver. Content Engine
owns Spanish segmentation, emphasis, title choices and review. Video Engine
shapes candidates with the installed pinned faces and returns measured
geometry. The inspection command leaves production manifests untouched.

### Cinematic source catalog

[ADR 0013](adr/0013-sound-library.md) defines a read-only Content Engine
inventory. Catalog identity, usage evidence and the approved SoundDirection
are separate. A source feeds zero or more explicitly authored variants.
Video Engine retains decoding, DSP, mixing and delivery. The catalog does
not participate in existing E-B production or require a Video Engine checkout.

### Sound planning

[ADR 0014](adr/0014-sound-proposals.md) describes the optional planner.
It derives a diagnostic sound-proposal from active editorial inventory,
H.2 visual context, a sound-policy, the external sound-library and optional
sound-history and sound-overrides. It reuses the existing Anchor and Clock
and checks candidate permissions through the catalog. Video Engine receives
no new contract. Explicit SoundDirection and its music phrase checks remain
the only production path.
