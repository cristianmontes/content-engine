# Content Engine

Content Engine will transform a creative brief into a validated episode package
consumable by Video Engine. Content preparation and audiovisual rendering have
separate ownership and repositories.

## Current status

The 0.1.0 CLI supports workspace storage, script planning and manual script
import. Phase 5.1.E.4.B adds single-package transactional import. Inspect, validate
and plan remain read-only. The [E.4.C integration benchmark](docs/research/icarus-transactional-import-benchmark.md)
verified Icarus import and reuse in isolation. Prometheus remained under review.
Phases F.3 and F.4 add [batch preparation and script export](#batch-preparation-and-script-export).
F.5 and F.6 add [manual narration intake](#manual-narration-intake).
E.8.C and E.8.D add [single-episode audio and timing](#audio-and-scene-timing).
E.8.E and E.8.F support an [isolated experimental render](#isolated-video-engine-render).
Production filesystem qualification is pending.

Supported Python: **>=3.12,<3.13** (initial environment: Python 3.12.3 on Ubuntu
under WSL2). FFmpeg and FFprobe must be on PATH for doctor to pass. Their versions
are reported; multimedia compatibility policies are not yet defined.

## Setup

Use the existing .venv. For a fresh checkout without one, create it first:

```bash
python3.12 -m venv .venv
```

Install runtime and development dependencies in editable mode:

```bash
.venv/bin/python -m pip install -e ".[dev]"
source .venv/bin/activate
```

No environment variables or credentials are required. [.env.example](.env.example)
is informational; the application does not load dotenv files.

## CLI usage

```bash
content-engine --help
content-engine version
content-engine doctor
content-engine doctor --json
python -m content_engine --help
```

Without activation, prefix commands with `.venv/bin/`.
The version comes from installed distribution metadata, authored in
[pyproject.toml](pyproject.toml). Reinstall after changing package metadata.

Doctor checks Python 3.12 compatibility and FFmpeg/FFprobe discovery and successful
version invocation. It reports the active interpreter and virtual environment
status (informational), returning 0 on success or 1 on required check failure.
JSON includes an overall `ok` boolean and structured executable results.
It uses no network or provider calls, does not create or modify artifacts, and
does not require Video Engine. Each executable invocation has a five-second timeout.
It omits environment variables, raw errors and multimedia build configuration.

## Creative Package checks

Use a regular local file and keep it stable while checking it. The commands
read it without extraction, workspace writes, network access or external
reference resolution. They accept any source filename.

```bash
source .venv/bin/activate
zip_path="$HOME/workspace/creative-studio/inbox/icarus-creative-package-v1.zip"
content-engine package inspect "$zip_path"
content-engine package inspect "$zip_path" --json
content-engine package validate "$zip_path"
content-engine package validate "$zip_path" --json
```

| Command | Checks included | Meaning of exit 0 |
| --- | --- | --- |
| package inspect | Archive layout, CRC, hashes, JSON contracts, relationships and PNG headers | Passed inspection only. Frame decoding remains NOT_RUN. |
| package validate | Inspection plus PNG chunk checks, bounded inflation and one decoded frame per image using local FFmpeg | Passed full supported validation. |

Both commands return 1 for INVALID or input failure, 2 for CLI usage errors
and 3 for REVIEW. Review means an unresolved question such as external bytes
or unavailable decoding. Errors take precedence. Warnings and information
remain visible on success. For a parsed command, --json emits one report
even on failure. Check mode, depth, status, checks and findings before use.
A VALID inspection alone cannot authorize full validation or import.

Default limits are 128 MiB for both ZIP and total expanded bytes, 128 entries,
100:1 expansion per entry, 2 MiB per JSON, 8 MiB combined JSON, 16 MiB per PNG,
8192 pixels per axis, 16 million pixels per image and 10 seconds per decoder.
Use a trusted FFmpeg installation on PATH. The reader supports a conservative
classic ZIP subset with one root, stored or DEFLATE files and no links,
encryption, explicit directories, extra fields, descriptors or ZIP64.
The profile compares images to a configurable 1080 × 1920 target.
Hashes do not authenticate a producer. No artistic or editorial approval is
inferred. See [the API](docs/architecture.md#creative-package-boundary)
and [ADR-0004](docs/adr/0004-creative-package-validation.md) for details.

## Plan a Creative Package

Use the ZIP path above and select a profile explicitly.

```bash
profile=examples/profiles/mythology-cinematic-v1.json
content-engine package plan "$zip_path" --profile "$profile"
content-engine package plan "$zip_path" --profile "$profile" --json
policy=examples/policies/mythology-shorts-v1.json
content-engine validate editorial-policy "$policy"
content-engine schema export editorial-policy
content-engine package plan "$zip_path" --profile "$profile" --policy "$policy"
content-engine package plan "$zip_path" --profile "$profile" --policy "$policy" --json
content-engine schema export plan
```

Planning performs full validation with FFmpeg and creates no workspace or
artifacts. Supply audience, objective and format via a reusable policy or
the existing --audience, --objective and --format arguments. A partial set
of explicit arguments can accompany a policy. Matching values are accepted.
Disagreements and missing values each require review. Invalid policy input
blocks planning. No policy is loaded implicitly. See the
[resolution matrix](docs/adr/0006-editorial-policy.md) and
[measured results](docs/research/editorial-policy-benchmark.md).

The mythology example uses es-419, portrait and 90 WPM with human recording
as the editorial intent. The script supplies the target duration.

READY returns 0 for a complete proposal. BLOCKED returns 1 for errors,
usage errors return 2 and REVIEW returns 3 for unresolved questions.
JSON mode emits one public report per parsed invocation. Only READY receives
a normalized fingerprint. No status implies approval, import or destination
availability. See the [Python API](docs/architecture.md#read-only-import-planning)
and [mapping table](docs/adr/0005-creative-package-planning.md).

## Read-only batch discovery

Run from this repository in the activated environment. Point the transport
root at the studio containing `inbox/`. Use a separate workspace root.
The following commands leave missing workspace directories absent.

```bash
studio="$HOME/workspace/creative-studio"
root="$HOME/workspace/content-engine-workspaces"
profile=examples/profiles/mythology-cinematic-v1.json
policy=examples/policies/mythology-shorts-v1.json
content-engine batch inspect --transport-root "$studio"
content-engine batch prepare --studio "$studio" --root "$root" \
  --profile "$profile" --policy "$policy" --dry-run --episode icarus
```

Both commands accept `--studio` or `--transport-root`, repeatable mapped
`--episode` IDs and `--json`. Inspect checks headers and package integrity.
Prepare requires a profile. Supply a policy or use
`--audience`, `--objective` and `--format` as in package planning.
Full validation uses the existing local FFmpeg PNG decoder. Missing decoding
or unresolved intent requires review. Both examples above are read-only.

Only direct portable ZIP filenames are considered, regardless of ZIP suffix
case. Other regular files are skipped. Unsafe entries are reported.
Identity comes from package evidence. Selectors retain all duplicate groups
and unidentified inputs. A missing selection requires review. Empty
unfiltered inventories succeed. PLANNED means a ready proposal with an
absent destination. COMPLETED can indicate successful inspection or an
equivalent verified workspace. Neither grants publication permission.

Keep Studio and the workspace root outside each other.
Place the profile and policy outside the workspace. Preview permits missing
parent directories and creates nothing. Import requires an existing parent.
Preview rechecks pending markers and destination identity before reporting
absence. Concurrent changes can invalidate the result after the last check.

Exit codes use precedence 1 (failure, invalid or blocked), 4 (conflict),
3 (review), then 0 (completed evaluation). Incorrect usage returns 2.
For optional report capture outside both roots, the shell writes stdout
to a fresh temporary file. Check the operation exit separately from validation.

```bash
report=$(mktemp) || exit 1
status=0
content-engine batch prepare --studio "$studio" --root "$root" \
  --profile "$profile" --policy "$policy" --dry-run --json > "$report" || status=$?
printf 'Operation exit %s\n' "$status"
content-engine validate batch-report "$report"
```

See the [read-only benchmark](docs/research/batch-discovery-dry-run-benchmark.md)
and [scope and limitations](docs/architecture.md#read-only-batch-evaluation).

## Batch preparation and script export

**Omitting `--dry-run` writes to both roots.** Use a trusted local Studio
and a separate workspace root with an existing parent. To execute the
[preview example](#read-only-batch-discovery) for Icarus, run

```bash
content-engine batch prepare --studio "$studio" --root "$root" \
  --profile "$profile" --policy "$policy" --episode icarus --json
```

Omit `--episode` to include the entire inbox. Each eligible episode is
imported or verified independently. Its canonical UTF-8 narration appears
at `$studio/narration-scripts/{episodeId}/{exportSha256}.txt`. An episode
can finish even when the batch exits for review or failure. Inspect each
import's recovery action. Rerun after interruption to verify and reuse
matching files. Resolve modified exports manually. Audio remains unevaluated.

## Editorial script revisions

Use a prepared Studio and separate workspace root. The input is a strict
[editorial v1 document](docs/architecture.md#editorial-revisions). Review
the preview before writing. All four commands accept `--json`.

```bash
opts=(--studio "$studio" --root "$root")
input="$studio/editorial-revisions/editorial-e6-v1.json"
content-engine editorial preview "${opts[@]}" --input "$input"
content-engine editorial apply "${opts[@]}" --input "$input"
content-engine editorial status "${opts[@]}" --episode icarus
content-engine editorial select "${opts[@]}" --episode icarus --revision original
content-engine editorial select "${opts[@]}" --episode icarus --revision editorial-e6-v1
```

Add `--episode icarus` to preview and apply to restrict a multi-episode
input while retaining validation and SHA-256 of the complete JSON.
By default apply activates each revised script. Select appends an explicit choice.
Use the active path from status when recording. Earlier exports remain
available. Check `batch status` for stale associations after switching.

## Manual narration intake

Create a trusted `$studio/narrations/` directory alongside `inbox/` and
`narration-scripts/`. Keep `$root` separate. An empty drop is a normal wait.
Use one completed regular file per mapped episode. WAV, MP3, M4A and FLAC
extensions ignore case. The episode stem must match exactly.

For example, use the variables from [discovery](#read-only-batch-discovery).
Read the verified script path shown by status. If using ElevenLabs manually,
supply that exact text and download the finished MP3 outside Studio.
Set `audio` to the download path. The temporary copy and rename below keep
partial transfers out of discovery and preserve existing files.

```bash
mkdir -p -m 700 "$studio/narrations"
opts=(--studio "$studio" --root "$root")
content-engine batch status "${opts[@]}" --episode icarus
drop="$studio/narrations"
tmp=$(mktemp "$drop/.incoming.XXXXXXXX") &&
  cp -- "$audio" "$tmp" && mv -nT -- "$tmp" "$drop/icarus.mp3" && test ! -e "$tmp"
content-engine batch discover "${opts[@]}" --episode icarus
```

Stop if the move failed or the temporary file remains. Check the displayed
export ID and recording SHA-256 against the intended script and download.
Set `export_id` and `audio_sha` to those values and use your own operator ID.

```bash
content-engine batch associate "${opts[@]}" --episode icarus \
  --operator editor-1 --origin EXTERNAL --provider elevenlabs \
  --export-id "$export_id" --audio-sha256 "$audio_sha"
content-engine batch status "${opts[@]}" --json
```

Status and discover are read-only aliases. A unique unbound file requires
review (exit 3). Association confirms transfer completion and intent only.
Changed bindings require manual review. Keep original recordings available.
No provider connection, transcription, licensing or approval is performed.

## Audio and scene timing

Use the prepared episode and [current association](#manual-narration-intake).
Confirm permission for the specific use before passing `--authorized`.
For a replacement, archive the previous recording outside the drop first.
Inspect `batch status` and repeat the association command above with the new
digest, current export and `--supersede "$prior_association_id"`. This appends
evidence and preserves previous artifacts.

Use an isolated run with separate `studio` and `workspaces` directories.
Set `run` to its absolute path. Each command requires the preceding result.

```bash
av=(--studio "$run/studio" --root "$run/workspaces" --episode icarus --authorized)
content-engine av prepare "${av[@]}"
content-engine av transcribe "${av[@]}" --timeout 600
content-engine av align "${av[@]}" --json
content-engine av timeline "${av[@]}" --fps 30 --json
```

Default gain is zero. For optional constant gain add `--lufs -16` to the
shared array for every command, including review. Inspect measured output and silence
intervals with `--json`. The local Spanish recognizer requires the existing
`~/workspace/video-tools/.venv`, its `transcribe.py` and the complete
Systran faster-whisper-small snapshot in the default Hugging Face cache.
There is no model installation step. See [timing rules](docs/architecture.md#single-episode-audio-and-timing).

Exit 0 records or reuses evidence. Exit 3 requires review, 4 indicates stale
or missing prerequisites, 2 indicates usage or permission errors and 1
indicates processing failure. A match never grants publication rights.

### Review alignment before timing

Keep the same `av` array and recording. `av align` always returns the raw
evidence, including its original REVIEW result. Inspect the effective
[review rules](docs/architecture.md#alignment-decisions) after alignment.

```bash
content-engine av review "${av[@]}"
content-engine av review "${av[@]}" --json > "$run/review-export.json"
```

Use a fresh output path. Listen to the affected interval before deciding.
Set `issue` to one listed SHA-256, `operator` to your operator ID and
`reason` to your listening notes. Choose a listed `decision` for that issue.
Use `confirmed` for a verified low-confidence match, `asr-error` for a
verified recognition substitution, or `spoken-error` / `spoken-omission`
for a real narration defect. Defects remain blocked. Decisions are permanent.

```bash
content-engine av resolve "${av[@]}" --issue "$issue" --decision "$decision" \
  --operator "$operator" --reason "$reason"
content-engine av review "${av[@]}" --json
content-engine av timeline "${av[@]}" --fps 30 --json
```

Exit 3 can mean the decision was recorded and other blockers remain.
An identical retry reuses evidence. Conflict or stale identity returns 4.
Timeline pins the effective report and reuses the existing transcript.

## Resume one experimental episode

Use the local editable checkout, the [render prerequisites](#isolated-video-engine-render)
and the offline transcription environment. Use separate trusted local Linux
directories. Set `run` to the isolated parent. Put one package in
`studio/inbox`, the approved document in `studio/editorial-revisions` and
the finished recording in `studio/narrations/<episode>.<ext>`.
Omit `--editorial` to preserve the active selection.

```bash
mkdir -p -m 700 "$run/runs"
job=(--episode icarus --studio "$run/studio" --root "$run/workspaces"
  --runs "$run/runs" --profile examples/profiles/mythology-cinematic-v1.json
  --policy examples/policies/mythology-shorts-v1.json --lufs -16
  --editorial "$run/studio/editorial-revisions/editorial-e6-v1.json")
content-engine produce "${job[@]}" --dry-run --json
content-engine produce "${job[@]}" --authorized --operator "$operator" \
  --script-sha256 "$approved_text_sha" --audio-sha256 "$recording_sha" --json
```

Confirm processing rights and completed transfer first. Initial binding
requires both hashes and an operator. Replacement also needs
`--supersede "$prior_association_id"`. Existing current bindings need
no flags beyond the job and authorization. For a trusted human review add
`--review-root "$previous_workspaces" --review-sha256 "$effective_review_sha"`.
Pin the registered review JSON from the previous timeline. See
[ADR 0009](docs/adr/0009-resumable-production.md) for exact equivalence.

Dry-run reads preparation and available selections without processing media
downstream. It cannot predict ASR or render success. Repeat after interruption
or [manual resolution](#review-alignment-before-timing). Exit 0 covers
PLANNED, WAITING and COMPLETED. Only COMPLETED supplies a verified movie.
Exit 3 requires review, 4 signals conflict and 1 signals failure.
Keep the same profile, paths, loudness and evidence on retry.

## Isolated Video Engine render

Use a trusted local checkout of Video Engine 0.3.0 at `83835c4` with its
installed dependencies and headless browser, Node 24, FFmpeg with libass
and libx264, FFprobe and DejaVu Sans Bold. The planner uses the existing
`~/workspace/video-tools/subtitle-poc` (override with `--tools`).
Set `run` to the isolated episode run after [review](#review-alignment-before-timing)
and a successful 30 FPS timeline. Set `rt` to a new absolute directory
outside the input trees. Confirm experimental rights before using the flag.

```bash
bash tools/prepare_video_runtime.sh "$HOME/workspace/video-engine" "$rt"
args=(--episode icarus --runtime "$rt" --authorized)
content-engine video materialize "${args[@]}" --studio "$run/studio" \
  --root "$run/workspaces" --lufs -16
content-engine video plan "${args[@]}" --concurrency 2 --json
content-engine video render "${args[@]}" --concurrency 2 --full
content-engine video render "${args[@]}" --concurrency 2 --json
```

Match the original loudness option when materializing. All commands accept
`--json`. Inspect the pinned snapshot under `public/episodes/<id>/`.
Plan reads only that runtime. Rendering uses its frozen inputs even if the
original recording subsequently changes. The final MP4 and pipeline report
live in `output/final/subtitled/` inside that runtime.

Use one dedicated runtime per snapshot. Full execution requires fresh
media directories. Omit `--full` for incremental execution or a retry.
Keep prior runtimes intact when inputs change. Inspect unrecognized or
modified publications before retrying. The [handoff](docs/architecture.md#experimental-video-engine-handoff)
confers no commercial, visual or publication approval.

## Transactional package import

This command writes to disk. Use a dedicated local Linux root with stable,
trusted ancestors and a synthetic ZIP for testing. Use an absolute input path
outside the root. Keep the original ZIP separately. The command never moves
inbox files. For a read-only preview use `package plan` first.

```bash
root="$(mktemp -d)/episodes"
content-engine package import /path/to/synthetic.zip \
  --profile examples/profiles/mythology-cinematic-v1.json \
  --policy examples/policies/mythology-shorts-v1.json \
  --root "$root" --json
content-engine workspace verify --root "$root" sample --json
```

The ZIP's containing directory is protected automatically. The workspace
root must be disjoint from that directory, including ancestors and descendants.
For example, use sibling directories `inbox/` and `episodes/`. To protect a
larger transport tree including processing and archive directories, pass
`--transport-root /path/to/transport`. It must be an existing directory
containing the ZIP. Profile and policy directories are not transport roots.
Use stable paths without symlinks or parent traversal.

Use the returned episodeId in place of sample. The profile and root are
required. The same manual --audience, --objective and --format resolution
rules as planning apply. Removing --json gives a human summary. Each call
captures a private ZIP and requires fresh full validation including FFmpeg.
A previous plan cannot authorize a write. No approval or rendering occurs.

| Exit | Status | Operator response |
| --- | --- | --- |
| 0 | IMPORTED | A new verified workspace is visible. |
| 0 | ALREADY_IMPORTED | Reused without modifying the existing episode. |
| 1 | BLOCKED | Correct the input or unsupported filesystem capability. |
| 1 | FAILED | Check publicationState, destinationState and recoveryAction before proceeding. |
| 2 | Usage error | Check command arguments. |
| 3 | REVIEW | Resolve missing information, references or decoder availability. |
| 4 | CONFLICT | Preserve the existing workspace. Check identity and integrity independently. |

Original member bytes live in artifacts/source/. The normalized script is
artifacts/scripts/import-script.json. The optional canonical policy and
immutable receipt live under artifacts/import/ as editorial-policy.json and
receipt.json. Root brief.json and profile.json are canonical snapshots.
The receipt binds the original registration prefix. Later narration and
render registrations remain in the same workspace manifest. The CLI
workspace verify command checks the receipt when registered, including
source and semantic identities, without the inbox or additional decoding.

Recompression can produce ARCHIVE_REPACKAGED. A changed policy label or
equivalent manual values can produce EDITORIAL_PROVENANCE_CHANGED. Compare
storedProvenance and incomingProvenance. Both warnings permit reuse only
after the original members, profile, normalized identity, versions and
workspace pass verification. A changed original, including metadata, or
a changed profile (including displayName) conflicts.

### Import recovery

A FAILED result can have PUBLISHED state. UNKNOWN means the rename outcome
is uncertain. Preserve the root, .locks and .transactions in both cases.
Never delete a lock file, pending marker, abandoned transaction or final
workspace to force a retry. For RECONCILE inspect the destination and repeat
the single request with stable inputs to run locked reconciliation. Only
a proven publication can be reused. A proven unpublished stage returns
RETRY for a separate fresh invocation. Unresolved evidence requires operator
inspection and trusted backups. A killed process may leave no response.
CLEANUP_PENDING calls for manual inspection of private remnants.
For STORAGE_FULL check both free space and inodes. A busy writer can time
out after five seconds. A timeout with a visible pending marker requires
RECONCILE. Allow the active writer to finish first. Inconclusive workspace
reads also require reconciliation. For DECODER_FAILURE inspect the local
FFmpeg runtime before trying again. Only RETRY sets retryable to true.

Use a private, user-owned root without group or world write permission.
Pre-provision the production root. For isolated tests the final component
may be created under an existing trusted parent. Linux requires procfs,
hard links, working advisory locks, directory sync and same-mount atomic
rename without replacement. Network shares and Windows drive mounts are
unsupported. See [implementation and limits](docs/architecture.md#transactional-import)
and the [recovery matrix](docs/research/transactional-import-failure-matrix.md).

## Development and quality gates

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy src tests tools
.venv/bin/python -m pip check
git status --short
git diff --check
```

To format deliberately, run `.venv/bin/python -m ruff format .`.
Run all five CLI commands above separately as environment smoke tests. Regular
tests mock multimedia discovery and execution and need no installed FFmpeg,
network, services or media. Also inspect untracked files before the first commit:
`git diff --check` alone cannot check them.

Runtime dependencies are Pydantic v2 and Typer. pytest, Ruff and mypy belong only
to the dev extra. setuptools builds the src-layout package. Follow [AGENTS.md](AGENTS.md)
for typing, security, filesystem and scope requirements.

## Contract workflow

Run from the repository root in the activated environment.

```bash
content-engine validate brief examples/brief.json
content-engine schema export script
for name in artifact brief profile provenance script workspace manifest plan import-manifest import-result \
    episode-readiness narration-script-export narration-candidate narration-association \
    prepared-audio audio-transcript editorial-alignment scene-timeline \
    batch-episode-result batch-report
do
    content-engine validate "$name" "examples/$name.json" || exit 1
    content-engine schema export "$name" | diff - "schemas/$name.schema.json" || exit 1
done
```

Validation reads one local JSON file without resolving references or invoking
providers. Success returns 0, a document or read error returns 1 and invalid
command usage returns 2. Export prints a schema to stdout. Redirect to a fresh
file to review changes. The checked-in [schemas](schemas/) come from Pydantic
2.14.4. Review generated diffs after changing Pydantic versions.

| Name | Model | Illustrative input |
| --- | --- | --- |
| episode-readiness | EpisodeReadiness | [Waiting for audio](examples/episode-readiness.json) |
| narration-script-export | NarrationScriptExport | [Canonical v1 export identity](examples/narration-script-export.json) |
| narration-candidate | NarrationCandidate | [Unverified file](examples/narration-candidate.json) |
| narration-association | NarrationAssociation | [Operator pairing](examples/narration-association.json) |
| batch-episode-result | BatchEpisodeResult | [Episode with an unverified candidate](examples/batch-episode-result.json) |
| batch-report | BatchReport | [Mixed inventory with a duplicate group](examples/batch-report.json) |
| editorial-policy | EditorialPolicy | [Mythology shorts](examples/policies/mythology-shorts-v1.json) |
| import-manifest | ImportManifest | [Synthetic receipt](examples/import-manifest.json) |
| import-result | ImportResult | [Synthetic outcome](examples/import-result.json) |
| plan | PlanReport | [Synthetic proposal](examples/plan.json) |
| brief | EpisodeBrief | [Prometheus request](examples/brief.json) |
| profile | ContentProfile | [Editorial preferences](examples/profile.json) |
| script | ScriptDocument | [Two-segment excerpt](examples/script.json) |
| artifact | ArtifactReference | [Script bytes](examples/artifact.json) |
| provenance | GenerationProvenance | [Manual preparation](examples/provenance.json) |
| workspace | WorkspaceMetadata | [Editorial snapshots](examples/workspace.json) |
| manifest | ArtifactManifest | [Registered script](examples/manifest.json) |

The [readiness and batch contracts](docs/architecture.md#batch-preparation-and-external-narration)
validate supplied evidence in memory. The mixed report is a valid document
even though its aggregate outcome is CONFLICT. Generic validation returns
0 for that document. Release decisions require independent review.

All examples are illustrative and unapproved. The Spanish excerpt combines
the first sentence of voice laboratory Script C with Script A. It does not
attempt to fill 60 seconds. The manual timestamp is illustrative. Tests check
the brief checksum, joined narrative checksum and script file size and hash.

See [architecture](docs/architecture.md) for validation conventions and
[ADR-0002](docs/adr/0002-core-contracts.md) for the integration decisions.
No sibling checkout, voice runtime or renderer is required for these commands.

## Workspace workflow

Use a fresh workspace name under a trusted, local, case-sensitive root.
The default name comes from the brief. Pass `--workspace another-draft`
to init to create a separate workspace for the same episode.

```bash
content-engine workspace init --root ./workspaces \
  --brief examples/brief.json --profile examples/profile.json
content-engine workspace inspect --root ./workspaces prometheus --json
content-engine artifact register --root ./workspaces --workspace prometheus \
  --id script-v1 --kind script --source examples/script.json \
  --destination artifacts/scripts/script-v1.json --media-type application/json
content-engine workspace verify --root ./workspaces prometheus --json
content-engine validate script workspaces/prometheus/artifacts/scripts/script-v1.json
```

After registration the layout is

```text
workspaces/prometheus/
    workspace.json
    brief.json
    profile.json
    manifest.json
    artifacts/scripts/script-v1.json
    reports/
```

Git ignores `workspaces/`. Keep custom roots outside Git or ignore them
explicitly. Root and source paths must avoid symlinks and parent components.
Choose a filesystem supporting hard links and atomic renames. Use one writer
at a time and keep inputs stable. Run verification after writes finish.

Registration copies a regular file byte for byte. The declared kind and
media type are descriptive. Validate JSON separately. For typed canonical
JSON, pass a validated domain document as the Python `register` source.
New versions require a fresh artifact ID and path under `artifacts/`.
Inspection reports recorded totals. Verification reads actual bytes and
returns 1 on any issue, including unexpected files. Neither command repairs
files. Inspect and preserve unregistered files before deciding whether to
register a copy under a fresh path. See [recovery details](docs/adr/0003-workspace-storage.md).

## Manual script workflow

Use a fresh workspace for this example. The generic registration example
above already uses the artifact ID `script-v1`. Keep existing versions and
choose another ID if continuing in an existing workspace.

```bash
source .venv/bin/activate
tmp=$(mktemp -d)
root="$tmp/workspaces"
content-engine workspace init --root "$root" --brief examples/brief.json --profile examples/profile.json
content-engine script budget --root "$root" prometheus --json
content-engine script prompt --root "$root" prometheus > "$tmp/prompt.txt"
content-engine script prompt --root "$root" prometheus --json > "$tmp/request.json"
cmp "$tmp/prompt.txt" examples/illustrative-script-prompt.txt
sha256sum "$tmp/prompt.txt"
content-engine script validate --root "$root" prometheus --source examples/script.json --json
content-engine script import --root "$root" prometheus --source examples/script.json --id script-v1
folder="$root/prometheus"
cat "$folder/manifest.json"
content-engine validate manifest "$folder/manifest.json"
content-engine workspace verify --root "$root" prometheus --json
content-engine validate script "$folder/artifacts/scripts/script-v1.json"
```

The [illustrative prompt](examples/illustrative-script-prompt.txt) is rendered
locally from the two examples and the generated script schema. Prompt output
goes to stdout. Use fresh paths when redirecting. Review editorial data before
sharing anything. There is no provider call or automatic script generation.

The 60-second example at 90 words per minute targets 90 words (81–99).
The 29-word excerpt is intentionally short and opens with a setting.
Both warnings permit import. Missing roles and word count are review cues.
Only a human can approve a script. Approval tracking is deferred.

For a real candidate, replace the source with its ScriptDocument JSON file.
Optionally pass `--prompt-sha256` followed by the matching prompt digest to
import to record an explicit association. Without it, even exporting the prompt
immediately before importing creates no association. The CLI records manual
ingestion and canonicalizes the script. Repeating the same import fails with
exit 1. Keep the existing script and use a fresh artifact ID for a revision.

Script commands return 0 on success including warnings, 1 for invalid
documents, context mismatches or storage failures, and 2 for usage errors.
Validation with `--json` reports candidate errors, warnings, budget and signed
word deviation. File and workspace failures use stderr. See the
[script architecture](docs/architecture.md#script-preparation-and-review)
for counting rules, provenance and the future provider boundary.

## Plan cinematic direction without rendering

Use the local offline AV environment and a trusted historical workspace.
Pin the SHA-256 of its registered effective review JSON. The historical
verifier checks local tool and model identities without running inference.
The command reads the sidecars and original PCM WAVs without changing them.

```bash
b="$HOME/workspace/audiovisual-integration"
c=examples/cinematic
content-engine plan-direction --episode icarus \
  --root "$b/runs/e8-gh-vFAax4fk/workspaces" \
  --review-sha256 67aa4b6cb42b47975baa09a3ba9510c732cabdef512fef578315c8d2f13ed0c4 \
  --direction "$c/icarus-e1.json" --profile "$c/mythology-cinematic-e1.json" \
  --sound "$c/icarus-sound-e1.json" \
  --assets "$b/inputs/audio-library/Icaro-E1-audio-v1/originals" --json
```

Omit both sound options for directions without a soundId. Use absolute
paths or paths without parent traversal. JSON output on a complete plan
uses canonical bytes. Its SHA-256 is printed in human mode. Exit 0 means
RESOLVED, 3 requires review and 1 indicates invalid or missing evidence.
A review can include candidate intervals. Never treat it as approval.

Use `content-engine schema export av-execution-plan` or
`content-engine validate creative-direction examples/creative-direction.json`.
The companion contracts are `cinematic-profile` and `sound-direction`.
[ADR 0010](docs/adr/0010-cinematic-direction.md) defines their timing,
source units and compatibility. Legacy produce remains unchanged.

### Experimental cinematic E-B production

Use the same single-episode `job` array and association, replacement and
review flags described above. For a current authorized recording run

```bash
content-engine produce "${job[@]}" --cinematic "$run/config.json" --dry-run --json
content-engine produce "${job[@]}" --cinematic "$run/config.json" --authorized --json
```

Supply a trusted local JSON object with `schemaVersion` equal to `"1.0"`.
Each of `direction`, `profile`, `sound`, `camera` and `breaks` is an object
with `path` and lowercase file `sha256`. Use the three planning documents
above and the approved Video Engine camera and line-break guides. Set
`assets` to the original stereo WAV directory. Set `motion` and `dsp` to
absolute Python executable paths in trusted offline virtual environments.
Relative files resolve from the working directory. Optional `record` pins
a D.2 composition record in the same format beside its `overlay-cache`.
Omit it for a fresh visual build. Optional `origin` contains `root`
(historical workspace root) and `review` (registered review SHA-256).
Use this only for guides bound to an equivalent historical plan.

Dry-run checks dependencies and preparation without resolving a new timeline.
Repeat the authorized command to resume. Inspect the final `movie` and
`sha256` fields. Stop on REVIEW and obtain corrected evidence or approved
guides. This workflow confers no commercial or publishing permission.
See [runtime requirements and evidence checks](docs/architecture.md#cinematic-direction-planning).

### Inspect visual direction

```bash
content-engine plan-visual --root "$run/workspaces" --episode "$episode" \
  --profile examples/cinematic/mythology-cinematic-e1.json --json
```

This command is read-only. Without narration it returns PROVISIONAL using
selected provisional durations at 30 fps. Add `--review-sha256 "$review"`
for a verified registered MATCHED review with a resolved clock for the
active script. Successful inspection never authorizes rendering. REVIEW
exits 3. Omit `--json` for a summary. Optional `--policy FILE` accepts
`{"schemaVersion":"1.0","detailPercent":4,"generalPercent":8,"percentPerSecond":2,"dissolveFrames":8,"lightFrames":10}`.

Optional `--intent FILE` uses the following structure. Replace placeholders
with the actual identifiers and lowercase SHA-256 values.

```json
{
  "schemaVersion": "1.0",
  "episodeId": "sample",
  "exportSha256": "<active export>",
  "scenes": [{
    "sceneId": "scene-01",
    "imageSha256": "<original PNG>",
    "motion": "push",
    "focus": [0.45, 0.5],
    "protectedBox": [0.2, 0.2, 0.75, 0.8],
    "transition": "cut"
  }]
}
```

Motion supports static, push, pull and pan-left/right/up/down. Boxes use
normalized left, top, right, bottom. Transitions use cut, dissolve or light.
A reviewed `--override FILE --override-sha256 HASH` adds root fields
`operator`, `reason` and `scope` equal to `visual-v1` for the scope field.
Only a trusted override can supply reviewed depth using VE track geometry.
See [visual planning](docs/architecture.md#automatic-visual-proposals).

### Explicit guide portability

After reviewing the exact source guides and verifying authority, issue an
approval once in a trusted directory. Use a direct configuration without
origin or approval and its original canonical plan.

```bash
( set -C
  content-engine approve-guides --root "$source_workspaces" \
    --config "$source_config" --plan "$source_plan" --operator "$operator" \
    --scope equivalent --approve > "$new_approval_file"
) && sha256sum "$new_approval_file"
```

Pin the successful output in the destination cinematic config as
`"approval":{"path":"approval.json","sha256":"<trusted file SHA-256>"}`.
Keep the original camera and breaks pins. Omit origin and record. Select
current direction, profile, sound and sources. Run the existing authorized
`content-engine produce "${job[@]}" --authorized --cinematic "$config" --json`.
For visual reuse across mix changes on identical assets, the operator must
explicitly choose `--scope visual-only` at issuance. No historical plan
is read at reuse. Trust only operator-approved pins. Experimental
authorization and all ordinary association and review gates still apply.
See [ADR 0011](docs/adr/0011-portable-visual-guides.md).

### Cinematic typography inspection

Compile the trusted local Video Engine checkout once with
`(cd ../video-engine && node_modules/.bin/tsc -p tsconfig.episode-tools.json)`.
Use Node 24, the installed Remotion shell, fontconfig and FFmpeg with libass.

```sh
content-engine plan-typography --engine ../video-engine --root "$WORKSPACES" \
  --episode "$EPISODE" --profile examples/cinematic/mythology-cinematic-e1.json --json
```

Add `--review-sha256 "$REVIEW"` for verified timing and optionally
`--intent "$DIRECTION"` to preserve explicit groups, accents and emphasis.
Add `--assets` to include the diagnostic ASS and base64 PNG. The default
clock is provisional. Exit 3 requires review. See [policy and scope](docs/adr/0012-typography.md).

For automatic captions, a policy such as
`{"schemaVersion":"1.0","preferredWidth":675}` favors compact balanced lines
while retaining the B2 safety margins. Inspect `semanticCrossings` and
`internalStops` alongside the frame intervals before approving a proposal.

### External cinematic sound library

Use a versioned JSON manifest and a trusted local directory. Keep original
media and rights evidence outside Git. See [the synthetic manifest](examples/sound-library.json)
and [ADR 0013](docs/adr/0013-sound-library.md). The example contains placeholder
hashes and deliberately has no playable files.

```sh
content-engine sound-library inspect "$CATALOG" --root "$LIBRARY" --episode "$EPISODE" --json
content-engine sound-library list "$CATALOG" --root "$LIBRARY"
content-engine sound-library coverage "$CATALOG" --root "$LIBRARY" --episode "$EPISODE"
content-engine sound-library validate "$CATALOG" --root "$LIBRARY" --episode "$EPISODE" --asset "$ASSET" --operation trim
```

All commands are read-only. The manifest directory is the default root.
Repeat `--asset` to inspect a subset and `--operation` to require every named
permission. Omission checks the original only. Validation exits 2 for invalid
inputs and 3 for unresolved experimental use. Inspection, list and coverage
can report REVIEW with exit 0. VALID covers the requested internal test only.
No command grants rights, assigns cues or renders audio.

### Optional cinematic sound proposals

Run the local planner against a trusted catalog, the active workspace and
an explicit interpretation policy. No media is generated or modified.

```sh
content-engine plan-sound --root "$WORKSPACES" --episode "$EPISODE" \
  --profile examples/cinematic/mythology-cinematic-e1.json \
  --policy examples/sound-policy.json --catalog "$CATALOG" \
  --library-root "$LIBRARY" --json
```

Use `--review-sha256 "$REVIEW"` for a verified 30 fps and 48 kHz clock.
Without it, scene windows are provisional and have no acoustic timestamps.
Use `--coverage` for a summary, `--history FILE` for explicit recent choices
and `--override FILE --override-sha256 HASH` for pinned editorial input.
Omit `--json` for a text overview. Exit 3 indicates a blocked proposal or
input requiring review. Even exit 0 grants no execution or publication rights.
See [ADR 0014](docs/adr/0014-sound-proposals.md).
