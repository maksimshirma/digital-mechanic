from pathlib import Path

# backend/app/config/paths.py -> корень репозитория
PROJECT_ROOT = Path(__file__).resolve().parents[3]


def from_root(path: Path) -> Path:
    return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()
