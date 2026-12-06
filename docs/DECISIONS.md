# Dziennik decyzji

Format wpisu: numer, data, decyzja, powód. Wpisy oznaczone **do potwierdzenia** czekają na akceptację właściciela (zob. [PLAN.md](PLAN.md) §8 pkt 8).

## D-001 · 2026-12-06 · WP0 · Przypięcie akcji GitHub do SHA

**Decyzja:** w `ci.yml` używamy najnowszych wydań akcji, przypiętych do pełnych SHA commitów:

| Akcja | Wersja | SHA commitu |
|---|---|---|
| `actions/checkout` | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `actions/setup-python` | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |
| `actions/setup-node` | v7.2.0 | `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` |

**Powód:** PLAN §8 pkt 7. Każdy SHA sprawdzono dwoma źródłami (2026-12-06). Pierwszym było `git ls-remote` na `https://github.com/actions/<akcja>.git`. To są tagi lekkie, więc SHA tagu jest SHA commitu. Drugim były strony wydań na github.com (`/releases`, `/releases/tag/v7.2.0`), gdzie skrócone SHA się zgadzają. Wersja w komentarzu przy `uses:` ułatwia aktualizację. Aktualizacje SHA robimy osobnymi PR-ami.

## D-002 · 2026-12-06 · WP0 · Utwardzenie kroków CI

**Decyzja:** `actions/checkout` z `persist-credentials: false`, `actions/setup-node` z `package-manager-cache: false`, `timeout-minutes: 10` dla joba, `permissions: contents: read` na poziomie workflow.

**Powód:** CI nie wykonuje `git push`, więc token nie musi zostawać w `.git/config`. Projekt nie ma zależności npm, więc cache menedżera pakietów jest zbędny i nie powinien się włączać automatycznie. Limit czasu chroni przed zawieszonym jobem.

## D-003 · 2026-12-06 · WP0 · `node --test` z wzorcem glob

**Decyzja:** `make test` uruchamia `node --test 'web/tests/**/*.test.js'`. Pliki testów JS nazywamy `*.test.js`.

**Powód:** w Node 22 argumenty `node --test` są plikami lub wzorcami glob, a nie katalogami. Wywołanie `node --test web/tests/` kończy się błędem `Cannot find module '…/web/tests'`, co sprawdzono lokalnie na Node 22.23.

## D-004 · 2026-12-06 · WP0 · Walidacja `data/*.json` w WP0 tylko składniowa

**Decyzja:** cel `make validate-data` sprawdza jedynie, czy każdy plik `data/*.json` jest poprawnym JSON-em (`python3 -m json.tool`). Pełną walidację schematami i regułami (`importer/validate.py`) wprowadza WP1. Na razie w `data/` nie ma plików JSON, bo przykładowe dane tworzy WP1, więc krok przechodzi z komunikatem.

**Powód:** zakres WP0. Nie tworzymy danych ani schematów, które są przedmiotem kontraktów WP1.

## D-005 · 2026-12-06 · WP0 · `requirements-dev.txt` bez hashy i nieinstalowany w CI

**Decyzja:** plik zawiera tylko `jsonschema==4.26.0` (najnowsza wersja na PyPI wg strony projektu, 2026-12-06). CI w WP0 go nie instaluje. WP1 dodaje hashe `--hash=sha256:…` dla `jsonschema` i wszystkich zależności przechodnich, a także krok `pip install --require-hashes -r requirements-dev.txt`.

**Powód:** PLAN §3 wymaga przypięcia z hashami. Instalowanie bez hashy byłoby słabsze niż nieinstalowanie, a w WP0 nic z pakietu nie korzysta. Lokalnie nie da się pobrać pakietów, więc hashy nie można było wyliczyć. **Do potwierdzenia w WP1:** wersja i komplet zależności przechodnich.

## D-006 · 2026-12-06 · WP0 · Uruchamianie testów Pythona

