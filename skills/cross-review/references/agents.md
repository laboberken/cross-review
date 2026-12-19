# Agent registry

How to start each coding agent as a reviewer under `hc`.

The **protocol is agent-agnostic**: the packet is text, the delivery clause is
text, and the finding format is text. Only the agent-specific facts below vary
per agent, and they all live here.

| Field | Meaning |
|---|---|
| `command` | how to start it interactively (L3), including Windows specifics |
| `print` | how to run it as a one-shot reviewer (L2), when it has one |
| `prompt` | how it takes the task — `argv` or `stdin` |
| `status` | whether it reports agent status (OSC 7501), and whether that is verified |
| `dialogs` | startup dialogs that block the first message, and how to clear them |
| `friction` | how much babysitting it costs at L3 — see the ladder below |
| `model evidence` | which captured runtime format, if any, can prove actual identity |

## Prefer the lowest-friction agent

Friction is not uniform, so the default reviewer is chosen by it rather than
by brand. **opencode is the default on Windows**: it reports status and raises
no startup dialogs observed. Codex is the fallback when its built-in copy of
the review contract matters more than control — it reports no status and its
paste needs a second Enter, so it cannot be waited on by name.

| Agent | Friction | Why |
|---|---|---|
| opencode | **low** | reports status, no dialogs, `argv` prompt. Measured: two panes dispatched, both ran to a report, **zero keystrokes** |
| claude | **medium** | reports status, but a folder-trust dialog blocks the first message on an unseen directory |
| codex | **high** | no status, folder trust **and** an unsubmitted paste. Measured: two panes dispatched, **neither ran** — one held at the trust panel, the other at `[Pasted Content N chars]` with `Context 0% used`. At least one keystroke per pane, and a pane that needs it looks identical to one that is working |
| others | unknown | try, then record what you measured |

The friction column is not about preference. A high-friction agent costs a
human keystroke at exactly the moment nobody is watching, and the failure is
silent: `hc ls` reports `live`, `status: working`, and only `hc get`'s token
counter (`0 in | 0 out`) or the screen reveals that nothing was delivered.
Prefer **lowest friction among agents whose model family differs from yours** —
cross-model outranks friction, but friction decides the tie.

## The contract every reviewer must satisfy at L3

1. Runs as an **interactive TUI**, not a one-shot print mode. A one-shot mode
   (`claude -p`, `codex exec`) never reports status and cannot be watched or
   steered.
2. Takes the task **as a prompt argument**, so the first message is delivered
   with the launch.
3. Has a **shell tool**, so it can run `hc send <parent> "<result>"`.
4. **Respects its working directory**, so relative paths in the packet resolve
   against the reviewed repository.

An agent that does not report status still works: `hc wait <t>` then waits for
the process to exit instead of for a status change, and `hc read <t>` still
returns the output. Status reporting only makes the wait nicer.

At **L2** the contract is looser: a print-mode run needs no status, no shell,
and no stdout discipline beyond writing its findings file. It cannot report
back, so the controller reads the findings file after the process exits.

## Record requested and actual model identity

For every controller and reviewer, record transport, CLI/version, exact argv,
session ID when available, requested provider/model/variant, launch evidence,
and raw runtime evidence references. Use `references/model-identity.md` and
`scripts/model_identity.py` to produce the panel declaration and
`REVIEWER FAMILIES: N` count, then record the result in run state with
`run_state.py record-model-identity`.

An explicit model flag is only **requested** identity. Neither the CLI names in
this registry nor their defaults, catalogs, OSC status, titles, prefixes, or
name prefixes prove **actual** identity or family. Actual identity requires
runtime output or an exported session tied to this run. The currently supported
captured formats are OpenCode run/session JSON and Codex exec/session JSONL;
unsupported L3 and other L2 paths stay UNVERIFIED. Unknown identity does not
block the review.

If requested and actual identities conflict, preserve the conflict and use the
actual identity. If runtime evidence conflicts with itself or the session,
leave actual identity unknown rather than guessing.

### Capturing model evidence per agent

