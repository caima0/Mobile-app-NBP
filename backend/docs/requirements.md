# Lab 02 — Wymagania backendu i scenariusze sieciowe

## 1. Zakres

Dokument opisuje wymagania backendu systemu wymiany walut.
Zachowanie klienta określa wyłącznie oczekiwania kontraktu API.
Implementacja interfejsu i lokalnego cache należy do części mobilnej.

Wymagania określają kryteria odbioru. Aktualne dowody i ograniczenia
pokrycia scenariuszy sieciowych znajdują się w sekcji 7; sam zapis
wymagania nie stanowi dowodu jego spełnienia.

## 2. Wymagania funkcjonalne

| ID | Wymaganie | Kryterium weryfikacji |
|---|---|---|
| F01 | Rejestracja użytkownika z unikalnym loginem | Poprawne dane tworzą konto; powtórzony login jest odrzucany; hasło nie jest zapisane jawnie ani zwracane w odpowiedzi |
| F02 | Logowanie użytkownika | Poprawne dane zwracają token; błędne dane nie pozwalają uzyskać dostępu |
| F03 | Identyfikacja użytkownika w API | Brak tokenu, token niepoprawny lub wygasły powoduje odrzucenie żądania chronionego |
| F04 | Kontrola właściciela danych | Użytkownik A nie może odczytać ani zmienić portfela, historii lub operacji użytkownika B |
| F05 | Odczyt portfela | Odpowiedź zawiera waluty i salda zalogowanego użytkownika zgodne z bazą |
| F06 | Symulowane zasilenie PLN | Dodatnia kwota z najwyżej dwoma miejscami dziesiętnymi zwiększa saldo i tworzy zapis operacji; kwota zerowa, ujemna lub niepoprawna nie zmienia danych |
| F07 | Odczyt aktualnych kursów NBP | Odpowiedź zawiera kod waluty, wartość kursu i datę obowiązywania danych |
| F08 | Odczyt historycznych kursów NBP | Dla obsługiwanej waluty i daty serwer zwraca dane NBP; brak publikacji jest odróżniany od awarii źródła |
| F09 | Kupno i sprzedaż waluty względem PLN | Serwer wybiera kurs według udokumentowanej reguły i oblicza wynik; klient nie ustala kursu ani salda końcowego |
| F10 | Odrzucenie niepoprawnej wymiany | Nieobsługiwana waluta, niepoprawna kwota, niedopuszczalny kurs lub brak środków powodują odrzucenie bez zmiany sald |
| F11 | Atomowość operacji finansowej | Zmiany sald, zapis operacji i zapis jej wyniku zatwierdzają się razem albo zostają wycofane |
| F12 | Historia operacji | Historia użytkownika zawiera zasilenia i wymiany; wymiana zawiera typ, waluty, kwoty, zastosowany kurs oraz czas wykonania |
| F13 | Niezmienność danych historycznych | Zmiana aktualnych kursów nie zmienia kwot ani kursów zapisanych wcześniej |
| F14 | Ochrona przed duplikacją | Ponowne zasilenie lub wymiana z tym samym identyfikatorem i parametrami nie zmienia sald drugi raz i zwraca ten sam wynik biznesowy |
| F15 | Konflikt identyfikatora | Ten sam identyfikator z innymi parametrami jest odrzucany bez dodatkowej zmiany sald |
| F16 | Odtworzenie wyniku | Właściciel może sprawdzić wynik operacji po identyfikatorze żądania, także po utracie odpowiedzi |
| F17 | Walidacja serwerowa | Niepoprawne dane są odrzucane niezależnie od walidacji aplikacji mobilnej; odpowiedź zawiera kod błędu i opis |
| F18 | Oddzielenie odczytów od zmian | Odczyt portfela, historii, kursów lub statusu operacji nie wykonuje operacji finansowej |

## 3. Wymagania niefunkcjonalne

