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
The read-only checks also supply the transactional importer. This is distinct from the proposed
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
from the seven persisted local contracts and their schema export command.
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

## Proposed integration boundary (not a contract)

Content Engine will emit an explicitly versioned episode package with validated
assets and metadata that Video Engine can consume. The producer and consumer
must agree on supported versions and validation responsibilities. Application
release versions and episode contract versions are distinct concerns.
The future adapter must target Video Engine v0.3.0. Its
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
Keep internal metadata outside strict renderer objects. Integration tests and
a versioned handoff policy are still required before claiming compatibility.

## Local contracts

Editors supply EpisodeBrief and ContentProfile to script preparation.
The profile selects an external narration profile by ID. Target duration is a
positive whole number of seconds without an MVP ceiling. Target words per
minute are a positive planning estimate. ScriptDocument carries the approved
or draft display text. Array order is authoritative and segment IDs must be
unique. `narrative_text()` joins unchanged text with two LF characters.
Review status and cross-document consistency belong to future workflows.

All seven root documents require string schemaVersion `1.0`. Reject other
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
for Phase 5.1.F.1.A. Implementation is pending. Explicit sequential jobs
will reuse [transactional import](#transactional-import) per episode and
publish immutable canonical text separately in transport storage.
Provider-independent audio filenames identify candidates only.
The [readiness design](research/external-narration-readiness-design.md)
separates verified technical evidence, explicit association, human review
and publication rights. Missing audio is expected. The
[rollout](adr/0008-batch-preparation-and-external-narration.md#implementation-roadmap)
starts with importer corrections. Production storage still requires qualification.

## MVP direction and non-goals

Prefer local CLI execution, filesystem artifacts and explicit human controls.
Avoid premature abstractions and infrastructure. This phase excludes automated script or
storyboard generation, image or narration generation, voice cloning, transcription,
subtitles, episode packaging, production caching and orchestration.
It also excludes HTTP APIs, databases, queues, Docker and web interfaces.
These exclusions are scope boundaries, not promises about future implementation.

See [ADR-0001](adr/0001-architecture.md) for the initial decisions and trade-offs.
