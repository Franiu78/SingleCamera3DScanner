"""CLI i orkiestracja: kamera -> kolejne obroty -> SfM/MVS/PLY."""
from __future__ import annotations
import argparse
import json
import shutil
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from .config import Config
from .utils.common import images_in, safe_name, write_json
from .utils.report import Report
from .pipeline import process_scan
from .acquisition.esp32 import Cancelled


def build_parser():
    p = argparse.ArgumentParser(description="Skaner 3D v0.3: PHOTO / VIDEO + COLMAP")
    p.add_argument("--name", default="dino", help="Nazwa obiektu / sesji")
    p.add_argument("--mode", choices=["photos", "video"], default="photos",
                   help="photos: stop-and-go (v0.2); video: jeden TABLE 360 i klatki z AVI")
    p.add_argument("--video-fps", type=float, default=30.0,
                   help="Nominalny FPS zapisywanego AVI (timestamps osobno)")
    p.add_argument("--video-start-offset", type=float, default=0.10,
                   help="Szacowany opoznienie startu krokow po TABLE 360 [s] (firmware: delay(100))")
    p.add_argument("--video-pre-roll", type=float, default=1.0,
                   help="Ile sekund wideo nagrac przed poleceniem obrotu")
    p.add_argument("--video-post-roll", type=float, default=0.5,
                   help="Ile sekund wideo nagrac po odpowiedzi ESP32")
    p.add_argument("--port", default="COM3", help="ESP32, np. COM3")
    p.add_argument("--camera", type=int, default=0, help="Numer wirtualnej kamery Camo")
    p.add_argument("--photos", type=int, default=36, help="Zdjęcia w jednej serii 360°")
    p.add_argument("--max-series", type=int, default=4, help="Maksymalna liczba obrotów")
    p.add_argument("--colmap", default=r"E:\colmap\colmap-x64-windows-cuda\COLMAP.bat")
    p.add_argument("--output", default=str(Path(__file__).resolve().parent.parent / "skany_run_all"))
    p.add_argument("--process-only", metavar="FOLDER", help="Przetwarzaj istniejące zdjęcia, bez kamery")
    p.add_argument("--capture-only", action="store_true", help="Tylko akwizycja; osobne przetwarzanie później")
    p.add_argument("--reconstruction", choices=["auto", "joint", "separate"], default="auto",
                   help="auto: wspolny model lub osobne po porazce; joint: tylko wspolny; separate: osobne")
    p.add_argument("--pulse-us", type=int, default=15000,
                   help="Identyczna wartosc PULSE_US w firmware (mikrosekundy)")
    p.add_argument("--firmware-hold", type=float, default=2.0,
                   help="2.0 jesli w firmware delay(2000) po ruchu; inaczej 0")
    p.add_argument("--sift-peak-threshold", type=float, default=0.00667,
                   help="0.00667 jak v0.1; dla Homera testowalismy 0.002")
    p.add_argument("--single-camera", choices=["1", "0"], default="1",
                   help="1 = te same ustawienia optyki dla wszystkich zdjęć")
    p.add_argument("--dry-run", action="store_true", help="Wypisz plan bez sprzętu i zapisu")
    return p


def collect_existing(source: Path, destination: Path) -> list[dict]:
    """Kopiuj istniejące zdjęcia i manifest wieloseryjny, jeśli jest dostępny."""
    originals = source / "images" if (source / "images").is_dir() else source
    files = images_in(originals)
    if not files:
        raise FileNotFoundError(f"Nie znaleziono obrazów w {originals}")
    dest = destination / "images"
    dest.mkdir(parents=True, exist_ok=False)
    for file in files:
        shutil.copy2(file, dest / file.name)
    source_manifest = originals.parent / "series.json"
    if source_manifest.is_file():
        series = json.loads(source_manifest.read_text(encoding="utf-8"))["series"]
        source_names = set(p.name for p in files)
        if any(set(x["files"]) - source_names for x in series):
            raise RuntimeError("series.json odwoluje sie do brakujacych obrazów")
    else:
        series = [{"number": 1, "change": "legacy", "photos": len(files),
                   "files": [p.name for p in files], "completed_360": "unknown"}]
    write_json(destination / "series.json", {"series": series, "status": "IMPORTED"})
    return series