| ID | Wymaganie | Kryterium weryfikacji |
|---|---|---|
| N01 | Bezpieczne przechowywanie haseł | Baza zawiera hash hasła; odpowiedzi i logi nie zawierają hasła ani jego hasha |
| N02 | Ochrona sekretów | Sekrety są pobierane z konfiguracji środowiska; repozytorium nie zawiera rzeczywistych haseł ani kluczy |
| N03 | Precyzyjne obliczenia | Kwoty i kursy wykorzystują Decimal oraz typ NUMERIC w bazie; wynik pieniężny jest zaokrąglany do 0,01 metodą ROUND_HALF_UP |
| N04 | Spójność przy współbieżności | Przy saldzie 100 PLN dwa równoczesne zlecenia wydania po 80 PLN dają dokładnie jeden sukces, saldo 20 PLN i jedną wykonaną wymianę |
| N05 | Trwałość wyniku | Po restarcie backendu zatwierdzona operacja i ochrona przed jej powtórzeniem nadal działają |
| N06 | Ograniczony czas oczekiwania na NBP | Pojedyncza próba pobrania danych NBP ma limit 5 sekund; przekroczenie limitu daje rozpoznawalny błąd i nie powoduje częściowej operacji finansowej |
| N07 | Jednoznaczne błędy | Klient odróżnia walidację, brak uwierzytelnienia, brak uprawnień, brak środków i niedostępność źródła na podstawie statusu HTTP oraz kodu błędu |
| N08 | Chroniona komunikacja | W środowisku docelowym API jest dostępne przez HTTPS; lokalne HTTP jest dopuszczone do prac deweloperskich |
| N09 | Możliwość odtworzenia testów | Instrukcja opisuje przygotowanie bazy, uruchomienie backendu i wykonanie testów; wyniki wskazują rewizję Git |

Dla zasilenia kwota oznacza PLN.
Dla wymiany kwota wejściowa oznacza kwotę waluty źródłowej.
Implementacja wykorzystuje tabelę C NBP: kupno po ask, sprzedaż po bid.
Szczegóły kontraktu i zaokrąglania opisano w README.

## 4. Odczyty i autorytatywne potwierdzenie

Odczyty obejmują portfel, historię, kursy oraz wynik operacji.
Mogą być ponawiane bez wykonania operacji finansowej.

Zasilenie i wymiana wymagają potwierdzenia backendu po zatwierdzeniu
transakcji w bazie. Timeout lub utrata połączenia nie oznaczają,
że operacja została anulowana.

Identyfikator operacji jest ustalany przed pierwszym wysłaniem
i pozostaje ten sam przy sprawdzaniu wyniku oraz ponowieniu.
Jest powiązany z użytkownikiem i parametrami operacji.

Brak znalezionego wyniku nie dowodzi, że poprzedni handler nie działa.
Ponowienie zawsze zachowuje pierwotny identyfikator, a backend
rozstrzyga równoczesne próby bez podwójnego wykonania.

## 5. Decyzje sieciowe i offline

- Nowe zasilenia i wymiany bez sieci są blokowane.
- Kolejka intencji finansowych offline nie jest używana.
- Zablokowana operacja nie wysyła żądania i nie zmienia bazy.
- Dane lokalne służą wyłącznie do odczytu i nie zastępują stanu serwera.
- Po odzyskaniu sieci klient sprawdza operacje o nieznanym wyniku,
  a następnie odświeża portfel i historię.
- Proponowany timeout klienta wynosi 10 sekund.
- Odczyty po błędzie transportowym, timeout lub HTTP 502/503/504
  mogą mieć najwyżej dwa automatyczne ponowienia, po 1 i 2 sekundach.
- Błędy walidacji i odmowy dostępu nie podlegają automatycznemu retry.
- Operacja finansowa nie otrzymuje nowego identyfikatora tylko dlatego,
  że odpowiedź nie dotarła.
- Serwer nie przyjmuje lokalnego salda jako polecenia zastąpienia salda.

Limity klienta wymagają uzgodnienia z osobą odpowiedzialną
za aplikację mobilną.

## 6. Zasady aktualności danych

Odpowiedź kursowa zawiera datę publikacji kursu.
Data pobrania nie jest traktowana jako data obowiązywania kursu.

Jeśli backend udostępnia dane z cache, odpowiedź wskazuje ich
pochodzenie oraz czas pobrania. Dane lokalne klienta również
muszą być rozpoznawalne jako ostatni znany stan.

Nowa wymiana wymaga tabeli C nie starszej niż 7 dni kalendarzowych
w Europe/Warsaw i bez przyszłej daty publikacji. Historyczny kurs
przesłany przez klienta nie uprawnia do wykonania wymiany według tego kursu.

## 7. Macierz scenariuszy sieciowych

