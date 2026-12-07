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

## D-012 · 2026-12-06 · WP1 · Kontrakt §4.5 w wersji 2 (zmiana kontraktu)

**Decyzja:** `data/adhoc_interpretation.json` dostaje `version: 2` i cztery sekcje: `current_price` (wybór ceny bieżącej z historii, z wyjątkami per sieć/operator), `literal_rules` (dopasowanie `literal` wyrażeniem regularnym z osobnym polem `flags`, wynik zapisywany w `dynamic.json` jako `lit_rule` + `params`), `rules` (dotychczasowa interpretacja opłat minutowych, teraz z `id` i opcjonalnym `operator_ids`) oraz `kwh_variants` (strategia dla kilku cen kWh; domyślnie zakres, `lower_ac_higher_dc` tylko jako jawna opcja z ostrzeżeniem). Każda reguła ma zakres `network_id` (`"*"` = każda sieć, także brak sieci) + `operator_ids`. Każda reguła `literal_rules` musi mieć przykłady, które walidator sprawdza. Opis w PLAN §4.5.

**Powód:** prawdziwe dane (docs/EIPA_ACCESS.md, `report.json`) pokazały, że wersja 1 nie wystarcza:
- historia w `prices[]` (do 7657 wpisów, Tesla wiele identycznych wpisów na jeden `ts`) — trzeba ją usunąć w importerze, inaczej `dynamic.json` jest ogromny, a silnik nie wie, która cena obowiązuje;
- Qwello: cena kWh z 2026 r., opłaty minutowe z 2024 r. — wybór najnowszej grupy dla całego punktu zgubiłby opłaty, stąd tryb `latest_group_per_unit` per operator;
- warunki zapisane w `literal` ceny kWh (Power Dot „0.50 zł/min (naliczany po 75 min)”, EKOEN „60.00 zł/h parkowania (naliczane od 15 min po zakończenia sesji)”, „Energia 2,00 zł/kWh + Czas 0,08 zł/min”), okna z limitem („20:00-8:00 max. 16.20 zł”), opłata startowa, minimalna kwota sesji, dzień/noc, „AC”/„DC”, „CHEAP/FAST mode”;
- dwie ceny kWh bez opisu (Power Dot 2.15 / 2.72) — zgadywanie AC/DC tylko jako jawna, oznaczona opcja.

Wyrażenia regularne wykonuje tylko Python (PLAN §4.4 tak samo traktuje wzorce nazw operatorów): składnia `re` i JS różni się, a przeglądarka nie powinna wykonywać wzorców z plików ręcznych. Silnik dostaje gotowe `lit_rule`/`params` i stosuje `effect` deklaratywnie. Konsekwencja: zmiana `literal_rules` zaczyna działać po kolejnym imporcie (raz na dobę), a importer musi czytać `data/adhoc_interpretation.json`.

**Do potwierdzenia (WP2, WP4, WP8):** jednostka wpisów „Opłata startowa” i „Minimalna kwota sesji” w pełnych danych (reguły przyjmują `kWh`, `min` i `null`); literał EKOEN z dwiema opłatami w jednym tekście celowo zostaje nieinterpretowany (jedna reguła = jeden efekt).

## D-013 · 2026-12-06 · WP1 · Uzupełnienia §4.2, §4.3 i §5 (zmiana kontraktu)

**Decyzja:**
- §4.2: Feature dostaje `pool_id` (dla `kind: "station"` inaczej nie da się dopasować `match.pool_ids`) i `suspect` (flaga współrzędnych z kontroli WP2 — wcześniej nie było gdzie jej zapisać); `connectors[].type` ze stałego słownika (D-016).
- §4.3: `price` liczbą, `unit` może być `null`, pusty `literal` ⇒ `null`, opcjonalne `lit_rule`/`params` (D-012); `adhoc` bez historii.
- §5: `priceForPoint` dostaje złącze w opcji `connector` (reguły §4.6 wybierane są dla trójki punkt–prąd–złącze, a sygnatura z v0.3 go nie miała) i zwraca `min_session_cost` (minimalna kwota sesji z EIPA). Kody `reason`/`warnings`, kolejność opłat, model sesji i wzory break-even są zapisane w `fixtures/pricing-cases.json` → `conventions`.

**Powód:** bez tych pól kontrakty §4.6 i §5 były niewykonalne albo niejednoznaczne na prawdziwych danych. Zmiany są addytywne (nowe pola i opcje), nic nie zostało usunięte.

## D-014 · 2026-12-06 · WP1 · Styl schematów JSON

**Decyzja:** jeden samodzielny plik na kontrakt (`schemas/<nazwa>.schema.json`, draft 2020-12, bez odwołań między plikami); `additionalProperties: false` wszędzie (nowe pole = świadoma zmiana kontraktu); pola z PLAN są wymagane, a brak wartości zapisujemy jawnym `null`. Wyjątki dla rozmiaru `dynamic.json`: `lit_rule`/`params` pomijane, gdy nie ma dopasowania. Daty i czasy mają `pattern` oprócz `format`, bo `jsonschema` bez dodatków nie sprawdza `format: date-time`. Typy zależne od pola rozwiązane przez `if/then` (`energy.type`, `effect.type`, `kind` taryfy, `as` reguły, `status` null, `ok` raportu jakości). Reguły, których schemat nie wyrazi (unikalność, odwołania, cykle, konflikty), sprawdza `importer/validate.py`.

**Powód:** prostota i czytelne komunikaty błędów; ścisłe kontrakty łatwiej utrzymać między WP2, WP4 i WP5.

## D-015 · 2026-12-06 · WP1 · Przykładowe mapowanie sieci (do potwierdzenia w WP3)

**Decyzja (do potwierdzenia):** `data/networks.json` (PRZYKŁAD): GreenWay = operatorzy EIPA **5, 1834, 1850** (real-sample zawiera też stary identyfikator 5 „GWPL”, nie tylko 1834 i 1850), stacje własne = 5 i 1834; 1850 traktujemy jako partnerskie, bo jego bazy mają w nazwie „(P)” i w `operator_name` partnera (np. „(Volvo Euroservice)”). Power Dot = 233 („Power Dot Poland Sp. z o.o.”). Orlen Charge = 44 („ORLEN S.A.”), wzorzec nazwy zakotwiczony tak, by nie łapał „myORLEN sp. z o.o.” (id 12, m.in. stacje CNG). Walidator wymaga, by `own_operator_ids` ⊆ `eipa_operator_ids`.

**Powód:** sprawdzone w `fixtures/eipa/real-sample/operator.json` i `pool.json`; ostateczne mapowanie należy do WP3.

## D-016 · 2026-12-06 · WP1 · Słownik typów złącza i prąd złącza (propozycja dla WP2, do potwierdzenia)

**Decyzja (do potwierdzenia):** `connectors[].type` w `stations.json` ma wartości: `CCS2` (EIPA `IEC-62196-T2-COMBO`, id 29), `CCS1` (30), `CHAdeMO` (11), `Type2` (10, 17), `Type1` (19, 20), `Tesla` (25), `Domestic` (1–9, 12–14), `IEC309` (21, 22, 35), `MCS` (36), `Other` (pozostałe). Te same nazwy w `match.connector_types` taryf. Prąd złącza w generatorze site-data: gdy `charging_solutions` punktu wskazują jeden prąd — ten prąd; gdy dwa — po typie złącza (CCS/CHAdeMO/IEC-309-DC/MCS = DC, reszta AC); gdy `charging_solutions` jest puste (tak jest u Tesli w real-sample) — po typie złącza, a `Type2` o mocy > 43 kW = DC (Supercharger V2 z kablem Type 2, np. punkt 317312: złącza 17 o mocy 150 kW).

**Powód:** PLAN §4.2 wymaga prądu z `charging_mode`, ale `charging_solutions` nie są powiązane ze złączami i bywają puste. WP2 musi tę regułę potwierdzić na pełnych danych i opisać w README importera.

## D-017 · 2026-12-06 · WP1 · Reguły transformacji użyte w fixtures/site-data (propozycje dla WP2, do potwierdzenia)

**Decyzja (do potwierdzenia):** generator `fixtures/eipa/synthetic/generate.py` tworzy site-data tak:
- ceny `null` i jednostki inne niż `kWh`/`min`/`null` odrzucane **przed** wyborem ceny bieżącej (liczone w `quality.json` → `filtered`);
- `suspect` ceny: `ts` starszy niż 365 dni od `generated` pliku `dynamic` EIPA; zakres 0,5–6 zł dla kWh i 0–3 zł dla min sprawdzany tylko dla wpisów, które są ceną energii lub opłatą (nie dla wpisów z efektem `session_fee`, `min_session_cost`, `ignore` — np. „Minimalna kwota sesji” ma `price` 0.00);
- `suspect` lokalizacji: współrzędne poza 49,0–54,9 N / 14,1–24,2 E (także zamienione);
- `operator_name` = `pool.operator_name`, jeśli jest (nadpisanie z EIPA, np. partner GreenWay), inaczej `operator.name`;
- `opening_hours` kopiowane bez zmian (EIPA podaje „23:59”, schemat dopuszcza też „24:00”); pusta lista = brak danych;
- `closed_until` zawsze `null` — w real-sample `closing_hours` jest zawsze puste, format nieznany;
- stacja `suspended: true` zostaje na mapie (kontrakt nie ma pola na zawieszenie — do decyzji w WP2);
- `address` = „ulica numer, kod miasto”; `province` z `station.location`.

**Powód:** te szczegóły nie są opisane w PLAN; site-data musiała je jakoś rozstrzygnąć, a WP2 powinien je potwierdzić albo zmienić (wtedy `make fixtures`).

## D-018 · 2026-12-06 · WP1 · Struktura `network_stats.json` i `quality.json`

**Decyzja:** `network_stats.json`: `{generated_at, networks: {<id>: {AC|DC: {median_per_kwh, n_points, n_points_total}}}}`. Próbka = punkt sieci z jedną jednoznaczną, niepodejrzaną ceną energii ad hoc z EIPA dla danego prądu (po `literal_rules` i `kwh_variants`; bez `adhoc_override`, bo mediana opisuje dane EIPA). `quality.json`: `ok`, `force_publish`, `counts`, `filtered`, `suspect`, `shares_pct` (% punktów z ceną, ze statusem, zmapowanych; % zmapowanych operatorów), `previous` (porównanie z poprzednią publikacją albo `null`), `blockers`/`warnings` jako `{code, message}`, `unmapped_operators_top` (≤ 30). Schemat wymusza `ok = (blockers == [])`.

**Powód:** PLAN §5 i §6 WP2 wymieniają zawartość, ale nie format.

## D-019 · 2026-12-06 · WP1 · Semantyka silnika w pricing-cases (do potwierdzenia w WP4)

