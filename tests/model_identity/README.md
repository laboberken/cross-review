# Model identity fixtures

The captured formats come from minimal local L2 capability probes on
2026-12-19. Each probe asked for exactly `OK` and prohibited tool use; no
review evaluation corpus was run.

- OpenCode v2.6.4 exited 0. Run JSONL contained `sessionID` but no model. The
  exported session's assistant message reported `opencode-go/kimi-k3.1-pro`
  with variant `default`.
- Codex CLI 0.169.0 exited 0. Exec JSONL contained `thread_id` but no model.
  Its matching session JSONL reported provider `custom` in `session_meta` and
  model `deepseek-v4.1-flash` in `turn_context`.
- Claude Code 2.1.326 exited 1 with an API 400 because the local CodingPlan
  subscription was invalid/expired. It produced no successful actual-model
  evidence, so no Claude parser or successful fixture is claimed.

Fixtures retain the probed field shapes and values needed by the parsers.
Session/message IDs are normalized to `*_probe`, and unrelated prompts,
credentials, reasoning, local instructions, usage details, and configuration
warnings are omitted. Tests never invoke paid model calls.

Current limitations: the shipped registry has only the two exact probed
provider/model mappings; Claude successful JSON, other L2 formats, and L3
screen/status evidence remain unsupported and therefore UNVERIFIED.
