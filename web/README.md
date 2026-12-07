# web/ — frontend i silnik cen

Statyczny frontend bez kroku budowania (czysty HTML/CSS/JS, moduły ES): mapa (WP5) i silnik cen (WP4). Biblioteki są skopiowane do `vendor/` — strona nie korzysta z CDN.

## Uruchomienie lokalne

```sh
make site     # składa site/ z web/, data/ i wyniku importera na fixtures/eipa/synthetic
make serve    # http://127.0.0.1:8000/ (PORT=… zmienia port)
```

Inne zbiory danych:

```sh
make site SITE_FIXTURES=fixtures/eipa/real-sample   # przycięty prawdziwy wycinek EIPA
make site-perf                                      # zbiór wydajnościowy (~6 tys. lokalizacji, ~15 tys. punktów)
```

Na danych testowych statusy są zwykle „nieznane”, bo są starsze niż 60 min. Parametr `?now=2026-12-06T09:00:00Z` ustawia zegar strony (tylko do testów; strona pokazuje wtedy baner „Tryb testowy”). Link do stacji ma postać `#stacja=pool:1001` albo `#stacja=station:2007`.

Strony nie da się otworzyć bezpośrednio z pliku (`file://`), bo przeglądarka blokuje wtedy moduły ES i `fetch`. Trzeba użyć serwera HTTP (`make serve`).

## Katalog publikacji `site/`

`make site` buduje dokładnie ten układ. WP6 buduje go tak samo w workflow, ale importer pobiera wtedy prawdziwe dane z EIPA zamiast `--fixtures` (D-035):

```
site/
├── index.html, app.js, config.js, pricing.js, style.css   ← web/
├── ui/*.js                                                ← web/ui/
├── vendor/                                                ← web/vendor/ (z licencjami i SHA256SUMS)
└── data/
    ├── tariffs.json, networks.json, adhoc_interpretation.json   ← data/ (ręczne, przez PR)
    └── stations.json, dynamic.json, meta.json,                  ← importer:
        network_stats.json, quality.json                           python3 -m importer.main --out site/data
```

Do `site/` nie trafiają pliki deweloperskie `web/tests/`, `web/package.json` ani `web/README.md` (D-011). Katalog `site/` jest w `.gitignore`. Ścieżkę danych względem strony ustawia `CONFIG.dataBaseUrl` w `config.js` (domyślnie `data/`).

## Moduły

| Plik | Rola | DOM |
|---|---|---|
| `index.html` | szkielet strony, CSP, `noindex`, `modulepreload` modułów | — |
| `app.js` | wejście: mapa Leaflet, znaczniki i klastry, panele, wczytywanie danych | tak |
| `config.js` | kafelki i atrybucja, stałe UI (progi, promienie, domyślne moce, klucz `localStorage`) | nie |
| `pricing.js` | silnik cen (WP4, opis niżej) | nie |
| `ui/model.js` | logika danych UI: indeks stacji, nagłówek panelu stacji, statusy (opis z wiekiem, domyślny punkt, przegląd świeżości), filtry (liczba aktywnych, blokada AC+DC), „najtaniej w okolicy”, wybór punktu (lista/`select`) i domyślnego prądu, wiersze tabeli cen i ich podział na sekcje, karta odpowiedzi, break-even (z cennikiem sieci przy `adhoc_override`), grupy „Moich pakietów” (plan + promocje), uwagi z `quality.json`, `safeHttpsUrl` | nie |
| `ui/format.js` | formatowanie po polsku: zł, zł/kWh, kW, km, czas, daty w Europe/Warsaw, godziny otwarcia | nie |
| `ui/messages.js` | polskie teksty kodów silnika (`reason`, `warnings`), statusów, złączy, rodzajów taryf, opłat czasowych | nie |
| `ui/storage.js` | preferencje w `localStorage` (try/catch, walidacja wczytanych wartości, bez współrzędnych; także ostatnio wybrany prąd w panelu stacji i zamknięcie karty powitalnej `onboarded`) | nie |
| `ui/dom.js` | `h()` — tworzenie elementów wyłącznie przez `textContent`; odrzuca `on*`, `style`, `srcdoc`; `href` tylko `https:` | tak |
| `style.css` | wygląd; telefon (≤ 700 px): panel jako dolna szuflada, tabela cen jako karty | — |

Moduły bez DOM są testowane w Node (`tests/ui-*.test.js`).

### Co robi strona

