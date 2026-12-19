# Trusted cross-review implementation spec

Status: accepted through the design interview on 2026-12-19.  
Integration branch: `integration/trusted-cross-review`.

## Outcome

Make cross-review trustworthy and controllable by delivering five capabilities:
verified model identity, stable finding identity, comparative evaluation,
authorized fixes, and a final integration gate. Preserve the local,
human-driven product; do not add CI review gating, PR publishers, new lenses,
new transports, or a large persistence platform.

## Existing assets

- `skills/cross-review/SKILL.md` owns controller protocol.
- `references/finding-format.md` owns reviewer Markdown and remains compatible.
- `references/task-packet.md` owns standalone reviewer packets.
- `references/agents.md` owns per-agent transport facts.
- `scripts/snapshot-baseline.sh` pins tree snapshots without commits.
- `tests/fixture/` tests process guarantees, not model behaviour.
- `GLOSSARY.md` and `docs/adr/0001-separate-findings-from-observations.md`
  define the new domain model.

## Domain invariants

1. A **Finding** is one underlying defect with a run-local stable identity.
2. An **Observation** is one reviewer report at one location, in one round,
   under one axis/lens. Raw observations are immutable.
3. A **Ruling** belongs to `(finding, axis)` and is `accepted`, `rejected`, or
   `deferred`. Axis verdicts never use another axis's ruling.
4. A **Resolution** belongs to an accepted finding and is `OPEN`, `PARTIAL`,
   `NOT_FIXED`, or `FIXED`. Reviewer claims are observations; only the
   controller confirms resolution with snapshot-backed evidence.
5. A **Fix Authorization** names current findings and a modification scope.
   New findings, changed root cause, expanded paths, or changed intent require
   new authorization.
6. **Delta Converged**, **Integration Checked**, and all findings fixed are
   independent facts.
7. Missing, timed-out, or malformed reviewer output is incomplete evidence,
   never `No findings.`.

## Architecture

Use Python standard-library command-line helpers beside the existing shell
scripts, with PowerShell invocation documented where needed. The agent remains
the controller; helpers own mechanical validation, identifiers, state,
scoring, and report generation. Do not build a server or database.

### Run directory

Each run uses a unique directory under `<git-dir>/cross-review/runs/<run-id>/`.
The existing unscoped `round-N/` layout may be read for migration examples but
new runs must not share mutable state. A run contains:

- `run.json`: schema version, IDs, snapshots, model records, observations,
  findings, rulings, authorizations, resolutions, rounds, and gate result.
- `round-N/`: raw reviewer Markdown and transport output.
- `report.md`: generated human-readable report when requested.

State writes must be atomic, validate transitions, preserve raw reports, and
be safe against duplicate command retries. JSON is the controller's structured
state; reviewer Markdown remains the reviewer contract.

### Model identity

Provide a versioned model-to-family registry and a helper that records:

- transport, CLI/version, exact argv, session ID when available;
- requested provider/model/variant and launch evidence;
- actual provider/model and runtime evidence from this run;
- raw evidence references and family mapping version.

Only runtime output or an exported session tied to this run can establish an
actual identity. Explicit `--model` alone establishes only requested identity.
CLI names, defaults, catalogs, OSC status, prefixes, and memory cannot prove
actual identity or family. Conflicts are preserved and actual identity wins.

Panel declaration is:

- `CROSS-MODEL VERIFIED`: every reviewer and the controller have actual known
  identities, and every reviewer family differs from the controller;
- `SAME-FAMILY`: actual identities establish a shared family;
- `CROSS-MODEL UNVERIFIED`: evidence is absent, unknown, or inconsistent.

Report `REVIEWER FAMILIES: N` separately. Unknown identities do not block a
local review. Implement runtime-evidence extraction for L2 CLI JSON/session
formats established by real small probes; unsupported L3/L2 paths remain
unverified. Tests use captured fixtures and never require paid model calls.

### Finding state helper

Provide commands or an equivalent small API to:

- initialize a run with unique ID and original base/snapshot;
- import a reviewer Markdown report while preserving its raw bytes and header;
- create one observation per finding entry, including location, severity,
  evidence text, axis/lens, reviewer, round, and validity;
- assign and associate run-local finding IDs under controller control;
- merge by re-association without deleting observations, and split by creating
  new IDs linked to the source plus a reason;
- record per-axis rulings, scoped fix authorizations, and resolutions;
- mark missing/malformed/timeout observations incomplete;
- export axis-first Markdown and stable JSON for evaluation.

No semantic auto-merge based only on `file:line`. Location may produce a
candidate hint, never an identity decision. Finding IDs are never reused.
Round-two packets receive controller-issued finding IDs and prior state.

### Evaluation