**Decyzja:** dla każdego z katalogów `importer/` i `radar/`, jeśli ma podkatalog `tests/`, `make test` uruchamia `python3 -m unittest discover -s <katalog>/tests -t .`. `importer/` jest pakietem (`__init__.py`), co pozwala też na `python -m importer.main` (PLAN §6 WP2). Katalog `tests/` bez żadnego testu powoduje błąd, bo unittest kończy się wtedy kodem 5. To zamierzone. Katalog `radar/` nie powstaje (WP12, F5).

**Powód:** jedna komenda testów (PLAN §3), import modułów z korzenia repozytorium.

## D-007 · 2026-12-06 · WP0 · Content Security Policy w `web/index.html`

**Decyzja:**
`default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' https://tile.openstreetmap.org; connect-src 'self'; base-uri 'none'; form-action 'none'`.
Test w `web/tests/skeleton.test.js` pilnuje, żeby CSP nie zawierała źródeł `unsafe-*` i żeby strona nie ładowała zewnętrznych skryptów ani stylów.

**Powód:** PLAN §6 WP0. `default-src 'none'` blokuje wszystko, co nie jest jawnie dozwolone. Domena kafelków OSM obowiązuje tylko na czas developmentu: po wyborze dostawcy produkcyjnego (PLAN §9 pkt 5) trzeba zmienić `img-src` razem z `web/config.js`.

Uwagi dla późniejszych WP:
- `frame-ancestors` nie działa w `<meta>`, tylko w nagłówku HTTP, a GitHub Pages nie pozwala ustawiać nagłówków. Ochronę przed osadzaniem w ramce warto odnotować w WP11.
- WP5 musi sprawdzić Leaflet i markercluster z `style-src 'self'` bez `'unsafe-inline'`. Style ustawiane przez JS (CSSOM) są dozwolone, a atrybuty `style` w HTML nie są. Każde poluzowanie CSP wymaga wpisu w tym dzienniku.

## D-008 · 2026-12-06 · WP0 · Puste katalogi i pominięte pliki

**Decyzja:** katalogi bez treści utrzymujemy plikami `.gitkeep`: `schemas/`, `data/`, `fixtures/eipa/{real-sample,synthetic,perf}/`, `fixtures/site-data/`, `web/vendor/`. W WP0 nie powstają pliki należące do późniejszych pakietów:
- `schemas/*.json`, `data/networks.json`, `data/adhoc_interpretation.json`, `data/tariffs.json`, `fixtures/pricing-cases.json`, `fixtures/eipa/synthetic|perf/*`, `fixtures/site-data/*`: WP1 (oraz WP8 dla danych taryf);
- `fixtures/eipa/real-sample/*`: właściciel w F0;
- `web/vendor/*` (Leaflet, markercluster): WP5;
- `.github/workflows/publish.yml`, `keepalive.yml`: WP6; `stale-tariffs.yml`: WP7.

**Powód:** zakres WP0 to szkielet. Treść tych plików jest przedmiotem kontraktów lub decyzji innych WP.

## D-009 · 2026-12-06 · WP0 · `web/package.json`

**Decyzja:** `{"private": true, "type": "module"}`, bez zależności i skryptów.

**Powód:** `"type": "module"` wynika z PLAN §3. `"private": true` blokuje przypadkową publikację w npm i niczego nie zmienia w działaniu.

## D-010 · 2026-12-06 · WP0 · Wersje środowisk

**Decyzja:** CI używa Pythona 3.12 (wersja runtime z PLAN §2) i Node 22. Lokalnie szkielet sprawdzono na Pythonie 3.13 i Node 22.23. Kod musi działać na obu wersjach Pythona.

**Powód:** PLAN §2 i §6 WP0.

## D-011 · 2026-12-06 · WP0 · Pliki deweloperskie w `web/` (do potwierdzenia w WP6)

**Decyzja (do potwierdzenia):** `web/` zawiera też `package.json` i `tests/`. Budując `site/` (WP6), warto je pominąć, żeby nie publikować plików deweloperskich.

**Powód:** PLAN §3 umieszcza testy i `package.json` w `web/`, a PLAN §6 WP6 buduje `site/` z `web/`.
