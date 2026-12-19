# cross-review — design record

Written 2026-11-14, after a design interview. Records why the toolkit is
shaped the way it is. Read `README.md` for what it does and `GLOSSARY.md` for
the vocabulary.

## Current state (trusted cross-review, 2026-12-19)

The current protocol is specified in `docs/specs/trusted-cross-review.md`. It
adds five capabilities to the v1/v2 process below: verified model identity with
panel declarations, run-local Finding/Observation state with per-axis Rulings
and snapshot-backed Resolutions, hidden-oracle evaluation outside the skill,
review-only default with scoped Fix Authorization, and a cumulative Integration
Gate after any code change. One skill (`cross-review`) owns the controller
protocol; the finding contract lives in `references/finding-format.md` and
`review-agent` is gone (D1 amendment, D28-D33). The v1 snapshot below is kept
as history.

## Current state (v1, historical)

`cross-review` dispatches independent reviewer agents on different model
families as visible panes in one Herdr tab, rules on each finding, and
re-reviews only the delta. `review-agent` supplied the finding contract (later
folded into `references/finding-format.md`; see D1).

Measured result: on one diff, Claude Code found two defects Codex missed and
Codex found none Claude Code missed. The union is the finding set; the
intersection is not.

Six problems, split across three layers. Keeping the layers separate is the
central insight of v2: a transport cost must not present as a protocol defect.

| Layer | Problem |
|---|---|
| Content | no Spec axis |
| Content | no coding-standards axis |
| Process | commits to pin its baseline |
| Transport | expensive and heavy (GUI, another CLI, trust dialogs) |
| Transport | cannot run unattended |
| Policy | a silent 3-round truncation |

## Goals

1. Cover Spec and Standards as axes without growing the panel.
2. Make the transport a slot: the same protocol at a lower rung, never a
   second skill.
3. Leave the working tree and the branch history untouched.
4. Spend in proportion to risk, not to line count.
5. Stop on convergence, and say so loudly when a cap is hit instead.
6. Depend on no engineering workflow. Matt's `docs/agents/` is one candidate
   among several.

## Decision index

Every implementation decision in the spec, and where it is recorded here.

| Spec decision | Here |
|---|---|
| Skill set topology | D1 |
| Axes and lenses are orthogonal, assigned as pairs | D2, D3 |
| Report shape | D5 |
| Findings: dedup and adjudication | D6, D7 |
| Baseline and artefacts | D8, D9, D10 |
| Spec source discovery | D11 |
| Transport ladder | D12, D13, D14 |
| Cost and scheduling | D15 |
| Stop condition | D16 |
| Contract change | D17 |
| Registry friction | D18 |
| Workflow independence | D19 |
| Run-local domain state and Finding identity | D28 |
| Model identity from runtime evidence and panel declaration | D29 |
| Hidden-oracle evaluation outside the skill | D30 |
| Review-only default, Fix Authorization, Resolution evidence | D31 |
| Integration Gate as a separate cumulative phase | D32 |
| Protocol integration, docs cleanup, deterministic e2e/Windows checks | D33 |

## Decisions

### D1 — Keep two skills; change them in place

`cross-review` stays one skill; `review-agent` stays independently
installable. v2 replaces v1 in place — no parallel branch, no rename.

**Why.** The two answer different questions and are useful apart. A third
skill would duplicate the packet and ruling logic, which is exactly the
failure v2 is removing elsewhere.

