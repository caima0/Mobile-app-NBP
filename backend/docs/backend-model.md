# Lab 03 — Model backendu i przepływy danych

## 1. Zakres

Dokument opisuje wyłącznie model backendu.
Klient mobilny występuje jako zewnętrzny uczestnik komunikacji.
Diagram klas aplikacji mobilnej należy do odpowiedzialności
osoby realizującej frontend.

Opis oraz diagram klas odzwierciedlają obecną implementację backendu.
Diagram jest uproszczonym widokiem odpowiedzialności; nazwy *Router
odnoszą się do modułów APIRouter, nie klas Python.
Diagramy sekwencji read-rates.puml i exchange.puml odzwierciedlają
obecny przepływ odczytu kursów, wymiany i odzyskiwania wyniku.
Upraszczają wewnętrzną kolejność rozwiązywania zależności i walidacji
FastAPI; nie rozstrzygają priorytetu jednoczesnych błędów żądania.

## 2. Źródła diagramów

| Diagram | Plik |
|---|---|
| Przypadki użycia backendu | [use-cases.puml](diagrams/use-cases.puml) |
| Klasy backendu | [backend-classes.puml](diagrams/backend-classes.puml) |
| Odczyt kursu | [read-rates.puml](diagrams/read-rates.puml) |
| Wymiana i odzyskanie wyniku | [exchange.puml](diagrams/exchange.puml) |

Pliki PlantUML są edytowalnymi źródłami diagramów.

## 3. Aktorzy i odpowiedzialności

- Gość może zarejestrować konto i się zalogować.
- Uwierzytelniony użytkownik korzysta wyłącznie ze swoich danych.
- API NBP dostarcza zewnętrzne dane kursowe.
- Backend sprawdza tożsamość, uprawnienia i poprawność operacji.
- PostgreSQL przechowuje autorytatywne salda, historię i wyniki operacji.

## 4. Powiązanie wymagań z modelem

Identyfikatory pochodzą z dokumentu requirements.md.

| Wymagania | Przypadek użycia lub reguła | Odpowiedzialne komponenty |
|---|---|---|
| F01–F02 | Rejestracja i logowanie | AuthRouter, AuthService, UserRepository, PasswordHasher; TokenProvider wydaje token w routerze logowania |
| F03–F04 | Identyfikacja i kontrola dostępu | get_current_user, TokenProvider, AuthService oraz serwisy ograniczające dostęp do danych użytkownika |
| F05 | Odczyt portfela | WalletRouter, WalletService, WalletRepository |
| F06 | Zasilenie PLN | WalletRouter, DepositService, UnitOfWork |
| F07–F08 | Aktualne i historyczne kursy | RatesRouter, RateService, RateProvider, NbpClient |
| F09–F10 | Kupno, sprzedaż i odrzucenie niepoprawnej operacji | WalletRouter, ExchangeService, ExchangeCalculator, RateService, WalletRepository |
| F11 | Atomowy zapis | UnitOfWork i repozytoria w jednej transakcji PostgreSQL |
| F12–F13 | Historia i niezmienność kursu transakcji | Transaction, TransactionRepository, HistoryService |
| F14–F15 | Duplikaty i konflikt parametrów | DepositService, ExchangeService, UserRepository.lock_by_id, OperationRepository, klucz złożony w bazie |
| F16 | Sprawdzenie wyniku | OperationsRouter, OperationService, OperationRepository |
| F17 | Walidacja | Schematy Pydantic i serwisy biznesowe |
| F18 | Odczyty bez operacji finansowych | WalletService, HistoryService, RateService, OperationService.get_result |

## 5. Pełny przepływ wymiany

1. Klient wysyła token, identyfikator operacji, waluty
   i kwotę waluty źródłowej.
2. Backend identyfikuje użytkownika i waliduje dane.
   Tożsamość właściciela wynika z tokenu, nie z dowolnego user_id
   przesłanego przez klienta.
3. ExchangeService oblicza fingerprint i sprawdza zapisany wynik dla użytkownika
   i identyfikatora operacji.