Wykonanie lokalne: **2026-12-16**, rewizja kodu i testów **`44a1645`**
(przed aktualizacją dokumentacji), Python 3.14 i PostgreSQL.
Polecenie z katalogu backend: `python -m pytest -q --tb=short`.
Wynik: **164 passed in 5.40s**. Jest to zapis wyniku uruchomienia,
nie raport z urządzenia mobilnego ani środowiska produkcyjnego.

Status **PASS backend** oznacza potwierdzony zakres serwera.
**Częściowo** oznacza dowód części kontraktu, z brakującym testem klienta.
**Poza backendem** oznacza scenariusz wymagający aplikacji mobilnej.
Linki prowadzą do wykonywalnych dowodów; prezentacja stanu użytkownikowi
pozostaje oczekiwaniem dla klienta, dopóki nie zostanie przetestowana wspólnie.

| ID | Scenariusz i oczekiwany stan klienta | Oczekiwany stan backendu i bazy | Wynik / dowód i granice |
|---|---|---|---|
| S01 | Normalny odczyt: poprawne dane właściciela | Odczyt nie zmienia sald | PASS backend — [portfel](../tests/test_wallet.py), [historia](../tests/test_history.py), [wyniki](../tests/test_operation_results.py) |
| S02 | Normalna wymiana: sukces po potwierdzeniu | Dwa salda, historia i wynik zatwierdzone razem | PASS backend — [API wymiany](../tests/test_exchange_api.py), [serwis](../tests/test_exchange_service.py) |
| S03 | Utrata sieci przed wysłaniem: brak potwierdzenia sukcesu | Żądanie nie dociera; brak zmian; po przywróceniu połączenia jeden efekt | PASS backend — [connection unavailable](../tests/test_connection_unavailable.py), 3 przypadki; symulowany ConnectError przed przekazaniem żądania |
| S04 | Utrata odpowiedzi po wysłaniu: wynik nieznany do sprawdzenia | Zatwierdzony wynik można odczytać; retry nie dubluje zapisu | PASS backend — [response loss](../tests/test_response_loss.py), 3 przypadki; odpowiedź odrzucana po rzeczywistym commit |
| S05 | Timeout klienta: bez fałszywego sukcesu ani odmowy | Serwer kontynuuje; 404 przed commit, wynik po commit | PASS backend — [request timeout](../tests/test_request_timeout.py), 3 przypadki; zadanie serwera nie jest anulowane |
| S06 | Slow / opóźniona odpowiedź: stary widok nie zastępuje nowego | Jeden końcowy wynik | Częściowo — [request timeout](../tests/test_request_timeout.py) sprawdza opóźnienie i późniejszą odpowiedź; kolejność aktualizacji widoku wymaga klienta |
| S07 | Retry odczytu: dane albo błąd po limicie prób | Odczyt nie wykonuje zmiany finansowej | Częściowo — [wyniki](../tests/test_operation_results.py) i [historia](../tests/test_history.py) potwierdzają brak skutków finansowych; harmonogram i liczba prób klienta nie są testowane |
| S08 | Retry operacji: odtworzony wynik tej samej intencji | Ten sam ID i parametry dają jeden efekt | PASS backend — [zasilenia](../tests/test_deposits.py), [wymiana](../tests/test_exchange_api.py), [response loss](../tests/test_response_loss.py) |
| S09 | Duplicate-request: równoczesne próby dostają ten sam wynik | Jedno księgowanie i jeden zapis historii | PASS backend — `test_concurrent_deposits` w [zasileniach](../tests/test_deposits.py), `test_parallel_exchanges_cannot_double_spend` w [wymianie](../tests/test_exchange_service.py), warianty duplikatu |
| S10 | Inne parametry pod tym samym ID: konflikt | Brak dodatkowej zmiany | PASS backend — [zasilenia](../tests/test_deposits.py), [wymiana](../tests/test_exchange_api.py) |
| S11 | NBP unavailable / timeout: czytelny błąd źródła | Brak nowej wymiany bez wymaganego kursu | PASS backend w zakresie symulacji — [klient NBP](../tests/test_nbp.py), [API kursów](../tests/test_rates.py), [API wymiany](../tests/test_exchange_api.py); brak dowodu całkowitego limitu 5 s |
| S12 | Cache offline po ponownym uruchomieniu klienta: dane z datą aktualizacji | Brak wywołania backendu | Poza backendem — lokalny cache i jego trwałość wymagają testu aplikacji mobilnej |
| S13 | Reconnection / synchronisation: wynik, potem odświeżone salda i historia | API udostępnia autorytatywny wynik i stan | Częściowo — [response loss](../tests/test_response_loss.py) odczytuje wynik, portfel i historię po przywróceniu transportu; porównanie cache, postęp i widok wymagają klienta |
| S14 | Konkurencyjne wydatki: osobny wynik każdego zlecenia | Dwa wydatki po 80 PLN przy 100 PLN: jeden sukces, jedna odmowa, saldo 20 PLN | PASS backend — `test_parallel_exchanges_cannot_double_spend` w [wymianie](../tests/test_exchange_service.py), wariant różnych ID |
| S15 | Błąd serwera przed commit: brak sukcesu, potem bezpieczny retry | Flush zapisuje zmiany w transakcji; wyjątek powoduje jawny rollback; ten sam ID można ponowić | PASS backend — [server error before commit](../tests/test_server_error_before_commit.py), 3 przypadki; HTTP 500, niezależny odczyt bazy bez zmian, potem jeden sukces |
| S16 | Loss-after-submission po commit: odzyskanie wyniku | Jeden trwały wynik mimo powtórzenia | PASS backend — [response loss](../tests/test_response_loss.py); kontrola wyniku, liczby operacji, historii i sald |
| S17 | Operacja zablokowana offline: komunikat o wymaganym połączeniu | Niewysłane żądanie nie zmienia bazy | Częściowo — [connection unavailable](../tests/test_connection_unavailable.py) potwierdza brak skutków niewysłanego żądania; blokada przycisku i komunikat wymagają klienta |
| S18 | Stary cache nie nadpisuje potwierdzonego wyniku | Klient nie ustala salda końcowego ani właściciela | Niezweryfikowane jako osobny scenariusz — kontrakt nie udostępnia zastępowania salda; wymienione testy nie dowodzą pełnego cyklu odtworzenia starego cache. Wymaga testu integracyjnego z klientem |
| S19 | Ponowne utworzenie aplikacji: wynik nadal dostępny | Sukces/odmowa oraz ochrona przed duplikacją pozostają w PostgreSQL | PASS backend w zakresie cyklu życia aplikacji — [application restart](../tests/test_application_restart.py), 4 przypadki; nie testuje zabicia procesu ani restartu bazy |