**Decyzja (do potwierdzenia):** zapisana w `fixtures/pricing-cases.json` → `conventions` i w `tools/pricing_reference.py` (implementacja referencyjna, tylko testy). Najważniejsze:
- model sesji: `minutes` = czas od podłączenia do odjazdu = czas ładowania, więc opłaty z `clock: charging_end` dają 0; okna `free_windows` liczone w czasie lokalnym od `start_local`; zaokrąglenie do `increment_min` w górę, potem `cap_pln`;
- `sessionCost` = `null`, gdy cena jest zakresem (UI może policzyć koszt dla krańców zakresu);
- remis specyficzności (dane niepoprawne) → pierwsza reguła w kolejności pliku + ostrzeżenie `rule_specificity_tie`;
- `adhoc_override` zastępuje cenę bazową ad hoc także dla `same_as_adhoc`/`percent_of_adhoc`/`adhoc_plus`; taryfa `adhoc_override` nie jest osobną pozycją w rankingu;
- `percent_of_tariff`: cena = cena taryfy bazowej dla tego samego punktu, prądu i złącza × (1 + value/100); opłaty i `session_fee` z własnej reguły;
- break-even liczony tylko z ceny energii; `included_kwh` i `discount_cap_kwh` naraz są odrzucane przez walidator; dla mediany sieci abonament liczony na „punkcie wirtualnym” (stacja własna, bez puli, złącza i mocy);
- ważność taryfy (`valid_from`/`valid_to`, włącznie) sprawdzana dla daty lokalnej Europe/Warsaw chwili `now`.

**Powód:** PLAN §5 nie rozstrzyga tych szczegółów, a przypadki testowe muszą mieć jednoznaczne wyniki. Wyniki 55 przypadków policzono ręcznie (pole `calc`) i sprawdzono skryptem (test `importer/tests/test_pricing_cases.py`).

## D-020 · 2026-12-06 · WP1 · `requirements-dev.txt` bez hashy, instalacja `--no-deps`

**Decyzja:** przypinamy pełny zestaw zależności `jsonschema==4.26.0` (attrs 26.1.0, jsonschema-specifications 2025.9.1, referencing 0.37.0, rpds-py 2026.6.3, typing-extensions 4.16.0 dla Pythona < 3.13 — wersje zweryfikowane lokalnie), **bez** `--hash`. CI instaluje `pip install --no-deps --only-binary=:all: -r requirements-dev.txt` i uruchamia `make test` z `REQUIRE_JSONSCHEMA=1` (brak pakietu = błąd, nie pominięcie). Lokalnie bez `jsonschema` krok schematów i testy schematów są pomijane z komunikatem.

**Powód:** środowisko WP1 nie ma dostępu do pypi.org, więc hashy plików wheel nie dało się ustalić wiarygodnie (D-005 przewidywał ich dodanie). `--require-hashes` wymaga hashy wszystkich pakietów, w tym `rpds-py` (wheel zależny od platformy). `--no-deps` gwarantuje, że nic nieprzypiętego nie zostanie doinstalowane, a `--only-binary` — że nic nie jest budowane ze źródeł. **Otwarte:** dodać hashe (np. `pip-compile --generate-hashes` z dostępem do PyPI) i przejść na `--require-hashes`.

## D-021 · 2026-12-06 · WP1 · Zasady `importer/validate.py` ponad PLAN

**Decyzja:** oprócz reguł z PLAN §6 WP1 walidator odrzuca: `own_operator_ids` spoza `eipa_operator_ids`; ten sam wzorzec nazwy w dwóch sieciach; operatora z `--operators`, którego nazwa pasuje do wzorców dwóch sieci (a jego id nie jest przypisane); flagi wpisane w wzorzec (`(?i)`); `base_tariff` = `adhoc` lub taryfa `adhoc_override`; taryfę `adhoc_override` z ceną zależną od ad hoc; dwie taryfy `adhoc_override` mogące dotyczyć tego samego punktu; `monthly_fee` ≠ 0 dla `payg`/`adhoc_override`; pusty przedział mocy; okno o zerowej długości; `to_min` ≤ `from_min`; `included_kwh` + `discount_cap_kwh` naraz; id taryfy `adhoc`. Wpisy `verified_by = "PRZYKŁAD"` dają ostrzeżenie (z `--strict` — błąd; przed publikacją prawdziwych danych warto go użyć). Opcje `--site-data` (spójność wyników importera) i `--pricing-cases` (dane osadzone w przypadkach testowych).

**Powód:** każdy z tych błędów prowadzi do cichego złego wyniku silnika albo importera.

## D-022 · 2026-12-06 · WP1 · Organizacja fixtures

**Decyzja:**
- `fixtures/eipa/synthetic/*.json` i `fixtures/site-data/*.json` są generowane jednym skryptem `fixtures/eipa/synthetic/generate.py` (deterministycznym) z modelu w kodzie oraz `data/networks.json` i `data/adhoc_interpretation.json`. Test sprawdza, że pliki są aktualne (`--check`); po zmianie tych dwóch plików danych (np. w WP8) trzeba uruchomić `make fixtures`.
- `fixtures/eipa/perf/generate.py` tworzy ~6 100 baz / ~15 300 punktów do `fixtures/eipa/perf/out/` (w `.gitignore`), liczby jak w `report.json` (PLAN §6 WP1 podaje ~8 tys. / ~14 tys. — przyjęto liczby z prawdziwego pobrania).
- `fixtures/pricing-cases.json` ma własną, zamrożoną kopię sieci, interpretacji i taryf (`shared`) + taryfy testowe, żeby zmiany danych w WP8 nie zmieniały oczekiwanych wyników. Ta sama kopia jest bazą dla celowo zepsutych przykładów w `importer/tests/invalid/`.

**Powód:** spójność fixtures z kontraktem bez ręcznego utrzymywania kilku kopii.

## D-023 · 2026-12-06 · Potwierdzenie D-019 i korekty semantyki silnika (WP4)

**Decyzja:** WP4 potwierdza semantykę z D-019 (55 pierwotnych przypadków `fixtures/pricing-cases.json` bez zmian oczekiwanych wyników) z czterema korektami, wprowadzonymi jednocześnie w `tools/pricing_reference.py` i `web/pricing.js`:

1. **`free_windows` a zmiana czasu.** Implementacja referencyjna liczyła okna na „gołym” czasie lokalnym (start + minuty jako godzina na zegarze), więc w noc zmiany czasu myliła się o godzinę. Teraz minuty sesji to czas rzeczywisty, a okna (godziny lokalne Europe/Warsaw) są zamieniane na chwile w czasie z uwzględnieniem DST: okno 22:00–08:00 trwa w marcu 9 h, w październiku 11 h. Godzina lokalna, która nie istnieje (wiosną 02:00–03:00), dostaje przesunięcie sprzed zmiany, a godzina podwójna (jesienią 02:00–03:00) oznacza pierwsze wystąpienie. To ta sama reguła co `zoneinfo` z `fold=0` w Pythonie. Nowe przypadki: `dst-spring-forward-window`, `dst-fall-back-window`.
2. **Cykl `percent_of_tariff` albo brak taryfy bazowej** (dane niepoprawne, `validate.py` je odrzuca). Wcześniej był wyjątek, teraz taryfa jest niedostępna z `reason: "base_tariff_unavailable"` i `rule_id` swojej reguły. Silnik w przeglądarce nie może wywrócić całej mapy przez jeden błędny wpis. Nowy przypadek: `percent-of-tariff-cycle` (`data_valid: false`).
3. **Break-even dla mediany sieci z baseline innym niż `adhoc`.** Implementacja referencyjna ignorowała `baseline_id` i zawsze porównywała z medianą ad hoc, więc np. „MAX vs STANDARD” dawało wynik „MAX vs ad hoc”. Teraz baseline `adhoc` = mediana (bez zmian), a inna taryfa jest liczona na tym samym punkcie wirtualnym co abonament. Nowy przypadek: `break-even-network-median-vs-tariff`.
4. **Opłata czasowa bez stawki** (efekt `time_fee` na wpisie kWh bez `params.per_min`, co `validate.py` odrzuca) jest traktowana jak opłata nieinterpretowana (`reason: "adhoc_time_fee_uninterpreted"`), a nie jako błąd albo `NaN`.

Opis w `conventions` (`session_cost`, `break_even`, `tariffs`) zaktualizowany. `pricing_reference.py` dostał CLI (`python3 tools/pricing_reference.py < partia.json`), z którego korzysta test zgodności JS↔Python (`web/tests/pricing-parity.test.js`).

**Powód:** PLAN §4.0 wymaga okien w czasie Europe/Warsaw z uwzględnieniem DST. PLAN §5 każe chronić rekurencję przed cyklem. Break-even ma porównywać abonament z wybranym baseline. Pierwotne przypadki tych sytuacji nie obejmowały, dlatego ich wyniki się nie zmieniły.

## D-024 · 2026-12-06 · API silnika cen i rozstrzygnięcia niejednoznaczności (WP4, do potwierdzenia)

**Decyzja (do potwierdzenia):** `web/pricing.js` realizuje sygnatury z PLAN §5 z tymi doprecyzowaniami (opis i przykład: `web/README.md`):

- **Punkt:** `point` to obiekt `{pool_id, network_id, operator_id, currents, connectors}` łączący właściwości Feature i punkt z `stations.json` (pomocnik `pointContext`). Sam punkt z §4.2 nie ma `pool_id`, sieci ani operatora.
- **Opcje ponad §5:** `networksById` (bez niego nie da się sprawdzić `own_stations_only`) i `connector` (D-013). `tariffsById` może być `Map` albo obiektem i musi zawierać **wszystkie** taryfy, bo służy do znalezienia `adhoc_override` i taryf bazowych. `tariff`/`subscription`/`baseline` mogą być obiektem albo `id`. `"adhoc"` oznacza taryfę syntetyczną.
- **Czas:** `now` jest wymagany: ISO 8601 ze strefą, `Date` albo milisekundy. Brak `now` albo czas bez strefy daje `TypeError`, bo silnik nigdy nie czyta zegara. `sessionCost` wymaga liczby `minutes` (czas z kWh liczy osobno `estimateMinutes`). `start_local` albo `start` (chwila UTC) jest wymagany tylko przy opłacie z `free_windows`. Bez nich `sessionCost` rzuca błąd zamiast cicho pominąć okna.
- **`estimateMinutes`:** brak mocy auta oznacza, że liczy się tylko moc złącza.
- **Świeżość:** nie jest częścią wyniku `priceForPoint`, bo dotyczy taryfy, a nie ceny na punkcie, a wynik `priceForPoint` ma zostać zgodny z implementacją referencyjną. Odpowiada za nią osobna funkcja `tariffFreshness(tariff, now)`. Wiek liczony jest w dniach od `verified_at` do lokalnej daty `now`. `stale` oznacza > 45 dni (ostrzeżenie), `outdated` oznacza > 90 dni (cena szara). W `rankTariffs` taryfa `outdated` ma `rankable: false` i trafia za taryfy z aktualną weryfikacją. Taryfa `adhoc` nie ma daty weryfikacji (`freshness: null`).
- **`rankTariffs`:** lista obejmuje taryfę `adhoc`, ale nie obejmuje taryf `adhoc_override` (D-019). Zawiera też taryfy niedostępne (na końcu, z `reason`), żeby UI mogło wyjaśnić brak ceny.
  - Taryfa `adhoc` ma zawsze `mine: true`, bo każdy może zapłacić ad hoc.
  - Domyślne złącze to najmocniejsze złącze danego prądu. Domyślny start sesji to `now`.
  - Bez `minutes` czas jest liczony z kWh (`carPowerKw`: liczba albo `{AC, DC}`).
  - Zakres ceny daje `cost_range`, liczone z krańców zakresu. W sortowaniu liczy się **dolny kraniec** zakresu (do potwierdzenia: alternatywą jest górny kraniec, czyli wariant ostrożny).
  - Przy równym koszcie najpierw idą taryfy użytkownika, potem kolejność wejścia.
