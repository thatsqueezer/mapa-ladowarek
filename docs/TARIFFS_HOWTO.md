# Taryfy: weryfikacja i edycja

Instrukcja dla właściciela. Wszystkie taryfy są w jednym pliku: [`data/tariffs.json`](../data/tariffs.json). Model danych: [PLAN.md](PLAN.md) §4.6. Źródła i historia ustaleń: [research/tariffs-mvp.md](research/tariffs-mvp.md).

Zasada: **każda zmiana ceny = nowe `verified_at` i działające `source_url`**. Taryfa z `verified_at` starszym niż 45 dni dostaje ostrzeżenie, starsza niż 90 dni jest wyszarzana.

---

## 1. Sprawdzenie i aktualizacja istniejącej taryfy

1. Otwórz `source_url` taryfy (cennik PDF, strona operatora, artykuł). Jeśli strona zniknęła — poszukaj nowego cennika na stronie operatora albo w comiesięcznym rankingu elektromobilni.pl.
2. Porównaj ceny z regułami w `rules`:
   - `match.current` — `"AC"`, `"DC"` albo `"any"`;
   - `match.connector_types` — np. `["CCS2"]`, `["CHAdeMO"]`, `null` = każde złącze;
   - `energy.value` — cena za kWh **brutto** (z VAT). Jeśli cennik podaje netto, pomnóż przez 1,23;
   - `time_fees` — opłaty za postój / czas: `per_min` (zł/min), `from_min` (od której minuty), `free_windows` (godziny bez opłaty, czas polski).
3. **Ceny bez zmian:** zmień tylko `verified_at` na dzisiejszą datę (`RRRR-MM-DD`) i `verified_by` (np. `"właściciel"`).
4. **Ceny się zmieniły:**
   - wpisz nowe wartości;
   - `valid_from` = data, od której obowiązuje nowy cennik;
   - `source_url` = link do nowego cennika, `source_type` = `pdf` / `website` / `press` (artykuł) / `in_app` (aplikacja) / `user_report`;
   - `verified_at` = dziś, `verified_by` = kto sprawdził;
   - w `notes` dopisz jednym zdaniem, co się zmieniło (np. „XII 2026: DC 2,99 → 2,79”).
5. **Promocja czasowa:** nie zmieniaj taryfy podstawowej. Skopiuj ją jako nową taryfę z nowym `id` (np. `orlen-charge-promo-2027-01`), wpisz ceny promocyjne, `valid_from` = początek, `valid_to` = ostatni dzień promocji. Po tej dacie taryfa sama przestaje działać (przykład: `greenway-plus-promo-15`).
6. Uruchom walidację (punkt 6) i zrób pull request.

## 2. Cena konkretnej stacji (`pool_ids`)

Gdy jedna stacja ma inną cenę niż reszta sieci (np. Electroverse: większość stacji Power Dot DC 2,85, a jedna 3,00):

1. Znajdź `pool_id` stacji (punkt 4).
2. Dodaj do tej samej taryfy nową regułę — skopiuj regułę ogólną i zmień trzy rzeczy: `id`, `match.pool_ids`, cenę:

```json
{
  "id": "dc-ccs-pool-12345",
  "match": {
    "networks": ["powerdot"],
    "own_stations_only": false,
    "pool_ids": [12345],
    "connector_types": ["CCS2"],
    "current": "DC",
    "power_kw_min": null,
    "power_kw_max": null,
    "exclude_pool_ids": [],
    "schedule": null
  },
  "energy": {"type": "fixed_per_kwh", "value": 3.00},
  "session_fee": 0,
  "time_fees": [],
  "adhoc_time_fees": "ignore",
  "notes": "Electroverse 2026-12-06: DC 3,00 zł/kWh (Biedronka …, ul. …)"
}
```

3. Reguła z `pool_ids` zawsze wygrywa z regułą ogólną — nie trzeba niczego usuwać. Kilka stacji o tej samej cenie: `"pool_ids": [12345, 67890]`.
4. Taryfy liczone procentowo od tej taryfy (`percent_of_tariff`, np. subskrypcja Electroverse −28% i Elocity) same przeliczą cenę dla tej stacji.

## 3. Weryfikacja taryfy aplikacyjnej na 3–5 stacjach

Dotyczy taryf z `source_type: "in_app"` oraz liczonych procentowo (`percent_of_tariff`, `percent_of_adhoc`, `adhoc_plus`) — obecnie `electroverse-payg`, `electroverse-powerdot-sub`, `elocity-payg`. Bez tego zapisu taryfa nie powinna trafić do publicznego MVP (PLAN §4.6).

1. Wybierz 3–5 stacji sieci, najlepiej różnych: AC, DC 50 kW z CHAdeMO, DC 120 kW, DC ≥ 150 kW, różne miasta.
2. Dla każdej stacji zapisz: `pool_id` (punkt 4), adres, cenę w aplikacji dla każdego złącza (AC / CCS2 / CHAdeMO), ewentualne opłaty za postój.
3. Na mapie (albo w `notes` taryfy) sprawdź, jaką cenę wylicza strona dla tej samej stacji i złącza.
4. Wpisz wynik do `notes` taryfy — wzór zapisu (liczby i numery zmyślone):
   `Porównanie 2026-12-20 (aplikacja/wyliczone): pool 11111 AC 2,26/2,26, CCS2 2,85/2,85; pool 22222 CHAdeMO 2,74/2,74; pool 33333 CCS2 3,00/2,85 → dodano regułę pool_ids.`
