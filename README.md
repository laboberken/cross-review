# cross-review

A review toolkit for coding agents: one skill that makes code review a
cross-model exercise instead of a model grading its own homework.

[`cross-review`](skills/cross-review/SKILL.md) states the change's intent,
dispatches independent reviewer agents on different model families as parallel
panes in one Herdr tab, records requested and actual model identity, owns a
run-local state of Findings, Observations, per-axis Rulings, and
snapshot-backed Resolutions, and re-reviews only the delta. It defaults to
**review-only**; `--fix` enters an explicit selection and authorized-fix loop,
and any code change finishes with a separate cumulative Integration Gate. The
finding contract it holds its reviewers to — P0–P3 severities, a `No findings.`
sentinel, and the rules that stop a reviewer from inventing its own evidence —
lives beside it as
[`references/finding-format.md`](skills/cross-review/references/finding-format.md).

> **Upgrading from v2.** There used to be a second skill, `review-agent`, that
> held the contract. It is gone: install this repository again, and remove any
> `review-agent` you installed from it. Codex's own built-in `review-agent` is
> a different thing and should be left alone. Old templates that used a
> pre-runs findings location are stale; reinstall the templates below.

## Why cross-model review

Most "review this" prompts review with the same model that wrote the code.
That is the weakest form of review available: the reviewer shares the author's
blind spots. A clean context does not fix that — a different model does.

Measured on a single diff, same lens, same packet:

| Location | Claude Code | Codex | Verdict |
|---|---|---|---|
| a cancellation guard that only blocked one of four post-warehouse states | P1 | P1 | agreed, same line |
| a refund helper that can return a negative amount | P3 | P2 | agreed, **severity differs** |
| new public functions shipping without tests | P2 | P2 | agreed |
| half-cent rounding inconsistent on binary floats | P2 | — | **Codex missed it** |
| the project's money rule contradicting its own price helpers | P2 | — | **Codex missed it** |
| an unrelated file deleted in the same diff | P2 | P2 | both caught it |

**The union is the finding set, not the intersection.** Neither panel alone
was the answer. (The measured sessions behind this table predate the trusted
protocol's runtime-identity requirement; CLI names in old examples are not
actual model-identity evidence.)

## Installation

Install everything in the toolkit:

```bash
npx skills add https://github.com/laboberken/cross-review
```

`npx` puts the skills under `~/.agents/skills/` and links them into each agent
directory it detects. That is **only the first of two steps**: it installs
skills, and the reviewer templates described below are not skills, so it does
**not** install them.

The Python helpers (`scripts/run_state.py`, `scripts/model_identity.py`) use
the standard library only and run unchanged from PowerShell or a POSIX shell.
Python 3 is required. Existing shell scripts (`snapshot-baseline.sh`, template
install) run under `sh`; on Windows, Git for Windows provides it, and the
template installer also has a PowerShell script.

### Second step: the reviewer templates

The templates carry the read-only contract every reviewer runs under, plus each
agent's launch line. They live in herdr-core's own config directory, which
`npx` knows nothing about. There is one per agent — `reviewer` (Claude Code),
`reviewer-codex`, and `reviewer-opencode`.

```bash
# macOS / Linux
sh ~/.agents/skills/cross-review/scripts/install-templates.sh
```

```powershell
# Windows
pwsh -File "$env:USERPROFILE\.agents\skills\cross-review\scripts\install-templates.ps1"
```

The script probes for the directory `hc` actually reads, copies into it, then
reads back through `hc templates` and fails if the copies are not visible — a
template installed where `hc` does not look used to report success and change
nothing. `--dry-run` prints the paths it would use without writing.

Confirm the result yourself:

```bash
hc templates     # reviewer's command must say Edit(.git/cross-review/**)
```

A `Write(...)` rule looks right but is not: the Claude Code CLI ignores
`Write(...)` allow-rules and needs `Edit(...)`, which covers every
file-editing tool. If the listing still shows the old v1 allow rule, you have a
stale template. Reinstall with this repository's script; the skill's own
`check-templates.sh` preflight refuses to dispatch against a stale contract.

Or install by hand. Claude Code reads `~/.claude/skills` natively; opencode
reads it as a compatibility source; Codex reads `~/.codex/skills` only, so the
shared skill directory is mirrored there.

```bash
git clone https://github.com/laboberken/cross-review.git
cp -r cross-review/skills/* ~/.agents/skills/
sh ~/.agents/skills/cross-review/scripts/sync-codex-skills.sh
```

Windows PowerShell:

```powershell
git clone https://github.com/laboberken/cross-review.git
Copy-Item cross-review\skills\* "$env:USERPROFILE\.agents\skills\" -Recurse
pwsh -File "$env:USERPROFILE\.agents\skills\cross-review\scripts\sync-codex-skills.ps1"
```

Optionally install the slash command:

```bash
mkdir -p ~/.config/opencode/commands
cp ~/.agents/skills/cross-review/commands/cross-review.md ~/.config/opencode/commands/
```

Restart your agent, or run `/reload`.

## Usage