- **opencode (L2)**: redirect `opencode run --format json` stdout to
  `reviewer.jsonl` (`opencode-jsonl`), and export the matching session as
  `reviewer-session.json` (`opencode-session`) with
  `opencode session export <sessionID>`. The run JSONL proves session binding;
  the exported assistant message establishes the actual provider/model.
- **codex (L2)**: redirect `codex exec --json` stdout to `reviewer.jsonl`
  (`codex-jsonl`), and reference the matching rollout JSONL whose filename
  contains the returned thread ID under `$CODEX_HOME/sessions/` (normally
  `~/.codex/sessions/`) as `codex-session`. The exec JSONL proves session
  binding; the session JSONL establishes provider/model.
- **claude**: requested model flags and CLI output are recorded, but no
  successful captured model-identity format is supported yet (the local probe
  failed before producing evidence), so Claude panels remain
  `CROSS-MODEL UNVERIFIED` until a real probe establishes a parser. Do not
  promote `--model` or the CLI name to actual identity.
- **L3 interactive panes (all agents)**: screen text, OSC titles/status, and
  the launch command are not model identity evidence. Until a real captured
  format is added for an L3 path, L3 panels are `CROSS-MODEL UNVERIFIED`.
- **dsh-tui, dsh, pi, other CLIs**: no supported runtime evidence format yet;
  record requested metadata and treat actual identity as UNKNOWN / UNVERIFIED
  unless `references/model-identity.md` gains a probed format.

## Registered agents

### claude (Claude Code)

- **command**: `claude.cmd` — the Windows npm shim. The npm bin directory also
  contains a bash shim named `claude`, which is what resolves when the command
  runs through `sh` (as templates do). Both work.
- **print**: `claude -p "<PACKET>"` with `--allowedTools` scoped as below. Use
  at L2 only. Do **not** use it at L3 — it never reports status. Print mode
  must also allow the read and run tools the packet needs (`Read Grep Glob
  Bash`): allowed only to edit, the run stalls with nothing to approve
  (measured: 14 minutes, no output, no findings file).
- **prompt**: `argv`. Verified.
- **status**: reports `app: "claude-code"` with `idle`/`working`/`done`.
  **Verified** — `hc wait` captures a turn boundary reliably.
- **dialogs**: **folder trust** on a directory Claude Code has not seen before.
  It blocks the first message and `hc run` reports `first_message.sent:
  false`. The preselected option is "No, exit", which is why `down` comes
  first: clear it with `hc keys <t> down` then `hc keys <t> enter`; the grant
  persists, so re-dispatch and the task goes through.
- **permissions**: scope the write access with an **Edit** rule, e.g.
  `--allowedTools "Read Grep Glob Bash Edit(<git-dir>/cross-review/**)"`.
  `Write(<path>)` is not matched by file permission checks (measured: the CLI
  warns and ignores it); Edit rules cover every file-editing tool.
  Claude Code will not prompt for allowed tools, so a reviewer never stalls on
  a permission prompt.
- **notes**: `--permission-mode plan` makes it read-only but also prevents it
  from writing its findings file, so it is not a substitute for scoping
  `Write`.
- **model evidence**: no supported captured actual-model format yet; requested
  `--model` and CLI output are recorded but remain `CROSS-MODEL UNVERIFIED`.

### codex (Codex CLI)

- **command**: `codex` — the npm shim (`npm i -g @openai/codex`), verified at
  `codex-cli 0.169.0`. It is on PATH through the npm bin directory. The Codex
  desktop app installs a separate copy under
  `%LOCALAPPDATA%\OpenAI\Codex\bin\<hash>\codex.exe`, where `<hash>` changes
  on every update, so that path cannot be used directly; the npm copy is the
  stable one.
- **print**: `codex exec "<PACKET>"` — verified present on this machine. Reads
  stdin when the prompt is `-`. Use this for L2 only; at L3 it cannot be
  watched or steered. `codex review` is a different, narrower print mode and is
  not this protocol.
- **prompt**: `argv`.
- **status**: **does not report agent status.** `hc get` shows `status: null`
  and `turn` stuck at 1 even while it is working. Consequence: `hc wait <t>`
  cannot detect a turn boundary — it waits for the process to exit, and the
  TUI stays alive at its prompt after finishing, so the wait only ever times
  out. **Collect a Codex review by waiting for its report message**, not by
  waiting on the terminal.
