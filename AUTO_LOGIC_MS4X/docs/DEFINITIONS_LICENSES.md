# Dołączone definicje MS4X

Pakiet zawiera oficjalne pełne definicje 512 KiB z repozytoriów:

- MS43: [ms4x-net/ms43](https://github.com/ms4x-net/ms43/tree/main/definitions), XDF 1.16 dla OSID 430037, 430055, 430056, 430064, 430066 i 430069.
- MS42: [ms4x-net/ms42](https://github.com/ms4x-net/ms42/tree/main/definitions), XDF 1.3 dla OSID 0110C6.

Definicje udostępniono na licencji GPL-3.0. Pełny tekst licencji znajduje się w `src/autologic_ms4x/assets/definitions/LICENSE-GPL-3.0.txt`. Oryginalne nazwy, autor i adres źródłowy pozostają zachowane.

## Patchlisty społeczności

- MS42: `Siemens_MS42_0110C6_Community_Patchlist_v1.7.1.xdf` z oficjalnej wiki MS4X. Wiki wskazuje zgodność z MS42 0110C6/0110C7. Plik jest dostępny dla obu wymienionych wersji, a aplikacja niezależnie porównuje wszystkie bajty bazowe patcha z pełnym BIN przed uznaniem go za aktywny. Quick Mods nadal ma pełny XDF wyłącznie dla 0110C6.
- MS43: `Siemens_MS43_MS430069_Community_Patchlist_v2.9.2.xdf` z oficjalnej wiki MS4X. Wiki wskazuje zgodność wyłącznie ze standardowym MS430069.

Wersje MS43 430037/430055/430056/430064/430066 mają osobne XDF-y Quick Mods, ale patchlisty 430069 nie wolno do nich stosować. MS42 0110AD/0110CA nie mają tu dopasowanego pełnego XDF. Patchlisty nie są stosowane poza wersjami, które wymienia MS4X.

Patchlisty są pobierane jako odrębne XDF-y z MS4X, a nie rekonstruowane z opisów. Ich pliki i metadane autora pozostają niezmienione. Strony pobierania nie podają osobnej licencji redystrybucyjnej; przed wydaniem publicznego instalatora należy potwierdzić warunki dalszego dołączania tych dwóch plików.

AUTO_LOGIC wybiera XDF MS43 po odczytaniu sześciu bajtów wersji z offsetu BIN `0x70042`, zgodnie z `BASEOFFSET 0x70000` oraz `mmedaddress="0x42"` w oficjalnych XDF-ach. Jeśli marker nie odpowiada jednej z dołączonych wersji, aplikacja nie przypisuje definicji automatycznie.