```bash
/cross-review                            # working tree vs HEAD, review-only
/cross-review --quick the auth module    # one Skeptic@Correctness, cheapest transport
/cross-review --fix the login fix        # report first, then explicit selection step
/cross-review HEAD~3..HEAD
```

Or ask in plain language: "review this change with a different model", "run an
adversarial review of the login fix".

`/cross-review` defaults to **review-only**: it exports a report ending with
`REVIEW COMPLETE` and `Integration Gate: NOT RUN`, and never changes reviewed
code. `--fix` is not permission to fix everything: after the report it asks
which accepted Findings, exact paths, and intended change the user authorizes.
No selection, no interaction, or unclear scope means no code changes. There is
no mode that authorizes fixing every finding.

### How the panel works

1. The controller states the **intent** and what is out of scope, and checks
   the repository's own rules for contradictions.
2. It finds a **spec source** by working a six-step ladder — what you said,
   what it already has in context, commit messages, a repository declaration,
   a convention scan, then asking once. No spec means the Spec axis is skipped
   and said to be skipped, never reported as passing.
3. It assigns each reviewer one **axis** and one **lens** as a pair, and sizes
   the panel by **risk** — public API, money/permissions paths, a failing
   test, an area you named — rather than by line count.
4. It snapshots the working tree without a commit, initializes a unique run
   directory `<git-dir>/cross-review/runs/<run-id>/` (`run_state.py init`),
   records the complete preflight-verified test command, and keeps the default
   `review-only` mode unless `--fix` was supplied.
5. It creates one Herdr tab and adds one **pane per reviewer** (or L2 print
   processes, or an L1 subagent), tracking requested launch metadata and
   capturing supported runtime evidence from this run. `model_identity.py`
   produces the panel declaration — `CROSS-MODEL VERIFIED`, `SAME-FAMILY`, or
   `CROSS-MODEL UNVERIFIED` — plus `REVIEWER FAMILIES: N`, and
   `run_state.py record-model-identity` stores it.
6. Each reviewer writes raw Markdown to
   `<git-dir>/cross-review/runs/<run-id>/round-<N>/<axis>-<lens>.md`, opening
   with the `AXIS`/`LENS` header. The controller imports each report preserving
   raw bytes, maps its Observations to controller-issued **Finding** IDs, and
   records one **Ruling** per `(Finding, axis)`: accepted, rejected, or
   deferred. Location is evidence and a clustering hint, never identity.
   Missing, malformed, or timed-out reports are recorded as incomplete
   coverage, never `No findings.`.
7. Review-only exports the report and stops. With `--fix`, accepted Finding IDs
   are shown and the user makes an explicit selection; `run_state.py
   authorize` records the Finding IDs, exact paths, and intent. Only
   authorized paths change. The controller snapshots again and confirms
   `OPEN` / `PARTIAL` / `NOT_FIXED` / `FIXED` Resolutions from snapshot-backed
   evidence; a reviewer's FIXED claim is only an observation. The next round
   reviews **only the delta** between snapshots, with controller-issued
   Finding IDs and prior state in the packet. A round that accepts no new
   findings ends the loop; the 3-round cap is a backstop that says so when it
   is hit.
8. **Any code change requires the separate Integration Gate** after delta
   convergence. It is not a Round or Axis: it checks the cumulative
   `git diff BASE FINAL_SNAP`, verifies controller-confirmed Resolutions, runs
   the complete preflight-verified project test command (targeted tests never
   replace it), and uses one preferably fresh `Skeptic@Correctness` reviewer
   whose `FRESHNESS: FRESH` or `REUSED` is disclosed. Results are `PASS`,
   `FAIL`, `INCOMPLETE`, or `NOT RUN`; a later code change invalidates a stale
   `PASS`, and a `PASS` never hides accepted findings that remain `OPEN`.

Nothing is committed: the baseline is a tree snapshotted through a throwaway
index, so a review works on a dirty tree and leaves `git log` untouched. Run
state, raw reports, and the generated report live inside `.git/`, so they never
appear in `git status`. Helper retries are idempotent and state writes are
atomic.

### Axes and lenses

An **axis** is what counts as a standard. A **lens** is how a reviewer
challenges. Every reviewer gets one of each.

| Axis | Asks |
|---|---|
| **Correctness** | Does the change do what it claims without breaking anything? |
| **Spec fidelity** | Does it do all of what the spec asked, and nothing it did not? |
| **Coding standards** | Does it follow the repo's documented standards and the smell baseline? |

| Lens | Challenges |
|---|---|
| **Skeptic** | correctness and completeness — what breaks, what is unhandled, what is believed but unproven |
| **Architect** | structural fitness — does the design serve the goal, where do the couplings hurt, what breaks under scale |
| **Minimalist** | necessity and complexity — what can be deleted, what is being solved prematurely, what is the simplest path |

### Transports

The protocol is the same at every rung; only how a reviewer starts changes.

