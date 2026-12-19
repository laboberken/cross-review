# Finding format

The one canonical text for how a reviewer reports. The reviewer templates
defer to this file — they carry standing rules only and never restate the
format; `validate.yml` fails a template that restates it. The task packet
derives its copy at assembly time by pasting this file's contract section
verbatim, so the packet stands alone without becoming a second owner.

## Notes for controllers

- Reviewers produce raw **Observations**, not Finding identities. The
  controller imports each Markdown report with `run_state.py import-report`,
  preserving its raw bytes and header, and maps the Observations to
  controller-issued **Finding** IDs under controller control. Location is
  evidence and a clustering hint, never identity: two defects on one line stay
  separate, and one defect that moves lines keeps its ID. Merges re-associate
  Observations without deleting them; splits create a fresh ID linked to the
  source with a reason. Finding IDs are never reused.
- Cross-axis Observations may corroborate one Finding without sharing a
  verdict. The controller records a **Ruling** per `(Finding, axis)` as
  `accepted`, `rejected`, or `deferred` with a reason; an axis verdict uses
  only Rulings in its own axis.
- For an accepted Finding, the controller records a **Resolution** of `OPEN`,
  `PARTIAL`, `NOT_FIXED`, or `FIXED` from snapshot-backed evidence. A
  reviewer's FIXED / NOT FIXED / PARTIAL claim (including an UNRESOLVED row)
  is an Observation tied to the controller-issued Finding ID, not a
  Resolution: `import-report` records it with the reviewer, round, axis/lens,
  and evidence while the Resolution stays controller-owned. Tracking a fix
  outside an explicit Fix Authorization is rejected.
- Missing, malformed, or timed-out reviewer output is incomplete evidence,
  never `No findings.`. Import it as incomplete, so axis coverage cannot look
  clean.
- Round-two packets receive the controller-issued Finding IDs and their prior
  Rulings/Resolutions from run state; reviewers refer to those IDs and never
  invent new ones.
- The header is the only part of this contract that is optional to a harness.
  Codex ships its own copy of this format; a report that omits the header is
  still a valid report, imported with `axis: undeclared` and never guessed into
  an axis.
- The packet pastes the contract section **from `## Flag a finding only when
  all of these are true` to the end of this file**, verbatim. Everything
  above this section is addressed to controllers and stays out of the packet.

## Flag a finding only when all of these are true

- It affects correctness, security, performance, or maintainability in a
  meaningful way.
- It is discrete and actionable.
- It was introduced by the reviewed change.
- The affected scenario or call path can be demonstrated from the code.
- The author would probably fix it if they knew about it.

Do not flag speculative concerns, pre-existing problems, intentional behaviour
changes, or style nits that do not obscure the code.

## Verify before you claim

Every number, output, and error message in a finding must come from a command
you actually ran. Do not write a plausible-looking example you did not
observe. If you did not run it, do not say "verified".

When the repository has a test command, run it and paste what it printed. A
failing test is a finding.

## Write the result

Open with the header, on these exact lines:

```
AXIS: <correctness|spec|standards> | LENS: <skeptic|architect|minimalist>
COVERED: what this review inspected
NOT COVERED: what it did not
```

Your task names the axis and the lens. Use them verbatim. If the task names
neither, write `AXIS: undeclared | LENS: undeclared` rather than guessing — a
guessed axis is worse than a declared absence.

When your axis is `spec`, every finding must quote the spec line it checks
against. Without the quote, the finding is an opinion about scope, not a
finding.

Present findings after the header, ordered by severity. One entry per issue:

```
[P1] Imperative finding title - path/to/file.rs:line
```

Follow the title with one short paragraph explaining the affected scenario and
why the behaviour is wrong. Keep the cited range as small as possible and make
sure it overlaps the reviewed diff.

Use these priorities:

- `P0`: universal release blocker or critical failure.
- `P1`: urgent defect that should be fixed next.
- `P2`: ordinary defect that should be fixed.
- `P3`: low-impact issue that is still worth fixing.

If there are no qualifying findings, say `No findings.` Do not invent a
finding to fill the result.

After the findings, add a brief overall assessment and mention any material
test gaps or residual risks.