- **Zaokrąglenia:** silnik zwraca pełną precyzję. `roundPln` (2 miejsca, połówki od zera) służy tylko do wyświetlania.
- **Wydajność:** wynik ceny bazowej ad hoc i taryf jest zapamiętywany w obrębie jednego wywołania. Przesunięcia strefy są w pamięci podręcznej w 15-minutowych przedziałach, bo zmiany czasu wypadają o pełnych godzinach UTC. `rankTariffs` dla 15 000 punktów × 10 taryf trwa ok. 110–125 ms (Node 22, mediana z 3 przebiegów).

**Powód:** PLAN §5 podaje sygnatury bez kształtu argumentów, a wymienione opcje są potrzebne do spełnienia §4.6 (stacje własne, złącze). PLAN §8 pkt 8 każe w takich miejscach wybrać najprostszy wariant zgodny z kontraktem.

## D-025 · 2026-12-06 · Operatorzy GreenWay i Orlen w EIPA — ciąg dalszy D-015 (WP8)

**Decyzja (do potwierdzenia przez właściciela w WP3):** mapowanie z D-015 zostaje bez zmian. GreenWay: **1834** (kod EIPA `PL-GWN`, 1958 punktów) = stacje własne; **1850** (kod `PL-GWP`, 523 punkty) = stacje partnerskie — nazwy baz kończą się „(P)”, a `operator_name` bazy wskazuje partnera („GreenWay Polska Sp. z o.o. (Volvo Euroservice)”, „… (VW Rzepecki)”), co odpowiada oznaczeniu „stacje partnerskie (P)” w cenniku GreenWay od 01.05.2026 (plany abonamentowe działają tylko na stacjach własnych — art. 3.2; na stacjach (P) cena wg stawek partnera). Ceny ad hoc w EIPA też się różnią: 1834 — AC 2,06 / DC 3,25 (jak „Jednorazowe” w cenniku: 2,05 / 3,25), 1850 — AC 1,90 / DC 2,99. **5** (kod `PL-7R5`, short_name GWPL) = stary identyfikator, bazy z 2019 r. z `operator_name` „… (GreenWay PL)”, w real-sample bez punktów i poza top 40 operatorów — zostaje w `own_operator_ids` (niepewne). Reguły postojowe GreenWay w `adhoc_interpretation.json` ograniczone do operatorów 5 i 1834. Orlen Charge = tylko **44** „ORLEN S.A.” (`PL-PKN`); „myORLEN sp. z o.o.” (12, `PL-79P`) w real-sample ma tylko stacje CNG (ceny w m3, e-mail `cng@myorlen.pl`) — poza siecią. `networks.json`: Power Dot oznaczony jako sprawdzony; GreenWay i Orlen zostają z `verified_by = "PRZYKŁAD"` do WP3.

**Do sprawdzenia przez właściciela (WP3, `importer/list_operators.py` na pełnych danych):** czy operator 5 ma punkty; czy są bazy GreenWay z dopiskiem „(R)” (roaming) i pod jakim operatorem; czy myORLEN ma stacje typu E; czy istnieją inne warianty nazw Orlen. Po WP3 trzeba też zmienić testy `test_example_data_is_marked` i `test_cli_strict_rejects_examples` w `importer/tests/test_validate.py` — zakładają, że `data/` zawiera wpisy „PRZYKŁAD” (dlatego WP8, który nie może zmieniać `importer/`, zostawił to oznaczenie przy dwóch sieciach).

**Powód:** dowód „(P)” jest spójny z oficjalnym cennikiem, ale wycinek ma tylko 56 baz.

## D-026 · 2026-12-06 · Model taryf MVP (WP8)

**Decyzja:**
- **Promocje jako osobne taryfy z `valid_to`.** GreenWay „15 lat” (DC −15% od 20.11.2026 do 10.01.2027) = trzy taryfy `greenway-*-promo-15` z samą regułą DC; plany podstawowe zostają z `valid_to: null`. Przez czas promocji ranking pokazuje obie pozycje (podstawową i promocyjną), po 10.01.2027 promocyjna znika sama. Schemat nie ma dat na poziomie reguły ani pola „zastępuje taryfę X” — propozycja zmiany w raporcie WP8.
- **Power Dot `adhoc_override`:** CCS2 3,11 (standardowa stawka DC od X 2026), CHAdeMO 2,99, AC 2,47 (lovev.pl + obserwacja w Elocity; pewność średnia), `adhoc_time_fees: "inherit"` — opłaty postojowe z literałów EIPA są doliczane, bo nie znaleziono aktualnego cennika postojowego, a brak opłaty zaniżałby długie sesje AC. Ranking elektromobilni.pl (3,14 / 3,01) uznany za nieaktualny.
- **`kwh_variants` Power Dot (`lower_ac_higher_dc`) zostaje** mimo override: działa dla mediany w `network_stats.json` (liczonej bez override), dla przypięcia opłat postojowych przy `inherit` i jako zabezpieczenie dla złączy spoza override.
- **Orlen:** taryfa `orlen-charge-app` ze stałymi cenami z cennika (AC 1,95 / DC 2,69 + postojowe), a nie `same_as_adhoc`, bo część punktów w EIPA ma starą stawkę 2,89. Cena ad hoc Orlen nadal z EIPA (bez override).
- **GreenWay ad hoc:** z EIPA, bez override (ceny zgodne z cennikiem, a EIPA może pokazywać promocje stacyjne „Mapa Dobrych Cen”). Znana luka: GreenWay nie publikuje w EIPA wpisów `unit=min`, więc koszt sesji ad hoc nie zawiera opłaty postojowej.
- **Elocity:** `percent_of_tariff` **+9,12%** od `electroverse-payg` zamiast +9%: przy +9% AC wychodzi 2,46 zamiast obserwowanych 2,47; wszystkie cztery pomiary (2,26→2,47, 2,85→3,11, 3,00→3,27, 2,74→2,99) pasują dla 9,07–9,16%. Hipoteza do potwierdzenia.
- Subskrypcja Electroverse −28% (`percent_of_tariff`), wyliczenia zgodne z opublikowanymi cenami (2,85→2,05; 2,26→1,63; 2,74→1,97).

**Powód:** najprostsze odwzorowanie w obecnym kontrakcie (PLAN §8 pkt 8); szczegóły i źródła: `docs/research/tariffs-mvp.md`.

## D-027 · 2026-12-06 · WP2 · Prąd złącza: korekta D-016 na real-sample (WP2, do potwierdzenia)

**Decyzja (do potwierdzenia):** prąd złącza w `stations.json` ustalamy w trzech krokach:
1. złącza fizycznie jednoprądowe decydują same — DC: CCS2 (29), CCS1 (30), CHAdeMO (11), GB/T DC (32), IEC 309 DC (35), MCS (36); AC: gniazdo Type 2 (10), Type 1 (19, 20), Type 3 (18, 23), domowe (1–9, 12–14), IEC 309 1f/3f (21, 22), NEMA (24), GB/T AC (31);
2. pozostałe (Type 2 z kablem 17, Tesla 25, inne): jeden prąd w `charging_solutions[].mode` punktu (słownik `charging_mode`) → ten prąd;
3. inaczej (oba prądy albo puste `charging_solutions`): moc > 43 kW = DC, w przeciwnym razie AC.

Słownik typów złącza z D-016 bez zmian (nieznane `connector_interface` = `Other`). Złącze jednoprądowe sprzeczne z `charging_solutions` liczy się w ostrzeżeniu `connector_current_conflict` w `quality.json`.

**Powód:** reguła D-016 „jeden prąd w `charging_solutions` ⇒ ten prąd dla wszystkich złączy” daje na `real-sample` błędne wyniki: punkt EKOEN 300506 (CCS 180 kW + gniazdo Type 2 22 kW, `charging_solutions` tylko `Mode4-DC`) dostałby gniazdo Type 2 jako DC 22 kW, a punkt byłby „tylko DC”. `charging_solutions` są per punkt, nie per złącze, i bywają niepełne. Gniazda Type 2/Type 1/domowe nie przenoszą DC, a CCS/CHAdeMO — AC. Potwierdzone na `real-sample` (174 punkty E): 118 punktów z jednym prądem w `charging_solutions`, 4 z dwoma, 52 bez (47 punktów Tesli bez złączy, Tesla 317312, Power Dot 312620, IONITY 322031, punkty 263055/263056 z Type 2 22 kW); sprzeczności 2 (300506 i Kaufland 319906 — gniazdo Type 2 43 kW z `cable_attached: true` i `Mode4-DC 50`, przyjęte jako AC 43 kW). Tesla 317312: CCS 250/150 kW = DC, Type 2 150 kW = DC (krok 3), zgodnie z D-016. Na danych syntetycznych wynik jest identyczny z generatorem WP1. PLAN §4.2 („`current` … ze słownika `charging_mode` …, nie z mocy”) zaktualizowany odpowiednio.

## D-028 · 2026-12-06 · WP2 · Reguły transformacji z D-017 na real-sample (WP2, częściowo do potwierdzenia)

**Decyzja:**
- **Potwierdzone bez zmian:** ceny `null` i jednostki spoza `kWh`/`min`/`null` odrzucane przed wyborem ceny bieżącej; `suspect` ceny (wiek > 365 dni względem `generated` pliku `dynamic`, zakresy kWh/min z pominięciem efektów `session_fee`/`min_session_cost`/`ignore`); `suspect` lokalizacji; `operator_name` z `pool.operator_name`, inaczej `operator.name`; adres „ulica numer, kod miasto”; `province` z `station.location`.
- **Stacje zawieszone (`suspended: true`) są pomijane na mapie (do potwierdzenia)** i liczone w ostrzeżeniu `suspended_stations` (`quality.json`), bez zmiany kontraktu. W `real-sample` jedyna taka stacja (118158, Elocity Koronowo) ma status `availability: 0` i brak cen — pokazanie jej jako zwykłej ładowarki wprowadzałoby w błąd, a kontrakt nie ma pola na zawieszenie. Zmiana usuwa z `fixtures/site-data` bazę 1006 (31 → 30 lokalizacji).
- **`operating_hours`:** format potwierdzony (`weekday` 1–7, `from_time`/`to_time` „HH:MM”, „23:59” jako koniec dnia, kilka przedziałów na dzień, np. 00:00–06:00 + 22:00–23:59; 7 z 56 baz bez godzin). Kopiujemy bez zmian; dodatkowo „7:00” → „07:00”, sekundy obcinane, błędne wpisy pomijane (ostrzeżenie `opening_hours_invalid`).
- **`closing_hours`:** puste we wszystkich 56 bazach `real-sample`, format nieznany — `closed_until` zawsze `null`; niepuste `closing_hours` dają ostrzeżenie `closing_hours_present`, żeby uzupełnić importer po pierwszym takim przypadku.
- **Punkty bez złączy** — pomijane, jak w PLAN §4.0, z ostrzeżeniem `points_without_connectors` (liczba i operatorzy). **Sprawa otwarta (do decyzji właściciela):** w `real-sample` dotyczy to 47 z 48 punktów Tesli — 4 z 5 lokalizacji Supercharger nie mają w EIPA żadnego złącza (mają za to ceny i statusy), więc znikają z mapy. Kontrakt §4.2 wymaga co najmniej jednego złącza; dopisywanie złączy „z domysłu” odrzucono. Możliwe wyjścia: zgłoszenie do UDT/Tesli, wyjątek per operator w danych ręcznych (np. domyślne złącze CCS2 DC dla Tesli) albo zmiana kontraktu (punkt bez złączy z `currents` z innego źródła).
- **Teksty** przycinane do limitów schematu (nazwa 500, inne 2000, `literal` 500 znaków, z „…”), ceny z przecinkiem dziesiętnym akceptowane, ujemne/niepoprawne liczone jak `null`.

