# Batch discovery and read-only preparation benchmark

## A. Decoder unavailable — degraded execution

Phase 5.1.F.2.C, 2026-12-28. Local Python 3.12.3, Pydantic 2.14.4,
Content Engine 0.1.0 on Linux under WSL2. Tested the working tree based
on `cbbddbb`. All 14 sources matched the [F.1 audit](creative-package-batch-compatibility.md).
The two dry-runs returned identical canonical reports. **No package received
a fresh READY plan in this restricted benchmark.**

### Method and scope

From the repository, with sibling directories under a common parent,
run the following commands. The benchmark restricted PATH for these
subprocesses to the virtual environment bin directory, verified to contain
no FFmpeg. The normal environment passed doctor. This isolates the
no-media-processing requirement without changing the planner, simulating
decoder success or substituting historical validation. The existing decoder
lookup failed as expected. No FFmpeg binary processed these inputs.

```bash
studio="$HOME/workspace/creative-studio"
root="$HOME/workspace/content-engine-integration/phase-5.1-f-2-c/workspaces"
PATH="$PWD/.venv/bin" content-engine batch inspect --studio "$studio" --json
PATH="$PWD/.venv/bin" content-engine batch prepare --studio "$studio" \
  --root "$root" --profile examples/profiles/mythology-cinematic-v1.json \
  --policy examples/policies/mythology-shorts-v1.json --dry-run --json
```

Repeat prepare unchanged. The harness captured stdout outside both trees,
validated each temporary document with `content-engine validate batch-report`,
checked canonical reserialization and removed the temporary reports.
Wall time uses a monotonic counter around each CLI process including startup
and capture. GNU time supplied peak RSS. Hash comparisons, contract validation
and text analysis are separate from timings.

| Invocation | Seconds | Peak RSS KiB | Operation exit | JSON validation exit |
| --- | ---: | ---: | ---: | ---: |
| Inspect | 6.231 | 53548 | 3 | 0 |
| Prepare dry-run 1 | 9.433 | 57040 | 3 | 0 |
| Prepare dry-run 2 | 10.174 | 57152 | 3 | 0 |

Both preparation reports had SHA-256
`ed4bbec0ded9796ce0aeabe56c28a76a51d3acc9cf4662059fe4895921936d8b`.
The entire JSON byte sequences matched without removing any fields.
Each invocation covered 14 inputs and 14 distinct episode IDs. Inspection
completed 13 rows with one review. Each preparation reported 14 reviews.
All remaining counters were zero in each report, including eligible,
verified workspaces, candidates, planned, waiting, invalid, blocked,
conflicts and failures. Header inspection cannot confer eligibility.

### Observations

All 168 PNGs reached the decoder boundary during each simulation. Each
episode received 12 IMAGE_DECODER_UNAVAILABLE and one VERIFICATION_INCOMPLETE.
The additional findings below appeared in all three reports. I denotes
CATALOG_UNUSED at INFO severity. R denotes REFERENCE_EXTERNAL_UNVERIFIED
for C1B-1, C1B-2 and C1B-3. There were no other findings.

| Mapped episode | Inspect | Both dry-runs | Additional findings | Words | Code points |
| --- | --- | --- | --- | ---: | ---: |
| apollo-daphne | COMPLETED | REVIEW | I | 84 | 484 |
| arachne | COMPLETED | REVIEW | I | 86 | 522 |
| birth-aphrodite | COMPLETED | REVIEW | — | 97 | 543 |
| birth-athena | COMPLETED | REVIEW | I | 81 | 468 |
| icarus | COMPLETED | REVIEW | — | 94 | 519 |
| king-midas | COMPLETED | REVIEW | — | 97 | 548 |
| narcissus | COMPLETED | REVIEW | I | 83 | 545 |
| orpheus-eurydice | COMPLETED | REVIEW | — | 92 | 520 |
| pandora | COMPLETED | REVIEW | — | 94 | 564 |
| perseus-medusa | COMPLETED | REVIEW | — | 90 | 529 |
| poseidon-athena | COMPLETED | REVIEW | — | 88 | 523 |
| prometheus | REVIEW | REVIEW | R | 97 | 536 |
| sisyphus | COMPLETED | REVIEW | — | 95 | 540 |
| theseus-minotaur | COMPLETED | REVIEW | I | 89 | 531 |

