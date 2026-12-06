# Mapa cen ładowarek EV w Polsce

Mapa publicznych ładowarek do samochodów elektrycznych w Polsce, która pokazuje, ile kierowca zapłaci na danej ładowarce w zależności od posiadanych abonamentów, pakietów i aplikacji, a nie tylko w cenie „ad hoc”. Lokalizacje, złącza i ceny ad hoc pochodzą z EIPA (UDT) i są odświeżane automatycznie raz na dobę. Ceny pakietowe wylicza przeglądarka na podstawie ręcznie weryfikowanych taryf. Strona podpowiada też, od jakiego miesięcznego zużycia abonament się opłaca.

**Stan:** szkielet repozytorium (WP0), kontrakty danych (WP1: schematy, walidacja, fixtures, przypadki testowe silnika cen), importer EIPA (WP2, opis: [importer/README.md](importer/README.md)), silnik cen (WP4), pierwsze taryfy (WP8) i frontend mapy (WP5, opis: [web/README.md](web/README.md)). Pełny plan, kontrakty danych i pakiety pracy: [docs/PLAN.md](docs/PLAN.md).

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
- walidację `data/*.json`, `fixtures/site-data/*.json` i `fixtures/pricing-cases.json`: JSON Schema (`tools/check_schemas.py`, wymaga `jsonschema` z `requirements-dev.txt`; bez niego krok jest pomijany z komunikatem) oraz reguły ponad schemat (`python3 -m importer.validate data/`).

Walidacja samych danych ręcznych: `python3 -m importer.validate data/` (kod wyjścia ≠ 0 przy błędach). Opis fixtures i generatorów: [fixtures/README.md](fixtures/README.md).

Te same testy uruchamia CI (`.github/workflows/ci.yml`) przy każdym pull requeście i pushu do `main`.

## Struktura katalogów

```
README.md, Makefile, .editorconfig, requirements-dev.txt
docs/           plan, recenzja, dziennik decyzji, dostęp do EIPA, instrukcja taryf
schemas/        JSON Schema kontraktów danych (WP1)
tools/          narzędzia CI/testów: check_schemas.py, pricing_reference.py (WP1)
data/           dane utrzymywane ręcznie przez PR: sieci, taryfy, interpretacja ad hoc (WP1, WP8)
importer/       importer EIPA w Pythonie, tylko biblioteka standardowa (WP2)
fixtures/       dane testowe: wycinek EIPA, dane syntetyczne, przykładowe wyjścia (F0, WP1)
web/            frontend: HTML/CSS/JS bez kroku budowania, silnik cen, testy Node (WP4, WP5)
web/vendor/     skopiowane biblioteki (Leaflet 1.9.4, Leaflet.markercluster 1.5.3) z licencjami i SHA256SUMS (WP5)
site/           budowana strona (make site), poza gitem
.github/workflows/ci.yml   testy w CI
```

Kolejne workflowy powstaną w późniejszych pakietach: `publish.yml` i `keepalive.yml` (WP6, import dobowy i publikacja na GitHub Pages) oraz `stale-tariffs.yml` (WP7, przypomnienia o nieświeżych taryfach).

## Dokumentacja

- [docs/PLAN.md](docs/PLAN.md): plan projektu, jedyne źródło prawdy
- [docs/DECISIONS.md](docs/DECISIONS.md): dziennik decyzji
- [docs/EIPA_ACCESS.md](docs/EIPA_ACCESS.md): dostęp do danych EIPA (bez sekretów)
- [docs/TARIFFS_HOWTO.md](docs/TARIFFS_HOWTO.md): jak dodać i zweryfikować taryfę (uzupełniane w WP8)

Klucz dostępu do EIPA nigdy nie trafia do repozytorium. Przechowuje się go wyłącznie jako sekret `EIPA_HASH`.
