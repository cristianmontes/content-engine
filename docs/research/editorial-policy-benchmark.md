# Editorial policy benchmark — Phase 5.1.E.3.B

Measured with the CLI on 14 Creative Studio inbox ZIPs matching
`*-creative-package-v1.zip`. Each ran with the mythology-cinematic-v1 profile
and mythology-shorts-v1 policy, then with the three equivalent explicit
arguments in place of the policy. Both invocations included full FFmpeg
validation. All reports matched after excluding the editorial provenance
object alone, including findings and every available normalized digest.
All archive digests matched before and after the runs.

Policy SHA-256 is `2ef56dafdbd2befe9dce33ac896d2d69e582c4846fee53346228be92743a7d8e`.
All three origins were policy. Every package had zero missing fields,
zero conflicts and zero errors. The only review code was
REFERENCE_EXTERNAL_UNVERIFIED on three Prometheus references.

The policy run measured 13 READY, 1 REVIEW, 0 BLOCKED and
0 invalid inputs with zero unexpected failures. It decoded
168 images and counted 1,267 words.
Wall time including CLI startup was 43.966 s total, 3.140 s mean,
2.830 s minimum and 4.438 s maximum. The separate manual comparison
took 42.947 s. These local measurements are illustrative.

| Episode | Validation | Plan | Words | Segments | Scenes | Characters | Verified artifacts | External | Policy seconds |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| apollo-daphne | VALID | READY | 84 | 12 | 12 | 3 | 19 | 0 | 4.438 |
| arachne | VALID | READY | 86 | 12 | 12 | 3 | 19 | 0 | 3.004 |
| birth-aphrodite | VALID | READY | 97 | 12 | 12 | 2 | 19 | 0 | 2.946 |
| birth-athena | VALID | READY | 81 | 12 | 12 | 4 | 19 | 0 | 2.979 |
| icarus | VALID | READY | 94 | 12 | 12 | 2 | 19 | 0 | 2.832 |
| king-midas | VALID | READY | 97 | 12 | 12 | 3 | 19 | 0 | 2.894 |
| narcissus | VALID | READY | 83 | 12 | 12 | 2 | 19 | 0 | 3.076 |
| orpheus-eurydice | VALID | READY | 92 | 12 | 12 | 5 | 19 | 0 | 2.83 |
| pandora | VALID | READY | 94 | 12 | 12 | 2 | 19 | 0 | 3.24 |
| perseus-medusa | VALID | READY | 90 | 12 | 12 | 4 | 19 | 0 | 3.006 |
| poseidon-athena | VALID | READY | 88 | 12 | 12 | 4 | 19 | 0 | 3.516 |
| prometheus | REVIEW | REVIEW | 97 | 12 | 12 | 8 | 19 | 3 | 3.252 |
| sisyphus | VALID | READY | 95 | 12 | 12 | 6 | 19 | 0 | 2.92 |
| theseus-minotaur | VALID | READY | 89 | 12 | 12 | 3 | 19 | 0 | 3.035 |

## SHA-256 identities

| Episode | Archive | Normalized episode |
| --- | --- | --- |
| apollo-daphne | `b674cc7c9ce9e9374463f7fec6a5b776a30bac2d750c9a87e7e9580148c36cda` | `c7e29a8f77ef9fba9d2135f603e3aa69096f5e5752fd5bdad6b40284dbc9d20e` |
| arachne | `300a330ee2efebb7ead41f96af59415537139c91239b1afd8fd72bcff95d4091` | `1775fa13820dc82eee1274cf648aac17e973260210322432c57dca222cdb7249` |
| birth-aphrodite | `8a2e84d1daafd132b90d70254dea6eef75d9d2c4f0ac9aeb12f726d983de1748` | `f62f92ba07c9235aedc1c61bb74e520d5e0b86f1a753c2a89d1655ce7b125ce7` |
| birth-athena | `14c54808d6c342ee4eb88975d881ee832f3a96ffcde840105ebe1eb8dbdccf55` | `81009974e7541d75e8e7c6095583fd7d4845d30c151ba94d6b60e18cfe18548b` |
| icarus | `bae66e22f958dcb520b0bef44402302ac08abfa5064f998c9168bc15d2fe37db` | `090bd89e633912f4757d7aa0cadd79d23ab0cd91bee19bc57c00802d1af48aa5` |
| king-midas | `c6bd627e81bab3b83eaf919c28be9533523620cd064343a202a47f3475e759e4` | `ea4b2181235c23d081e84bcea2c225f809cf339d6b32645667f018a4aa1f1f08` |
| narcissus | `67be27d338f697362e670353e0f57489744ee3041ffc142418bca1a2e3cb357b` | `97eecb9076ca19d59f85efd853862b123b6128d3b8ed1bfbb4fe4ce02d14daa5` |
| orpheus-eurydice | `58d2fc8804ba30599886e5f00cd6255ff0dff3c26d4e7c3ade548856b5fba5f9` | `c7fc8583d31a00c3d1d132642acab2a4bf7dd9120337ed28fdbf3f9f155adb35` |
| pandora | `120fe544ed64aae389d53646cec20df43f8bd599ea2790efcdc346362d347785` | `5a1f7ae1a3414b51bb8a93ff27e648b20b09a53c1abae3544fb4703f4c5914f7` |
| perseus-medusa | `6ec8af7248ffb295de2e9ab35c1c96aaa5212006c86d0fcf917f986118e38ff0` | `6e0916bbe507313599a36d58c5317e62b5abbbfa7a4b3899f7ed15b1938d79a9` |
| poseidon-athena | `c976b7de8d5888b5721eb156cfdba48ab77109964286ff7eab7b40955fb946f1` | `f19a5f29fa46c88f2b0e25260257356c821526d6d2d638aecb1594b53661b08f` |
| prometheus | `bf475b44de706e80ed29cb15a3d1f63a2a9c63be27a227e8ef4479fad40e3963` | `null` |
| sisyphus | `3c6ac76f3240539259fdf5cfe030ba31fb8f1a9ea2cee91c611dc1adb572c504` | `3a431c5f4e251d1f6e5b8f77ad20467240815811c7a5854affc06af43b0ea2d5` |
| theseus-minotaur | `ecee1b5597baa32cffd7cfea2fc3200981cfc40f13fca2ffca3d72759c66b695` | `ea9c44f24fa2db4f53543841ded218c5e711a537f86610bd1ca6d4e8a6ae83b9` |