An independent header pass checked archive digests against the report
and counted image entries. For text measurement only, the harness applied
the existing script normalization, narrative_text and count_words to each
parsed source. All scripts total 1,267 words and 7,372 code points.
The 13 historically eligible scripts total 1,170 words and 6,836 code points.
No text was exported. The prior audit completed PNG decoding, yielding
13 eligible plans and one review. The decoder restriction accounts for
the 13 additional reviews. The three unresolved references still prevent
Prometheus eligibility independently. Exit 3 signals review, with no
operational or contract validation failure.

### Archive integrity

Independent SHA-256 reads and sizes matched the CLI digests and historical
inventory. Total ZIP bytes were 454,322,458.

| Filename | Bytes | SHA-256 |
| --- | ---: | --- |
| `apollo-daphne-creative-package-v1.zip` | 34881545 | `b674cc7c9ce9e9374463f7fec6a5b776a30bac2d750c9a87e7e9580148c36cda` |
| `arachne-creative-package-v1.zip` | 34441110 | `300a330ee2efebb7ead41f96af59415537139c91239b1afd8fd72bcff95d4091` |
| `birth-aphrodite-creative-package-v1.zip` | 30891561 | `8a2e84d1daafd132b90d70254dea6eef75d9d2c4f0ac9aeb12f726d983de1748` |
| `birth-athena-creative-package-v1.zip` | 34329070 | `14c54808d6c342ee4eb88975d881ee832f3a96ffcde840105ebe1eb8dbdccf55` |
| `icarus-creative-package-v1.zip` | 31730659 | `bae66e22f958dcb520b0bef44402302ac08abfa5064f998c9168bc15d2fe37db` |
| `king-midas-creative-package-v1.zip` | 33473117 | `c6bd627e81bab3b83eaf919c28be9533523620cd064343a202a47f3475e759e4` |
| `narcissus-creative-package-v1.zip` | 33634616 | `67be27d338f697362e670353e0f57489744ee3041ffc142418bca1a2e3cb357b` |
| `orpheus-eurydice-creative-package-v1.zip` | 28598919 | `58d2fc8804ba30599886e5f00cd6255ff0dff3c26d4e7c3ade548856b5fba5f9` |
| `pandora-creative-package-v1.zip` | 31013554 | `120fe544ed64aae389d53646cec20df43f8bd599ea2790efcdc346362d347785` |
| `perseus-medusa-creative-package-v1.zip` | 30007448 | `6ec8af7248ffb295de2e9ab35c1c96aaa5212006c86d0fcf917f986118e38ff0` |
| `poseidon-athena-creative-package-v1.zip` | 33855301 | `c976b7de8d5888b5721eb156cfdba48ab77109964286ff7eab7b40955fb946f1` |
| `prometheus-creative-package-v1.zip` | 33750824 | `bf475b44de706e80ed29cb15a3d1f63a2a9c63be27a227e8ef4479fad40e3963` |
| `sisyphus-creative-package-v1.zip` | 30648000 | `3c6ac76f3240539259fdf5cfe030ba31fb8f1a9ea2cee91c611dc1adb572c504` |
| `theseus-minotaur-creative-package-v1.zip` | 33066734 | `ecee1b5597baa32cffd7cfea2fc3200981cfc40f13fca2ffca3d72759c66b695` |

The 19 tracked entries were the studio and inbox directories, 14 ZIPs,
the integration parent, profile and policy. Before the first invocation,
after each command and after text analysis the snapshots matched on path,
mode, device, inode, link count, owner, group, size, mtime and ctime plus
regular file digests. Access times were excluded. The F.2.C target and its
phase parent stayed absent. No previous integration workspace was used.
These checks cover the listed entries and cannot detect every transient
event or qualify production mounts.

Each run performs independent validation with no persistent cache. Full
PNG decoding latency, real eligible destination comparisons and throughput
with an enabled decoder remain unmeasured here. Synthetic tests exercise
positive planning, duplicate handling and existing workspace verification.
The benchmark provides no transaction, export or audio readiness evidence.

