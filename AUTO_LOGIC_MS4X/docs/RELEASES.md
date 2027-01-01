# Wydania Windows

Workflow `.github/workflows/release-windows.yml` buduje wydanie Windows po wypchnięciu tagu w formacie `vX.Y.Z`.

1. Ustaw tę samą wersję w `pyproject.toml` i `src/autologic_ms4x/__init__.py`.
2. Zatwierdź i wypchnij zmiany.
3. Utwórz i wypchnij tag, na przykład `v0.5.0`.
4. GitHub Actions sprawdza zgodność wersji, uruchamia testy offline, buduje samodzielny katalog aplikacji oraz instalator Inno Setup.
5. Po powodzeniu publikuje instalator, przenośny ZIP i plik SHA-256 w GitHub Releases.

Workflow nie wykonuje żadnej komunikacji z ECU. Operacje na sterowniku nie są częścią procesu budowania.
