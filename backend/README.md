# Backend — Mobilny system wymiany walut

## 1. Temat i zakres odpowiedzialności

Temat projektu: mobilny system wymiany walut.

Zakres tej części projektu obejmuje wyłącznie backend:
- usługę REST API w Pythonie z użyciem FastAPI;
- bazę danych PostgreSQL;
- uwierzytelnianie i autoryzację;
- obsługę sald, zasileń i wymiany walut;
- historię operacji;
- integrację z API Narodowego Banku Polskiego;
- spójność danych i ochronę przed powtórnym wykonaniem operacji.

Implementacja aplikacji mobilnej pozostaje poza zakresem tej części.

## 2. Podział odpowiedzialności w zespole

- Osoba odpowiedzialna za backend: API, baza danych, integracja NBP,
  bezpieczeństwo, testy serwera i dokumentacja backendu.
- Osoba odpowiedzialna za aplikację mobilną: interfejs, komunikacja z API,
  lokalny cache oraz obsługa stanów połączenia.
- Wspólnie: uzgodnienie kontraktu API i testy integracyjne.

## 3. Technologie

- Python i FastAPI — usługa REST API.
- Pydantic — walidacja danych wejściowych i wyjściowych.
- PostgreSQL — trwałe przechowywanie danych.
- SQLAlchemy — dostęp do bazy danych.
- Alembic — migracje schematu.
- HTTPX — komunikacja z API NBP.
- pytest — testy backendu.

Architektura opisuje system docelowy.
Obecnie zaimplementowano konfigurację aplikacji, połączenie PostgreSQL,
migracje tabel użytkowników, sald, operacji i historii, rejestrację z hashowaniem Argon2id,
logowanie z tokenem JWT, chroniony odczyt własnego profilu i portfela,
symulowane zasilenie PLN z zapisem operacji i historii,
uwierzytelniony odczyt aktualnych i historycznych tabel C z NBP,
atomowe kupno i sprzedaż walut względem PLN, paginowaną historię własnych transakcji,
odczyt zatwierdzonego wyniku własnej operacji po identyfikatorze
oraz testy integracyjne, w tym powtórzeń, konkurencyjnych operacji,
utraty odpowiedzi, timeoutu klienta, braku połączenia, błędu przed commit
i odtworzenia wyniku po ponownym utworzeniu aplikacji.