- **Pierwsza wizyta** (D-049): gdy nie wybrano pakietów i strona nie otwiera linku do stacji, nad mapą jest karta „Ile zapłacisz na ładowarce?” z przyciskami „Wybierz moje pakiety” i „Pomiń”. Zamknięcie zapamiętuje `prefs.onboarded`. Otwarcie panelu chowa kartę tylko na tę wizytę.
- **Mapa:** jeden znacznik na lokalizację (Feature `stations.json`). Kolor znacznika oznacza status: wolny, zajęty, nieczynny albo nieznany. Status starszy niż 60 min to „nieznany”; gdy takich jest ponad 80%, legenda to mówi. Znacznik ma niewidoczne pole trafienia 40×40 px (wybrany 44×44 px, `CONFIG.marker`) z kropką 20 px (30 px) rysowaną w CSS. Lokalizacja z flagą `suspect` ma przerywaną obwódkę. Klastry tworzy Leaflet.markercluster z `chunkedLoading`. Znacznik stacji otwartej w panelu jest wyróżniony (większy, gruba obwódka w kolorze akcentu, nad innymi znacznikami, w tytule „(wybrana)”). Po otwarciu z listy „Najtaniej w okolicy” albo z linku `#stacja=…` mapa przybliża klaster (`zoomToShowLayer`), żeby znacznik był widoczny. Zamknięcie panelu albo otwarcie innego panelu zdejmuje wyróżnienie. Przyciski zoomu mają polskie tytuły.
- **Pasek narzędzi:** „Moje pakiety · N” (liczba wybranych planów) i „Filtry (N)” (liczba aktywnych filtrów). Na telefonie „O danych” jest tylko w stopce, a stopka chowa się przy otwartym panelu.
- **Filtry:** AC/DC (nie da się odznaczyć obu — komunikat), minimalna moc złącza, sieć (także „inne” = operatorzy bez sieci), „Wyczyść filtry”. Filtry zapisują się w `localStorage`.
- **Moje pakiety** (D-049): plany pogrupowane po dostawcy; promocja (taryfa z `valid_to`, której `id` zaczyna się od `id` planu tego samego dostawcy i `-`) jest podpozycją planu i zaznacza się razem z nim, a silnik stosuje ją tylko w jej datach. Data weryfikacji raz w nagłówku grupy, gdy jest wspólna. Maksymalna moc ładowania auta AC i DC. Zapis w `localStorage` i komunikat „Zapisano…” (`#toast`, `role=status`). Gdy pamięć jest niedostępna, strona pokazuje komunikat i działa do zamknięcia.
- **Panel stacji** (D-048, D-049 — „najpierw odpowiedź”):
  - Tytuł to nazwa sieci z `networks.json` (gdy lokalizacja nie należy do sieci: operator z danych, a bez niego „Inny operator”), pod nim mniejszym pismem nazwa lokalizacji.
  - Kolejność: ostrzeżenia → przełącznik AC/DC (i wybór złącza, gdy któraś taryfa wycenia złącza inaczej) → **karta odpowiedzi** → suwak kWh → wybór punktu, status i złącza → adres (zwinięty `<details>` z siecią, operatorem, dojazdem i godzinami) → tabela cen → próg opłacalności. Na telefonie przełącznik i karta są na pierwszym ekranie szuflady.
  - Karta odpowiedzi: najtańsza opcja z moich taryf (z ad hoc) z kosztem sesji i ceną za kWh, cena bez pakietów (ad hoc) i — gdy istnieje — tańsza opcja, której nie mam: aplikacja bez opłaty stałej albo abonament z opłatą miesięczną i progiem „opłaca się od N kWh/mies.” liczonym względem mojej najtańszej opcji. Bez wybranych pakietów karta pokazuje cenę ad hoc i zachęca do wyboru pakietów. Moje taryfy, które nie działają na punkcie, są wymienione w karcie.
  - Domyślny punkt: wolny, potem o nieznanym statusie, potem zajęty, na końcu (ostatnio) nieczynny. Status z wiekiem: „Status: wolny (25 min temu)”, „Status: nieznany · ostatnio nieczynny, 13 h temu (data)”.
  - Wybór punktu: lista przycisków radio z opisem i kropką statusu (strzałki przełączają punkt). Od `CONFIG.pointSelectFrom` (10) punktów lista rozwijana `<select>`. Domyślny prąd to ostatnio wybrany przez użytkownika (zapamiętany w `localStorage`), o ile punkt go ma, a w przeciwnym razie DC.
  - Tabela cen w dwóch sekcjach: „Twoje opcje” (moje taryfy i ad hoc, od najtańszej sesji) i oddzielone „Inne taryfy na tym punkcie” (najpierw bez opłaty stałej, potem abonamenty z dopiskiem „+ X zł/mies. abonamentu” i znaczkiem „wymaga abonamentu”). Suwak kWh zmienia koszt sesji. Czas sesji pochodzi z `estimateMinutes`, a start sesji to „teraz”.
  - Gdy `dynamic.json` się nie wczyta, panel pokazuje punkty, złącza i adres z komunikatem „Ceny i statusy są chwilowo niedostępne” i przyciskiem „Spróbuj ponownie” (tak samo „Moje pakiety”, „Najtaniej w okolicy” i „O danych”; przycisk jest też w okienku ładowania).
