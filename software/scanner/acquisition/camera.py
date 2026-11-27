"""Kamera Camo przez OpenCV: podgląd aktywny również podczas obrotu."""
from __future__ import annotations
import time


class Camera:
    WINDOW = "Skaner3D v0.3 - kliknij okno, uzyj SPACJI/Z/K/O/ESC"

    def __init__(self, index: int, width: int, height: int):
        import cv2
        self.cv2 = cv2
        self.cap = None
        for backend in (cv2.CAP_DSHOW, cv2.CAP_MSMF):
            cap = cv2.VideoCapture(index, backend)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                ok, _ = cap.read()
                if ok:
                    self.cap = cap
                    break
            cap.release()
        if self.cap is None:
            raise RuntimeError("Brak obrazu Camo. Zamknij Aparat Windows, sprawdz numer kamery.")
        print(f"Camo: {int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x"
              f"{int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))}", flush=True)

    def frame(self, text: str = ""):
        ok, frame = self.cap.read()
        if not ok:
            raise RuntimeError("Utrata obrazu z Camo (USB/kamera).")
        preview = frame.copy()
        if text:
            cv = self.cv2
            # Dwa wiersze maksymalnie, rozdzielone '|'.
            for i, part in enumerate(text.split("|", 1)):
                cv.putText(preview, part[:85].strip(), (14, 35 + 31*i),
                           cv.FONT_HERSHEY_SIMPLEX, .64, (0, 230, 0), 2, cv.LINE_AA)
        self.cv2.imshow(self.WINDOW, preview)
        key = self.cv2.waitKey(1) & 0xFF
        return frame, key

    def wait_key(self, allowed: set[int], text: str) -> int:
        while True:
            _, key = self.frame(text)
            if key in allowed:
                return key

    def stabilized(self, seconds: float):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            _, key = self.frame("Stabilizacja przed zdjeciem | ESC=anuluj")
            if key == 27:
                from .esp32 import Cancelled
                raise Cancelled("Przerwano podczas stabilizacji")
        frame, key = self.frame("Zapisuje zdjecie...")
        if key == 27:
            from .esp32 import Cancelled
            raise Cancelled("Przerwano skan")
        return frame

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
        self.cv2.destroyAllWindows()
