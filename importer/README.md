# Importer EIPA (WP2)

Importer pobiera dane z EIPA (UDT) i tworzy pliki strony `site/data/*.json` zgodne z kontraktami z [PLAN.md](../docs/PLAN.md) §4.2–4.3 i schematami `schemas/*.schema.json`. W runtime korzysta wyłącznie z biblioteki standardowej Pythona 3.12.

| Moduł | Rola |
|---|---|
| `eipa_client.py` | pobieranie plików EIPA (klucz z `EIPA_HASH`, limity, ponowienia, maskowanie adresów) |
| `transform.py` | EIPA → `stations.json`, `dynamic.json`, `meta.json`, `network_stats.json` |
| `quality.py` | blokady jakości, kontrola niezmienników kontraktu, `quality.json` |
| `adhoc.py` | cena bieżąca i reguły `literal` (§4.5; wspólne z walidatorem) |
| `validate.py` | walidacja danych ręcznych `data/*.json` (WP1) |
| `list_operators.py` | operatorzy EIPA wg liczby punktów, z oznaczeniem zmapowanych (WP3) |
| `main.py` | CLI |
| `config.py` | progi jakości, limity, zakresy sensowności |

## Uruchomienie

```sh
# na fixtures (bez sieci)
python3 -m importer.main --out /tmp/site-data --fixtures fixtures/eipa/real-sample

# prawdziwe pobranie (tylko z runnera GitHub Actions; klucz wyłącznie w zmiennej środowiskowej)
EIPA_HASH=… python3 -m importer.main --out site/data --previous-dir previous/data --save-raw eipa_raw

# tylko ceny i statusy (MVP+, WP6b): stations.json z poprzedniej publikacji
EIPA_HASH=… python3 -m importer.main --out site/data --previous-dir previous/data --only dynamic
```

| Opcja | Znaczenie |
|---|---|
| `--out DIR` | katalog wyjściowy (wymagane) |
| `--fixtures DIR` | czytaj pliki EIPA (`dictionary.json`, `operator.json`, …) z katalogu zamiast pobierać |
| `--previous-dir DIR` | poprzednia publikacja (`stations.json`, `dynamic.json`, `meta.json`, `quality.json`) — porównanie jakości; wymagane z `--only dynamic` |
| `--only dynamic` / `--all` | tylko plik `dynamic` / pełny import (domyślnie) |
| `--force-publish` | zapisz wszystkie pliki i zakończ kodem 0 mimo blokad (`quality.json`: `force_publish: true`, `ok: false`) |
| `--data-dir DIR` | katalog z `networks.json` i `adhoc_interpretation.json` (domyślnie `data/`); importer sprawdza je walidatorem przed startem |
| `--save-raw DIR` | zapisz pobrane pliki EIPA (bez klucza) — do diagnostyki i `list_operators.py` |
| `--generated-at UTC` | stały znacznik czasu importu (testy, `make fixtures`) |
| `--pretty` | JSON z wcięciami (domyślnie zwarty — mniejsze pliki) |

**Kody wyjścia:** `0` — OK, zapisano 5 plików; `1` — blokada jakości, zapisano **tylko** `quality.json` (nie publikować); `2` — błąd użycia, plików wejściowych albo danych ręcznych; `3` — błąd pobierania EIPA; `4` — blokada limitu EIPA (nie ponawiać w tej godzinie). Przy kodach 2–4 nic nie jest zapisywane. Pliki są zapisywane atomowo (plik tymczasowy + `rename`).

Cele `make`: `make test` (wszystkie testy), `make fixtures` (regeneracja `fixtures/site-data/` **importerem**), `make perf` (zbiór wydajnościowy + import do `fixtures/eipa/perf/out/site-data/`, poza gitem — to też zbiór `perf` dla frontendu), `make import-sample` (import `real-sample` + sprawdzenie schematów).

## Klient EIPA (`eipa_client.py`)

