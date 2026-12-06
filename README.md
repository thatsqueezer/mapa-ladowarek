# Mapa cen ładowarek EV w Polsce

Mapa publicznych ładowarek do samochodów elektrycznych w Polsce, która pokazuje, ile kierowca zapłaci na danej ładowarce w zależności od posiadanych abonamentów, pakietów i aplikacji, a nie tylko w cenie „ad hoc”. Lokalizacje, złącza i ceny ad hoc pochodzą z EIPA (UDT) i są odświeżane automatycznie raz na dobę. Ceny pakietowe wylicza przeglądarka na podstawie ręcznie weryfikowanych taryf. Strona podpowiada też, od jakiego miesięcznego zużycia abonament się opłaca.

**Stan:** szkielet repozytorium (WP0), kontrakty danych (WP1: schematy, walidacja, fixtures, przypadki testowe silnika cen), importer EIPA (WP2, opis: [importer/README.md](importer/README.md)), silnik cen (WP4), pierwsze taryfy (WP8), frontend mapy (WP5, opis: [web/README.md](web/README.md)) i publikacja na GitHub Pages z importem dobowym (WP6, sekcja [Publikacja](#publikacja)). Pełny plan, kontrakty danych i pakiety pracy: [docs/PLAN.md](docs/PLAN.md).

## Uruchomienie lokalne

Wymagania: Python 3.12+ i Node.js 22. Nie trzeba niczego instalować (`pip`/`npm` nie są potrzebne).

Podgląd mapy na danych testowych:

```sh
make site      # składa site/ = web/ + data/*.json + wynik importera na fixtures/eipa/synthetic
make serve     # serwer na http://127.0.0.1:8000/
```

`make site SITE_FIXTURES=fixtures/eipa/real-sample` pokazuje przycięty prawdziwy wycinek EIPA, a `make site-perf` duży zbiór wydajnościowy. Układ katalogu `site/`, moduły frontendu i konfigurację kafelków opisuje [web/README.md](web/README.md). Sam katalog `web/` nie działa jako strona, bo brakuje w nim danych.

## Testy

```sh
make test
```

Jedna komenda uruchamia:

- testy Pythona (`python3 -m unittest discover`) dla `importer/` (oraz `radar/`, jeśli kiedyś powstanie),
- testy JavaScript (`node --test` dla plików `web/tests/**/*.test.js`),
- testy skryptów publikacji i workflowów (`tools/tests/`, WP6): przypięcie akcji do SHA, sekret tylko w kroku importu, `permissions`, obsługa kodów wyjścia importera, budowa `site/` na fixtures ze sprawdzeniem schematów (parsowanie YAML wymaga `PyYAML` z `requirements-dev.txt`; bez niego te testy są pomijane),
- walidację `data/*.json`, `fixtures/site-data/*.json` i `fixtures/pricing-cases.json`: JSON Schema (`tools/check_schemas.py`, wymaga `jsonschema` z `requirements-dev.txt`; bez niego krok jest pomijany z komunikatem) oraz reguły ponad schemat (`python3 -m importer.validate data/`).

Walidacja samych danych ręcznych: `python3 -m importer.validate data/` (kod wyjścia ≠ 0 przy błędach). Opis fixtures i generatorów: [fixtures/README.md](fixtures/README.md).

Te same testy uruchamia CI (`.github/workflows/ci.yml`) przy każdym pull requeście i pushu do `main`, z `REQUIRE_JSONSCHEMA=1` (brak narzędzi z `requirements-dev.txt` jest wtedy błędem, a nie pominięciem).

`make site-check` buduje `site/` na fixtures i sprawdza go tak samo jak workflow publikacji (JSON Schema + reguły).

## Publikacja

Stronę publikuje workflow [`.github/workflows/publish.yml`](.github/workflows/publish.yml) na GitHub Pages. Dane generowane nie trafiają do repozytorium.

**Kiedy:** codziennie o 02:17 UTC (cron `17 2 * * *`; GitHub bywa opóźniony nawet o kilkadziesiąt minut) oraz ręcznie: **Actions → Publish → Run workflow**.

**Co robi** (job `build`, potem `deploy`, na końcu `issue`):

1. Składa `site/` = `web/` bez plików deweloperskich + `data/*.json` (`tools/build_site.sh`, ten sam skrypt co `make site`).
2. Pobiera poprzednią publikację (`stations.json`, `dynamic.json`, `meta.json`, `quality.json`) z opublikowanej strony do `previous/` (`tools/fetch_previous.py`). Brak plików (404) oznacza pierwszą publikację i nie jest błędem. Inny błąd zatrzymuje przebieg, bo bez poprzedniej publikacji nie działa kontrola spadku liczby lokalizacji. Adres strony to `https://<właściciel>.github.io/<repozytorium>/`; dla własnej domeny ustaw zmienną repozytorium `PAGES_URL` (Settings → Secrets and variables → Actions → Variables).
3. Uruchamia importer (`tools/publish_import.sh` → `python3 -m importer.main --all --out site/data --previous-dir previous`). Sekret `EIPA_HASH` jest dostępny **tylko w tym kroku**.
4. Instaluje `requirements-dev.txt` i sprawdza `site/data` pełnymi schematami JSON (`tools/check_schemas.py --require`) oraz regułami (`python3 -m importer.validate`).
5. Przygotowuje artefakt Pages, a job `deploy` go wdraża (`actions/deploy-pages`, środowisko `github-pages`).
6. Job `issue` otwiera albo uzupełnia komentarzem issue **„Import nieudany”** (etykieta `import`), gdy coś się nie udało, i zamyka je automatycznie po udanej publikacji.

Każdy błąd oznacza **brak wdrożenia**: strona dalej pokazuje ostatnią dobrą wersję. Podsumowanie przebiegu (etap błędu, liczby z `quality.json`) jest w zakładce Summary przebiegu i w treści issue.

**Wymuszenie publikacji:** Actions → Publish → Run workflow → zaznacz `force_publish`. Importer zapisuje wtedy wszystkie pliki mimo blokad jakości, `quality.json` ma `force_publish: true`, a strona pokazuje baner. Używaj tylko wtedy, gdy zmiana wskazana przez blokadę jest prawdziwa, a nie błędem importu (np. EIPA naprawdę usunęło wiele stacji). Nie uruchamiaj pełnego importu częściej niż raz na godzinę: limit EIPA to 10 pobrań plików statycznych na godzinę (zakładamy: łącznie), a pełny import zużywa 5.

**Co oznaczają issues (etykieta `import`):**

| Issue (etap w treści) | Przyczyna | Co zrobić |
|---|---|---|
| „Import nieudany”: blokada jakości (kod 1) | liczba lokalizacji spadła o > 10% albo udział statusów o > 20 pp, brak lokalizacji, niezgodność z kontraktem | przejrzeć `quality.json` w issue/logu; jeśli zmiana jest prawdziwa — `force_publish` |
| „Import nieudany”: kod 2 | błąd w `data/*.json` albo zmiana formatu EIPA | `python3 -m importer.validate data/`, log kroku importu |
| „Import nieudany”: kod 3 | błąd pobierania EIPA (sieć, 5xx, zły klucz → 404) | zwykle poczekać na kolejny przebieg; przy 404 sprawdzić sekret `EIPA_HASH` |
| „Import nieudany”: kod 4 | blokada limitu EIPA | **nie uruchamiać ponownie w tej godzinie**; sprawdzić, czy nie było innych pobrań; odpowiedź EIPA opisać w `docs/EIPA_ACCESS.md` |
| „Import nieudany”: walidacja albo wdrożenie | wynik nie przeszedł JSON Schema albo nie udało się wdrożenie Pages | log kroku; przy wdrożeniu: Settings → Pages |
| „Nieświeże dane na stronie” | `meta.stations_generated_at` opublikowanej strony starsze niż 48 h | sprawdzić przebiegi Publish i issue „Import nieudany” |

Kolejne błędy dopisują komentarze do jednego otwartego issue (bez duplikatów). Etykietę `import` workflow tworzy sam.

**Keepalive i świeżość** ([`.github/workflows/keepalive.yml`](.github/workflows/keepalive.yml)): codziennie o 14:43 UTC sprawdza wiek danych na stronie (issue „Nieświeże dane na stronie”, zamykane, gdy dane są znowu świeże), a 1. dnia miesiąca wywołuje API „enable workflow” dla `publish.yml` i `keepalive.yml`, bo w publicznym repozytorium GitHub wyłącza harmonogramy po 60 dniach bez aktywności (D-043). Skutek uboczny: ręcznie wyłączony `publish.yml` zostanie włączony ponownie, więc aby wstrzymać publikację na dłużej, wyłącz oba workflowy.

**Statusy co ~15 min (WP6b, MVP+) — przygotowane, wyłączone.** `publish.yml` obsługuje już tryb `--only dynamic` (pobiera tylko plik `dynamic`, limit 240/h; `stations.json` bierze z poprzedniej publikacji). Gdy poprzednich stacji brak albo są starsze niż 24 h, przebieg sam robi pełny import. Ręcznie: Run workflow → `mode: dynamic`. Aby włączyć harmonogram:

1. W `publish.yml` odkomentuj linię `# - cron: "7-59/15 * * * *"` w sekcji `schedule` (pełny import zostaje o 02:17; każdy inny harmonogram oznacza tryb `dynamic`).
2. Zaktualizuj test `test_wp6b_schedule_prepared_but_disabled` w `tools/tests/test_workflows.py` (ma pilnować, że harmonogram jest włączony) i opisz zmianę w `docs/DECISIONS.md`.
3. Po scaleniu obserwuj zużycie minut Actions i kolejkę `eipa-download`. Przy długiej awarii EIPA każdy przebieg dopisze komentarz do issue — w razie potrzeby wyłącz harmonogram.

Szczegóły i uzasadnienia: `docs/DECISIONS.md` D-038–D-047.

## Struktura katalogów

```
README.md, Makefile, .editorconfig, requirements-dev.txt
docs/           plan, recenzja, dziennik decyzji, dostęp do EIPA, instrukcja taryf
schemas/        JSON Schema kontraktów danych (WP1)
tools/          narzędzia CI/testów: check_schemas.py, pricing_reference.py (WP1); skrypty publikacji: build_site.sh, fetch_previous.py, publish_import.sh, publish_report.py, gh_issue.py, check_freshness.py (WP6)
data/           dane utrzymywane ręcznie przez PR: sieci, taryfy, interpretacja ad hoc (WP1, WP8)
importer/       importer EIPA w Pythonie, tylko biblioteka standardowa (WP2)
fixtures/       dane testowe: wycinek EIPA, dane syntetyczne, przykładowe wyjścia (F0, WP1)
web/            frontend: HTML/CSS/JS bez kroku budowania, silnik cen, testy Node (WP4, WP5)
web/vendor/     skopiowane biblioteki (Leaflet 1.9.4, Leaflet.markercluster 1.5.3) z licencjami i SHA256SUMS (WP5)
site/           budowana strona (make site), poza gitem
.github/workflows/ci.yml            testy w CI
.github/workflows/publish.yml       import dobowy i publikacja na GitHub Pages (WP6)
.github/workflows/keepalive.yml     świeżość danych na stronie i keepalive harmonogramów (WP6)
.github/workflows/eipa-snapshot.yml jednorazowe pobranie EIPA (F0)
```

Kolejny workflow powstanie w WP7: `stale-tariffs.yml` (przypomnienia o nieświeżych taryfach).

## Dokumentacja

- [docs/PLAN.md](docs/PLAN.md): plan projektu, jedyne źródło prawdy
- [docs/DECISIONS.md](docs/DECISIONS.md): dziennik decyzji
- [docs/EIPA_ACCESS.md](docs/EIPA_ACCESS.md): dostęp do danych EIPA (bez sekretów)
- [docs/TARIFFS_HOWTO.md](docs/TARIFFS_HOWTO.md): jak dodać i zweryfikować taryfę (uzupełniane w WP8)

Klucz dostępu do EIPA nigdy nie trafia do repozytorium. Przechowuje się go wyłącznie jako sekret `EIPA_HASH`.
