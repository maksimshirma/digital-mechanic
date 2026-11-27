import hashlib
import json
from pathlib import Path


class DiskCache:
    """Кэш на диске: ответы агента и вердикты судьи, чтобы подбор не гонял LLM заново.

    Ключ — хеш от частей, из которых зависит результат. При `read=False` (`--no-cache`) значения
    не читаются, но новые записываются и заменяют старые.
    """

    def __init__(self, directory: Path, *, read: bool = True) -> None:
        self._directory = directory
        self._read = read

    @staticmethod
    def key(**parts: object) -> str:
        raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def _path(self, kind: str, key: str) -> Path:
        return self._directory / f"{kind}-{key}.json"

    def get(self, kind: str, key: str) -> dict | None:
        path = self._path(kind, key)
        if not self._read or not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def put(self, kind: str, key: str, value: dict) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        self._path(kind, key).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
