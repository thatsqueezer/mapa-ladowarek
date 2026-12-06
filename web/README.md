# web/ — frontend i silnik cen

Statyczny frontend bez kroku budowania (moduły ES). Mapa (`index.html`, `app.js`) powstaje w WP5. Ten plik opisuje na razie silnik cen (WP4).

## Silnik cen (`pricing.js`)

Czysty moduł ES bez zależności: nie używa DOM, sieci ani `Date.now()`, a bieżący czas dostaje zawsze w parametrze `now`. Działa tak samo w przeglądarce i w Node. Strefę czasową Europe/Warsaw (z DST) obsługuje wbudowane `Intl.DateTimeFormat`.

Silnik liczy cenę taryfy na punkcie ładowania dla trójki **punkt, prąd, złącze**. Wejście to:

- wyniki importera: `stations.json` (punkt), `dynamic.json` (ceny ad hoc), `network_stats.json` (mediany do break-even);
- dane ręczne: `tariffs.json`, `networks.json`, `adhoc_interpretation.json`.

Semantyka (kody `reason`/`warnings`, kolejność opłat, model sesji, wzory break-even) jest opisana w `fixtures/pricing-cases.json` → `conventions`. Implementacja referencyjna to `tools/pricing_reference.py`, a decyzje są w `docs/DECISIONS.md` (D-019, D-023, D-024).

### API

| Funkcja | Wynik |
|---|---|
| `priceForPoint(point, current, adhocPrices, tariff, {now, interpretation, tariffsById, networksById, connector})` | `{available, per_kwh, per_kwh_range, time_fees, session_fee, min_session_cost, rule_id, reason, warnings}` |
| `sessionCost(priceResult, {kwh, minutes, start_local})` | koszt sesji w PLN albo `null` (cena niedostępna lub zakres) |
| `breakEvenKwhPerMonth(subscription, baseline, priceContext)` | kWh/miesiąc, od których abonament się opłaca, albo `null` |
| `rankTariffs(point, current, adhocPrices, tariffs, options)` | lista taryf posortowana od najtańszej sesji |
| `estimateMinutes(kwh, connectorPowerKw, carPowerKw, current, k?)` | czas ładowania z kWh (§5), `k` domyślnie 1,25 DC / 1,05 AC |
| `tariffFreshness(tariff, now)` | `{verified_at, age_days, status}`, gdzie `status`: `fresh` / `stale` (> 45 dni) / `outdated` (> 90 dni) |
| `pointContext(featureProperties, point)` | punkt dla silnika z Feature `stations.json` |
| `roundPln(x)` | zaokrąglenie do 2 miejsc, **tylko do wyświetlania** |

Parametry:

- `point`: `{pool_id, network_id, operator_id, currents, connectors}`. Najprościej zbudować go przez `pointContext(feature.properties, point)`.
- `current`: `"AC"` albo `"DC"`.
- `adhocPrices`: `dynamic.json` → `points[id].adhoc`. Brak ceny to `[]`.
- `tariff`: obiekt taryfy albo jej `id`. `"adhoc"` oznacza syntetyczną taryfę ad hoc (EIPA + `adhoc_interpretation.json` + `adhoc_override`).
- `now`: chwila w ISO 8601 ze strefą (`"2026-12-06T12:00:00Z"`), `Date` albo milisekundy. Ważność taryfy jest sprawdzana dla daty lokalnej w Warszawie.
- `tariffsById`: `Map` albo obiekt **wszystkich** taryf, bo silnik szuka w nim `adhoc_override` i taryf bazowych `percent_of_tariff`. `networksById` służy do `own_stations_only`.
- `connector`: `{type, power_kw}` użytego złącza. Przy `null` reguły z `connector_types` albo przedziałem mocy nie pasują.
- `sessionCost`: `minutes` to czas od podłączenia do odjazdu (liczba). `start_local` (`"YYYY-MM-DDTHH:MM"`, czas warszawski) albo `start` (chwila UTC) jest potrzebny tylko wtedy, gdy opłata ma `free_windows`.
- `breakEvenKwhPerMonth`: `priceContext` = `{now, interpretation, tariffsById, networksById}` oraz albo `{point, current, connector, adhocPrices}`, albo `{network_median: {network_id, current, median_per_kwh}}` (z `network_stats.json`).
- `rankTariffs`, opcje: `{now, kwh, minutes?, userTariffIds?, interpretation, networksById, tariffsById?, connector?, carPowerKw?, k?, start_local?}`.
  - Bez `minutes` czas jest liczony z kWh, mocy złącza i `carPowerKw` (liczba albo `{AC, DC}`).
  - Domyślne złącze to najmocniejsze złącze danego prądu.
  - Domyślny start sesji to `now`.

