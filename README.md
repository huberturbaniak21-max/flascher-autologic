# flascher-autologic

AUTO_LOGIC MS4X — osobny prototyp desktopowy do pracy offline nad loggerem i diagnostyką sterowników BMW MS42/MS43.

## Zakres bieżącej wersji

Projekt uruchamia się wyłącznie w trybie symulacji. Zawiera:

- syntetyczne kanały do podglądu, wykresów i eksportu CSV;
- wybór profilu symulacji MS42 albo MS43;
- syntetyczne wpisy SIM-DTC, historię odczytów i eksport raportu JSON;
- tabelę stanu weryfikacji funkcji osobno dla wybranego ECU;
- testy offline dla symulatora, loggera i raportu diagnostycznego.

Nie zawiera połączenia z pojazdem, protokołu DS2/K-line ani K+DCAN. Nie wysyła poleceń do ECU. Rzeczywiste parametry, kody DTC, identyfikacja i adaptacje nie są zgadywane.

Instrukcje uruchomienia i ograniczenia są w [`AUTO_LOGIC_MS4X/README.md`](AUTO_LOGIC_MS4X/README.md). Specyfikacja funkcjonalna jest w [`AUTO_LOGIC_MS4X/docs/WYMAGANIA_FUNKCJONALNE.md`](AUTO_LOGIC_MS4X/docs/WYMAGANIA_FUNKCJONALNE.md).