Wyniki i granice pokrycia opisuje [macierz scenariuszy sieciowych](docs/requirements.md#7-macierz-scenariuszy-sieciowych).
Końcowy przegląd akceptacyjny i uzgodnienie dokumentacji projektowej
z rzeczywistą implementacją pozostają do wykonania.

## 4. Szkic architektury

```mermaid
flowchart LR
    Mobile[Aplikacja mobilna] -->|HTTP/HTTPS| API[FastAPI]
    API --> Services[Serwisy biznesowe]
    Services --> Repositories[Repozytoria]
    Repositories --> DB[(PostgreSQL)]
    Services --> NBPClient[Klient NBP]
    NBPClient -->|HTTPS| NBP[API NBP]
```

Backend jest podzielony na warstwy:
- routery przyjmują żądania HTTP i zwracają odpowiedzi;
- schematy Pydantic określają format danych;
- serwisy realizują reguły biznesowe i wyznaczają granice transakcji;
- repozytoria odczytują i zapisują dane;
- klient NBP odpowiada za komunikację z zewnętrznym źródłem kursów.

Zależności są przekazywane przez mechanizm dependency injection.
Klasy mają określone odpowiedzialności zgodnie z zasadami OOP i SOLID.

## 5. Właściciele danych

| Dane | Źródło i odpowiedzialność |
|---|---|
| Użytkownicy i hashe haseł | Backend; trwały zapis w PostgreSQL |
| Salda | Backend; aplikacja nie może ustawiać ich bezpośrednio |
| Zasilenia i transakcje wymiany | Backend; trwały zapis w PostgreSQL |
| Kurs zastosowany w transakcji | Backend zapisuje go razem z transakcją |
| Aktualne i historyczne kursy referencyjne | API NBP |
| Lokalny cache aplikacji | Kopia danych; nie rozstrzyga o stanie środków |

Zmiana kursów NBP nie zmienia kursu zapisanego w wykonanej transakcji.

## 6. Ścieżka żądania przez sieć mobilną

1. Aplikacja tworzy żądanie do API.
2. Żądanie przechodzi przez sieć radiową i sieć operatora komórkowego.
3. Przez internet trafia do backendu.
4. Backend identyfikuje użytkownika, sprawdza uprawnienia i waliduje dane.
5. Backend korzysta z PostgreSQL lub API NBP, zależnie od operacji.
6. Odpowiedź wraca przez internet i sieć operatora do aplikacji.

Połączenie aplikacja–backend oraz backend–NBP to dwa odrębne
połączenia, które mogą ulec awarii niezależnie.

## 7. Scenariusze normalne

### S1. Odczyt salda

Uwierzytelniony użytkownik wysyła żądanie odczytu portfela.
Backend ustala tożsamość użytkownika, pobiera jego salda z bazy
i zwraca odpowiedź. Odczyt nie zmienia sald.

### S2. Kupno waluty

Użytkownik przesyła walutę i kwotę oraz identyfikator operacji.
Backend sprawdza uprawnienia, dane, dostępność odpowiedniego kursu
i wystarczające środki.

Zmniejszenie salda źródłowego, zwiększenie salda docelowego
oraz zapis transakcji następują w jednej transakcji bazy danych.
Sukces jest potwierdzany dopiero po jej zatwierdzeniu.

## 8. Scenariusze przerwane problemem sieciowym

### S3. Utrata połączenia przed wysłaniem

Żądanie nie dociera do backendu, więc serwer nie zmienia danych.
Operacje finansowe bez połączenia są blokowane i nie są kolejkowane.

### S4. Utrata odpowiedzi po wysłaniu wymiany

Backend mógł zatwierdzić wymianę mimo utraty odpowiedzi.
Brak odpowiedzi nie oznacza odrzucenia ani anulowania operacji.

Po odzyskaniu połączenia klient sprawdza wynik po identyfikatorze
operacji. Ewentualne ponowienie wykorzystuje ten sam identyfikator.
Backend zapobiega ponownemu wykonaniu tej samej operacji.

## 9. Pierwsze ryzyka

| Ryzyko | Planowane postępowanie |
|---|---|
| Utrata połączenia z backendem | Brak potwierdzenia sukcesu; sprawdzenie wyniku po odzyskaniu sieci |
| Utrata odpowiedzi po zapisie | Trwały wynik operacji i ochrona przed duplikacją |
| Nieaktualne kursy | Zwracanie daty kursu i kontrola jego dopuszczalności przy wymianie |
| Niedostępność NBP | Ograniczony czas oczekiwania i jednoznaczny błąd; brak niepotwierdzonego przeliczenia |
| Konkurencyjne wymiany | Transakcje i kontrola współbieżności w bazie |
| Nieuprawniony dostęp | Uwierzytelnianie i kontrola właściciela danych w backendzie |

## 10. Uruchomienie lokalne

### Wymagania

- Python 3.14 — wersja używana podczas prac.
- Docker Desktop z Docker Compose.
- Polecenia wykonywane z katalogu backend.

### Przygotowanie środowiska

```bash
python3 -m venv ../.venv
source ../.venv/bin/activate
python -m pip install -r requirements-dev.txt
```

Przy pierwszej konfiguracji utwórz lokalny plik ustawień:

```bash
cp .env.example .env
```

Nie kopiuj ponownie pliku, jeśli .env już istnieje, aby nie nadpisać ustawień.
W lokalnym .env ustaw niepuste POSTGRES_PASSWORD.
Plik .env nie jest przechowywany w Git.

Ustaw także NBP_JWT_SECRET na losowy sekret o długości co najmniej
32 znaków. Poniższe polecenie uzupełnia puste pole lub dodaje brakujące,
nie wyświetla sekretu i zachowuje istniejącą niepustą wartość:

```bash
python - <<'PY'
from pathlib import Path
import secrets

path = Path(".env")
lines = path.read_text().splitlines()
key = "NBP_JWT_SECRET"
matches = [
    index for index, line in enumerate(lines)
    if line.strip().startswith(f"{key}=")
]

if len(matches) > 1:
    raise SystemExit("Duplicate NBP_JWT_SECRET entries; resolve manually.")

if matches:
    index = matches[0]
    value = lines[index].split("=", 1)[1].strip()
    if value not in ("", '""', "''"):
        raise SystemExit("JWT secret already configured; file unchanged.")
    lines[index] = f"{key}={secrets.token_urlsafe(48)}"
else:
    lines.append(f"{key}={secrets.token_urlsafe(48)}")

path.write_text("\n".join(lines) + "\n")
print("JWT secret configured; value not displayed.")
PY
```

Pozostałe ustawienia JWT w .env.example określają wystawcę (issuer),
odbiorcę (audience) i czas ważności tokenu — domyślnie 30 minut.
Po zmianie konfiguracji uruchom API ponownie.

```bash
docker compose up -d db
docker compose ps
```

Poczekaj, aż baza uzyska status healthy, a następnie wykonaj:

```bash
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

- Swagger: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/api/v1/health
- PostgreSQL: 127.0.0.1:5433, jeśli nie zmieniono POSTGRES_PORT.

Dane PostgreSQL są przechowywane w nazwanym wolumenie.
Zmiana hasła w .env nie zmienia hasła użytkownika w już
zainicjalizowanej bazie.

### Sprawdzenie migracji

```bash
python -m alembic current
python -m alembic check
```

### Testy

```bash
python -m pytest -q
```

Testy wymagają działającego PostgreSQL i zastosowanych migracji.
Korzystają z bazy wskazanej przez lokalną konfigurację.
Standardowe testy API izolują zmiany przez SAVEPOINT
i wycofują je zewnętrzną transakcją.
Testy konkurencyjnych zasileń i wymian oraz testy utraty odpowiedzi,
timeoutu, odtworzenia aplikacji i błędu przed commit używają osobnych połączeń
i zatwierdzonego użytkownika testowego o losowym UUID.
Po teście usuwane są jego historia, operacje, salda i konto.

Zestaw testów jest przeznaczony do uruchamiania sekwencyjnego.
Obejmuje rejestrację, normalizację loginu, zajęty login,
walidację, logowanie i dostęp do profilu z tokenem.
Sprawdza odrzucenie tokenów brakujących, niepoprawnych, podrobionych,
wygasłych oraz wskazujących nieistniejącego użytkownika.
Testy portfela sprawdzają własne salda, pusty portfel, dokładne kwoty,
kolejność walut oraz brak dostępu do sald innego użytkownika.
Testy zasileń sprawdzają walidację, autoryzację, powtórzenia,
konflikt parametrów, limit salda, atomowy rollback oraz równoczesne
duplikaty i niezależne żądania.
Testy wymiany obejmują bid/ask, ROUND_HALF_UP, graniczne kwoty,
obie zmiany sald, zapis kursu i historii, odmowy biznesowe, rollback,
powtórzenie przy niedostępnym NBP oraz równoczesne żądania.
Przy saldzie 100 PLN dwa różne zlecenia wydania po 80 PLN
powodują jeden sukces, jedną odmowę i końcowe saldo 20 PLN.
Testy historii sprawdzają rozdzielenie właścicieli, typy operacji,
niezmienność zapisanego kursu, brak wywołań NBP, puste strony,
granice paginacji i stabilną kolejność przy identycznym czasie wykonania.
Testy wyników operacji obejmują zasilenie, zakup, sprzedaż i odmowę,
odtworzenie pierwotnej odpowiedzi po późniejszej zmianie salda,
izolację właścicieli, identyczną odpowiedź dla obcego i nieznanego ID,
autoryzację, brak skutków finansowych odczytu oraz Cache-Control: no-store.
Osobny test na niezależnych połączeniach sprawdza widoczność wyniku
dopiero po commit. Używa zatwierdzonego konta testowego o losowym UUID
i usuwa je wraz z operacją po zakończeniu.

Testy klienta NBP i kontraktu API kursów nie wymagają internetu:
HTTPX MockTransport oraz podmieniony RateProvider zapewniają kontrolowane
odpowiedzi, awarie i timeouty. Sprawdzane są dane Decimal, daty, spread,
duplikaty walut, autoryzacja oraz odróżnienie braku publikacji od awarii.
Można je uruchomić osobno bez PostgreSQL:

```bash
python -m pytest -q tests/test_nbp.py tests/test_rates.py
```

### Wyniki testów odporności backendu

Weryfikacja lokalna 2026-12-16, rewizja kodu i testów `44a1645`:
`python -m pytest -q --tb=short` — **164 passed in 5.40s**, bez błędów.
Wynik dotyczy tej rewizji, przed niniejszą aktualizacją dokumentacji.

| Plik testów | Przypadki | Potwierdzony wynik |
|---|---:|---|
| `tests/test_connection_unavailable.py` | 3 | Brak połączenia przed wysłaniem nie zmienia bazy; po przywróceniu połączenia ten sam ID daje jeden efekt |
| `tests/test_response_loss.py` | 3 | Utrata odpowiedzi po rzeczywistym commit pozwala odzyskać wynik, salda i historię bez duplikacji |
| `tests/test_request_timeout.py` | 3 | Timeout klienta przed commit nie anuluje pracy serwera; przejściowy 404 nie oznacza odmowy; późniejszy wynik jest odzyskiwany |
| `tests/test_application_restart.py` | 4 | Nowa instancja aplikacji odczytuje sukces lub odmowę z tej samej bazy; retry nie wymaga NBP i nie zmienia wyniku |
| `tests/test_server_error_before_commit.py` | 3 | Błąd po flush, przed commit daje HTTP 500 i jawny rollback; ponowienie tego samego ID kończy się raz |

Pierwsze, drugie, trzecie i piąte zestawy obejmują DEPOSIT, BUY i SELL.
Odtworzenie aplikacji obejmuje dodatkowo odmowę z powodu braku środków.
Razem to 16 przypadków uzupełniających wcześniejsze 148 testów.

Uruchomienie wyłącznie powyższych scenariuszy, z katalogu backend:

```bash
python -m pytest -q tests/test_connection_unavailable.py tests/test_response_loss.py tests/test_request_timeout.py tests/test_application_restart.py tests/test_server_error_before_commit.py
```

Są to kontrolowane symulacje: błąd transportu klienta, zatrzymanie przed
commit i wstrzyknięta awaria serwera. Korzystają z PostgreSQL, ale nie
odtwarzają rzeczywistej sieci operatora ani zerwania gniazda TCP.
Test odtworzenia aplikacji zamyka i tworzy jej instancję w tym samym
procesie; nie sprawdza awaryjnego zabicia procesu ani restartu PostgreSQL.
Timeout testowy jest deterministycznym limitem oczekiwania, a nie dowodem
wdrożenia proponowanego timeoutu 10 sekund w aplikacji mobilnej.

Backend nie implementuje lokalnego cache aplikacji, wykrywania sieci,
prezentacji opóźnienia ani automatycznego retry klienta. Pełne scenariusze
cache, offline i synchronizacji widoku wymagają testów z klientem mobilnym.
HTTP 500 sam w sobie nie dowodzi rollback; ten konkretny test wstrzykuje
błąd przed commit i osobno sprawdza wycofanie zmian. Przy nieznanym wyniku
należy odczytać wynik operacji i zachować pierwotny ID przy ponowieniu.

### Zatrzymanie

Serwer API: Ctrl+C.

```bash
docker compose stop db
```

## 11. Zaimplementowane API

### GET /api/v1/health

Odpowiedź 200:

```json
{"status": "ok"}
```

Endpoint potwierdza działanie API, nie sprawdza dostępności bazy.

### POST /api/v1/auth/register

Żądanie:

```json
{
  "login": "example_user",
  "password": "Example-password-123"
}
```

Login jest normalizowany przez usunięcie skrajnych spacji
i zamianę liter na małe. Ma od 3 do 50 znaków.
Dozwolone znaki: a–z, 0–9, podkreślenie, kropka i myślnik.

Hasło ma od 8 do 128 znaków. Nie jest normalizowane.
Dodatkowe pola żądania są odrzucane.

Odpowiedź 201:

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "login": "example_user",
  "created_at": "2026-11-27T10:00:00Z"
}
```

Odpowiedź nie zawiera hasła ani hasha.
Rejestracja nie loguje użytkownika i nie zwraca tokenu.

Odpowiedź 409 dla zajętego loginu:

```json
{
  "detail": {
    "code": "LOGIN_ALREADY_EXISTS",
    "message": "Login is already registered."
  }
}
```

Odpowiedź 422 dla błędnego żądania zawiera kod VALIDATION_ERROR
oraz listę błędów z polami location, message i type.
Wartości wejściowe nie są kopiowane do odpowiedzi błędu.

### POST /api/v1/auth/login

Żądanie ma pola login i password, jak przy rejestracji.
Login jest normalizowany według tych samych reguł.
Hasło przy logowaniu musi mieć od 1 do 128 znaków.

Odpowiedź 200:

```json
{
  "access_token": "<JWT>",
  "token_type": "bearer"
}
```

Nieznany login i niepoprawne hasło zwracają taką samą odpowiedź 401
z kodem INVALID_CREDENTIALS i nagłówkiem WWW-Authenticate: Bearer.

### GET /api/v1/auth/me

Żądanie wymaga nagłówka:

```text
Authorization: Bearer <JWT>
```

W Swagger wykonaj login, skopiuj access_token, wybierz Authorize
i wklej sam token. Następnie wywołaj GET /api/v1/auth/me.

Odpowiedź 200 ma pola id, login i created_at — jak odpowiedź rejestracji.
Użytkownik jest ustalany na podstawie zweryfikowanego sub tokenu,
a jego istnienie jest ponownie sprawdzane w bazie.

Brak tokenu, błędna podpisana zawartość, niepoprawna sygnatura,
wygaśnięcie lub brak użytkownika powodują 401
z kodem INVALID_ACCESS_TOKEN i nagłówkiem WWW-Authenticate: Bearer.

JWT jest podpisywany algorytmem HS256. Weryfikacja obejmuje podpis,
termin ważności, wystawcę, odbiorcę i wymagane pola tokenu.
Token nie zawiera hasła ani hasha; jego zawartość nie jest szyfrowana.

### GET /api/v1/wallet

Żądanie wymaga nagłówka Authorization: Bearer <JWT>.
Właściciel portfela jest ustalany z tokenu. Endpoint nie udostępnia
wyboru innego właściciela przez parametr user_id.

Przykładowa odpowiedź 200:

```json
{
  "balances": [
    {"currency": "EUR", "amount": "0.00"},
    {"currency": "PLN", "amount": "125.50"}
  ]
}
```

Kwoty są przesyłane jako ciągi znaków, aby zachować dokładność Decimal.
Salda są uporządkowane według kodu waluty.
Przykładowe kwoty powyżej nie są automatycznie przyznawane użytkownikowi.

Nowy użytkownik bez zapisanych sald otrzymuje:

```json
{"balances": []}
```

Odczyt nie tworzy ani nie zmienia sald.
Brak poprawnego tokenu powoduje 401 z kodem INVALID_ACCESS_TOKEN.

Tabela wallet_balances ma klucz złożony (user_id, currency),
kwotę NUMERIC(20,2), kontrolę nieujemności i zakaz NaN.
Kod waluty musi składać się z trzech wielkich liter ASCII.
Zasilenia dotyczą PLN; wymiana obsługuje pary z PLN i walutą
z aktualnej tabeli C NBP.

### POST /api/v1/wallet/deposits

Symulowane zasilenie własnego portfela PLN wymaga nagłówka
Authorization: Bearer <JWT>.

Żądanie:

```json
{
  "operation_id": "550e8400-e29b-41d4-a716-446655440000",
  "amount": "100.00"
}
```

Kwota musi być dodatnia i skończona, mieścić się w NUMERIC(20,2)
oraz mieć najwyżej dwa istotne miejsca po przecinku.
Właściciel i waluta PLN są ustalane przez serwer;
dodatkowe pola żądania są odrzucane.

Odpowiedź 201:

```json
{
  "operation_id": "550e8400-e29b-41d4-a716-446655440000",
  "transaction_id": "27f15e8e-0bcc-4f20-a322-2b7fd486de05",
  "status": "SUCCEEDED",
  "currency": "PLN",
  "amount": "100.00",
  "completed_at": "2026-12-07T10:00:00Z"
}
```

Klient ustala operation_id przed wysłaniem i zachowuje go przy retry.
Ten sam użytkownik, identyfikator i równoważna kwota (np. 100 i 100.00)
zwracają zapisany status i odpowiedź, bez dodatkowego zaksięgowania środków.
Inna kwota pod tym samym identyfikatorem powoduje 409 OPERATION_CONFLICT.
Identyfikatory są niezależne pomiędzy użytkownikami.

Przekroczenie maksymalnego salda 999999999999999999.99 PLN daje
409 BALANCE_LIMIT_EXCEEDED. Odmowa jest zapisywana jako REJECTED,
bez zmiany salda i bez transakcji historii. Jej retry zwraca tę samą odmowę,
nawet jeśli saldo zmieniło się później.

Pierwsze zasilenie tworzy saldo PLN. Kolejne zwiększają istniejące saldo.
Blokada wiersza użytkownika jest pobierana przed sprawdzeniem operation_id
i utrzymywana do końca transakcji. Zasilenia jednego użytkownika są
wykonywane kolejno, co chroni również tworzenie pierwszego salda.
Zmiana salda, zapis historii i zapis wyniku są zatwierdzane razem.

Po utracie odpowiedzi klient ponawia żądanie z tym samym ID i parametrami.
Nie powinien tworzyć nowego ID tylko z powodu timeoutu.
Odpowiedź dotyczy konkretnego zasilenia, a aktualne salda pobiera się
osobno przez GET /api/v1/wallet.

### GET /api/v1/rates/current

Zwraca ostatnią opublikowaną tabelę C NBP. Wymaga nagłówka
Authorization: Bearer <JWT>. Ostatnia publikacja może pochodzić
z wcześniejszego dnia; endpoint nie oznacza wyłącznie kursów dzisiejszych.

Przykład struktury odpowiedzi 200 (wartości ilustracyjne):

```json
{
  "source": "NBP",
  "table": "C",
  "table_number": "001/C/NBP/2026",
  "effective_date": "2026-01-02",
  "rates": [
    {"currency": "EUR", "bid": "4.1234", "ask": "4.2345"}
  ]
}
```

bid oznacza kurs kupna NBP, a ask kurs sprzedaży NBP, wyrażone w PLN
za jednostkę waluty. Odczyt kursów nie potwierdza wykonania wymiany.
Zasady ich zastosowania opisano poniżej dla POST /api/v1/wallet/exchanges.

### GET /api/v1/rates/history/{publication_date}

Zwraca tabelę C opublikowaną dokładnie w podanym dniu.
Przykład: GET /api/v1/rates/history/2026-01-02.
Format odpowiedzi i wymaganie autoryzacji są takie jak dla kursów aktualnych.

Data ma format YYYY-MM-DD. Obsługiwany zakres to 2002-01-02
do bieżącej daty w Europe/Warsaw. Poza zakresem zwracane jest
422 INVALID_RATE_DATE bez odpytywania NBP.
Niepoprawny format daty daje 422 VALIDATION_ERROR.
Brak publikacji w konkretnym dniu, np. wolnym od pracy,
nie powoduje zastąpienia jej tabelą z poprzedniego dnia.

### Błędy i granica integracji NBP

| HTTP | Kod | Znaczenie |
|---|---|---|
| 401 | INVALID_ACCESS_TOKEN | Brak poprawnego tokenu lub użytkownika |
| 404 | RATE_NOT_FOUND | NBP nie udostępnia żądanej publikacji |
| 422 | INVALID_RATE_DATE | Data poza obsługiwanym zakresem |
| 422 | VALIDATION_ERROR | Niepoprawny format parametru |
| 503 | NBP_UNAVAILABLE | Błąd sieci, timeout, błąd HTTP źródła lub niepoprawne dane |

Backend korzysta z https://api.nbp.pl/api/exchangerates/tables/c/
oraz wariantu z datą. Nie przekazuje tokenu użytkownika do NBP.
Dokumentacja źródła: [NBP Web API](https://api.nbp.pl/).

Klient HTTPX jest współdzielony w obrębie procesu aplikacji i zamykany
przy jej zatrzymaniu. Przekierowania nie są automatycznie śledzone.
Limit HTTPX wynosi 5 sekund dla poszczególnych faz oczekiwania
(połączenie, odczyt, zapis, pula), a nie bezwzględnie dla całego żądania.
Na tym etapie nie ma automatycznego retry ani cache backendu;
awaria nie jest zastępowana danymi demonstracyjnymi.

Odpowiedź NBP jest walidowana: tabela C, niepusta lista,
unikalne kody walut, dodatnie skończone kursy, bid <= ask
i zgodność daty dla zapytania historycznego.
Liczby JSON są parsowane bezpośrednio do Decimal i zwracane jako tekst.
Odczyt kursów nie zmienia sald, historii ani zapisanych wyników operacji.

### POST /api/v1/wallet/exchanges

Wymaga Authorization: Bearer <JWT>. Właściciel środków wynika z tokenu.
Obsługiwane są pary PLN–waluta z aktualnej tabeli C i odwrotnie.
Bezpośrednia wymiana dwóch walut obcych oraz wymiana waluty na nią samą
są odrzucane.

Żądanie kupna EUR za 100 PLN:

```json
{
  "operation_id": "550e8400-e29b-41d4-a716-446655440000",
  "source_currency": "PLN",
  "target_currency": "EUR",
  "source_amount": "100.00"
}
```

source_amount zawsze oznacza kwotę waluty źródłowej do wydania.
Kwota musi być dodatnia i skończona, mieścić się w NUMERIC(20,2)
oraz mieć najwyżej dwa istotne miejsca po przecinku.
Kody walut są normalizowane do wielkich liter po usunięciu skrajnych spacji.
Klient nie ustala kursu, wyniku ani właściciela; dodatkowe pola są odrzucane.

Reguły obliczeń z perspektywy użytkownika:

| Operacja | Kurs | Kwota docelowa |
|---|---|---|
| BUY: PLN → waluta | ask | source_amount / ask |
| SELL: waluta → PLN | bid | source_amount * bid |

Obliczenia korzystają z Decimal i lokalnej precyzji 60 cyfr.
Kwota docelowa jest zaokrąglana raz do 0,01 metodą ROUND_HALF_UP.
Stosowany kurs nie jest zaokrąglany do dwóch miejsc.
Nie dolicza się dodatkowej prowizji.

Przykład odpowiedzi 201 przy ask = 4,00 (wartości ilustracyjne):

```json
{
  "operation_id": "550e8400-e29b-41d4-a716-446655440000",
  "transaction_id": "27f15e8e-0bcc-4f20-a322-2b7fd486de05",
  "status": "SUCCEEDED",
  "type": "BUY",
  "source_currency": "PLN",
  "target_currency": "EUR",
  "source_amount": "100.00",
  "target_amount": "25.00",
  "applied_rate": "4.00",
  "rate_date": "2026-12-11",
  "completed_at": "2026-12-13T10:00:00Z"
}
```

Dla nowej wymiany backend pobiera ostatnią tabelę C NBP.
Data publikacji nie może być przyszła ani starsza niż 7 dni kalendarzowych
w Europe/Warsaw. Granica 7 dni jest dopuszczona, 8 dni jest odrzucane.
Kurs historyczny przekazany przez klienta nie może służyć do wykonania wymiany.

Pobranie kursów odbywa się po zamknięciu wstępnej transakcji odczytu,
przed blokadą użytkownika. Następnie backend blokuje jego wiersz,
ponownie sprawdza operation_id, weryfikuje środki i limit docelowego salda.
Wszystkie operacje finansowe korzystają z tej samej blokady użytkownika.
Brakujące saldo docelowe jest tworzone wyłącznie przy sukcesie.

Zmniejszenie salda źródłowego, zwiększenie docelowego, zapis transakcji
z niezmiennym kursem i datą oraz zapis odpowiedzi operacji mają jeden commit.
Błąd przed zatwierdzeniem wycofuje wszystkie te zmiany.

Powtórzenie operation_id z tym samym właścicielem i równoważnymi parametrami
zwraca zapisany HTTP status i odpowiedź, bez nowej wymiany i pobierania kursu.
Zmiana kwoty, kierunku lub waluty pod tym samym ID powoduje konflikt.
Przestrzeń identyfikatorów jest wspólna dla zasileń i wymian użytkownika:
nie można wykorzystać ID zasilenia do nowej wymiany.

| HTTP | Kod | Efekt |
|---|---|---|
| 401 | INVALID_ACCESS_TOKEN | Brak dostępu; brak wymiany |
| 409 | OPERATION_CONFLICT | ID wykorzystany z innymi parametrami; bez dodatkowej zmiany |
| 409 | INSUFFICIENT_FUNDS | Zapis odmowy; bez zmiany sald i historii |
| 409 | EXCHANGE_AMOUNT_TOO_SMALL | Wynik po zaokrągleniu jest zerowy; zapis odmowy |
| 409 | EXCHANGE_AMOUNT_LIMIT_EXCEEDED | Przeliczona kwota przekracza zakres; zapis odmowy |
| 409 | BALANCE_LIMIT_EXCEEDED | Saldo docelowe przekroczyłoby limit; zapis odmowy |
| 422 | UNSUPPORTED_CURRENCY | Waluta nie występuje w bieżącej tabeli C; zapis odmowy |
| 422 | VALIDATION_ERROR | Niepoprawny format żądania; brak zapisu operacji |
| 404 | RATE_NOT_FOUND | Brak publikacji NBP; bez nowej wymiany |
| 503 | NBP_UNAVAILABLE | Awaria, niepoprawne lub zbyt stare dane; bez nowej wymiany |

Odmowy biznesowe są trwałymi wynikami REJECTED. Ich powtórzenie nie zmienia
wyniku nawet po późniejszym zasileniu konta; nowa intencja wymaga nowego ID.
Techniczny błąd NBP nie jest zapisywany jako końcowa odmowa finansowa.
Jeśli równoległe żądanie zdążyło zakończyć tę samą operację podczas awarii
NBP, backend może odtworzyć już zapisany wynik zamiast zwracać błąd źródła.

Timeout lub utrata odpowiedzi nie oznacza anulowania.
Retry zachowuje ID i parametry, a aktualne salda pobiera się przez GET /api/v1/wallet.
Niejednoznaczny błąd podczas commit nie jest dowodem rollback:
wynik trzeba ustalić przez bezpieczne ponowienie z tym samym ID.

### GET /api/v1/wallet/history

Zwraca historię wykonanych zasileń, zakupów i sprzedaży zalogowanego
użytkownika. Wymaga Authorization: Bearer <JWT>.
Odmowy REJECTED nie są transakcjami i nie trafiają do tej listy;
ich wyniki pozostają w tabeli operations.

Parametry:

| Parametr | Domyślnie | Zakres |
|---|---|---|
| limit | 20 | 1–100 |
| offset | 0 | 0–2147483647 |

Przykład: GET /api/v1/wallet/history?limit=20&offset=0.
Właściciel pochodzi wyłącznie z tokenu. Dodatkowe parametry,
w tym user_id, są odrzucane z 422 VALIDATION_ERROR.
Brak poprawnego tokenu powoduje 401 INVALID_ACCESS_TOKEN.

Przykład struktury odpowiedzi 200:

```json
{
  "items": [
    {
      "transaction_id": "27f15e8e-0bcc-4f20-a322-2b7fd486de05",
      "operation_id": "550e8400-e29b-41d4-a716-446655440000",
      "type": "BUY",
      "status": "SUCCEEDED",
      "source_currency": "PLN",
      "target_currency": "EUR",
      "source_amount": "100.00",
      "target_amount": "25.00",
      "applied_rate": "4.0000000000",
      "rate_date": "2026-12-11",
      "executed_at": "2026-12-13T10:00:00Z"
    }
  ],
  "limit": 20,
  "offset": 0,
  "has_more": false,
  "next_offset": null
}
```

Kwoty i kurs są zwracane jako tekstowe wartości Decimal.
Dla DEPOSIT pola source_currency, source_amount, applied_rate i rate_date
są null, target_currency ma wartość PLN.
BUY i SELL zawierają oryginalnie zapisany kurs oraz datę jego publikacji.
Historia nie przelicza dawnych operacji po bieżących kursach i nie odpytuje NBP.

Sortowanie: executed_at malejąco, następnie transaction_id malejąco.
Drugie kryterium zapewnia jednoznaczną kolejność identycznych znaczników czasu.
Serwer odczytuje najwyżej limit + 1 rekordów, aby ustalić has_more.
next_offset wskazuje kolejną stronę lub jest null na końcu.
Pusta historia i offset poza końcem zwracają items: [], has_more: false
oraz next_offset: null. Odczyt nie zmienia danych finansowych.

Paginacja offsetowa nie zamraża historii pomiędzy osobnymi żądaniami.
Jeżeli między stronami pojawi się nowa transakcja, pozycje mogą się przesunąć;
aby odświeżyć widok, należy pobrać ponownie stronę z offset=0.

### GET /api/v1/operations/{operation_id}

Pozwala odtworzyć zatwierdzony wynik własnego zasilenia lub wymiany
po utracie odpowiedzi. Wymaga Authorization: Bearer <JWT>.
operation_id to UUID ustalony dla pierwotnego żądania, a nie transaction_id.
Właściciel jest ustalany wyłącznie na podstawie tokenu.

Przykład odpowiedzi 200 dla zakończonego zasilenia:

```json
{
  "operation_id": "550e8400-e29b-41d4-a716-446655440000",
  "type": "DEPOSIT",
  "status": "SUCCEEDED",
  "http_status": 201,
  "response_body": {
    "operation_id": "550e8400-e29b-41d4-a716-446655440000",
    "transaction_id": "27f15e8e-0bcc-4f20-a322-2b7fd486de05",
    "status": "SUCCEEDED",
    "currency": "PLN",
    "amount": "100.00",
    "completed_at": "2026-12-13T10:00:00Z"
  },
  "created_at": "2026-12-13T10:00:00Z",
  "completed_at": "2026-12-13T10:00:00Z",
  "error_code": null
}
```

HTTP 200 oznacza powodzenie odczytu wyniku, niekoniecznie powodzenie
operacji finansowej. Pole status przyjmuje SUCCEEDED lub REJECTED,
a http_status i response_body przechowują status oraz treść pierwotnej odpowiedzi.
Dla odmowy niewystarczających środków odczyt również zwraca HTTP 200,
ale status = REJECTED, http_status = 409 i error_code = INSUFFICIENT_FUNDS.

API nie ujawnia user_id ani request_fingerprint.
Nie odpytuje NBP, nie przelicza kursów, nie ponawia operacji finansowej
i nie zmienia sald, historii ani wyniku. Późniejsze operacje użytkownika
nie zmieniają wcześniej zapisanego response_body.

| HTTP odczytu | Kod | Znaczenie |
|---|---|---|
| 200 | — | Zwrócono zapisany wynik SUCCEEDED albo REJECTED |
| 401 | INVALID_ACCESS_TOKEN | Brak poprawnej autoryzacji |
| 404 | OPERATION_RESULT_NOT_FOUND | Brak widocznego zatwierdzonego wyniku dla użytkownika i ID |
| 422 | VALIDATION_ERROR | Identyfikator nie ma formatu UUID |

Obcy identyfikator i nieznany identyfikator zwracają taki sam 404.
Brak wyniku nie jest dowodem anulowania ani odrzucenia operacji:
oryginalne żądanie może nadal być przetwarzane lub czekać na commit.
Nie jest zapisywany ani zwracany osobny stan PENDING.
Odpowiedzi 200 i 404 mają nagłówek Cache-Control: no-store,
aby odczyt i przejściowy brak wyniku nie były utrwalane w cache HTTP.

Po odzyskaniu połączenia klient:

1. Zachowuje pierwotny operation_id i parametry.
2. Sprawdza wynik przez GET /api/v1/operations/{operation_id}.
3. Dla 200 rozstrzyga sukces lub odmowę na podstawie status i zapisanej odpowiedzi.
4. Dla 404 pozostawia wynik jako nieznany. Ewentualne ponowienie pierwotnego POST
   zachowuje to samo ID i parametry; nowego ID nie tworzy się wyłącznie z powodu timeoutu.
5. Odświeża portfel i historię z backendu; dane lokalne nie nadpisują sald serwera.

## 12. Aktualne ograniczenia

- Brak odświeżania i indywidualnego unieważniania tokenów.
  Token dostępu wygasa zgodnie z konfiguracją.
- Kontrola dostępu obejmuje własny profil, kursy, odczyt portfela, zasilenie i wymianę własnych środków.
- Historia udostępnia wykonane transakcje; wyniki odmów i sukcesów
  są dostępne osobno przez GET /api/v1/operations/{operation_id}.
- Brak cache backendu kursów, automatycznego retry i bezwzględnego
  limitu czasu całego zapytania NBP. Datę publikacji należy uwzględniać
  przy prezentacji aktualności danych.
- Ochrona przed duplikacją i odczyt wyniku obejmują zasilenia i wymiany.
  Brak widocznego wyniku nie rozstrzyga, czy żądanie jest nadal przetwarzane.
- Brak wcześniejszej rezerwacji kursu: nowa wymiana korzysta z kursu ustalonego
  przez serwer podczas obsługi żądania. Obsługiwane są wyłącznie pary z PLN.
- Modele i diagramy systemu docelowego wykraczają poza gotowy kod.
- Zgodność pola login i reguł walidacji z klientem mobilnym
  wymaga uzgodnienia z osobą odpowiedzialną za frontend.
