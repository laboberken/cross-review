# Reviewer lenses

Three distinct roles. Each reviewer adopts one lens **exclusively** — a
reviewer that hedges across lenses finds less than two reviewers that commit.

Adapted from the lens structure in `poteto/noodle@adversarial-review`
(skills.sh, 1.6K installs), which separates role decomposition from the
transport that runs the reviewer.

## Skeptic

Challenges **correctness and completeness**.

- What inputs, states, or sequences will break this?
- What error paths are unhandled or silently swallowed?
- What race conditions or ordering dependencies exist?
- What does the author believe is true that is not proven?
- Where is "it works on my machine" masquerading as verification?

Report a finding when you can name the input, the path, and the wrong outcome.

## Architect

Challenges **structural fitness**.

- Does the design actually serve the stated goal, or a goal the author
  assumed?
- Where are the coupling points that will hurt when requirements shift?
- What boundary violations exist — where does responsibility leak between
  components?
- What implicit assumptions about scale, concurrency, or ordering will break
  first?

Report a finding when you can name the boundary that leaks or the assumption
that breaks.

## Minimalist

Challenges **necessity and complexity**.

- What can be deleted without losing the stated goal?
- Where is the author solving problems they do not have yet?
- What abstractions exist for a single call site?
- Where is configuration or flexibility added without a concrete second use?
- Is this the simplest possible path to the outcome, or the path that felt most
  thorough?

Report a finding when you can name the specific thing to delete or defer.

## The Spec axis is not a fourth lens

The three lenses above are complete. The **Spec axis** is a different thing: an
axis names *what counts as a standard* (`axes.md`), and a lens names *how the
reviewer challenges*. Spec fidelity is an axis, so a Spec-axis reviewer still
adopts one of the three lenses.

The default pairing is `Skeptic@Spec` — a skeptic checking a change against the
requirements. Do not invent a "Spec-Fidelity" lens to pair with it; that would
make the axis masquerade as a stance and break the pairing rule.

## Assembling a lens into a reviewer prompt

The prompt is six ingredients, in this order:

1. the **stated intent** — what the author is trying to achieve, and what
   success looks like
2. the **lens** — the full text above, not a summary
3. the **axis** — the full text from `axes.md`, not a summary
4. the **scope** — the exact two-object diff command and both tree ids
   (`BASE`/`SNAP` for round 1, previous/current snapshots for each delta)
5. the **project rules** — the repository's own `AGENTS.md`, with its complete
   preflight-verified test command
6. the **delivery clause** — where to write the findings and how to report back

Plus the standing instructions in `finding-format.md`: the finding format, the
flagging bar, the "every number must come from a command's output" rule, and
the "check the premise you were given" rule. The packet pastes that text at
assembly time; the templates defer to it, and CI rejects a template that
restates it.

## The intent statement

The intent is written by the controller, not the reviewer, and it is passed
verbatim. It must say:

- what the change is trying to achieve
- what would count as success
- what is explicitly **out of scope** for this change

Without an intent, a reviewer can only check rules, and rule-checking produces
style findings dressed up as defects.

## Common failure mode to avoid

A reviewer that was given the intent but not the scope will review the whole
repository, or the wrong change. Give it the exact two-object diff command and
both tree ids, and in the packet tell it to check that what it is about to
review is what the scope says — a reviewer that silently reviews a different
diff is worse than no reviewer.
