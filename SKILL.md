---
name: codex-thread-handoff
description: Use when exporting a long Codex thread into a compact handoff bundle, or importing a previous handoff in a new thread with manifest-based identity verification.
---

# Codex Thread Handoff

Use this skill when a long Codex thread should be continued in a fresh thread without loading the full old transcript.

## Rules

- Do not write handoff content into `AGENTS.md`.
- Do not use title/date fuzzy matching for import.
- Default export is `manifest.json`, `source-facts.json`, and `codex-handoff.md`.
- Do not export a full raw transcript unless the user explicitly asks for a separate archival workflow.
- New threads must import by `manifest.json` path.
- If validation fails, stop and repair the old thread handoff before continuing.
- Keep `codex-handoff.md` under 12000 characters.
- Do not read `source-facts.json` in full; use `rg`, `jq`, or `sed` to inspect only relevant entries.

## Export From Old Thread

Set the skill path:

```bash
SKILL_DIR="${CODEX_HOME:-$HOME/.codex}/skills/codex-thread-handoff"
```

1. Identify the exact Codex session JSONL path under `${CODEX_HOME:-$HOME/.codex}/sessions`.
2. Run:

```bash
python3 "$SKILL_DIR/scripts/export_thread_handoff.py" \
  --session-path /path/to/rollout.jsonl \
  --out-root docs/codex/handoffs
```

3. Fill `codex-handoff.md` in the old thread using current working context and `source-facts.json`.
4. Run:

```bash
python3 "$SKILL_DIR/scripts/validate_handoff.py" \
  --manifest docs/codex/handoffs/YYYY-MM-DD-xxxx/manifest.json
```

## Import In New Thread

Run:

```bash
SKILL_DIR="${CODEX_HOME:-$HOME/.codex}/skills/codex-thread-handoff"
python3 "$SKILL_DIR/scripts/import_thread_handoff.py" \
  --manifest /path/to/docs/codex/handoffs/YYYY-MM-DD-xxxx/manifest.json
```

Read only the printed `codex-handoff.md` path first. Do not read `source-facts.json` in full; use `rg`, `jq`, or `sed` only when the handoff needs evidence checks.

## Natural Language Shortcuts

Map these user requests to deterministic commands:

- "列出压缩对话" or "list handoffs":

```bash
python3 "$SKILL_DIR/scripts/handoff.py" list
```

- "打开最近压缩的对话" or "open latest handoff":

```bash
python3 "$SKILL_DIR/scripts/handoff.py" latest
```

- "导入 handoff 019de138" or "导入 thread 019de138":

```bash
python3 "$SKILL_DIR/scripts/handoff.py" import 019de138
```

`handoff.py import` accepts a 6+ character prefix only when it resolves to exactly one bundle. If matching is ambiguous, stop and show candidates; do not guess.

## Handoff Requirements

`codex-handoff.md` must contain these headings:

- `Source Identity`
- `Current Goal`
- `User Constraints`
- `Decisions`
- `Completed Work`
- `Changed Files`
- `Verification`
- `Open Issues`
- `Next Actions`
- `Do Not Repeat`
- `Import Command`
