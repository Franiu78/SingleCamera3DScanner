"""Konfiguracja stanowiska. Wartości z działającego RUN ALL v0.1."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    colmap: Path = Path(r"E:\colmap\colmap-x64-windows-cuda\COLMAP.bat")
    port: str = "COM3"
    camera: int = 0
    photos: int = 36
    max_series: int = 4
    full_steps: int = 200
    microsteps: int = 1
    gear_ratio: int = 13
    pulse_us: int = 15000       # musi odpowiadać firmware ESP32
    firmware_hold_s: float = 2.0 # ustaw 0.0, gdy w firmware brak delay(2000)
    stabilization_s: float = 1.5
    direction: int = 0
    width: int = 1280
    height: int = 720
    jpg_quality: int = 95
    mask_model: str = "u2net"
    mask_threshold: int = 127
    mask_dilation: int = 7
    camera_model: str = "SIMPLE_RADIAL"
    single_camera: bool = True
    sift_peak_threshold: float = 0.00667  # default w v0.1; nie zaostrzamy bez powodu
    poisson_depth: int = 11
    poisson_trim: float = 5
    min_registration_ratio: float = 0.75
    min_fused_points: int = 1000
    min_mesh_faces: int = 500

    @property
    def steps_per_turn(self) -> int:
        return self.full_steps * self.microsteps * self.gear_ratio

    def validate(self) -> None:
        if not (3 <= self.photos <= 360):
            raise ValueError("--photos powinno byc w zakresie 3..360")
        if not (1 <= self.max_series <= 12):
            raise ValueError("--max-series powinno byc w zakresie 1..12")
        if self.steps_per_turn < self.photos:
            raise ValueError("Za malo impulsow/obrot w stosunku do zdjec")
        if self.pulse_us <= 0:
            raise ValueError("pulse_us musi byc dodatnie")
        if not (0 <= self.firmware_hold_s < 30):
            raise ValueError("Niepoprawny czas firmware_hold_s")
        if self.mask_dilation < 1 or self.mask_dilation % 2 != 1:
            raise ValueError("mask_dilation musi byc nieparzyste")
        if not (0 < self.min_registration_ratio <= 1):
            raise ValueError("min_registration_ratio musi nalezec do (0,1]")