**Powód:** PLAN §4.0–4.3 i wyniki na `real-sample`; pominięcie stacji zawieszonych to najprostszy wariant zgodny z kontraktem.

## D-029 · 2026-12-06 · WP2 · Blokada „niezgodność ze schematem” bez jsonschema w runtime (WP2, decyzja koordynatora)

**Decyzja:** importer w runtime sprawdza na bibliotece standardowej kluczowe niezmienniki plików wyjściowych (`importer/quality.py` → `check_invariants`: wymagane i nadmiarowe pola, typy, zakresy, słowniki, spójność złączy z `currents`/`max_power_kw`, unikalność, powiązania `dynamic` ⇔ `stations`, istnienie `network_id`/`lit_rule`) i przy naruszeniu zgłasza blokadę `schema_invariant` (kod wyjścia 1). Pełna walidacja JSON Schema (`tools/check_schemas.py --require --site-data site/data`) jest osobnym krokiem workflow publikacji w WP6, przed deployem. W CI testy importera sprawdzają wynik na `synthetic` i `real-sample` pełnymi schematami.

**Powód:** PLAN §2 (stdlib w runtime) i §6 WP2 („plik nie przechodzi schematu” = blokada) — decyzja koordynatora z 2026-12-06. Kontrola niezmienników łapie błędy, które realnie mogą wynikać ze zmiany danych EIPA; dwa poziomy kontroli nie wymagają instalowania pakietów w kroku z sekretem.

## D-030 · 2026-12-06 · WP2 · Klient EIPA i kody wyjścia importera (WP2, do potwierdzenia)

**Decyzja (do potwierdzenia):**
- Blokada limitu = HTTP 429 albo odpowiedź błędu, nie-JSON lub JSON bez `data`, której treść zawiera „limit”, „przekrocz…”, „too many requests”, „zablokowan…”, „blokad…”. Format prawdziwej odpowiedzi jest nieznany (EIPA_ACCESS.md) — heurystykę trzeba potwierdzić przy pierwszej blokadzie.
- Pliki statyczne: jedna próba i najwyżej jedno pobranie każdego pliku na uruchomienie (nieudana próba też się liczy); `dynamic`: najwyżej 2 ponowienia po błędach przejściowych (sieć, timeout, 5xx, ucięty JSON), odstępy 15 s i 60 s; 4xx bez ponowień.
- Kody wyjścia: 0 OK, 1 blokada jakości, 2 błąd użycia/danych, 3 błąd pobierania, 4 blokada limitu. Przy blokadzie jakości importer zapisuje **tylko** `quality.json` (do treści issue „Import nieudany”), żeby nawet błędnie skonfigurowany workflow nie opublikował złych danych; przy kodach 2–4 nie zapisuje nic. `--force-publish` zapisuje wszystko i kończy kodem 0 (`ok: false`, `force_publish: true`).
- Pliki zapisywane atomowo, z uprawnieniami 0644; domyślnie zwarty JSON (`--pretty` = format fixtures).

**Powód:** PLAN §6 WP2 i §2 („ostatnia dobra wersja”); WP6 potrzebuje rozróżnić blokadę limitu (nie ponawiać w tej godzinie) od innych błędów.

## D-031 · 2026-12-06 · WP2 · Rozmiar dynamic.json — bez podziału (WP2, do potwierdzenia)

**Decyzja (do potwierdzenia):** w MVP `dynamic.json` zostaje jednym plikiem. Pomiar na zbiorze `perf` (15 160 punktów na mapie): `dynamic.json` 3,22 MB (gzip 0,10 MB), `stations.json` 6,66 MB (gzip 0,34 MB), import 1,1 s. Gdyby `dynamic.json` przekroczył 5 MB (PLAN §4.3), proponowany podział: `status.json` (`availability`/`status`/`status_ts`, odświeżany co ~15 min w MVP+) i `adhoc.json` (ceny, raz na dobę) — oba z tym samym kluczem punktu; wymaga zmiany kontraktu §4.3 i frontendu. Na później (zmiana kontraktu, poza WP2): skrócenie `stations.json` przez pominięcie `opening_hours` dla lokalizacji czynnych całą dobę (dziś ok. 1,7 MB z 6,66 MB).

**Powód:** PLAN §4.3 wymaga propozycji tylko powyżej 5 MB; GitHub Pages kompresuje JSON (gzip), więc realny transfer to ułamek rozmiaru pliku.

## D-032 · 2026-12-06 · WP2 · Site-data z importera, --only dynamic, network_stats (WP2)

**Decyzja:**
- `fixtures/site-data/` generuje teraz importer (`fixtures/eipa/synthetic/generate.py` woła `importer.main.run_full` ze stałym czasem importu) — jedno źródło prawdy; uproszczona transformacja referencyjna z WP1 usunięta. Poza stacjami zawieszonymi (D-028) wynik jest identyczny z generatorem WP1.
- `--only dynamic` wymaga `--previous-dir` ze `stations.json` poprzedniej publikacji; kopiuje go do `--out`, a `filtered.non_electric_stations`/`points_without_electric_connector` przepisuje z poprzedniego `quality.json`.
- `network_stats.json` liczy funkcja importera `transform.eipa_energy_price` (część energetyczna semantyki z `fixtures/pricing-cases.json`); test porównuje ją z `tools/pricing_reference.resolve_eipa_adhoc` na wszystkich punktach `synthetic`, `real-sample` i próbki `perf`. Importer nie importuje `tools/` w runtime.

**Powód:** PLAN §6 WP2 i polecenie koordynatora (generator site-data korzysta z importera); `tools/pricing_reference.py` jest narzędziem testowym, nie zależnością runtime.

## D-033 · 2026-12-06 · Biblioteki w `web/vendor/` (WP5)

**Decyzja:** strona korzysta wyłącznie z bibliotek skopiowanych do `web/vendor/`, bez CDN. Sumy wszystkich plików są w `web/vendor/SHA256SUMS`. Test `web/tests/vendor.test.js` sprawdza sumy, komplet plików i licencje.

| Plik w `web/vendor/` | Źródło | SHA-256 |
|---|---|---|
| `leaflet-1.9.4/leaflet.js` | `leaflet.zip` z wydania GitHub v1.9.4, `dist/` | `85d455b4522415f6badc42a0e7d17c919d100347d6b8958bd0dc738fdecd6d50` |
| `leaflet-1.9.4/leaflet.css` | jw. | `a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6` |
| `leaflet-1.9.4/LICENSE` (BSD-2-Clause) | tag `v1.9.4` repozytorium Leaflet/Leaflet | `53e8dc25862014e4324741ca18fbe3611e11d42ef69f59f86ea8c5389647d4cb` |
| `leaflet.markercluster-1.5.3/src/index.js` | tag `v1.5.3` repozytorium Leaflet/Leaflet.markercluster, `src/` | `61c8b47f28c13992e20838944e2f514b5aadd81176bc49e6b33a4b78b88be5f4` |
| `…/src/MarkerClusterGroup.js` | jw. | `da8111e0bf77ffe78a2170d3173f2301f56f8916ffe7f6f7a4a2b35cd00ad7ce` |
| `…/src/MarkerCluster.js` | jw. | `a08aed0ad72803c075866048807cb22a5faa0bc3c91504eb92a0caba55b8f0f2` |
| `…/src/MarkerOpacity.js` | jw. | `696209e1ede61bcf951553470075eec7e3fe34ca152cd6573bfc7e6c99d0c0a9` |
| `…/src/DistanceGrid.js` | jw. | `30a23b42a65cb6340ff36907c171c7dd38b9e8f8167ef85a03da9807ff4f1ebf` |
| `…/src/MarkerCluster.QuickHull.js` | jw. | `9e26a71f311d738e460cbef8a9f2bf21e264827f703d85fef320f4b3265943e5` |
| `…/src/MarkerCluster.Spiderfier.js` | jw. | `af5e4adf9d5dc60e4663bfc731db725d2c26e17a077309736618e64b2823e0bc` |
| `…/src/MarkerClusterGroup.Refresh.js` | jw. | `f8f555917e07d99fdd9124f02efaeb68476cdfe585bf232f5ae8206a4501ff81` |
| `leaflet.markercluster-1.5.3/MarkerCluster.css` | tag `v1.5.3`, `dist/` | `614dea0a98ff3f4ead74f04918f6b1d1b9ba435c25b5fc23b21a394d1e3e4d87` |
| `leaflet.markercluster-1.5.3/MIT-LICENCE.txt` (MIT) | tag `v1.5.3` | `3133dacd38250bd1f524d8166cc60a016a382522e062fce143691c65bf5e4b3d` |

Pochodzenie (2026-12-06):

- **Leaflet:** archiwum `https://github.com/Leaflet/Leaflet/releases/download/v1.9.4/leaflet.zip` (SHA-256 archiwum `aaec1d5c3239a613a53e996087629aca1483cb2f0438b11b8a335c6cede4c16b`). Nagłówek `leaflet.js` podaje „1.9.4+v1.d15112c”, co zgadza się z commitem tagu `v1.9.4` (`d15112c9e8ac339f0f74f563959d0423d291308d`, `git ls-remote`). Nie skopiowano obrazków (`images/`: domyślna ikona znacznika i kontrolka warstw, których strona nie używa), map źródeł ani wersji `-src`.
- **Leaflet.markercluster:** tag `v1.5.3` (commit `e5124b27a8374d7037c31bf81235f9ba007a715e`). Repozytorium nie zawiera zbudowanego `dist/leaflet.markercluster.js` ani w tagu, ani w zasobach wydania (`WhereAreTheJavascriptFiles.txt`: JS jest tylko w npm), a npm, unpkg i jsDelivr są z tego środowiska niedostępne. Dlatego kopiujemy **niezmienione źródła** `src/*.js`. To moduły ES, które rozszerzają globalny `L`. `app.js` ładuje je przez `import './vendor/leaflet.markercluster-1.5.3/src/index.js'` po `leaflet.js` (`defer`, kolejność wykonania gwarantuje HTML). Oficjalny `dist` to tylko pakiet rollup tych samych plików, a kopia 1:1 z tagu jest łatwiejsza do zweryfikowania niż własny bundel (sumy można porównać z `git show v1.5.3:src/…`). Koszt: 8 dodatkowych małych żądań, spłaszczonych przez `<link rel="modulepreload">`.

