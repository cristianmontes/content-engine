# Production readiness failure matrix — Phase 5.1.F.1

Accepted recovery rules for future implementation under [ADR 0008](../adr/0008-batch-preparation-and-external-narration.md).
See the [design](external-narration-readiness-design.md) and existing
[transaction rules](transactional-import-failure-matrix.md). Continue means
independent episodes may proceed. The mutation column limits new writes
for the affected scope in a future authorized prepare run. Inspect, status
and dry-run never mutate. Preserve all existing evidence and all inputs.

| Case | Detection | Outcome | Continue | Permitted mutation | Recovery |
| --- | --- | --- | --- | --- | --- |
| Valid package, no audio | READY, verified export, empty match set | WAITING_FOR_AUDIO, normal | Yes | Import and export | Operator supplies completed audio |
| Valid package, one candidate | Stable unique regular file | AUDIO_CANDIDATE_FOUND, ready for validation only after binding | Yes | Import and export, no automatic audio ingestion | Select export and confirm intent, validate separately |
| Invalid archive | Layout, CRC, schema, digest or decode error | INVALID or BLOCKED | Yes | None | Supply corrected input and replan |
| Review required | Missing decoder or unresolved editorial fields | REVIEW | Yes | None | Restore decoder or resolve values |
| External references | Unverified catalog evidence | REVIEW with original IDs | Yes | None | Obtain evidence or corrected package, validate again |
| Duplicate episode IDs | Inventory groups multiple paths or aliases to one mapped ID | Group conflict even with identical ZIP bytes | Yes | None for group | Select one authoritative source outside the run |
| Conflicting revisions | Different source inventory, semantic identity or receipt binding | CONFLICT | Yes | No replacement | Preserve both inputs and review revision strategy |
| Changed after discovery | Captured hash, ID or configuration differs | Stale selection | Yes | Private scratch only | Rediscover and replan |
| Equivalent workspace | Full plan and deep receipt comparison agree | ALREADY_IMPORTED with applicable warnings | Yes | Reuse, export missing text only | Verify existing export against current binding |
| Corrupted workspace | Confirmed missing, modified or invalid evidence | CONFLICT with INVALID destination | Yes | None | Inspect backups before authorized repair |
| Inconclusive workspace | Read or stat error | FAILED, RECONCILE | Yes | None | Restore access and verify under coordination |
| Missing narrations directory | Root lookup fails with confirmed absence | Discovery unavailable, configuration review | Yes | Independent preparation only | Operator provisions trusted directory, rescan |
| Multiple candidates | Formats, duplicates or case aliases | AUDIO_CONFLICT | Yes | No audio selection | Operator disambiguates and confirms binding |
| Audio before export | Known episode without verified export | Unbound candidate | Yes | No automatic binding | Verify export then confirm association |
| New receipt with identical text | Changed episode revision | Old association stale | Yes | Preserve prior evidence | Require authorized revision and fresh decisions |
| Audio without episode | No unique verified ID in full inventory | Unmatched input, review | Yes | None to candidate | Resolve naming and episode identity |
| Partial copy or empty file | Temporary name, zero bytes or changing identity | Defer transfer, review empty final file | Yes | None to candidate | Finish transfer and rediscover |
| Unsafe candidate | Link, traversal, special file or unsafe component | Reject candidate, block selection | Yes | None to candidate | Supply safe regular file |
| Modified exported script | Existing expected path has different bytes | Export conflict | Yes | Preserve both workspace and export | Review edits, explicitly select a revised script or restore original |
| Updated selected script | Script ID, digest or canonical text changes | Old binding stale | Yes | New immutable evidence, new text path if bytes differ | Require explicit new binding and review |
| Replaced narration | Same name with new digest | New revision, previous approval inapplicable | Yes | No overwrite | Rebind and validate new bytes |
| Identical narration | Same bytes and same verified binding | Reuse matching evidence | Yes | None | Recheck dependent validations remain current |
| Invalid media | Future probe or decode fails | AUDIO_INVALID | Yes | Record scoped finding only | Obtain replacement, validate again |
| Interrupted batch | Missing terminal report or incomplete episode | Previously committed episodes retained | On restart | No batch rollback | Fresh scan and verified reuse per episode |
| Pending publication | Marker or uncertain rename | RECONCILE before new publication | Yes | Only existing locked recovery protocol | Verify earlier owner, stage or destination. Never promote abandoned staging |
| Interrupted export | Private remainder or file without evidence | Export incomplete | Yes | Finish binding only after exact recheck and sync | Inspect ambiguous residue, retry missing output safely |
| Permission error | EACCES or EPERM on input or output | Scoped failure, preserve primary diagnosis | Yes if local | No further affected writes | Restore trusted access, repeat verification |
| Unsafe shared root | Invalid ownership, overlap, unsupported mount or inaccessible global inventory | Abort affected write run | No | None | Fix configuration and qualify mount |
| Concurrent runs | Writer contention or occupied export | Recheck winner, bounded wait | Yes | One exclusive publication per target | Retry only if authorized. Visible pending intent requires reconciliation |
| Disk exhaustion | ENOSPC or quota error | FAILED, preserve publication state | Read-only checks only if shared | No further writes on exhausted mount | Restore capacity and reconcile uncertain commits |

Never interpret missing JSON, a failed exit or an interrupted process as proof
of absence. Retain diagnostics without exposing raw narrative, secrets or
machine-specific paths. Recheck every successful item before downstream use.
