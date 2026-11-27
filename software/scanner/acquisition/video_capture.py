"""Akwizycja ciagla: jeden TABLE 360 + wideo MJPG + ekstrakcja klatek.

ESP32 wykonuje dlugie, blokujace polecenie w osobnym watku.
OpenCV w glownym watku stale pobiera i zapisuje klatki z Camo.
Czasy monotoniczne sluza do wyboru klatek, nie nominalny FPS pliku.
"""
from __future__ import annotations

import csv
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .camera import Camera
from .esp32 import ESP32, Cancelled
from ..config import Config
from ..utils.common import write_json


@dataclass(frozen=True)
class FrameChoice:
    target_s: float
    frame_index: int
    actual_s: float
    error_s: float
    angle_deg: float


def select_timed_frames(
    frame_times: Sequence[float],
    move_start: float,
    move_duration_s: float,
    photos: int,
    max_gap_s: float | None = None,
) -> list[FrameChoice]:
    """Dobiera najblizsze rzeczywiste czasy klatek do srodkow N sektorow katowych.

    frame_times i move_start uzywaja tej samej osi czasu (time.monotonic).
    Pozycja katowa jest ESTYMACJA na podstawie czasu i zadanych krokow.
    """
    if move_duration_s <= 0 or photos <= 0:
        raise ValueError("Niepoprawny czas obrotu lub liczba zdjec")
    if not frame_times:
        raise RuntimeError("Nie zapisano zadnych klatek wideo")
    if max_gap_s is None:
        max_gap_s = min(0.5, max(0.25, 0.2 * move_duration_s / photos))
    choices: list[FrameChoice] = []
    last_index = -1
    for i in range(photos):
        target_s = (i + 0.5) * move_duration_s / photos
        absolute_target = move_start + target_s
        index = min(range(last_index + 1, len(frame_times)),
                    key=lambda n: abs(frame_times[n] - absolute_target), default=-1)
        if index == -1:
            raise RuntimeError("Za malo klatek: nie da sie wybrac unikalnych obrazow")
        err = frame_times[index] - absolute_target
        if abs(err) > max_gap_s:
            raise RuntimeError(
                f"Brak klatki przy kacie ok. {(i+0.5)*360/photos:.1f} stopni: "
                f"roznica czasowa {abs(err):.3f}s, limit {max_gap_s:.3f}s. "
                "Wideo zachowano; sprawdz blokowanie Camo / zajetosc dysku."
            )
        choices.append(FrameChoice(target_s, index, frame_times[index] - move_start,
                                   err, (i + 0.5) * 360.0 / photos))
        last_index = index
    return choices


def extract_frames_from_video(video_path: Path, choices: Sequence[FrameChoice],
                              image_dir: Path, seq: int, jpg_quality: int) -> list[str]:
    """Odczytuje wideo raz sekwencyjnie; wybiera niepowtarzalne indeksy."""
    import cv2
    reader = cv2.VideoCapture(str(video_path))
    if not reader.isOpened():
        raise RuntimeError(f"Nie mozna odczytac nagrania {video_path}")
    wanted = {c.frame_index: f"s{seq:02d}_img_{i+1:03d}.jpg"
              for i, c in enumerate(choices)}
    saved: list[str] = []
    try:
        for frame_idx in range(max(wanted) + 1):
            ok, frame = reader.read()
            if not ok:
                raise RuntimeError(f"Plik wideo urwal sie na klatce {frame_idx}: {video_path}")
            if frame_idx in wanted:
                name = wanted[frame_idx]
                output = image_dir / name
                if not cv2.imwrite(str(output), frame,
                                   [cv2.IMWRITE_JPEG_QUALITY, jpg_quality]):
                    raise OSError(f"Nie udalo sie zapisac klatki {output}")
                saved.append(name)
    finally:
        reader.release()
    if len(saved) != len(choices):
        raise RuntimeError("Niekompletna ekstrakcja klatek z wideo")
    return saved


