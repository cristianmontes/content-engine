# Icarus transactional import benchmark — Phase 5.1.E.4.C

**All 12 acceptance cases passed on 2026-12-22.** The committed CLI published
Icarus once in an isolated workspace. Two equivalent requests reused it.
Prometheus remained under review. This run qualifies the integration mount
only. The production filesystem still requires separate qualification.

## Environment and scope

Content Engine 0.1.0 at `ad15589` ran on Ubuntu 24.04.5 under WSL2 with
Python 3.12.3, FFmpeg and FFprobe 6.1.1-3ubuntu5. The CLI used the committed
[profile](../../examples/profiles/mythology-cinematic-v1.json) and
[policy](../../examples/policies/mythology-shorts-v1.json). Every import
specified the Creative Studio transport directory via `--transport-root`.
The run kept `workspaces/` and `reports/` as siblings outside transport
and the repository. Only these two real packages entered validation.

| Creative Studio package | ZIP bytes | JSON | PNG | Words | Segments | Scenes | Characters | Unresolved references |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Icarus | 31,730,659 | 7 | 12 | 94 | 12 | 12 | 2 | 0 |
| Prometheus | 33,750,824 | 7 | 12 | 97 | 12 | 12 | 8 | 3 |

The ext4 integration mount had 993,943,707,648 bytes available. With umask
`0022`, private directories had mode `0700` and episode files had mode
`0600`. A disposable directory on the same mount exercised hard links,
case sensitivity, file and directory sync, exclusive directory rename,
refusal to replace an occupied directory, and lock exclusion and release
across independent processes.

## Acceptance results

