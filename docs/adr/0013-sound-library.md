# ADR 0013 — External cinematic sound sources

Implemented for H.4.A inspection and validation.

## Context

The E1 inventory contains original sources, narration, rendered stems and
mixes. Counting processed versions as reusable music overstates coverage.
Local possession provides neither a license nor a new editorial decision.

## Decision

Content Engine reads a version 1.0 manifest with nested versioned sound
assets, provenance and usage. Editors maintain metadata outside the source tree.
Content Engine produces inspection results. Video Engine continues to consume
the unchanged resolved execution plan. No network or model is required.

Use the four schemas named sound-library, sound-asset, sound-provenance and
sound-usage. Relative paths descend from one explicit root without traversal
or links. Files must be regular, single-link, owned by the local operator
and protected from group and other writes. Reads are bounded to the existing
source size limit and checked for changes. Supply SHA-256 pins for local
documentary evidence. Never store credentials in the manifest.

An immutable revision binds assetId to the original byte hash. Keep old
manifests and files when introducing a revision. IDs, paths and content
must be unique within a catalog. The reader cannot police previous versions
of an external manifest. check_direction verifies source IDs, hashes, sample
clocks and bus types against an explicit SoundDirection, including several
variants of the same original. It does not certify editing permission.

The initial technical contract is classic RIFF/WAVE integer PCM, stereo,
48 kHz, 16 bits. Duration is samples per channel divided by sampleRate.
The reader checks container structure, exact sample count and byte integrity.
It performs no mastering, resampling, inference or perceptual evaluation.
Music, ambience, effect and transition are stable roles. Extend uppercase
class labels in metadata. Optional taxonomy entries keep zero counts visible.
An asset with two labels contributes to both rows. Do not sum those rows
to count unique files. The example includes the initial six musical families.

## Scope and evidence

Use null for unknown factual metadata and UNKNOWN for an undecided permission.
A reviewed source may be shared across ALL episodes or limited to a nonempty
episode list. A null scope grants nothing. An episode-specific original uses
the same model as a shared recording. A future locally synthesized source would
need its own hash, generation provenance and evidence. No synthesis is provided.

Positive decisions require verified provenance, usage evidence and scope.
Commercial eligibility also requires a declared license. Technical status,
experimental use, editorial approval, commercial clearance and publication
are separate fields. Evidence bytes are authenticated against declared hashes.
Their interpretation and continued legal applicability require a human reviewer.
Do not mark a decision APPROVED when restrictions cannot be represented.
A trusted operator must review the manifest itself. It is not a signed grant.

Explicitly list permitted operations. Unknown or omitted permissions grant
no editing rights. Looping requires both capability and permission. Request
all relevant operations, including adapt, trim, filter, tempo, reverse, loop
or redistribute. Coverage counts only technically valid resources for use.
It is a supply assessment with no narrative ranking or automatic selection.

## Consequences

H.2 fingerprints remain unchanged. The catalog projects only a selected
neutral source and role into its audio key. Scope, requested operations,
evidence integrity and declarations enter a separate eligibility key.
The full catalog never enters a render key. SoundDirection continues to
own editorial overrides, timing, gain and transformations. Tests exercise
dependency projections only. No production gate or rendered-cache policy
changes in this phase.
