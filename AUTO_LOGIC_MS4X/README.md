# AUTO_LOGIC MS4X

Samodzielna aplikacja Windows dla BMW MS42/MS43. Identyfikuje ECU i wykonuje pełny odczyt BIN bezpośrednio przez FTDI/K+DCAN i DS2; nie uruchamia zewnętrznego programu do odczytu.

## Funkcje

- Logger DS2/K-line korzysta z komend, kanałów, jednostek i skalowań z dopasowanego pliku ADX.
- Zakładka Logger pobiera wspierane ADX bezpośrednio z oficjalnej strony MS4X i zapisuje je w pamięci aplikacji; przy kolejnym uruchomieniu można użyć ich offline.
- Panel główny wykrywa port USB-Serial/FTDI. Osobny przycisk wysyła identyfikacyjne zapytanie DS2 (9600 8E1) i pokazuje oddzielnie stan kabla oraz odpowiedź ECU.
- Po rozpoznaniu rodziny ECU aplikacja automatycznie pobiera lub sprawdza w pamięci wszystkie oficjalne ADX tej rodziny; użytkownik potwierdza wariant silnika, którego OSID sam nie rozstrzyga.
- Pełny odczyt 512 KiB pozostaje osobną operacją. Po potwierdzonej odpowiedzi odczytuje HW/SW i zapisuje BIN oraz raport JSON.
- Odczyt weryfikuje echo kabla, długość i XOR ramek. Nie implementuje komend zapisu, kasowania pamięci ani programowania ECU.
- Logger wyświetla bieżące wartości, min/max, wykres kanałów oraz zapisuje wybrane kanały do CSV.
- Po pełnym odczycie MS43 aplikacja rozpoznaje OSID z pola Softwareversion i sama ładuje zgodny XDF do Quick Mods.
- Zakładka Quick Mods wykrywa przełączniki `c_conf_*` i ich dostępne wartości z dokładnie dopasowanego XDF.
- Zmiany Quick Mods trafiają do nowego lokalnego pliku BIN, nigdy bezpośrednio do ECU. Raport zmian zawiera adres, stare i nowe wartości oraz hash pliku źródłowego.
- Kontrola BIN pokazuje rozmiar, hash SHA-256 i zgodność rozmiaru z regionem z XDF.
- DTC i reset adaptacji pozostają poza wbudowaną ścieżką odczytu. Przycisk narzędzi serwisowych może otworzyć oficjalny MS4X Flasher; identyfikacja i BIN read działają bez niego.
- Osobny tryb testów offline używa jawnie oznaczonych danych syntetycznych.

## Definicje z MS4X

Pliki pobieraj z oficjalnych stron i wybieraj wersję zgodną z ECU:

- [MS42 XDF](https://github.com/ms4x-net/ms42/tree/main/definitions) — opublikowana definicja dotyczy software 0110C6; repo zawiera osobne XDF dla 512 KB i 32 KB.
- [MS43 XDF](https://github.com/ms4x-net/ms43/tree/main/definitions) — dobierz wersję OSID oraz definicję 512 KB albo 64 KB.
- [ADX loggerów MS4X](https://www.ms4x.net/index.php/Logger_Definition_Files) — aplikacja pobiera wybrane definicje MS42/MS43 bezpośrednio z wiki; część loggerów rozszerzonych wymaga odpowiadającego patcha w ECU.
- [Dokumentacja MS4X Flasher](https://www.ms4x.net/wiki/MS4X_Dev_Group_Flasher).

AUTO_LOGIC nie pakuje firmware BIN ani ADX. Wybrane definicje ADX pobiera z oficjalnego MS4X na żądanie i przechowuje lokalnie; źródło i hash pliku są widoczne w aplikacji. Oficjalne XDF-y wspieranych wersji MS42/MS43 są dołączone.

Szczegóły katalogu i walidacji opisuje [dokumentacja automatycznego ADX](docs/ADX_AUTO_DOWNLOAD.md).

## Uruchomienie źródeł w Windows

Wymagany jest Python 3.11 lub nowszy.

Po jednokrotnym przygotowaniu środowiska można później uruchamiać aplikację dwuklikiem w `RUN_AUTO_LOGIC_MS4X.bat`.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
auto-logic-ms4x
```

Tryby połączenia wymagają kabla widocznego jako port COM. Panel główny sam wybiera wykryty interfejs FTDI/K+DCAN. Najpierw kliknij „Identyfikuj ECU po kablu”; po potwierdzeniu odpowiedzi możesz uruchomić pełny odczyt w zakładce „Odczyt ECU”. W loggerze wybierz rodzinę silnika, a następnie kliknij „Pobierz i wczytaj”; aplikacja pobierze ADX z MS4X. Rozszerzony logger nadal wymaga odpowiedniego patcha ECU.

## Ważne ograniczenia

- Wersje oprogramowania MS42/MS43 i rozmiary obrazów nie są zamienne. Zgodność rozmiaru BIN z XDF nie potwierdza jeszcze OSID.
- Zakładka Quick Mods używa wyłącznie opisów i wartości z załadowanego XDF. Wymaga ręcznej kontroli konfiguracji samochodu.
- Po modyfikacji pliku użyj MS4X Flasher do weryfikacji checksum. AUTO_LOGIC nie programuje ECU.
- AUTO_LOGIC nie zapisuje danych do ECU. Kasowanie DTC i reset adaptacji nie są częścią wbudowanego trybu odczytu.
- OSID nie identyfikuje dokładnej rodziny silnika ani obecności patcha loggera. Wybierz właściwy profil silnika; kanały rozszerzone działają tylko wtedy, gdy dany ADX i patch pasują do ECU.

## Dane binarne XDF

Aplikacja zawiera oficjalne pełne XDF-y MS43 430037/430055/430056/430064/430066/430069 oraz MS42 0110C6 z repozytoriów MS4X. Dołączona licencja GPL-3.0 i źródła są opisane w [dokumentacji źródeł](docs/ZRODLA_MS4X.md).

## Instalator Windows

Po utworzeniu tagu wersji, na przykład `v0.5.0`, GitHub Actions automatycznie buduje samodzielny program, instalator Windows i sumy SHA-256, a następnie publikuje je w GitHub Releases. Szczegóły procesu opisuje [instrukcja wydań](docs/RELEASES.md).

## Testy offline

```powershell
pytest
```
