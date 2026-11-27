from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
from time import monotonic
from .common import timestamp, write_json


class Report:
    def __init__(self, path: Path, settings: dict):
        self.path = path
        self.data = {
            "start": timestamp(), "status": "RUNNING", "settings": settings,
            "stages": {}, "reconstructions": [], "series": [],
        }
        self.save()

    def save(self) -> None:
        write_json(self.path, self.data)

    def set(self, **values) -> None:
        self.data.update(values)
        self.save()

    @contextmanager
    def stage(self, name: str):
        print(f"\n{'='*12} {name.upper()} {'='*12}", flush=True)
        start = monotonic()
        self.data["stages"][name] = {"status": "RUNNING", "start": timestamp()}
        self.save()
        try:
            yield
        except BaseException as exc:
            self.data["stages"][name].update({
                "status": "FAILED", "seconds": round(monotonic()-start, 2),
                "error": str(exc), "end": timestamp()})
            self.save()
            raise
        else:
            self.data["stages"][name].update({
                "status": "DONE", "seconds": round(monotonic()-start, 2), "end": timestamp()})
            self.save()

    def finish(self, status: str, **extra) -> None:
        self.set(status=status, end=timestamp(), **extra)
