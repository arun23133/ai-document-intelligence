import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    host: str = "127.0.0.1"
    port: int = 8768
    data_path: str = "data/documents.json"
    max_body_bytes: int = 1048576

    def __post_init__(self):
        if not isinstance(self.host, str) or not self.host.strip():
            raise ValueError("host must be a non-empty string")
        if isinstance(self.port, bool) or not isinstance(self.port, int) \
                or not 0 <= self.port <= 65535:
            raise ValueError("port must be between 0 and 65535")
        if not isinstance(self.data_path, str) or not self.data_path.strip():
            raise ValueError("data_path must be a non-empty string")
        if isinstance(self.max_body_bytes, bool) \
                or not isinstance(self.max_body_bytes, int) \
                or self.max_body_bytes <= 0:
            raise ValueError("max_body_bytes must be a positive integer")

    @classmethod
    def from_env(cls):
        def env_int(name, default):
            raw = os.getenv(name)
            if raw is None:
                return default
            try:
                return int(raw)
            except ValueError as exc:
                raise ValueError(f"{name} must be an integer, got {raw!r}") from exc

        return cls(
            host=os.getenv("DOCINTEL_HOST", "127.0.0.1"),
            port=env_int("DOCINTEL_PORT", 8768),
            data_path=os.getenv("DOCINTEL_DATA", "data/documents.json"),
        )
