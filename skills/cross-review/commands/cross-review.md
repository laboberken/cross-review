---
description: Cross-model adversarial code review (default scope: working tree vs HEAD; review-only by default)
agent: build
---

Use the `cross-review` skill to run a cross-model adversarial review of the
current change. Follow `SKILL.md` in full — this command only parses the
arguments. The skill owns the end-to-end controller protocol: unique run
directory, snapshot baseline, Finding state via `scripts/run_state.py`, model
identity via `scripts/model_identity.py`, per-axis Rulings, Resolutions, and
the Integration Gate when code changes.

Arguments: $ARGUMENTS

- Parse the remaining natural-language text as the scope. Default scope is
  the current working tree — staged, unstaged, and untracked changes — compared
  against HEAD through the snapshot baseline.
- `--quick` runs one `Skeptic@Correctness` reviewer on the cheapest available
  transport.
- The default mode is `review-only`; it ends with `REVIEW COMPLETE` and
  `Integration Gate: NOT RUN` and never changes the reviewed code.
- `--fix` enters the post-report selection step for `review-fix` mode; it is
  not authorization to make a change. No selection, no interaction, or unclear
  scope means no code changes; selected fixes need an explicit Fix
  Authorization for stated findings, paths, and intent.
- Re-review only the delta between snapshots, with controller-issued Finding
  IDs and prior state in the round-two packet. After delta convergence, any
  code change requires the separate cumulative Integration Gate.
- Everything else — intent, spec discovery, axes/lenses, risk sizing, transport,
  dispatch, collection, incomplete evidence, adjudication, 3-round cap,
  completion markers — is the skill's protocol, and `SKILL.md` owns it. Do not
  restate it here.
