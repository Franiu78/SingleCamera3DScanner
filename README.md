# SingleCamera3DScanner

Projekt skanera 3D opartego na pojedynczej kamerze – prototyp wykonany w ramach pracy inżynierskiej. Obiekt obraca się na platformie napędzanej silnikiem krokowym, a nieruchoma kamera rejestruje obrazy. Program Python automatyzuje akwizycję, segmentację i rekonstrukcję w COLMAP (SfM, MVS, siatka Poissona).

![Prototyp stanowiska](docs/montaz_mechaniczny.jpg)

## Zawartość

- `software/` – RUN ALL v0.3 (oznaczenie w CLI), moduły Python i zależności.
- `firmware/` – oryginalny program ESP32 (`scanner_esp32/scanner_esp32.ino`).
- `hardware/electronics/` – schemat elektryczny wyeksportowany z KiCad (PNG).
- `hardware/mechanical/` – złożenie projektowe FreeCAD i modele STL.
- `docs/` – zdjęcie stanowiska oraz przykład rekonstrukcji.

## Wymagania

Windows, Python 3.11 (zalecany), COLMAP 4.2.1 w wersji obsługującej CUDA, zgodna karta NVIDIA i sterowniki, kamera dostępna przez OpenCV (w prototypie iPhone z Camo Studio) oraz ESP32 z właściwym firmware. Do przetwarzania istniejących zdjęć kamera i ESP32 nie są potrzebne.

## Instalacja (PowerShell)

Po pobraniu repozytorium przejdź do jego katalogu i wykonaj:

```powershell
cd software
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_all.py --help
```

Zainstaluj osobno COLMAP z obsługą CUDA. Ścieżkę do lokalnego `COLMAP.bat` lub pliku wykonywalnego przekazuj przez `--colmap`. Zależności Python nie są przypięte do wersji – brak eksportu oryginalnego środowiska. Pierwsze użycie modelu U²-Net może wymagać pobrania wag przez Internet.

## Uruchomienie stanowiska

1. Zmontuj mechanikę według dokumentacji i zweryfikuj połączenia elektryczne. Zasilanie sterownika 12 V, ESP32 przez USB, wspólna masa. Nie podłączaj ani nie odłączaj silnika przy włączonym zasilaniu.
2. Otwórz `firmware/scanner_esp32/scanner_esp32.ino` w Arduino IDE, zainstaluj obsługę płytek ESP32, wybierz właściwą płytkę (dla typowego DevKit: ESP32 Dev Module) i port COM, a następnie wgraj program. Sprawdź port COM w Menedżerze urządzeń; zamknij monitor portu szeregowego przed uruchomieniem programu.
3. Podłącz kamerę, uruchom Camo Studio, ustaw kadr i oświetlenie. Ustal indeks kamery.
4. Z katalogu `software/` uruchom jeden z poniższych trybów, podmieniając przykładowy port, indeks kamery i ścieżkę COLMAP.

### Sprawdzenie konfiguracji bez sprzętu

```powershell
.\.venv\Scripts\python.exe run_all.py --mode video --photos 36 --dry-run
```

### Akwizycja poklatkowa

```powershell
.\.venv\Scripts\python.exe run_all.py --name figurka --mode photos --port COM3 --camera 0 --photos 36 --colmap "C:\COLMAP\COLMAP.bat"
```

### Akwizycja przy ciągłym obrocie

```powershell
.\.venv\Scripts\python.exe run_all.py --name figurka --mode video --port COM3 --camera 0 --photos 36 --colmap "C:\COLMAP\COLMAP.bat"
```

Klawisze w aktywnym oknie podglądu: SPACJA – start serii, Z – zakończenie akwizycji, K – kolejna seria po zmianie kamery, O – kolejna seria po zmianie orientacji obiektu, ESC – anulowanie na obsługiwanym etapie. ESC/OFF nie są awaryjnym zatrzymaniem napędu: firmware nie interpretuje kolejnych poleceń w trakcie blokującego ruchu. Nie dotykaj obracających się elementów.

### Sama akwizycja

```powershell
.\.venv\Scripts\python.exe run_all.py --name figurka --mode video --port COM3 --camera 0 --capture-only
```

### Rekonstrukcja istniejących zdjęć

```powershell
.\.venv\Scripts\python.exe run_all.py --name figurka --process-only "C:\skany\sesja" --colmap "C:\COLMAP\COLMAP.bat"
```

Można podać katalog sesji z podkatalogiem `images/` lub katalog samych obrazów. Dla wielu serii zachowaj plik `series.json` w katalogu sesji. Rekonstrukcja wymaga co najmniej ośmiu zdjęć dla przetwarzanej grupy. `--reconstruction auto` (domyślnie) próbuje modelu wspólnego i w razie niepowodzenia może przetwarzać serie oddzielnie. Modele oddzielne nie są automatycznie scalane. `--sift-peak-threshold 0.002` pozwala powtórzyć rekonstrukcję przy innym progu detekcji.

## Wyniki

Domyślny katalog `software/skany_run_all/` zawiera sesje ze zdjęciami, maskami, logami i raportem `raport.json`. W udanej rekonstrukcji pliki `fused_masked.ply` i `mesh_poisson.ply` znajdują się w podkatalogu `dense/` odpowiedniej rekonstrukcji. Można je otworzyć w MeshLab lub Blenderze.

![Obiekt](docs/dino_video_objekt.jpg)

![Przykładowa siatka powierzchniowa](docs/dino_video_mesh.png)

## Ograniczenia

Prototyp wymaga okresowej regulacji mechaniki. Skuteczność rekonstrukcji zależy od tekstury, oświetlenia i pokrycia widoków. Nie określono dokładności wymiarowej modeli.

## Dokumentacja projektu

Repozytorium zawiera kod wykorzystany w pracy inżynierskiej, schemat elektryczny oraz modele konstrukcyjne. Złożenie FreeCAD przedstawia model projektowy, a nie powykonawczy.
