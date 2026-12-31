# Wymagania funkcjonalne AUTO_LOGIC MS4X

## Zakres

Program docelowo ma obsługiwać logger parametrów ECU, diagnostykę oraz adaptacje i funkcje serwisowe dla MS42 i MS43. Dostępność każdej funkcji musi zostać potwierdzona osobno dla obu rodzin.

## Logger

- Odczyt parametrów w czasie rzeczywistym, tabela, wykresy i eksport sesji CSV.
- Wybór kanałów oraz wartości bieżące, minimalne i maksymalne.
- Obsługa sesji pomiarowej podczas jazdy próbnej.
- Nazwy parametrów, jednostki, mapowanie do ECU i obsługiwane rodziny wymagają źródła potwierdzenia.

## Diagnostyka

- Odczyt i kasowanie DTC z opisem i statusem, w zakresie potwierdzonym dla danego ECU.
- Podgląd potwierdzonych parametrów bieżących, identyfikacji ECU, numerów HW/SW i wersji oprogramowania.
- Statusy wejść/wyjść tylko wtedy, gdy sterownik rzeczywiście udostępnia potwierdzone dane.
- DS2/K-line i K+DCAN muszą być przypisane do konkretnych możliwości ECU.
- Historia odczytów i eksport raportu diagnostycznego.

## Adaptacje i funkcje serwisowe

- Odczyt dostępnych adaptacji oraz reset i wykonanie tylko potwierdzonych procedur.
- Przepustnica, bieg jałowy, przepływomierz, sondy lambda i pozostałe funkcje wymagają osobnego potwierdzenia MS42/MS43.
- Przed działaniem pokazywane są potwierdzone warunki wstępne.

## Rejestr weryfikacji

| Obszar | MS42 | MS43 | Stan tej wersji |
|---|---|---|---|
| Logger parametrów | Brak potwierdzonego mapowania | Brak potwierdzonego mapowania | Wyłącznie syntetyczne kanały |
| Odczyt DTC | Niezweryfikowany | Niezweryfikowany | Wyłącznie wpisy `SIM-DTC-*` |
| Kasowanie DTC | Niezweryfikowane | Niezweryfikowane | Czyści dane symulatora, nie ECU |
| Identyfikacja HW/SW | Niezweryfikowana | Niezweryfikowana | Brak danych rzeczywistych |
| Statusy wejść/wyjść | Niezweryfikowane | Niezweryfikowane | Niedostępne |
| DS2/K-line | Niezaimplementowane | Niezaimplementowane | Brak transportu |
| K+DCAN | Niezaimplementowane | Niezaimplementowane | Brak transportu |
| Adaptacje | Brak potwierdzonych procedur | Brak potwierdzonych procedur | Zablokowane |

## Zasady bezpieczeństwa i testów

1. Nie dodawać zgadywanych parametrów, komend ani procedur.
2. Najpierw utrzymywać tryb symulacji i testy offline.
3. Testy diagnostyki, adaptacji i zapisu ECU prowadzić osobno.
4. Operacje zmieniające stan lub dane ECU wymagają wyraźnej zgody użytkownika.
5. Brak źródła potwierdzenia oznacza, że funkcja pozostaje niezweryfikowana i nie może wysłać komendy.

## Zakres bieżących testów offline

Testy sprawdzają rozdzielenie profili MS42/MS43 w symulatorze, oznaczenie danych syntetycznych, blokadę niezweryfikowanych adaptacji, wybór parametrów, statystyki, eksport CSV i zapis raportu diagnostycznego JSON. Nie testują i nie wykonują komunikacji z pojazdem.
