# AUTO_LOGIC MS4X

Samodzielna aplikacja Windows dla BMW MS42/MS43. Identyfikuje ECU i wykonuje pełny odczyt BIN bezpośrednio przez FTDI/K+DCAN i DS2; nie uruchamia zewnętrznego programu do odczytu.

## Funkcje

- Logger DS2/K-line korzysta z komend, kanałów, jednostek i skalowań z dopasowanego pliku ADX.
- Zakładka Logger pobiera wspierane ADX bezpośrednio z oficjalnej strony MS4X i zapisuje je w pamięci aplikacji; przy kolejnym uruchomieniu można użyć ich offline.
- Panel główny automatycznie odświeża porty USB/COM co 2 sekundy, niezależnie od numeru COM. Przy identyfikacji i odczycie aplikacja sprawdza wykryte porty po kolei i wybiera ten, na którym ECU odpowie prawidłową ramką DS2.
- Po rozpoznaniu rodziny ECU aplikacja automatycznie pobiera lub sprawdza w pamięci wszystkie oficjalne ADX tej rodziny; użytkownik potwierdza wariant silnika, którego OSID sam nie rozstrzyga.
- Pełny odczyt 512 KiB jest osobną, wyłącznie odczytową operacją. Po identyfikacji zapisuje BIN oraz raport JSON.
- Odczyt weryfikuje echo kabla, długość i XOR ramek. Nie implementuje komend zapisu, kasowania pamięci ani programowania ECU.
- Logger wyświetla bieżące wartości, min/max, wykres kanałów oraz zapisuje wybrane kanały do CSV.
- Aplikacja zawiera pełne XDF dla MS42 0110C6 oraz MS43 430037/430055/430056/430064/430066/430069. Dopasowany XDF ładuje się automatycznie po odczycie ECU; dla MS42 wymagana jest zgodność z SW z identyfikacji DS2.
- Zakładka Quick Mods wykrywa przełączniki `c_conf_*` i ich dostępne wartości z dokładnie dopasowanego XDF.
- Zmiany Quick Mods trafiają do nowego lokalnego pliku BIN, nigdy bezpośrednio do ECU. Raport zmian zawiera adres, stare i nowe wartości oraz hash pliku źródłowego.
- Kontrola BIN pokazuje rozmiar, hash SHA-256 i zgodność rozmiaru z regionem z XDF.
- Diagnostyka odczytuje identyfikację HW/SW przez DS2. Odczyt/kasowanie DTC i adaptacje nie są zaimplementowane, bo projekt nie ma potwierdzonych komend i formatów odpowiedzi dla MS42/MS43. Aplikacja nie uruchamia zewnętrznego Flashera.
- Osobny tryb testów offline używa jawnie oznaczonych danych syntetycznych.

## Definicje z MS4X

XDF-y wspieranych wersji są już w instalatorze. Rozszerzone definicje ADX pobiera aplikacja automatycznie po wyborze wariantu silnika:

- [MS42 XDF](https://github.com/ms4x-net/ms42/tree/main/definitions) — opublikowana definicja dotyczy software 0110C6; repo zawiera osobne XDF dla 512 KB i 32 KB.
- [MS43 XDF](https://github.com/ms4x-net/ms43/tree/main/definitions) — dobierz wersję OSID oraz definicję 512 KB albo 64 KB.
- [ADX loggerów MS4X](https://www.ms4x.net/index.php/Logger_Definition_Files) — aplikacja pobiera wybrane definicje MS42/MS43 bezpośrednio z wiki; część loggerów rozszerzonych wymaga odpowiadającego patcha w ECU.
- [Dokumentacja MS4X Flasher](https://www.ms4x.net/wiki/MS4X_Dev_Group_Flasher).

AUTO_LOGIC nie pakuje firmware BIN ani ADX. Po rozpoznaniu rodziny ECU pobiera dostępne ADX z oficjalnego MS4X do pamięci lokalnej. Użytkownik wybiera wariant silnika raz w aplikacji, a właściwy ADX jest pobierany i wczytywany bez szukania plików. Pliki ADX wymagają zgodnego patcha ECU.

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

Tryby połączenia wymagają kabla widocznego przez Windows jako port COM, zapłonu i zasilania ECU. Aplikacja wykrywa podłączany i odłączany kabel bez względu na przypisany numer COM. W przypadku kilku portów sprawdza je po kolei, a do identyfikacji wybiera port, który odpowiedział ECU. Po dłuższej przerwie identyfikację można wykonać ponownie; aplikacja otwiera świeżą sesję DS2. XDF do Quick Mods jest wbudowany. Dla loggera wybierz wariant silnika raz; aplikacja pobierze i wczyta ADX. Rozszerzony logger wymaga odpowiadającego patcha ECU.

## Ważne ograniczenia

- Wersje oprogramowania MS42/MS43 i rozmiary obrazów nie są zamienne. Zgodność rozmiaru BIN z XDF nie potwierdza jeszcze OSID.
- Zakładka Quick Mods używa wyłącznie opisów i wartości z załadowanego XDF. Wymaga ręcznej kontroli konfiguracji samochodu.
- AUTO_LOGIC nie programuje ECU i nie koryguje checksum BIN. Nie używaj zmodyfikowanego BIN do zapisu, dopóki checksum i zgodność nie zostaną potwierdzone odpowiednim narzędziem.
- Kasowanie DTC i reset adaptacji nie są dostępne w AUTO_LOGIC.
- OSID nie identyfikuje dokładnej rodziny silnika ani obecności patcha loggera. Wybierz właściwy profil silnika; kanały rozszerzone działają tylko wtedy, gdy dany ADX i patch pasują do ECU.

## Dane binarne XDF

Aplikacja zawiera oficjalne pełne XDF-y MS43 430037/430055/430056/430064/430066/430069 oraz MS42 0110C6 z repozytoriów MS4X. Dołączona licencja GPL-3.0 i źródła są opisane w [dokumentacji źródeł](docs/ZRODLA_MS4X.md).

## Instalator Windows

Po utworzeniu tagu wersji, na przykład `v0.5.0`, GitHub Actions automatycznie buduje samodzielny program, instalator Windows i sumy SHA-256, a następnie publikuje je w GitHub Releases. Szczegóły procesu opisuje [instrukcja wydań](docs/RELEASES.md).

## Testy offline

```powershell
pytest
```
