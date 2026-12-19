# Task packet

The text handed to a reviewer as the argument of `hc run ... reviewer "<PACKET>"`.

Everything must be **already expanded** — the reviewer runs inside a terminal
where your shell variables do not exist. `$HC_TERMINAL_ID`, `$REPO`, the
baseline sha, the round number and the findings path are substituted by you
before dispatch.

## The six ingredients

A reviewer prompt is, in order:

1. the **stated intent**
2. the **lens** (full text from `lenses.md`, not a summary)
3. the **axis** (full text from `axes.md`, not a summary)
4. the **scope** — the exact two-object diff command and both tree ids
   (`BASE`/`SNAP` for round 1, previous/current snapshots for each delta)
5. the **project rules** — the repository's own `AGENTS.md` and its complete
   preflight-verified test command
6. the **delivery clause** — where to write the findings, and how to report back

Never rewrite the lens or the brief. The delivery clause is the only thing you
add. The finding-format contract is pasted verbatim from
`references/finding-format.md` as described below; it is the one owner of the
report format, not a seventh briefing ingredient.

The axis names what counts as a standard; the lens names how the reviewer
challenges. A reviewer is dispatched with a pair, e.g. `Skeptic@Correctness`.
It reports both back in the header `finding-format.md` defines.

## The finding format has one owner

`references/finding-format.md` owns the finding format: the flagging bar,
the header, the entry format, the `P0`–`P3` definitions, and the
`No findings.` sentinel. The packet does not redefine it. At assembly time,
paste that file's contract section — **from `## Flag a finding only when
all of these are true` to the end of the file** — into the packet
**verbatim**. The owner keeps its controller notes above that section, so
the range contains reviewer-facing text only and the two rules do not
collide.

## Round 1 — first review

```text
You are reviewing a change in this repository.

THE INTENT
<what the author is trying to achieve, what success looks like, what is
explicitly out of scope>

YOUR LENS: <LENS NAME>
<full lens text: its challenges, its questions>

YOUR AXIS: <AXIS NAME>
<full axis text: what counts as a standard here, and the questions it asks>

SCOPE
The original base is tree <BASE>. The snapshot under review is tree <SNAP>.
The change under review is exactly:
    git diff <BASE> <SNAP>
Review only what that command shows. Both trees exist and that command is the
whole scope; never substitute a single-object `git diff`. If what you are
about to review is not what that command shows, say so in your report instead
of reviewing something else.

PROJECT RULES
Read AGENTS.md (or CLAUDE.md) in the repository first and treat it as the
project's standing rules.
Run the project's tests with <TEST_COMMAND> and use the real output as
evidence. A number you did not observe in a command's output must not appear
in your report.
A failing test is a finding.

HOW TO REVIEW
1. Inspect the complete diff, plus enough surrounding code to understand each
   changed path.
2. Find real problems. Be specific — cite files, lines, and concrete failure
   scenarios.
3. Report only actionable findings introduced by this change.
4. Check the premise you were given: if the scope or the intent does not match
   the repository's actual state, say so instead of reviewing anyway.
5. Also look for contradictions between the project's own rules, and report one
   if you find it — the reviewers around you will not spot it.

FINDINGS
Write them to <FINDINGS_PATH>. That is the only file you may write.
Do not read any other file under <ROUNDS_DIR>/ — files there belong to other
rounds or other reviewers and are not part of your input.

<REPORT FORMAT — paste verbatim from references/finding-format.md, from
`## Flag a finding only when all of these are true` to the end: the
flagging bar, the header lines, the finding-entry format, the P0–P3
definitions, and the `No findings.` sentinel. Copy, do not paraphrase: the
contract has one owner, and the packet must stand alone.>

DELIVERY
Write the findings file FIRST. Only then report back with exactly this
command (it is already expanded, run it as-is):

hc send <PARENT_ADDRESS> "<AXIS>-<LENS> DONE: <n> finding(s). Findings: <FINDINGS_PATH>"

The file must be on disk before you send that command: if your terminal is
closed mid-review, the file is the only thing that survives.
Then stop.
```

## Round 2+ — incremental re-review

Only the **delta** between the previous snapshot and the current snapshot is in
scope, plus the previous round's single findings file and the
controller-issued Finding IDs with their prior state.

```text
You are reviewing a change in this repository.