- Adres `https://eipa.udt.gov.pl/reader/export-data/{resource}/{EIPA_HASH}`; klucz tylko ze zmiennej `EIPA_HASH` (dozwolone znaki `A–Z a–z 0–9 _ -`). W logach i wyjątkach adres ma postać `…/export-data/point/***`, a klucz jest dodatkowo wycinany z każdego komunikatu.
- Kolejność pełnego importu: `dictionary`, `operator`, `pool`, `station`, `point`, `dynamic` (5 pobrań statycznych z limitu 10/h + 1 dynamiczne z 240/h).
- Pliki statyczne: jedna próba, bez ponowień, i najwyżej jedno pobranie każdego pliku na uruchomienie (nieudana próba też się liczy). Plik `dynamic`: najwyżej 2 ponowienia (po 15 s i 60 s) po błędach przejściowych — błąd sieci/timeout, HTTP 5xx, ucięty JSON.
- **Blokada limitu** (format odpowiedzi EIPA nieznany — EIPA_ACCESS.md „DO UZUPEŁNIENIA”): HTTP 429 albo odpowiedź błędu / nie-JSON / JSON bez `data`, której treść zawiera „limit”, „przekrocz…”, „too many requests”, „zablokowan…”, „blokad…” ⇒ `EipaRateLimitError`, bez ponowień, kod wyjścia 4, nic nie jest publikowane. Inne HTTP 4xx (np. 404 przy złym kluczu) ⇒ kod 3 bez ponowień.
- Timeout gniazda 120 s; odpowiedź > 200 MB = błąd. Brak kompresji w EIPA, ale `gzip`/`deflate` są obsługiwane, gdyby się pojawiły. Kształt: `dictionary` bez opakowania `data` (słowniki), pozostałe `{"data": [...], "generated": …}`.
- Testy klienta podmieniają transport (`transport(url, timeout)`) i nie łączą się z siecią (`importer/tests/test_eipa_client.py`).

## Reguły transformacji

**Filtry.** Tylko stacje `type == "E"`. Stacje zawieszone (`suspended: true`) są pomijane (ostrzeżenie `suspended_stations`). Punkty bez złączy są pomijane (`filtered.points_without_electric_connector` i ostrzeżenie `points_without_connectors` z operatorami; w `real-sample` dotyczy to 47 z 48 punktów Tesli — sprawa otwarta, D-028). Rekordy `dynamic` punktów nieistniejących w `point.json` = `filtered.orphans`. Baza bez poprawnych współrzędnych jest pomijana (ostrzeżenie).

**Feature.** Jedna Feature na bazę (`kind: "pool"`, współrzędne bazy). Stacja, której własne współrzędne są dalej niż 200 m od bazy, staje się osobną Feature (`kind: "station"`, `id` = id stacji, `pool_id` = id bazy). Kolejność: baza, potem jej odległe stacje, w kolejności plików EIPA.

**Prąd złącza** (korekta D-016, zob. `docs/DECISIONS.md`, wpis WP2):
1. Złącza fizycznie jednoprądowe decydują same: DC — CCS2 (29), CCS1 (30), CHAdeMO (11), GB/T DC (32), IEC 309 DC (35), MCS (36); AC — gniazdo Type 2 (10), Type 1 (19, 20), Type 3 (18, 23), domowe (1–9, 12–14), IEC 309 1f/3f (21, 22), NEMA (24), GB/T AC (31).
2. Pozostałe (Type 2 z kablem 17, Tesla 25, inne): jeśli `charging_solutions[].mode` punktu (słownik `charging_mode`, nazwa zawiera „AC”/„DC”) wskazuje dokładnie jeden prąd — ten prąd.
3. W przeciwnym razie (oba prądy albo brak `charging_solutions`): moc > 43 kW = DC, inaczej AC (Type 2 AC ma najwyżej 43 kW; Supercharger V2 ma kabel Type 2 i 150 kW).

Złącze jednoprądowe sprzeczne z `charging_solutions` (np. gniazdo Type 2 w punkcie z samym `Mode4-DC`) zostaje przy prądzie z typu złącza i jest liczone w ostrzeżeniu `connector_current_conflict`. Typ złącza (`CCS2`, `Type2`, …) — mapowanie z D-016, nieznane = `Other`.

**Pola lokalizacji.** `operator_name` = `pool.operator_name` (nadpisanie w EIPA), inaczej `operator.name`. `network_id` wg `data/networks.json` (najpierw `eipa_operator_ids`, potem wzorce nazwy operatora). `address` = „ulica numer[dodatek], kod miasto”. `province` z `station.location` pierwszej stacji Feature. `opening_hours` kopiowane z `operating_hours` (EIPA podaje „23:59” — bez zmian; „7:00” → „07:00”, sekundy obcinane, błędne wpisy pomijane); pusta lista = brak danych. `closed_until` zawsze `null` (`closing_hours` puste w całym wycinku, format nieznany — niepuste dają ostrzeżenie `closing_hours_present`). Teksty są przycinane do limitów schematu (nazwa 500, inne 2000, `literal` 500 znaków) i nigdy nie są interpretowane jako HTML.

**Ceny (`dynamic.json`).** Wpisy z ceną `null`/niepoprawną/ujemną (`filtered.prices_null`) i jednostkami innymi niż `kWh`/`min`/`null` (`filtered.prices_other_unit`) są odrzucane przed wyborem ceny bieżącej. Cena bieżąca i `lit_rule`/`params` wg `data/adhoc_interpretation.json` przez `importer/adhoc.py` (§4.5); usunięta historia = `filtered.prices_history_dropped`. Ceny jako liczby (`"2,50"` też), czasy w UTC (`…Z`). Brak rekordu `dynamic` ⇒ `adhoc: []` i status `null`; `status` spoza {0, 1} ⇒ cały status `null`.

