# Creative Package compatibility — Phase 5.1.F.1

Read-only inventory on 2026-12-27 at `645528b`. All 14 expected filenames,
mapped episode IDs and distinct ZIP hashes were present. No missing, extra,
duplicate or colliding inputs. All 14 archive digests, all 13 available
normalized fingerprints and the null result for Prometheus agree with the
[earlier identity table](editorial-policy-benchmark.md#sha-256-identities).

## Method and interpretation

For each sorted inbox ZIP the [public services](../../src/content_engine/creative_packages/__init__.py)
ran inspect_package (headers), validate_package (full FFmpeg) and plan_package
(a separate full validation with the committed
[profile](../../examples/profiles/mythology-cinematic-v1.json) and
[policy](../../examples/policies/mythology-shorts-v1.json)).
Every pass agreed with an independent archive SHA-256. One sequential
observation per service used a monotonic performance counter in one Python
process. Times exclude process startup and the separate integrity inventories.
Totals were 5.0723 s inspecting, 49.4602 s validating and 51.3799 s planning
(105.9124 s combined). The 168 distinct PNG members were decoded on both
full passes. This is an audit cost, not an import throughput estimate.

Each package had seven JSON documents at schema 1.0, 12 decoded PNGs,
12 segments and a 60 s editorial target. The table gives both inspection
and full validation status. All 14 resolved audience, objective and format
from policy with no conflicts or missing values (OK). No ERROR or WARNING
findings occurred. I denotes informational CATALOG_UNUSED only. R denotes
three REFERENCE_EXTERNAL_UNVERIFIED reviews on Prometheus (C1B-1, C1B-2,
C1B-3). They concern unavailable historical production bytes. No other
episode had external references. A dash means no findings.

## Results

| Episode ID | Variant | Inspect | Validate | Editorial | Plan | Words | Characters | UTF-8 bytes | External | Findings | Eligible |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| apollo-daphne | H | VALID | VALID | OK | READY | 84 | 484 | 496 | 0 | I | Yes |
| arachne | G | VALID | VALID | OK | READY | 86 | 522 | 544 | 0 | I | Yes |
| birth-aphrodite | B | VALID | VALID | OK | READY | 97 | 543 | 559 | 0 | — | Yes |
| birth-athena | G | VALID | VALID | OK | READY | 81 | 468 | 487 | 0 | I | Yes |
| icarus | F | VALID | VALID | OK | READY | 94 | 519 | 544 | 0 | — | Yes |
| king-midas | E | VALID | VALID | OK | READY | 97 | 548 | 570 | 0 | — | Yes |
| narcissus | G | VALID | VALID | OK | READY | 83 | 545 | 562 | 0 | I | Yes |
| orpheus-eurydice | C | VALID | VALID | OK | READY | 92 | 520 | 542 | 0 | — | Yes |
| pandora | E | VALID | VALID | OK | READY | 94 | 564 | 582 | 0 | — | Yes |
| perseus-medusa | D | VALID | VALID | OK | READY | 90 | 529 | 544 | 0 | — | Yes |
| poseidon-athena | A | VALID | VALID | OK | READY | 88 | 523 | 541 | 0 | — | Yes |
| prometheus | J | REVIEW | REVIEW | OK | REVIEW | 97 | 536 | 559 | 3 | R | No |
| sisyphus | I | VALID | VALID | OK | READY | 95 | 540 | 562 | 0 | — | Yes |
| theseus-minotaur | G | VALID | VALID | OK | READY | 89 | 531 | 545 | 0 | I | Yes |

Eligibility means a future attempt is possible under the audited inputs.
No import was attempted. A new full plan, storage qualification and locked
destination decision remain necessary. All plans reported persisted=false.
Prometheus provides measurable proposed text but no complete normalized
identity. Exclude it from export and cost totals until resolved.

## Detected variants

Letters group the exact variant flags returned by validation for this sample.
They have no contract meaning. The type flag records the package discriminator.
The filename suffix does not imply an independent producer revision.

- **A** — `accessories:list`, `age:integer`, `framing:text`, `regeneration:list`, `scenePalette:list`, `timing:description,provisional,target_duration_seconds`, `type:creative-package`.
- **B** — `accessories:list`, `age:integer`, `framing:text`, `scenePalette:list`, `timing:description,provisional,target_duration_seconds`, `type:creative-package`.
- **C** — `accessories:list`, `age:integer`, `framing:text`, `scenePalette:list`, `timing:profile_id,status,target_duration_seconds,words_per_minute`, `type:creative-package`.
- **D** — `accessories:list`, `age:integer`, `framing:text`, `scenePalette:list`, `timing:text`, `type:creative-package`.
- **E** — `accessories:text`, `age:integer`, `framing:text`, `quality:approvedAsset`, `quality:attempts`, `regeneration:list`, `scenePalette:list`, `timing:text`, `type:creative-package-v1`.
- **F** — `accessories:text`, `age:integer`, `framing:text`, `regeneration:list`, `scenePalette:list`, `timing:text`, `type:creative-package-v1`.
- **G** — `accessories:text`, `age:integer`, `framing:text`, `regeneration:text`, `scenePalette:list`, `timing:text`, `type:creative-package`.
- **H** — `accessories:text`, `age:integer`, `framing:text`, `scenePalette:list`, `timing:text`, `type:creative-package`.
- **I** — `accessories:text`, `age:integer`, `framing:text`, `scenePalette:text`, `timing:note,status,target_duration_seconds`, `type:creative-package`.
- **J** — `accessories:text`, `age:text`, `framing:object`, `manifest:dimensions`, `regeneration:text`, `scenePalette:text`, `timing:text`, `type:creative-package`, `references:external`.

## Archive identity and elapsed seconds

| Filename | ZIP bytes | SHA-256 | Inspect | Validate | Plan |
| --- | ---: | --- | ---: | ---: | ---: |
| `apollo-daphne-creative-package-v1.zip` | 34881545 | `b674cc7c9ce9e9374463f7fec6a5b776a30bac2d750c9a87e7e9580148c36cda` | 0.4542 | 3.4041 | 3.7381 |
| `arachne-creative-package-v1.zip` | 34441110 | `300a330ee2efebb7ead41f96af59415537139c91239b1afd8fd72bcff95d4091` | 0.3587 | 3.5457 | 3.2973 |
| `birth-aphrodite-creative-package-v1.zip` | 30891561 | `8a2e84d1daafd132b90d70254dea6eef75d9d2c4f0ac9aeb12f726d983de1748` | 0.3390 | 3.4031 | 4.2704 |
| `birth-athena-creative-package-v1.zip` | 34329070 | `14c54808d6c342ee4eb88975d881ee832f3a96ffcde840105ebe1eb8dbdccf55` | 0.3465 | 3.5321 | 3.9153 |
| `icarus-creative-package-v1.zip` | 31730659 | `bae66e22f958dcb520b0bef44402302ac08abfa5064f998c9168bc15d2fe37db` | 0.3235 | 3.4720 | 3.7789 |
| `king-midas-creative-package-v1.zip` | 33473117 | `c6bd627e81bab3b83eaf919c28be9533523620cd064343a202a47f3475e759e4` | 0.3542 | 3.7930 | 3.3433 |
| `narcissus-creative-package-v1.zip` | 33634616 | `67be27d338f697362e670353e0f57489744ee3041ffc142418bca1a2e3cb357b` | 0.3483 | 3.1890 | 3.4566 |
| `orpheus-eurydice-creative-package-v1.zip` | 28598919 | `58d2fc8804ba30599886e5f00cd6255ff0dff3c26d4e7c3ade548856b5fba5f9` | 0.2556 | 3.6708 | 2.8867 |
| `pandora-creative-package-v1.zip` | 31013554 | `120fe544ed64aae389d53646cec20df43f8bd599ea2790efcdc346362d347785` | 0.2291 | 3.0946 | 4.0780 |
| `perseus-medusa-creative-package-v1.zip` | 30007448 | `6ec8af7248ffb295de2e9ab35c1c96aaa5212006c86d0fcf917f986118e38ff0` | 0.3332 | 3.5992 | 3.6436 |
| `poseidon-athena-creative-package-v1.zip` | 33855301 | `c976b7de8d5888b5721eb156cfdba48ab77109964286ff7eab7b40955fb946f1` | 0.5882 | 3.7892 | 3.4672 |
| `prometheus-creative-package-v1.zip` | 33750824 | `bf475b44de706e80ed29cb15a3d1f63a2a9c63be27a227e8ef4479fad40e3963` | 0.3771 | 3.6754 | 3.9626 |
| `sisyphus-creative-package-v1.zip` | 30648000 | `3c6ac76f3240539259fdf5cfe030ba31fb8f1a9ea2cee91c611dc1adb572c504` | 0.3323 | 3.6584 | 3.9551 |
| `theseus-minotaur-creative-package-v1.zip` | 33066734 | `ecee1b5597baa32cffd7cfea2fc3200981cfc40f13fca2ffca3d72759c66b695` | 0.4324 | 3.6336 | 3.5868 |

## Text and planning assumptions

The [word counter](../../src/content_engine/script_generation/budget.py)
counts NFC alphanumeric runs with internal hyphens or apostrophes. Characters are Python Unicode code points in
the in-memory script's exact narrative_text(), including whitespace,
punctuation and both LF characters between segments. Byte counts use UTF-8
without a BOM or extra final newline. These are measurements of in-memory v1
export content. No export files were written.

| Scope | Episodes | ZIP bytes | Words | Characters | UTF-8 bytes | Target seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All | 14 | 454,322,458 | 1,267 | 7,372 | 7,637 | 840 |
| READY only | 13 | 420,571,634 | 1,170 | 6,836 | 7,078 | 780 |

Eligible text includes 1,300 whitespace characters, of which 286 are LF.
Assume one illustrative credit per exported character and round the combined
consumption up once. Remaining balances are illustrative. Actual billing
units, retries, formatting, terms and rights require separate evaluation.

| Consumption | Credits | Left from 30,000 | Left from 121,000 |
| --- | ---: | ---: | ---: |
| One generation | 6,836 | 23,164 | 114,164 |
| 20% extra | 8,204 | 21,796 | 112,796 |
| 50% extra | 10,254 | 19,746 | 110,746 |
| Two generations | 13,672 | 16,328 | 107,328 |

See the [audit](production-readiness-audit.md) for the script fidelity
checks and the [accepted design](external-narration-readiness-design.md)
for future delivery semantics.