THE INTENT
<same intent as round 1, plus what changed since>

YOUR LENS: <LENS NAME>
<full lens text>

YOUR AXIS: <AXIS NAME>
<full axis text>

SCOPE
This is round <N>. The previous snapshot is tree <PREVIOUS_SNAP>, which is the
exact tree round <N-1> reviewed. The current snapshot is tree <CURRENT_SNAP>.
The delta under review is exactly:
    git diff <PREVIOUS_SNAP> <CURRENT_SNAP>
Review only what that command shows.

PROJECT RULES
<same as round 1>

CONTROLLER-ISSUED FINDINGS AND PRIOR STATE
<controller-issued Finding IDs with titles, affected axis/lens observations,
Rulings, and Resolution status from the run state; include accepted findings
still OPEN/PARTIAL/NOT_FIXED/FIXED. This is prior state, not a verdict.>

HOW TO REVIEW
1. Read the previous round's findings file: <PREVIOUS_FINDINGS_PATH>
   It is the only file under <ROUNDS_DIR>/ you may read.
2. Read the current `git diff <PREVIOUS_SNAP> <CURRENT_SNAP>`.
3. For each controller-issued Finding ID in the prior-state list, state
   whether it is now correctly fixed, still present, or only partially fixed.
   Give the evidence: the changed code and the actual result of running the
   tests. Use the controller-issued IDs verbatim; never invent a new ID.
4. Run the tests with <TEST_COMMAND> and report what they print. A failing
   test is a finding.
5. Report only NEW actionable defects introduced by these changes. Do not
   re-list an earlier finding as new; if it is not fixed, list it under
   "Prior controller-issued Findings" with the same ID.

FINDINGS
Write them to <FINDINGS_PATH>. That is the only file you may write.
Do not read any other file under <ROUNDS_DIR>/.

Keep the header at the top of the file, exactly as the report format you
were given defines it.

Format:

## Prior controller-issued Findings
- <FINDING_ID> [<SEVERITY>] <title> — FIXED / NOT FIXED / PARTIAL — <evidence>

## New findings
<REPORT FORMAT — the same verbatim block from references/finding-format.md
as round 1.>

If there are no new findings, place the sentinel the report format defines —
exactly "No findings." — under New findings.

DELIVERY
Write the findings file FIRST. Only then report back with exactly this
command (it is already expanded, run it as-is):

hc send <PARENT_ADDRESS> "<AXIS>-<LENS> DONE round <N>: <n> new finding(s), <m> of <k> prior findings fixed. Findings: <FINDINGS_PATH>"

Then stop.
```

## Integration Gate — cumulative check

Dispatched once after delta convergence when the run changed code. This is a
separate phase, not a Round or Axis. It reviews the cumulative change from the
original base to the final snapshot and looks for interaction regressions
across the combined change. Use one `Skeptic@Correctness` reviewer, preferably
fresh; a new process is `FRESHNESS: FRESH`, and reusing a reviewer from an
earlier round is `FRESHNESS: REUSED`.

```text
You are performing the final Integration Gate for a change that has already
been reviewed.

THE INTENT
<the same stated intent, plus what the authorized fixes changed>

YOUR PAIR: Skeptic@Correctness
<full lens and axis text from lenses.md and axes.md>

SCOPE
The original base is <BASE>. The final snapshot is <FINAL_SNAP>.
The cumulative change under review is exactly:
    git diff <BASE> <FINAL_SNAP>
This is not a delta round. Review the whole cumulative change for interaction
regressions between the changes, not only the latest delta.

PROJECT RULES
Read AGENTS.md (or CLAUDE.md) in the repository first and treat it as the
project's standing rules.
The complete preflight-verified test command is:
    <TEST_COMMAND>
Run it and paste what it printed.
Targeted tests may supplement but never replace the complete test command.
A failing test is a finding.

PRIOR RESOLUTIONS
<controller-issued Finding IDs, titles, and controller-confirmed Resolutions
including every still OPEN, PARTIAL, NOT FIXED, or FIXED accepted finding;
this is context, not a verdict>

