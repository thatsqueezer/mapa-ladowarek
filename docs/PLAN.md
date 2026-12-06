# Mapa cen ładowarek EV w Polsce — plan projektu

Wersja: 0.3.2 · Data: 2026-12-06
Historia: 0.1 (szkic) → 0.2 (recenzja `docs/REVIEW-plan-v0.1.md`, Z1–Z16) → 0.3 (dostęp i dane EIPA, decyzje §9 pkt 1–3, `pool_ids`/`connector_types` w regułach) → 0.3.1 (WP1: §4.5 w wersji 2 — cena bieżąca, reguły `literal`, warianty kWh; uzupełnienia §4.2, §4.3, §5; `docs/DECISIONS.md` D-012, D-013) → 0.3.2 (WP2: prąd złącza i stacje zawieszone w §4.0/§4.2 wg real-sample, D-023, D-024).

Ten dokument jest jedynym źródłem prawdy dla projektu. Każda sesja agenta zaczyna pracę od przeczytania go w całości, potem swojego pakietu pracy (sekcja 6) i kontraktów danych (sekcja 4).

---

## 1. Cel

Mapa publicznych ładowarek do aut elektrycznych w Polsce, na której kierowca widzi, **ile zapłaci na danej ładowarce w zależności od posiadanych pakietów/abonamentów/aplikacji** (ad hoc, aplikacje roamingowe, abonamenty sieci) oraz **od jakiego miesięcznego zużycia abonament się opłaca**. To jest wyróżnik projektu — mediany cen ad hoc z EIPA publikują już inne serwisy.

### 1.1 Zakres MVP

- Lokalizacje, złącza (z rodzajem prądu **per złącze**) i moc wszystkich elektrycznych lokalizacji zgłoszonych w EIPA.
- Cena ad hoc z EIPA dla każdego punktu (z datą `ts`), interpretowana wg `data/adhoc_interpretation.json`.
- Ceny pakietowe dla **2–3 sieci i 4–6 taryf** (propozycja w §9 pkt 2–3).
- Wybór „moich pakietów” (w przeglądarce, bez kont), porównanie cen na stacji, „najtaniej w okolicy”, próg opłacalności abonamentu.
- Data weryfikacji przy każdej cenie pakietowej, zastrzeżenie o orientacyjnym charakterze cen.
- Automatyczna aktualizacja EIPA **raz na dobę** (stacje + ceny ad hoc).
- Przypomnienie (GitHub Issue) o taryfach nieweryfikowanych dłużej niż 45 dni.

### 1.2 MVP+ (faza F4)

Statusy wolna/zajęta odświeżane co ~15 min (orientacyjne, opóźnienie do ok. 30 min).

### 1.3 Poza zakresem MVP (F5 lub nigdy)

Radar zmian treści cenników, zgłoszenia cen od użytkowników, krótkie promocje („okazje”), PWA, konta, aplikacje natywne, kraje poza Polską, migracja na VPS/bazę danych. **Nigdy:** automatyczne pobieranie danych z aplikacji mobilnych lub niepublicznych API dostawców.

---

## 2. Architektura (wariant statyczny)

Brak serwera aplikacji. Całość działa na GitHubie, repozytorium **publiczne** (Actions i Pages bez kosztów).

```
EIPA ──► GitHub Actions (cron) ──► importer (Python, stdlib) ──► site/data/*.json ──┐
                                                                                   ├─► GitHub Pages
data/*.json (taryfy, sieci, interpretacja ad hoc — edytowane ręcznie przez PR) ────┘        │
                                                                                            ▼
                                                           przeglądarka: mapa + silnik cen (JS)
```

Zasady:
- **Przeglądarka liczy ceny pakietowe** z ceny bazowej (EIPA) i reguł taryf. Serwer tylko publikuje dane.
- **Bez kroku budowania frontendu.** Czysty HTML/CSS/JS (moduły ES). Biblioteki (Leaflet 1.9.x, Leaflet.markercluster 1.x) **skopiowane do `web/vendor/`** z plikami licencji — bez CDN w runtime.
- **Importer w runtime tylko na bibliotece standardowej Pythona 3.12.** W CI/testach dopuszczalne przypięte narzędzia (`jsonschema`) z `requirements-dev.txt`.
- **Dane generowane nie są commitowane.** Workflow buduje `site/` i publikuje przez `actions/upload-pages-artifact` + `actions/deploy-pages`.
- **Ostatnia dobra wersja:** jeśli import nie przejdzie kontroli jakości, nie publikujemy (wyjątek: ręczne `force_publish`).
- Ograniczenia platformy: GitHub Pages ustawia `Cache-Control: max-age=600` (nie zmienimy), cron Actions bywa opóźniony lub pomijany, w publicznym repo harmonogramy wyłączają się po 60 dniach braku aktywności. Projekt musi to znosić (§6 WP6).

### 2.1 Ścieżka migracji (później)

Podział importer → pliki → frontend przenosi się na VPS (cron + nginx) lub bazę z PostGIS bez przepisywania silnika cen i frontendu. Kod nie może być związany z GitHubem poza `.github/`.

---

## 3. Struktura repozytorium

```
mapa-ladowarek/
├── README.md                  # opis, uruchomienie lokalne, jak dodać taryfę
├── Makefile                   # make test — jedna komenda testów dla wszystkich
├── .editorconfig
├── requirements-dev.txt       # tylko CI/testy (jsonschema, przypięte z hashami)
├── docs/
│   ├── PLAN.md                # ten plik
│   ├── REVIEW-plan-v0.1.md    # recenzja wersji 0.1 (archiwum)
│   ├── DECISIONS.md           # dziennik decyzji (data, decyzja, powód)
│   ├── EIPA_ACCESS.md         # opis dostępu do EIPA (bez sekretów) — tworzy właściciel w F0
│   └── TARIFFS_HOWTO.md       # weryfikacja i edycja taryf
├── schemas/                   # JSON Schema (draft 2020-12) dla kontraktów z §4
├── data/                      # dane utrzymywane ręcznie (przez PR)
│   ├── networks.json
│   ├── adhoc_interpretation.json
│   └── tariffs.json
├── importer/
│   ├── config.py              # progi jakości, limity (z komentarzem „skalibrować po F0”)
│   ├── eipa_client.py         # pobieranie (auth wg docs/EIPA_ACCESS.md, limity, retry)
│   ├── transform.py           # EIPA → §4.2, §4.3
│   ├── quality.py             # blokady i flagi jakości
│   ├── validate.py            # walidacja reguł ponad schemat (unikalność, konflikty, specyficzność)
│   ├── list_operators.py      # operatorzy EIPA wg liczby punktów, niezmapowani
│   ├── main.py                # CLI
│   └── tests/
├── fixtures/
│   ├── eipa/real-sample/      # przycięty prawdziwy wycinek EIPA (F0, właściciel)
│   ├── eipa/synthetic/        # syntetyczne dane na wzór real-sample (WP1)
│   ├── eipa/perf/             # duży syntetyczny zbiór do testów wydajności (WP1)
│   ├── site-data/             # przykładowe pliki wyjściowe §4.2–4.3 (WP1)
│   └── pricing-cases.json     # wspólne przypadki testowe dopasowania i cen (WP1, WP4)
├── web/
│   ├── index.html             # z <meta http-equiv="Content-Security-Policy">
│   ├── config.js              # URL kafelków, klucz API, stałe UI
│   ├── app.js
│   ├── pricing.js             # silnik cen (czysty moduł)
│   ├── style.css
│   ├── package.json           # {"type": "module"}, bez zależności
│   ├── vendor/                # Leaflet 1.9.x, markercluster 1.x + LICENSE
│   └── tests/
└── .github/workflows/
    ├── ci.yml
    ├── publish.yml
    ├── stale-tariffs.yml
    └── keepalive.yml
```