## B. Decoder available — full PNG validation

Phase 5.1.F.2.C.1, 2026-12-28. The same working tree based on `cbbddbb`
and the same 14 ZIPs yielded **13 PLANNED and one REVIEW** in both full
previews. The [F.1 reference](creative-package-batch-compatibility.md)
agrees on every eligibility decision and eligible narrative total.
Prometheus passed all 12 image decodes but still lacks external evidence
for C1B-1, C1B-2 and C1B-3.

### Execution and positive decoder evidence

Use the same studio, absent target, profile and policy as A. Activate the
existing Python 3.12.3 environment with the normal PATH. The installed CLI
and doctor resolved FFmpeg and FFprobe 6.1.1-3ubuntu5. Each monitored CLI
process resolved FFmpeg to the system executable. The commands below show
the unmodified application arguments.

```bash
content-engine batch inspect --studio "$studio" --json
content-engine batch prepare --studio "$studio" \
  --root "$root" --profile examples/profiles/mythology-cinematic-v1.json \
  --policy examples/policies/mythology-shorts-v1.json --dry-run --json
```

Run prepare twice in separate processes, then once each with
`--episode icarus` and `--episode prometheus`. Repeat the full evaluation
without `--json` for human output. Omitting `--dry-run` was also tested.
That invocation stopped with usage error 2, empty stdout and no decoder calls.

A temporary external Python startup module used local `sys.monitoring`
return events on `subprocess.run`, the [PNG decoder](../../src/content_engine/creative_packages/images.py)
and [internal planner](../../src/content_engine/creative_packages/planning.py).
It observed FFmpeg return codes, each post-decode image state and the
verified image count and script statistics of each returned plan. It
neither replaced functions nor changed decoder arguments, input bytes,
return values or PATH. Each full preparation, including human output,
produced 168 FFmpeg returns of zero and 168 image PASS states. Both JSON
runs showed 12 verified images per plan, including the plan under review.
The existing decoder requires one nonempty frame, with errors fatal and
output discarded through the null muxer. No production media was written.

### Measured invocations

Timing covers process startup, observation and stdout capture. GNU time
measured peak resident set size in KiB, not simultaneous process-tree
memory. Validation and independent filesystem checks were outside the
timed interval. A dash means no JSON report was expected.

| Invocation | Seconds | Peak KiB | FFmpeg calls / PASS | Operation exit | JSON validation exit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Inspect | 4.674 | 53784 | 0 / 0 | 3 | 0 |
| Prepare JSON 1 | 37.443 | 58804 | 168 / 168 | 3 | 0 |
| Prepare JSON 2 | 37.421 | 59012 | 168 / 168 | 3 | 0 |
| Icarus JSON | 9.971 | 58032 | 12 / 12 | 0 | 0 |
| Prometheus JSON | 7.704 | 57900 | 12 / 12 | 3 | 0 |
| Prepare human | 38.360 | 58760 | 168 / 168 | 3 | — |
| Missing dry-run flag | 0.414 | 43784 | 0 / 0 | 2 | — |

All five JSON outputs contained a single canonical BatchReport with empty
stderr. Each passed `content-engine validate batch-report` independently.
The complete preparation documents were byte-identical (13,954 bytes).
All human episode paths, mapped IDs, outcomes, counters, overall result
and exit code agreed with the full JSON report.

| JSON stdout | SHA-256 over exact bytes |
| --- | --- |
| Inspect | `dffd2c1ba8e1ed9cce9258caf70e64e6ebce964dbbef4283ddcb5d28dfb055d0` |
| Prepare 1 and 2 | `13a447a6d78a331fb051d2a402982c8e7337eebc032768eb52b1fe7459ab97f1` |
| Icarus | `c36c4e14964fc93fa1746012b4319390f29d57110fe908bf8ffb228c473a28ef` |
| Prometheus | `64ed4cd4acc4b327884f67e1c0f14c9be536a60f09146635ef35b0daa9b3be42` |

### Outcomes and narrative measurements

