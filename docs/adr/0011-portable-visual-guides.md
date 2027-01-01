# ADR 0011 — Scoped visual guide reuse and optional visual proposals

Accepted for E.9.F.3.H.2.

## Context

G reconstructed an equivalent episode with different registration hashes.
The two guides pinned full plan bytes. Replaying an old plan would also select
old media evidence. Authorizing an unrelated creative change from a matching
file name would violate the review boundary.

## Decision

CE alone evaluates version 1 semantic compatibility. VE continues to validate
the complete canonical plan and exact bytes of both guides, and owns its
rendered object keys. No new cross-language hash format is introduced.

Each projection uses SHA-256 over the existing compact, sorted, UTF-8 JSON
serialization of the array `["ce.direction",1,domain,...values]`, without LF.
Arrays retain order, except set-like fields explicitly sorted by the
projection. Validated models expand defaults. Missing required values,
unknown fields, duplicate JSON keys and nonfinite numbers fail. Optional
nulls have the model's declared meaning. Hash raw bytes separately for
integrity. Floats use Python JSON representation locally. Frames, samples
and cut positions are integers. Keep the full versioned plan digest
(including final LF) for registration. Bump the projection rule on semantic
changes, including new model fields, before considering old approvals.

- Geometry binds original PNG SHA, dimensions, canvas and any protected box.
  Camera keys bind local geometry, trajectory, depth, easing, local timing,
  dissolve handles and motion worker. Window keys bind both adjacent cameras.
  Presentation timing includes base, tail, cuts, fades and rates.
- Title and typography bind content, actual font manifest, style and text
  worker. Subtitle identity binds the active export, groups, highlights,
  intervals and shared units. Layout adds validated breaks and styling.
- Narration binds PCM and replayed ADR 0009 evidence. Music and effects bind
  their own events and used sources. Mix binds both buses, PCM and duration.
  Export binds the resulting visual and sound keys and mux worker.
- CE checks the supported VE revision and tool versions before execution.
  Per-component fingerprints use worker hashes and relevant tool versions.
  Unknown checkouts fail closed. VE still verifies all runtime artifacts.

The producer retains direct and explicit historical modes. Portable mode
requires a trusted, pinned approval issued for a reviewed source pair. At
issuance re-resolve the registered source, verify plan and guide pins, then
store its dependency projections. At reuse independently replay current
evidence, revalidate images and current sound, compare scope, and publish
byte-preserving copies changing only the single plan token. Record original
approval, operator, both plans, source and derived hashes, rule, projections,
time and attempt before rendering. Never use an old snapshot in portable
mode. Each attempt has its own immutable receipt. A failed attempt can leave
unreferenced content-addressed files, never an implicitly approved guide.

`equivalent` requires every projection to match. `visual-only` allows changes
in music, effects, mix and export only, with the same source identities and
bus assignment. This permits a new mix, not an unreviewed new recording or
asset. Source replacement requires renewed rights and placement checks.
Approval covers the pair conservatively. A changed visual decision requires
another review even when unrelated VE artifacts remain reusable.
Trusted operator files and pins are the local trust boundary. A checksum
does not authenticate a signer. Neither scope grants rights, ASR approval,
publication, commercial permission or approval of artistic quality.

Visual planning is independent of guide approval. Compile only the active
text, verified image bindings and normalized storyboard links. Resolve
explicit pinned overrides before optional structured intent, supported
metadata, profile and conservative fallbacks. An automatic suggestion
never overrides an existing explicit render. VE remains the final geometry
and rendering authority. No automatic typography, asset selection, cache
eviction or batch orchestration is implied.
