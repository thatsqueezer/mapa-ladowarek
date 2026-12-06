# Fixtures — dane testowe

Wszystkie testy działają offline na tych plikach (PLAN §8 pkt 3). Żaden plik nie zawiera sekretów ani adresów z kluczem EIPA.

| Katalog / plik | Co zawiera | Kto tworzy |
|---|---|---|
| `eipa/real-sample/` | przycięty prawdziwy wycinek EIPA (56 baz) | właściciel, F0 (workflow `eipa-snapshot.yml`) |
| `eipa/synthetic/` | 6 plików EIPA w **dokładnie** tym samym formacie co `real-sample` + generator | WP1 |
| `eipa/perf/` | generator dużego zbioru EIPA do testów wydajności (wynik nie jest commitowany) | WP1 |
| `site-data/` | poprawne wyjścia importera dla `eipa/synthetic/` (`stations`, `dynamic`, `meta`, `network_stats`, `quality`) — kontrakt dla frontendu (WP5) | WP1 |
| `pricing-cases.json` | wspólne przypadki testowe silnika cen (PLAN §5): wejście + oczekiwany wynik | WP1, WP4 |

## `eipa/synthetic/` i `site-data/`

Oba zestawy generuje jeden deterministyczny skrypt:

```sh
make fixtures          # = python3 fixtures/eipa/synthetic/generate.py
make fixtures-check    # sprawdza, czy pliki w repozytorium są aktualne (robi to też make test)
```

Model danych jest w kodzie generatora (`POOLS`, `OPERATORS`). Site-data to wynik **importera** (`importer.main.run_full`, WP2) dla plików syntetycznych, z użyciem `data/networks.json` i `data/adhoc_interpretation.json` i ze stałym czasem importu — jedno źródło prawdy (D-032). **Po zmianie importera albo tych dwóch plików uruchom `make fixtures`** i zacommituj wynik. Reguły transformacji: [importer/README.md](../importer/README.md), `docs/DECISIONS.md` D-016, D-017, D-027, D-028.

Co jest w danych syntetycznych (33 bazy, 50 punktów; po imporcie 30 lokalizacji i 45 punktów na mapie):
- sieci GreenWay (operatorzy 5, 1834, 1850 — w tym stacja partnerska i stacja > 200 m od bazy jako osobna Feature), Power Dot (233), Orlen (44) oraz kilkunastu innych operatorów bez sieci;
- punkty AC+DC na jednym punkcie, punkty bez ceny (`prices: []`), bez obiektu `status`, cena `null`;
- historia cen: godzinowa (49 wpisów) i w stylu Tesli (38 wpisów, wiele identycznych na jeden `ts`), ceny Qwello z różnych lat (kWh 2026, minuty 2024);
- warianty: dzień/noc, dwie ceny kWh bez opisu (Power Dot), „AC”/„DC”, „CHEAP/FAST mode”;
- warunki w `literal`: postojowa Power Dot, EKOEN (zł/h po zakończeniu sesji; też nierozpoznany literał z dwiema opłatami), „Energia … + Czas …”, okna z limitem, opłata startowa, minimalna kwota sesji;
- ceny podejrzane: 0,00 zł, 12,30 zł, 163,00 zł, ceny z 2023–2024 r.;
- do odfiltrowania: stacja gazowa (G) i wodorowa (H), stacja zawieszona (`suspended`), punkty bez złącza, wpis `dynamic` bez punktu;
- teksty z HTML (`<img src=x onerror=alert(1)>` w nazwie, HTML we wskazówkach dojazdu, nazwie operatora i `literal`) — frontend ma je pokazać jako tekst;
- współrzędne poza Polską (Wiedeń) i zamienione (lat ↔ lon).

## `eipa/perf/`

```sh
make perf-fixtures                                        # ~6 100 baz / ~15 300 punktów → fixtures/eipa/perf/out/
python3 fixtures/eipa/perf/generate.py --pools 500 --out /tmp/eipa-perf --seed 1
```

Proporcje jak w prawdziwym pobraniu (`docs/eipa-snapshot/report.json`): 513 operatorów, ~1% stacji G/H, ~10% punktów bez ceny, dwie ceny, historie (do 7 657 wpisów na punkt). Katalog `out/` jest w `.gitignore` — **nie commituj wygenerowanych plików**. Zbiór `perf` dla frontendu (WP5) powstaje przez uruchomienie importera (WP2) na `out/`: `make perf` → `fixtures/eipa/perf/out/site-data/` (z pomiarem czasu i rozmiarów).

## `pricing-cases.json`

Konwencje (pola wejścia, kody `reason`/`warnings`, model sesji, wzory break-even) są opisane w samym pliku, w `conventions`. Sekcja `shared` to zamrożona kopia sieci, interpretacji ad hoc i taryf (przykłady z WP1 + taryfy testowe `test-*`), niezależna od późniejszych zmian w `data/`. Każdy przypadek ma pole `calc` z ręcznym wyliczeniem; test `importer/tests/test_pricing_cases.py` sprawdza wszystkie wyniki implementacją referencyjną `tools/pricing_reference.py` (pełna precyzja, tolerancja 1e-9). Testy JS (WP4) mają używać tego samego pliku.

Przypadek z `"data_valid": false` celowo zawiera niepoprawne dane (remis specyficzności) i sprawdza tylko zachowanie obronne silnika.
