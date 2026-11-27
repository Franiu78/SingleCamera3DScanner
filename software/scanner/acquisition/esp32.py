"""Stabilniejsza komunikacja RUN ALL v0.2 z ESP32.

Zmiana: podczas czekania na OK NIE pobieramy klatek Camo.
Nie ponawiamy automatycznie PULSE po timeout (ruch mogl sie wykonac).
"""
from __future__ import annotations
import time


class Cancelled(Exception):
    pass


class ESP32:
    def __init__(self, port: str, camera):
        import serial
        self.camera = camera
        self.port = port
        self.conn = serial.Serial(port, 115200, timeout=0.1, write_timeout=3)
        time.sleep(2.5)  # otwarcie portu zwykle resetuje ESP32
        self.conn.reset_input_buffer()

    def command(self, command: str, timeout: float = 10, expected: str = "OK") -> None:
        print(f"ESP32 <= {command} (timeout {timeout:.1f}s)", flush=True)
        try:
            self.conn.write((command + "\n").encode("ascii"))
            self.conn.flush()
        except Exception as exc:
            raise RuntimeError(f"Nie mozna wyslac {command} do {self.port}: {exc}") from exc

        started = time.monotonic()
        deadline = started + timeout
        buf = bytearray()
        received_lines: list[str] = []

        while time.monotonic() < deadline:
            # WAZNE: zadnego camera.frame() w tej petli. Camo moze blokowac odczyt
            # klatek, a wtedy program nie sprawdza odpowiedzi ze sterownika.
            try:
                chunk = self.conn.read(self.conn.in_waiting or 1)
            except Exception as exc:
                raise RuntimeError(
                    f"Blad portu {self.port} przy {command}: {exc}. "
                    "Sprawdz kabel USB i czy ESP32 sie nie resetuje."
                ) from exc
            if not chunk:
                continue

            buf.extend(chunk)
            while b"\n" in buf:
                raw, _, rest = buf.partition(b"\n")
                buf = bytearray(rest)
                response = raw.decode("utf-8", "replace").strip()
                if not response:
                    continue
                received_lines.append(response)
                print("ESP32 => " + response, flush=True)
                if response == expected:
                    return
                if response.startswith("ERR"):
                    raise RuntimeError(f"ESP32: {response}")

        elapsed = time.monotonic() - started
        previous = "; ".join(received_lines[-4:]) if received_lines else "brak pelnych linii"
        pending = bytes(buf[-120:]).decode("utf-8", "replace") if buf else "brak"
        raise TimeoutError(
            f"ESP32 nie odeslalo {expected} na {command} w {elapsed:.1f}s. "
            f"Odebrane: {previous}; niedokonczone: {pending}. "
            "NIE powtarzaj PULSE w ciemno: ruch mogl sie wykonac. "
            "Sprawdz aktualna pozycje platformy i USB/ESP32."
        )

    def initialize(self, direction: int):
        self.command("PING", 8, "PONG")
        self.command(f"DIR {direction}", 8)

    def pulse(self, steps: int, pulse_us: int, hold_s: float):
        if steps <= 0:
            return
        limit = max(10.0, steps * 2 * pulse_us / 1e6 + hold_s + 12)
        self.command(f"PULSE {steps}", limit)

    def off(self) -> None:
        if self.conn.is_open:
            try:
                self.conn.write(b"OFF\n")
                self.conn.flush()
                time.sleep(0.12)
                self.conn.reset_input_buffer()
            except Exception as exc:
                print(f"UWAGA: OFF nieudane: {exc}", flush=True)

    def close(self) -> None:
        self.off()
        self.conn.close()
