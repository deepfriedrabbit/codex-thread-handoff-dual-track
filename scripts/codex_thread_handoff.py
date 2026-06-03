"""Shared helpers for codex-thread-handoff export/import scripts."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
import shlex
from collections import Counter
from pathlib import Path


REQUIRED_HANDOFF_HEADINGS = (
    "Source Identity",
    "Current Goal",
    "User Constraints",
    "Decisions",
    "Completed Work",
    "Changed Files",
    "Verification",
    "Open Issues",
    "Next Actions",
    "Do Not Repeat",
    "Import Command",
)

EXTERNAL_HANDOFF_HEADINGS = (
    "Purpose for External AI",
    "What You Can Trust",
    "What You Cannot Access",
    "Current Goal",
    "Next Session Focus",
    "Repo / Artifact Map",
    "Key Decisions",
    "Completed Work",
    "Open Issues",
    "Verification Evidence",
    "Suggested Capabilities",
    "Sensitive Data Redaction Notes",
    "Recommended Prompt to External AI",
)

CORE_EXTERNAL_HEADINGS = (
    "Purpose for External AI",
    "What You Can Trust",
    "What You Cannot Access",
    "Current Goal",
    "Next Session Focus",
    "Key Decisions",
    "Completed Work",
    "Open Issues",
    "Verification Evidence",
    "Recommended Prompt to External AI",
)

MAX_HANDOFF_CHARS = 12000

POLLUTION_MARKERS = (
    "<claude-mem-context>",
    "Memory Context",
    "You are Codex",
    "developer instructions",
    "BEGIN PRIVATE KEY",
    "OPENAI_API_KEY=",
    "ANTHROPIC_API_KEY=",
)

_POLLUTION_PATTERNS = (
    ("<claude-mem-context>", re.compile(r"<claude-mem-context>", re.IGNORECASE)),
    ("Memory Context", re.compile(r"\bMemory Context\b", re.IGNORECASE)),
    ("You are Codex", re.compile(r"\bYou are Codex\b", re.IGNORECASE)),
    ("developer instructions", re.compile(r"\bdeveloper instructions\b", re.IGNORECASE)),
    ("BEGIN PRIVATE KEY", re.compile(r"BEGIN\s+PRIVATE\s+KEY", re.IGNORECASE)),
    ("OPENAI_API_KEY", re.compile(r"\bOPENAI_API_KEY\s*=", re.IGNORECASE)),
    ("ANTHROPIC_API_KEY", re.compile(r"\bANTHROPIC_API_KEY\s*=", re.IGNORECASE)),
)

EXTERNAL_SENSITIVE_PATTERNS = (
    ("authorization header", re.compile(r"\bauthorization\s*:\s*\S+", re.IGNORECASE)),
    ("cookie header", re.compile(r"\bcookie\s*:\s*\S+", re.IGNORECASE)),
    ("cookie assignment", re.compile(r"\bcookie\s*=\s*\S+", re.IGNORECASE)),
    ("developer instructions", re.compile(r"\bdeveloper\s+instructions\b", re.IGNORECASE)),
    ("OPENAI_API_KEY", re.compile(r"\bo\s*p\s*e\s*n\s*a\s*i[\s_-]*a\s*p\s*i[\s_-]*k\s*e\s*y\s*=", re.IGNORECASE)),
    ("ANTHROPIC_API_KEY", re.compile(r"\ba\s*n\s*t\s*h\s*r\s*o\s*p\s*i\s*c[\s_-]*a\s*p\s*i[\s_-]*k\s*e\s*y\s*=", re.IGNORECASE)),
    ("API key assignment", re.compile(r"\b[a-z0-9_]*api[\s_-]*key[a-z0-9_]*\s*=", re.IGNORECASE)),
    ("client secret assignment", re.compile(r"\b[a-z0-9_]*client[\s_-]*secret[a-z0-9_]*\s*=", re.IGNORECASE)),
    ("AWS secret access key", re.compile(r"\bAWS_SECRET_ACCESS_KEY\s*=", re.IGNORECASE)),
    ("OpenAI token", re.compile(r"\bsk-proj-[A-Za-z0-9_-]{8,}\b")),
    ("Slack token", re.compile(r"\bxoxb-[A-Za-z0-9-]{8,}\b")),
    ("GitHub token", re.compile(r"\bghp_[A-Za-z0-9_]{8,}\b")),
    ("token assignment", re.compile(r"\b[a-z0-9_]*token[a-z0-9_]*\s*=", re.IGNORECASE)),
    ("password assignment", re.compile(r"\b[a-z0-9_]*password[a-z0-9_]*\s*=", re.IGNORECASE)),
    ("private key", re.compile(r"BEGIN\s+PRIVATE\s+KEY", re.IGNORECASE)),
)

CORE_CONTENT_HEADINGS = (
    "Current Goal",
    "Decisions",
    "Completed Work",
    "Verification",
    "Next Actions",
    "Do Not Repeat",
)

TEMPLATE_PLACEHOLDER_PHRASES = (
    "TODO",
    "Write the current goal here",
    "Record decisions",
    "Record completed work",
    "Record commands and results",
    "Summarize the current task goal",
    "Replace this placeholder",
    "Write verified",
    "Write key",
    "Write completed",
    "Write open",
    "Write recommended",
    "Continue from the first concrete next action",
    "Record failed attempts",
)

EXTERNAL_TEMPLATE_PLACEHOLDER_PHRASES = TEMPLATE_PLACEHOLDER_PHRASES + (
    "Write the next session focus here",
    "Write next session focus here",
    "Next session focus here",
)


def utc_now_iso():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path, byte_limit=None):
    digest = hashlib.sha256()
    remaining = byte_limit
    with open(path, "rb") as handle:
        while True:
            read_size = 1024 * 1024
            if remaining is not None:
                if remaining <= 0:
                    break
                read_size = min(read_size, remaining)
            chunk = handle.read(read_size)
            if not chunk:
                break
            digest.update(chunk)
            if remaining is not None:
                remaining -= len(chunk)
    return digest.hexdigest()


def load_session(session_path):
    events = []
    with open(session_path, "r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_number}: {exc.msg}") from exc
    return events


def session_meta(events):
    for event in events:
        if event.get("type") == "session_meta" or event.get("event_type") == "session_meta":
            return event.get("payload", event)
    return None


def content_text(content):
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [content_text(item) for item in content]
        return "\n".join(part for part in parts if part)
    if isinstance(content, dict):
        if isinstance(content.get("text"), str):
            return content["text"]
        if isinstance(content.get("content"), (str, list, dict)):
            return content_text(content["content"])
    return ""


def truncate(text, limit=4000):
    if text is None:
        return ""
    text = str(text)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 15)] + "\n[...truncated]"


def command_from_response_item(payload):
    item = payload.get("item", payload) if isinstance(payload, dict) else {}
    if not isinstance(item, dict) or item.get("type") != "function_call":
        return None

    arguments = item.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return None

    if isinstance(arguments, dict) and isinstance(arguments.get("cmd"), str):
        return arguments["cmd"]
    return None


def _mentioned_paths(text):
    paths = []
    seen = set()
    for token in re.split(r"\s+", text):
        if "://" in token:
            continue
        candidate = token.strip(" \t\r\n,.;:)]}>\"'")
        candidate = candidate.lstrip("([{<\"'")
        if not candidate:
            continue
        if candidate.startswith("//"):
            continue
        if not (
            candidate.startswith("/")
            or candidate.startswith("~/")
            or candidate.startswith("~/.")
            or candidate.startswith("docs/")
        ):
            continue
        if candidate not in seen:
            seen.add(candidate)
            paths.append(candidate)
    return paths


def build_facts(events):
    event_counts = Counter()
    messages = []
    commands = []
    mentioned_paths = []
    seen_paths = set()

    for event in events:
        event_type = event.get("type") or event.get("event_type") or "unknown"
        event_counts[event_type] += 1

        payload = event.get("payload", event)
        command = command_from_response_item(payload)
        if command:
            commands.append(command)

        item = payload.get("item", payload) if isinstance(payload, dict) else {}
        if not isinstance(item, dict):
            continue

        role = item.get("role") or payload.get("role")
        if role not in {"user", "assistant"}:
            continue

        text = content_text(item.get("content", payload.get("content")))
        if not text:
            continue

        messages.append({"role": role, "text": truncate(text)})
        for path in _mentioned_paths(text):
            if path and path not in seen_paths:
                seen_paths.add(path)
                mentioned_paths.append(path)

    return {
        "event_counts": dict(sorted(event_counts.items())),
        "messages": messages,
        "commands": commands,
        "mentioned_paths": mentioned_paths,
    }


def build_manifest(session_path, events, thread_name, exported_at):
    meta = session_meta(events)
    if not meta or not meta.get("id") or not meta.get("cwd"):
        raise ValueError("session_meta.payload.id and cwd are required")

    source_session_path = str(Path(session_path).resolve())
    source_size_bytes = Path(source_session_path).stat().st_size
    return {
        "handoff_version": 1,
        "thread_id": meta["id"],
        "thread_name": thread_name,
        "source_session_path": source_session_path,
        "source_sha256": sha256_file(source_session_path, source_size_bytes),
        "source_size_bytes": source_size_bytes,
        "cwd": meta["cwd"],
        "exported_at": exported_at,
    }


def verify_manifest(manifest, expect_thread_id=None, expect_cwd=None):
    errors = []
    required = (
        "handoff_version",
        "thread_id",
        "manifest_path",
        "source_session_path",
        "source_sha256",
        "source_size_bytes",
        "cwd",
        "handoff_path",
        "facts_path",
    )
    for key in required:
        if key not in manifest:
            errors.append(f"Missing manifest field: {key}")

    if manifest.get("handoff_version") != 1:
        errors.append("Unsupported handoff_version")
    if expect_thread_id is not None and manifest.get("thread_id") != expect_thread_id:
        errors.append("thread_id mismatch")
    if expect_cwd is not None and manifest.get("cwd") != expect_cwd:
        errors.append("cwd mismatch")

    resolved_paths = {}
    for key in ("manifest_path", "source_session_path", "handoff_path", "facts_path"):
        value = manifest.get(key)
        if not value:
            continue
        path = Path(value)
        if not path.is_absolute():
            errors.append(f"{key} must be absolute")
            continue
        resolved_paths[key] = path.resolve()

    source_path = resolved_paths.get("source_session_path")
    if source_path:
        if not source_path.exists():
            errors.append(f"source_session_path does not exist: {source_path}")
        else:
            source_size = manifest.get("source_size_bytes")
            if not isinstance(source_size, int) or source_size < 0:
                errors.append("source_size_bytes must be a non-negative integer")
                source_size = None
            elif source_path.stat().st_size < source_size:
                errors.append("source_session_path is shorter than source_size_bytes")
            actual = sha256_file(source_path, source_size) if source_size is not None else sha256_file(source_path)
            if manifest.get("source_sha256") != actual:
                errors.append("SHA256 mismatch")

    for key in ("handoff_path", "facts_path"):
        path = resolved_paths.get(key)
        if path and not path.exists():
            errors.append(f"{key} does not exist: {path}")

    manifest_path = resolved_paths.get("manifest_path")
    if manifest_path:
        manifest_dir = manifest_path.parent
        for key in ("handoff_path", "facts_path"):
            path = resolved_paths.get(key)
            if path and path.parent != manifest_dir:
                errors.append(f"{key} must be in the same directory as manifest_path")

    return {"ok": not errors, "errors": errors}


def _section_text(text, heading):
    match = re.search(rf"^##\s+{re.escape(heading)}\s*$", text, flags=re.MULTILINE)
    if not match:
        return None
    start = match.end()
    next_heading = re.search(r"^##\s+", text[start:], flags=re.MULTILINE)
    end = start + next_heading.start() if next_heading else len(text)
    return text[start:end]


def _section_values(section):
    values = {}
    if section is None:
        return values
    for line in section.splitlines():
        stripped = line.strip()
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        if key in {"source_thread_id", "cwd"}:
            values[key] = value.strip()
    return values


def _pollution_errors(text):
    errors = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for label, pattern in _POLLUTION_PATTERNS:
            if pattern.search(line):
                errors.append(f"Pollution marker found on line {line_number}: {label}")
    return errors


def _contains_template_placeholder(section):
    lowered = section.lower()
    return any(phrase.lower() in lowered for phrase in TEMPLATE_PLACEHOLDER_PHRASES)


def _import_command_manifest_path(section):
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "--manifest" not in stripped:
            continue
        try:
            parts = shlex.split(stripped)
        except ValueError:
            continue
        for index, part in enumerate(parts):
            if part == "--manifest":
                if index + 1 < len(parts):
                    return parts[index + 1]
                return None
            if part.startswith("--manifest="):
                return part.split("=", 1)[1]
    return None


def validate_handoff_text(text, manifest):
    errors = []
    if len(text) > MAX_HANDOFF_CHARS:
        errors.append(f"codex-handoff.md exceeds MAX_HANDOFF_CHARS ({MAX_HANDOFF_CHARS})")
    errors.extend(_pollution_errors(text))

    for heading in REQUIRED_HANDOFF_HEADINGS:
        section = _section_text(text, heading)
        if section is None:
            errors.append(f"Missing heading: {heading}")
            continue
        if not section.strip():
            errors.append(f"Empty section: {heading}")

    for heading in CORE_CONTENT_HEADINGS:
        section = _section_text(text, heading)
        if section is not None and _contains_template_placeholder(section):
            errors.append(f"Template placeholder content in section: {heading}")

    source_identity = _section_values(_section_text(text, "Source Identity"))
    expected_thread_id = manifest.get("thread_id")
    expected_cwd = manifest.get("cwd")
    if expected_thread_id and source_identity.get("source_thread_id") != str(expected_thread_id):
        errors.append("source_thread_id mismatch")
    if expected_cwd and source_identity.get("cwd") != str(expected_cwd):
        errors.append("cwd mismatch")

    import_text = _section_text(text, "Import Command") or ""
    if "python3" not in import_text or "--manifest" not in import_text:
        errors.append("Import Command must contain python3 and --manifest")
    expected_manifest_path = manifest.get("manifest_path")
    actual_manifest_path = _import_command_manifest_path(import_text)
    if expected_manifest_path and actual_manifest_path != str(expected_manifest_path):
        errors.append("Import Command must contain --manifest with the exact manifest_path")

    return {"ok": not errors, "errors": errors}


def _sensitive_external_errors(text):
    errors = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for label, pattern in EXTERNAL_SENSITIVE_PATTERNS:
            if pattern.search(line):
                errors.append(f"External sensitive marker found on line {line_number}: {label}")
    return errors


def _contains_external_placeholder(section):
    lowered = section.strip().lower()
    if not lowered:
        return False
    return any(phrase.lower() in lowered for phrase in EXTERNAL_TEMPLATE_PLACEHOLDER_PHRASES)


def _placeholder_like_focus(section):
    focus = section.strip().lower().rstrip(".")
    return focus in {"tbd", "n/a", "none"} or _contains_external_placeholder(section)


def validate_external_handoff_text(text, manifest):
    errors = []
    errors.extend(_pollution_errors(text))
    errors.extend(_sensitive_external_errors(text))

    for heading in EXTERNAL_HANDOFF_HEADINGS:
        section = _section_text(text, heading)
        if section is None:
            errors.append(f"Missing external heading: {heading}")
            continue
        if not section.strip():
            errors.append(f"Empty external section: {heading}")

    for heading in CORE_EXTERNAL_HEADINGS:
        section = _section_text(text, heading)
        if section is not None and _contains_external_placeholder(section):
            errors.append(f"Template placeholder content in external section: {heading}")

    next_focus = _section_text(text, "Next Session Focus")
    if next_focus is not None:
        focus = next_focus.strip()
        if not focus:
            errors.append("Empty external section: Next Session Focus")
        elif _placeholder_like_focus(focus):
            errors.append("Template placeholder content in external section: Next Session Focus")

    expected_thread_id = manifest.get("thread_id")
    trust_text = _section_text(text, "What You Can Trust") or ""
    if expected_thread_id and str(expected_thread_id) not in trust_text:
        errors.append("External handoff must mention the source thread_id in What You Can Trust")

    return {"ok": not errors, "errors": errors}


def external_handoff_path(manifest):
    explicit = manifest.get("external_handoff_path")
    if explicit:
        return Path(explicit)
    manifest_path = manifest.get("manifest_path")
    if not manifest_path:
        return None
    return Path(manifest_path).parent / "external-handoff.md"


def validate_bundle(manifest):
    manifest_result = verify_manifest(manifest)
    errors = list(manifest_result.get("errors", []))
    ok = manifest_result["ok"]

    handoff_path_value = manifest.get("handoff_path")
    handoff_path = Path(handoff_path_value) if handoff_path_value else None
    if handoff_path and handoff_path.exists():
        handoff_result = validate_handoff_text(handoff_path.read_text(encoding="utf-8"), manifest)
        errors.extend(handoff_result.get("errors", []))
        ok = ok and handoff_result["ok"]

    external_path = external_handoff_path(manifest)
    explicit_external_path = bool(manifest.get("external_handoff_path"))
    if external_path and (external_path.exists() or explicit_external_path):
        manifest_path = Path(manifest.get("manifest_path", "")).resolve()
        if not external_path.is_absolute():
            errors.append("external_handoff_path must be absolute when present")
            ok = False
        elif external_path.resolve().parent != manifest_path.parent:
            errors.append("external_handoff_path must be in the same directory as manifest_path")
            ok = False
        elif not external_path.exists():
            errors.append(f"external_handoff_path does not exist: {external_path}")
            ok = False
        else:
            external_result = validate_external_handoff_text(external_path.read_text(encoding="utf-8"), manifest)
            errors.extend(external_result.get("errors", []))
            ok = ok and external_result["ok"]

    return {"ok": ok and not errors, "errors": errors}


def read_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