- **paste**: `hc send` pastes the task but does **not** submit it. Codex shows
  the text as `[Pasted Content N chars]` in its input box and waits. Send
  `hc keys <t> enter` once to submit. Claude Code, by contrast, submits the
  paste itself — the difference is per agent, so after any `hc send` to a
  reviewer, check the screen and press Enter if a pasted block is still
  pending.
- **dialogs**: **folder trust**, and it looks different from Claude Code's.
  Codex shows a "Folder access" panel naming the repository root, with
  `1. Trust and continue` and `2. Back to Agent Command Center`. The first
  option is already selected, so **`hc keys <t> enter` alone** clears it —
  no `down` needed. The trust is saved, so the next launch delivers the task
  normally.
- **notes**: **must run with `--no-daemon`** (including through a template),
  or its commands execute outside Core and the reviewer stops being a child.
  The flag is supported (`codex --help` lists it).
- **model evidence**: `codex exec --json` run JSONL (`codex-jsonl`, session
  binding) plus the matching rollout JSONL under `$CODEX_HOME/sessions/`
  (`codex-session`, actual provider/model). L3 screen/status is not evidence.
- **sandbox**: give it write access to the workspace and no approval prompts,
  or it will stall on a permission dialog when it writes its findings file
  and when it runs the delivery command:
  `-s workspace-write -a never`. A read-only sandbox (`-s read-only`) blocks
  the findings write.
- **skills**: it ships a built-in `review-agent` skill whose finding format is
  P0–P3 with a `No findings.` sentinel — the same format this toolkit defines
  in `finding-format.md`, which is what makes the two interchangeable. That is
  also why the header is tolerated when absent: Codex's copy predates it and
  cannot be updated. It also loads the shared `herdr-core` skill and used it
  for the handoff, unprompted. Measured, unprompted: *"I'm using the
  review-agent skill for the defect-first review and herdr-core for the
  required final handoff."* It honoured the read-only contract — *"I did not
  inspect any review artifact contents"* — and still caught an out-of-scope
  artifact in the diff from `git diff` alone.
- **skills reach**: Codex does **not** read `~/.claude/skills`. It reads
  `~/.codex/skills` only, so the shared skill repository is mirrored there
  with directory junctions. Run `sync-codex-skills.ps1` after adding,
  renaming, or removing a skill, or Codex will not see the new one.

### opencode

- **command**: `opencode.cmd` (npm shim) or `opencode2.cmd`.
- **print**: `opencode run --format json "<PACKET>"` — verified present on this
  machine. Use `--agent` to pick an agent if the default one prompts.
- **prompt**: `argv`. Verified as the controller side.
- **status**: reports `app: "opencode"` with `working`/`idle`.
  **Verified**.
- **dialogs**: none observed. Verified on a directory it had never seen: the
  task was delivered with `first_message.sent: true` and the reviewer ran to a
  report with no keystroke.
- **template**: `reviewer-opencode`. Built from `reviewer-codex`'s contract;
  it submits its own paste, so it needs no follow-up key.
- **notes**: the binary also emits an OSC title, so the terminal title in the
  Herdr window shows the session title. The title is display, not identity
  evidence.
- **model evidence**: `opencode run --format json` output (`opencode-jsonl`,
  session binding) plus `opencode session export <sessionID>`
  (`opencode-session`, actual provider/model). L3 screen/status is not
  evidence.
- **parallel panes**: **measured 2026-11-16 — do not run two opencode
  reviewers as panes in one round.** Three parallel L3 panes shared one
  opencode server; their session titles continued each other's, and one pane
  executed a *different* pane's packet and delivered it under that pane's
  label (`hc get` showed both session titles on all three terminals). Prefer
  one reviewer per tab, or run opencode reviewers in L2 print mode
  (`opencode run`) where each is its own process. Always verify a report's
  header against what was dispatched before filing it.

### dsh-tui (DeepSeek Harness TUI launcher)

- **command**: `dsh-tui --backend <dsh|claude|codex|plugin-backend> -- "<prompt>"`
  The alias `dst` is equivalent. The `--` separator passes the remaining
  arguments as a **literal prompt**, which is exactly the contract needed.
