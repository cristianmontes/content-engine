# ADR 0014 — Diagnostic cinematic sound proposals

Implemented for H.4.B.

## Decision

Keep interpretation deterministic and opt-in. The planner reads normalized
scenes and active text, regenerates the default H.2 proposal and replays
a pinned review when available. It never consumes a storyboard narration
excerpt as script. It does not invoke a provider, author a mix or write a
selection history. The four version 1.0 planning documents have examples
and JSON schemas. The synthetic examples grant no rights.

The Spanish policy scores each family term once per scene and field.
Text scores three, tone two (four at the end), narrative purpose one.
A positive unique winner gives one continuous musical intention. A tie or
no evidence requires review unless an explicit family or silence is supplied.
The first and last stages bracket ordered tone rules. Intensity and confidence
are heuristic values. Stage intensity does not prescribe a gain or loudness.

Triggers search whole normalized terms. Context fields, exclusions, prior
conditional or negative words and confidence thresholds suppress uncertain
readings. Lexical cues cannot establish physical action reliably. Validate
them against the images and voice. A word or phrase can use a verified
interval including any shared acoustic group. Exclamations can constrain
emphasis triggers. Provisional anchors use the scene or relative progress.
Sizing samples estimate required source capacity. Only window.samples
carries resolved acoustic or presentation boundaries.

Sort by priority, descending confidence and resource name. Count one music
layer outside pauses. Reserve the remaining budget conservatively for the
whole scene. Cooldowns count intervening scenes. Explicit scene choices
replace all inferred extras for that scene. An empty choice removes extras,
silent also interrupts music. A pinned choice cannot bypass limits, bind a
different export, substitute another class or use an unapproved operation.

Rank only exact category and class matches. Prefer eligible candidates,
then contextual tags, intensity fit and single-episode scope, with costs for
editing and explicitly supplied recent selections. Unknown intensity earns
no bonus. A tied top score requires a decision. A content pin identifies
one specific revision. The library checks trim or loop as required by the
window. Other potential adaptations, cue gains, splices and pause edits
still need explicit review. Editorial approval remains separate. Missing
optional cues may be omitted. A blocked essential cue stops the proposal.

## Consequences

Every result remains diagnostic. A selectable source is only a candidate
for the requested experiment. The explicit resolver retains its existing
phrase-duration checks. Reconfirm musical form, fades, pauses and ending
whenever timing changes. The music and effects projections bind intentions
and selected revisions separately. Timing keys include the export, review,
scene lengths and tail. Eligibility keys include candidate permission evidence.
No aggregate catalog digest enters those projections. These are planning
identities only. Rendering, DSP and measured cache behavior are unchanged.
