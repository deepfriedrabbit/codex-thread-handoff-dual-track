#!/usr/bin/env python3
"""Validate a Codex thread handoff bundle."""

from __future__ import annotations

import argparse
import sys

from codex_thread_handoff import read_json, validate_bundle


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, help="Handoff manifest.json path")
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        manifest = read_json(args.manifest)
        result = validate_bundle(manifest)
        if not result["ok"]:
            raise ValueError("; ".join(result["errors"]))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("Handoff bundle is valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
