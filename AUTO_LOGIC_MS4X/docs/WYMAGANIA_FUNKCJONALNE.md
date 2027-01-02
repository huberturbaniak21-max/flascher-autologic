# Wymagania funkcjonalne AUTO_LOGIC MS4X

## Zakres działania

AUTO_LOGIC samo identyfikuje MS42/MS43 i czyta BIN przez port COM FTDI/K+DCAN. Odczyt nie wymaga uruchamiania MS4X Flasher. Aplikacja nie wysyła komend zapisu, programowania, kasowania pamięci ECU ani seed/key.

## Odczyt ECU

- Auto wykrywanie portu COM i preferowanie interfejsu FTDI/K+DCAN.
- Identyfikacja DS2: IDENT `0x00`, hardware reference `0x0D`, odczyt wskazanego identyfikatora przez `0x06`.
- Walidacja echa kabla, adresu ECU, długości i XOR każdej ramki.
- Pełny obraz BIN 512 KiB z osobną, udokumentowaną mapą MS42 i MS43; luki obrazu są wypełniane `FF`.
- Automatyczny zapis BIN oraz raportu JSON z identyfikacją, liczbą bajtów i SHA-256.
- Wykrycie OSID MS43 z dokładnego pola wersji w obrazie. Wybór XDF dopiero po dopasowaniu do OSID.

## Logger

- Wczytanie ADX i wykonanie jego makr connect, monitor i disconnect przez port K-line.
- Dekodowanie wartości, jednostek, konwersji, lookup tables i bitmask z załadowanej definicji.
- Wybór kanałów, podgląd wartości bieżących/min/max, wykres i CSV.
- Wymagany patch w ECU jest wskazywany przez dokumentację wybranego ADX; aplikacja nie zakłada, że logger rozszerzony działa na fabrycznym software.

## Quick Mods i BIN

- Po pełnym odczycie MS43 aplikacja rozpoznaje wersję i ładuje dokładny, dołączony XDF.
- Dla MS42 XDF ładuje się ręcznie, jeśli użytkownik potwierdzi zgodność wersji.
- Aplikacja wyświetla `c_conf_*` i opcje wyłącznie wtedy, gdy definicja XDF je zawiera.
- Adres i typ pola pochodzą z XDF; zmiana jest odrzucana przy błędnym rozmiarze BIN albo nieobsługiwanym równaniu XDF.
- Eksport tworzy nowy plik BIN i raport JSON zmian. Plik źródłowy pozostaje nietknięty.
- Quick Mods nie wgrywa pliku do ECU.

## Diagnostyka i adaptacje

- Odczyt surowej odpowiedzi DTC działa przez DS2 `04 01` dla MS43; potwierdzono go na podłączonym sterowniku.
- Kasowanie DTC i reset adaptacji nie są aktywne, ponieważ dla MS42/MS43 nie ma w projekcie potwierdzonej, niezależnej sekwencji DS2.
- AUTO_LOGIC nie przypisuje kodów, opisów ani statusów do surowej odpowiedzi bez dekodera potwierdzonego dla konkretnego ECU.
- Kasowanie DTC i reset adaptacji zmieniają stan ECU i wymagają osobnej decyzji użytkownika.
- Statusy I/O nie są deklarowane bez mapowania dla konkretnego ECU i software.

## Rejestr weryfikacji

| Obszar | MS42 | MS43 | Stan tej wersji |
|---|---|---|---|
| DS2 IDENT / read | Mapa protokołu i pamięci z implementacji DS2 | Mapa protokołu i pamięci z implementacji DS2 | Offline mock dla obu; live odczyt MS43 potwierdzony |
| Pełny BIN | 512 KiB; live nie testowany | 512 KiB | Live MS43: 507 904 B z ECU, obraz 524 288 B |
| OSID/XDF | XDF MS42 0110C6 do ręcznego wyboru | XDF wybierany po sześciu bajtach pola `0x70042` | Live odczyt potwierdził MS43 430069 i dopasował oficjalny XDF |
| Logger ADX/DS2 | Wymaga pasującego ADX; extended ADX wymaga patcha | Wymaga pasującego ADX; extended ADX wymaga patcha | Testy offline; test live zależy od zgodnego ADX użytkownika |
| Surowy odczyt DTC | Niewłączony | DS2 04 01 | Live MS43 odpowiedziało A0; bajty są pokazane bez dekodowania |
| Kasowanie DTC | Niedostępne | Niedostępne | Brak potwierdzonej komendy kasowania |
| Adaptacje | MS4X Flasher | MS4X Flasher | Funkcja zewnętrzna; nie uruchamia się automatycznie |
| Zapis BIN do ECU | Nieobsługiwany | Nieobsługiwany | Brak komend zapisu |

## Zasady źródeł i testów

1. Nie wpisywać adresów, ramek ani opcji, których nie zawiera zweryfikowany plik źródłowy.
2. Testy parserów, XDF, BIN i protokołu prowadzić bez samochodu.
3. Testy odczytu ECU, DTC, adaptacji i zapisu ECU prowadzić oddzielnie.
4. Operacje zmieniające stan ECU wymagają wyraźnej zgody użytkownika.
5. Pliki użytkownika `.bin`, `.xdf` i `.adx` nie powinny trafiać do repozytorium projektu.