4. Jeśli wynik istnieje i parametry są zgodne, serwer go zwraca.
   Różne parametry pod tym samym identyfikatorem oznaczają konflikt.
5. Serwis zamyka wstępną transakcję odczytu przez rollback.
   Dla nowej operacji RateService pobiera ostatnią tabelę C poza blokadą
   i otwartą transakcją bazy. Klient nie wybiera zastosowanego kursu.
6. UserRepository.lock_by_id wykonuje SELECT FOR UPDATE wiersza
   użytkownika. W tej transakcji ExchangeService ponownie sprawdza wynik
   po ID: równoległy duplikat mógł już zakończyć pracę.
7. Serwis sprawdza wiek tabeli (0–7 dni w Europe/Warsaw) i wybiera walutę.
   ExchangeCalculator oblicza wynik Decimal: kupno po ask, sprzedaż po bid,
   zaokrąglenie ROUND_HALF_UP do 0,01. Serwis sprawdza saldo źródłowe
   i limit salda docelowego. Operacje jednego użytkownika są serializowane
   przez blokadę jego wiersza; nie ma osobnego claim ani lock_balances.
8. Przy braku środków zapisuje końcowy wynik REJECTED,
   bez zmiany sald i bez zapisu wykonanej transakcji.
9. Przy sukcesie zapisuje oba salda, transakcję z kursem i czasem
   oraz wynik SUCCEEDED w jednej transakcji bazy.
10. Serwer potwierdza sukces dopiero po potwierdzonym commit.

Jeśli NBP zgłosi awarię lub brak publikacji, ExchangeService przed
zwróceniem błędu blokuje użytkownika i ponownie sprawdza wynik:
równoległe żądanie mogło już zatwierdzić tę samą operację.

DepositService obsługuje zasilenie osobno: blokuje użytkownika przed
odczytem wyniku, nie pobiera kursów i zatwierdza saldo PLN, historię
oraz wynik razem. HistoryService obsługuje paginowaną historię,
a OperationService służy wyłącznie do odczytu zapisanego wyniku.

Błąd przed zatwierdzeniem powoduje rollback.
Niejednoznaczny błąd podczas commit wymaga sprawdzenia wyniku
w nowej transakcji; nie jest dowodem wycofania operacji.

## 6. Utrata odpowiedzi i ponowne połączenie

Utrata odpowiedzi nie oznacza anulowania wymiany.

Po odzyskaniu łączności klient sprawdza wynik, używając
pierwotnego identyfikatora. Backend weryfikuje właściciela
i zwraca zapisany wynik.

Brak znalezionego wyniku nie dowodzi odrzucenia:
pierwotne żądanie może nadal być przetwarzane.

Ponowienie zachowuje identyfikator i parametry.
Ochrona w bazie zapobiega podwójnemu wykonaniu również wtedy,
gdy żądania przyjdą równocześnie.

Po ustaleniu wyniku klient pobiera aktualne salda i historię.
Lokalny cache nie może nadpisać danych finansowych serwera.

## 7. Granica integracji NBP

RateService zależy od interfejsu RateProvider.
NbpClient implementuje komunikację z NBP, limit czasu oczekiwania,
walidację odpowiedzi i mapowanie na RatesResponse z listą CurrencyRate
(bid/ask, data publikacji na poziomie tabeli). Dane te nie są osobną
tabelą bazy; kurs zastosowany do wymiany trafia do Transaction.

Brak opublikowanego kursu jest odróżniany od awarii źródła.
Komunikacja z NBP nie odbywa się podczas utrzymywania blokady użytkownika.

Powtórzenie zakończonej operacji korzysta z zapisanego wyniku,
bez ponownego pobierania kursu.

## 8. Reguła autorytatywnego wyniku

Backend rozstrzyga o sukcesie na podstawie wyniku
zatwierdzonej transakcji PostgreSQL.

Interfejs klienta, timeout i lokalny cache nie stanowią
potwierdzenia wykonania ani anulowania operacji.