# ADR 0006 — Resolve editorial intent independently of the profile

Accepted for Phase 5.1.E.3.B.

The same production preferences can serve different audiences and objectives.
A Creative Package describes the result and cannot establish the original
editorial request. Keep ContentProfile unchanged. Let an operator select an
independent EditorialPolicy 1.0 for the proposed brief. The policy contains
only schemaVersion, policyId, displayName, audience, objective and format.
All six are required. The ordinary identifier and nonblank text rules apply.

## Decision

Resolve each of audience, objective and format separately. Explicit means a
CLI argument or a Python keyword argument. Compare validated strings exactly,
preserving whitespace, Unicode, punctuation and case as required by Text.

| Policy field | Explicit input | Effective value | Public origin | Consequence |
| --- | --- | --- | --- | --- |
| Absent | Absent | Unset | missing | BRIEF_FIELD_REQUIRED |
| Absent | Present | Explicit | explicit | Resolved |
| Present | Absent | Policy | policy | Resolved |
| Present | Identical | Agreed text | both | Resolved |
| Present | Different | Unset | conflict | EDITORIAL_VALUE_CONFLICT |

A selected policy must be complete even if explicit arguments could fill a
gap. Unreadable, malformed or invalid policies cause POLICY_INVALID. Invalid
explicit text causes EDITORIAL_VALUE_INVALID. Both block planning. A policy
is used only when deliberately selected. There is no discovery or inheritance.

Conflicting editorial instructions may indicate a stale policy or a wrong
episode selection. Choosing by precedence could conceal either mistake.
Leave the draft field unresolved, retain one review finding per disagreement
and withhold the complete brief and normalized hash. Correct the selected
inputs and rerun. Other validation findings remain visible. Errors take
precedence over review, including for an invalid package.

## Evidence and identity

PlanReport 1.0 gains optional editorial evidence. A missing or null object
indicates unavailable provenance, including legacy reports and invalid inputs.
In a resolved report, policyId and policyFingerprint are null for manual-only
input. The three origin fields and conflicts identify agreements and disputes.
missingBriefFields lists omissions separately. Public reports omit the actual
editorial text. New readers accept prior 1.0 reports. Older strict readers
must update before reading reports containing the additional property.

Hash all validated policy fields including the display name and ID with the
same compact sorted camelCase UTF-8 JSON and SHA-256 convention as profiles.
Only the effective proposed brief participates in episode normalization for
these inputs. Policy metadata, location, digest and origins are excluded.
The mapping and normalization algorithms remain at 1.0. Archive, member and
profile identities are unaffected. A policy supplies proposed intent without
granting approval, resolving external references or authorizing persistence.
