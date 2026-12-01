"""Proxy configuration validation."""

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Config:
    backend_url: str
    backend_name: str = "mock"
    listen_host: str = "127.0.0.1"
    listen_port: int = 8135
    log_dir: Path = Path("locallogs")
    api_key_env: str | None = None
    read_timeout_s: float = 30.0
    trust_env: bool = False
    wire_api: str | None = None
    seed: int | None = None

    @classmethod
    def parse(cls, value: dict) -> "Config":
        allowed = set(cls.__dataclass_fields__)
        unknown = set(value) - allowed
        if unknown:
            raise ValueError(f"Unknown config keys: {sorted(unknown)}")
        if "backend_url" not in value:
            raise ValueError("backend_url is required")
        data = dict(value)
        data["backend_url"] = data["backend_url"].rstrip("/")
        url = urlsplit(data["backend_url"])
        if url.scheme not in {"http", "https"} or not url.hostname:
            raise ValueError("backend_url must be an absolute HTTP(S) URL")
        if url.query or url.fragment or url.username or url.password:
            raise ValueError("backend_url cannot contain query, fragment or credentials")
        if data.get("listen_host", "127.0.0.1") != "127.0.0.1":
            raise ValueError("For step 1, listen_host must be 127.0.0.1")
        port = data.get("listen_port", 8135)
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("listen_port must be an integer between 1 and 65535")
        timeout = data.get("read_timeout_s", 30.0)
        if not isinstance(timeout, (int, float)) or not 0 < timeout < float("inf"):
            raise ValueError("read_timeout_s must be positive and finite")
        data["log_dir"] = Path(data.get("log_dir", "locallogs"))
        if type(data.get("trust_env", False)) is not bool:
            raise ValueError("trust_env must be a boolean")
        wire_api = data.get("wire_api")
        aliases = {"responses": "responses", "chat": "chat", "chat_completions": "chat"}
        if wire_api is not None:
            if not isinstance(wire_api, str) or wire_api not in aliases:
                raise ValueError("wire_api must be responses, chat, chat_completions, or null")
            data["wire_api"] = aliases[wire_api]
        seed = data.get("seed")
        if seed is not None and type(seed) is not int:
            raise ValueError("seed must be an integer or null (not a boolean)")
        return cls(**data)
