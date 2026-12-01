"""Create explicitly redacted public copies; never alter private source logs."""

import base64
from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path
import re

from .log_validation import validate_file, validate_record


SECRET_PATTERNS = [
    r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}",
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})",
    r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    r"\bAIza[A-Za-z0-9_-]{30,}",
    r"\beyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}",
    r"(?i)Bearer\s+[A-Za-z0-9_.-]{24,}",
    r"https?://[^\s/@:]+:[^\s/@]+@[^\s/]+",
]
HOME_PATTERN = re.compile(r'(?i)[A-Z]:(?P<sep>\\+|/+)Users(?:\\+|/+)(?P<name>[^\\/\s"<>]+)')
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}")


def redact_text(text):
    def replace_home(match):
        # Preserve escape depth when paths occur inside serialized JSON strings.
        sep = match["sep"]
        return "C:" + sep + "Users" + sep + "REDACTED"
    text = HOME_PATTERN.sub(replace_home, text)
    text = EMAIL_PATTERN.sub("REDACTED_EMAIL", text)
    for pattern in SECRET_PATTERNS:
        text = re.sub(pattern, "REDACTED_SECRET", text)
    return text


def _walk(value):
    if isinstance(value, str):
        text = redact_text(value)
        try:
            nested = json.loads(text)
        except ValueError:
            return text
        if isinstance(nested, (dict, list)):
            cleaned = _walk(nested)
            if cleaned != nested:
                return json.dumps(cleaned, ensure_ascii=False)
        return text
    if isinstance(value, list):
        return [_walk(item) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "body_base64":
                # Decode and redact separately; text regexes on long Base64 are costly.
                result[key] = item
            elif key.lower() in {"authorization", "access_token", "refresh_token", "id_token",
                               "api_key", "chatgpt_account_id", "account_id", "user_id"}:
                result[key] = "REDACTED_IDENTIFIER"
            else:
                result[key] = _walk(item)
        return result
    return value


def redact_record(record):
    result = _walk(deepcopy(record))
    for section in ("request", "response"):
        source = record.get(section)
        if not isinstance(source, dict):
            continue
        raw = base64.b64decode(source["body_base64"], validate=True)
        encoding = (record.get("response_metadata") or {}).get("content_encoding") if section == "response" else None
        if encoding not in (None, "", "identity", "gzip"):
            raise ValueError("Unsupported encoding for public export; inspect privately")
        if encoding == "gzip":
            raw = gzip.decompress(raw)
        text = redact_text(raw.decode("utf-8"))
        # Structured JSON may contain token/account fields not caught by text patterns.
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = None
            def clean_sse(match):
                try:
                    data = json.loads(match[1])
                except ValueError:
                    return match[0]
                cleaned = _walk(data)
                return "data: " + json.dumps(cleaned, ensure_ascii=False) if cleaned != data else match[0]
            text = re.sub(r"(?m)^data: ?([^\r\n]*)", clean_sse, text)
        else:
            parsed = _walk(parsed)
            # Only reserialize if necessary; this export is redacted, not byte-faithful.
            if parsed != json.loads(text):
                text = json.dumps(parsed, ensure_ascii=False)
        exported = text.encode("utf-8")
        if encoding == "gzip":
            exported = gzip.compress(exported, mtime=0)
        result[section]["body_base64"] = base64.b64encode(exported).decode("ascii")
        if section == "request":
            result[section]["body"] = parsed
    result["publication"] = {
        "redacted": True,
        "note": "Public redacted copy. Base64 bodies may differ from the private original; not byte-fidelity evidence.",
    }
    issues = validate_record(result)
    if issues:
        raise ValueError("Redacted record validation failed: " + "; ".join(issues))
    return result


def audit_public_records(records):
    """Pattern-based check, not a guarantee that arbitrary personal context is absent."""
    issues = []
    for number, record in enumerate(records, 1):
        readable = deepcopy(record)
        for section in ("request", "response"):
            if isinstance(readable.get(section), dict):
                readable[section].pop("body_base64", None)
        strings = [json.dumps(readable, ensure_ascii=False)]
        for section in ("request", "response"):
            value = record.get(section)
            if isinstance(value, dict):
                raw = base64.b64decode(value["body_base64"])
                if section == "response" and (record.get("response_metadata") or {}).get("content_encoding") == "gzip":
                    raw = gzip.decompress(raw)
                strings.append(raw.decode("utf-8"))
        text = "\n".join(strings)
        if any(re.search(pattern, text) for pattern in SECRET_PATTERNS):
            issues.append(f"record {number}: possible credential")
        if any(match["name"] != "REDACTED" for match in HOME_PATTERN.finditer(text)):
            issues.append(f"record {number}: personal home path")
        if EMAIL_PATTERN.search(text):
            issues.append(f"record {number}: email address")
        if "-----BEGIN " in text and "PRIVATE KEY-----" in text:
            issues.append(f"record {number}: private key marker")
    return issues


def export_public_session(source, destination):
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("Public destination must differ from private source")
    if destination.exists():
        raise ValueError("Public destination exists; choose a new run directory")
    validation = validate_file(source)
    if not validation["valid"]:
        raise ValueError("Private session is incomplete/invalid; inspect before export")
    records = [redact_record(json.loads(line)) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
    issues = audit_public_records(records)
    if issues:
        raise ValueError("Public export blocked: " + "; ".join(issues))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n", encoding="utf-8")
    return {"records": len(records), "redacted": True,
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "public_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
            "automated_privacy_check": "passed; manual review still required"}
