# Two reviewers, two model families, one diff

> **Historical record (v2).** This session was measured before the trusted
> cross-review protocol. It used the old unscoped findings directory and the
> former `review-agent` skill (now folded into `references/finding-format.md`),
> and the table labels reviewers by CLI name. Under the current protocol CLI
> names, requested flags, and provider assumptions are not evidence of actual
> model identity: with no run-tied runtime evidence this historical panel would
> be declared `CROSS-MODEL UNVERIFIED`, not verified cross-model. Current
> findings live under `<git-dir>/cross-review/runs/<run-id>/round-<N>/`.

The panel is the point. Two reviewers from different CLIs saw the same diff
through the same lens with the same packet, and each found defects the other
missed entirely.

## Setup

A small Python module with a working-tree change: a money-rule edit in
`AGENTS.md`, a new `cancel_order`, a new `refund_amount`, and a rounding
change in `price_with_tax`.

```sh
# one tab, one pane per reviewer
herdr-app do tab.new --name "review: 59a610c (2 reviewers)" --folder "$REPO"
herdr-app do pane.close --pane <root-pane-id>

hc run --bg --json --label "herdr.space=$SPACE" --label "herdr.tab=$TAB" \
  --name rev-claude --cwd "$REPO" reviewer       "$PACKET_CLAUDE"
hc run --bg --json --label "herdr.space=$SPACE" --label "herdr.tab=$TAB" \
  --name rev-codex  --cwd "$REPO" reviewer-codex "$PACKET_CODEX"
```

Both packets were identical except for the findings path and the label in the
delivery line. Each reviewer was told not to read any other file under the
historical findings directory (now `<git-dir>/cross-review/runs/<run-id>/`),
so neither could see the other's report.

## The result

| Location | Claude Code CLI | Codex CLI | Verdict |
|---|---|---|---|
| `orders.py:36` — cancellation guard blocks only the exact status `"shipped"` | P1 | P1 | agreed, same line |
| `orders.py:43` — refundable amount can go negative | P3 | P2 | agreed, **severity differs** |
| `orders.py:31,34,41` — new public functions ship without tests | P2 | P2 | agreed |
| `orders.py:31` — half-cent rounding is inconsistent on binary floats | P2 | — | **Codex missed it** |
| `AGENTS.md:3` — the reconciled money rule contradicts the price helpers that exist | P2 | — | **Codex missed it** |
| the diff also deletes an old unscoped findings artefact, unrelated to the stated intent | P2 | P2 | both caught it |

## What this changes

**The union is the finding set, not the intersection.** Claude Code found two
defects Codex missed; Codex found nothing Claude Code missed. A single-panel
review would have silently adopted one model's blind spot as truth. That is
the whole argument for running more than one model.

**Location is the finding; severity is an opinion.** The negative-refund
defect is P3 in one report and P2 in the other, at the same line. Aggregate on
`file:line`, and treat the priority label as the reviewer's judgement about
it.

**Both reviewers audited the premise, not just the code.** Each independently
reported the stray old findings artefact deletion as outside the stated intent.
Neither was asked to check the scope — the packet told them to check the
premise, and they did.

**They disagreed on a question of fact.** Codex concluded that the money-rule
edit "resolves the prior wording contradiction"; Claude Code said the rule was
still contradictory. Checking the code by hand confirmed Claude Code: a
two-decimal float at the boundary and integer cents at the boundary cannot
both be the rule. A single-panel review would have accepted the wrong answer.
This disagreement is exactly what the adjudicator reviewer is for — a third
reviewer given only the contested location (within the same axis), both
reports, and the code.

## Output format

> _Historical note: this session ran before the contract moved into
> `references/finding-format.md` (and before the controller-side Finding/
> Observation model). At the time both CLIs produced the same shape; today the
> contract lives in `references/finding-format.md` and is pasted into packets.
> The text below is left as recorded._

Both reviewers produced the same shape, without being told to coordinate:
Claude Code through the then-shared `review-agent` skill (since folded into
`cross-review`'s `references/finding-format.md`) and Codex through its own
built-in copy. That is the point of a shared finding format — it makes two
vendors machine-comparable.

```text
[P1] Imperative finding title - path/to/file.py:line
```

Priorities are P0 (release blocker) through P3 (low impact). The sentinel for
a clean review is exactly `No findings.`
