"""Bezpieczne uruchamianie COLMAP CLI i zapisywanie logów."""
from __future__ import annotations
from pathlib import Path
import os
import re
import subprocess


def command(colmap: Path, arguments: list[str]) -> list[str]:
    if os.name == "nt" and colmap.suffix.lower() in (".bat", ".cmd"):
        return ["cmd.exe", "/d", "/c", str(colmap), *arguments]
    return [str(colmap), *arguments]


def run(colmap: Path, stage: str, args: list[str], logs: Path, echo: bool = True) -> str:
    logs.mkdir(parents=True, exist_ok=True)
    dest = logs / f"{stage}.log"
    command_line = command(colmap, args)
    print(f"\nCOLMAP {stage}: {subprocess.list2cmdline(command_line)}", flush=True)
    chunks: list[str] = []
    with dest.open("w", encoding="utf-8", errors="replace") as f:
        f.write(subprocess.list2cmdline(command_line) + "\n\n")
        f.flush()
        with subprocess.Popen(command_line, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", bufsize=1) as p:
            assert p.stdout is not None
            for line in p.stdout:
                f.write(line)
                chunks.append(line)
                if echo:
                    print(line.rstrip("\r\n"), flush=True)
            code = p.wait()
    if code:
        tail = "".join(chunks[-15:])
        raise RuntimeError(f"COLMAP {stage} zwrocil {code}; log: {dest}\n{tail}")
    return "".join(chunks)


def sparse_statistics(text: str) -> dict:
    def get(pattern: str):
        hit = re.search(pattern, text, re.I)
        return float(hit.group(1)) if hit else None
    registered = get(r"Registered images:\s*(\d+)")
    total = get(r"(?<!Registered )Images:\s*(\d+)")
    points = get(r"(?<!\w)Points:\s*(\d+)")
    error = get(r"Mean reprojection error:\s*([0-9.]+)")
    if registered is None:
        raise RuntimeError("model_analyzer nie zwrocil liczby zarejestrowanych zdjec")
    return {
        "registered_images": int(registered),
        "total_images_model": int(total) if total is not None else None,
        "sparse_points": int(points) if points is not None else None,
        "mean_reprojection_error_px": error,
    }