**Amended 2026-11-16 (#12).** `review-agent` folded into `cross-review` as
`references/finding-format.md` — one skill, one contract file. D20
continues the single-owner direction for everything the contract implies.

**Rejected.** Splitting per transport (`cross-review-herdr`,
`cross-review-ci`): clean boundaries, but the protocol would be copied three
times and drift.

### D2 — Axes and lenses are orthogonal

Axes are *what counts as a standard*: Correctness, Spec fidelity, Coding
standards. Lenses are *how the reviewer challenges*: Skeptic, Architect,
Minimalist. A reviewer receives one `(lens, axis)` pair.

**Why.** The two answer different questions; a reviewer can challenge
correctness skeptically or standards architecturally. Pairing covers both
dimensions without a cartesian product.

**Rejected.** Axis-first with a fixed Skeptic lens: closest to `code-review`,
but loses structural challenge entirely.

**Rejected.** Cartesian product (6 reviewers): correct in principle,
unaffordable.

### D3 — Default pairs depend on whether a spec exists

With a spec: `Skeptic@Correctness`, `Skeptic@Spec`,
`Architect@Standards`. Without: `Skeptic@Correctness`,
`Architect@Standards`, Spec axis `NOT RUN`.

**Why.** Same panel size as v1. Each reviewer gains a dimension rather than
each dimension gaining a reviewer.

**Rejected.** Two-phase (axes first, lenses on the delta): deepest coverage,
but doubles rounds and cost.

### D4 — Standards axis carries the smell baseline, repo overrides

The 12-item Fowler smell baseline, with two binding rules: a documented repo
standard always wins, and every smell is a labelled judgement call, never a
hard violation. Skip what tooling already enforces.

**Why.** A project documenting nothing still gets a standards check, and
`code-review` already proved the baseline works with those two rules.

**Rejected.** Tool output only: objective, but blind to smells.

**Rejected.** Lint config only: lighter, but answers half the problem.

### D5 — Report axis-first, lens-within

`## Correctness` → `### Skeptic`. Each axis reaches its own pass/fail. Within
an axis, lens reports are presented separately and not reranked. Never a
single cross-axis winner.

**Why.** "Spec failed while Standards passed" is one result and must read as
one. Axis is the dimension that can pass or fail; lens is not.

**Rejected.** Flat per-reviewer sections: the reader must reconstruct the axis
conclusion themselves.

### D6 — Deduplicate by `file:line` before ruling

Two axes at one location is corroboration, credited to both.

**Why.** Location is the finding; severity is an opinion. Measured: Claude
P3 and Codex P2 on the same line.

**Amended 2026-12-19 (D28, ADR 0001).** Location is evidence and a clustering
hint, not Finding identity: two defects on one line stay separate and one
defect moving lines keeps its ID. Corroboration is represented by multiple
Observations associated with one controller-owned Finding.

### D7 — Adjudicator only for same-axis contradictions

Dispatch only when two reviewers reach opposite conclusions about the same
location *within the same axis*. Cross-axis disagreement is two results, not
a conflict.

**Why.** Adjudicating a disagreement that was never a disagreement produces
false certainty.

**Rejected.** Adjudicate every contested location: cross-axis "conflicts" are
an artefact of the grouping, not a real dispute.

### D8 — Baseline from a temporary-index snapshot tree

Snapshot the current working tree into a git tree object using a throwaway
index, and use that tree as the baseline:

```sh
snapshot() {
  idx=$(mktemp)
  GIT_INDEX_FILE=$idx git read-tree HEAD
  GIT_INDEX_FILE=$idx git add -A
  GIT_INDEX_FILE=$idx git write-tree
  rm -f "$idx"
}
```

Round 1 is `git diff <base-ref> <snapshot>`. Rounds after the first are
`git diff <previous snapshot> <current snapshot>`. The tree sha, not a commit
sha, is what gets recorded.

**Why.** It captures the working tree — including untracked files — as an
immutable object, without touching the real index, the working tree, or the
branch history.

**Correction (measured).** An earlier version of this decision used
`git stash create -u` and diffed against the resulting commit. That is wrong:
`git stash create` snapshots the tree *as it already is*, so `git diff $sha`
returns empty, and `git diff <commit>` omits untracked files anyway — a
reviewer would have been handed an empty diff. The temp-index form was
verified to show both a modified tracked file and a newly created untracked
file in round 1, and to produce a two-file delta between two snapshots.

**Rejected.** A private ref via `commit-tree` + `update-ref`: works, but writes
a ref for something that needs no name.

**Rejected.** `git stash create -u`: see the correction above.

**Rejected.** Keep the `wip:` commit and soft-reset afterwards: a crash leaves
the noise behind.

### D9 — Findings live inside `.git/`

`<git-dir>/cross-review/round-<N>/<lens>.md`, located by
`git rev-parse --git-dir`. **Amended (D26):** the file is
`<axis>-<lens>.md`.

**Why.** Nothing appears in `git status`, no repo needs a `.gitignore` entry,
and a review leaves nothing behind. Verified that `.review/`-style artefacts
do not contaminate a stash baseline either way, so this is about hygiene, not
correctness.

**Amended 2026-12-19 (D28).** New runs use the unique run-scoped layout
`<git-dir>/cross-review/runs/<run-id>/run.json` and `round-N/`, so concurrent
or repeated runs never share mutable state; unscoped `round-N/` is legacy read
compatibility only.

**Rejected.** Configurable path plus an auto-written exclude line: more
discoverable, one more moving part.

### D10 — No review produces a commit

The `wip: review round N baseline` step is deleted outright.

**Why.** It is the process-layer defect. A tool that commits to inspect
commits has made its own job harder.

### D11 — Spec discovery is layered, with no privileged directory

Six steps, first hit wins: (1) what the user said, (2) what the controller
already has in context, (3) commit-message references, (4) a declaration in
`AGENTS.md`/`CLAUDE.md`, (5) convention scan over `docs/`, `specs/`,
`.scratch/`, `docs/agents/`, `design/`, `rfcs/` as equals, (6) ask once, else
`Spec axis: NOT RUN (no spec source)`.

**Why.** In the common case the review happens inside a flow that just
produced the spec, so steps 1–2 cover it with no configuration. Matt's
`docs/agents/` appears only as one of six equal candidates in step 5, so
switching workflows costs nothing.

**Rejected.** Hard dependency on `docs/agents/`: predicted breakage, and a
skill that only works inside one toolchain is not a toolkit.

**Rejected.** Explicit `--spec` only: predictable, but silently disables the
axis on any day the flag is forgotten.

**Rejected.** A required `review: spec-source` field in every repo: cleanest
mechanically, but asks every repository to write config for a tool it may run
once.

### D12 — Transport is a ladder, declared in the report

- **L3** interactive panes (`$HC_TERMINAL_ID` set, `hc templates` lists
  `reviewer`).
- **L2** print mode (`codex exec`, `opencode run`, `claude -p` — all verified
  present on this machine).
- **L1** same-harness subagent, declared by actual runtime evidence like any
  other rung: `CROSS-MODEL UNVERIFIED` unless evidence establishes identities,
  `SAME-FAMILY` only from actual shared family (D29).

**Why.** The packet, the rulings, and the delta logic are identical at all
three rungs; only the process launch differs. One protocol, three launches,
beats three skills.

**Rejected.** Separate skills per transport — see D1.

### D13 — L2 expresses its verdict as an exit code

`0` clean, `1` findings present but ruling incomplete, `2` accepted blocking
finding.

**Why.** Same reason as "a number no command produced must not appear in a
report": a verdict must be a fact, not prose a caller has to parse.

### D14 — CI is out of scope

No workflow file, no `--ci` flag, no PR-comment publisher.

**Why.** The interactive identity ("the user closes the tab so they can read
the transcript") is worth more than the CI form, and mixing them makes both
worse. The L2 rung stays because it is the cheap *local* path.

**Rejected.** A thin sibling skill plus a workflow example: would be the
honest CI home, and worth revisiting if unattended gating ever matters.

### D15 — Spend by risk, not by line count

Panel size from risk signals: public API touched, money or permissions paths,
a failing test in the change, a user-named area. Line count is a weak
secondary signal. Reviewers are reused across rounds on L3 (`hc send`).
`--quick` runs one reviewer on the cheapest transport.

**Why.** A five-line payment change deserves more scrutiny than a 200-line
comment sweep. Respawn-per-round pays the startup cost every time for no gain.

### D16 — Stop on convergence; keep a cap that speaks

A round accepting nothing ends the review. The cap stays at 3 but prints,
verbatim: `stopped at hard cap 3, round 3 still yielded N accepted findings —
review did not converge`.

**Why.** The old cap was a silent truncation presented as a clean result,
which violates the reporting standard the skill applies to its reviewers.

### D17 — The contract gains a header and one rule

`AXIS: … | LENS: …`, `COVERED: …`, `NOT COVERED: …`, and: Spec-axis findings
quote the spec line they check against. The header is tolerated when absent —
filed under Correctness with a note.

**Why.** Codex ships its own copy of this contract and cannot be updated.
Making the header mandatory would disqualify a whole harness over a formatting
preference. P0–P3 and `No findings.` stay byte-identical so reports remain
comparable.

**Amended 2026-12-19 (D28/D33).** A headerless report is imported with
`axis: undeclared` and shown under Undeclared, never guessed into Correctness.

### D18 — Registry gains a friction column; opencode is the default

Trust dialog, reports status, paste needs a second Enter. Default reviewer on
Windows: opencode. Codex stays available and preferred when its built-in
contract matters more than control.

**Why.** The friction is not uniform across agents — opencode reports status
with no observed dialogs, Codex reports nothing and needs a second Enter.
Choosing by friction buys the most control per unit of babysitting.

### D19 — No workflow coupling anywhere

Nothing in the skill reads or requires a workflow-specific file. `AGENTS.md`
is read for rules and for a possible spec-location declaration; neither must
exist.

**Why.** The daily driver may change. A review tool that breaks when the
planning tool changes is a liability.

## Decisions from the first architecture review

Added 2026-11-16, after an architecture walk found the same failure mode in
three places: protocol facts restated at every seam instead of owned once.

### D20 — The Contract has one owner

`references/finding-format.md` is the only place the finding format is
defined — the single contract file D1's amendment (#12) created, which this
decision completes. The packet derives its FINDINGS section by pasting that
file's contract section verbatim at assembly time — the packet still stands
alone, but the copy is mechanical, so the contract cannot drift between
owner and packet. The templates carry standing isolation rules only; format
and delivery are not restated in them, and CI rejects a template that
restates the format — the inverse of #12's verbatim-paste lock, which this
decision replaces.

**Why.** The format had more than one owner. Before #12 it was restated in
five places, and D17's header was missing from all three templates. By the
rebase base (#12) the whole format had been pasted into every template
verbatim — the copies were equal, but every format change was a five-file
manual edit under a lock that only compared the pasted block, and the
delivery command was doubled: the template and the packet carried two
contradictory commands both labelled "exact".

**Rejected.** Generated templates (one body, three stamped variants): a
build step for three files, and hc still reads static files. **Rejected.**
Keep full bodies and rely on the staleness check alone: 290 lines of
duplicate text stay under sync-by-hand.

### D21 — Template staleness is checked on disk

`check-templates.sh` byte-compares the installed template files against the
shipped ones (cmp). hc's listing is kept only as the visibility proof — a
copy hc cannot see is still reported. `locate-templates.sh` owns the
candidate order (APPDATA → XDG → ~/.config) shared by install and check, so
the check verifies the directory the install wrote.

**Why.** Measured: `hc templates --json` exposes only name, command and
description, so a frontmatter-only check was structurally blind to the
body — where the format, the spec-quote rule and the delivery clause live.

**Rejected.** A body hash in frontmatter: hc would still have to pass the
field through, and it does not. **Rejected.** A second probe in
check-templates: the candidate order would exist twice, and the check could
verify a directory the install did not write.

**Amended 2026-11-16 (round 2).** The install's own read-back — a second
`hc templates --json` name-grep — now delegates to `check-templates.sh`, so
the hc-visibility probe has one home too; the same argument D21 made for the
directory order applies to it.

### D22 — The delivery clause belongs to the packet

One exact delivery command per packet kind, defined in `task-packet.md`.
Templates carry none. **Amended (D26):** the tag is `<AXIS>-<LENS> DONE`.

**Why.** The template and the packet shipped two different commands, both
instructing the reviewer to use it "exactly". Delivery is transport, not
contract; the packet is the thing that knows the round, the parent address
and the findings path.

**Rejected.** Unify on the template's `REVIEW DONE:` wording: the packet's
round-2 variant was already parameterised by lens and round; the template's
was not.

### D23 — The baseline snapshot is a shipped script

`scripts/snapshot-baseline.sh` implements the throwaway-index snapshot
(D8's mechanism) and prints `BASE=` and `SNAP=`. SKILL.md states the
invariants and calls the script; the fixture's Case C invokes it, so CI
tests the artifact a reviewer runs.

**Why.** The mechanism existed in six representations (SKILL.md twice, the
command file, troubleshooting, this document, and a Python
re-implementation inside the fixture), one of which had drifted into
self-contradiction: the Never list attributed the snapshot's purpose to
`git stash create -u`, the mechanism §1 forbids.

**Rejected.** Make the script manage ROUNDS_DIR too: baseline-file writing
is controller orchestration, not snapshotting; the script's interface stays
two lines.

### D24 — The fixture is tracked, and CI stops asserting wording

The fixture lives in `tests/fixture/` — outside `skills/`, so junction
mirrors and `npx skills add` do not carry it — and CI runs it in `fixed`
mode (every case against the corrected module). Prose greps that assert
sentence wording (`did not converge`, `Spec axis: NOT RUN`, the L1/L2/L3
tokens) are gone. Kept: the Contract strings (D17's byte-identity), the
twelve-smell inventory and its two binding rules (D4), the install-path
greps.

**Why.** The fixture proving the process guarantees was gitignored —
cloners got no tests — while CI asserted prose whose meaning could change
silently and whose wording could break it noisily.

**Rejected.** Put the fixture under `skills/cross-review/tests/`: the
junction mirror would copy tests into `~/.codex/skills` and `npx skills
add` would install them to users.

### D25 — Per-agent Transport facts have one home

`references/agents.md` owns every per-agent fact: launch line, prompt mode,
status reporting, dialogs, paste behaviour, friction. SKILL.md §4–§5 and
`troubleshooting.md` keep the transport-agnostic rules and point at the
registry for the specifics. The behaviour-matrix example is folded into the
registry's measured notes and deleted.

**Why.** The most volatile facts in the toolkit (agent CLIs change
constantly) had four homes with cross-references already stale in both
directions — one example claimed the registry lacked a dialog the registry
had recorded.

**Rejected.** Keep the matrix as a dated measurement log: a second registry
by another name, still drifting.

### D26 — Findings are named and delivered by axis and lens

The findings file is `<axis>-<lens>.md` and the delivery tag is
`<AXIS>-<LENS> DONE`.

**Why.** The default panel fields two Skeptics (`Skeptic@Correctness`,
`Skeptic@Spec`). A `<lens>.md` path has them overwrite each other, and a
`<LENS> DONE` tag makes two deliveries indistinguishable. Found by dogfooding
the protocol against itself, not by a theoretical review.

**Rejected.** `<lens>.md` plus a per-panel suffix the controller invents:
implicit, easy to forget, and the protocol would stop being mechanical.

### D27 — The delivery line is untrusted; the header is the identity

The controller verifies each report's `AXIS:`/`LENS:` header against what it
dispatched, and the final report names the panel's composition — each
reviewer's transport and model family.

**Why.** Measured: one panel's transport cross-wired two reviewers and a pane
delivered another pane's report under its own name (agents.md, opencode
entry; troubleshooting). The header survived the cross-wiring; the delivery
label did not. And agent CLIs pick models quietly, so a reader cannot
discount a same-family panel they cannot see.

**Rejected.** Trusting delivery labels: the label is transport data, and the
transport is the thing that failed.

**Amended 2026-12-19 (D29).** The panel declaration uses actual model identity
from run-tied runtime evidence, not CLI names; unknown identities declare
`CROSS-MODEL UNVERIFIED` and `REVIEWER FAMILIES: N` is reported separately.

## Decisions from trusted cross-review

Added 2026-12-19, implementing `docs/specs/trusted-cross-review.md`. The
earlier decisions remain as history; where they conflict, these amendments and
the ADR govern.

### D28 — Run-local state separates Findings from Observations

Each run uses a unique atomic directory `<git-dir>/cross-review/runs/<run-id>/`
with `run.json`, raw reviewer Markdown under `round-N/`, and an optional
`report.md`. `scripts/run_state.py` is the mechanical owner: init, preflight
test command, report import preserving raw bytes, incomplete evidence,
controller-issued Finding IDs, merge/split by Observation re-association,
per-axis Rulings, Fix Authorizations, snapshot-backed Resolutions, model
identity record, Integration Gate, and stable JSON/Markdown export. Writes are
atomic and retries are idempotent.

A Finding is an underlying defect with a run-local stable ID; an Observation is
one reviewer's report in one round/location/axis/lens and is immutable. Location
is a clustering hint, never identity (ADR 0001). A Ruling belongs to
`(finding, axis)`; an axis verdict uses only its own Rulings. A Resolution
belongs to an accepted Finding and moves through `OPEN`, `PARTIAL`, `NOT_FIXED`,
`FIXED` only on controller-confirmed snapshot evidence. Missing, malformed, or
timed-out reports are incomplete Observations, never clean.

**Why.** Acceptance scenarios 1-3 and 9: two defects on one line stay separate,
a moved defect keeps identity, cross-axis corroboration counts once without
erasing independent Standards rejection, incomplete coverage is visible, and
retried commands cannot duplicate state.

**Rejected.** Semantic auto-merge by `file:line`: it merges distinct defects
and breaks when lines move. **Rejected.** Reviewer-owned JSON IDs: reviewers
keep the Markdown contract while the controller owns structured state.

### D29 — Model identity needs runtime evidence

A versioned exact-pair family registry (`references/model-families.json`) and
`scripts/model_identity.py` record requested and actual identities separately.
Only runtime output or an exported session tied to this run establishes actual
identity; explicit `--model`, CLI names, defaults, catalogs, OSC status/titles,
prefixes, and memory establish only requested identity or nothing. Conflicts are
retained and actual identity wins. Panel declaration is `CROSS-MODEL VERIFIED`
(every participant actual known and every reviewer differs from the controller),
`SAME-FAMILY` (known shared family), or `CROSS-MODEL UNVERIFIED` (absent,
unknown, or inconsistent); `REVIEWER FAMILIES: N` is reported separately.
Unknown identity never blocks a local review. Captured formats are established
by small real probes (currently OpenCode run/session and Codex exec/session
JSONL); unsupported L2/L3 paths remain unverified.

**Why.** Acceptance scenario 4 and GLOSSARY vocabulary: a CLI name or requested
flag cannot tell the reader which model actually reviewed the change.

**Rejected.** Inferring families from model-name prefixes or CLI names: the
registry is exact-pair and versioned, and unknown stays unknown.

### D30 — Evaluation lives outside skill installation

`evaluation/` is repository-only and deliberately outside `skills/`. It holds
twelve cases (eight defective, two clean, two tempting-but-correct traps), each
with base/changed trees, allowlisted inputs, executable validation, and a frozen
oracle. The runner materializes only allowlisted reviewer inputs into an isolated
scratch git repo and exposes a two-object BASE/SNAP diff; validation scripts,
expected fixes, and oracles remain evaluation-side and never enter scratch. The
independent scorer reads run JSON only after controller Rulings and requires
complete coverage of declared required axes; missing coverage or NOT RUN is
incomplete, never clean. The primary comparison holds controller, intent, scope,
packet, axis/lens, and panel size fixed while changing reviewer family;
single-reviewer is a cost baseline. At least three repetitions retain per-run
variance and model provenance. Primary metrics count underlying Findings
(accepted matching axis observation = TP, accepted unmatched = FP,
unmatched/rejected oracle or required-axis `NOT RUN` = FN). A live baseline is
`NOT RUN` with missing evidence unless authenticated real CLIs run; results are
never simulated.

**Why.** Acceptance scenario 8; model-behaviour measurement stays out of CI and
never contaminates product docs or installed skills.

### D31 — Review-only default and scoped Fix Authorization

`/cross-review` defaults to review-only and ends with `Integration Gate: NOT
RUN` plus `REVIEW COMPLETE`, never a claim that every finding is fixed. `--fix`
only enables a post-report selection step: no selection, no interaction, or
unclear scope means no code change. Each authorization names current accepted
Findings, exact paths, and intent; new findings, changed root cause, expanded
paths, or changed intent require a new authorization. Controller resolutions
require snapshot-backed evidence and the helper rejects paths outside the
authorization. A partial fix loop ends with `FIX LOOP COMPLETE — X of Y fixed`
and leaves other accepted Findings `OPEN`.

**Why.** Acceptance scenarios 5 and 6; authorization is scoped permission, not
mode-wide permission to edit.

### D32 — Integration Gate is a separate cumulative phase

Any run that changed code requires the gate after delta convergence; pure
review-only does not. It is not a Round or Axis, never reruns Spec or Standards,
and never overwrites their verdicts. It diffs original `BASE` against final
`FINAL_SNAP`, verifies controller-confirmed Resolutions, runs the complete
preflight-verified project test command, and uses one preferably fresh
`Skeptic@Correctness` reviewer with `FRESHNESS: FRESH` or `REUSED` disclosed.
Results are `PASS`, `FAIL`, `INCOMPLETE`, or `NOT RUN`; test failure or a
confirmed regression is `FAIL`, missing/timed-out/insufficient evidence is
`INCOMPLETE`, and any later code change invalidates the old result to `NOT RUN`.
A gate `PASS` may retain unfixed accepted Findings `OPEN`.

**Why.** Acceptance scenario 7: two clean deltas can still interact; targeted
tests never replace the complete test command.

### D33 — One documented controller protocol and deterministic integration

`SKILL.md` owns the end-to-end controller flow and explicitly uses
`run_state.py`, `model_identity.py`, `evaluation/` (repository checkout), and
the gate helpers. Legacy contradictions were resolved: same-family panels are
declared `SAME-FAMILY` rather than silently downgraded or blocked; controller
may `hc kill`/`hc rm` only a never-delivered launch (`first_message.sent:
false`); all review scopes use two-object `BASE`/`SNAP` (or two-snapshot) diffs;
packets have six ingredients plus the pasted contract; the single-skill
topology is documented; `.review/` and old `review-agent` references are marked
historical; review-only is the default in both READMEs; controller notes use
Finding/Observation/per-axis Ruling/Resolution; the agent registry records
model-evidence capture; round-two packets carry controller-issued Finding IDs
and prior state, and the Integration Gate has its own packet.

CI validates the new scripts, Python compilation, documentation contracts,
deterministic helper/corpus/scorer tests, fixture runners under `sh` and `pwsh`,
and a deterministic end-to-end protocol suite that also asserts the existing
snapshot, template, and fixture checks remain green (acceptance scenario 10).
The suite has a PowerShell runner so the Windows path is exercised without
Bash-only assumptions in the new helpers. Live model matrices are not CI work
and are never fabricated.

## Known limits

- The read-only contract is an instruction plus a scoped allow-list, not a
  sandbox. Check `git status` after every round.
- L2 has no status reporting and no human watching, so a stalled reviewer is
  only visible by timeout.
- Model behaviour is not asserted by any test. Only the protocol's shape and
  the process guarantees are.
- Windows folder-trust dialogs cannot be pre-granted by the skill; they are
  avoided by choosing a reviewer that does not raise them.
- A reviewer that reports a real defect with a wrong worked example can still
  mislead an author who transcribes it. Re-derivation is the only defence.
- Runtime-evidence parsers exist only for the captured OpenCode run/session and
  Codex exec/session formats; L3 screen/status and other agent formats remain
  `CROSS-MODEL UNVERIFIED` until a real probe establishes them.
- A live evaluation baseline remains `NOT RUN` unless authenticated real CLIs
  are available; recorded smoke attempts retain their observed `NOT RUN` and
  `INCOMPLETE` reasons rather than a simulated score.

## Verification

One fixture, three cases, standard library only (this machine has Python
3.15.1 and no pytest), tracked at `tests/fixture/` and run by CI in `fixed`
mode (every case against the corrected module; plain mode is RED on A and B
by design — the planted defects prove the tests detect them). Case C
exercises the shipped `scripts/snapshot-baseline.sh`, so CI tests the
artifact a reviewer runs, not a re-implementation of it:

| Case | Asserts | v1 | v2 |
|---|---|---|---|
| A | cancellation guard, P1 at the guard line | passes | must pass |
| B | unrounded refund → Spec-axis P1 quoting the spec | cannot produce | must produce |
| C | dirty tree + untracked file → no commit, snapshot baseline | fails | must pass |

Case B is the load-bearing one, with a caveat stated plainly: it proves the
defect is real, that a check against the spec is what detects it, and that a
correct implementation closes it. It does **not** prove a panel reports it --
that needs a model to run, and no test here asserts model behaviour. What is
automated is the defect and the process guarantees; the panel's coverage stays
a manual check.

The trusted protocol adds deterministic suites, all standard library and never
invoking model CLIs: `tests/run_state` (Findings/Observations/rulings/
authorization/gate), `tests/model_identity` (captured fixture declarations),
`tests/evaluation` (corpus/isolation/scorer/report/live policy), and
`tests/protocol` (end-to-end helper flow plus acceptance scenario 10 checks that
the shipped snapshot, template, and fixture tests remain green, with a
PowerShell runner). CI also runs `compileall`, shell syntax checks, and
`git diff --check` locally in the verification recipe.

## Measured facts

Verified on this machine while designing, not read from documentation:

- A temporary-index snapshot tree captures both a modified tracked file and a
  newly created untracked file, and produces a correct two-file delta between
  two snapshots, while leaving the real index and working tree untouched.
- `git stash create -u` does **not** work as a baseline: it snapshots the
  already-changed tree, so `git diff $sha` is empty, and `git diff <commit>`
  omits untracked files regardless.
- Python 3.15.1 is present; pytest is not.
- `codex exec`, `opencode run`, and `claude -p` are all present.
- `hc 0.1.21`, with `$HC_TERMINAL_ID` set, so L3 is live in this environment.
- On 2026-12-19 local capability probes captured OpenCode v2.6.4
  `opencode-go/kimi-k3.1-pro` and Codex CLI 0.169.0
  `custom/deepseek-v4.1-flash` field shapes into `tests/model_identity/fixtures`;
  the Claude Code probe failed before producing evidence, so no Claude parser is
  claimed. Live evaluation smoke runs recorded `NOT RUN` / `INCOMPLETE` reasons
  only; the full 108-run matrix remains `NOT RUN`.
