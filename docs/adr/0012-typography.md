# ADR 0012 — Measured typography proposals

Implemented for H.3 inspection. Editorial approval remains independent.

## Decision

Use one local JSON request per line inventory and one per composition attempt.
Video Engine loads the pinned font manifest. Chromium measures title alternatives
in one document. libass measures unwrapped candidate lines in batches and checks
the selected full groups on the final canvas. The trade-off is additional CPU
per proposal in exchange for real shaping, outlines and fallback detection.

Content Engine uses a shortest path over contiguous canonical words. Shared
intervals have no internal edge. Punctuation, pauses and scene changes reduce
cost. Connectors, uneven lines and orphan words increase it. The first strong
entity, action or motif wins within a group. Confidence is a heuristic rank.
Inspect names and emphasis manually. No inference is made from thumbnail copy.

## Configuration

Supply a partial policy via `--policy`, always including `schemaVersion` "1.0".
Defaults include margin 64, titleWidth 952, minimumSize 56, twoLines true,
minMs 800, maxMs 4500, maxCps 26, maxWords 9, balance 0.45, pauseMs 220,
bottom 1630 and alternatives [1190]. The lower exclusion begins at bottom.
Coordinates refer to 1080 × 1920. The clock requires 30 fps and 48 kHz.

Use `--override FILE --override-sha256 HASH` for a trusted reviewed sidecar.
Include schemaVersion "1.0" and exportSha256. Optional fields are heading,
category, secondary, alternatives (short headings), protected (screen-space
envelopes with half-open frames and box [left,top,right,bottom]), and beforeWords
with the exact layoutScope from the initial result. Use sorted absolute word
offsets. Include all camera positions and transition handles in each envelope.
Absent envelopes leave subject protection unverified. Digest pinning establishes
identity only. Existing explicit guide pins remain mandatory for production.

## Consequences

Without verified narration, equal shares within each scene are diagnostic only.
The final interval may extend to presentation end. With verified narration,
captionDirection contains reviewed inputs or proposed word anchors checked by
the existing resolver. Automatic title sizing, optional secondary copy and
per-group positioning are inspection data outside the v1 execution contract.
Do not automatically promote them to production. Layout, timing, title content,
emphasis, grouping, faces and the actual PNG and ASS bytes have separate keys.
H.2 approvals and rendering cache keys are unchanged.

## H.3.1 editorial cost

The es-2 policy scores each candidate using the wider measured line. Excess
over preferredWidth (675 px by default) adds a quadratic cost in units of
75 px. The preferred width does not alter margins, type size, readability
limits or the two-line maximum. A balanced split can now outrank a safe
single line. The planner discourages splitting Spanish connectors, names
and shared expressions. Sentence endings and dialogue openings are costly
inside a group, particularly when the words come from different scenes.
An isolated dramatic utterance may stand alone within the duration limits.

The result reports one-based group indices in semanticCrossings (words
from multiple scenes) and internalStops (interior sentence or speech
boundaries). Neither is a time correction. The existing crossing flag
still indicates an interval spanning a cut on the presentation clock.
sceneStarts and cutFrames expose canonical offsets and frame boundaries
respectively. A caption held into the next shot can contain words from
only one scene. Inspect such holds separately from changes of speaker.
Explicit directions bypass the grouping optimizer.
