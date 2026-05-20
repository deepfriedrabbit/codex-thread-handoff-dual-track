#!/usr/bin/env python3
"""Verify and import a Codex thread handoff manifest."""

from __future__ import annotations

import argparse
import sys

from codex_thread_handoff import read_json, validate_bundle


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, help="Handoff manifest.json path")
    parser.add_argument("--expect-thread-id", help="Expected source thread id")
    parser.add_argument("--expect-cwd", help="Expected source cwd")
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        manifest = read_json(args.manifest)
        result = validate_bundle(manifest)
        if args.expect_thread_id is not None and manifest.get("thread_id") != args.expect_thread_id:
            result["ok"] = False
            result.setdefault("errors", []).append("thread_id mismatch")
        if args.expect_cwd is not None and manifest.get("cwd") != args.expect_cwd:
            result["ok"] = False
            result.setdefault("errors", []).append("cwd mismatch")
        if not result["ok"]:
            for error in result["errors"]:
                print(f"ERROR: {error}", file=sys.stderr)
            return 1
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("Handoff bundle is verified and valid")
    print(f"source_thread_id: {manifest['thread_id']}")
    print(f"source_cwd: {manifest['cwd']}")
    print(f"read_handoff: {manifest['handoff_path']}")
    print(f"facts_for_evidence: {manifest['facts_path']}")
    if manifest.get("external_handoff_path"):
        print(f"external_handoff: {manifest['external_handoff_path']}")
    print("Warning: Do not read source-facts.json in full; use rg/jq/sed to inspect only relevant entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
