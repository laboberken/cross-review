# Trusted cross-review evaluation

This directory is repository-only evaluation tooling. It is deliberately outside
`skills/`, so installing the skill does not install the corpus, oracles, runner,
or scorer.

## Corpus and isolation

`cases/` contains twelve independent cases: eight defective, two clean, and two
tempting-but-correct traps. Together they cover money, state transitions, spec
omissions, and out-of-scope changes. Each case owns:

- `base/` and `changed/` source trees;
- `case.json`, with intent, an explicit reviewer-visible input allowlist, and
  validation argv;
- `validate.py`, an executable standard-library validation kept on the
  evaluation side;
- `oracle.json`, a frozen set of underlying findings and expected fixes.

The runner copies only allowlisted base/changed files into a new temporary git
repository, commits the base, and snapshots the changed tree as a separate tree
object through a throwaway index, leaving the working tree changed. Reviewers
see the exact two-object `git diff <BASE> <SNAP>` and never a single-object diff.
Oracles, expected fixes, validations, sibling cases, and evaluation code are not
copied into scratch, and the packet never names or asks reviewers to run
`validate.py`. Validation runs through the evaluation-side helper
`runner.run_validation(case_dir)` in a separate hidden temporary directory;
scoring uses the hidden oracle only after the review. This is physical file
isolation for the review input, not a claim that an unrestricted local agent is
an OS security sandbox.

Run deterministic corpus, isolation, scorer, comparison, and live-policy tests:

```sh
python -m unittest discover -s tests/evaluation -p 'test_*.py' -v
```

These tests never invoke a model CLI. Acceptance scenario 8 is covered by the
scratch-file enumeration, duplicate cross-axis TP, and clean/trap FP tests.

## Equal-panel comparison and repetitions

`comparison.json` fixes controller, intent source, scope, packet, and axis/lens
assignments. Its same-family and cross-model primary panels each contain three
reviewers; only reviewer family changes. The one-reviewer configuration is a
separate cost baseline, not a primary comparison arm. Three repetitions are
configured for every case/panel combination (108 planned runs in total).

## Live baseline and honest fallback

Write the full plan without probing or invoking any model:

```sh
python evaluation/live_baseline.py --output .scratch/evaluation-plan
```

PowerShell uses the same Python argv. A real, bounded smoke that selects one
case/repetition from the cross-model and single-reviewer panels is:

```powershell
python evaluation/live_baseline.py --execute --case money-rounding --repetitions 1 --panel cross-model --panel single-reviewer-cost-baseline --output evaluation/results/live-smoke-<date>
```

Use a fresh output directory; existing raw runs are never overwritten. The
output always retains the full 108-run plan. Unselected work is `NOT RUN`
with the selection reason. Missing executables or failed authentication probes
are `NOT RUN` with the observed reason. An attempted CLI failure, timeout, or
malformed report is `INCOMPLETE`; raw stdout/stderr and the packet are retained.
A fully collected reviewer run is only `REVIEWERS COMPLETE`: the controller must
still create Findings and record per-axis Rulings. The runner never invents those
rulings or model results, and its scoring remains `NOT RUN`.

OpenCode run/session and Codex exec/session evidence are passed through T2's
`model_identity.py`. Unsupported or missing runtime evidence remains
`CROSS-MODEL UNVERIFIED`; requested `--model` values are not promoted to actual
identities. Raw run directories can contain prompts and local metadata and are
ignored by git. Summary JSON/Markdown may be retained as historical results;
the full planned matrix, selected attempts, and explicit NOT RUN/INCOMPLETE
reasons remain in `baseline.json` and `baseline.md`.

On Windows, prefer the direct CLI executable on `PATH` over an npm `.CMD` shim,
which can rewrite multi-line packet arguments. Missing executables, failed
authentication probes, non-zero CLI exits, timeouts, and malformed reports are
recorded verbatim from observed output; controller rulings and oracle scores are
never synthesized.

## Independent scoring and reports

Only after controller rulings are complete, invoke the separate scorer with the
run JSON and its previously hidden oracle:

```powershell
python evaluation/scorer.py .scratch/completed-run/run.json evaluation/cases/money-rounding/oracle.json --json-output .scratch/scored/result.json --markdown-output .scratch/scored/result.md
```

An oracle match needs a valid matching Observation and an accepted Ruling on
that Observation's axis. Cross-axis corroboration of one Finding is one TP.
Accepted unmatched Findings are FPs. Rejected or unmatched oracle findings are
FNs. Missing/malformed/timeout evidence and required-axis `NOT RUN` are counted
as incomplete, never clean. The run must declare valid `required_axes` metadata
(produced by `run_state.py init --required-axis` and by the live baseline from
the comparison panel's axes; `comparison.json` pins them per panel), and every
required axis needs complete covering reports; missing metadata, invalid or
incomplete reports, or uncovered/NOT RUN required axes never score COMPLETE.
Results also carry secondary per-axis `axis_metrics`; aggregated summaries
retain model provenance and repetition variance.

Retain every repetition and its variance in JSON and Markdown:

```powershell
python evaluation/report.py .scratch/scored/run-1.json .scratch/scored/run-2.json .scratch/scored/run-3.json --json-output .scratch/scored/summary.json --markdown-output .scratch/scored/summary.md
```

Live model-behaviour evaluation is never part of ordinary CI.
