# AUTO_LOGIC MS4X

Pierwsza wersja fundamentu aplikacji desktopowej dla BMW Siemens MS42 i MS43.

## Status

**Wersja 0.1.0, wyłącznie OFFLINE / SIMULATOR.** Program nie łączy się z samochodem i nie wysyła żadnych ramek do ECU. Wartości w loggerze oraz błędy są danymi demonstracyjnymi.

Zaimplementowano:
- interfejs desktopowy PySide6,
- symulator danych silnika,
- logger z wyborem parametrów, podglądem bieżących/minimalnych/maksymalnych wartości i wykresem,
- eksport zarejestrowanych danych do CSV,
- przykładową listę DTC w trybie demonstracyjnym,
- ekran adaptacji z warunkami i potwierdzeniem operacji symulowanej,
- rozdzielenie interfejsu GUI od warstwy dostępu do ECU,
- testy jednostkowe symulatora i eksportu CSV.

Nie zaimplementowano jeszcze:
- komunikacji DS2/K-line ani K+DCAN,
- odczytu/zapisu pamięci ECU,
- identyfikacji rzeczywistego HW/SW,
- kasowania prawdziwych DTC,
- wykonywania adaptacji w sterowniku,
- checksum dla konkretnych formatów wsadów,
- licencjonowania.

## Uruchomienie Windows

Zainstaluj Python 3.11 lub nowszy. W katalogu projektu wykonaj:

```powershell
py -3.11 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
auto-logic-ms4x
```

Testy:

```powershell
pytest
```

## Zasady bezpieczeństwa

Każdy przyszły sterownik komunikacyjny musi jawnie deklarować obsługiwany ECU i możliwości. Brak potwierdzonej definicji komendy oznacza brak możliwości jej wykonania. Operacje zapisujące lub zmieniające stan ECU muszą wymagać osobnego potwierdzenia, kontroli warunków wstępnych i logowania wyniku.

## Architektura

- `domain/models.py`: modele parametrów, DTC i adaptacji.
- `ecu/base.py`: kontrakt komunikacji ECU.
- `ecu/simulator.py`: jawnie oznaczony symulator offline.
- `services/logger.py`: rejestracja i CSV.
- `app.py`: interfejs użytkownika.

Wartości demonstracyjne nie są specyfikacją diagnostyczną MS42/MS43.
