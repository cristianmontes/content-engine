# ADR-0004 — Read-only Creative Package validation

Phase 5.1.E.2, pending review.

## Context and decision

The [field matrix](../research/creative-package-field-matrix.md) contains
multiple representations of apparently identical version 1.0 documents.
Direct internal validation rejects the scripts, including the es-419 language
and external segment keys. Relaxing internal contracts would make previously
invalid local artifacts acceptable. Instead, isolate these inputs behind
external models and keep the source bytes immutable. Inspection, full checks,
future conversion and eventual storage are separate decisions. No writes,
automatic repairs, prompts, tool instructions or network lookups are allowed.

## Wire policy

Require manifest, research, script, character-bible, storyboard, metadata and
quality-report JSON objects, each with string schemaVersion 1.0. Dispatch
before validating fields. A well-formed unknown version, explicit unnegotiated
packageVersion or unknown type produces REVIEW and suppresses dependent
checks. Invalid critical shapes and absent mandatory fields are errors.
Additive fields are bounded by JSON budgets, ignored with a warning, and
never forwarded. Shadow aliases, nulls for known fields and numeric booleans
are rejected. Unknown metadata cannot supply a missing field. The report
uses a separate schemaVersion 1.0. No packageId or packageVersion is inferred.

Accept both creative-package and creative-package-v1 with status complete.
Preserve string or integer ages, list or string palettes, accessories and
invariants, optional paired image dimensions, textual or structured framing,
and seconds expressed as integers or finite decimals. Structured timing
requires a target and either provisional/description, status/note or
status/profileId/wordsPerMinute. Textual timing remains opaque. Recognize
optional approvedAsset, attempts, newPrompt and rejectedSha256, and distinguish
list references from digest/path and path/path replacement evidence. Combine
these traits without selecting a handler by episode, origin or timestamp.

Require the same episode ID at the root and across documents, matching titles,
unique identifiers in their respective scopes and consecutive order from one.
Compare script narrative with a single space between unmodified segments.
For one-to-one ordered links compare every excerpt. Multiple valid links
require review. Missing and duplicate links within one scene are errors.
Check all local images, characters, catalogs and scene projections. An
approved image must match the quality record and no rejected hash can be
included. Repeated regenerations are allowed. Reconcile generated count
with approvals plus regenerations. Report geometry differences beyond 0.01
in the producer's reported units as warnings. Compare duration sums and
structured targets to the script with absolute tolerance 0.01 seconds using
Decimal on the string representation of parsed values.

The historical external form is an ASCII source label followed by the literal
`, referencia externa de producción`. Record its ID and digest as UNAVAILABLE,
issue REVIEW and never dereference the source. Missing local paths, unknown
catalog IDs, conflicting catalogs and mismatched local digests are errors.
Unused entries are informational. No workflow is inferred from this marker.

## Safety and limits

Use a narrow classic ZIP dialect. Validate the bounded end record, central
directory and local layout before member access. Reject unsupported flags,
multi-volume and ZIP64 layouts, extra fields, descriptors, links, special
objects, encryption, unsafe or duplicate names, gaps and overlaps. Names
must use one portable ASCII root, simple JSON basenames or images/*.png
with safe basenames. Compare NFC and case-folded names before access.
Check compressed and expanded lengths, raw DEFLATE termination, streaming
bounds and CRC independently. A nested ZIP cannot be a recognized member.
Reject symlinked source paths. A change in size or modification metadata
during the read is an error. Keep inputs stable. This is not a filesystem
snapshot or isolation against a malicious concurrent writer.

| Configurable budget | Default |
| --- | --- |
| Source bytes and total expanded bytes | 128 MiB each |
| Central directory and entry count | 64 KiB and 128 |
| Per-entry expansion | 100:1 |
| JSON member and aggregate JSON | 2 MiB and 8 MiB |
| PNG member | 16 MiB |
| JSON depth and structural token budget per document | 48 and 50,000 |
| Image axis and pixel count | 8192 and 16,000,000 |
| FFmpeg timeout | 10 seconds per image |

Reject invalid UTF-8, unmatched surrogates, duplicate keys, non-standard
constants, non-finite floats and integer literals longer than 20 characters.
The structural budget counts object and array openings, commas and colons
outside strings. Diagnostics include safe field locations and identifiers,
never raw input, URLs, prompts or decoder stderr. Resource checks bound
ordinary local execution. They do not provide an OS sandbox.

Inspection checks PNG signature, IHDR, its CRC, legal depth/color combinations,
compression, filtering, interlace and geometry. Full validation also checks
chunk layout and CRCs, bounded IDAT expansion against filtered scanline sizes
including Adam7, and requires FFmpeg to decode a frame. The supported static
subset excludes animation and unrecognized chunks, including compressed
ancillary profiles. FFmpeg receives a fixed argument vector, only pipe input,
a PNG decoder, one thread, 128 MiB per allocation, discarded output and a
deadline. This allocation bound is not a global process memory limit.
Decoder launch failures and timeouts require review. Corrupt data or decoder
rejection fails validation.

Compare cover scale and crop against VisualProfile. For the default 1080 × 1920
target the minima are 864 × 1536 and maxima 1.25 scale, 0.01 relative aspect
deviation and 0.01 crop. Profile deviations and identical image bytes warn.
The approximate word count uses only narrative text. Compare with the declared
count and a planning reference of 90 WPM ±10%, rounded half up. Differences
warn. No measured audio duration, protagonist or artistic approval is inferred.
Scene count, running time and orientation are data, independent of these defaults.

## Identity and reporting

Archive SHA-256 covers every source byte. Manifest coverage requires all
payload paths exactly once and excludes manifest.json itself. The separate
member fingerprint includes the actual manifest bytes. Compute lowercase
SHA-256 over UTF-8 JSON of the following form.

```text
["creative-members-v1",[["relative/path","lowercase-sha256"],...]]
```

Sort paths lexicographically relative to the single root, with compact
separators, no BOM or final newline. Ignore entry order, compression, ZIP
metadata and the root prefix. Preserve member bytes including whitespace.
Withhold the fingerprint on unsafe reads, failed document checks, missing
images, catalog digest mismatch or failed manifest coverage. A fingerprint
can exist on a review or semantic failure if byte integrity was checked.
It neither authenticates the producer nor represents a future normalized identity.

Reports separate PASS, FAIL, NOT_RUN, UNAVAILABLE and NOT_APPLICABLE.
NOT_RUN includes skipped decoding or unmet prerequisites. UNAVAILABLE covers
unverifiable references, unsupported versions and incomplete requested decoding.
NOT_APPLICABLE includes manifest self-coverage. ERROR takes precedence and
means INVALID (exit 1). Otherwise REVIEW gives exit 3. WARNING and INFO are
retained on VALID (exit 0). CLI usage errors return 2. For inspect, exit 0
applies only to header depth. Validation always requests full decoding.
Results omit timing and random IDs. Store benchmark observations separately.
