#!/usr/bin/env python3
"""List and import Codex thread handoff bundles by stable short id."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from codex_thread_handoff import read_json, validate_handoff_text, verify_manifest


DEFAULT_ROOT = "docs/codex/handoffs"
DEFAULT_SESSION_INDEX = Path.home() / ".codex" / "session_index.jsonl"


def load_session_titles(index_path):
    titles = {}
    path = Path(index_path).expanduser()
    if not path.exists():
        return titles
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = read_json_line(line)
        except ValueError:
            continue
        thread_id = row.get("id")
        title = row.get("thread_name")
        if thread_id and title:
            titles[thread_id] = title
    return titles


def read_json_line(line):
    import json

    return json.loads(line)


def short_id_for(manifest_path, manifest):
    suffix = manifest_path.parent.name.rsplit("-", 1)[-1]
    if suffix:
        return suffix
    return str(manifest.get("thread_id", ""))[:8]


def bundle_records(root, session_index):
    root_path = Path(root).expanduser()
    titles = load_session_titles(session_index)
    records = []
    for manifest_path in sorted(root_path.glob("*/manifest.json")):
        try:
            manifest = read_json(manifest_path)
        except Exception as exc:
            records.append(
                {
                    "short_id": manifest_path.parent.name.rsplit("-", 1)[-1],
                    "title": "<invalid>",
                    "exported_at": "",
                    "status": "invalid",
                    "manifest_path": str(manifest_path.resolve()),
                    "manifest": None,
                    "errors": [f"invalid manifest: {exc}"],
                }
            )
            continue
        title = manifest.get("thread_name") or titles.get(manifest.get("thread_id")) or "<untitled>"
        result = verify_manifest(manifest)
        if result["ok"]:
            try:
                handoff_text = Path(manifest["handoff_path"]).read_text(encoding="utf-8")
                result = validate_handoff_text(handoff_text, manifest)
            except Exception as exc:
                result = {"ok": False, "errors": [str(exc)]}
        records.append(
            {
                "short_id": short_id_for(manifest_path, manifest),
                "thread_id": manifest.get("thread_id", ""),
                "title": title,
                "exported_at": manifest.get("exported_at", ""),
                "status": "valid" if result["ok"] else "invalid",
                "manifest_path": str(Path(manifest.get("manifest_path", manifest_path)).resolve()),
                "manifest": manifest,
                "errors": result.get("errors", []),
            }
        )
    return records


def print_records(records):
    print("short_id\texported_at\tstatus\tchat_title\tmanifest_path")
    for record in records:
        print(
            f"{record['short_id']}\t{record['exported_at']}\t{record['status']}\t"
            f"{record['title']}\t{record['manifest_path']}"
        )


def resolve_record(records, token):
    if len(token) < 6:
        return None, [f"Handoff id must be at least 6 characters: {token}"]
    matches = [
        record
        for record in records
        if record["short_id"].startswith(token)
        or str(record.get("thread_id", "")).startswith(token)
        or token in Path(record["manifest_path"]).parent.name
    ]
    if not matches:
        return None, [f"No handoff matches id: {token}"]
    if len(matches) > 1:
        candidates = ", ".join(f"{record['short_id']} ({record['title']})" for record in matches)
        return None, [f"Ambiguous handoff id: {token}. Candidates: {candidates}"]
    return matches[0], []


def import_record(record):
    if record["status"] != "valid":
        print(f"ERROR: selected handoff is invalid: {record['short_id']}", file=sys.stderr)
        for error in record.get("errors", []):
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    manifest = record["manifest"]
    print(f"selected_handoff: {record['short_id']}")
    print(f"chat_title: {record['title']}")
    print("Handoff bundle is verified and valid")
    print(f"source_thread_id: {manifest['thread_id']}")
    print(f"source_cwd: {manifest['cwd']}")
    print(f"read_handoff: {manifest['handoff_path']}")
    print(f"facts_for_evidence: {manifest['facts_path']}")
    print("Warning: Do not read source-facts.json in full; use rg/jq/sed to inspect only relevant entries.")
    return 0


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=DEFAULT_ROOT, help="Handoff root directory")
    parser.add_argument("--session-index", default=str(DEFAULT_SESSION_INDEX), help="Session index JSONL path")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_common_options(subparser):
        subparser.add_argument("--root", default=None, help="Handoff root directory")
        subparser.add_argument("--session-index", default=None, help="Session index JSONL path")

    list_parser = subparsers.add_parser("list", help="List compressed handoff conversations")
    add_common_options(list_parser)
    latest_parser = subparsers.add_parser("latest", help="Import the most recent valid handoff")
    add_common_options(latest_parser)
    import_parser = subparsers.add_parser("import", help="Import a handoff by short id")
    import_parser.add_argument("handoff_id", help="Unique short id or thread id prefix, at least 6 characters")
    add_common_options(import_parser)
    return parser.parse_args()


def main():
    args = parse_args()
    root = args.root or DEFAULT_ROOT
    session_index = args.session_index or str(DEFAULT_SESSION_INDEX)
    records = bundle_records(root, session_index)
    if args.command == "list":
        print_records(records)
        return 0
    if args.command == "latest":
        valid_records = [record for record in records if record["status"] == "valid"]
        if not valid_records:
            print("ERROR: no valid handoff bundles found", file=sys.stderr)
            return 1
        valid_records.sort(key=lambda record: record["exported_at"], reverse=True)
        return import_record(valid_records[0])
    if args.command == "import":
        record, errors = resolve_record(records, args.handoff_id)
        if errors:
            for error in errors:
                print(f"ERROR: {error}", file=sys.stderr)
            return 1
        return import_record(record)
    print(f"ERROR: unknown command: {args.command}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
