# Separate findings from observations and rulings from resolutions

A finding is a run-local underlying defect with a stable identity; an
observation is one reviewer's report of that defect at a location in one
round. Location is evidence and a clustering hint, not identity, because two
defects can share a line and one defect can move between rounds. The controller
owns finding identity, preserves observations, and records a ruling per
`(finding, axis)` so corroboration across axes never erases their independent
verdicts.

Resolution is separate from ruling: accepted findings alone move through
`OPEN`, `PARTIAL`, `NOT_FIXED`, and `FIXED`, with the controller confirming
each state from snapshot-backed evidence. This lets fix authorization apply to
the underlying defect without requiring every axis to accept every observation.

## Considered options

- **Location as finding identity:** rejected because it merges distinct defects
  at one line and loses identity when code moves.
- **One global ruling per finding:** rejected because it can hide a rejected
  Standards observation behind an accepted Correctness observation, or vice
  versa.
- **Reviewer-owned JSON identities:** rejected for the initial protocol;
  reviewers keep the Markdown contract while the controller maintains the
  structured sidecar.

## Consequences

Finding IDs are stable only within a review run. Merges preserve every source
observation; splits create new IDs linked to the original with a reason.
Evaluation counts an underlying finding once when at least one axis accepts a
matching observation, while axis metrics remain separate. Integration checking
uses controller-confirmed resolutions rather than reviewer claims.