### Ograniczenia i odtwarzanie wyników

- Nowe zestawy S03–S06, S15–S16 i S19 obejmują łącznie 16 przypadków:
  DEPOSIT, BUY, SELL oraz dodatkową odmowę w teście odtworzenia aplikacji.
  Pozostałe 148 przypadków obejmuje wcześniejsze funkcje i spójność.
- Awaria transportu i timeout są kontrolowanymi symulacjami, nie testem
  sieci radiowej, emulatora telefonu ani rzeczywistego zerwania TCP.
- N05 ma dowód odtworzenia instancji aplikacji z tą samą bazą;
  odporność na awaryjne zatrzymanie procesu wymaga osobnego sprawdzenia.
- N06 pozostaje częściowo spełnione: konfiguracja HTTPX ogranicza fazy
  oczekiwania do 5 s, ale nie całkowity czas próby. Testy rozpoznawania
  timeoutu nie dowodzą bezwzględnego limitu całego żądania.
- Reguły retry i timeout 10 s z sekcji 5 są propozycją kontraktu klienta;
  backend nie uruchamia automatycznych ponowień ani lokalnego cache.
- 404 wyniku nie oznacza anulowania. Sam HTTP 500 również nie dowodzi
  rollback; S15 potwierdza go dla błędu świadomie wywołanego przed commit.
- Testy wymagają migracji i działającego PostgreSQL według README.
  Testy z rzeczywistym commit tworzą użytkowników o losowych UUID
  i usuwają ich dane po zakończeniu. Zestaw uruchamiamy sekwencyjnie.

## 8. Granica odpowiedzialności

Backend odpowiada za walidację, uprawnienia, obliczenia,
trwałość wyniku, spójność i ochronę przed duplikacją.

Klient odpowiada za wykrywanie braku sieci, timeout własnego żądania,
lokalny cache i prezentację statusu. Te elementy wymagają wspólnych
testów integracyjnych, ale nie są implementowane w backendzie.