- **Oznaczenia w tabeli:**
  - promocja z datą końca (`valid_to`);
  - weryfikacja starsza niż 45 dni (uwaga) albo 90 dni (wiersz szary, przekreślony koszt, bez udziału w „najtaniej”);
  - ostrzeżenia silnika po polsku;
  - cena podejrzana (`adhoc_suspect`): zamiast kwoty „—” i „cena niepewna — sprawdź u operatora”, nigdy „najtańsza”;
  - gwiazdka przy koszcie, gdy opłaty minutowej nie umiemy zinterpretować, z oryginalnym tekstem z EIPA;
  - dopiski `literal` bez reguły;
  - data ceny z EIPA — tylko gdy starsza niż `CONFIG.adhocOldDays` (180 dni), z wiekiem;
  - link do źródła cennika (tylko `https:`).
- **Break-even:** dla każdego abonamentu dostępnego na punkcie strona pokazuje próg opłacalności względem ceny ad hoc: na tym punkcie oraz dla całej sieci (`breakEvenKwhPerMonth`); gdy oba progi są równe, w jednej linii. Dla sieci, której cenę ad hoc zastępuje taryfa `adhoc_override` (np. Power Dot), punktem odniesienia jest cena z tego cennika dla wybranego prądu i złącza („Cennik sieci”). Dla pozostałych sieci to mediana cen ad hoc z EIPA z `network_stats.json` („Mediana sieci (ad hoc z EIPA …)”) (D-048).
- **Najtaniej w okolicy:** przycisk „Użyj mojej lokalizacji” na górze, promień 10, 25 albo 50 km wokół lokalizacji albo środka widocznej części mapy. Na widoku kraju (przybliżenie < `CONFIG.nearbyMinZoom`) bez lokalizacji strona pokazuje instrukcję zamiast pustego wyniku. Po wyszukaniu lista przewija się do „Wyniki” (fokus), a podsumowanie jest ogłaszane raz; przesuwanie mapy odświeża listę bez komunikatów. Wynik: nazwa, sieć, prąd i moc, status, odległość, koszt i taryfa; numerowane pinezki na mapie odpowiadają numerom listy (najechanie lub fokus wyróżnia pinezkę). Geolokalizacja działa tylko po kliknięciu, a strona obsługuje odmowę. Współrzędne zostają w pamięci strony i nigdzie się nie zapisują. Liczą się moje taryfy i ad hoc (`rankTariffs`, tylko `rankable`). Ceny ad hoc z flagą `adhoc_suspect` są pomijane i liczone osobno (D-036).
- **Stopka i „O danych”:** data danych, czas pliku z cenami i osobno czas najnowszego statusu, źródła (EIPA/UDT, OpenStreetMap), liczby z `quality.json`, liczba pominiętych punktów bez złączy (D-028) i prywatność. Baner pojawia się, gdy `stations_generated_at` jest starsze niż 48 h albo dane opublikowano z `force_publish`.

## Kafelki mapy i CSP

Kafelki ustawia `CONFIG.tiles` w `config.js`. Domyślnie to standardowe kafelki OpenStreetMap z atrybucją, z `maxZoom` 18 i `keepBuffer` 1, bez wstępnego pobierania (PLAN §9 pkt 1: użytek osobisty, mały ruch). Zmiana dostawcy (PLAN §9 pkt 5) wymaga trzech kroków:

1. `CONFIG.tiles.url` i `attribution` w `config.js`. Atrybucja jest HTML-em z zaufanej konfiguracji, a Leaflet wstawia ją jako HTML, więc nie wolno tam wpisywać danych.
2. Domena kafelków w `img-src` w CSP w `index.html`. Test `tests/skeleton.test.js` sprawdza, że obie wartości się zgadzają.
3. Wpis w `docs/DECISIONS.md`.

Aktualna CSP (D-034):

```
default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; connect-src 'self'; base-uri 'none'; form-action 'none'
```