Inspection repeated A's 13 completed checks and one review with zero
eligibility claims. Both full previews had 14 inputs, 14 distinct IDs,
13 eligible, 13 planned and one review. Completed mutations, verified
workspaces, candidates, waiting, invalid, blocked, conflicts and failures
were all zero. The filtered reports retained one input and one episode
each. Icarus was eligible and planned. Prometheus required review.
Filters still read the complete inventory to detect identity collisions.

For each returned normalized plan the observer used
`ScriptDocument.narrative_text()`, `count_words`, the Unicode string length
and the length after exact UTF-8 encoding. It matched the plan's archive
digest to the corresponding report row and independent ZIP hash. Both full
runs produced the totals below. I denotes one CATALOG_UNUSED information
finding. R denotes the three REFERENCE_EXTERNAL_UNVERIFIED review findings.
No other codes occurred. The last row excludes Prometheus.

| Episode | Plan | Both previews | Verified PNGs | Findings | Words | Code points | Bytes |
| --- | --- | --- | ---: | --- | ---: | ---: | ---: |
| apollo-daphne | READY | PLANNED | 12 | I | 84 | 484 | 496 |
| arachne | READY | PLANNED | 12 | I | 86 | 522 | 544 |
| birth-aphrodite | READY | PLANNED | 12 | — | 97 | 543 | 559 |
| birth-athena | READY | PLANNED | 12 | I | 81 | 468 | 487 |
| icarus | READY | PLANNED | 12 | — | 94 | 519 | 544 |
| king-midas | READY | PLANNED | 12 | — | 97 | 548 | 570 |
| narcissus | READY | PLANNED | 12 | I | 83 | 545 | 562 |
| orpheus-eurydice | READY | PLANNED | 12 | — | 92 | 520 | 542 |
| pandora | READY | PLANNED | 12 | — | 94 | 564 | 582 |
| perseus-medusa | READY | PLANNED | 12 | — | 90 | 529 | 544 |
| poseidon-athena | READY | PLANNED | 12 | — | 88 | 523 | 541 |
| prometheus | REVIEW | REVIEW | 12 | R | 97 | 536 | 559 |
| sisyphus | READY | PLANNED | 12 | — | 95 | 540 | 562 |
| theseus-minotaur | READY | PLANNED | 12 | I | 89 | 531 | 545 |
| Eligible total | 13 | 13 | 156 | 5 I | 1170 | 6836 | 7078 |

### Integrity and interpretation

