# Model identity and panel diversity

Use `scripts/model_identity.py` to record launch metadata, extract actual model
identity from this run's evidence, and declare panel diversity. Requested and
actual identities are separate facts.

## Evidence rules

- Record transport, CLI name/version, exact argv, session ID when available,
  requested provider/model/variant, launch evidence, and raw runtime evidence
  references for the controller and every reviewer.
- An explicit `--model` establishes requested identity only. CLI names,
  configured defaults, model catalogs, OSC status/title text, name prefixes,
  and memory never establish actual identity or family.
- Actual identity requires supported runtime output or an exported session
  tied to this run's session ID. Unknown, absent, mismatched, or conflicting
  evidence remains unverified and does not block a local review.
- Actual identity wins over a conflicting requested identity. The conflict is
  retained in the result rather than erased.
- `model-families.json` is versioned and maps exact `(provider, model)` pairs
  to families. There is no prefix or substring matching. Bump
  `registry_version` whenever its mappings change.

## Supported captured formats

| `format` | Runtime fields used | What it proves |
|---|---|---|
| `opencode-jsonl` | top-level `sessionID` | session binding only |
| `opencode-session` | `info.id`; assistant message `model.providerID`, `model.id`, `model.variant` | actual OpenCode identity when the session matches |
| `codex-jsonl` | `thread.started.thread_id` | session binding only |
| `codex-session` | `session_meta.payload.id`/`session_id`, `model_provider`; `turn_context.payload.model` | actual Codex identity when the session matches |

Run JSONL without the corresponding session evidence is therefore UNVERIFIED.
Other L2 formats and all L3 screen/status paths are unsupported until a real
small probe establishes their fields; they remain UNVERIFIED. Unreadable or
malformed artifacts are recorded as `invalid-evidence` and also remain
UNVERIFIED rather than aborting the panel declaration.

For OpenCode, capture both artifacts:

```sh
opencode run --format json "<PACKET>" > reviewer.jsonl
opencode session export <sessionID> > reviewer-session.json
```

For Codex, capture the exec JSONL and reference the session JSONL whose filename
contains the returned thread ID under `$CODEX_HOME/sessions/` (normally
`~/.codex/sessions/`):

```sh
codex exec --json "<PACKET>" > reviewer.jsonl
# reviewer-session.jsonl is the matching rollout-*<thread_id>.jsonl artifact.
```

Keep raw artifacts under the run directory. They can contain prompts or local
metadata; do not commit them.

## Panel input

`participants` must contain one `controller` and at least one `reviewer` for a
verified or same-family declaration. This is one participant record; repeat the
shape for each participant:

```json
{
  "name": "reviewer-1",
  "role": "reviewer",
  "transport": "L2",
  "cli": {
    "name": "opencode",
    "version": "v2.6.4",
    "argv": [
      "opencode",
      "run",
      "--format",
      "json",
      "--model",
      "opencode-go/kimi-k3.1-pro"
    ]
  },
  "session_id": null,
  "requested": {
    "provider": "opencode-go",
    "model": "kimi-k3.1-pro",
    "variant": null
  },
  "launch_evidence": [
    {"kind": "explicit-model-argument", "argv_index": 5}
  ],
  "runtime_evidence": [
    {"format": "opencode-jsonl", "path": "round-1/reviewer.jsonl"},
    {"format": "opencode-session", "path": "round-1/reviewer-session.json"}
  ]
}
```

Paths are resolved by the process working directory, so use absolute paths or
invoke the helper from the run directory. Set `session_id` to the launch/run
session when known. If it is `null`, one unambiguous run JSONL session ID can
bind the exported session. A launch/runtime session mismatch is a conflict and
cannot establish actual identity. An optional `pair` field such as
`Skeptic@Correctness` is preserved on each reviewer record for the exported
panel report.

## Repeatable CLI

From any platform with Python 3:

```sh
python <skill-dir>/scripts/model_identity.py model-panel.json \
  --output model-identity-result.json
```

PowerShell uses the same command and arguments. `--registry <path>` selects a
different versioned registry; the shipped registry is the default. Standard
output is stable JSON when `--output` is omitted. `--output` writes the same
UTF-8 JSON without a BOM and atomically replaces the previous result. Repeated
invocations do not append records or alter raw evidence.

Record the result in the run state (after `run_state.py init` created the run):

```sh
python <skill-dir>/scripts/run_state.py record-model-identity --run-dir "$RUN_DIR" \
  --result model-identity-result.json
```

The helper is idempotent and preserves `participants`, `actual`,
`runtime_evidence`, and `conflicts`; `export` renders the declaration,
`REVIEWER FAMILIES: N`, and per-participant requested/actual summary.

The result preserves each launch record and adds `actual`, `family`, parser
`status`, extracted `identities`, and `conflicts`. Its panel fields are:

- `CROSS-MODEL VERIFIED`: every participant has an actual known family and all
  reviewer families differ from the controller;
- `SAME-FAMILY`: all identities are known and at least one reviewer shares the
  controller's actual family;
- `CROSS-MODEL UNVERIFIED`: any required identity is absent, unknown, or
  inconsistent;
- `REVIEWER FAMILIES: N`: the separate count of distinct known actual reviewer
  families, also available as `reviewer_family_count`.

Copy both the declaration and reviewer-family line into the human report. Do
not silently replace UNKNOWN actual identities with requested values.

## Deterministic tests

```sh
python -m unittest discover -s tests/model_identity -p tests.py -v
```

The tests use minimized captured fixtures and never invoke a model CLI.
