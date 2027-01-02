# Źródła i ograniczenia obsługi MS42/MS43

## Definicje i wersje

- [Repozytorium XDF Siemens MS42](https://github.com/ms4x-net/ms42): bieżące definicje są przeznaczone dla software 0110C6. Repo publikuje osobne pliki dla obrazu 512 KB (`BASEOFFSET 0x48000`) i kalibracji 32 KB (`BASEOFFSET 0`). Definicje mają licencję GPL-3.0.
- [Repozytorium MS43](https://github.com/ms4x-net/ms43): zawiera definicje dla software 0037, 0055, 0056, 0064, 0066 i 0069 oraz rozróżnia pełny odczyt 512 KB i kalibrację 64 KB. Repo deklaruje licencję GPL-3.0 dla definicji.
- [MS42 Community Patchlist](https://www.ms4x.net/wiki/TunerPro_MS42_Community_Patchlist): oficjalna wiki wskazuje zgodność z MS42 0110C6/0110C7. AUTO_LOGIC udostępnia patch tylko przy potwierdzonym obrazie 0110C6.
- [MS43 Community Patchlist](https://www.ms4x.net/wiki/TunerPro_MS43_Community_Patchlist): oficjalna wiki wskazuje zgodność wyłącznie ze standardowym MS430069. Nie używamy jej z MS43 0037–0066.
- [Logger Definition Files](https://www.ms4x.net/wiki/Logger_Definition_Files): wybór ADX po rodzinie/wersji ECU i silniku; opisy plików wskazują wymagania patchy.
- [Siemens MS42](https://www.ms4x.net/wiki/Siemens_MS42) i [Siemens MS43](https://www.ms4x.net/wiki/Siemens_MS43): konfiguracja oraz przełączniki zależne od ECU.
- [How to connect](https://www.ms4x.net/wiki/How_to_connect): ścieżka komunikacji i ograniczenia odczytu/zapisu.

## Odczyt DS2 bezpośrednio w AUTO_LOGIC

- AUTO_LOGIC sam otwiera port COM FTDI/K+DCAN i komunikuje się z ECU przez DS2. Nie uruchamia MS4X Flasher do identyfikacji ani odczytu BIN.
- Transport używa 8E1, kontroli echa kabla, długości i XOR każdej ramki. Identyfikacja używa standardowego IDENT oraz odczytowego zapytania HW reference.
- Implementacja dopuszcza wyłącznie DS2 IDENT `0x00`, HW reference `0x0D`, odczyt pamięci `0x06` i przełączenie chwilowej prędkości transmisji `0x91`. Nie ma komend seed/key, kasowania, programowania ani zapisu.
- Pełny obraz ma 512 KiB. Mapa obszarów MS42/MS43 jest osobna; nieodczytywane luki są wypełniane `FF`. ECU zablokowane na odczyt zwróci błąd zamiast fikcyjnego obrazu.
- Odczyt zapisuje BIN oraz JSON z identyfikacją, liczbą bajtów, SHA-256 i informacją o mapie. Quick Mods pracuje tylko na tej lokalnej kopii.
- Firmware MS43 jest dopasowywany przez sześciobajtowe pole Softwareversion z oficjalnego XDF: `BASEOFFSET 0x70000` + `mmedaddress 0x42` = offset BIN `0x70042`. Dopiero zgodna wartość OSID wybiera odpowiedni XDF.

## Uzasadnienie działania

1. XDF definiuje adres, rozmiar, porządek bajtów, jednostki i opis wartości. AUTO_LOGIC używa tych danych do podglądu i lokalnej zmiany przełączników.
2. Quick Mods filtruje przełączniki `c_conf_*` i wartości z opisu załadowanej definicji. Nie ma globalnej tabeli adresów, która mieszałaby MS42 z MS43.
3. Rozszerzony ADX wymaga właściwego patcha ECU. Sam fakt, że plik ma rozszerzenie `.adx`, nie potwierdza zgodności.
4. Logger live korzysta wyłącznie z connect/monitor/disconnect zapisanych w aktywnym ADX; plik i wymagana łatka muszą pasować do ECU.
5. Odczyt DTC używa udokumentowanej ramki DS2 `04 01`; odpowiedź potwierdzono na podłączonym MS43 i aplikacja zapisuje ją jako surowe bajty bez zgadywania kodów lub statusów. Kasowanie DTC i reset adaptacji pozostają zablokowane, bo dostępne materiały opisują funkcje MS4X Flasher, ale nie podają komendy DS2 i odpowiedzi potwierdzonej dla MS42/MS43. Oficjalny [MS4X Flasher](https://www.ms4x.net/wiki/MS4X_Dev_Group_Flasher) dokumentuje ich istnienie, nie szczegóły niezależnej implementacji.

## Definicje XDF dołączone do aplikacji

Dołączone pełne definicje 512 KiB pochodzą z oficjalnych repozytoriów [MS43](https://github.com/ms4x-net/ms43/tree/main/definitions) i [MS42](https://github.com/ms4x-net/ms42/tree/main/definitions). Repozytoria publikują je na licencji GPL-3.0; kopia licencji jest w `src/autologic_ms4x/assets/definitions/LICENSE-GPL-3.0.txt`. MS43 OSID jest rozpoznawany z pola wersji w pełnym BIN. XDF MS42 jest wstępnie dobierany tylko wtedy, gdy identyfikacja DS2 zawiera dokładne oznaczenie 0110C6; inaczej automatyczne dopasowanie pozostaje niepotwierdzone.

Quick Mods dobiera dla MS43 tylko XDF o OSID zgodnym z pełnym obrazem BIN. Dla MS42 obecnie dołączony jest dokładny profil 0110C6. Nie używamy go do MS42 0110AD/0110CA. Patch EWS jest lokalnym wpisem z patchlisty i przed zmianą wymaga zgodności wszystkich bajtów bazowych; nie jest wysyłany do ECU.

## Źródła protokołu

- [MS4x Flasher — MS4X Wiki](https://www.ms4x.net/index.php?title=MS4x_Flasher)
- [How to connect — MS4X Wiki](https://www.ms4x.net/wiki/How_to_connect)
- [Raw DS2 protocol notes](https://github.com/emdzej/nfsx/blob/main/docs/raw-ds2-flashing.md) — framing, echo, IDENT i memory read.
- [DS2 protocol reference](https://github.com/kmalinich/node-bmw-ref/blob/master/ds2/protocol.txt) — opis ramki zapytania DME `04 01`; niezależnie potwierdzony odczyt na podłączonym MS43.
- [EdiabasX DS2 framing](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/ds2.ts) — UART 8E1, echo and XOR behavior.

## Przykład przełącznika `c_conf_cat`

Wiki MS4X opisuje `c_conf_cat` dla MS42 i MS43 z wartościami 0–4 odpowiadającymi konfiguracji sond/lambd. Po zmianie dokumentacja wymaga dopasowania czujników oraz ponownego uczenia wariantu. Dlatego aplikacja pokazuje opis z XDF i nie wykonuje resetu adaptacji.

## Wzorzec loggera

[ByteLogger od Renovelo](https://www.renovelo.com/bytelogger/) posłużył jako inspiracja układu: wartości bieżące, wykres przewijany, zapis sesji i szybki podgląd diagnostyczny. AUTO_LOGIC nie kopiuje jego kodu ani definicji.

## Dane, których nie dołączamy do repo

Repozytorium AUTO_LOGIC nie zawiera binariów firmware i plików użytkownika. Nie dołączamy również plików ADX bez jasnych warunków redystrybucji. W aplikacji są bezpośrednie odnośniki do źródłowych repozytoriów i wiki MS4X.