Wynik `rankTariffs` to lista wpisów `{tariff_id, kind, mine, price, minutes, cost, cost_range, freshness, rankable}`:

- Zawiera taryfę `adhoc` (zawsze `mine: true`). Taryf `adhoc_override` nie ma, bo one zmieniają cenę ad hoc.
- Gdy cena jest zakresem, `cost` = `null`, a `cost_range` = `{min, max}`.
- Kolejność:
  1. dostępne taryfy z aktualną weryfikacją, od najtańszej (przy zakresie liczy się dolny kraniec);
  2. dostępne taryfy z weryfikacją starszą niż 90 dni (`rankable: false`, „szare”, nie biorą udziału w „najtaniej w okolicy”);
  3. taryfy niedostępne (z `price.reason`).
- Przy równym koszcie najpierw idą taryfy użytkownika.

Silnik liczy z pełną precyzją. Zaokrąglaj (`roundPln`) dopiero przy wyświetlaniu.

### Przykład

```js
import {
  breakEvenKwhPerMonth, pointContext, priceForPoint, rankTariffs, roundPln, sessionCost,
} from './pricing.js';

const [stations, dynamic, tariffsDoc, networksDoc, interpretation, stats] = await Promise.all(
  ['data/stations.json', 'data/dynamic.json', 'data/tariffs.json', 'data/networks.json',
    'data/adhoc_interpretation.json', 'data/network_stats.json']
    .map((path) => fetch(path).then((r) => r.json())),
);
const tariffs = tariffsDoc.tariffs;
const engine = {
  now: new Date().toISOString(),          // czas podaje wywołujący, silnik nie czyta zegara
  interpretation,
  tariffsById: new Map(tariffs.map((t) => [t.id, t])),
  networksById: Object.fromEntries(networksDoc.networks.map((n) => [n.id, n])),
};

const feature = stations.features[0];
const raw = feature.properties.points[0];
const point = pointContext(feature.properties, raw);
const adhoc = dynamic.points[String(raw.id)]?.adhoc ?? [];
const connector = raw.connectors.find((c) => c.current === 'DC');

// Cena jednej taryfy i koszt sesji 30 kWh / 40 min
const price = priceForPoint(point, 'DC', adhoc, 'greenway-plus', { ...engine, connector });
const cost = sessionCost(price, { kwh: 30, minutes: 40, start_local: '2026-12-06T18:00' });
console.log(price.per_kwh, price.warnings, cost === null ? 'brak' : `${roundPln(cost)} zł`);

// Wszystkie taryfy na punkcie, od najtańszej (moje wyróżnione)
const ranked = rankTariffs(point, 'DC', adhoc, tariffs, {
  ...engine, kwh: 30, carPowerKw: { AC: 11, DC: 100 }, userTariffIds: ['greenway-plus'],
});
for (const e of ranked.filter((x) => x.price.available)) {
  console.log(e.tariff_id, e.mine ? '★' : ' ', roundPln(e.cost), e.freshness?.status ?? '');
}

// Próg opłacalności: na tym punkcie i dla mediany sieci
const onPoint = breakEvenKwhPerMonth('greenway-plus', 'adhoc',
  { ...engine, point, current: 'DC', connector, adhocPrices: adhoc });
const median = stats.networks.greenway.DC.median_per_kwh;
const onNetwork = breakEvenKwhPerMonth('greenway-plus', 'adhoc',
  { ...engine, network_median: { network_id: 'greenway', current: 'DC', median_per_kwh: median } });
console.log(onPoint, onNetwork);          // null = abonament się nie opłaca
```

### Testy i wydajność

```sh
node --test 'web/tests/**/*.test.js'     # albo: make test
```

- `tests/pricing.test.js`: wszystkie przypadki z `fixtures/pricing-cases.json` oraz testy brzegowe (DST, północ w `free_windows`, cykle `percent_of_tariff`, brak ceny ad hoc, zaokrąglenia, świeżość, ranking).
- `tests/pricing-parity.test.js`: zgodność z `tools/pricing_reference.py` na danych `fixtures/site-data` i `data/*.json` (ok. 15 tys. wywołań, także sesje w noc zmiany czasu). Gdy nie ma `python3`, test jest pomijany.
- `tests/pricing.perf.test.js`: `rankTariffs` dla 15 000 punktów × 10 taryf. Wynik pokazuje się jako diagnostyka testu. Cel to < 300 ms. Próg asercji (domyślnie 1000 ms, żeby wolny runner CI nie psuł builda) ustawia zmienna `PRICING_PERF_LIMIT_MS`.
