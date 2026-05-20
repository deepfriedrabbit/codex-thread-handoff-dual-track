#!/usr/bin/env python3
"""Export a Codex session into a compact handoff bundle."""

from __future__ import annotations

import argparse
from pathlib import Path

from codex_thread_handoff import (
    EXTERNAL_HANDOFF_HEADINGS,
    REQUIRED_HANDOFF_HEADINGS,
    build_facts,
    build_manifest,
    load_session,
    utc_now_iso,
    write_json,
)


def handoff_template(manifest):
    manifest_path = manifest["manifest_path"]
    sections = {
        "Source Identity": (
            f"source_thread_id: {manifest['thread_id']}\n"
            f"cwd: {manifest['cwd']}\n"
            f"source_session_path: {manifest['source_session_path']}\n"
            f"exported_at: {manifest['exported_at']}\n"
        ),
        "Current Goal": "TODO\n",
        "User Constraints": "TODO\n",
        "Decisions": "TODO\n",
        "Completed Work": "TODO\n",
        "Changed Files": "TODO\n",
        "Verification": "TODO\n",
        "Open Issues": "TODO\n",
        "Next Actions": "TODO\n",
        "Do Not Repeat": "TODO\n",
        "Import Command": (
            'SKILL_DIR="${CODEX_HOME:-$HOME/.codex}/skills/codex-thread-handoff"\n'
            f'python3 "$SKILL_DIR/scripts/import_thread_handoff.py" --manifest {manifest_path}\n'
        ),
    }
    return "\n".join(f"## {heading}\n{sections[heading]}" for heading in REQUIRED_HANDOFF_HEADINGS)


def external_handoff_template(manifest, next_focus):
    focus = next_focus.strip() if next_focus.strip() else "Review the current state and ask the user for exact files before making file-specific claims."
    manifest_path = manifest["manifest_path"]
    sections = {
        "Purpose for External AI": "Continue from a portable handoff derived from a verified Codex thread bundle.\n",
        "What You Can Trust": (
            f"source_thread_id: {manifest['thread_id']}\n"
            f"exported_at: {manifest['exported_at']}\n"
            f"user_local_manifest_path: {manifest_path}\n"
        ),
        "What You Cannot Access": (
            "Do not assume access to local files, local scripts, Codex tools, or the original transcript. "
            "Ask the user to upload or paste specific artifacts when needed.\n"
        ),
        "Current Goal": "Summarize the current task goal from the Codex handoff before giving recommendations.\n",
        "Next Session Focus": f"{focus}\n",
        "Repo / Artifact Map": (
            "Use artifact paths as user-local references only. Do not infer file contents from paths alone.\n"
        ),
        "Key Decisions": "Preserve manifest-based Codex import and treat this external handoff as portable review context.\n",
        "Completed Work": "The Codex-native handoff bundle has been exported from the source thread.\n",
        "Open Issues": "External review still needs the user to provide any exact files or logs requested by the receiving AI.\n",
        "Verification Evidence": "Trust only evidence explicitly listed in this document or artifacts provided by the user.\n",
        "Suggested Capabilities": "Use repository inspection, test-first planning, log forensics, and security-conscious review.\n",
        "Sensitive Data Redaction Notes": "Secrets, full transcripts, and private operational prompts are intentionally excluded.\n",
        "Recommended Prompt to External AI": (
            "Read this portable handoff. Identify risks, missing steps, and assumptions. "
            "Ask for exact file contents before making file-specific claims.\n"
        ),
    }
    return "\n".join(f"## {heading}\n{sections[heading]}" for heading in EXTERNAL_HANDOFF_HEADINGS)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-path", required=True, help="Codex session JSONL path")
    parser.add_argument("--out-root", default="docs/codex/handoffs", help="Handoff output root")
    parser.add_argument("--thread-name", default="", help="Optional thread display name")
    parser.add_argument("--external", action="store_true", help="Also create external-handoff.md for outside AI tools")
    parser.add_argument("--next-focus", default="", help="Focus for the next external or resumed session")
    return parser.parse_args()


def main():
    args = parse_args()
    session_path = Path(args.session_path)
    events = load_session(session_path)
    exported_at = utc_now_iso()
    manifest = build_manifest(session_path, events, args.thread_name, exported_at)

    date_part = exported_at[:10]
    thread_short = manifest["thread_id"][:8]
    out_dir = Path(args.out_root) / f"{date_part}-{thread_short}"
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = (out_dir / "manifest.json").resolve()
    facts_path = (out_dir / "source-facts.json").resolve()
    handoff_path = (out_dir / "codex-handoff.md").resolve()
    external_path = (out_dir / "external-handoff.md").resolve()

    manifest["manifest_path"] = str(manifest_path)
    manifest["facts_path"] = str(facts_path)
    manifest["handoff_path"] = str(handoff_path)
    if args.external:
        manifest["external_handoff_path"] = str(external_path)

    write_json(facts_path, build_facts(events))
    write_json(manifest_path, manifest)

    if not handoff_path.exists():
        handoff_path.write_text(handoff_template(manifest), encoding="utf-8")
    if args.external and not external_path.exists():
        external_path.write_text(external_handoff_template(manifest, args.next_focus), encoding="utf-8")

    print(f"manifest: {manifest_path}")
    print(f"facts: {facts_path}")
    print(f"handoff: {handoff_path}")
    if args.external:
        print(f"external_handoff: {external_path}")
    print("Next: fill codex-handoff.md, then run validate_handoff.py with the manifest path.")


if __name__ == "__main__":
    main()
