# Automatyczne pobieranie definicji loggera

Zakładka Logger pobiera ADX bezpośrednio z oficjalnej strony [MS4X Logger Definition Files](https://www.ms4x.net/index.php/Logger_Definition_Files). Aplikacja pobiera dostępne profile dla rozpoznanej rodziny, analizuje ich ramki, kanały, przeliczniki i tabele. Gdy wszystkie definicje rodziny opisują ten sam strumień, aplikacja wybiera wspólny profil sama. Gdy pliki się różnią, nie zgaduje wariantu silnika.

Katalog zawiera tylko pozycje wymienione przez MS4X:

- MS42, M54TUB25, ADX v1.7: plik `Siemens_MS42_Extended_Log_v1.7_M52TUB25.adx`.
- MS42, M52TUB28, ADX v1.7: plik `Siemens_MS42_Extended_Log_v1.7_M52TUB28.adx`.
- MS43, M54B22/M54B25/M54B30, ADX v2.9: odpowiadający plik silnika.

Definicje MS42 v1.7 wymagają rozszerzonego loggera MS4X z patchlistą v1.7. Definicje MS43 v2.9 wymagają patchlisty v2.9. Aplikacja udostępnia te generacje tylko dla potwierdzonych kombinacji MS42 0110C6/0110C7 oraz MS43 430069. Po pełnym odczycie BIN sprawdza bajty wymaganej łatki. Przy wyłączonym, częściowym, niezgodnym albo nieznanym stanie nie uruchamia loggera i nie modyfikuje ECU.

Pobieranie odbywa się przez HTTPS przez MediaWiki `Special:Redirect/file`. Aplikacja przyjmuje przekierowanie tylko w domenie `ms4x.net`, ogranicza plik do 2 MB, sprawdza poprawność XML i parsuje ADX przed atomowym zapisaniem. Plik i jego hash SHA-256 trafiają do `%LOCALAPPDATA%\AUTO_LOGIC MS4X\definitions\adx`. Następne użycie może działać offline z pamięci aplikacji.

ADX nie jest dołączony do instalatora, ponieważ strona MS4X nie podaje licencji dla wszystkich wymienionych plików. Plik jest pobierany na komputer użytkownika z oficjalnego źródła i używany lokalnie. Odczyt ADX nie wykonuje zawartych w XML skryptów. Przed rozpoczęciem sesji aplikacja pokazuje ramki loggera, wymaga potwierdzonej wersji ECU oraz aktywnego patcha w pełnym BIN, a następnie prosi o potwierdzenie rozpoczęcia odczytu.
