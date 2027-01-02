# Checksum i zapis ECU

## Korekta offline

Korekta działa na pełnych obrazach 512 KiB z dokładnie rozpoznanym profilem:

- MS42 0110C6: dwa kontrolowane pola CRC16.
- MS43 430069: dwa kontrolowane pola CRC16 oraz dwa pola sumy 32-bitowej.

W MS43 sumy 32-bitowe są przeliczane przed CRC16, ponieważ ich pola danych należą do jednego z zakresów CRC. Po korekcie aplikacja ponownie liczy wszystkie obsługiwane pola i sprawdza, czy zmieniły się wyłącznie bajty tych pól. Nie zmienia pliku źródłowego: zapisuje nową kopię. Odczyty częściowe, nieznane wersje i niepoprawne deskryptory są odrzucane.

Ta funkcja nie jest deklaracją, że sprawdza każdy checksum obecny w bootloaderze. Boot checksum nie jest zmieniany, a zapis ECU nadal jest wyłączony.

## Dlaczego zapis ECU pozostaje wyłączony

Obecna warstwa DS2 jest celowo ograniczona do identyfikacji i odczytu. Nie ma w niej potwierdzonej kompletnej procedury zapisu MS42/MS43, wraz z sekwencją, kontrolą odpowiedzi, zachowaniem po utracie zasilania i weryfikacją zapisu. Publiczne repozytorium MS4X Flasher udostępnia opis i licencję, ale nie kod implementacji protokołu. Sama możliwość przeliczenia checksum nie potwierdza bezpiecznego zapisu.

## Źródła i ograniczenia

- [MS4X: Siemens MS42](https://www.ms4x.net/wiki/Siemens_MS42)
- [MS4X: Siemens MS43](https://www.ms4x.net/index.php?title=Siemens_MS43)
- [MS4X Flasher](https://www.ms4x.net/index.php?title=MS4x_Flasher)
- [therudywolf/MS4X](https://github.com/therudywolf/MS4X) — niezależna analiza checksumów dla MS42 0110C6 i MS43 430069; użyta do ograniczenia profili i kontroli obliczeń.
- [Implementacja obliczeń CRC i ADD32](https://github.com/therudywolf/MS4X/blob/main/tools/ms4x_core.py)

Pozostałe wersje firmware, pełny zakres checksum bootloadera oraz zapis ECU wymagają osobnych, zweryfikowanych profili i testów offline.
