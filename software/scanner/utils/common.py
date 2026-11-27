"""Pomocnicze operacje na plikach i znaczniki czasu."""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import json
import re

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def timestamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def images_in(path: Path) -> list[Path]:
    if not path.is_dir():
        return []
    return sorted(p for p in path.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)


def safe_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_") or "obiekt"


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def ply_counts(path: Path) -> tuple[int, int]:
    """Odczytaj nagłówek ASCII lub binarnego PLY bez wczytywania całej geometrii."""
    if not path.is_file():
        raise FileNotFoundError(f"Brak pliku PLY: {path}")
    vertices = faces = 0
    with path.open("rb") as f:
        if f.readline().strip() != b"ply":
            raise ValueError(f"Niepoprawny naglowek PLY: {path}")
        for _ in range(250):
            line = f.readline()
            if not line:
                raise ValueError("Ucięty naglowek PLY")
            if line.strip() == b"end_header":
                return vertices, faces
            parts = line.split()
            if len(parts) == 3 and parts[:2] == [b"element", b"vertex"]:
                vertices = int(parts[2])
            if len(parts) == 3 and parts[:2] == [b"element", b"face"]:
                faces = int(parts[2])
    raise ValueError("Brak end_header w PLY")
