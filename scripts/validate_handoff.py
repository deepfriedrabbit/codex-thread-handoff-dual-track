#!/usr/bin/env python3
"""Validate a Codex thread handoff bundle."""

from __future__ import annotations

import argparse
import sys

from codex_thread_handoff import read_json, validate_handoff_text, verify_manifest


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, help="Handoff manifest.json path")
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        manifest = read_json(args.manifest)
        manifest_result = verify_manifest(manifest)
        if not manifest_result["ok"]:
            raise ValueError("; ".join(manifest_result["errors"]))

        with open(manifest["handoff_path"], "r", encoding="utf-8") as handle:
            handoff_text = handle.read()
        handoff_result = validate_handoff_text(handoff_text, manifest)
        if not handoff_result["ok"]:
            raise ValueError("; ".join(handoff_result["errors"]))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("Handoff bundle is valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