Add an `evaluation/` tree excluded from skill installation. Start with 12 small
cases: eight defective, two clean, two tempting-but-correct. Cover money,
state transitions, spec omissions, and out-of-scope changes. Each case has a
base, changed tree, allowed inputs, executable validation, and frozen oracle.

The runner materializes only allowed inputs in an isolated scratch git repo.
Oracle, expected fixes, other cases, and evaluation code are not visible to the
reviewer or tested controller. An independent scorer reads run JSON only after
the review.

For the primary comparison, hold controller, intent, scope, packet, axis/lens,
and panel size fixed while changing reviewer family. Same-family multi-role and
cross-model panels use equal reviewer counts. A single reviewer is a separate
cost baseline. Support at least three repetitions and retain per-run variance;
do not collapse results into one score.

Primary metrics use underlying findings:

- at least one accepted matching axis observation: one true positive;
- accepted unmatched finding: one false positive;
- oracle finding without an accepted match, including controller rejection or
  required-axis NOT RUN: one false negative.

Axis metrics are secondary. Invalid/incomplete reports are explicitly counted
as incomplete, never clean. Generate a machine-readable result and Markdown
summary with model provenance. A live baseline is run when authenticated CLIs
are available; otherwise its status and missing evidence are reported as NOT
RUN rather than simulated.

### Review-only and authorized fixes

`/cross-review` defaults to review-only. `--fix` enters a selection step after
the report; it is not authorization to fix everything. No selection, no
interaction, or unclear scope means no code changes. Do not add `--fix-all`.

Review-only ends with `REVIEW COMPLETE`, axis verdicts, accepted/deferred and
incomplete states, and `Integration Gate: NOT RUN`; never `all fixed`.
Review-fix changes only authorized findings and paths. Later findings or scope
changes need new authorization. Partial completion ends with
`FIX LOOP COMPLETE — X of Y fixed` and leaves all other accepted findings OPEN.

### Integration Gate

Any run that changed code requires the gate after delta convergence. Pure
review-only does not. The gate is a separate phase, not a Round or Axis. It:

- diffs original base against final snapshot;
- checks all controller-confirmed resolutions;
- runs the complete preflight-verified project test command;
- uses one preferably fresh `Skeptic@Correctness` reviewer for interaction
  regressions, with `FRESHNESS: FRESH` or `REUSED` disclosed;
- does not rerun Spec/Standards or overwrite their verdicts.

Targeted tests may supplement but never replace the complete test command.
Gate results are `PASS`, `FAIL`, `INCOMPLETE`, and `NOT RUN`. Test failure or a
confirmed regression is FAIL. Missing tests, timeout, or insufficient evidence
is INCOMPLETE. New findings enter a normal round under the appropriate axis.
Any later code change invalidates the old gate result. A gate may PASS with
unfixed, unauthorized accepted findings still OPEN; the overall report must
retain those findings and cannot claim all fixed.

## Compatibility and documentation

- Preserve P0–P3, `No findings.`, axis/lens headers, and standalone Markdown
  task packets.
- Update SKILL.md, task-packet, finding-format controller notes, agents
  registry, commands, README/README.zh-CN, design record, and examples.
- Resolve existing contradictions about same-family fallback, reviewer process
  cleanup, BASE/SNAP tree diffs, and packet ingredient counts.
- Keep model-behaviour evaluation outside ordinary CI; deterministic helper,
  corpus, scorer, and protocol tests run in CI.
- Support Windows invocation and avoid Bash-only assumptions in new helpers.

## Acceptance scenarios

1. Two defects on one line remain separate; one defect moving lines retains
   identity through re-review.
2. Correctness and Spec observations corroborate one finding without double
   counting; Standards can independently reject its observation.
3. Missing, malformed, and timed-out reports yield incomplete coverage.
4. Explicit model arguments without runtime evidence are UNVERIFIED; captured
   runtime evidence supports VERIFIED; shared actual family yields SAME-FAMILY.
5. Default invocation makes no source change; `--fix` without selection makes
   no source change; expanded scope requires reauthorization.
6. Review-only and partially fixed reports never claim all fixed.
7. Two individually clean deltas with an interaction regression are caught by
   the cumulative gate; unavailable full tests yield INCOMPLETE.
8. Evaluation oracle files are absent from scratch repos; duplicate cross-axis
   observations count once; clean/trap cases measure false positives.
9. Repeated helper invocations do not duplicate observations or corrupt state.
10. Existing snapshot, template, and fixture tests remain green.

## Delivery graph

- **#18 T1 Domain state**: independent starting ticket.
- **#20 T2 Model identity**: independent starting ticket.
- **#21 T3 Evaluation**: blocked by #18 and #20.
- **#17 T4 Authorized review/fix**: blocked by #18.
- **#19 T5 Integration Gate**: blocked by #17.
- **#16 T6 Protocol integration and documentation**: blocked by #17–#21.