The run exercised [ADR 0007](../adr/0007-transactional-creative-package-import.md)
against the [acceptance criteria](transactional-import-failure-matrix.md#e4c-minimum-acceptance).

| Case | Result | Observation |
| --- | --- | --- |
| IT-01 | PASS | All required filesystem probes succeeded before publication. |
| IT-02 | PASS | Both ZIP sizes, SHA-256 values, CRCs, manifests and JSON inventories checked out. FFmpeg decoded 24 PNGs. |
| IT-03 | PASS | Icarus validated as `VALID` and planned as `READY` with `persisted=false`. No episode appeared. |
| IT-04 | PASS | First import returned `IMPORTED / PUBLISHED / VERIFIED`, recovery `NONE`, retryable false. |
| IT-05 | PASS | Storage and deep verification passed for all 22 registrations. All 19 originals matched byte for byte. |
| IT-06 | PASS | All 94 words and 12 ordered segments survived normalization. Only separators changed. |
| IT-07 | PASS | Exact repeat returned `ALREADY_IMPORTED / NOT_PUBLISHED / VERIFIED` without warnings or episode changes. |
| IT-08 | PASS | Equivalent explicit fields returned the same reuse outcome with `EDITORIAL_PROVENANCE_CHANGED`. |
| IT-09 | PASS | Changing only the policy objective produced a valid `READY` plan with a different normalized identity. Import returned `CONFLICT / NOT_PUBLISHED / VERIFIED` and `DESTINATION_CONFLICT`. |
| IT-10 | PASS | An explicit objective contradicting the original policy yielded `REVIEW` and `EDITORIAL_VALUE_CONFLICT` before destination inspection. |
| IT-11 | PASS | Prometheus validation, planning and import returned `REVIEW`. No normalized fingerprint or published workspace resulted. |
| IT-12 | PASS | Final deep verification passed. Only Icarus remained, with no pending marker or transaction residue. The stable `icarus.lock` was unlocked. |

Prometheus retained three `REFERENCE_EXTERNAL_UNVERIFIED` findings for
`C1B-1`, `C1B-2` and `C1B-3`. Their external production bytes were unavailable.
Both review cases and the destination conflict required `HUMAN_REVIEW`.

## Historical identity and preservation

Every measured SHA-256 below matched its historical reference. The ZIP
digests and Icarus normalized identity also match the
[editorial benchmark](editorial-policy-benchmark.md). The four fingerprint
rows and both narrative digests refer to Icarus.

| Evidence | Expected and observed SHA-256 |
| --- | --- |
| Icarus ZIP | `bae66e22f958dcb520b0bef44402302ac08abfa5064f998c9168bc15d2fe37db` |
| Prometheus ZIP | `bf475b44de706e80ed29cb15a3d1f63a2a9c63be27a227e8ef4479fad40e3963` |
| contentFingerprint | `a32765ade4ed1e11a78adba7e6bd4b89e0301036b44a541f8f587fa61dca3ea6` |
| normalizedFingerprint | `090bd89e633912f4757d7aa0cadd79d23ab0cd91bee19bc57c00802d1af48aa5` |
| profileFingerprint | `acd2c0bbc6256d8bb43ecdae59845146cef0adefde09e240ec6ae34856620a7e` |
| policyFingerprint | `2ef56dafdbd2befe9dce33ac896d2d69e582c4846fee53346228be92743a7d8e` |
| Original narrative | `418f185bbeaa8c4f1b4fad6b7bf7b2c578641e43c57cd87da8896731cc1a5bcd` |
| Internal narrative | `554bca9ed920643e6d921c27485bfbc397339f8709ae55d4eeb5d2038ca29e46` |

The original narrative joins segments with spaces. The stored script uses
two line feeds between segments. Replacing just those separators reproduced
the original Spanish text exactly, including accents and punctuation
(`SEPARATORS_ONLY`). Each scene mapped to one segment and one image.
Character links agreed in both directions. Suggested scene durations
totalled 60 seconds, the editorial target. Spoken duration was unmeasured.

| Registration order | IDs | Stored evidence |
| --- | --- | --- |
| 1 | `character-bible` | Original character document |
| 2–13 | `scene-01` through `scene-12` | Original PNGs, each decoded again at 941 × 1672 pixels |
| 14–19 | `source-manifest`, `metadata`, `quality-report`, `research`, `script`, `storyboard` | Remaining original JSON documents |
| 20–22 | `import-policy`, `import-script`, `import-receipt` | Canonical policy, normalized script and immutable receipt |

The four root files (`workspace.json`, `brief.json`, `profile.json` and
`manifest.json`) bring the episode to 26 files. Independent checks compared
each original against its ZIP member by path, size, SHA-256 and exact bytes.
The receipt bound the workspace metadata and ordered prefix of 21 earlier
registrations. The ZIP remained outside the episode.

The manual request supplied the policy's exact audience, objective and
format. Incoming origins were `explicit` with null policy ID and digest.
Stored origins remained `policy` with the original policy ID and digest.
Across reuse, conflicts and the Prometheus review, episode inventories
matched the first publication, including hashes, sizes, permissions, inodes
and modification times. The receipt, policy and manifest stayed byte-identical.
Transport metadata and checksums of all 14 inbox ZIPs remained unchanged.

## Performance and storage

One observation per operation. Exit 3 indicates review and exit 4 indicates
a destination conflict. All 13 commands emitted empty stderr.

| Operation | Exit | Wall (s) | User CPU (s) | System CPU (s) | Max RSS (KiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| icarus-validation | 0 | 3.0854 | 2.30 | 0.45 | 57,840 |
| prometheus-validation | 3 | 3.1808 | 2.44 | 0.47 | 57,796 |
| icarus-plan | 0 | 3.0726 | 2.34 | 0.38 | 57,932 |
| icarus-import-first | 0 | 4.7033 | 3.44 | 0.57 | 57,844 |
| icarus-workspace-verify | 0 | 0.6637 | 0.59 | 0.09 | 43,032 |
| icarus-import-repeat | 0 | 5.2299 | 4.11 | 0.94 | 57,780 |
| icarus-import-manual | 0 | 3.6997 | 2.79 | 0.56 | 57,884 |
| icarus-alternative-plan | 0 | 3.1783 | 2.46 | 0.42 | 57,868 |
| icarus-import-conflict | 4 | 3.6352 | 2.77 | 0.51 | 58,000 |
| icarus-editorial-conflict | 3 | 3.4999 | 2.65 | 0.45 | 57,868 |
| prometheus-plan | 3 | 3.1813 | 2.45 | 0.45 | 57,912 |
| prometheus-import | 3 | 4.3908 | 3.55 | 0.72 | 57,928 |
| icarus-verify-final | 0 | 0.9172 | 0.77 | 0.15 | 42,936 |

Monotonic wall time summed to 42.438 s for the commands. The integration
took 128.119 s from preflight through audit, including coordination.
Independent member comparison and stored PNG decoding took 2.341 s.
GNU time recorded CPU and maximum individual RSS across the CLI and waited
children. Concurrent aggregate memory was unmeasured. The highest sampled
CLI-only high-water mark from procfs was 50,700 KiB.

| Storage measure | Bytes |
| --- | ---: |
| Preserved Icarus members | 32,424,935 |
| All episode files | 32,441,363 |
| Apparent episode size including directories | 32,470,035 |
| Allocated episode space | 32,526,336 |
| Allocated workspace root including controls | 32,538,624 |
| Peak sampled private transactions | 64,274,432 |
| Peak sampled workspace root | 66,301,952 |

Apparent sizes use `st_size` and allocation uses `st_blocks × 512`.
Disk and CLI memory samples approximately 20 ms apart can miss short peaks.
Extraction and sync costs were included in command times without separate
instrumentation. Exact reuse included fresh validation and deep verification.
Its elapsed time exceeded first import in this run. A single pair of
observations cannot establish typical latency or batch throughput.

## Limits and outstanding technical debt

The run assumed cooperative writers, trusted ownership and stable local
mounts. It did not exercise power loss or inject faults into real packages.
Neither observation below occurred naturally. Both remain non-blocking for
this isolated validation and **must be resolved before unattended batch
automation**.

- **F-01** — A lock release error after reuse with provenance warnings can
  prevent construction of a valid JSON failure result.
- **F-02** — A failed private directory creation can report
  `CLEANUP_PENDING` even when no directory was allocated.
