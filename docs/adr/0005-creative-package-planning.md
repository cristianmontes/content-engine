# ADR 0005 — Plan Creative Package incorporation before storage

Accepted for Phase 5.1.E.3. This decision covers the read-only planner.

## Context and decision

Creative Studio supplies creative results. Content Engine needs an explicit
editorial request before creating a workspace. A validated result alone cannot
establish the original commission or its approval. Require a complete proposed
EpisodeBrief for READY and allow a partial BriefDraft during review.

Use the bounded E.2 validator once per plan. Its private snapshot binds typed
documents and measured inventory to the archive and member identities captured
on that pass. Discard invalid documents and release PNG bytes as processing
advances. Callers cannot provide reports, cached checks or parsed documents.
Changing a file after validation cannot redirect the mapping to replacement
bytes. A subsequent call reads the new input independently.

## Mapping policy 1.0

The source column includes explicit editorial inputs. All domain roots use
schemaVersion 1.0 independently of the application and external wire versions.
All seven original documents are proposed for retention, including unmapped
fields. No originals are copied during planning.

| Source | Destination | Rule | Missing or incompatible | Treatment |
| --- | --- | --- | --- | --- |
| root and episodeId across documents | brief and script episodeId | verify agreement, map ID | block | MAPPED |
| script.title | script.title | exact | block | MAPPED |
| script.title | brief.topic | propose title as subject | block | DERIVED_BY_POLICY |
| script.language | brief and script language | preserve tag, including es-419 | block unsupported syntax | MAPPED |
| script.targetDurationSeconds | brief.targetDurationSeconds | whole editorial seconds | block | MAPPED |
| explicit profile | brief.profileId, effective profile | validate ContentProfile and hash its values | block | MAPPED |
| profile.editorialTone | brief.tone | propose selected tone | invalid profile blocks | DERIVED_BY_POLICY |
| explicit audience, objective, format | corresponding brief fields | exact nonblank editor input | review each absent field, block invalid values | REQUIRES_REVIEW until MAPPED |
| no explicit topic lists or notes | brief.requiredTopics, excludedTopics, editorialNotes | domain defaults, empty lists and null | optional | DERIVED_BY_POLICY |
| episode ID | script.scriptId | append -script | collision blocks | DERIVED_BY_POLICY |
| script.segments id, order, text | script.segments | scoped IDs and unchanged array order and text | block mismatch | MAPPED |
| segment.role | segment.role | preserve recognized text | absent uses narration, unknown text needs review | MAPPED or DERIVED_BY_POLICY or REQUIRES_REVIEW |
| script.narrativeText | originalNarrative | exact space join and independent digest | block mismatch | MAPPED |
| script.wordCount | narrative.words | recompute with existing counter and compare | block mismatch | DERIVED_BY_POLICY |
| storyboard scenes | planned scenes | preserve order, ID, camera, framing, composition, excerpt and visual guidance | ambiguous links need review, broken links block | MAPPED |
| suggestedDurationSeconds | scene links and sum | Decimal from validated number string | block invalid | MAPPED |
| scene scriptSegmentIds, characters, imagePath | segmentIds, characterIds, imageIds | resolve links, wrap current single image in tuple | block unknown | MAPPED |
| character bible id and name | planned characters | scoped ID, exact name, reverse scene links | block broken links | MAPPED |
| referenceImages and catalog | visual references | retain path or catalog ID, verify local digest | block unknown, review historical external | MAPPED or REQUIRES_REVIEW |
| manifest.files and inventory | planned ArtifactReference | verified bytes, portable proposed paths | block mismatch | MAPPED |
| manifest.json | source-manifest | compute own hash and length | block missing | DERIVED_BY_POLICY |
| research including mythology, metadata, timing notes, guide, appearance, prompts, quality, regeneration, other extensions | original documents | retain by member identity | source validation governs | PRESERVED_SOURCE_ONLY |
| manifest.generatedAt and generation claims | source documents, private sourceGeneratedAt | retain original claim | no inferred ingest time | PRESERVED_SOURCE_ONLY |
| incomplete generation evidence | script.provenance | leave null | optional | UNSUPPORTED |

The existing example profile is reusable but defaults to generic Spanish and a
different narration reference. The new mythology profile selects es-419,
portrait, cinematic style, epic tone and 90 WPM. Its human-recording ID is an
editorial reference only. ContentProfile has no exact pixel dimensions, typical
duration or execution mode. The separate E.2 VisualProfile defaults to
1080 × 1920. Use each script's actual target even when it differs from 60 s.
The source language prevails over a profile default. No provider lookup occurs.

