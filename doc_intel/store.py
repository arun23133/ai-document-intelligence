import json
import os
import threading
from pathlib import Path


class JsonStore:
    """Thread-safe JSON persistence with atomic replace."""

    _SHAPE = {"documents": dict, "meta": dict}

    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.lock = threading.RLock()
        self.data = {"documents": {}, "meta": {"next_id": 1, "demo_seeded": False}}
        if self.path and self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(
                    f"cannot load document data from {self.path}: {exc}") from exc
            if not isinstance(loaded, dict):
                raise ValueError(f"document data in {self.path} must be a JSON object")
            for key, kind in self._SHAPE.items():
                value = loaded.get(key, self.data[key])
                if not isinstance(value, kind):
                    raise ValueError(
                        f"document data field {key!r} in {self.path} has the wrong type")
                self.data[key] = value
            self.data["meta"].setdefault("next_id", len(self.data["documents"]) + 1)
            self.data["meta"].setdefault("demo_seeded", False)

    def save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(
            f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(self.data, indent=2, sort_keys=True))
            fh.flush()
            os.fsync(fh.fileno())
        tmp.replace(self.path)
