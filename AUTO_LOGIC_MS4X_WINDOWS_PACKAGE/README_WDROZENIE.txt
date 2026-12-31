PAKIET INSTALATORA AUTO_LOGIC MS4X

Zawartość:
- updater.py: sprawdzanie i pobieranie instalatora z GitHub Releases.
- .github/workflows/windows-release.yml: budowanie EXE i instalatora na Windows.
- installer/AUTO_LOGIC_MS4X.iss: konfiguracja instalatora Inno Setup.
- INTEGRACJA_PRZYCISKU.txt: kod do dodania przycisku aktualizacji do GUI.

Wdrożenie:
1. Rozpakuj zawartość archiwum do głównego katalogu repozytorium.
2. Dodaj kod z INTEGRACJA_PRZYCISKU.txt do app.py.
3. Zapisz zmiany w GitHub.
4. Utwórz tag wersji, np. v0.1.0. GitHub Actions zbuduje instalator i opublikuje go w GitHub Releases.

To jest pakiet wdrożeniowy, nie gotowy EXE. Budowanie odbywa się na runnerze Windows GitHub Actions.
Pierwsze wydanie musi mieć asset AUTO_LOGIC_MS4X_Setup.exe.
Aplikacja nadal pracuje w trybie symulatora offline i nie komunikuje się z ECU.