The language grammar accepts two or three lowercase ASCII letters optionally
followed by a hyphen and two uppercase letters or three ASCII digits. It
performs no registry lookup or general BCP 47 parsing. Keep contract version
1.0 for this additive reader change. Existing valid inputs have identical
semantics. Update older consumers before sending numeric tags. The brief,
profile and script exports and embedded prompt schema change together.
NarrativeSegment.role already accepts nonblank text. The external adapter now
recognizes optional nonblank role text, previously an additive field. An
explicit null or malformed role fails structural validation.

The recognized role vocabulary is listed in normalization.KNOWN_ROLES.
Absent roles receive narration regardless of position. The report records the
affected IDs separately. Unknown text remains available privately with
ROLE_UNRECOGNIZED. Never infer dialogue, protagonists or narrative function.
Verify segment equality and both joins. ScriptDocument.narrative_text() keeps
two LF characters between segments. Only separators may differ. Preserve the
original for later human recording and alignment. Storyboard guidance stays
with scenes. Leave optional internal script guidance and notes unset.

## IDs, references and retention

Use a namespace per episode, script, segment, scene, character, catalog and
artifact type. Image IDs use manifest file IDs in the artifact namespace.
Reuse compatible IDs. Otherwise lowercase ASCII, collapse hyphen and underscore
runs to one hyphen, trim boundary separators and prefix initial digits with
id-. Validate the result. Preserve external ID, result and rule. Collisions
block without suffixes. The two derived IDs above have no external ID.

Keep the original ZIP digest and size separately. Within its validated root,
propose artifacts/source/ followed by the exact member path. The fixed JSON
names and images/*.png layout preclude file-directory overlap. Reject
case-folded collisions and enforce ArtifactReference path rules. Preserve
measured member SHA-256, size, MIME and category. No byte hashes or paths are
assigned to future normalized documents. The public report gives relationships,
counts, IDs, transformations, retention categories and findings. Original
documents, prompts, personal editorial inputs and narrative bodies stay out
of the JSON report. Source-only preservation depends on retaining the ZIP
until a future importer can store originals.

External descriptors retain declared digests with UNVERIFIED_EXTERNAL and no
artifact ID, even when an unrelated local image has the same digest. No network
resolution occurs. Local catalog entries and direct paths resolve separately.
Keep ordered multiple segment links while ambiguous interpretations need review.
The sum of suggested storyboard seconds, editorial target, future measured
speech and final timeline are distinct. Only the first two are available.

## Identity and eligibility

archiveSha256 covers ZIP bytes. contentFingerprint follows ADR 0004 and covers
member names and bytes including the manifest. profileFingerprint covers all
validated profile fields with defaults. normalizedFingerprint uses SHA-256 over
normalization.semantic_identity version 1.0 with the mapping-policy version,
profile digest, complete proposed brief, script, neutral decisions, original
narrative digest, planned scenes including guidance, cast, reference graph
and sorted image ID and digest pairs.

For both semantic hashes use compact JSON, sorted object keys, camelCase model
keys, UTF-8 without ASCII escaping, no trailing newline, explicit nulls and
no nonfinite numbers. Render decimal seconds as normalized fixed-point strings
from the E.2 numeric value. This retains the precision of the validated number,
not arbitrary precision of the original numeric token. Keep array order for
segments, scenes, scene segment links, visual reference lists, palettes and
profile constraints. Sort scene character IDs and cast by internal and
external ID respectively. Order direct references by path then catalog entries
by ID. Source-only metadata, ZIP ordering, compression, archive digest,
generation timestamps, diagnostics, paths on the host and performance have
no part in the semantic hash. Hash narrative representations as exact UTF-8.

* BLOCKED (1) takes precedence for INVALID, errors, invalid profiles or
  incompatible mappings. CLI usage errors return 2.
* REVIEW (3) retains unresolved reviews, including BRIEF_FIELD_REQUIRED per
  missing field. Incomplete mandatory evidence prevents mapping. Verified
  packages with ambiguous links or historical references can still supply
  useful proposals. Neither status receives a complete normalized fingerprint.
* READY (0) requires validate/full, both bound identities, seven typed documents,
  complete inventory, passed archive, document, manifest, semantic, PNG header
  and individual decoding checks, VALID, complete mappings and no errors,
  external gaps or reviews. Preserve informational and warning findings.

A future transactional importer must independently secure the original bytes,
check identities again, handle destination conflicts and obtain authorization
before writing. A plan neither reserves paths nor registers artifacts. It
confers no human approval, authorship, licensing clearance, cost or provider
history. The trade-off is repeated verification across independent calls in
exchange for avoiding a trusted report cache and stale source decisions.