**`suspect`.** Lokalizacja: współrzędne poza 49,0–54,9 N / 14,1–24,2 E (także zamienione). Cena: `ts` starszy niż 365 dni od `generated` pliku `dynamic`; kWh poza 0,5–6 zł, min poza 0–3 zł — zakres nie dotyczy wpisów z efektem `session_fee`, `min_session_cost`, `ignore`.

**`network_stats.json`.** Dla każdej sieci z `networks.json` i prądu: mediana jednoznacznej, niepodejrzanej ceny energii ad hoc z EIPA (po `literal_rules` i `kwh_variants`, bez `adhoc_override`) — ta sama semantyka co `tools/pricing_reference.resolve_eipa_adhoc` (test zgodności na wszystkich fixtures).

**`meta.json`.** `stations_generated_at`/`dynamic_generated_at` = czas importu (UTC); `eipa_generated` = pola `generated` plików EIPA bez zmian. Przy `--only dynamic` dane stacji i ich `eipa_generated` pochodzą z poprzedniej publikacji.

## Jakość (`quality.py`)

Blokady (kod 1, publikacja wstrzymana, chyba że `--force-publish`):

| Kod | Warunek |
|---|---|
| `schema_invariant` | wynik łamie kluczowy niezmiennik kontraktu (sprawdzenie na bibliotece standardowej, niżej) |
| `no_features` | brak jakiejkolwiek lokalizacji |
| `features_drop` | liczba lokalizacji (Feature) spadła o > `QUALITY_MAX_DROP_PCT` % (domyślnie 10) względem `--previous-dir` |
| `status_share_drop` | udział punktów ze statusem spadł o > `QUALITY_MAX_STATUS_DROP_PP` pp (domyślnie 20) |

Progi można nadpisać zmiennymi środowiskowymi o tych nazwach. Brak `--previous-dir` (albo `stations.json` w nim) = ostrzeżenie `no_previous` bez blokady.

**Zgodność ze schematem w runtime (decyzja koordynatora, D-029).** `jsonschema` nie jest zależnością runtime, więc importer sprawdza na bibliotece standardowej kluczowe niezmienniki wszystkich plików wyjściowych (`quality.check_invariants`): wymagane i nadmiarowe pola, typy, zakresy (współrzędne, ceny ≥ 0, statusy 0/1/null, godziny `HH:MM`, czasy UTC, słownik typów złącza), spójność `currents`/`max_power_kw` ze złączami, unikalność Feature i punktów, punkty `dynamic.json` ⇔ `stations.json`, istnienie `network_id` i `lit_rule`. Naruszenie = blokada `schema_invariant`. Pełna walidacja JSON Schema (`python3 tools/check_schemas.py --require --site-data site/data`) to **osobny krok workflow publikacji (WP6)** przed deployem; w CI te same schematy sprawdzają testy na `synthetic` i `real-sample`.

Ostrzeżenia (bez blokady): `no_previous`, `no_previous_status`, `suspended_stations`, `points_without_connectors` (z operatorami — w `real-sample` 47 punktów Tesli, D-028), `closing_hours_present`, `connector_current_conflict`, `pools_without_coordinates`, `opening_hours_invalid`, `invalid_records`, `texts_truncated`, `force_publish`.

`quality.json` (D-018): liczności, odfiltrowane rekordy, podejrzane lokalizacje i ceny, udziały procentowe, porównanie z poprzednią publikacją, blokady/ostrzeżenia, 30 największych niezmapowanych operatorów (wg punktów na mapie).

## `--only dynamic`

Pobiera tylko plik `dynamic`; `stations.json` kopiuje z `--previous-dir` i liczy na jego podstawie `dynamic.json`, `network_stats.json`, `quality.json` i `meta.json` (`stations_generated_at` bez zmian). `filtered.non_electric_stations` i `points_without_electric_connector` są przepisywane z poprzedniego `quality.json`; `orphans` liczy wtedy rekordy `dynamic` punktów spoza mapy. Pełny import wymusza workflow (WP6b), gdy `meta.stations_generated_at` jest starsze niż 24 h.

## Lista operatorów (`list_operators.py`)

```sh
python3 -m importer.list_operators --eipa-dir eipa_raw [--format text|csv|json] [--limit 30] [--unmapped-only] [--all]
```

Liczy punkty tak jak importer (te same filtry), więc wynik zgadza się z `quality.json`. Kolumny: pozycja, id operatora, punkty, bazy, `network_id` (puste = niezmapowany), nazwa. Wejście: pliki zapisane przez `--save-raw` (prawdziwe dane da się pobrać tylko w Actions). Wynik CSV można zacommitować dla WP3.