5. Różnica na jednej stacji → reguła `pool_ids` (punkt 2). Różnica na większości stacji → popraw cenę ogólną.
6. **Elocity:** przy okazji sprawdź hipotezę „Elocity ≈ Electroverse × 1,09” — zapisz pary cen Electroverse → Elocity na tych samych stacjach i złączach. Jeśli się nie zgadza, zamień regułę `percent_of_tariff` na ceny stałe (`fixed_per_kwh`) per złącze, jak w `electroverse-payg`.
7. Ustaw `verified_at` = data porównania, `verified_by` = `"właściciel"`.

## 4. Jak znaleźć `pool_id` stacji

`pool_id` to numer lokalizacji (bazy) w EIPA. Sposoby:

- **Plik `stations.json`** — opublikowany razem ze stroną (`<adres strony>/data/stations.json`) albo wygenerowany lokalnie przez importer w `site/data/stations.json`. Wyszukaj po mieście i ulicy:

  ```sh
  python3 -c "
  import json, sys
  data = json.load(open('site/data/stations.json'))
  for f in data['features']:
      p = f['properties']
      text = ' '.join(str(p.get(k) or '') for k in ('name', 'address', 'city'))
      if all(word.lower() in text.lower() for word in sys.argv[1:]):
          print(p['pool_id'], p['network_id'], p['name'], '|', p['address'])
  " Lublin Turystyczna
  ```

  Wynik: `pool_id`, sieć, nazwa i adres, np. `79964 powerdot E.Leclerc Turystyczna | Turystyczna 1, …`.
- **Panel stacji na mapie** — jeśli pokazuje identyfikator lokalizacji, to jest `pool_id`.
- Uwaga: jedna lokalizacja (`pool_id`) może mieć kilka punktów i złączy — reguła z `pool_ids` dotyczy wszystkich, chyba że zawęzisz `connector_types` / `current`.

## 5. Nowa taryfa

1. Skopiuj najbardziej podobną taryfę i zmień `id` (małe litery, cyfry, myślniki; unikalne, nie `adhoc`).
2. `kind`: `payg` (aplikacja bez opłaty stałej, `monthly_fee: 0`), `subscription` (abonament z niższą ceną), `membership` (opłata bez rabatu), `adhoc_override` (tylko gdy EIPA ma złe ceny ad hoc sieci — jedna taka taryfa na sieć).
3. Uzupełnij `monthly_fee`, `trial_months` (miesiące gratis), `min_commitment_months` (0 gdy brak informacji), `valid_from`, `valid_to`, źródło, daty i `rules`.
4. Plany działające tylko na stacjach własnych sieci (np. GreenWay) → `"own_stations_only": true`.
5. `adhoc_time_fees`: `"inherit"` — doliczaj opłaty minutowe z EIPA; `"ignore"` — opłaty tylko z `time_fees` reguły (zalecane, gdy wpisujesz je z cennika).

## 6. Walidacja

W katalogu repozytorium:

```sh
python3 -m importer.validate data/ --strict   # dane ręczne, wpisy „PRZYKŁAD” = błąd
make test                                     # wszystkie testy (to samo sprawdza CI w pull requeście)
```

- `validate … OK — błędy: 0` — można robić pull request.
- Komunikaty `BŁĄD` mówią, który plik, która taryfa i reguła są złe (np. dwie reguły o tej samej specyficzności, odwołanie do nieistniejącej taryfy, `valid_to` przed `valid_from`).
- Po zmianie `data/networks.json` albo `data/adhoc_interpretation.json` uruchom jeszcze `make fixtures` i dołącz zmienione pliki z `fixtures/` do commita.
- Obecnie `--strict` zgłasza błąd dla sieci GreenWay i Orlen w `networks.json` (oznaczenie „PRZYKŁAD” do czasu WP3 — zob. `docs/DECISIONS.md` D-025).

## 7. Gdzie szukać cen

| Sieć / usługa | Źródło |
|---|---|
| GreenWay | cennik PDF na greenwaynetwork.com (obecny: od 01.05.2026), promocje w artykułach elektromobilni.pl |
| Power Dot | aplikacja Power Dot; komunikaty prasowe (abonamenty); ceny stacji różnią się — DC standardowo 3,11, ponad 40% stacji taniej |
| Orlen Charge | https://orlencharge.pl/en/pricing/ (cennik i opłaty postojowe), aktualności Orlen Charge (promocje) |
| Electroverse | aplikacja Electroverse; strona subskrypcji: electroverse.com → „Electroverse subscriptions” |
| Elocity | aplikacja Elocity |
| Przegląd rynku | elektromobilni.pl — comiesięczny „Ranking cen ładowania” (bywa opóźniony względem cenników!), finwire.pl — mediany cen z EIPA |
