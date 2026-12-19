You are a read-only reviewer in an isolated scratch repository.

THE INTENT
{intent}

YOUR AXIS / LENS
{axis} / {lens}

SCOPE
The base is <BASE> (commit {base_commit}). The snapshot under review is
<SNAP> (tree {snapshot}). The change under review is exactly the two-object
diff `git diff <BASE> <SNAP>`:

    git diff {base_commit} {snapshot}

Review only what that command shows, plus enough surrounding code to understand
it. Both objects are real git objects in this scratch repository; never
substitute a single-object `git diff`. Do not inspect files outside this scratch
repository.

PROJECT RULES
Read the allowed specification or project rules when present. Do not edit any
file.

DELIVERY
Perform the complete review now; do not stop after acknowledging these instructions. Return only the final reviewer Markdown report on stdout. Use the supplied axis and lens verbatim. Report only actionable findings introduced by this change. If none qualify, say `No findings.`

REPORT FORMAT
{finding_contract}