Archiwa i klony traktowano jako niezaufane dane: rozpakowane w osobnych katalogach w `/tmp`, nic z nich nie było uruchamiane. Najnowszy tag 1.x markercluster to `v1.5.4` (2021, poprawka `package.json`). Zostajemy przy `1.5.3` zgodnie z zadaniem. **Do sprawdzenia w WP11:** porównanie z tarballem npm `leaflet.markercluster@1.5.3` (integrity z rejestru), gdy będzie dostępny.

**Powód:** PLAN §2 i §8 pkt 5 (biblioteki tylko w `vendor/`, z licencjami, wersje przypięte), ryzyko „Leaflet 2.0 niezgodny z wtyczkami” (PLAN §10).

## D-034 · 2026-12-06 · CSP z Leafletem: `data:` w `img-src`, bez `'unsafe-inline'` (WP5)

**Decyzja:** CSP w `web/index.html`:

```
default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; connect-src 'self'; base-uri 'none'; form-action 'none'
```

Jedyna zmiana względem D-007 to `data:` w `img-src`. Leaflet 1.9.4 przy anulowaniu ładowania kafelka (np. szybkie przybliżanie) ustawia `tile.src = 'data:image/gif;base64,…'` (`Util.emptyImageUrl`, `GridLayer._abortLoading`). Sprawdzono to w Chromium: bez `data:` szybkie przybliżanie klawiszami `+`/`-` i kółkiem daje serię błędów „Loading the image 'data:image/gif;base64,…' violates … img-src” w konsoli, a z `data:` nie ma żadnego. Ryzyko jest małe, bo obrazek `data:` nie wykonuje kodu.

**Weryfikacja** (Chromium 158 headless przez Playwright, nasłuch `securitypolicyviolation`, zbiory `synthetic`, `real-sample` i `perf`, viewport desktop 1366×820 i mobilny 390×800): zero naruszeń CSP i zero komunikatów w konsoli. Sprawdzone scenariusze: start i klastrowanie, przybliżanie, panele, zmiana złącza, suwak, okrąg „najtaniej w okolicy” (SVG), geolokalizacja przyznana i odmówiona, zablokowany `localStorage` oraz otwarcie paneli wszystkich 30 lokalizacji `synthetic` i 48 `real-sample`. Leaflet i markercluster działają bez `'unsafe-inline'` w `style-src`, bo pozycje, transformacje i rozmiary ustawiają przez `element.style` (CSSOM), na co CSP pozwala. `style-src` blokuje tylko atrybuty `style` w HTML i elementy `<style>`, a nasze pliki ich nie mają (test `ui-security.test.js`). Leaflet używa `innerHTML` tylko w kontrolce atrybucji (tekst z zaufanego `config.js`) i w nieużywanych kontrolkach. Ikony klastrów przekazujemy jako element DOM, a nie napis HTML, więc `DivIcon` nie parsuje HTML-a. `web/tests/skeleton.test.js` sprawdza dokładną wartość `img-src` i to, że host kafelków z `config.js` jest w CSP.

**Powód:** D-007 (każde poluzowanie CSP wymaga wpisu), PLAN §6 WP5.

## D-035 · 2026-12-06 · Układ katalogu `site/` i cele `make site`, `make serve` (WP5, do potwierdzenia w WP6)

**Decyzja:** `site/` = zawartość `web/` bez `tests/`, `package.json` i `README.md` (D-011) + `site/data/` z ręcznymi `tariffs.json`, `networks.json`, `adhoc_interpretation.json` (kopie z `data/`) + wynik importera (`stations.json`, `dynamic.json`, `meta.json`, `network_stats.json`, `quality.json`). Jeden katalog danych dla strony (`CONFIG.dataBaseUrl = 'data/'`). Nazwy plików ręcznych i wyjścia importera się nie pokrywają.

- `make site` (zmienne `SITE=site`, `SITE_FIXTURES=fixtures/eipa/synthetic`) składa katalog od zera i uruchamia `python3 -m importer.main --fixtures $(SITE_FIXTURES) --out $(SITE)/data`.
- `make site-perf` robi to samo na `fixtures/eipa/perf/out` (po `make perf-fixtures`).
- `make serve` uruchamia `python3 -m http.server --bind 127.0.0.1 --directory site 8000`. Serwer słucha tylko na localhost, który jest bezpiecznym kontekstem, więc geolokalizacja działa.

WP6 buduje to samo w workflow, ale importer pobiera wtedy prawdziwe dane (bez `--fixtures`, z `--previous-dir`) i potem sprawdza schematy (D-029). Najprościej wywołać `make site` z importem podmienionym przez zmienną albo powtórzyć 4 kroki z `Makefile`.

**Powód:** PLAN §2 i §6 WP5/WP6 (budowa `site/` = `web/` + `data/` + wynik importera).

## D-036 · 2026-12-06 · Rozstrzygnięcia interfejsu mapy (WP5, do potwierdzenia)

**Decyzja:**

- **Statusy:** status punktu starszy niż `statusMaxAgeMin` (60) według zegara strony to „nieznany” (PLAN §4.3), ale panel pokazuje też ostatni znany status z datą. Status lokalizacji na znaczniku jest priorytetowy: wolny (gdy choć jeden punkt jest wolny), potem zajęty, potem nieczynny (gdy wszystkie są nieczynne), potem nieznany. W MVP z importem raz na dobę prawie wszystkie znaczniki są więc szare. To zgodne z kontraktem, a kolory zaczną działać w MVP+ (WP6b).
- **Ceny na stacji:** dla każdego prądu punktu strona pokazuje osobną tabelę (`rankTariffs`), w której mieszczą się wszystkie dostępne taryfy, a moje są wyróżnione. Taryfy niedostępne trafiają do zwijanej listy z powodem. Domyślne złącze jest najmocniejsze. Wybór złącza pojawia się tylko wtedy, gdy któraś taryfa (albo ad hoc) wycenia złącza tego prądu inaczej (`pricesDependOnConnector`). Start sesji to „teraz” (okna `free_windows` liczą się od bieżącej godziny).
- **Gwiazdka (opłata nieinterpretowana):** oryginalne teksty pochodzą z wpisów `unit: "min"` bez `lit_rule`, których stawka nie występuje wśród opłat ad hoc zinterpretowanych przez silnik. To heurystyka UI, bo silnik nie zwraca listy wpisów nieinterpretowanych. Propozycja na przyszłość: kompatybilne pole w wyniku `priceForPoint`.
- **Najtaniej w okolicy:**
  - Środek wyszukiwania to środek *widocznej* części mapy, a nie część zasłonięta panelem.
  - Liczą się tylko moje taryfy i ad hoc, i tylko wpisy `rankable` (bez weryfikacji starszej niż 90 dni). Zakres cen liczy się dolnym krańcem (D-024).
  - Dla każdej lokalizacji strona bierze najtańszy punkt danego prądu.
  - **Ceny ad hoc z ostrzeżeniem `adhoc_suspect` są pomijane**, bo np. 0,00 zł/kWh z EIPA trafiłoby na pierwsze miejsce. Liczbę pominiętych lokalizacji strona podaje pod wynikami.
- **Break-even:** liczony dla abonamentów i członkostw z `monthly_fee > 0` dostępnych na punkcie, prądzie i złączu, zawsze względem ad hoc. Gdy na punkcie nie ma jednoznacznej ceny ad hoc, strona pisze „brak jednoznacznej ceny ad hoc do porównania”. Mediana sieci pochodzi z `network_stats.json`. Wynik jest zaokrąglany w górę do pełnych kWh.
- **Preferencje (`localStorage`, klucz `mapa-ladowarek:prefs:v1`):** wybrane taryfy, moc auta AC/DC (domyślnie 11/100 kW), kWh sesji, promień i filtry. Wczytane wartości są walidowane, a id taryf usuniętych z `tariffs.json` są pomijane. Współrzędnych strona nigdy nie zapisuje.
- **Linki i tryb testowy:** `#stacja=pool:<id>` albo `#stacja=station:<id>` otwiera stację. Adres aktualizuje się bez zapisu w historii. `?now=RRRR-MM-DDTGG:MM[:SS]Z` ustawia zegar strony do testów na fixtures, a strona pokazuje wtedy baner „Tryb testowy”. Wyłącza się to przez `CONFIG.allowNowOverride`.
- **Punkty bez złączy (D-028, sprawa otwarta):** importer bez zmian. „O danych” podaje liczbę `quality.filtered.points_without_electric_connector` i komunikaty ostrzeżeń `points_without_connectors` i `suspended_stations` z `quality.json` (jako tekst). Dopisek mówi, że w pełnych danych dotyczy to głównie Tesli.
- **Dwa etapy wczytywania:** najpierw `meta` i `stations` (znaczniki), potem `dynamic`, `network_stats` i `quality` (kolory statusów, ceny). Kliknięcie znacznika przed drugim etapem otwiera stację, gdy dane dojdą. `?v=` jak w PLAN §4.3 (`stations` z `stations_generated_at`, reszta z `dynamic_generated_at`).

**Powód:** PLAN §6 WP5 nie rozstrzyga tych szczegółów. Wybrano najprostsze warianty zgodne z kontraktem (PLAN §8 pkt 8), a API silnika (D-024) wystarczyło bez zmian w `pricing.js`.

## D-037 · 2026-12-06 · Pomiary wydajności i weryfikacja w przeglądarce (WP5)

**Decyzja / wynik:** Lighthouse nie jest dostępny w środowisku agenta. Pomiar wykonano w Chromium 158 headless (Playwright): czas, LCP przez `PerformanceObserver`, pierwszy znacznik przez `MutationObserver`. Strona była serwowana z kompresją gzip, jak na GitHub Pages. Zbiór `perf` po imporcie (`make site-perf`) ma 6 026 lokalizacji i ok. 15 tys. punktów. `stations.json` waży 6,66 MB (gzip 0,365 MB), a `dynamic.json` 3,22 MB (gzip 0,125 MB). Łączny transfer danych to 0,50 MB. Mediana z 3 przebiegów:

| Scenariusz | LCP | pierwsze znaczniki | statusy i ceny gotowe |
|---|---|---|---|
| bez ograniczeń, desktop 1366×820 | 0,14–0,18 s | 0,44–0,50 s | 0,57–0,65 s |
| bez ograniczeń, telefon 390×800 | 0,14–0,16 s | 0,39–0,45 s | 0,54–0,58 s |
| „Slow 4G” (150 ms RTT, 1,6 Mbit/s) + CPU ×4, telefon | **2,1–2,2 s** | 5,6 s | 6,2 s |
| jw., desktop (więcej kafelków na ekranie) | 2,1 s | 6,7–7,1 s | 7,5–7,7 s |

W scenariuszu „Slow 4G” kafelki o wielkości ok. 19 kB pochodziły z lokalnego serwera przez to samo ograniczone łącze. Elementem LCP jest kafelek mapy, bo znaczniki i klastry to małe elementy `div`. Kryterium PLAN §6 WP5 (LCP < 3 s, mobile, 4G) jest więc spełnione w emulacji. W Node 22 zmierzono też:

- `JSON.parse` `stations.json` — 33 ms;
- `dynamic.json` — 25 ms;
- `buildStations` — 10 ms;
- statusy — 9 ms;
- „najtaniej w okolicy” w Warszawie: 10 km — 0,8 ms, 25 km — 2,8 ms, 50 km — 5,1 ms (154 lokalizacje);
- `rankTariffs` dla wszystkich punktów kraju — 222 ms.

**Ograniczenia:**

- To emulacja CDP (`Network.emulateNetworkConditions`, `Emulation.setCPUThrottlingRate`), a nie Lighthouse. Lighthouse liczy „symulowane” throttling (Lantern), więc wyniki mogą się różnić.
- Kafelki OSM w testach są podmienione (sandbox bez dostępu do `tile.openstreetmap.org`, bez obciążania OSM).
- Na wolnym łączu znaczniki pojawiają się dopiero po ok. 5,6 s, głównie przez transfer `stations.json`. Możliwe usprawnienia wymagają zmiany kontraktu i są poza WP5: lżejszy `stations.json` (D-031: pominięcie `opening_hours` dla lokalizacji całodobowych) albo osobny mały plik znaczników.

Zrzuty ekranu i skrypty pomiarowe nie są w repozytorium (pomiar wymaga Playwright, a projekt nie ma zależności npm). Opis scenariuszy jest w raporcie WP5. **Do powtórzenia w WP11:** Lighthouse na opublikowanej stronie.

**Powód:** PLAN §6 WP5 („Gotowe gdy”: `perf`, LCP < 3 s, brak błędów w konsoli, fixture XSS jako tekst).

## D-038 · 2026-12-06 · Akcje w `publish.yml` i `keepalive.yml` (WP6)

**Decyzja:** workflowy publikacji używają tylko akcji z organizacji `actions`, przypiętych do pełnych SHA z komentarzem wersji:

| Akcja | Wersja | SHA commitu | Uwagi |
|---|---|---|---|
| `actions/checkout` | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` | jak w `ci.yml` (D-001) |
| `actions/setup-python` | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` | jak w `ci.yml` (D-001) |
| `actions/upload-pages-artifact` | v5.0.0 | `fc324d3547104276b827a68afc52ff2a11cc49c9` | wewnętrznie `actions/upload-artifact` v7.0.0 przypięte do SHA przez autorów |
| `actions/deploy-pages` | v5.0.1 | `368f82528645a54fb793d4d04e342629a3f51346` | `node24`; wymaga `pages: write` + `id-token: write` |

**Weryfikacja (2026-12-06):** `git ls-remote https://github.com/actions/<repo>.git` — najnowsze tagi; wszystkie cztery to tagi lekkie (brak wpisów `^{}`), więc SHA tagu = SHA commitu. Klony płytkie `--branch v5.0.0` / `--branch v5.0.1` dały te same `HEAD`, a ich `action.yml` (wejścia `path`, `retention-days`, `artifact_name`, wyjście `page_url`) i README `deploy-pages` (minimalne uprawnienia) przeczytano jako dane, bez uruchamiania. SHA są też zapisane w teście `tools/tests/test_workflows.py` (`VERIFIED`), więc każda zmiana przypięcia wymaga świadomej zmiany testu i tego wpisu.

`actions/github-script` nie jest używane: issues obsługuje `gh` CLI preinstalowane na `ubuntu-latest` przez `tools/gh_issue.py` (D-042) — o jedną zewnętrzną akcję mniej.

**Powód:** PLAN §8 pkt 7, D-001.

## D-039 · 2026-12-06 · Kolejka `concurrency` z `queue: max` (WP6)

**Decyzja:** `publish.yml` ma na poziomie workflow `concurrency: {group: eipa-download, cancel-in-progress: false, queue: max}`. Ta sama grupa co `eipa-snapshot.yml` (bez zmian w tamtym pliku).