HOW TO REVIEW
1. Inspect the cumulative diff and enough surrounding code to check how the
   changes interact.
2. Look for interaction regressions introduced by the combined change. Also
   report any accepted finding that the cumulative evidence shows is not fixed.
3. Report only new actionable findings or confirmed regressions.
4. New findings enter a normal round under the appropriate axis; do not rerun
   Spec or Standards to overwrite their verdicts.

FINDINGS
Write them to <GATE_FINDINGS_PATH>. That is the only file you may write.
Do not read any other file under <ROUNDS_DIR>/ or <GATE_DIR>/.

The header must be `AXIS: correctness | LENS: skeptic`.

<REPORT FORMAT — paste verbatim from references/finding-format.md, from
`## Flag a finding only when all of these are true` to the end: the flagging
bar, the header lines, the finding-entry format, the P0–P3 definitions, and
the `No findings.` sentinel.>

DELIVERY
Write the findings file FIRST. Only then report back with exactly this command
(it is already expanded, run it as-is):

hc send <PARENT_ADDRESS> "GATE-CORRECTNESS-SKEPTIC DONE: <n> new finding(s). Findings: <GATE_FINDINGS_PATH>"

Then stop.
```

## The adjudicator

Given only the contested location, both reports, and the code. It decides; it
does not extend the review.

```text
You are adjudicating a disagreement between two reviewers.

CONTESTED LOCATION: <FILE:LINE>
Report A (<LENS A>): <TEXT>
Report B (<LENS B>): <TEXT>

Read the code at that location and the surrounding context. Decide which report
is correct, or that neither is. State the decision and the evidence from the
code that supports it. Report nothing outside the contested location.

FINDINGS
Write your decision to <FINDINGS_PATH>. That is the only file you may write.

DELIVERY
hc send <PARENT_ADDRESS> "ADJUDICATION DONE: <decision for each contested location>. Findings: <FINDINGS_PATH>"

Then stop.
```

## Checklist before dispatching

- [ ] the intent is written, and names what is out of scope
- [ ] all six ingredients are present: intent, full lens text, full axis text,
      exact scope diff, project rules + verified test command, delivery clause
- [ ] the report-format block was pasted from `finding-format.md` verbatim
- [ ] round 1 names both `<BASE>` and `<SNAP>` (or the base commit and tree
      snapshot); later rounds name `<PREVIOUS_SNAP>` and `<CURRENT_SNAP>`
- [ ] both tree ids exist and resolve, and the exact two-object diff is non-empty
      before dispatch
- [ ] the findings path is `$RUN_DIR/round-<N>/<axis>-<lens>.md`, and that
      directory holds nothing from an earlier round
- [ ] the delivery command's tag is `<AXIS>-<LENS>`, so two Skeptics in
      one panel cannot deliver under the same label
- [ ] the previous round's single file is named explicitly, and the packet says
      it is the only file under `<ROUNDS_DIR>/` the reviewer may read
- [ ] round 2+ includes controller-issued Finding IDs and their prior
      Rulings/Resolutions; it tells the reviewer never to invent IDs
- [ ] the test command was verified to run, not just read
- [ ] the parent address is expanded
- [ ] the `hc send` command is spelled exactly as shown

## Integration Gate packet checklist

- [ ] the run changed code and delta convergence already ended the normal rounds
- [ ] the scope is the cumulative original base to final snapshot:
      `git diff <BASE> <FINAL_SNAP>`, never a single delta
- [ ] the complete preflight-verified test command is pasted and run; targeted
      tests may supplement but never replace the complete test command
- [ ] one `Skeptic@Correctness` reviewer, preferably fresh; freshness is
      disclosed as `FRESHNESS: FRESH` or `FRESHNESS: REUSED`
- [ ] prior Resolutions carry controller-issued Finding IDs and include OPEN
      findings; context is not a verdict
- [ ] the report header is `AXIS: correctness | LENS: skeptic`; new findings
      enter a normal round under the appropriate axis
- [ ] the report is imported with `import-gate-report`, not as a Round or Axis
