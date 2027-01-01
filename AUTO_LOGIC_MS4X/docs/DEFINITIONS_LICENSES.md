# Dołączone definicje MS4X

Pakiet zawiera oficjalne pełne definicje 512 KiB z repozytoriów:

- MS43: [ms4x-net/ms43](https://github.com/ms4x-net/ms43/tree/main/definitions), XDF 1.16 dla OSID 430037, 430055, 430056, 430064, 430066 i 430069.
- MS42: [ms4x-net/ms42](https://github.com/ms4x-net/ms42/tree/main/definitions), XDF 1.3 dla OSID 0110C6.

Definicje udostępniono na licencji GPL-3.0. Pełny tekst licencji znajduje się w `src/autologic_ms4x/assets/definitions/LICENSE-GPL-3.0.txt`. Oryginalne nazwy, autor i adres źródłowy pozostają zachowane.

AUTO_LOGIC wybiera XDF MS43 po odczytaniu sześciu bajtów wersji z offsetu BIN `0x70042`, zgodnie z `BASEOFFSET 0x70000` oraz `mmedaddress="0x42"` w oficjalnych XDF-ach. Jeśli marker nie odpowiada jednej z dołączonych wersji, aplikacja nie przypisuje definicji automatycznie.