**Ustalenia (dokumentacja GitHub, pobrana 2026-12-06):**
- Domyślnie (`queue: single`) w grupie może czekać najwyżej jeden przebieg; nowy oczekujący **anuluje** wcześniejszy oczekujący. [Control workflow concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency).
- `queue: max` istnieje (od maja 2026, [changelog 2026-05-07](https://github.blog/changelog/2026-05-07-github-actions-concurrency-groups-now-allow-larger-queues)): do 100 oczekujących przebiegów, obsługiwanych FIFO wg chwili wejścia do kolejki („ordering is not guaranteed”); przy pełnej kolejce kolejne są anulowane. Połączenie z `cancel-in-progress: true` to błąd walidacji workflowu.
- Kolejka gwarantuje tylko, że pobrania nie biegną **równocześnie**. Nie pilnuje limitu godzinowego: trzy pełne importy jeden po drugim w tej samej godzinie (3 × 5 pobrań statycznych) przekroczą limit 10/h i ostatni skończy się kodem 4 (issue z informacją o limicie). Stąd zalecenie w README: pełny import ręcznie najwyżej raz na godzinę.

**Otwarte:** `eipa-snapshot.yml` ma domyślne `queue: single` w tej samej grupie. Dokumentacja nie opisuje grupy z mieszanymi ustawieniami; możliwe, że przebieg snapshotu anuluje oczekującą publikację (najwyżej jedna pominięta publikacja — snapshot uruchamia się tylko ręcznie). Jeśli snapshot ma zostać w użyciu, warto dodać mu `queue: max` osobnym PR-em.

**Powód:** PLAN §6 WP6 („jedna grupa `concurrency` z `queue: max`”), limit EIPA (docs/EIPA_ACCESS.md).

## D-040 · 2026-12-06 · Przebieg `publish.yml`: skrypty, krok importu, kody wyjścia (WP6)

**Decyzja:**
- Logika jest w skryptach w `tools/` (testowalne lokalnie), a YAML tylko je wywołuje: `build_site.sh` (szkielet `site/`, wspólny z `make site`), `fetch_previous.py` (D-047), `publish_import.sh` (import), `publish_report.py` (raport), `gh_issue.py` (issues), `check_freshness.py` (wiek danych).
- **D-011 i D-035 potwierdzone:** `site/` = `web/` bez `tests/`, `package.json`, `README.md` + `data/{tariffs,networks,adhoc_interpretation}.json` + wynik importera. Lista wykluczeń jest teraz tylko w `tools/build_site.sh` (`Makefile` ją wywołuje).
- `publish_import.sh` uruchamia `python3 -m importer.main --out site/data --previous-dir previous --all [--force-publish]` i mapuje kod wyjścia (D-030) na status: 0 → `ok` (albo `forced`, gdy `quality.ok = false` i `force_publish = true`), 1 → `blocked` (gdy jest `quality.json`) albo `crash` (kod 1 bez `quality.json` = nieobsłużony wyjątek Pythona, który też kończy się kodem 1), 2 → `usage`, 3 → `download`, 4 → `rate_limit`, inne → `crash`. Kod niezerowy kończy krok błędem, więc kolejne kroki (walidacja, artefakt) i wdrożenie są pomijane. Przed importem skrypt usuwa stary `quality.json`, żeby wykrywanie `crash` było pewne.
- **Sekret tylko w kroku importu**, a przed tym krokiem nie instalujemy żadnych pakietów: `requirements-dev.txt` (jsonschema) instaluje się dopiero po imporcie. Pakiety z PyPI mogą wykonywać kod przy starcie interpretera (pliki `.pth`), więc zainstalowane wcześniej działałyby w procesie z `EIPA_HASH` w środowisku.
- Walidacja przed wdrożeniem (D-029): `tools/check_schemas.py --require --site-data site/data` (sprawdza też `data/` i `pricing-cases`) oraz `python3 -m importer.validate data/ --site-data site/data` (spójność wyniku z danymi ręcznymi; pkt 7 checklisty z importer/README.md).
- `--save-raw` i artefakt z surowymi plikami (pkt 3 i 9 checklisty) **nie są** częścią workflowu — do decyzji właściciela, np. osobne wejście `workflow_dispatch` z krótką retencją artefaktu.

**Powód:** PLAN §6 WP6, D-029, D-030; najprostszy wariant, który da się przetestować bez Actions.

## D-041 · 2026-12-06 · Trzy joby i uprawnienia per job (WP6, odstępstwo od listy w PLAN)

**Decyzja:** `permissions: {}` na poziomie workflow, a w jobach:

| Job | Uprawnienia | Co robi |
|---|---|---|
| `build` | `contents: read` | import (z sekretem), walidacja, artefakt Pages, raport |
| `deploy` | `pages: write`, `id-token: write` | `actions/deploy-pages`, środowisko `github-pages` |
| `issue` | `contents: read`, `issues: write` | otwiera/aktualizuje albo zamyka issue „Import nieudany” |

Zadanie WP6 proponowało `issues: write` w jobie `build`. Wydzielenie osobnego jobu `issue` daje mniej: token w jobie z sekretem EIPA nie może pisać w issues, więc nawet przejęty krok importu nie opublikuje sekretu w issue. `build` przekazuje raport (markdown) jako wyjście jobu. Job `issue` działa z `if: !cancelled()`, czyli także po błędzie `build` lub `deploy`.

Ochrona przed wstrzyknięciem: żaden skrypt `run:` nie zawiera `${{ … }}` (test). Wartości z kontekstów (wejścia, wyniki kroków, raport) przechodzą przez `env:`. Raport zawiera liczby i kody z `quality.json` oraz link do przebiegu. Komunikaty blokad (generowane przez importer z liczb) są w bloku kodu, z którego nie da się wyjść (backticki zamieniane). Ostrzeżenia mają tylko kody, bo ich treść może zawierać nazwy operatorów z EIPA.

**Powód:** PLAN §8 pkt 7 (minimalne `permissions`), PLAN §10 („sekret tylko w kroku importu”). **Do potwierdzenia przez właściciela:** odstępstwo od listy uprawnień z PLAN §6 WP6 (lista z PLAN jest sumą uprawnień trzech jobów).

## D-042 · 2026-12-06 · Issue „Import nieudany” przez `gh` CLI (WP6)

**Decyzja:** `tools/gh_issue.py open|close --title T --label import --body-file F`:
- `open`: szuka otwartego issue z dokładnie tym tytułem i etykietą (`gh issue list --label … --json number,title`); jeśli jest — dodaje komentarz (najstarszemu), jeśli nie — tworzy etykietę (`gh label create --force`, więc właściciel nie musi jej zakładać) i issue. Bez duplikatów.
- `close`: komentarz „Publikacja udana” + zamknięcie (`--reason completed`) wszystkich otwartych issues o tym tytule.
- Treść: etap błędu, znaczenie kodu wyjścia (przy kodzie 4: „nie uruchamiaj ponownie w tej godzinie”), skrót `quality.json`, link do przebiegu; bez zmiennych środowiskowych i adresów EIPA.
- Publikacja wymuszona (`force_publish`) też zamyka issue, bo strona została zaktualizowana.

**Powód:** PLAN §6 WP6; `gh` jest preinstalowane na runnerach, więc nie potrzeba kolejnej akcji (D-038).

## D-043 · 2026-12-06 · Keepalive harmonogramów i reguła 60 dni (WP6)

**Decyzja:** `keepalive.yml` 1. dnia miesiąca (`29 5 1 * *`) i ręcznie wywołuje `gh api -X PUT repos/{owner}/{repo}/actions/workflows/<plik>/enable` dla `publish.yml` **i** `keepalive.yml` (sam keepalive też jest harmonogramem i podlega tej regule). Job ma tylko `actions: write`.

**Ustalenia:**
- Dokumentacja GitHub: „In a public repository, scheduled workflows are automatically disabled when no repository activity has occurred in 60 days” ([Disable and enable workflows](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)). Dokumentacja nie definiuje „aktywności”; według opisów narzędzi keepalive liczą się commity na gałęzi domyślnej, a przebiegi samych workflowów nie.
- Endpoint „Enable a workflow” przyjmuje nazwę pliku zamiast id, zwraca 204 i wymaga uprawnienia „Actions” (write) ([REST: workflows](https://docs.github.com/en/rest/actions/workflows)).
- **Niepewne:** dokumentacja nie mówi, czy wywołanie „enable” na włączonym workflowie zeruje licznik 60 dni. Akcja `gautamkrishnar/keepalive-workflow` używa w trybie API tego samego mechanizmu z `actions: write` i deklaruje, że utrzymuje harmonogram ([npm](https://www.npmjs.com/package/keepalive-workflow)). Z kolei autor `efrecon/gh-action-keepalive` pisze, że przełączanie stanu workflowów nie omijało terminu i przeszedł na commity ([README](https://github.com/efrecon/gh-action-keepalive)). Nie robimy automatycznych commitów (wymagałyby `contents: write` i zaśmiecały historię). Zabezpieczenia: wywołanie „enable” **włącza z powrotem** workflow już wyłączony (o ile sam keepalive jeszcze działa), issue „Nieświeże dane na stronie” (D-044) i baner świeżości na stronie. Właściciel powinien po ok. 60–70 dniach bez commitów sprawdzić, czy harmonogramy działają.
- Skutek uboczny: keepalive włącza też `publish.yml` wyłączony ręcznie, dlatego README każe przy dłuższej przerwie wyłączyć oba workflowy.

**Powód:** PLAN §2, §6 WP6, §10.

## D-044 · 2026-12-06 · Alarm nieświeżych danych w `keepalive.yml` (WP6)

**Decyzja:** job `freshness` w `keepalive.yml` codziennie o 14:43 UTC pobiera `meta.json` z opublikowanej strony (`fetch_previous.py --files meta.json`) i sprawdza `stations_generated_at` (`check_freshness.py --max-age-hours 48`). Starsze niż 48 h → otwarcie/komentarz issue „Nieświeże dane na stronie” (etykieta `import`), świeże → zamknięcie takiego issue, brak `meta.json` (404, przed pierwszą publikacją) → tylko komunikat.

Wybrano osobny workflow zamiast kroku na początku `publish.yml`, bo kontrola wewnątrz publikacji nie zadziała właśnie wtedy, gdy publikacja się nie uruchamia (pominięty cron, wyłączony harmonogram, przebiegi wiszące w kolejce). Gdy publikacja się uruchamia i pada, alarmuje już issue „Import nieudany”.

**Powód:** PLAN §6 WP6 („pełny import starszy niż 48 h ⇒ issue”); najprostszy wariant bez nowych akcji.

## D-045 · 2026-12-06 · PyYAML w `requirements-dev.txt` i testy workflowów (WP6)

**Decyzja:** `tools/tests/` (uruchamiane przez `make test`, `PY_TEST_PACKAGES` = `importer tools radar`) sprawdzają workflowy statycznie: poprawny YAML, każde `uses:` przypięte do 40-znakowego SHA z komentarzem wersji (wszystkie workflowy), SHA z D-038, `EIPA_HASH`/`secrets.` tylko w kroku importu, `permissions` per job, `concurrency`, wyzwalacze, wyłączony harmonogram WP6b, brak `${{ … }}` w `run:`. Testy skryptów: `build_site.sh` + importer na `synthetic` + `check_schemas.py --require` + `importer.validate`; `publish_import.sh` z fałszywym importerem (kody 0/1/2/3/4/7, `force_publish`, tryb `dynamic`) i z prawdziwym importerem na fixtures (publikacja → blokada `features_drop` → wymuszenie); `fetch_previous.py` z podmienionym pobieraniem; `gh_issue.py` z fałszywym `gh`.

Do parsowania YAML dodano `PyYAML==6.0.3` do `requirements-dev.txt` (bez zależności, instalacja jak reszta: `--no-deps --only-binary=:all:`). Wersja to ta zainstalowana lokalnie; PyPI nie jest osiągalne ze środowiska agenta, więc dostępności koła dla CPython 3.12 nie dało się sprawdzić (6.0.3 publikuje koła manylinux dla 3.8–3.14 — do potwierdzenia pierwszym przebiegiem CI). Jak w D-020: bez hashy. `REQUIRE_JSONSCHEMA=1` (CI) oznacza, że brak **któregokolwiek** narzędzia z `requirements-dev.txt` jest błędem; lokalnie bez PyYAML testy YAML są pomijane z komunikatem. Lokalnie YAML sprawdzono też drugim parserem (Ruby `YAML.load_file`). `actionlint` nie był dostępny i nie był instalowany.

**Powód:** GitHub Actions nie da się uruchomić lokalnie; PLAN §2 dopuszcza przypięte narzędzia w CI/testach.

## D-046 · 2026-12-06 · WP6b przygotowany, wyłączony (WP6)

**Decyzja:** `publish.yml` ma zakomentowany harmonogram `# - cron: "7-59/15 * * * *"` i wejście `workflow_dispatch` `mode` (`all`/`dynamic`). Tryb wynika z wyrażenia `IMPORT_MODE`: ręcznie — wybrane `mode`; z harmonogramu — `all` dla `17 2 * * *`, `dynamic` dla każdego innego. W trybie `dynamic` `publish_import.sh` sam przechodzi na pełny import, gdy w `previous/` brak `stations.json` albo `meta.stations_generated_at` jest starsze niż 24 h (`FULL_IMPORT_MAX_AGE_HOURS`, PLAN §6 WP6b). Ten sam przebieg (kolejka, walidacja, wdrożenie, issues) obsługuje oba tryby. Włączenie: odkomentować linię i zmienić test (README → „Publikacja”).

**Otwarte przy włączaniu:** zużycie minut Actions (~96 przebiegów na dobę, każdy z trzema jobami), komentarze co 15 min do issue przy dłuższej awarii (możliwe ograniczenie: komentować tylko zmianę statusu), harmonogram co 15 min bywa w Actions opóźniany lub pomijany, a Pages ma cache 10 min. Ręczne `mode: dynamic` jest dostępne już teraz (zużywa tylko limit `dynamic` 240/h).

**Powód:** zadanie WP6 (WP6b tylko przygotować), PLAN §6 WP6b.

## D-047 · 2026-12-06 · Poprzednia publikacja z opublikowanej strony (WP6)

**Decyzja:** `tools/fetch_previous.py` pobiera `stations.json`, `dynamic.json`, `meta.json`, `quality.json` z `<adres strony>/data/` do `previous/`. Adres to `https://<owner małymi literami>.github.io/<repo>/` (dla repo `<owner>.github.io` — korzeń domeny) wyliczany z `GITHUB_REPOSITORY`, a nie z `github.event.repository.name`, którego nie ma w zdarzeniu `schedule`. Opcjonalna zmienna repozytorium `PAGES_URL` nadpisuje adres (np. własna domena; tylko `https://`).
- HTTP 404 = plik nigdy nie opublikowany → pominięty (pierwsza publikacja: importer zgłosi ostrzeżenie `no_previous`).
- Inne błędy (sieć, 5xx po 2 ponowieniach co 5 i 20 s, 4xx ≠ 404, niepoprawny JSON, > 100 MB) → kod 1 i brak importu/wdrożenia z issue. Inaczej chwilowa awaria Pages wyłączyłaby po cichu kontrolę spadku liczby lokalizacji.
- Pliki zapisywane atomowo; nie są interpretowane poza parsowaniem JSON (dalej czyta je importer).

**Powód:** PLAN §6 WP6 („poprzednia publikacja pobierana z opublikowanej strony do `--previous-dir`”).

## D-048 · 2026-12-06 · Panel stacji: jedna tabela cen z przełącznikiem AC/DC, domyślny prąd, próg listy punktów, break-even z cennikiem sieci (UI)

**Decyzja (zmiany zlecone przez właściciela):**

- **Jedna tabela cen zamiast dwóch** (zmiana D-036 i odstępstwo od PLAN §6 WP5 „osobno dla AC i DC”). Gdy wybrany punkt ma oba prądy, nad tabelą jest przełącznik AC/DC: grupa radio (`fieldset` z `legend` dla czytników ekranu) wystylizowana jako segmenty, z maksymalną mocą prądu w etykiecie („AC 43 kW”, „DC 150 kW”). Punkt z jednym prądem pokazuje tylko jego tabelę bez przełącznika, a nagłówek mówi, który to prąd. Sekcja „Czy abonament się opłaca?” i wybór złącza (gdy ceny zależą od złącza) dotyczą wybranego prądu.
- **Domyślny prąd** (`model.defaultCurrent`): ostatnio wybrany przez użytkownika, jeśli punkt go obsługuje, w przeciwnym razie DC (a dla punktu tylko z AC — AC). Wybór zapisuje się w preferencjach (`localStorage`, pole `current`: `"AC"` / `"DC"` / `null`; inne wartości są odrzucane przy wczytaniu). Klucz preferencji się nie zmienia (`…:v1`): stare zapisy bez pola dostają `null`, czyli DC. Zapamiętany jest tylko ostatni wybór, bez osobnej pamięci per stacja: przełączenie się na punkt z jednym prądem nie zmienia zapamiętanego wyboru.
- **Wybór punktu:** lista przycisków radio (`fieldset` + `legend` „Punkt ładowania (N)”), każdy z opisem „Punkt 1: AC 43 kW · DC 150 kW — wolny” i kolorową kropką statusu (kropka jest dekoracyjna, status jest w tekście). Od `CONFIG.pointSelectFrom` = **10** punktów strona zostawia `<select>` (`model.pointChoiceMode`), bo dłuższa lista spychałaby ceny poza ekran telefonu. W `synthetic`, `real-sample` i `perf` największa lokalizacja ma 9 punktów, więc `<select>` sprawdzono w przeglądarce na kopii danych z 11 punktami.
- **Break-even dla sieci z `adhoc_override`** (poprawka błędu): mediana z `network_stats.json` to mediana cen ad hoc **z EIPA**, a mapa dla sieci z regułą `adhoc_override` (np. Power Dot) pokazuje cenę ad hoc z cennika (np. AC 2,47 zł zamiast mediany EIPA 2,15 zł). Porównanie abonamentu 9,99 zł (AC 2,15 zł/kWh) z medianą 2,15 dawało „nie opłaca się”, choć na każdej stacji sieci płaci się 2,47. Teraz `model.networkBaseline` sprawdza na wirtualnej stacji własnej sieci (bez `pool_id`, czyli cena ogólnosieciowa, nie reguła dla wybranej lokalizacji) z prądem i złączem wybranego punktu, czy pasuje reguła `adhoc_override`. Jeśli tak, próg dla sieci liczy się względem tej ceny (wywołanie `breakEvenKwhPerMonth` w wariancie „konkretny punkt” na tej wirtualnej stacji, więc abonament i cena ad hoc są wyceniane tym samym silnikiem). UI pisze wtedy „Cennik sieci (ad hoc 2,47 zł/kWh)”, a w pozostałych przypadkach „Mediana sieci (ad hoc z EIPA 1,90 zł/kWh)”. Bez złącza reguły Power Dot dla DC (`connector_types`) nie pasują i zostaje mediana EIPA. **Silnik (`web/pricing.js`) i `tools/pricing_reference.py` bez zmian** — semantyka `network_median` w `breakEvenKwhPerMonth` się nie zmienia (test zgodności JS↔Python bez zmian).
- **Nagłówek panelu i adres:** tytuł panelu to nazwa sieci z `networks.json` (gdy jej brak: `operator_name`, a bez niego „Inny operator”), pod nim mniejszym pismem nazwa lokalizacji (`model.stationHeading`). Adres jest nagłówkiem natywnego `<details>` (domyślnie zwinięty); po rozwinięciu: sieć, operator, dojazd i godziny otwarcia. Ostrzeżenia (`suspect`, „zamknięte do”) zostają widoczne poza akordeonem.
- **Wybrany znacznik:** klasa `marker-selected` (30 px zamiast 20 px, gruba obwódka w kolorze akcentu), `zIndexOffset` 10 000 i dopisek „(wybrana)” w tytule. Ustawiana przy każdym otwarciu stacji, zdejmowana przy wyborze innej stacji, zamknięciu panelu i otwarciu innego panelu. Po otwarciu z listy „Najtaniej w okolicy” albo z linku `#stacja=` strona wywołuje `zoomToShowLayer` markerclustera (przybliżenie klastra albo rozłożenie na maksymalnym przybliżeniu), a potem dotychczasowe centrowanie obok panelu (przybliżanie nie łączy znacznika z powrotem w klaster). Style tylko przez klasy CSS i `setIcon` (CSP bez zmian). Przy okazji poprawiono odświeżanie atrybutu `title` znacznika: Leaflet ustawia go tylko na nowym elemencie ikony, a `DivIcon` używa ponownie starego, więc po zmianie statusu tytuł był nieaktualny.

**Weryfikacja:** testy `node --test` (`ui-model`, `ui-storage`); Chromium headless (Playwright), desktop 1366×820 i telefon 390×800 na `synthetic`: stacje z AC+DC (`pool:1001`, `pool:1015`) i z jednym prądem (`pool:1014`, `pool:1039`), klawiatura (Enter na adresie, strzałki w grupach radio, Enter na znaczniku), otwarcie z linku na przybliżeniu 6 (znacznik w klastrze), z listy „Najtaniej w okolicy” i kliknięciem znacznika — zero błędów w konsoli i zero naruszeń CSP.

**Powód:** zmiany interfejsu zlecone przez właściciela; poprawka break-even, bo wynik „nie opłaca się” był sprzeczny z ceną ad hoc pokazywaną na mapie.

## D-049 · 2026-12-07 · Runda 1 poprawek UX: panel „najpierw odpowiedź”, tabela w dwóch sekcjach, pierwsza wizyta, okolica, szybkie poprawki (UX-R1)

Na podstawie niezależnego audytu UX z 06.12.2026 (numery P01–P30 z tego raportu). Silnik (`web/pricing.js`) i `tools/pricing_reference.py` **bez zmian**; cała logika nowa w `web/ui/model.js` (testy `node --test`), DOM w `app.js` tylko przez `h()`/`textContent`, CSP bez zmian.

**Decyzje:**

- **Panel stacji „najpierw odpowiedź” (P01).** Kolejność: ostrzeżenia → przełącznik AC/DC (i wybór złącza, gdy ceny od niego zależą) → **karta odpowiedzi** → suwak kWh → wybór punktu, status, złącza → adres (akordeon) → tabela cen → próg opłacalności → zastrzeżenie. Przełącznik jest nad kartą, bo karta odpowiada dla wybranego prądu; punkt wybiera się pod kartą, bo domyślny punkt zwykle wystarcza (zob. niżej), a lista punktów zajmowała pierwszy ekran. Na telefonie 390×844 pierwsza cena (wiersz z kwotą w karcie) jest na y ≈ 575 px (wcześniej pierwszy wiersz tabeli ≈ 800 px), cała karta mieści się w szufladzie. Karta (`model.stationAnswer` + `model.answerTexts`):
  - z pakietami: „Najtaniej z Twoimi pakietami: X — kwota za N kWh (zł/kWh)”, linia „Bez pakietów (ad hoc)”, a gdy jest taniej z czymś, czego użytkownik nie ma: najpierw aplikacja bez opłaty stałej („Taniej z aplikacją …”), inaczej abonament z najniższym progiem („Taniej z abonamentem X (9,99 zł/mies.): … ; opłaca się od N kWh/mies.”). **Próg w karcie liczony względem najlepszej opcji użytkownika** (`breakEvenKwhPerMonth(sub, najlepsza_moja)`), nie względem ad hoc; abonament, który nigdy się nie opłaca (`null`), nie jest proponowany. Sekcja „Czy abonament się opłaca?” pod tabelą zostaje względem ad hoc (P07 — runda 2);
  - bez pakietów: cena ad hoc, ewentualnie tańsza opcja, oraz „Wybierz swoje pakiety, aby zobaczyć Twoją cenę.” z przyciskiem do „Moich pakietów”;
  - cena podejrzana (`adhoc_suspect`) nigdy nie jest „najtańsza”; moje taryfy niedziałające na punkcie są wypisane w karcie (P11), z wyjątkiem promocji poza okresem ważności.
- **Tabela w dwóch sekcjach (P02, P10).** „Twoje opcje” (moje taryfy + ad hoc; bez pakietów: „Bez umowy (ad hoc)”), potem oddzielona „Inne taryfy na tym punkcie” — domyślnie widoczna. W „innych” najpierw taryfy bez opłaty stałej, potem abonamenty (każda grupa od najtańszej sesji), więc abonament nie wygląda na „najtańszy” przez sam koszt sesji; przy koszcie „+ 79,99 zł/mies. abonamentu” i znaczek „wymaga abonamentu” (`model.splitPriceRows`, pola `monthlyFee`/`monthlyFeeText` w `buildPriceRows`).
- **Pierwsza wizyta (P03).** Przy pustych pakietach i bez linku do stacji karta powitalna z „Wybierz moje pakiety” i „Pomiń”. Zamknięcie zapisuje `prefs.onboarded = true` (ten sam klucz `…:v1`, zapis w try/catch; bez `localStorage` karta wraca przy kolejnej wizycie). Otwarcie dowolnego panelu chowa kartę tylko na tę wizytę. Przycisk w pasku: „Moje pakiety · N” (N = liczba planów, promocje nie liczą się osobno), zmiana pakietów → komunikat w `#toast` (`role=status`).
- **„Moje pakiety” (P16).** Grupy po dostawcy (`model.packageGroups`); promocja jest podpozycją planu, wybieraną razem z nim. Powiązanie promocji z planem wyłącznie w UI, z danych: taryfa z `valid_to`, której `id` to „`<id planu tego samego dostawcy>-…`” (np. `greenway-plus-promo-15` → `greenway-plus`). Zaznaczenie planu zapisuje oba id, silnik sam pomija promocję poza datami; stare zapisy są uzupełniane przy wczytaniu (`expandPlanSelection`). Data weryfikacji raz w nagłówku grupy, gdy wspólna. **Uwaga:** nowa promocja w `tariffs.json` musi trzymać tę konwencję id, inaczej pokaże się jako osobny plan.
- **„Najtaniej w okolicy” (P05, P18).** Przycisk lokalizacji na górze; po lokalizacji / „Szukaj wokół środka mapy” lista jest przewijana do nagłówka „Wyniki”, który dostaje fokus, a podsumowanie jest ogłaszane raz (`#nearby-status`); przesuwanie mapy odświeża listę bez komunikatów (część P29). Poniżej przybliżenia `CONFIG.nearbyMinZoom` (9) bez lokalizacji i bez jawnego „Szukaj…” zamiast „Brak wyników” jest instrukcja. Wynik: sieć (lub operator), prąd i moc punktu, status, odległość; numerowane pinezki wyników na mapie (osobna warstwa poza klastrami), najechanie/fokus na pozycji listy wyróżnia pinezkę.
- **Szybkie poprawki (sekcja 4 audytu):** P12 — „Status: nieznany · ostatnio nieczynny, 13 h temu (data)” zamiast „Status: status nieznany”, wiek przy statusie znanym, domyślny punkt: wolny > nieznany > zajęty > nieznany-ostatnio-nieczynny > nieczynny (`defaultPointId`), notka w legendzie, gdy > 80% statusów jest nieznanych, w „O danych” osobno czas pliku i najnowszego statusu; P13 — data ceny ad hoc tylko, gdy starsza niż `CONFIG.adhocOldDays` (180 dni), z wiekiem; P14 — cena podejrzana bez pogrubionej kwoty („—, cena niepewna”); P17 — „Filtry (N)”, nie da się odznaczyć AC i DC naraz (komunikat; zapis z oboma wyłączonymi jest resetowany), „Wyczyść filtry”; P21 — błąd `dynamic.json` nie blokuje aplikacji: panel stacji (punkty, złącza, adres), „Moje pakiety”, filtry i „O danych” działają z komunikatem i przyciskiem „Spróbuj ponownie” (też w okienku ładowania); P20 — znacznik ma niewidoczne pole trafienia 40×40 px (wybrany 44×44) z kropką 20/30 px rysowaną przez `::after` (wygląd bez zmian); P08 — jedna linia progu, gdy „na punkcie” = „w sieci”; P15/P25 — na telefonie bez stopki przy otwartym panelu i bez „O danych” w pasku (zostaje w stopce); P29 — polskie tytuły przycisków zoomu, 16 px w polach formularzy na telefonie.

**Nie w tej rundzie:** P04/5.3 ceny na znacznikach, P06/5.4 „jestem przy ładowarce”, P07 (w sekcji progu), P09/5.5 kalkulator abonamentu, P15/5.6 szuflada z dwoma położeniami, P19 powrót do wyników i `pushState`, P22–P24, P26–P28, P30, reszta P29 (ramka fokusu przy wejściu z linku). Tesla/punkty bez złączy — decyzja właściciela otwarta (D-028).

**Weryfikacja:** `REQUIRE_JSONSCHEMA=1 make test`; Chromium headless (Playwright), telefon 390×844 i desktop 1366×820, `synthetic` i `perf`: 4 scenariusze audytu, błąd `dynamic.json` z ponowieniem, klawiatura — bez błędów konsoli i naruszeń CSP.
