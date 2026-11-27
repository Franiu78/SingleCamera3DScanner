"""Interaktywny skan wieloseryjny: Z koniec, K kamera, O odwrocenie figurki."""
from __future__ import annotations
import csv
import shutil
from pathlib import Path

from .camera import Camera
from .esp32 import ESP32, Cancelled
from ..config import Config
from ..utils.common import write_json


def pulse_targets(total_steps: int, photos: int) -> list[int]:
    """Cele bez narastającego błędu zaokrąglenia; domykamy pełne 360 stopni."""
    return [round(i * total_steps / photos) for i in range(photos)] + [total_steps]


def capture_series(camera: Camera, esp: ESP32, cfg: Config,
                   image_dir: Path, seq: int, change: str) -> dict:
    import cv2
    total = cfg.steps_per_turn
    print(f"\nSERIA {seq:02d}: {change} | {cfg.photos} zdjęć, {total} impulsów/360°")
    print("Ustaw figurke, sprawdz podglad. SPACJA = start, ESC = anuluj.")
    key = camera.wait_key({32, 27}, f"Seria {seq:02d}: SPACJA = start | ESC = przerwij")
    if key == 27:
        raise Cancelled("Uzytkownik anulowal przed kolejna seria")
    positions = pulse_targets(total, cfg.photos)
    pos = 0
    names = []
    csv_path = image_dir.parent / f"pozycje_s{seq:02d}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as out:
        wr = csv.writer(out)
        wr.writerow(["plik", "seria", "kat_stopnie", "impulsy_lacznie", "impulsy_ruchu"])
        for idx, goal in enumerate(positions[:-1]):
            n = goal - pos
            if n:
                esp.pulse(n, cfg.pulse_us, cfg.firmware_hold_s)
                pos = goal
            frame = camera.stabilized(cfg.stabilization_s if idx else 0.5)
            name = f"s{seq:02d}_img_{idx+1:03d}.jpg"
            target = image_dir / name
            if not cv2.imwrite(str(target), frame, [cv2.IMWRITE_JPEG_QUALITY, cfg.jpg_quality]):
                raise OSError(f"Zapis nieudany: {target}")
            names.append(name)
            angle = 360.0 * goal / total
            wr.writerow([name, seq, f"{angle:.4f}", goal, n])
            out.flush()
            print(f"[S{seq:02d} {idx+1:02d}/{cfg.photos}] {name} {angle:.2f}°", flush=True)
        remaining = positions[-1] - pos
        if remaining:
            print(f"Domykam obrot 360°: jeszcze {remaining} impulsow")
            esp.pulse(remaining, cfg.pulse_us, cfg.firmware_hold_s)
        wr.writerow(["(powrot do 360)", seq, "360.0000", total, remaining])
        out.flush()
    # Po pelnym obrocie silnik jest zatrzymany; mozna bezpieczniej przestawiac figurke.
    esp.off()
    return {"number": seq, "change": change, "photos": len(names),
            "files": names, "completed_360": True,
            "positions_csv": csv_path.name}


def capture_session(root: Path, cfg: Config) -> list[dict]:
    folder = root / "images"
    folder.mkdir(parents=True, exist_ok=False)
    camera = Camera(cfg.camera, cfg.width, cfg.height)
    esp = None
    series = []
    try:
        esp = ESP32(cfg.port, camera)
        esp.initialize(cfg.direction)
        change = "initial"
        for seq in range(1, cfg.max_series + 1):
            info = capture_series(camera, esp, cfg, folder, seq, change)
            series.append(info)
            write_json(root / "series.json", {"series": series, "status": "CAPTURING"})
            if seq == cfg.max_series:
                print("Osiagnieto limit serii --max-series")
                break
            print("\nPELNY OBROT 360° ZAKONCZONY")
            print("Z = zakoncz skan, K = ustaw kamere inaczej, O = odwroc/przestaw figurke")
            key = camera.wait_key({ord("z"), ord("Z"), ord("k"), ord("K"),
                                   ord("o"), ord("O"), 27},
                                  "Z=zakoncz | K=zmien kamere  O=odwroc figurke")
            if key in (ord("z"), ord("Z")):
                break
            if key == 27:
                raise Cancelled("Przerwano po zakonczonej serii; obrazy zachowano")
            change = "camera" if key in (ord("k"), ord("K")) else "object_flipped"
            print("Teraz przestaw kamere lub figurke, NIE podczas ruchu silnika. ")
            print("Zachowaj zoom, ostrosc, oswietlenie i czesciowo wspolne widoki.")
        write_json(root / "series.json", {"series": series, "status": "CAPTURED"})
        return series
    finally:
        if esp is not None:
            esp.close()
        camera.close()
