# Firmware ESP32

`scanner\_esp32.ino` to oryginalny program mikrokontrolera.

## Wgranie programu

1. Zainstaluj Arduino IDE i pakiet obsługi płytek ESP32.
2. Otwórz `scanner\_esp32.ino`, wybierz właściwy model płytki i port COM.
3. Wgraj program. W monitorze portu szeregowego ustaw 115200 bit/s oraz zakończenie linii LF i wyślij `PING`. Oczekiwana odpowiedź: `PONG`.
4. Zamknij monitor portu przed uruchomieniem programu Python.

## Konfiguracja

* GPIO25 → STEP/CLK, GPIO26 → DIR/CW-CCW, GPIO27 → ENABLE.
* 200 pełnych kroków na obrót silnika; przełożenie 13:1 (2600 impulsów na obrót platformy).
* Czas stanu wysokiego i niskiego STEP: po 15000 µs; podtrzymanie po ruchu: 2 s.
* Polecenia: `PING`, `STATUS`, `DIR 0`, `DIR 1`, `PULSE n`, `MOTOR kąt`, `TABLE kąt`, `HOLD`, `OFF`.

Sterowanie ruchem jest blokujące. Polecenie `OFF` nie stanowi awaryjnego zatrzymania w trakcie ruchu. Przed testami sprawdź połączenia i konfigurację sterownika zgodnie ze schematem.

