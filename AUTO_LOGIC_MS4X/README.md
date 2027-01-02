# AUTO_LOGIC MS4X

Samodzielna aplikacja Windows dla BMW MS42/MS43. Identyfikuje ECU i wykonuje pełny odczyt BIN bezpośrednio przez FTDI/K+DCAN i DS2; nie uruchamia zewnętrznego programu do odczytu.

## Funkcje

- Logger DS2/K-line korzysta z komend, kanałów, jednostek i skalowań z dopasowanego pliku ADX.
- Zakładka Logger pobiera wspierane ADX bezpośrednio z oficjalnej strony MS4X i zapisuje je w pamięci aplikacji; przy kolejnym uruchomieniu można użyć ich offline.
- Panel główny automatycznie odświeża porty USB/COM co 2 sekundy, niezależnie od numeru COM. Przy identyfikacji i odczycie aplikacja sprawdza wykryte porty po kolei i wybiera ten, na którym ECU odpowie prawidłową ramką DS2.
- Główny przycisk „Identyfikuj i odczytaj ECU” wykonuje cały bezpieczny przepływ: wykrywa port, identyfikuje sterownik i rozpoczyna pełny odczyt. W Loggerze port i ADX są dobierane w tle, bez ręcznego wyboru.
- Po rozpoznaniu wersji BIN aplikacja sama dobiera wbudowany XDF i pobiera lub sprawdza w pamięci oficjalne ADX. Porównuje ich ramki, kanały oraz przeliczniki; logger uruchamia tylko po potwierdzeniu zgodności profilu i wymaganego patcha.
- Pełny odczyt 512 KiB jest osobną, wyłącznie odczytową operacją. Po identyfikacji zapisuje BIN oraz raport JSON.
- Odczyt weryfikuje echo kabla, długość i XOR ramek. Nie implementuje komend zapisu, kasowania pamięci ani programowania ECU.
- Logger wyświetla bieżące wartości, min/max, wykres kanałów oraz zapisuje wybrane kanały do CSV.
- Aplikacja zawiera pełne XDF dla MS42 0110C6 i dla wszystkich sześciu opublikowanych profili MS43: 430037, 430055, 430056, 430064, 430066 i 430069. Po odczycie BIN wybiera dokładny XDF na podstawie oznaczenia firmware.
- Quick Mods pokazuje polskie przełączniki i ustawienia wielowariantowe z dopasowanego XDF. Profile MS43 0037–0066 mają własne definicje; nie są edytowane przez XDF 430069.
- Patch EWS jest widoczny wyłącznie dla profili z potwierdzoną zgodną listą patchy: MS42 0110C6 i MS43 430069. Aplikacja sprawdza bajty bazowe, pyta przed włączeniem i zmienia wyłącznie lokalny obraz BIN. Lista patchy MS43 nie jest stosowana do starszych wersji.
- Zmiany Quick Mods trafiają do nowego lokalnego pliku BIN, nigdy bezpośrednio do ECU. Raport zmian zawiera adres, stare i nowe wartości oraz hash pliku źródłowego.
- Kontrola BIN pokazuje rozmiar, hash SHA-256 i zgodność rozmiaru z regionem z XDF.
- Diagnostyka odczytuje identyfikację HW/SW przez DS2. Surowa odpowiedź DTC DS2 04 01 została sprawdzona na podłączonym MS43 i może być wyświetlona oraz zapisana lokalnie; dekoder kodów/statusów nie jest potwierdzony. Kasowanie DTC, adaptacje i zapis ECU pozostają zablokowane. Aplikacja nie uruchamia zewnętrznego Flashera.
- Osobny tryb testów offline używa jawnie oznaczonych danych syntetycznych.

## Definicje z MS4X

XDF-y wspieranych wersji są już w instalatorze. Po identyfikacji i pełnym odczycie aplikacja sama dobiera XDF oraz pobiera zgodne definicje ADX:

- [MS42 XDF](https://github.com/ms4x-net/ms42/tree/main/definitions) — opublikowana definicja dotyczy software 0110C6; repo zawiera osobne XDF dla 512 KB i 32 KB.
- [MS43 XDF](https://github.com/ms4x-net/ms43/tree/main/definitions) — dobierz wersję OSID oraz definicję 512 KB albo 64 KB.
- [ADX loggerów MS4X](https://www.ms4x.net/index.php/Logger_Definition_Files) — aplikacja pobiera wybrane definicje MS42/MS43 bezpośrednio z wiki; część loggerów rozszerzonych wymaga odpowiadającego patcha w ECU.
- [Dokumentacja MS4X Flasher](https://www.ms4x.net/wiki/MS4X_Dev_Group_Flasher).

AUTO_LOGIC nie pakuje firmware BIN ani ADX. Po rozpoznaniu zgodnej wersji ECU pobiera dostępne ADX z oficjalnego MS4X do pamięci lokalnej. Jeśli definicje wariantów silnika mają identyczne ramki, kanały i przeliczniki, aplikacja sama wybiera wspólną definicję. Jeśli ich zawartość się różni, nie zgaduje wariantu. Rozszerzony ADX wymaga właściwego patcha już aktywnego w ECU; aplikacja sprawdza pełny BIN i blokuje logger, kiedy patch jest wyłączony, niepełny albo nieznany. Nie wysyła patcha do ECU.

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

Tryby połączenia wymagają kabla widocznego przez Windows jako port COM, zapłonu i zasilania ECU. Aplikacja wykrywa podłączany i odłączany kabel bez względu na przypisany numer COM. W przypadku kilku portów sprawdza je po kolei, a do identyfikacji wybiera port, który odpowiedział ECU. Po dłuższej przerwie identyfikację można wykonać ponownie; aplikacja otwiera świeżą sesję DS2. XDF do Quick Mods jest wbudowany dla sześciu wersji MS43 oraz MS42 0110C6. Logger pobiera ADX automatycznie dla potwierdzonych profili i sprawdza wymagany patch w pełnym odczycie BIN.

## Ważne ograniczenia

- Wersje oprogramowania MS42/MS43 i rozmiary obrazów nie są zamienne. W aplikacji jest pełny XDF MS42 0110C6 oraz pełne XDF-y MS43 430037/430055/430056/430064/430066/430069. Dla MS42 0110AD/0110C7/0110CA nie ma tu potwierdzonego pełnego XDF; aplikacja nie podstawia definicji 0110C6.
- Zakładka Quick Mods używa wyłącznie opisów i wartości z załadowanego XDF. Wymaga ręcznej kontroli konfiguracji samochodu.
- AUTO_LOGIC nie programuje ECU. Korekta checksum działa offline tylko dla potwierdzonych profili MS42 0110C6 i MS43 430069; nie obejmuje sumy bootloadera. Pozostałe firmware nie są automatycznie korygowane.
- Kasowanie DTC i reset adaptacji nie są dostępne w AUTO_LOGIC; odczyt DTC dla MS43 pokazuje wyłącznie surową odpowiedź DS2.
- OSID nie zawsze rozstrzyga wariant silnika ani obecność patcha loggera. ADX jest dobierany tylko dla potwierdzonych kombinacji firmware; kanały rozszerzone wymagają zgodnego ADX i aktywnego patcha potwierdzonego pełnym odczytem BIN.

## Dane binarne XDF i patchlisty

Aplikacja zawiera oficjalne pełne XDF-y MS43 430037/430055/430056/430064/430066/430069 i MS42 0110C6 z repozytoriów MS4X. Dołączone patchlisty mają osobne, dokładne ograniczenia wersji. Źródła i przypisania opisuje [dokumentacja definicji](docs/DEFINITIONS_LICENSES.md).

## Instalator Windows

Po utworzeniu tagu wersji, na przykład `v0.5.0`, GitHub Actions automatycznie buduje samodzielny program, instalator Windows i sumy SHA-256, a następnie publikuje je w GitHub Releases. Szczegóły procesu opisuje [instrukcja wydań](docs/RELEASES.md).

## Testy offline

```powershell
pytest
```