def capture_video_series(camera: Camera, esp: ESP32, cfg: Config, image_dir: Path,
                         seq: int, change: str, *, video_fps: float = 30.0,
                         start_offset_s: float = 0.10,
                         pre_roll_s: float = 1.0,
                         post_roll_s: float = 0.5) -> dict:
    """Nagrywa jeden ciagly obrot i wycina N zdjec na potrzeby COLMAP.

    Wazne: firmware ESP32 ma blokujaca petle TABLE 360 i nie obsluguje STOP
    podczas obrotu. ESC anuluje zapisywanie wyniku, ale nie zatrzymuje silnika.
    """
    import cv2
    total = cfg.steps_per_turn
    motion_s = total * 2 * cfg.pulse_us / 1_000_000.0
    timeout_s = max(20.0, motion_s + cfg.firmware_hold_s + 18.0)
    print(f"\nVIDEO SERIA {seq:02d}: {change} | TABLE 360, {total} impulsow")
    print(f"Przewidywany ruch: {motion_s:.1f}s; wyjscie: {cfg.photos} zdjec.")
    print("Ustaw ostrosc/ekspozycje na stale. SPACJA=start, ESC=anuluj przed obrotem.")
    key = camera.wait_key({32, 27}, f"VIDEO S{seq:02d}: SPACJA start | ESC anuluj")
    if key == 27:
        raise Cancelled("Anulowano przed nagraniem")

    videos_dir = image_dir.parent / "videos"
    videos_dir.mkdir(parents=True, exist_ok=True)
    video_path = videos_dir / f"s{seq:02d}_360_mjpg.avi"

    # Pobranie pierwszej klatki ustala rzeczywisty rozmiar strumienia.
    first, _ = camera.frame("VIDEO: przygotowanie zapisu")
    height, width = first.shape[:2]
    if width % 2 or height % 2:
        raise RuntimeError("Nieparzysty wymiar obrazu z Camo; zmien rozdzielczosc")
    writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"MJPG"),
                             video_fps, (width, height))
    if not writer.isOpened():
        writer.release()
        raise RuntimeError(f"Brak mozliwosci zapisu MJPG do {video_path}")

    times: list[float] = []
    state: dict = {"sent": None, "ack": None, "error": None}
    done = threading.Event()
    cancel_requested = False
    camera_error: Exception | None = None

    def write_frame(frame, t: float):
        writer.write(frame)
        times.append(t)

    def drive():
        try:
            state["sent"] = time.monotonic()
            # ESP32 reaguje na TABLE 360 blokujaco, ale kamera pracuje w innym watku.
            esp.command("TABLE 360", timeout=timeout_s)
            state["ack"] = time.monotonic()
        except Exception as exc:
            state["error"] = exc
        finally:
            done.set()

    motor_thread = threading.Thread(target=drive, name=f"esp32-table-s{seq}", daemon=True)
    try:
        write_frame(first, time.monotonic())
        deadline = time.monotonic() + pre_roll_s
        while time.monotonic() < deadline:
            frame, pressed = camera.frame(f"S{seq:02d}: wideo rozbieg | ESC anuluj")
            write_frame(frame, time.monotonic())
            if pressed == 27:
                raise Cancelled("Anulowano przed startem silnika")

        print("VIDEO: nagrywanie aktywne. Wysylam TABLE 360 ...", flush=True)
        motor_thread.start()
        while not done.is_set():
            try:
                frame, pressed = camera.frame(
                    f"VIDEO S{seq:02d}: CIAGLY OBROT | ESC=anuluj PO obrocie")
                write_frame(frame, time.monotonic())
                if pressed == 27 and not cancel_requested:
                    cancel_requested = True
                    print("ESC: wynik zostanie anulowany po zakonczeniu ruchu. "
                          "Ten firmware NIE obsluguje STOP w trakcie TABLE 360. "
                          "Awaryjne zatrzymanie: odlacz zasilanie 12 V.", flush=True)
            except Exception as exc:
                camera_error = exc
                print(f"BLAD kamery podczas obrotu: {exc}. "
                      "Czekam na zakonczenie polecenia silnika; w awarii odlacz 12 V.",
                      flush=True)
                break

        # Nie zwalniamy portu, dopoki watek polecenia nie skonczy.
        if motor_thread.is_alive():
            motor_thread.join(timeout=timeout_s + 3)
        if motor_thread.is_alive():
            raise RuntimeError("Watek TABLE 360 nie zakonczyl sie. "
                               "Odlacz zasilanie 12 V i sprawdz ESP32.")

        if camera_error is None:
            tail_until = time.monotonic() + post_roll_s
            while time.monotonic() < tail_until:
                frame, pressed = camera.frame("VIDEO: zapis koncowy")
                write_frame(frame, time.monotonic())
                if pressed == 27:
                    cancel_requested = True
    finally:
        writer.release()

    if state["error"] is not None:
        raise RuntimeError(f"TABLE 360 zakonczone bledem: {state['error']}. "
                           f"Wideo (byc moze niepelne): {video_path}")
    if camera_error is not None:
        raise RuntimeError(f"Camo stracilo obraz podczas ruchu: {camera_error}. "
                           f"Zachowano wideo: {video_path}")
    if cancel_requested:
        raise Cancelled("Anulowano wynik po zakonczeniu obrotu; wideo zachowano")
    if state["sent"] is None or state["ack"] is None:
        raise RuntimeError("Brak potwierdzenia ruchu TABLE 360")

    move_start = state["sent"] + start_offset_s
    choices = select_timed_frames(times, move_start, motion_s, cfg.photos)
    names = extract_frames_from_video(video_path, choices, image_dir, seq, cfg.jpg_quality)

    csv_path = image_dir.parent / f"pozycje_s{seq:02d}.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as file:
        wr = csv.writer(file)
        wr.writerow(["plik", "seria", "kat_szacowany_stopnie", "czas_docelowy_od_startu_s",
                     "czas_rzeczywisty_od_startu_s", "blad_czasu_s", "indeks_klatki"])
        for name, ch in zip(names, choices):
            wr.writerow([name, seq, f"{ch.angle_deg:.4f}", f"{ch.target_s:.4f}",
                         f"{ch.actual_s:.4f}", f"{ch.error_s:.4f}", ch.frame_index])
    timing_path = videos_dir / f"s{seq:02d}_frame_times.csv"
    with timing_path.open("w", encoding="utf-8", newline="") as file:
        wr = csv.writer(file)
        wr.writerow(["klatka", "czas_od_pierwszej_klatki_s", "czas_od_startu_ruchu_s"])
        for i, t in enumerate(times):
            wr.writerow([i, f"{t - times[0]:.6f}", f"{t - move_start:.6f}"])

    measured_fps = (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 else 0.0
    print(f"VIDEO gotowe: {len(times)} klatek, srednio {measured_fps:.2f} kl/s, "
          f"wycieto {len(names)} zdjec. {video_path}", flush=True)
    if abs(measured_fps - video_fps) > video_fps * 0.15:
        print("UWAGA: rzeczywisty FPS rozni sie od nominalnego. "
              "Klatki wybrano po rzeczywistych timestampach, nie po numerze FPS.", flush=True)
    return {"number": seq, "change": change, "photos": len(names), "files": names,
            "completed_360": True, "encoder_verified": False,
            "mode": "video", "video": str(video_path.relative_to(image_dir.parent)),
            "positions_csv": csv_path.name,
            "video_frame_times_csv": str(timing_path.relative_to(image_dir.parent)),
            "video_frames": len(times), "video_fps_nominal": video_fps,
            "video_fps_measured": round(measured_fps, 3),
            "estimated_motion_s": round(motion_s, 3),
            "angles_are_estimated": True}


def capture_video_session(root: Path, cfg: Config, *, fps: float = 30.0,
                          start_offset_s: float = 0.10,
                          pre_roll_s: float = 1.0,
                          post_roll_s: float = 0.5) -> list[dict]:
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
            info = capture_video_series(camera, esp, cfg, folder, seq, change,
                                        video_fps=fps, start_offset_s=start_offset_s,
                                        pre_roll_s=pre_roll_s, post_roll_s=post_roll_s)
            series.append(info)
            write_json(root / "series.json", {"series": series, "status": "CAPTURING",
                                                "mode": "video"})
            if seq == cfg.max_series:
                print("Osiagnieto limit serii --max-series")
                break
            print("\nPELNY OBROT ZAKONCZONY. Z=zakoncz, K=zmien kamere, "
                  "O=obroc figurke. NIE przestawiaj podczas ruchu!")
            key = camera.wait_key({ord("z"), ord("Z"), ord("k"), ord("K"),
                                   ord("o"), ord("O"), 27},
                                  "Z=koniec | K=zmien kamere | O=obroc obiekt")
            if key in (ord("z"), ord("Z")):
                break
            if key == 27:
                raise Cancelled("Przerwano po serii; dane zachowano")
            change = "camera" if key in (ord("k"), ord("K")) else "object_flipped"
        write_json(root / "series.json", {"series": series, "status": "CAPTURED",
                                            "mode": "video"})
        return series
    finally:
        if esp is not None:
            esp.close()
        camera.close()