The [archive inventory in A](#archive-integrity) applies unchanged to B.
All 454,322,458 ZIP bytes were covered by independent hash comparisons.
The same 19 entries and metadata fields as A, excluding access time, were
checked before the benchmark and after each of the seven commands. Top-level
studio and integration parent membership was also compared. No differences
appeared. The F.2.C target and its parent remained absent. No existing
integration workspace or audio directory contents were inspected.
Temporary reports and instrumentation were removed outside the repository.

| Configuration | SHA-256 |
| --- | --- |
| Profile | `3f6819798c23407b0156c4d23e595f3af091519ce773c8dcce9e1c61e370ca46` |
| Policy | `3a939c21e35e576f8c106d0a4c2e2cd140165993174d23d53ecda41221daeddc` |

The two scenarios both returned 3, but for different reasons. B removed
the 168 decoder-unavailable and 14 incomplete-verification findings from A.
Only the external references still require review. These observations
establish read-only planning on this sample. They do not qualify
transactional execution, workspace mounts, publication or audio readiness.

### Separate pre-commit observations on disposable inputs

These probes used synthetic ZIPs outside both production roots. No import
was executed. They expose limits of the preview independently of the
successful real inventory measurements. All implementation changes are
deferred for separate review.

**F-07 (MAJOR) — inconsistent workspace configuration checks.**
[Batch configuration](../../src/content_engine/batch_service.py) lines 74–94
checks lexical containment before opening the root and treats absence as
acceptable. On Linux an absent destination inside the studio gave
ROOT_OVERLAP with a single leading slash but PLANNED and exit 0 when the
same absolute path began with two slashes. The existing read-only
[importer guard](../../src/content_engine/creative_packages/importer.py)
at lines 455–492 rejected that canonical overlap and also rejected a
non-sticky world-writable ancestor accepted by the preview. A profile
inside the workspace root likewise yielded PLANNED despite the importer's
configuration exclusion. The preview can therefore recommend an invalid
target. Share a non-mutating check of normalized roots, existing ancestor
identities and trust, and configuration locations. Allow legitimately
absent preview parents. Test both spellings, trusted and unsafe ancestors,
nested profile and policy files, and absent independent targets. Assert
that rejected configurations yield a global error without creating files.

**F-08 (MINOR) — pending evidence can be missed during absence checks.**
[Destination evaluation](../../src/content_engine/batch_service.py) lines
183–211 rechecks pending intent for existing verified workspaces but returns
immediately on a missing episode. A controlled synthetic marker appeared
after the first negative pending lookup and before the destination lookup.
That invocation returned MISSING and PLANNED with exit 0. A second scan
returned PENDING and FAILED with exit 1. Recheck the marker and root
binding before projecting absence. Exercise that interleaving and stable
absence in regression tests. A read-only observation can still age after
the last check, so F.3 must make its own locked decision.

**F-09 (OBSERVATION) — inventory memory scales with parsed metadata.**
[Collection and grouping](../../src/content_engine/batch_service.py) lines
60–65 and 379–403 retain every typed snapshot until projection, including
unselected inputs. Image payloads are released, but the measured 14 ZIPs
do not bound metadata usage on larger inventories. Before scaling, measure
peak RSS with increasing synthetic inventory sizes and large valid JSON
members. If warranted, retain compact per-input evidence while preserving
duplicate visibility, deterministic selection and single-pass decoding.

## C. Corrective acceptance after F-07 and F-08

Phase 5.1.F.2.C.2, 2026-12-28. The corrected working tree on `cbbddbb`
passed 555 tests (528 before corrections). The four JSON preparations
below repeated B's commands, inputs, decoder monitoring and timing method
in independent processes. Each emitted one canonical report, empty stderr
and a successful independent `content-engine validate batch-report` result.

| Preparation | Seconds | Peak KiB | PNG PASS / calls | Exit | Validation exit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full 1 | 43.756 | 58884 | 168 / 168 | 3 | 0 |
| Full 2 | 37.819 | 58928 | 168 / 168 | 3 | 0 |
| Icarus | 8.057 | 57792 | 12 / 12 | 0 | 0 |
| Prometheus | 8.336 | 57860 | 12 / 12 | 3 | 0 |

Both full reports were byte-identical (13,954 bytes) and matched B's
SHA-256 `13a447a6d78a331fb051d2a402982c8e7337eebc032768eb52b1fe7459ab97f1`.
Each found 14 episodes in 14 ZIPs, 13 PLANNED, one REVIEW and zero INVALID,
FAILED, BLOCKED or CONFLICT. Eligible totals remained 1,170 words, 6,836
Unicode characters and 7,078 canonical UTF-8 bytes. Both filtered hashes
also matched B. Icarus was PLANNED. Prometheus remained in REVIEW for
unverified references C1B-1, C1B-2 and C1B-3.

Mean full runtime rose from 37.432 to 40.788 seconds (+9.0%). Maximum
full peak RSS went from 59,012 to 58,928 KiB. With two samples and a
5.937-second spread, the measurements cannot isolate the cost of the fix.

All ZIP sizes and hashes matched A. After each run the initial 19 entries
(Studio, inbox, ZIPs, integration base, profile and policy) retained their
identities, modes, ownership, link counts, sizes, mtime, ctime and regular
file hashes. Directory listings were unchanged. Access times were excluded.
The destination and its immediate parent stayed absent.

**F-07 and F-08 closed for this scope.** The real run exercises absent
parents. The [architecture notes](../architecture.md#workspace-checks-in-phase-51f2c2)
describe the shared boundary and repeated absence checks. Nineteen synthetic
configuration cases exercised preview and import, and eight controlled
observations exercised marker and directory changes without recovery or
cleanup. Stable results can age after the final read. These measurements
qualify read-only behavior on this inventory only. **F-09 remains open**
pending progressive synthetic inventory and metadata benchmarks.
