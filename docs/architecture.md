# Content Engine architecture

## Implemented through Phase 5.1.B

The current application contains package metadata, Typer CLI commands (`version`
and `doctor`), and Pydantic diagnostic results. Diagnostic logic has no Typer
dependency. It reads the local Python environment and invokes FFmpeg/FFprobe with
bounded timeouts, without network requests or artifact writes. Tests isolate these
external boundaries. No production stages, persistence layer or
provider integrations have been implemented.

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

Editors supply EpisodeBrief and ContentProfile to future script preparation.
The profile selects an external narration profile by ID. Target duration is a
positive whole number of seconds without an MVP ceiling. Target words per
minute are a positive planning estimate. ScriptDocument carries the approved
or draft display text. Array order is authoritative and segment IDs must be
unique. `narrative_text()` joins unchanged text with two LF characters.
Review status and cross-document consistency belong to future workflows.

All five root documents require string schemaVersion `1.0`. Reject other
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
region letters. This checks syntax only. Required text must contain a
non-whitespace character. SHA-256 uses 64 lowercase hex digits.

ArtifactReference describes existing bytes and their media type. Paths are
relative slash-separated components of ASCII letters, digits, underscores
and hyphens with optional single interior dots. No device names, drive
prefixes or traversal. Future storage must check existence, root containment
through symlinks, size and digest before reuse.

GenerationProvenance records a provider (use `manual` for human work),
prepared input digest, optional dependency hashes, public JSON settings and
an explicit UTC timestamp (Z or +00:00). Model details and seed may be absent.
Null seconds or USD cost mean unknown, while zero records a measurement.
Adapters must allowlist public settings, exclude credentials and headers and
avoid secrets in free text. Recursive key checks catch common sensitive names
but cannot identify arbitrary sensitive values. Treat nested configuration as
read-only and revalidate changes before saving.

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
Storage structure, invalidation, retention and accounting schemas remain open.

## Proposed provider strategy

Introduce typed provider interfaces only alongside approved concrete use cases.
Provider-specific SDKs, response mapping and failure handling belong in adapters;
domain logic and Video Engine remain independent of them. Business logic must
also remain independent of CLI implementation. Do not add provider frameworks,
registries or speculative interfaces during bootstrap.

## MVP direction and non-goals

Prefer local CLI execution, filesystem artifacts and explicit human controls.
Avoid premature abstractions and infrastructure. The bootstrap excludes script or
storyboard generation, image or narration generation, voice cloning, transcription,
subtitles, episode packaging, artifact storage engines, caching and orchestration.
It also excludes HTTP APIs, databases, queues, Docker and web interfaces.
These exclusions are scope boundaries, not promises about future implementation.

See [ADR-0001](adr/0001-architecture.md) for the initial decisions and trade-offs.
