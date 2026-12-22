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
The consumer is a local read-only check. This is distinct from the proposed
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

[Accepted ADR 0007](adr/0007-transactional-creative-package-import.md)
defines private staging and atomic publication without replacement for a
complete Creative Package workspace. Transactional import remains unimplemented.
Current package planning is read-only.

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

## MVP direction and non-goals

Prefer local CLI execution, filesystem artifacts and explicit human controls.
Avoid premature abstractions and infrastructure. This phase excludes automated script or
storyboard generation, image or narration generation, voice cloning, transcription,
subtitles, episode packaging, production caching and orchestration.
It also excludes HTTP APIs, databases, queues, Docker and web interfaces.
These exclusions are scope boundaries, not promises about future implementation.

See [ADR-0001](adr/0001-architecture.md) for the initial decisions and trade-offs.