| Rung | When | What it is |
|---|---|---|
| **L3** | inside Herdr | Visible panes — steerable, askable afterwards |
| **L2** | a cross-model CLI is installed | Print mode (`codex exec`, `opencode run`, `claude -p`). Cheap |
| **L1** | neither | A same-harness subagent; without run-tied actual evidence it is `CROSS-MODEL UNVERIFIED`, and only actual shared family is `SAME-FAMILY` |

Model identity always requires runtime evidence from this run. CLI names,
requested `--model` flags, configured defaults, catalogs, OSC titles/status,
and name prefixes never prove actual identity or family. Unknown identity does
not block a local review; the panel declaration says so visibly. Supported
captured formats currently cover OpenCode run/session JSON and Codex
exec/session JSONL; unsupported L2 formats and L3 screen/status paths remain
`CROSS-MODEL UNVERIFIED` until a real probe establishes them.

CI-gated review, PR publishers, and workflow-specific transports are **out of
scope** for the review product. This is a local, human-driven tool; L2 exists
because it is the cheap local path. This repository's own validate workflow
only tests the toolkit's scripts, fixtures, and contracts.

### Agents

`skills/cross-review/references/agents.md` is the registry: how to launch each
agent as a reviewer, whether it reports status, how it takes a prompt, what
startup dialogs it raises, and which captured runtime evidence can prove its
actual model identity. Verified for Claude Code, Codex, and opencode; unverified
entries for `dsh-tui`, `dsh`, and `pi`.

Each agent needs its own herdr-core template, because the template carries
both the read-only contract and that agent's launch line.

### Evaluation

The repository-only `evaluation/` tree is deliberately outside `skills/` and is
never installed by `npx`. It holds twelve isolated cases with allowlisted
reviewer inputs, evaluation-side executable validation, and frozen hidden
oracles; validation scripts, expected fixes, and oracles never enter the
reviewer scratch repo or packet, which reviews the two-object BASE/SNAP diff.
An independent scorer reads run JSON only after controller Rulings exist and
requires complete coverage of declared required axes. The primary comparison
holds controller, intent, scope, packet, axes/lenses, and panel size fixed while
changing reviewer family, with equal-size same-family and cross-model panels, a
separate single-reviewer cost baseline, at least three repetitions, and per-run
variance plus model provenance. A live baseline is `NOT RUN` with its observed
reason unless authenticated real CLIs are available; it is never synthesized.
See [`evaluation/README.md`](evaluation/README.md).

## Safety valves

The skill stops and reports instead of dispatching when:

- The repository's rules contradict each other. Reviewers read the rules the
  same way the rules are broken, so this is the controller's job.
- At L3, `check-templates.sh` reports a stale template. Reinstall or ask
  before overwriting a locally edited template.
- The complete preflight-verified test command cannot be run. For changed
  code, the Integration Gate is then `INCOMPLETE`, never satisfied by a
  targeted test.
- A reviewer's report contains a number that no command produced. The
  controller re-derives every number before acting on it.

Unknown model identity and a known shared family do not block a local review:
the report declares `CROSS-MODEL UNVERIFIED` or `SAME-FAMILY` respectively
instead of hiding it. The skill never edits reviewed code in review-only mode,
before explicit selection, or outside a Fix Authorization.

The skill never closes, kills, or removes a reviewer's terminal or tab; the
user closes them so the transcript stays readable. The sole exception is
discarding a launch that never delivered its task (`first_message.sent: false`)
after clearing a startup dialog, so it can be relaunched without a transcript
to lose.

## Repository layout

```text
.
├── skills/
│   ├── cross-review/
│   │   ├── SKILL.md                 # name: cross-review; controller protocol
│   │   ├── references/
│   │   │   ├── axes.md              # Correctness / Spec / Standards + smells
│   │   │   ├── finding-format.md    # the contract every reviewer reports in
│   │   │   ├── lenses.md            # Skeptic / Architect / Minimalist
│   │   │   ├── spec-sources.md      # the six-step spec ladder
│   │   │   ├── agents.md            # agent registry, friction, evidence
│   │   │   ├── model-identity.md    # requested/actual identity rules
│   │   │   ├── model-families.json  # versioned exact provider/model families
│   │   │   ├── task-packet.md       # standalone reviewer packets + gate packet
│   │   │   └── troubleshooting.md   # measured failure modes
│   │   ├── commands/cross-review.md # slash command
│   │   ├── templates/               # herdr-core reviewer templates
│   │   ├── examples/                # measured sessions (historical notes)
│   │   └── scripts/                 # snapshot, install, check, run_state, model_identity
├── evaluation/                      # repository-only hidden-oracle evaluation
├── tests/                           # deterministic fixtures and helper suites
├── docs/
│   ├── specs/trusted-cross-review.md # trusted protocol specification
│   ├── adr/0001-separate-findings-from-observations.md
│   ├── design.md                    # decisions and current state
│   └── agents/                      # tracker, triage labels, domain layout
├── GLOSSARY.md                      # domain vocabulary
├── AGENTS.md                        # repo rules (CLAUDE.md imports it)
├── .github/workflows/validate.yml   # deterministic repo validation
├── README.zh-CN.md
├── LICENSE
└── README.md
```

## License

MIT. See [LICENSE](LICENSE).
