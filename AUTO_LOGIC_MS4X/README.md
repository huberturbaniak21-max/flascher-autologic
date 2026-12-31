# AUTO_LOGIC MS4X

Desktopowy prototyp loggera i diagnostyki dla BMW MS42/MS43. Bieżące wydanie działa tylko offline w trybie symulacji.

## Co działa w symulatorze

- przełączanie profilu symulacji MS42/MS43;
- wybór syntetycznych kanałów i podgląd wartości bieżących, minimalnych i maksymalnych;
- wykres wybranych kanałów oraz zapis sesji do CSV;
- odczyt demonstracyjnych wpisów `SIM-DTC-*`, ich czyszczenie w pamięci symulatora oraz historia odczytów;
- zapis raportu historii diagnostycznej do JSON;
- jawna tabela statusu obsługi każdej funkcji dla wybranego profilu ECU;
- testy jednostkowe bez połączenia z samochodem.

Wartości kanałów są danymi syntetycznymi. Nie odpowiadają parametrom BMW, nie są opisane jednostkami rzeczywistymi i nie stanowią mapowania MS42/MS43. Wpisy `SIM-DTC-*` nie są kodami błędów ECU.

## Uruchomienie w Windows

Wymagany jest Python 3.11 lub nowszy.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
auto-logic-ms4x
```

Uruchom testy offline:

```powershell
pytest
```

## Granice obecnej wersji

- Brak komunikacji z pojazdem i interfejsami DS2/K-line oraz K+DCAN.
- Brak rzeczywistego odczytu parametrów, DTC, identyfikacji HW/SW i statusów wejść/wyjść.
- Brak rzeczywistych adaptacji i operacji zapisu ECU.
- Żadna procedura diagnostyczna ani adaptacyjna nie jest dostępna do czasu potwierdzenia jej dla konkretnego MS42 lub MS43.

## Zasada dodawania obsługi ECU

Nowa funkcja musi wskazywać MS42, MS43 albo obie rodziny oddzielnie. Jej parametry, komendy i procedury muszą mieć udokumentowane źródło potwierdzenia. Funkcje niezweryfikowane pozostają wyłączone. Operacje zmieniające stan ECU wymagają osobnego potwierdzenia użytkownika i testowania poza testami odczytu.
