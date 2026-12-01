"""Validate saved calls against the bundled schema and capture invariants.

No optional dependencies. The schema evaluator supports only keywords used in
our bundled schema; it is not a general-purpose JSON Schema implementation.
"""

import base64
import binascii
import json
import math
from pathlib import Path


def load_schema():
    return json.loads((Path(__file__).parent / "schemas" / "call.schema.json").read_text(encoding="utf-8"))


def _validate(value, rule, path, errors):
    if "anyOf" in rule:
        alternatives = []
        for branch in rule["anyOf"]:
            branch_errors = []
            _validate(value, branch, path, branch_errors)
            alternatives.append(branch_errors)
        if all(alternatives):
            errors.append(f"{path}: no allowed schema branch matched")
        return
    kind = rule.get("type")
    types = {
        "object": isinstance(value, dict), "array": isinstance(value, list),
        "string": isinstance(value, str), "boolean": type(value) is bool,
        "integer": type(value) is int,
        "number": type(value) in (int, float) and (not isinstance(value, float) or math.isfinite(value)),
        "null": value is None,
    }
    if kind and not types[kind]:
        errors.append(f"{path}: expected {kind}")
        return
    if "enum" in rule and not any(type(value) is type(option) and value == option for option in rule["enum"]):
        errors.append(f"{path}: value is not in enum")
    if "const" in rule and (type(value) is not type(rule["const"]) or value != rule["const"]):
        errors.append(f"{path}: invalid constant")
    if isinstance(value, dict):
        for key in rule.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key}: missing required field")
        for key, child in rule.get("properties", {}).items():
            if key in value:
                _validate(value[key], child, f"{path}.{key}", errors)
    if isinstance(value, list) and "items" in rule:
        for index, item in enumerate(value):
            _validate(item, rule["items"], f"{path}[{index}]", errors)
    if isinstance(value, str) and len(value) < rule.get("minLength", 0):
        errors.append(f"{path}: string too short")
    if type(value) in (int, float):
        if "minimum" in rule and value < rule["minimum"]:
            errors.append(f"{path}: below minimum")
        if "maximum" in rule and value > rule["maximum"]:
            errors.append(f"{path}: above maximum")


def validate_record(record, schema=None):
    """Return field-level errors. Valid HTTP/transport failures are valid logs."""
    errors = []
    _validate(record, load_schema() if schema is None else schema, "$", errors)
    if errors:
        return errors
    for section in ("request", "response"):
        value = record.get(section)
        if not isinstance(value, dict):
            continue
        try:
            raw = base64.b64decode(value["body_base64"], validate=True)
        except (ValueError, binascii.Error):
            errors.append(f"$.{section}.body_base64: invalid Base64")
            continue
        if section == "request":
            try:
                decoded = json.loads(raw) if raw else None
            except (ValueError, UnicodeError):
                decoded = None
            # Match the recorder's best-effort JSON extraction semantics.
            if decoded != value["body"]:
                errors.append("$.request.body: inconsistent with original request bytes")
    if record["response"] is None and record["error"] is None:
        errors.append("$: absent response must have a transport error")
    return errors


def validate_file(path):
    """Validate lines and per-session positive unique contiguous request indices.

    Physical line order may differ under concurrency. Reports contain paths,
    never prompt text or tool outputs. No log is changed.
    """
    schema, errors, sessions, count = load_schema(), [], {}, 0
    with Path(path).open(encoding="utf-8-sig") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            count += 1
            try:
                record = json.loads(line)
            except ValueError:
                errors.append(f"line {number}: invalid/truncated JSON")
                continue
            issues = validate_record(record, schema)
            errors.extend(f"line {number}: {issue}" for issue in issues)
            if issues:
                continue
            session = sessions.setdefault(record["session_id"], set())
            if record["sequence"] in session:
                errors.append(f"line {number}: duplicate sequence in session")
            session.add(record["sequence"])
    if not count:
        errors.append("file: no records")
    for session, indices in sessions.items():
        if sorted(indices) != list(range(1, len(indices) + 1)):
            errors.append(f"session {session}: missing/noncontiguous sequences; check recording completion")
    return {"records": count, "sessions": len(sessions), "valid": not errors, "errors": errors}