def execute(args) -> Path | None:
    cfg = Config(colmap=Path(args.colmap).expanduser(),
                 port=args.port, camera=args.camera, photos=args.photos,
                 max_series=args.max_series, pulse_us=args.pulse_us,
                 firmware_hold_s=args.firmware_hold,
                 single_camera=args.single_camera == "1",
                 sift_peak_threshold=args.sift_peak_threshold)
    cfg.validate()
    if args.video_fps <= 0 or args.video_fps > 120:
        raise ValueError("--video-fps powinno nalezec do (0,120]")
    if args.video_pre_roll < 0 or args.video_post_roll < 0:
        raise ValueError("Pre-roll i post-roll nie moga byc ujemne")
    if args.video_start_offset < 0 or args.video_start_offset > 5:
        raise ValueError("--video-start-offset powinien byc w zakresie 0..5 sekund")
    root = Path(args.output).expanduser().resolve()
    folder = root / (datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + safe_name(args.name))
    if args.dry_run:
        print("RUN ALL v0.3 (dry run)")
        print("Folder:", folder)
        print("COLMAP:", cfg.colmap)
        print("Tryb:", "import istniejących zdjec" if args.process_only
              else f"Camo + ESP32 / {args.mode}")
        if args.mode == "video" and not args.process_only:
            print(f"WIDEO: TABLE 360, ~{cfg.steps_per_turn * 2 * cfg.pulse_us / 1e6:.1f}s ruchu "
                  f"/ obrot, AVI MJPG, {args.photos} klatek / seria")
        print("Po obrocie: Z=koniec, K=kamera, O=odwroc figurke")
        print("Rekonstrukcja:", args.reconstruction)
        print("Etapy: maski -> SfM -> MVS -> maski MVS -> masked fusion -> Poisson")
        return None
    if not args.capture_only and not cfg.colmap.is_file():
        raise FileNotFoundError(f"Brak COLMAP: {cfg.colmap}")
    if folder.exists():
        raise FileExistsError(f"Katalog wyniku już istnieje: {folder}")
    folder.mkdir(parents=True)
    report = Report(folder / "raport.json", {
        "name": args.name, "mode": args.mode,
        "photos_per_series": cfg.photos, "max_series": cfg.max_series,
        "video_fps_nominal": args.video_fps,
        "video_start_offset_s": args.video_start_offset,
        "video_pre_roll_s": args.video_pre_roll,
        "video_post_roll_s": args.video_post_roll,
        "port": cfg.port, "camera": cfg.camera, "pulse_us_firmware": cfg.pulse_us,
        "firmware_hold_s": cfg.firmware_hold_s,
        "full_steps": cfg.full_steps, "microsteps": cfg.microsteps,
        "gear_ratio": cfg.gear_ratio, "steps_per_turn": cfg.steps_per_turn,
        "colmap": str(cfg.colmap), "reconstruction": args.reconstruction,
        "poisson_depth": cfg.poisson_depth, "poisson_trim": cfg.poisson_trim,
        "single_camera": cfg.single_camera, "sift_peak_threshold": cfg.sift_peak_threshold,
        "source": args.process_only,
    })
    report.set(folder=str(folder))
    try:
        if args.process_only:
            with report.stage("import_images"):
                series = collect_existing(Path(args.process_only).expanduser().resolve(), folder)
        else:
            if args.mode == "video":
                from .acquisition.video_capture import capture_video_session
                with report.stage("capture"):
                    series = capture_video_session(
                        folder, cfg, fps=args.video_fps,
                        start_offset_s=args.video_start_offset,
                        pre_roll_s=args.video_pre_roll,
                        post_roll_s=args.video_post_roll)
            else:
                from .acquisition.capture import capture_session
                with report.stage("capture"):
                    series = capture_session(folder, cfg)
        report.set(series=series, images_actual=len(images_in(folder / "images")))
        if args.capture_only:
            report.finish("CAPTURED")
            print("\nZDJECIA ZAPISANE:", folder)
            print("Aby kontynuować: py run_all.py --process-only", str(folder))
            return folder
        results = process_scan(folder, cfg, report, args.reconstruction)
        status = "DONE_JOINT" if len(results) == 1 and results[0]["label"] == "joint" else "DONE_SEPARATE"
        report.finish(status, result_count=len(results))
        for r in results:
            print("\nGOTOWY MODEL:", r["mesh"])
            print(f"SfM: {r['registered_images']}/{r['input_images']}, "
                  f"MVS: {r['dense_points']} pkt, mesh: {r['mesh_faces']} ścian")
        if status == "DONE_SEPARATE" and len(results) > 1:
            print("UWAGA: Modele serii są w niezaleznych ukladach wspolrzednych. "
                  "Jeszcze NIE zostały połączone (potrzebne wyrównanie chmur / ICP).")
        print("RAPORT:", report.path)
        return folder
    except BaseException as exc:
        report.finish("FAILED", error=str(exc))
        print(f"\nZATRZYMANO: {exc}\nDane i logi zachowano w {folder}", flush=True)
        raise


def main():
    args = build_parser().parse_args()
    try:
        execute(args)
    except (Cancelled, KeyboardInterrupt) as exc:
        print("Anulowano:", exc)
        raise SystemExit(130)
    except Exception as exc:
        print("BLAD:", exc)
        raise SystemExit(1)
