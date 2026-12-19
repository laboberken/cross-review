# cross-review — domain glossary

The vocabulary this toolkit uses. Skills and docs should use these terms
rather than drifting to synonyms.

## Terms

**Controller** — the agent running the review. It states the intent, chooses
axes and lenses, dispatches reviewers, rules on findings, and applies
authorized fixes. It does not review.

**Reviewer** — a separate agent process invoked read-only with one *lens* on
one *axis*. Its actual model family is recorded independently of its CLI.

**Axis** — *what counts as a standard*: Correctness, Spec fidelity, or Coding
standards. An axis can pass or fail independently of the others.

**Lens** — *how the reviewer challenges*: Skeptic, Architect, or Minimalist.
A stance, not a dimension.

**Panel** — the set of reviewers dispatched in one round.

**Model Identity** — the actual provider and model of a controller or reviewer,
supported by evidence from that run. A CLI name, configured default, or model
catalog is not a model identity.

**Cross-model verified / cross-model unverified / same-family** — the panel's
model-diversity declaration, based on actual model identities rather than CLI
names. Unknown identities may produce an unverified review; known shared
families produce a same-family review. The number of distinct reviewer
families is reported separately.

**Round** — one dispatch → collect → rule cycle.

**Review-only / review-fix** — the two review modes. Review-only never changes
the reviewed code; review-fix applies only fixes the user has authorized.

**Fix Authorization** — the user's permission to change a stated scope for a
stated set of accepted findings. It does not extend to later findings, a
different root cause, an expanded scope, or a changed intent.

**Evaluation Oracle** — the frozen, hidden set of underlying findings in an
evaluation change, used to judge the complete review after it finishes.

**Evaluation scoring** — the repository-only evaluation's independent comparison
of a completed run's Observations and Rulings against the hidden Evaluation Oracle.
It counts true/false positives, false negatives, and incomplete evidence
in evaluation results only; it is not a reviewer verdict, controller Ruling,
severity, or model-quality score. A normal review still uses Rulings, not scores.

**Baseline** — the tree sha a round's diff is measured from. Snapshotted
without writing to the working tree, the real index, or the branch history.

**Delta** — the difference between the previous round's baseline and the
current tree. Rounds after the first review only the delta.

**Delta converged / integration checked** — independent completion facts for a
review that changed code. Delta convergence means a re-review accepted no new
findings; integration checking means the cumulative change and its tests have
passed a final overall check.

**Integration Gate** — the final overall check required after a review has
changed code. A pure review-only run does not require it.

**Finding** — one underlying defect with a stable identity across reviewers
and rounds. Severity is an opinion attached to its observations, not its
identity.

**Observation** — one reviewer's report of a finding at a particular location
in one round. A finding may have multiple observations; a location is evidence
and a clustering hint, not the finding's identity.

**Ruling** — the controller's accept / reject / defer decision for a finding
under one axis. Axis verdicts derive only from rulings in their own axis.

**Resolution** — the controller-confirmed state of an accepted finding:
`OPEN`, `PARTIAL`, `NOT_FIXED`, or `FIXED`. A reviewer's assessment is an
observation, not the resolution itself.

**Fresh Reviewer** — a reviewer in a new process without earlier-round
context. Reusing a reviewer is allowed when disclosed.

**Adjudicator** — a third reviewer dispatched only when two reviewers reach
opposite conclusions about the same location.

**Transport** — how a reviewer process is started: interactive panes (L3),
print mode (L2), or a same-harness subagent (L1).

**Contract** — the finding format in `cross-review/references/finding-format.md`:
P0–P3 severities, the `No findings.` sentinel, the evidence rules, and the
axis/lens header. The packet pastes it at assembly; the templates defer to it,
and CI rejects a template that restates it.

## Avoid

- "dimension" for lens — lenses are stances; axes are dimensions.
- "reviewer" for the controller, and "review" for the controller's ruling.
- "score" — there is no scoring in a review; there are rulings. (The
  repository-only evaluation may report evaluation scoring as defined above;
  never turn a Ruling, Finding, or panel into a score.)