- **prompt**: `argv` after `--`. The launcher also takes a workspace path or
  URL as a positional target.
- **status**: **unverified** — depends on which backend is selected, since the
  backend determines which TUI is running underneath.
- **dialogs**: unknown.
- **model evidence**: no supported captured runtime format; requested flags
  only, so actual identity remains `CROSS-MODEL UNVERIFIED`.
- **notes**: the launcher can migrate sessions between `claude-code`, `codex`,
  `omp`, `zcode` and `grok-build`, and can boot a profile from
  `$DSH_HOME/profiles`. A different backend may be a different model family,
  which is the point; verify actual identity with runtime evidence rather
  than assuming it from the launcher name.

### dsh (profile launcher)

- **command**: `dsh --profile <name> -- "<prompt>"` boots a profile — an
  ordered stack of plugin-bundle patch layers — and passes the remaining
  arguments to the profile's app.
- **prompt**: `argv` after `--`.
- **status**: **unverified**.
- **dialogs**: unknown.
- **model evidence**: no supported captured runtime format; remains
  `CROSS-MODEL UNVERIFIED` until a probe establishes one.

### pi

- **command**: `pi --provider <provider> --model <model> --thinking <level>`
  Put the model choice in the command, not in the packet.
- **prompt**: `argv`.
- **status**: **unverified**, and not installed on this machine.
- **dialogs**: unknown.
- **model evidence**: no supported captured runtime format; requested flags
  remain `CROSS-MODEL UNVERIFIED`.

### Any other CLI agent

If an agent is not registered, try it anyway — the registry records what is
known, not what is allowed:

```sh
hc run --bg --json --name rev-<axis>-<lens> --cwd "$REPO" <command> "<PACKET>"
```

Then check two things:

- `first_message.sent` must be `true`. If it is `false`, `hc read <t>` shows
  why — usually a startup dialog.
- `hc get <t>` shows `status`. A `null` status means the agent does not report
  OSC 7501; the review still works, but `hc wait` will wait for the process to
  exit rather than for a turn boundary, and `hc read` is how you collect the
  output.

If it works, add an entry here.

## Verifying a new agent as a reviewer

Before trusting an agent in the panel, run this once against a scratch repo:

```sh
# 1. does it take a prompt and start?
hc run --bg --json --name probe --cwd "$REPO" <command> "<PACKET>"
#    -> first_message.sent must be true

# 2. does it report status?
hc get <address> --json        # status.app / status.state

# 3. does it survive a wait, and does the report come back?
hc wait <address> --timeout 180
#    -> reason "message" means the report arrived

# 4. did it stay read-only?
git -C "$REPO" status --short   # only the findings file may be new
```

Then update this file with what you observed: the launch line, whether status
is reported, any dialog it raised, and any permission flag it needs to avoid
prompting.

**Do not trust an agent that only works one-shot.** `claude -p`, `codex exec`
and friends never report status, so a wait on them either blocks on the
process or returns nothing useful, and they cannot be steered or continued.
Interactive TUI mode is the requirement, not a preference.

## Choosing the reviewer

Prefer a reviewer whose actual model family differs from the controller's;
same-family reviewing shares the model's blind spots, and a clean context alone
does not fix that. This is a selection goal, not identity evidence: record
actual identities per `references/model-identity.md` and let
`model_identity.py` declare the panel.

When actual evidence shows only a shared family, declare `SAME-FAMILY` and
continue — do not silently proceed as if cross-model, and do not refuse to
run. When evidence is absent or unsupported, declare `CROSS-MODEL UNVERIFIED`;
unknown identity never blocks a local review. A weaker panel that ran is more
useful than no review as long as its declaration is visible in the report.

## The author's side is symmetric

The controller can be any agent. The shared skill installs under
`~/.agents/skills`, which agents consume directly or through their own
compatibility links: Claude Code also reads `~/.claude/skills` manually,
opencode reads it as a compatibility source, and codex reads only
`~/.codex/skills`, reachable through directory junctions. A Claude Code session
that writes the code can therefore dispatch an opencode or codex reviewer
through the same flow, with the same packet, and collect the report the same
way.