Leaflet i markercluster działają bez `'unsafe-inline'`. Ustawiają style przez `element.style` (CSSOM), na co `style-src` pozwala. CSP blokuje tylko atrybuty `style` w HTML i elementy `<style>`. `data:` w `img-src` jest potrzebne, bo Leaflet podmienia anulowane kafelki na pusty obrazek GIF w `data:`.

## Bezpieczeństwo

- Wszystkie teksty z danych trafiają do DOM wyłącznie przez `textContent` (`ui/dom.js`). Strona nie używa `innerHTML`, `bindPopup` ani `bindTooltip`. Ikony klastrów są elementami DOM, a nie napisami HTML.
- Linki z danych przechodzą przez `safeHttpsUrl`, który przepuszcza tylko `https:` bez danych logowania w adresie.
- `tests/ui-security.test.js` statycznie sprawdza kod `app.js`, `config.js`, `pricing.js` i `ui/*.js`: brak `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `bindPopup`, `eval`, atrybutów `style` i `on*`. Sprawdza też, że `index.html` nie ma skryptów, stylów ani zdarzeń inline.
- Fixture z nazwą `<img src=x onerror=alert(1)>` (lokalizacja `pool:1051`) wyświetla się jako tekst. Sprawdzono to w Chromium headless (D-037).

## Dostępność

- Interfejs jest po polsku (`lang="pl"`).
- Link „Przejdź do menu” prowadzi do paska narzędzi.
- Przyciski paska mają `aria-expanded` i `aria-controls`.
- Panel otwiera się z fokusem na tytule, a `Esc` zamyka go i przywraca fokus.
- Znaczniki i klastry są dostępne z klawiatury: Tab przechodzi po nich, a Enter albo spacja otwiera stację albo przybliża klaster.
- Mapę obsługują strzałki oraz klawisze `+` i `-`.
- Status nie opiera się tylko na kolorze: jest w tytule znacznika, w panelu i w legendzie.
- Panel stacji: adres-akordeon to natywne `<details>`/`<summary>` (Enter/spacja), wybór punktu i przełącznik AC/DC to grupy radio (strzałki, fokus zostaje na wybranym elemencie po przeliczeniu karty i tabeli), a wybrany znacznik ma w tytule dopisek „(wybrana)”. Karta odpowiedzi to sekcja z ukrytym nagłówkiem „Ile zapłacisz (DC)”.
- Komunikaty: zapis pakietów i ponowne wczytanie cen w `#toast` (`role=status`), wynik „Najtaniej w okolicy” raz po jawnym wyszukaniu (`#nearby-status`), blokada AC/DC w filtrach (`role=status`).
- Na telefonie pola formularzy mają 16 px (bez automatycznego przybliżania w iOS).
- Kontrast tekstu wynosi co najmniej 4,5:1.
- `prefers-reduced-motion` wyłącza animacje klastrów.

## Wydajność

Pomiary i ograniczenia opisuje D-037. Strona wczytuje dane w dwóch etapach. Najpierw `meta.json` i `stations.json`, po których pojawiają się znaczniki ze statusem „nieznany”. Dopiero potem `dynamic.json`, `network_stats.json` i `quality.json`, po których znaczniki dostają kolory statusów. Dzięki temu dwa duże pliki nie dzielą łącza. `modulepreload` spłaszcza kaskadę modułów ES.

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

- `tests/ui-*.test.js` (WP5): formatowanie, teksty, `localStorage` z błędami, logika UI na `fixtures/site-data` oraz statyczne testy bezpieczeństwa. `tests/vendor.test.js` sprawdza sumy SHA-256 bibliotek, licencje i listę `modulepreload`.

- `tests/pricing.test.js`: wszystkie przypadki z `fixtures/pricing-cases.json` oraz testy brzegowe (DST, północ w `free_windows`, cykle `percent_of_tariff`, brak ceny ad hoc, zaokrąglenia, świeżość, ranking).
- `tests/pricing-parity.test.js`: zgodność z `tools/pricing_reference.py` na danych `fixtures/site-data` i `data/*.json` (ok. 15 tys. wywołań, także sesje w noc zmiany czasu). Gdy nie ma `python3`, test jest pomijany.
- `tests/pricing.perf.test.js`: `rankTariffs` dla 15 000 punktów × 10 taryf. Wynik pokazuje się jako diagnostyka testu. Cel to < 300 ms. Próg asercji (domyślnie 1000 ms, żeby wolny runner CI nie psuł builda) ustawia zmienna `PRICING_PERF_LIMIT_MS`.