---

## 4. Kontrakty danych

Kontrakty są wiążące. Zmiana kontraktu = osobny PR aktualizujący schemat, ten plik i wszystkich konsumentów.

### 4.0 Konwencje

- UTF-8, JSON. Czas danych w ISO 8601, UTC. Okna czasowe w taryfach (godziny) w czasie lokalnym **Europe/Warsaw** (z uwzględnieniem DST).
- Ceny w PLN **brutto**, jako liczby. Jeśli źródło podaje netto, przelicza człowiek przy wpisie (`prices_include_vat` musi być `true`). Czy ceny w EIPA są brutto — do potwierdzenia w F0.
- Moc w kW. Identyfikatory EIPA jako liczby całkowite; jako klucze słowników JSON — stringi dziesiętne.
- Tylko stacje elektryczne (`station.type == "E"`), bez stacji zawieszonych (`suspended: true`, D-024); punkty bez złącza elektrycznego są pomijane i liczone w raporcie jakości.
- **Wszystkie teksty z EIPA i plików ręcznych są niezaufane** — renderowane wyłącznie jako tekst, URL-e tylko `https:`.

### 4.1 Wejście: EIPA

Pliki po rejestracji: `dictionary.json`, `operator.json`, `pool.json`, `station.json`, `point.json`, `dynamic.json`, każdy z tablicą `data` i znacznikiem `generated` (opis: https://eipa.udt.gov.pl/reader/docs). Godzinowy limit pobrań. Istotne pola:
- `pool`: lokalizacja (baza), współrzędne, `accessibility` = wskazówki dojazdu, `operating_hours` (`weekday` 1–7, `from_time`/`to_time`), `closing_hours` (czasowe wyłączenia).
- `station`: `type` E/G/H, opcjonalne własne współrzędne.
- `point`: `charging_solutions[].mode` → słownik `charging_mode` (np. `Mode1-AC-1p`, nazwa zawiera AC/DC), `connectors[].power` (kW).
- `dynamic`: `prices[]` (`price` PLN, `unit` np. `kWh`/`min`, opcjonalny `literal`, `ts`) — ceny dla klientów **bez umowy**; `status` (tylko elektryczne, nie zawsze obecny): `availability` 1/0, `status` 1 wolny / 0 zajęty.

**Dostęp (ustalony 2026-12-06, szczegóły w `docs/EIPA_ACCESS.md`):** adresy `https://eipa.udt.gov.pl/reader/export-data/{resource}/{EIPA_HASH}`, gdzie `resource` ∈ `operator`, `pool`, `station`, `point`, `dictionary`, `dynamic`, a `EIPA_HASH` to klucz w sekrecie repozytorium. Limity: dane statyczne 10 pobrań/h (zakładamy łącznie dla 5 plików), dane dynamiczne 240 pobrań/h; przekroczenie blokuje dostęp do końca godziny.

**Ustalenia z pierwszego pobrania (szczegóły w `docs/EIPA_ACCESS.md`) — wiążące dla WP1/WP2:** ceny są stringami; `prices[]` zawiera historię (cena bieżąca = wpisy z najnowszym `ts`), warianty (dzień/noc, AC/DC bez opisu, okna godzinowe) i warunki w `literal`; `dictionary` nie ma opakowania `data`; brak kompresji; pobieranie działa tylko z runnerów GitHub Actions. Interpretacja wariantów i `literal` należy do `data/adhoc_interpretation.json` (§4.5), który musi obsłużyć także dopasowanie po `literal` i wybór wariantu AC/DC.

W F0 właściciel wykonuje pierwsze ręczne pobranie i:
1. uzupełnia brakujące pozycje w `docs/EIPA_ACCESS.md` (rozmiary, `Content-Encoding`, czy ceny są brutto, przykładowy rekord każdego pliku);
2. commituje przycięty prawdziwy wycinek (30–50 lokalizacji z kilku sieci, w tym GreenWay i Powerdot) do `fixtures/eipa/real-sample/`;
3. sprawdza pliki DATEX II wskazane przez Krajowy Punkt Dostępowy GDDKiA (`eipa.udt.gov.pl/static/datex/datex_energy.xml`, `datex_status.xml`) jako możliwą alternatywę bez rejestracji; wynik w `DECISIONS.md`;
4. sprawdza warunki ponownego wykorzystania danych EIPA (regulamin konta, wymagana atrybucja).

**WP2 nie startuje bez `docs/EIPA_ACCESS.md` i `real-sample`.**

### 4.2 Wyjście: `site/data/stations.json` (raz na dobę)

GeoJSON `FeatureCollection`. Jedna `Feature` = jedna **baza (`pool`)**, współrzędne z bazy, geometria `Point` [lon, lat]. Wyjątek: stacja z własnymi współrzędnymi odległymi od bazy o > 200 m staje się osobną Feature (`kind: "station"`, `id` = id stacji).

```json
{
  "type": "FeatureCollection",
  "features": [{
    "type": "Feature",
    "geometry": {"type": "Point", "coordinates": [21.0122, 52.2297]},
    "properties": {
      "id": 12345,
      "kind": "pool",
      "pool_id": 12345,
      "station_ids": [222, 223],
      "name": "Biedronka Warszawa ul. Przykładowa 1",
      "address": "ul. Przykładowa 1, 00-001 Warszawa",
      "city": "Warszawa",
      "province": "mazowieckie",
      "operator_id": 678,
      "operator_name": "Powerdot Poland Sp. z o.o.",
      "network_id": "powerdot",
      "directions": "wjazd od ul. Bocznej",
      "opening_hours": [{"weekday": 1, "from": "00:00", "to": "24:00"}],
      "closed_until": null,
      "suspect": false,
      "points": [{
        "id": 98765,
        "currents": ["AC", "DC"],
        "max_power_kw": {"AC": 43, "DC": 150},
        "connectors": [
          {"type": "CCS2", "current": "DC", "power_kw": 150, "cable_attached": true},
          {"type": "Type2", "current": "AC", "power_kw": 43, "cable_attached": true}
        ]
      }]
    }
  }]
}
```

- `network_id`: wg §4.4; `null`, gdy operator niezmapowany.
- `pool_id`: id bazy EIPA (dla `kind: "pool"` równe `id`) — potrzebne do `match.pool_ids` taryf także dla Feature `kind: "station"`.
- `suspect`: wynik kontroli sensowności lokalizacji (współrzędne poza Polską lub zamienione, §6 WP2); UI pokazuje ostrzeżenie.
- `current` złącza: złącza jednoprądowe (CCS, CHAdeMO, gniazdo Type 2, Type 1, domowe…) decydują same; pozostałe (Type 2 z kablem, Tesla…) wg słownika `charging_mode` punktu (nazwa zawiera „AC”/„DC”), gdy wskazuje jeden prąd, inaczej moc > 43 kW = DC (D-023). Reguła opisana w README importera.
- `connectors[].type`: słownik `CCS2`, `CCS1`, `CHAdeMO`, `Type2`, `Type1`, `Tesla`, `Domestic`, `IEC309`, `MCS`, `Other` (mapowanie z `connector_interface` EIPA: `docs/DECISIONS.md` D-016).
- Schematy JSON wszystkich plików z §4.2–4.6 oraz `meta.json`, `network_stats.json`, `quality.json`: `schemas/*.schema.json`.
- Metadane w osobnym `site/data/meta.json`: `{"stations_generated_at", "dynamic_generated_at", "source": "EIPA (UDT)", "eipa_generated": {...}}`.

### 4.3 Wyjście: `site/data/dynamic.json` (MVP: raz na dobę; MVP+: co ~15 min)

```json
{
  "points": {
    "98765": {
      "availability": 1,
      "status": 0,
      "status_ts": "2026-12-05T21:37:12Z",
      "adhoc": [
        {"price": 3.14, "unit": "kWh", "literal": null, "ts": "2026-11-20T10:00:00Z", "suspect": false},
        {"price": 0.40, "unit": "min", "literal": null, "ts": "2026-11-20T10:00:00Z", "suspect": false},
        {"price": 2.52, "unit": "kWh", "literal": "0.50 zł/min (naliczany po 75 min)", "ts": "2024-01-24T08:28:14Z",
         "suspect": true, "lit_rule": "idle-fee-after-min", "params": {"per_min": 0.5, "from_min": 75}}
      ]
    }
  }
}
```

- `adhoc` zawiera tylko cenę bieżącą (historia usunięta wg §4.5 `current_price`); `price` jest liczbą (w EIPA string), `unit` ∈ `kWh` | `min` | `null`, pusty `literal` ⇒ `null`.
- `lit_rule`/`params` — tylko gdy `literal` pasuje do reguły z §4.5 `literal_rules` (pola pomijane w pozostałych wpisach, żeby plik był mniejszy).
- `availability`/`status`/`status_ts` mogą być `null` (brak obiektu status w EIPA).
- Brak ceny ad hoc ⇒ `adhoc: []` (UI: „brak ceny w EIPA”).
- `suspect: true` — wynik kontroli sensowności (§6 WP2); UI pokazuje ostrzeżenie.
- Status starszy niż `STATUS_MAX_AGE_MIN` (domyślnie 60) UI traktuje jako „nieznany”.
- UI pobiera plik z parametrem `?v=<meta.dynamic_generated_at>` i nie częściej niż co 10 min.
- Jeśli plik > 5 MB, WP2 proponuje podział (decyzja w `DECISIONS.md`).

### 4.4 Ręczne: `data/networks.json`

```json
{
  "networks": [
    {
      "id": "greenway",
      "name": "GreenWay",
      "website": "https://greenwaynetwork.com",
      "eipa_operator_ids": [111],
      "eipa_operator_name_patterns": [{"pattern": "greenway", "flags": "i"}],
      "own_operator_ids": [111]
    }
  ]
}
```

- Dopasowanie (tylko w Pythonie, w importerze): najpierw `eipa_operator_ids`, potem wzorce nazw. Dwie sieci pasujące do jednego operatora = błąd walidacji.
- `own_operator_ids` rozróżnia stacje własne sieci od partnerskich (np. plany GreenWay działają tylko na stacjach własnych).

### 4.5 Ręczne: `data/adhoc_interpretation.json` (wersja 2)

EIPA podaje ceny jako stringi, miesza w `prices[]` historię, warianty i warunki zapisane wolnym tekstem (`literal`). Ten plik mówi importerowi, jak wybrać cenę bieżącą i rozpoznać `literal`, a silnikowi — jak rozumieć wynik. Podział pracy:

- **Importer (tylko Python):** `current_price` (usunięcie historii) i `literal_rules` (dopasowanie wyrażeń regularnych). Wynik dopasowania trafia do `dynamic.json` jako `lit_rule` (id reguły) i `params` (liczby z nazwanych grup). Przeglądarka nigdy nie wykonuje tych wyrażeń.
- **Silnik cen (JS):** znaczenie dopasowania (`effect`), interpretacja zwykłych opłat minutowych (`rules`) i wybór wariantu ceny kWh (`kwh_variants`).

```json
{
  "version": 2,
  "current_price": {
    "mode": "latest_group", "window_s": 60,
    "overrides": [{"id": "qwello-per-unit", "network_id": "*", "operator_ids": [408], "mode": "latest_group_per_unit"}]
  },
  "literal_rules": [
    {"id": "idle-fee-after-min", "network_id": "powerdot", "operator_ids": null, "units": ["kWh"],
     "pattern": "^(?P<per_min>\\d+(?:[.,]\\d+)?) ?zł/min \\(naliczany po (?P<from_min>\\d+) min\\),?$", "flags": "i",
     "effect": {"type": "time_fee", "kind": "idle", "clock": "session_start", "increment_min": 1},
     "examples": [{"literal": "0.50 zł/min (naliczany po 75 min)", "params": {"per_min": 0.5, "from_min": 75}}],
     "counter_examples": ["0.50 zł/min"]},
    {"id": "kwh-day", "network_id": "*", "operator_ids": null, "units": ["kWh"],
     "pattern": "\\bDZIEŃ\\b", "flags": "i", "effect": {"type": "energy", "label": "dzień"},
     "examples": [{"literal": "opłata za kWh DZIEŃ", "params": {}}]}
  ],
  "rules": [
    {"id": "greenway-dc-idle", "network_id": "greenway", "operator_ids": null, "current": "DC", "unit": "min",
     "as": "idle", "from_min": 60, "to_min": null, "clock": "session_start", "increment_min": 1, "cap_pln": null,
     "free_windows": []},
    {"id": "greenway-ac-idle", "network_id": "greenway", "operator_ids": null, "current": "AC", "unit": "min",
     "as": "idle", "from_min": 600, "to_min": null, "clock": "session_start", "increment_min": 1, "cap_pln": null,
     "free_windows": [{"from": "21:00", "to": "07:00"}]}
  ],
  "kwh_variants": [
    {"id": "powerdot-two-prices", "network_id": "powerdot", "operator_ids": null, "strategy": "lower_ac_higher_dc"}
  ],
  "default": {"unit": "min", "as": "unknown"}
}
```

Zakres reguł (wszystkie sekcje): `network_id` (id sieci albo `"*"` = każda, także operator bez sieci) i `operator_ids` (lista id operatorów EIPA albo `null`) — reguły można pisać per sieć albo per operator, także niezmapowany.

**`current_price` (importer).** Cena bieżąca = wpisy, których `ts` jest najwyżej `window_s` sekund starszy od najnowszego `ts` punktu (porównanie chwil, nie napisów). Tryb `latest_group_per_unit` liczy to osobno dla każdej jednostki (np. kWh zaktualizowane w 2026 r., opłaty minutowe z 2024 r.). Identyczne wpisy (cena, jednostka, `literal`) zostają raz. Wpisy z `price: null` i jednostkami innymi niż `kWh`/`min`/`null` są odrzucane przed wyborem (liczone w `quality.json`). `overrides` — najbardziej szczegółowy pasujący wpis (`operator_ids` > `network_id`) zmienia tryb.

**`literal_rules` (importer).** Sprawdzane w kolejności pliku; pierwsza reguła, której zakres pasuje, `units` zawiera jednostkę wpisu, a `re.search(pattern, literal.strip())` znajduje dopasowanie, wygrywa. `flags` osobno (`""` albo `"i"`), flagi wpisane w wzorzec są błędem walidacji. Nazwane grupy tylko: `per_min`, `per_hour` (zamieniane na `per_min = per_hour / 60`), `from_min`, `to_min`, `cap_pln`, `amount`; przecinek dziesiętny dozwolony. `examples` (wymagane) i `counter_examples` sprawdza `importer/validate.py` — także to, że przykład nie jest „przechwycony” przez wcześniejszą regułę.

**`effect` (silnik):**
- `info` — literal bez warunków (np. „See operator's website…”, data zmiany ceny); wpis interpretowany jak bez literal.
- `ignore` — wpis pomijany.
- `energy` (tylko `kWh`) — cena energii; opcjonalnie `current` (`AC`/`DC`: wpis dotyczy tylko tego prądu) i `label` (np. „dzień”, „noc” — do wyświetlenia).
- `time_fee` — opłata czasowa `{kind: idle|time, clock, increment_min, from_min?, to_min?, cap_pln?, free_windows?, current?}`; wartości z `params` mają pierwszeństwo przed stałymi z `effect`. Na wpisie `kWh` cena zostaje ceną energii, a opłata jest „przypięta” do tej ceny (idzie razem z nią przy wyborze wariantu); na wpisie `min` stawką jest `price` wpisu (albo `params.per_min`).
- `session_fee` — opłata startowa (kwota = `params.amount` albo `price`).
- `min_session_cost` — minimalna kwota sesji (kwota = `params.amount` albo `price`).

**`rules` (silnik).** Interpretacja wpisów `unit: "min"` bez efektu (albo z `info`): wybór reguły o najwyższej specyficzności 4·(`operator_ids` ustawione) + 2·(`network_id` ≠ `*`) + 1·(`current` ≠ `any`); równa specyficzność i nakładający się zakres = błąd walidacji. Brak reguły ⇒ `default` (`unknown`).
- `as`: `idle` (postojowa) | `time` (za czas ładowania) | `unknown`. `clock`: `session_start` | `charging_end`.
- Składnik `unknown` ⇒ silnik zwraca cenę za kWh z `reason: "adhoc_time_fee_uninterpreted"`, UI pokazuje gwiazdkę i oryginalny `literal`.
- Niepusty `literal` ceny kWh bez pasującej reguły ⇒ cena jest używana, ostrzeżenie `adhoc_literal_uninterpreted` (UI pokazuje `literal`).

**`kwh_variants` (silnik).** Więcej niż jedna różna cena `kWh` dla danego prądu ⇒ silnik zwraca zakres (`per_kwh_range`), nie wybiera po cichu — to zachowanie domyślne (`strategy: "range"`). Jawna opcja per sieć/operator: `lower_ac_higher_dc` — gdy punkt ma oba prądy i dokładnie dwie ceny kWh bez przypisanego prądu, niższa = AC, wyższa = DC; wynik niesie ostrzeżenie `adhoc_variant_strategy_applied`. Ceny z `effect.current` mają prąd przypisany wprost.

**`adhoc_override`** (taryfa w `tariffs.json`, §4.6) ma pierwszeństwo przed tym plikiem: gdy jej reguła pasuje do (punkt, prąd, złącze), cena ad hoc pochodzi z niej (także jako baza dla `same_as_adhoc`, `percent_of_adhoc`, `adhoc_plus`).

Pełna semantyka silnika (kolejność opłat, ostrzeżenia, koszt sesji) jest zapisana w `fixtures/pricing-cases.json` (`conventions`) i sprawdzona implementacją referencyjną `tools/pricing_reference.py`. Uzasadnienie zmian względem wersji 1: `docs/DECISIONS.md` D-012.

### 4.6 Ręczne: `data/tariffs.json` — model taryf

Taryfa = sposób płacenia dostępny dla kierowcy. Silnik dodatkowo tworzy syntetyczną taryfę `id: "adhoc"` z danych EIPA i §4.5 — nie wpisujemy jej ręcznie.

```json
{
  "tariffs": [{
    "id": "greenway-plus",
    "provider": "GreenWay",
    "name": "Energia Plus",
    "kind": "subscription",
    "monthly_fee": 29.99,
    "currency": "PLN",
    "prices_include_vat": true,
    "included_kwh": null,
    "discount_cap_kwh": null,
    "trial_months": 0,
    "min_commitment_months": 1,
    "valid_from": "2026-05-01",
    "valid_to": null,
    "source_url": "https://greenwaynetwork.com/…pdf",
    "source_type": "pdf",
    "verified_at": "2026-12-05",
    "verified_by": "właściciel",
    "notes": "Tylko stacje własne GreenWay. Plan na jeden pojazd.",
    "rules": [{
      "id": "dc",
      "match": {
        "networks": ["greenway"],
        "own_stations_only": true,
        "pool_ids": null,
        "connector_types": null,
        "current": "DC",
        "power_kw_min": null,
        "power_kw_max": null,
        "exclude_pool_ids": [],
        "schedule": null
      },
      "energy": {"type": "fixed_per_kwh", "value": 2.40},
      "session_fee": 0,
      "time_fees": [{
        "kind": "idle", "per_min": 0.40, "from_min": 60, "to_min": null,
        "clock": "session_start", "increment_min": 1, "cap_pln": null, "free_windows": []
      }],
      "adhoc_time_fees": "ignore"
    }]
  }]
}
```

Pola taryfy:
- `kind`: `payg` (aplikacja bez opłaty stałej) | `subscription` | `membership` (opłata stała bez rabatu energii) | `adhoc_override` (reguły zastępują interpretację ad hoc dla wskazanych sieci, gdy dane EIPA są błędne, a właściciel ma cennik).
- `currency`: w MVP tylko `"PLN"`. `prices_include_vat`: wymagane, w MVP tylko `true`. `monthly_fee` brutto.
- `included_kwh`, `discount_cap_kwh`: limity abonamentu; break-even je uwzględnia.
- `trial_months`, `min_commitment_months`: informacyjne; break-even liczony bez okresu próbnego.
- `source_type`: `website` | `pdf` | `press` | `in_app` | `user_report`.

Pola reguły:
- `id` — wymagane, unikalne w taryfie.
- `match.networks`: lista id sieci albo `"*"` (wszystkie). `match.current`: `"AC"` | `"DC"` | `"any"`. `match.own_stations_only`: dopasuj tylko stacje własne sieci (`own_operator_ids`).
- `match.pool_ids`: lista `pool_id` albo `null` — reguła dla konkretnych lokalizacji (ceny różne per stacja, np. Electroverse na Power Dot).
- `match.connector_types`: lista typów złącza (np. `["CCS2"]`, `["CHAdeMO"]`) albo `null` — ceny zależne od złącza (np. Power Dot CCS vs CHAdeMO).
- `match.power_kw_min/max`: przedział **półotwarty `[min, max)`**, porównywany z mocą **złącza** danego prądu.
- `match.schedule`: w MVP zawsze `null` (walidator odrzuca inne wartości); format na przyszłość: `[{"weekdays": [1..7], "from": "HH:MM", "to": "HH:MM"}]`.
- `energy.type`:
  - `fixed_per_kwh` — `value` PLN/kWh;
  - `same_as_adhoc`;
  - `percent_of_adhoc` — `value` w % względem ceny ad hoc za kWh (np. `-20`);
  - `adhoc_plus` — cena ad hoc + `value` PLN/kWh, opcjonalnie `min`/`max`;
  - `percent_of_tariff` — `base_tariff` (id innej taryfy) i `value` w %. Przykład: subskrypcja Electroverse jako rabat od taryfy `electroverse-payg`.
- `time_fees`: lista progów `{kind: idle|time, per_min, from_min, to_min, clock, increment_min, cap_pln, free_windows}`.
- `adhoc_time_fees`: **wymagane**, `"inherit"` (doliczaj opłaty minutowe ad hoc z EIPA) | `"ignore"`.

**Wybór reguły:** dla trójki (punkt, prąd, złącze) bierzemy pasującą regułę o najwyższej specyficzności = 16·(`pool_ids` ustawione) + 8·(sieć ≠ `*`) + 4·(prąd ≠ `any`) + 2·(`connector_types` ustawione) + 1·(ograniczony przedział mocy). Dwie pasujące reguły o równej specyficzności i nakładających się warunkach = **błąd walidacji** (WP1). Brak pasującej reguły ⇒ taryfa niedostępna na tym punkcie.

**Świeżość:** `verified_at` starsze niż 45 dni ⇒ ostrzeżenie w UI i issue; starsze niż 90 dni ⇒ cena szara, nie bierze udziału w „najtaniej w okolicy”.

**Weryfikacja taryf aplikacyjnych** (`source_type: in_app`, `percent_of_*`, `adhoc_plus`): właściciel porównuje cenę w aplikacji z wyliczeniem silnika na 3–5 konkretnych stacjach; wynik (data, `pool_id`, cena w aplikacji) zapisuje w `notes`. Bez tego taryfa nie wchodzi do MVP.

---

## 5. Silnik cen

Moduł `web/pricing.js`, czysty (bez DOM, bez sieci, bez `Date.now()` — czas przekazywany jawnie), testowany w Node (`node --test`).

```js
priceForPoint(point, current, adhocPrices, tariff, {now, interpretation, tariffsById, connector})
  → { available, per_kwh, per_kwh_range, time_fees, session_fee, min_session_cost, rule_id, reason, warnings[] }

sessionCost(priceResult, {kwh, minutes, start_local}) → number | null

breakEvenKwhPerMonth(subscription, baseline, priceContext) → number | null
  // priceContext: konkretny punkt LUB mediana cen ad hoc sieci (z site/data/network_stats.json)
  // null = abonament nigdy się nie opłaca

rankTariffs(point, current, adhocPrices, tariffs, {kwh, minutes, userTariffIds, now}) → posortowana lista
```

Wymagania:
- Reguła taryfy wybierana dla trójki (punkt, prąd, złącze) — złącze (`type`, `power_kw`) w opcji `connector`. `min_session_cost` = minimalna kwota sesji z EIPA (§4.5, `null` gdy brak); `sessionCost` zwraca `max(koszt, min_session_cost)`.
- Kody `reason` i `warnings`, kolejność `time_fees`, model sesji i wzory break-even: `fixtures/pricing-cases.json` → `conventions` (implementacja referencyjna: `tools/pricing_reference.py`).
- Obliczenia na pełnej precyzji, zaokrąglenie (2 miejsca) tylko przy wyświetlaniu.
- Minuty z kWh, gdy użytkownik nie poda czasu: `minutes = kwh / min(moc złącza, moc auta) × 60 × k` (k domyślnie 1,25 dla DC, 1,05 dla AC; konfigurowalne). Moc auta AC/DC ustawia użytkownik w UI.
- `valid_from/valid_to` sprawdzane względem `now`.
- `percent_of_tariff` rozwiązywany rekurencyjnie z ochroną przed cyklem (cykl = błąd walidacji w WP1).
- Break-even pokazywany dla wybranego punktu **oraz** dla mediany sieci (importer liczy `network_stats.json`: mediana ceny ad hoc kWh per sieć i prąd).
- Wspólne przypadki testowe w `fixtures/pricing-cases.json` (wejście + oczekiwany wynik), w tym granice mocy 49,9 / 50 / 150 kW, równa specyficzność, brak ceny ad hoc, nieinterpretowana opłata minutowa, okno bez opłaty postojowej przechodzące przez północ, `increment_min`, `cap_pln`, taryfa nieważna, break-even `null`. Używane przez testy JS (WP4) i walidator Python (WP1).

---

## 6. Pakiety pracy (WP)

Każdy WP realizuje jedna sesja agenta (o ile nie zaznaczono inaczej). Dostarczenie: gałąź `wpN-krotka-nazwa`, pull request, zielone CI. Agent nie ma sekretów ani dostępu do prawdziwego EIPA — pracuje na fixtures.

| WP | Nazwa | Zależy od | Wykonawca |
|---|---|---|---|
| WP0 | Szkielet repo + CI | — | agent |
| WP1 | Kontrakty: schematy, walidacja reguł, fixtures (na wzór real-sample), site-data, pricing-cases | WP0, F0 | agent |
| WP2 | Importer EIPA (+ list_operators, jakość, network_stats) | WP1 | agent |
| WP3 | Mapowanie operatorów → sieci | WP2, F0 | właściciel (+ agent na zacommitowanej liście operatorów) |
| WP4 | Silnik cen | WP1 | agent |
| WP5 | Frontend mapy | WP1, WP4 | agent |
| WP6 | Publikacja (Actions + Pages), import dobowy | WP2, WP5 | agent + właściciel |
| WP6b | Statusy co ~15 min (MVP+) | WP6 | agent |
| WP7 | Przypomnienia o nieświeżych taryfach | WP1 | agent |
| WP8 | Pierwsze dane taryf + interpretacja ad hoc | WP1, decyzje §9 pkt 2–3 | właściciel + agent |
| WP10 | Dokumentacja, zastrzeżenia, „O projekcie” | WP5 | agent |
| WP11 | QA całości + review bezpieczeństwa | WP6 | agent bez kontekstu |
| WP9 | Zgłoszenia użytkowników | F5 | — |
| WP12 | Radar zmian treści cenników | F5 | — |

### WP0 — Szkielet repo + CI
- Struktura z §3 (moduły z docstringami), README (uruchomienie lokalne: `python -m http.server -d web`), `.editorconfig`, `Makefile` z `make test`, `web/package.json` z `"type": "module"`, testy-zaślepki (Python i Node), `requirements-dev.txt`.
- `ci.yml`: przy PR i push do `main` — `make test` (unittest, `node --test`, walidacja `data/*.json`). `actions/setup-python` 3.12, `actions/setup-node` 22. Wszystkie akcje przypięte do SHA. `permissions: contents: read`.
- `web/index.html` z meta CSP ograniczającym skrypty i style do `'self'`, obrazy do `'self'` + domena kafelków.
- **Gotowe gdy:** CI przechodzi na PR z pustym szkieletem; `make test` działa lokalnie.

### WP1 — Kontrakty
- JSON Schemy dla §4.2–4.6, `meta.json`, `network_stats.json`, `quality.json` (oneOf tam, gdzie pola zależą od typu).
- `importer/validate.py`: reguły ponad schemat — unikalność id taryf, reguł i sieci; konflikty dopasowań operatorów; odwołania `networks`, `base_tariff`; cykle `percent_of_tariff`; konflikty specyficzności reguł (§4.6); `valid_from <= valid_to`; `currency == PLN`, `prices_include_vat == true`, `schedule == null`.
- Fixtures: `eipa/synthetic/` (min. 30 lokalizacji na wzór `real-sample`: różne sieci, punkty AC+DC, bez ceny, z opłatą minutową, bez statusu, stacja gazowa do odfiltrowania, nazwa z HTML `<img src=x onerror=alert(1)>`); `eipa/perf/` (generator ~8 tys. lokalizacji / ~14 tys. punktów); `site-data/` (poprawne przykładowe wyjścia §4.2–4.3 + meta, network_stats, quality); `pricing-cases.json` (§5).
- Przykładowe `data/*.json` oznaczone `"verified_by": "PRZYKŁAD"`.
- **Gotowe gdy:** wszystkie pliki przechodzą walidację; celowo zepsute przykłady w testach są odrzucane z czytelnym komunikatem.

### WP2 — Importer EIPA
- `eipa_client.py`: dostęp wg `docs/EIPA_ACCESS.md`; klucz tylko ze zmiennej `EIPA_HASH`; timeouty; **bez automatycznych ponowień dla plików statycznych** (limit 10/h), najwyżej 2 ponowienia dla `dynamic`; po wykryciu blokady limitu — zakończenie bez publikacji; URL-e w logach maskowane.
- `transform.py`: EIPA → §4.2, §4.3, `meta.json`, `network_stats.json`; filtr `station.type == "E"`; prąd per złącze ze słownika `charging_mode`; Feature per pool (+ wyjątek > 200 m); `network_id` wg §4.4.
- `quality.py`:
  - blokady: plik nie przechodzi schematu; liczba lokalizacji spadła o > `QUALITY_MAX_DROP_PCT` (domyślnie 10) względem `--previous-dir` (gdy brak — ostrzeżenie bez blokady); udział punktów ze statusem spadł o > 20 pp;
  - flagi bez blokady (`suspect: true`): współrzędne poza Polską (49,0–54,9 N, 14,1–24,2 E) lub zamienione, cena kWh poza 0,5–6 zł, cena min poza 0–3 zł, `ts` ceny > 365 dni;
  - raport `site/data/quality.json`: liczby lokalizacji/punktów, % z ceną ad hoc, % zmapowanych operatorów, liczba odfiltrowanych i podejrzanych, lista 30 największych niezmapowanych operatorów, czy użyto `force_publish`.
- `list_operators.py`: operatorzy wg liczby punktów, z oznaczeniem zmapowanych.
- CLI: `python -m importer.main --out site/data [--fixtures DIR] [--previous-dir DIR] [--only dynamic|--all] [--force-publish]`.
- **Gotowe gdy:** testy na `synthetic` i `real-sample` przechodzą; wynik przechodzi schematy; README z checklistą pierwszego prawdziwego uruchomienia.

### WP3 — Mapowanie operatorów → sieci (właściciel)
- Na podstawie `list_operators.py` uruchomionego na prawdziwych danych właściciel uzupełnia `data/networks.json` (agent może pomóc, jeśli lista id+nazwa operatorów zostanie zacommitowana).
- **Gotowe gdy:** 30 największych operatorów EIPA (wg liczby punktów) jest zmapowanych albo świadomie oznaczonych jako bez sieci, z komentarzem w PR.

### WP4 — Silnik cen
- Wg §5 i §4.5–4.6. Bez zależności. Testy w `web/tests/` korzystają z `fixtures/pricing-cases.json` plus własne.
- **Gotowe gdy:** wszystkie przypadki z `pricing-cases.json` przechodzą; README z przykładem użycia.

### WP5 — Frontend mapy
- Leaflet 1.9.x + markercluster 1.x z `web/vendor/` (z licencjami), `chunkedLoading`. Kafelki z `web/config.js`; na czas developmentu standardowe OSM z atrybucją, bez prefetchu, z rozsądnym `maxZoom`; dostawca produkcyjny wg §9 pkt 5.
- Funkcje: klastrowanie; filtry AC/DC, min. moc, sieć; panel „Moje pakiety” (taryfy + moc ładowania auta AC/DC, zapis w `localStorage` w try/catch); panel stacji z tabelą cen dla wszystkich taryf dostępnych na punkcie, osobno dla AC i DC, gdy punkt ma oba prądy (moje wyróżnione); koszt sesji (suwak kWh); break-even (punkt i mediana sieci); „najtaniej w okolicy” (środek mapy domyślnie; geolokalizacja **tylko po kliknięciu**, z obsługą odmowy, współrzędnych nie zapisujemy) w promieniu 10/25/50 km; oznaczenia: cena nieświeża (45/90 dni), `suspect`, nieinterpretowana opłata minutowa (gwiazdka + oryginalny tekst); stopka z datą danych i źródłami; baner, gdy stacje starsze niż 48 h (w MVP+: statusy starsze niż 2 h).
- Bezpieczeństwo: wszystkie teksty z danych przez `textContent` (żadnego `bindPopup` z HTML z danych); URL-e tylko `https:`.
- Dostępność: klawiatura, kontrast, polski interfejs.
- **Gotowe gdy:** działa na `fixtures/site-data` i na zbiorze `perf`; Lighthouse (mobile, throttling 4G) LCP < 3 s na zbiorze `perf`; fixture z HTML w nazwie stacji wyświetla się jako tekst; brak błędów w konsoli.

### WP6 — Publikacja (import dobowy)
- `publish.yml`: cron dobowy (np. `17 2 * * *`, unikać pełnych godzin) + `workflow_dispatch` z wejściem `force_publish`.
- Jedna grupa `concurrency` z `queue: max`, bez `cancel-in-progress`.
- Poprzednia publikacja pobierana z opublikowanej strony do `--previous-dir`.
- Budowa `site/` = `web/` + `data/` + wynik importera; deploy przez `actions/deploy-pages`.
- Błąd jakości ⇒ brak deployu + otwarcie/aktualizacja issue „Import nieudany”. Pełny import starszy niż 48 h ⇒ issue.
- `permissions`: `contents: read`, `pages: write`, `id-token: write`, `issues: write`; sekrety EIPA tylko w kroku importu.
- `keepalive.yml`: raz w miesiącu wywołuje API „enable workflow” dla `publish.yml` (`permissions: actions: write`).
- **Gotowe gdy (agent):** workflow przechodzi na fixtures w trybie testowym. **Gotowe gdy (właściciel):** po dodaniu sekretów ręczne uruchomienie publikuje stronę, a cron działa 48 h bez interwencji.

### WP6b — Statusy co ~15 min (MVP+, F4)
- Drugi cron `7-59/15 * * * *` z `--only dynamic`; job sam robi pełny import, gdy `meta.stations_generated_at` jest starszy niż 24 h. Częstotliwość dopasowana do limitu EIPA.
- UI: odświeżanie co 10 min z `?v=`, „statusy z HH:MM”, status starszy niż 60 min = nieznany.

### WP7 — Przypomnienia o nieświeżych taryfach
- `stale-tariffs.yml` (raz na dobę): dla taryf z `verified_at` > 45 dni otwiera lub aktualizuje issue z etykietą `taryfy` (bez duplikatów), z listą taryf, źródłami i datą weryfikacji.
- **Gotowe gdy:** testy na przykładowych danych; uruchomienie ręczne tworzy poprawne issue.

### WP8 — Pierwsze dane taryf + interpretacja ad hoc
- Materiał wejściowy: `docs/research/tariffs-mvp.md`.
- Agent (z dostępem do sieci, z poszanowaniem `robots.txt` i regulaminów stron): zbiera publiczne cenniki sieci z MVP, przygotowuje PR z taryfami (`source_type` ≠ `in_app`) i `data/adhoc_interpretation.json` z linkami do źródeł.
- Właściciel: taryfy z aplikacji (Electroverse, Elocity itp.) wpisuje sam wg `docs/TARIFFS_HOWTO.md`, w tym porównanie na 3–5 stacjach (§4.6).
- **Gotowe gdy:** każda taryfa MVP ma źródło, datę weryfikacji, przechodzi walidację; taryfy aplikacyjne mają zapis porównania.

### WP10 — Dokumentacja i formalności
- Strona „O projekcie”: źródła (EIPA/UDT, OpenStreetMap / dostawca kafelków), zastrzeżenie o orientacyjnych cenach i opóźnieniu statusów, brak cookies (tylko `localStorage` na urządzeniu), geolokalizacja tylko na żądanie, kontakt, ścieżka korekty cen.
- `TARIFFS_HOWTO.md`, `DECISIONS.md`, README.
- Lista spraw do konsultacji prawnej przed szerszym upublicznieniem (warunki EIPA, regulamin usługi elektronicznej, znaki towarowe, odpowiedzialność za ceny).

### WP11 — QA i review bezpieczeństwa (agent bez kontekstu)
- Przegląd względem planu; testy na publicznie opublikowanych `site/data/*.json` (pobieranie z Pages dozwolone); wycieki sekretów w logach i artefaktach; minimalne `permissions`; przypięcie SHA i wersji `vendor/`; XSS; CSP; prywatność.

---

## 7. Fazy i kolejność

| Faza | Zawartość | Równolegle? |
|---|---|---|
| F0 Przygotowanie (właściciel) | Decyzje §9 pkt 1–3, 7; repo publiczne, Pages, ochrona `main`; rejestracja EIPA; pierwsze ręczne pobranie → `docs/EIPA_ACCESS.md` + `fixtures/eipa/real-sample/`; sprawdzenie DATEX i warunków EIPA; sekrety | — |
| F1 Fundament | WP0 → WP1 | nie |
| F2 Budowa | WP2, WP4, WP8 równolegle; WP5 po scaleniu WP4 (lub równolegle na zamrożonym API §5) | tak |
| F3 Pierwsza wersja | WP3 (właściciel), WP6 z importem dobowym → **pierwsza publiczna wersja** | częściowo |
| F4 MVP+ | WP6b, WP7, WP10, WP11 | tak |
| F5 Później | WP9, WP12, więcej sieci, okazje, PWA, migracja | — |

**Kamień milowy MVP (koniec F3):** strona publiczna z dobowo odświeżanymi lokalizacjami i cenami ad hoc oraz taryfami 2–3 sieci z datą weryfikacji.

---

## 8. Zasady wspólne dla wszystkich sesji agentów

1. Przeczytaj ten plik, swój WP i kontrakty. Nie zmieniaj kontraktu bez potrzeby; jeśli musisz — osobny commit, aktualizacja schematu i tego pliku, opis w PR.
2. Zero sekretów w kodzie, logach, fixtures i artefaktach. Konfiguracja przez zmienne środowiskowe.
3. Testy offline na fixtures. Wyjątki z dostępem do sieci: WP8 (publiczne cenniki), WP11 (opublikowane dane z Pages).
4. **Nie wolno** pobierać danych z aplikacji mobilnych ani niepublicznych API dostawców — ceny z aplikacji wpisuje człowiek.
5. Python: stdlib w runtime; w CI dopuszczalne przypięte narzędzia z `requirements-dev.txt`. JS: brak zależności npm; biblioteki tylko w `web/vendor/` z licencjami.
6. Dane zewnętrzne i ręczne są niezaufane: renderowanie jako tekst, URL-e tylko `https:`.
7. Akcje GitHub przypięte do SHA; minimalne `permissions`.
8. Gdy plan jest niejednoznaczny: wybierz najprostszy wariant zgodny z kontraktem, zapisz w `DECISIONS.md` i oznacz w PR jako „do potwierdzenia” — zamiast zmieniać kontrakt.
9. Dostarczenie: gałąź `wpN-…`, PR z opisem (co zrobiono, jak sprawdzić, co zostało otwarte).
10. Język: kod i identyfikatory po angielsku, interfejs i dokumentacja dla użytkownika po polsku.

---

## 9. Otwarte pytania (do decyzji właściciela)

1. ~~Odbiorcy~~ — **zdecydowane 2026-12-06:** użytek głównie osobisty, mały ruch. Kafelki OSM z atrybucją, `<meta name="robots" content="noindex">`, bez promocji. Publiczny start — osobna decyzja później.
2. ~~Sieci w MVP~~ — **zdecydowane:** GreenWay, Power Dot (`powerdot`), Orlen Charge.
3. ~~Taryfy w MVP~~ — **zdecydowane:** ad hoc (EIPA; dla Power Dot `adhoc_override`, bo EIPA nieaktualne), plany GreenWay, abonamenty Power Dot 9,99/24,99 zł, Orlen, Electroverse PAYG + subskrypcja Power Dot (−28% od ceny stacji w Electroverse), Elocity na Power Dot. Ustalenia i źródła: `docs/research/tariffs-mvp.md`.
4. ~~Sposób logowania i limit EIPA~~ — ustalone (klucz w URL, 10/h statyczne, 240/h dynamiczne).
5. Dostawca kafelków na produkcję (MapTiler / Stadia / inny). Darmowe plany są niekomercyjne.
6. Częstotliwość statusów w MVP+ (15 min) — zależnie od limitu EIPA.
7. Licencja kodu (np. MIT) i danych ręcznych (np. CC BY 4.0).
8. Czy serwis będzie zbierał darowizny/reklamy? (wpływa na pkt 5)
9. Warunki ponownego wykorzystania danych EIPA (regulamin konta) — wymagana atrybucja?
10. Czy ceny w EIPA są brutto? (przy pierwszym pobraniu)
11. Domena i nazwa projektu (klucze API kafelków ograniczane do domeny).

---

## 10. Ryzyka

| Ryzyko | Wpływ | Mitygacja |
|---|---|---|
| Nieopisany dostęp do EIPA / zmiana formatu lub auth | Import nie działa | F0: `EIPA_ACCESS.md` + real-sample; walidacja schematu; blokada publikacji; issue „Import nieudany” |
| Warunki ponownego wykorzystania danych EIPA nieznane | Ryzyko prawne | F0: sprawdzić regulamin; atrybucja; zastrzeżenie o aktualności |
| Niekompletne lub błędne ceny ad hoc (grosze, zamienione jednostki, stare `ts`) | Złe ceny bazowe i pakietowe | Kontrole sensowności, `suspect`, pokazywanie `ts`, `adhoc_override` |
| Opłaty minutowe opisane tylko tekstem | Zły koszt sesji DC | `adhoc_interpretation.json`, gwiazdka dla nieinterpretowanych |
| Ceny aplikacji roamingowych ≠ ad hoc | Systematycznie błędne porównania | `percent_of_tariff`, `adhoc_plus`, weryfikacja na 3–5 stacjach |
| Ceny pakietowe widoczne tylko w aplikacjach | Praca ręczna, nieaktualność | `verified_at`, progi 45/90 dni, przypomnienia, mało taryf w MVP |
| Opóźnienia/pominięcia/wyłączenie cron; cache Pages 10 min | Nieświeże dane | Import dobowy w MVP, `queue: max`, samonaprawa po 24 h, keepalive, banery świeżości, ścieżka migracji |
| Warunki GitHub Actions/Pages (nadmierne obciążenie, hosting biznesu) | Ograniczenie usługi | Umiarkowana częstotliwość, ścieżka migracji na VPS |
| Duży `dynamic.json` | Wolne ładowanie | Minimalne pola, podział, test wydajności na zbiorze `perf` |
| XSS przez dane operatorów | Przejęcie strony | Renderowanie jako tekst, CSP, test z fixture |
| Kompromitacja akcji GitHub lub bibliotek | Wstrzyknięcie kodu, wyciek sekretu | SHA, vendoring, minimalne `permissions`, sekret tylko w kroku importu |
| Prywatność (geolokalizacja, kafelki, logi IP) | RODO, zaufanie | Geolokalizacja na żądanie, bez zapisu, opis w „O projekcie” |
| Kafelki OSM / niekomercyjne plany dostawców | Blokada mapy | Decyzja §9 pkt 5 i 8 przed publicznym startem, klucz ograniczony do domeny |
| Pojedynczy opiekun, zmęczenie weryfikacją | Nieświeże taryfy | Mało taryf, wygaszanie po 90 dniach |
| Leaflet 2.0 niezgodny z wtyczkami | Zepsuta mapa | Przypięte 1.9.x w `vendor/` |
| Reklamacje sieci, znaki towarowe | Prawne/wizerunkowe | Zastrzeżenia, ścieżka korekty, nazwy zamiast logotypów |
| Istniejąca konkurencja (mediany cen ad hoc) | Mniejsza wartość dodana | Skupienie na cenach pakietowych i break-even |
