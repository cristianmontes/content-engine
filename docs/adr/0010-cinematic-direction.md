# ADR 0010 — Resolve optional direction against verified episode evidence

Accepted for E.9.F.3.A. Implementation covers read-only planning.

## Context

[ADR 0009](0009-resumable-production.md) binds review decisions to evidence.
A recording can change every time boundary while leaving the editorial export
unchanged. Rewriting the imported package or the approved timeline would
invalidate historical evidence. The E1 reference is an independent test oracle.

## Decision

Publish four strict 1.0 documents using the existing registry. An editor
selects a creative direction bound to episode and canonical export SHA-256,
a shared cinematic profile, and optionally a sound direction bound to the
same text. Use explicit files and versioned identifiers. Hash the complete
documents with the existing canonical serialization. The execution plan
contains the resolved data and the exact timeline, effective alignment,
export, WAV and intent digests. The embedded profile participates in the
plan digest. Different historical evidence can produce different hashes
even when presentation times agree.

Plan only from a pinned registered review and its verified 30 fps timeline.
Recheck the historical association, export, alignment and decisions using
the existing offline verifier. Require MATCHED and RESOLVED. No current
association switch, model inference, generation, rendering or writes.
A pin identifies historical evidence and never transfers publication rights.
Keep legacy production independent of this command.

## Clock and display

Use zero-based half-open ranges. Episode end means the end of the original
frame grid. Presentation end includes tailFrames. Preserve every internal
cut and extend only the last shot. Continue or stop camera motion according
to the profile. Anchors select episode boundaries, presentation end,
scene boundaries or progress, or the outer edge of a canonical word group.
Bind global zero-based word index, exact aligned token and segment together.
Use decimal-to-rational conversion, signed sample offsets and one nearest
rounding per absolute destination grid, with ties upward. Do not use
rounded durations to accumulate positions. Reject collapsed time ranges.

Caption starts partition the canonical phrases up to captionEnd. A crossing
requires explicit permission. Gold ranges share the canonical word grid.
Keep shared groups indivisible and expose their observed spans. Text is
selected from the script with punctuation and case intact. Title fade pairs
are absolute samples. Profile caption fade lengths are samples. The style
uses natural white text and the specified emphasis color. E1 title treatment
is a gold gradient with translucent radial shade. Actual fonts need separate
verification, especially Jost weight 500.

For a dissolve window [a,b) the incoming weight at frame f is
(f−a+0.5)/(b−a). A light window uses a triangular envelope centered on cut,
with profile strength and RGB and half-window radius. Windows overlay the
existing shots without subtracting frames. Apply base fade before overlays
using the minimum of 1, f/openingFadeFrames and
(lastFrame−f)/closingFadeFrames. Omit terms with zero denominator.
The E1 camera continues through the entire tail. Missing authored camera
metadata inherits the prior shot policy. Parallax is a request with a
deterministic fallback. Asset preparation and implementation remain future work.

## Sound and consequences

A source ID selects an immutable original stereo PCM16 WAV at 48 kHz under
the explicit assets directory. Asset ID selects a variant. Offsets, end
positions and gain-curve knots are in post-tempo source samples before
reversal. Interpolate gains in dB. Destination samples select the mix
interval. Duration bounds use the nominal tempo ratio. Verify actual DSP
length downstream. Never apply that factor to narration. No event may fill
the protected music break on the music bus. Compare adapted music duration
with the editor's approved source excerpt length. A mismatch produces a
REVIEW candidate with findings, unsuitable for automatic execution.

A missing file, invalid identity or incompatible clock blocks planning.
Reconcile the sidecar or evidence before retry. Preserve previous exports.
The new path is separate from produce. Execution, depth preparation,
asset licensing, font validation, mixing and creative sign-off are outside
this ADR.