## Wydajność (2026-12-06, Python 3.13, `make perf`)

Zbiór `perf` (6 100 baz, 7 474 stacji, 15 353 punktów, `dynamic` EIPA 7,4 MB z historiami do 7 657 wpisów): import **≈ 1,1 s**. Wynik: 6 026 lokalizacji, 15 160 punktów; `stations.json` 6,66 MB (gzip 0,34 MB), `dynamic.json` 3,22 MB (gzip 0,10 MB), pozostałe < 5 kB. `dynamic.json` < 5 MB — podział niepotrzebny (propozycja na przyszłość: D-031). Test `PerformanceTest` pilnuje progu 60 s i 5 MB.

## Checklista pierwszego prawdziwego uruchomienia

1. [ ] Sekret `EIPA_HASH` ustawiony w repozytorium; workflow (WP6) przekazuje go tylko do kroku importu (`env: EIPA_HASH: ${{ secrets.EIPA_HASH }}`).
2. [ ] W ostatniej godzinie nie było pobrań plików statycznych (np. `eipa-snapshot.yml`, ręczne próby) — pełny import zużywa 5 z 10 pobrań/h; nie uruchamiać dwóch importów pod rząd.
3. [ ] Pierwsze uruchomienie ręczne (`workflow_dispatch`) z `--save-raw eipa_raw` i artefaktem z surowymi plikami (krótka retencja, np. 7 dni); bez `--previous-dir` — oczekiwane ostrzeżenie `no_previous`.
4. [ ] Log: brak klucza (adresy wyłącznie w postaci `…/export-data/<zasób>/***`), sześć wierszy „EIPA: pobrano …”, kod wyjścia 0.
5. [ ] Przy kodzie 4 (blokada limitu): nie ponawiać w tej godzinie; z logu przepisać status i treść odpowiedzi do `docs/EIPA_ACCESS.md` („Odpowiedź przy przekroczeniu limitu”) i w razie potrzeby poprawić wykrywanie w `eipa_client.py`.
6. [ ] `quality.json`: liczby zbliżone do F0 (`docs/eipa-snapshot/report.json`: ~6 000 baz, ~15 000 punktów, ~99% ze statusem); przejrzeć ostrzeżenia — zwłaszcza `points_without_connectors` (ile lokalizacji Tesli i innych operatorów znika z mapy — D-028), `closing_hours_present` (pojawił się format `closing_hours` → uzupełnić `closed_until`), `connector_current_conflict` (ile złączy i których operatorów), `suspended_stations`, `texts_truncated`.
7. [ ] Pełna walidacja: `python3 tools/check_schemas.py --require --site-data site/data` oraz `python3 -m importer.validate data/ --site-data site/data` — bez błędów.
8. [ ] Rozmiary `stations.json` i `dynamic.json` (oczekiwane ok. 5–7 MB i 3–4 MB bez kompresji); `dynamic.json` > 5 MB ⇒ wrócić do D-031. Czas importu z logu.
9. [ ] `python3 -m importer.list_operators --eipa-dir eipa_raw --format csv --limit 60` → materiał do WP3 (mapowanie 30 największych operatorów).
10. [ ] Kontrola wyrywkowa 3–5 lokalizacji z mapy z danymi EIPA: Tesla (prąd złączy Type 2 150 kW = DC), Power Dot (AC+DC na jednym punkcie, opłata postojowa w `lit_rule`), GreenWay partnerski (1850), stacja > 200 m od bazy.
11. [ ] Ceny `suspect` (`quality.json` → `suspect.prices`) — przejrzeć największych operatorów; rozważyć reguły w `data/adhoc_interpretation.json` (WP8) albo `adhoc_override`.
12. [ ] Po drugim uruchomieniu (z `--previous-dir` z opublikowanej strony): `quality.previous` wypełnione, brak fałszywych blokad; w razie potrzeby skalibrować progi w `config.py` / zmiennych środowiskowych.

## Testy

`make test` uruchamia m.in. `importer/tests/test_eipa_client.py` (klient bez sieci), `test_transform.py` (zgodność z `fixtures/site-data`, reguły na `real-sample`, zgodność `network_stats` z implementacją referencyjną), `test_quality.py` (niezmienniki, blokady, `--force-publish`), `test_main.py` (CLI, `--only dynamic`, `list_operators`, wydajność na pełnym zbiorze `perf`). `fixtures/site-data/` jest generowane importerem (`make fixtures`) — po zmianie importera lub `data/networks.json`/`data/adhoc_interpretation.json` trzeba je odświeżyć i zacommitować.
