"""Загрузка материалов задачи при развёртывании в MATERIALS_DIR.

MATERIALS_URL — одно из двух (ссылка только в окружении, в коде её нет):
- публичная ссылка Яндекс Диска на папку или файл: берутся архивы (zip, tar) и PDF, остальное пропускается;
- прямая ссылка на архив (zip, tar).

Архив — папка мока заказчика (mock_ml, mock_toir, data). PDF складываются в `руководства/`.
Повторный запуск ничего не качает, если материалы уже на месте.
"""

import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

MARKER = "mock_ml"
MANUALS_DIR = "руководства"
YANDEX_HOSTS = {"disk.yandex.ru", "disk.yandex.com", "yadi.sk"}
YANDEX_API = "https://cloud-api.yandex.net/v1/disk/public/resources"
TIMEOUT = 120


def get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=TIMEOUT) as response:
        return json.load(response)


def yandex_files(public_url: str) -> list[tuple[str, str]]:
    """Пары (имя, прямая ссылка) для нужных файлов публичной папки или файла."""
    key = urllib.parse.quote(public_url, safe="")
    meta = get_json(f"{YANDEX_API}?public_key={key}&limit=200")
    if meta["type"] == "file":
        items = [meta]
    else:
        items = [i for i in meta["_embedded"]["items"] if i["type"] == "file"]
    files = []
    for item in items:
        name = item["name"]
        if not name.lower().endswith((".zip", ".tar", ".tar.gz", ".tgz", ".pdf")):
            continue
        link = f"{YANDEX_API}/download?public_key={key}"
        if meta["type"] == "dir":
            link += "&path=" + urllib.parse.quote(item["path"], safe="")
        files.append((name, get_json(link)["href"]))
    return files


def download(url: str, dest: Path) -> None:
    with urllib.request.urlopen(url, timeout=TIMEOUT) as response, dest.open("wb") as out:
        shutil.copyfileobj(response, out)


def find_root(base: Path) -> Path | None:
    for candidate in [base, *base.rglob("*")]:
        if candidate.is_dir() and (candidate / MARKER).is_dir():
            return candidate
    return None


def unpack(archive: Path, unpacked: Path) -> bool:
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(unpacked)
    elif tarfile.is_tarfile(archive):
        with tarfile.open(archive) as tf:
            tf.extractall(unpacked, filter="data")
    else:
        return False
    return True


def merge(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        dest = target / item.name
        if dest.exists():
            shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
        shutil.move(item, dest)


def main() -> int:
    target = Path(os.environ.get("MATERIALS_DIR", "/materials"))
    if (target / MARKER).is_dir() and any((target / MANUALS_DIR).glob("*.pdf")):
        print(f"материалы уже на месте: {target}")
        return 0

    url = os.environ.get("MATERIALS_URL", "").strip()
    if not url:
        print("MATERIALS_URL не задан", file=sys.stderr)
        return 1

    # Ссылки в лог не пишем: они могут содержать токен
    if urllib.parse.urlparse(url).hostname in YANDEX_HOSTS:
        files = yandex_files(url)
    else:
        files = [("materials", url)]

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for index, (name, link) in enumerate(files):
            print(f"скачиваю {name if len(files) > 1 else 'материалы'}")
            path = tmp_dir / f"{index}-download"
            download(link, path)
            if name.lower().endswith(".pdf"):
                (target / MANUALS_DIR).mkdir(parents=True, exist_ok=True)
                shutil.move(path, target / MANUALS_DIR / name)
                continue
            unpacked = tmp_dir / f"{index}-unpacked"
            if not unpack(path, unpacked):
                print(f"{name}: не zip и не tar", file=sys.stderr)
                return 1
            root = find_root(unpacked)
            if root is None:
                print(f"{name}: нет папки {MARKER}", file=sys.stderr)
                return 1
            merge(root, target)

    if not (target / MARKER).is_dir():
        print(f"среди материалов нет архива с папкой {MARKER}", file=sys.stderr)
        return 1
    print(f"материалы распакованы: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
