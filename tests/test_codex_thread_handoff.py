import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import codex_thread_handoff as handoff  # noqa: E402


class CodexThreadHandoffTests(unittest.TestCase):
    def write_jsonl(self, path, events):
        with open(path, "w", encoding="utf-8") as handle:
            for event in events:
                handle.write(json.dumps(event) + "\n")

    def valid_handoff_text(self, manifest):
        manifest_path = manifest.get("manifest_path", "manifest.json")
        return f"""## Source Identity
source_thread_id: {manifest["thread_id"]}
cwd: {manifest["cwd"]}

## Current Goal
Continue the current implementation from the verified handoff.

## User Constraints
Do not commit.

## Decisions
Use manifest identity and content validation.

## Completed Work
Implemented shared validation and CLI checks.

## Changed Files
None

## Verification
Unit tests passed.

## Open Issues
None

## Next Actions
Run the import command and continue from the validated handoff.

## Do Not Repeat
Do not load the full transcript into AGENTS.md.

## Import Command
SKILL_DIR="${{CODEX_HOME:-$HOME/.codex}}/skills/codex-thread-handoff"
python3 "$SKILL_DIR/scripts/import_thread_handoff.py" --manifest {manifest_path}
"""

    def valid_external_handoff_text(self, manifest, next_focus="Review the repair plan."):
        manifest_path = manifest.get("manifest_path", "manifest.json")
        return f"""## Purpose for External AI
Continue from a portable handoff derived from a verified Codex thread bundle.

## What You Can Trust
The source thread id is {manifest["thread_id"]}. The bundle manifest path for the user is {manifest_path}.

## What You Cannot Access
Do not assume access to local files, local scripts, or the original transcript.

## Current Goal
Continue the current implementation from the portable handoff.

## Next Session Focus
{next_focus}

## Repo / Artifact Map
Ask the user for specific file contents before reasoning about unavailable files.

## Key Decisions
Use a dual-track handoff and preserve manifest-based Codex import.

## Completed Work
The Codex-native bundle contract already exists and remains authoritative.

## Open Issues
External AI output must not assume local filesystem access.

## Verification Evidence
The Codex-native validator must pass before this external handoff is trusted.

## Suggested Capabilities
Use repository inspection, test-first planning, and security-conscious review.

## Sensitive Data Redaction Notes
Secrets and raw transcripts are intentionally excluded.

## Recommended Prompt to External AI
Read this portable handoff, identify risks or missing steps, and ask for exact files when needed.
"""

    def write_valid_bundle(self, root, bundle_name, thread_id, thread_name, exported_at):
        bundle = root / bundle_name
        bundle.mkdir(parents=True)
        session_path = bundle / "rollout.jsonl"
        manifest_path = bundle / "manifest.json"
        handoff_path = bundle / "codex-handoff.md"
        facts_path = bundle / "source-facts.json"
        session_path.write_text('{"type":"session_meta"}\n', encoding="utf-8")
        facts_path.write_text("{}", encoding="utf-8")
        manifest = {
            "handoff_version": 1,
            "thread_id": thread_id,
            "thread_name": thread_name,
            "manifest_path": str(manifest_path),
            "source_session_path": str(session_path),
            "source_sha256": handoff.sha256_file(session_path),
            "source_size_bytes": session_path.stat().st_size,
            "cwd": "/tmp/project",
            "handoff_path": str(handoff_path),
            "facts_path": str(facts_path),
            "exported_at": exported_at,
        }
        handoff_path.write_text(self.valid_handoff_text(manifest), encoding="utf-8")
        handoff.write_json(manifest_path, manifest)
        return manifest

    def write_invalid_external_handoff(self, manifest):
        external_path = Path(manifest["manifest_path"]).parent / "external-handoff.md"
        external_path.write_text(
            self.valid_external_handoff_text(manifest).replace(
                "## Recommended Prompt to External AI",
                "### Recommended Prompt to External AI",
            ),
            encoding="utf-8",
        )
        return external_path

    def test_load_session_reads_utf8_jsonl_and_reports_invalid_line(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            session_path = Path(tmpdir) / "rollout.jsonl"
            session_path.write_text(
                json.dumps({"type": "message", "payload": {"text": "中文内容"}}, ensure_ascii=False)
                + "\n"
                + "\n"
                + json.dumps({"type": "session_meta", "payload": {"id": "thread-123"}}, ensure_ascii=False)
                + "\n",
                encoding="utf-8",
            )

            events = handoff.load_session(session_path)

            self.assertEqual(events[0]["payload"]["text"], "中文内容")
            self.assertEqual(events[1]["type"], "session_meta")

            invalid_path = Path(tmpdir) / "invalid.jsonl"
            invalid_path.write_text('{"ok": true}\n{"broken": \n', encoding="utf-8")

            with self.assertRaises(ValueError) as raised:
                handoff.load_session(invalid_path)
            self.assertIn("line 2", str(raised.exception))

    def test_build_manifest_records_exact_identity(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            session_path = Path(tmpdir) / "rollout.jsonl"
            events = [
                {
                    "type": "session_meta",
                    "payload": {"id": "thread-123", "cwd": "/tmp/project"},
                }
            ]
            self.write_jsonl(session_path, events)

            manifest = handoff.build_manifest(
                session_path,
                events,
                thread_name="test-thread",
                exported_at="2026-05-01T00:00:00Z",
            )

            self.assertEqual(manifest["thread_id"], "thread-123")
            self.assertEqual(manifest["thread_name"], "test-thread")
            self.assertEqual(manifest["cwd"], "/tmp/project")
            self.assertEqual(manifest["handoff_version"], 1)
            self.assertEqual(manifest["source_session_path"], str(session_path.resolve()))
            self.assertEqual(manifest["exported_at"], "2026-05-01T00:00:00Z")
            self.assertEqual(manifest["source_sha256"], handoff.sha256_file(session_path))
            self.assertEqual(manifest["source_size_bytes"], session_path.stat().st_size)

    def test_verify_manifest_rejects_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            session_path = tmp / "rollout.jsonl"
            handoff_path = tmp / "codex-handoff.md"
            facts_path = tmp / "source-facts.json"
            session_path.write_text('{"type":"session_meta"}\n', encoding="utf-8")
            handoff_path.write_text("# handoff\n", encoding="utf-8")
            facts_path.write_text("{}", encoding="utf-8")
            manifest = {
                "handoff_version": 1,
                "thread_id": "thread-123",
                "source_session_path": str(session_path),
                "source_sha256": "wrong",
                "source_size_bytes": session_path.stat().st_size,
                "cwd": "/tmp/project",
                "handoff_path": str(handoff_path),
                "facts_path": str(facts_path),
                "manifest_path": str(tmp / "manifest.json"),
            }

            result = handoff.verify_manifest(manifest)

            self.assertFalse(result["ok"])
            self.assertIn("SHA256 mismatch", result["errors"])

    def test_verify_manifest_requires_absolute_paths_and_handoff_files_next_to_manifest(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            bundle = tmp / "bundle"
            other = tmp / "other"
            bundle.mkdir()
            other.mkdir()
            session_path = bundle / "rollout.jsonl"
            handoff_path = other / "codex-handoff.md"
            facts_path = bundle / "source-facts.json"
            manifest_path = bundle / "manifest.json"
            session_path.write_text('{"type":"session_meta"}\n', encoding="utf-8")
            handoff_path.write_text("# handoff\n", encoding="utf-8")
            facts_path.write_text("{}", encoding="utf-8")
            manifest_path.write_text("{}", encoding="utf-8")

            relative_manifest = {
                "handoff_version": 1,
                "thread_id": "thread-123",
                "source_session_path": "rollout.jsonl",
                "source_sha256": "wrong",
                "source_size_bytes": session_path.stat().st_size,
                "cwd": "/tmp/project",
                "handoff_path": str(handoff_path),
                "facts_path": str(facts_path),
                "manifest_path": str(manifest_path),
            }
            relative_result = handoff.verify_manifest(relative_manifest)
            self.assertFalse(relative_result["ok"])
            self.assertIn("source_session_path must be absolute", relative_result["errors"])

            split_manifest = {
                "handoff_version": 1,
                "thread_id": "thread-123",
                "source_session_path": str(session_path),
                "source_sha256": handoff.sha256_file(session_path),
                "source_size_bytes": session_path.stat().st_size,
                "cwd": "/tmp/project",
                "handoff_path": str(handoff_path),
                "facts_path": str(facts_path),
                "manifest_path": str(manifest_path),
            }
            split_result = handoff.verify_manifest(split_manifest)
            self.assertFalse(split_result["ok"])
            self.assertIn("handoff_path must be in the same directory as manifest_path", split_result["errors"])

    def test_verify_manifest_requires_manifest_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            session_path = tmp / "rollout.jsonl"
            handoff_path = tmp / "codex-handoff.md"
            facts_path = tmp / "source-facts.json"
            session_path.write_text('{"type":"session_meta"}\n', encoding="utf-8")
            handoff_path.write_text("# handoff\n", encoding="utf-8")
            facts_path.write_text("{}", encoding="utf-8")
            manifest = {
                "handoff_version": 1,
                "thread_id": "thread-123",
                "source_session_path": str(session_path),
                "source_sha256": handoff.sha256_file(session_path),
                "source_size_bytes": session_path.stat().st_size,
                "cwd": "/tmp/project",
                "handoff_path": str(handoff_path),
                "facts_path": str(facts_path),
            }

            result = handoff.verify_manifest(manifest)

            self.assertFalse(result["ok"])
            self.assertIn("Missing manifest field: manifest_path", result["errors"])

    def test_verify_manifest_allows_session_append_after_export(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            session_path = tmp / "rollout.jsonl"
            manifest_path = tmp / "manifest.json"
            handoff_path = tmp / "codex-handoff.md"
            facts_path = tmp / "source-facts.json"
            session_path.write_text('{"type":"session_meta"}\n', encoding="utf-8")
            handoff_path.write_text("# handoff\n", encoding="utf-8")
            facts_path.write_text("{}", encoding="utf-8")
            manifest_path.write_text("{}", encoding="utf-8")
            source_size = session_path.stat().st_size
            manifest = {
                "handoff_version": 1,
                "thread_id": "thread-123",
                "manifest_path": str(manifest_path),
                "source_session_path": str(session_path),
                "source_sha256": handoff.sha256_file(session_path, source_size),
                "source_size_bytes": source_size,
                "cwd": "/tmp/project",
                "handoff_path": str(handoff_path),
                "facts_path": str(facts_path),
            }
            with session_path.open("a", encoding="utf-8") as handle:
                handle.write('{"type":"response_item"}\n')

            result = handoff.verify_manifest(manifest)

            self.assertTrue(result["ok"], result["errors"])

    def test_build_facts_filters_system_developer_context(self):
        events = [
            {
                "type": "response_item",
                "payload": {
                    "item": {
                        "type": "message",
                        "role": "developer",
                        "content": [{"type": "text", "text": "developer secret text"}],
                    }
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "item": {
                        "type": "message",
                        "role": "system",
                        "content": [{"type": "text", "text": "system hidden text"}],
                    }
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "item": {
                        "type": "message",
                        "role": "user",
                        "content": [{"type": "text", "text": "Please inspect /tmp/project/file.py"}],
                    }
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "item": {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "text", "text": "I will run status."}],
                    }
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "item": {
                        "type": "function_call",
                        "arguments": json.dumps({"cmd": "git status --short"}),
                    }
                },
            },
        ]

        facts = handoff.build_facts(events)
        facts_json = json.dumps(facts)

        self.assertEqual([message["role"] for message in facts["messages"]], ["user", "assistant"])
        self.assertIn("git status --short", facts["commands"])
        self.assertNotIn("developer secret text", facts_json)
        self.assertNotIn("system hidden text", facts_json)

    def test_build_facts_extracts_local_paths_without_url_fragments(self):
        events = [
            {
                "type": "response_item",
                "payload": {
                    "item": {
                        "type": "message",
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    "Check /Users/yuchengji/project/file.py, ~/.codex/skills, "
                                    "~/Downloads/output.txt and docs/codex/codex-handoff.md. "
                                    "Do not collect https://example.com/docs/not-local.md"
                                ),
                            }
                        ],
                    }
                },
            }
        ]

        facts = handoff.build_facts(events)

        self.assertIn("/Users/yuchengji/project/file.py", facts["mentioned_paths"])
        self.assertIn("~/.codex/skills", facts["mentioned_paths"])
        self.assertIn("~/Downloads/output.txt", facts["mentioned_paths"])
        self.assertIn("docs/codex/codex-handoff.md", facts["mentioned_paths"])
        self.assertNotIn("/docs/not-local.md", facts["mentioned_paths"])
        self.assertFalse(any("example.com" in path for path in facts["mentioned_paths"]))

    def test_validate_handoff_requires_sections_and_identity(self):
        manifest = {"thread_id": "thread-123", "cwd": "/tmp/project"}
        text = """## Source Identity
source_thread_id: thread-123
cwd: /tmp/project

## Current Goal
Continue.

## User Constraints
No commits.

## Decisions
Use manifest identity.

## Completed Work
Library drafted.

## Changed Files
Two files.

## Verification
Unit tests.

## Open Issues
None.

## Next Actions
Run import.

## Do Not Repeat
Do not load full transcript.

## Import Command
python3 scripts/import_thread_handoff.py --manifest manifest.json
"""

        valid = handoff.validate_handoff_text(text, manifest)
        invalid = handoff.validate_handoff_text(text.replace("thread-123", "thread-456"), manifest)

        self.assertTrue(valid["ok"], valid["errors"])
        self.assertFalse(invalid["ok"])
        self.assertIn("source_thread_id mismatch", invalid["errors"])

    def test_validate_handoff_identity_only_uses_source_identity_section(self):
        manifest = {"thread_id": "thread-123", "cwd": "/tmp/project"}
        text = """## Source Identity
source_thread_id: wrong-thread
cwd: /wrong/project

## Current Goal
Expected values appear here but must not satisfy identity.
source_thread_id: thread-123
cwd: /tmp/project

## User Constraints
No commits.

## Decisions
Use manifest identity.

## Completed Work
Library drafted.

## Changed Files
Two files.

## Verification
Unit tests.

## Open Issues
None.

## Next Actions
Run import.

## Do Not Repeat
Do not load full transcript.

## Import Command
python3 scripts/import_thread_handoff.py --manifest manifest.json
"""

        result = handoff.validate_handoff_text(text, manifest)

        self.assertFalse(result["ok"])
        self.assertIn("source_thread_id mismatch", result["errors"])
        self.assertIn("cwd mismatch", result["errors"])

    def test_validate_handoff_reports_pollution_line_numbers_and_spaced_secrets(self):
        manifest = {"thread_id": "thread-123", "cwd": "/tmp/project"}
        text = """## Source Identity
source_thread_id: thread-123
cwd: /tmp/project

## Current Goal
Continue.

## User Constraints
No commits.

## Decisions
Use manifest identity.

## Completed Work
Library drafted.

## Changed Files
Two files.

## Verification
openai_api_key = should-not-appear

## Open Issues
None.

## Next Actions
Run import.

## Do Not Repeat
Do not include DEVELOPER INSTRUCTIONS.

## Import Command
python3 scripts/import_thread_handoff.py --manifest manifest.json
"""

        result = handoff.validate_handoff_text(text, manifest)

        self.assertFalse(result["ok"])
        self.assertTrue(any("OPENAI_API_KEY" in error and "line 21" in error for error in result["errors"]))
        self.assertTrue(any("developer instructions" in error and "line 30" in error for error in result["errors"]))

    def test_validate_handoff_rejects_missing_required_heading(self):
        manifest = {"thread_id": "thread-123", "cwd": "/tmp/project"}
        text = """## Source Identity
source_thread_id: thread-123
cwd: /tmp/project

## Current Goal
Continue.

## User Constraints
No commits.

## Decisions
Use manifest identity.

## Completed Work
Library drafted.

## Changed Files
Two files.

## Verification
Unit tests.

## Open Issues
None.

## Next Actions
Run import.

## Import Command
python3 scripts/import_thread_handoff.py --manifest manifest.json
"""

        result = handoff.validate_handoff_text(text, manifest)

        self.assertFalse(result["ok"])
        self.assertIn("Missing heading: Do Not Repeat", result["errors"])

    def test_validate_handoff_rejects_required_heading_at_wrong_level(self):
        manifest = {
            "thread_id": "thread-123",
            "cwd": "/tmp/project",
            "manifest_path": "/tmp/project/docs/codex/handoffs/manifest.json",
        }
        text = self.valid_handoff_text(manifest).replace("## Current Goal", "### Current Goal")

        result = handoff.validate_handoff_text(text, manifest)

        self.assertFalse(result["ok"])
        self.assertIn("Missing heading: Current Goal", result["errors"])

    def test_validate_handoff_rejects_empty_required_section_and_core_placeholders(self):
        manifest = {
            "thread_id": "thread-123",
            "cwd": "/tmp/project",
            "manifest_path": "/tmp/project/docs/codex/handoffs/manifest.json",
        }
        text = self.valid_handoff_text(manifest).replace(
            "Continue the current implementation from the verified handoff.",
            "Write the current goal here.",
        )
        text = text.replace("Do not commit.", "")

        result = handoff.validate_handoff_text(text, manifest)

        self.assertFalse(result["ok"])
        self.assertIn("Empty section: User Constraints", result["errors"])
        self.assertIn("Template placeholder content in section: Current Goal", result["errors"])

    def test_validate_handoff_import_command_must_use_specific_section_and_manifest_path(self):
        manifest = {
            "thread_id": "thread-123",
            "cwd": "/tmp/project",
            "manifest_path": "/tmp/project/docs/codex/handoffs/manifest.json",
        }
        text = self.valid_handoff_text(manifest).replace(
            f"--manifest {manifest['manifest_path']}",
            "--manifest /tmp/project/docs/codex/handoffs/other.json",
        )
        text = text.replace(
            "Continue the current implementation from the verified handoff.",
            f"python3 helper.py --manifest {manifest['manifest_path']}",
        )

        result = handoff.validate_handoff_text(text, manifest)

        self.assertFalse(result["ok"])
        self.assertIn("Import Command must contain --manifest with the exact manifest_path", result["errors"])

    def test_validate_handoff_import_command_ignores_comment_manifest_path_bypass(self):
        manifest = {
            "thread_id": "thread-123",
            "cwd": "/tmp/project",
            "manifest_path": "/tmp/project/docs/codex/handoffs/manifest.json",
        }
        text = self.valid_handoff_text(manifest).replace(
            f'python3 "$SKILL_DIR/scripts/import_thread_handoff.py" --manifest {manifest["manifest_path"]}',
            (
                f"# correct manifest is {manifest['manifest_path']}\n"
                'python3 "$SKILL_DIR/scripts/import_thread_handoff.py" '
                "--manifest /tmp/project/docs/codex/handoffs/wrong.json"
            ),
        )

        result = handoff.validate_handoff_text(text, manifest)

        self.assertFalse(result["ok"])
        self.assertIn("Import Command must contain --manifest with the exact manifest_path", result["errors"])

    def test_validate_handoff_import_command_accepts_equals_manifest_arg(self):
        manifest = {
            "thread_id": "thread-123",
            "cwd": "/tmp/project",
            "manifest_path": "/tmp/project/docs/codex/handoffs/manifest.json",
        }
        text = self.valid_handoff_text(manifest).replace(
            f"--manifest {manifest['manifest_path']}",
            f"--manifest={manifest['manifest_path']}",
        )

        result = handoff.validate_handoff_text(text, manifest)

        self.assertTrue(result["ok"], result["errors"])

    def test_validate_handoff_rejects_oversized_handoff(self):
        manifest = {
            "thread_id": "thread-123",
            "cwd": "/tmp/project",
            "manifest_path": "/tmp/project/docs/codex/handoffs/manifest.json",
        }
        text = self.valid_handoff_text(manifest).replace(
            "Implemented shared validation and CLI checks.",
            "A" * (handoff.MAX_HANDOFF_CHARS + 1),
        )

        result = handoff.validate_handoff_text(text, manifest)

        self.assertFalse(result["ok"])
        self.assertIn(
            f"codex-handoff.md exceeds MAX_HANDOFF_CHARS ({handoff.MAX_HANDOFF_CHARS})",
            result["errors"],
        )

    def test_import_cli_rejects_invalid_handoff_content(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            session_path = tmp / "rollout.jsonl"
            manifest_path = tmp / "manifest.json"
            handoff_path = tmp / "codex-handoff.md"
            facts_path = tmp / "source-facts.json"
            session_path.write_text('{"type":"session_meta"}\n', encoding="utf-8")
            facts_path.write_text("{}", encoding="utf-8")
            manifest = {
                "handoff_version": 1,
                "thread_id": "thread-123",
                "manifest_path": str(manifest_path),
                "source_session_path": str(session_path),
                "source_sha256": handoff.sha256_file(session_path),
                "source_size_bytes": session_path.stat().st_size,
                "cwd": "/tmp/project",
                "handoff_path": str(handoff_path),
                "facts_path": str(facts_path),
            }
            handoff_path.write_text(self.valid_handoff_text(manifest).replace("Unit tests passed.", "TODO"), encoding="utf-8")
            handoff.write_json(manifest_path, manifest)

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "import_thread_handoff.py"),
                    "--manifest",
                    str(manifest_path),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 1)
            self.assertIn("ERROR: Template placeholder content in section: Verification", completed.stderr)

    def test_import_cli_warns_not_to_read_source_facts_in_full(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            session_path = tmp / "rollout.jsonl"
            manifest_path = tmp / "manifest.json"
            handoff_path = tmp / "codex-handoff.md"
            facts_path = tmp / "source-facts.json"
            session_path.write_text('{"type":"session_meta"}\n', encoding="utf-8")
            facts_path.write_text("{}", encoding="utf-8")
            manifest = {
                "handoff_version": 1,
                "thread_id": "thread-123",
                "manifest_path": str(manifest_path),
                "source_session_path": str(session_path),
                "source_sha256": handoff.sha256_file(session_path),
                "source_size_bytes": session_path.stat().st_size,
                "cwd": "/tmp/project",
                "handoff_path": str(handoff_path),
                "facts_path": str(facts_path),
            }
            handoff_path.write_text(self.valid_handoff_text(manifest), encoding="utf-8")
            handoff.write_json(manifest_path, manifest)

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "import_thread_handoff.py"),
                    "--manifest",
                    str(manifest_path),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0)
            self.assertIn("Do not read source-facts.json in full", completed.stdout)
            self.assertIn("rg/jq/sed", completed.stdout)

    def test_import_cli_preserves_expect_thread_id_mismatch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "handoffs"
            manifest = self.write_valid_bundle(
                root,
                "2026-05-01-expect12",
                "expect12-1111-2222-3333-444444444444",
                "Expected Thread",
                "2026-05-01T12:00:00Z",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "import_thread_handoff.py"),
                    "--manifest",
                    manifest["manifest_path"],
                    "--expect-thread-id",
                    "wrong-thread",
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 1)
            self.assertIn("thread_id mismatch", completed.stderr)

    def test_import_cli_prints_external_handoff_path_when_present(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "handoffs"
            manifest = self.write_valid_bundle(
                root,
                "2026-05-01-extprint",
                "extprint-1111-2222-3333-444444444444",
                "External Print",
                "2026-05-01T12:00:00Z",
            )
            external_path = Path(manifest["manifest_path"]).parent / "external-handoff.md"
            external_path.write_text(self.valid_external_handoff_text(manifest), encoding="utf-8")
            manifest["external_handoff_path"] = str(external_path)
            handoff.write_json(manifest["manifest_path"], manifest)

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "import_thread_handoff.py"),
                    "--manifest",
                    manifest["manifest_path"],
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn(f"external_handoff: {external_path}", completed.stdout)

    def test_handoff_list_prints_short_id_title_status_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "handoffs"
            manifest = self.write_valid_bundle(
                root,
                "2026-05-01-abcdef12",
                "abcdef12-1111-2222-3333-444444444444",
                "Useful Chat Title",
                "2026-05-01T12:00:00Z",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "handoff.py"),
                    "list",
                    "--root",
                    str(root),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("abcdef12", completed.stdout)
            self.assertIn("Useful Chat Title", completed.stdout)
            self.assertIn("valid", completed.stdout)
            self.assertIn(manifest["manifest_path"], completed.stdout)

    def test_handoff_list_marks_invalid_existing_external_handoff(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "handoffs"
            manifest = self.write_valid_bundle(
                root,
                "2026-05-01-bad99999",
                "bad99999-1111-2222-3333-444444444444",
                "Bundle With Bad External Handoff",
                "2026-05-01T12:00:00Z",
            )
            self.write_invalid_external_handoff(manifest)

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "handoff.py"),
                    "list",
                    "--root",
                    str(root),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("bad99999", completed.stdout)
            self.assertIn("invalid", completed.stdout)

    def test_handoff_import_short_id_requires_unique_match(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "handoffs"
            self.write_valid_bundle(
                root,
                "2026-05-01-abcdef12",
                "abcdef12-1111-2222-3333-444444444444",
                "First Chat",
                "2026-05-01T12:00:00Z",
            )
            self.write_valid_bundle(
                root,
                "2026-05-01-abcdef99",
                "abcdef99-1111-2222-3333-444444444444",
                "Second Chat",
                "2026-05-01T13:00:00Z",
            )

            ambiguous = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "handoff.py"),
                    "import",
                    "abcdef",
                    "--root",
                    str(root),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            exact = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "handoff.py"),
                    "import",
                    "abcdef99",
                    "--root",
                    str(root),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(ambiguous.returncode, 1)
            self.assertIn("Ambiguous handoff id", ambiguous.stderr)
            self.assertEqual(exact.returncode, 0, exact.stderr)
            self.assertIn("Handoff bundle is verified and valid", exact.stdout)
            self.assertIn("Second Chat", exact.stdout)

    def test_handoff_latest_imports_most_recent_valid_bundle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "handoffs"
            self.write_valid_bundle(
                root,
                "2026-05-01-aaa11111",
                "aaa11111-1111-2222-3333-444444444444",
                "Older Chat",
                "2026-05-01T12:00:00Z",
            )
            self.write_valid_bundle(
                root,
                "2026-05-01-bbb22222",
                "bbb22222-1111-2222-3333-444444444444",
                "Newest Chat",
                "2026-05-01T13:00:00Z",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "handoff.py"),
                    "latest",
                    "--root",
                    str(root),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("bbb22222", completed.stdout)
            self.assertIn("Newest Chat", completed.stdout)
            self.assertIn("Handoff bundle is verified and valid", completed.stdout)

    def test_validate_external_handoff_requires_sections_and_focus(self):
        manifest = {
            "thread_id": "thread-123",
            "cwd": "/tmp/project",
            "manifest_path": "/tmp/project/docs/codex/handoffs/manifest.json",
        }
        valid = handoff.validate_external_handoff_text(self.valid_external_handoff_text(manifest), manifest)
        invalid = handoff.validate_external_handoff_text(
            self.valid_external_handoff_text(manifest).replace("## Suggested Capabilities", "### Suggested Capabilities"),
            manifest,
        )

        self.assertTrue(valid["ok"], valid["errors"])
        self.assertFalse(invalid["ok"])
        self.assertIn("Missing external heading: Suggested Capabilities", invalid["errors"])

        for bad_focus in ("", "Write the next session focus here."):
            with self.subTest(next_focus=bad_focus):
                focus_result = handoff.validate_external_handoff_text(
                    self.valid_external_handoff_text(manifest, next_focus=bad_focus),
                    manifest,
                )

                self.assertFalse(focus_result["ok"])
                self.assertTrue(any("Next Session Focus" in error for error in focus_result["errors"]))

    def test_validate_external_handoff_rejects_sensitive_markers(self):
        manifest = {
            "thread_id": "thread-123",
            "cwd": "/tmp/project",
            "manifest_path": "/tmp/project/docs/codex/handoffs/manifest.json",
        }
        benign_text = self.valid_external_handoff_text(manifest).replace(
            "Secrets and raw transcripts are intentionally excluded.",
            "Authorization header material is intentionally not shown here.",
        )
        benign_result = handoff.validate_external_handoff_text(benign_text, manifest)
        self.assertTrue(benign_result["ok"], benign_result["errors"])

        cases = (
            ("Authorization: Bearer redacted-placeholder", "authorization header"),
            ("Cookie=redacted-placeholder", "cookie assignment"),
            ("Developer instructions: redacted-placeholder", "developer instructions"),
            ("openai_api_key = fake-redacted-placeholder", "OPENAI_API_KEY"),
            ("api_key = fake-redacted-placeholder", "API key assignment"),
            ("client_secret = fake-redacted-placeholder", "client secret assignment"),
            ("AWS_SECRET_ACCESS_KEY=fake-redacted-placeholder", "AWS secret access key"),
            ("sk-proj-fakeplaceholdervalue123456", "OpenAI token"),
            ("xoxb-fake-placeholder-value-123456", "Slack token"),
            ("ghp_fakeplaceholdervalue123456", "GitHub token"),
        )
        for replacement, expected_marker in cases:
            with self.subTest(expected_marker=expected_marker):
                text = self.valid_external_handoff_text(manifest).replace(
                    "Secrets and raw transcripts are intentionally excluded.",
                    replacement,
                )

                result = handoff.validate_external_handoff_text(text, manifest)

                self.assertFalse(result["ok"])
                self.assertTrue(
                    any(expected_marker.lower() in error.lower() for error in result["errors"]),
                    result["errors"],
                )

    def test_export_cli_external_flag_creates_external_handoff(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            session_path = tmp / "rollout.jsonl"
            out_root = tmp / "handoffs"
            self.write_jsonl(
                session_path,
                [
                    {
                        "type": "session_meta",
                        "payload": {"id": "thread-12345678", "cwd": "/tmp/project"},
                    }
                ],
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "export_thread_handoff.py"),
                    "--session-path",
                    str(session_path),
                    "--out-root",
                    str(out_root),
                    "--external",
                    "--next-focus",
                    "Review external AI risks.",
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            external_paths = list(out_root.glob("*/external-handoff.md"))
            self.assertEqual(len(external_paths), 1)
            external_path = external_paths[0]
            external_text = external_path.read_text(encoding="utf-8")
            manifest = json.loads((external_path.parent / "manifest.json").read_text(encoding="utf-8"))
            validation = handoff.validate_external_handoff_text(external_text, manifest)

            self.assertIn("Review external AI risks.", external_text)
            self.assertIn("## Purpose for External AI", external_text)
            self.assertIn("## What You Cannot Access", external_text)
            self.assertIn("## Suggested Capabilities", external_text)
            self.assertIn("## Recommended Prompt to External AI", external_text)
            self.assertFalse(validation["ok"])
            self.assertTrue(any("Current Goal" in error for error in validation["errors"]), validation["errors"])

    def test_export_cli_without_external_flag_keeps_old_bundle_shape(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            session_path = tmp / "rollout.jsonl"
            out_root = tmp / "handoffs"
            self.write_jsonl(
                session_path,
                [
                    {
                        "type": "session_meta",
                        "payload": {"id": "thread-abcdefgh", "cwd": "/tmp/project"},
                    }
                ],
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "export_thread_handoff.py"),
                    "--session-path",
                    str(session_path),
                    "--out-root",
                    str(out_root),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(list(out_root.glob("*/external-handoff.md")), [])

    def test_validate_bundle_accepts_missing_external_handoff(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "handoffs"
            manifest = self.write_valid_bundle(
                root,
                "2026-05-01-abc12345",
                "abc12345-1111-2222-3333-444444444444",
                "Existing Bundle",
                "2026-05-01T12:00:00Z",
            )

            result = handoff.validate_bundle(manifest)

            self.assertTrue(result["ok"], result["errors"])

    def test_validate_bundle_rejects_invalid_existing_external_handoff(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "handoffs"
            manifest = self.write_valid_bundle(
                root,
                "2026-05-01-bad99999",
                "bad99999-1111-2222-3333-444444444444",
                "Bundle With Bad External Handoff",
                "2026-05-01T12:00:00Z",
            )
            self.write_invalid_external_handoff(manifest)

            result = handoff.validate_bundle(manifest)

            self.assertFalse(result["ok"])
            self.assertTrue(any("Recommended Prompt to External AI" in error for error in result["errors"]))

    def test_validate_cli_rejects_invalid_existing_external_handoff(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "handoffs"
            manifest = self.write_valid_bundle(
                root,
                "2026-05-01-cli99999",
                "cli99999-1111-2222-3333-444444444444",
                "CLI Bad External Handoff",
                "2026-05-01T12:00:00Z",
            )
            self.write_invalid_external_handoff(manifest)

            completed = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_DIR / "scripts" / "validate_handoff.py"),
                    "--manifest",
                    manifest["manifest_path"],
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 1)
            self.assertIn("Recommended Prompt to External AI", completed.stderr)


if __name__ == "__main__":
    unittest.main()
