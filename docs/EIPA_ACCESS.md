# Dostęp do danych EIPA

Status: częściowo uzupełnione (2026-12-06). Sekcje oznaczone „DO UZUPEŁNIENIA” wymagają pierwszego prawdziwego pobrania.

**Ten plik nie zawiera sekretów.** Klucz dostępu jest przechowywany wyłącznie jako sekret repozytorium `EIPA_HASH` (Settings → Secrets and variables → Actions) i lokalnie w zmiennej środowiskowej `EIPA_HASH`.

## Uwierzytelnienie

Brak logowania, nagłówków ani tokenów w nagłówkach. Dostęp daje indywidualny klucz (32 znaki hex) będący ostatnim segmentem adresu URL. Kto zna adres, ma dostęp — klucz traktujemy jak hasło: nie wpisujemy go do kodu, logów, issues, PR-ów ani fixtures. W logach importera URL-e są maskowane (`…/export-data/point/***`).

## Adresy

```
https://eipa.udt.gov.pl/reader/export-data/{resource}/{EIPA_HASH}
```

| `{resource}` | Zawartość | Typ | Limit |
|---|---|---|---|
| `operator` | operatorzy i dostawcy usług | statyczny | 10 pobrań / h |
| `pool` | bazy (lokalizacje) | statyczny | 10 pobrań / h |
| `station` | stacje | statyczny | 10 pobrań / h |
| `point` | punkty ładowania/tankowania | statyczny | 10 pobrań / h |
| `dictionary` | słowniki | statyczny | 10 pobrań / h |
| `dynamic` | ceny i statusy | dynamiczny | 240 pobrań / h |

Uwaga: nazwy zasobów różnią się od nazw plików w dokumentacji (`operator.json` itd.) tylko brakiem rozszerzenia.

Limit 10/h dla danych statycznych: nie wiadomo, czy dotyczy każdego pliku osobno, czy łącznie wszystkich pięciu. **Zakładamy wariant ostrożny: łącznie.** Pełny import (5 plików statycznych) = 5 pobrań, więc najwyżej jeden pełny import na godzinę, a w praktyce raz na dobę. Ponowne próby po błędzie też zużywają limit.

Przekroczenie limitu wstrzymuje dostęp do końca bieżącej godziny. Importer musi: nie ponawiać pobrań statycznych więcej niż 1 raz na uruchomienie, a po odpowiedzi wskazującej blokadę (kod i treść — DO UZUPEŁNIENIA) kończyć bez publikacji.

Limit dynamiczny (240/h) pozwala na odświeżanie co kilka minut; realnym ograniczeniem jest cache GitHub Pages (10 min) i harmonogram Actions.

## Z pierwszego pobrania (2026-12-06, workflow `eipa-snapshot.yml`)

Pobieranie działa z runnerów GitHub Actions (środowisko agentów nie ma dostępu do eipa.udt.gov.pl). Pełny raport: `docs/eipa-snapshot/report.json`, wycinek: `fixtures/eipa/real-sample/` (56 baz, w tym GreenWay, Power Dot, Orlen, Ionity, Tesla, Elocity, Ekoen, Lidl, Kaufland, Energa, NOXO + kilka innych i 2 stacje nieelektryczne).

- Odpowiedź: HTTP 200, `Content-Type: application/json`, `Cache-Control: public`, `Last-Modified`. **Brak kompresji** (`Content-Encoding` nieobecny).
- Rozmiary: dictionary 6 kB, operator 105 kB, pool 6,6 MB, station 2,4 MB, point 4,9 MB, dynamic 9,1 MB.
- Struktura: `{"data": [...], "generated": "2026-12-06T10:35:03+01:00"}` (czas lokalny z offsetem). Wyjątek: `dictionary` to obiekt słowników bez `data`/`generated` (klucze: charging_mode, connector_interface, fuel_type, gas_connector_interface, hydrogen_refill_solution, station_authentication_method, station_payment_method, weekday, company_type, country).
- Liczności: 513 operatorów, 6089 baz, 7487 stacji (E 7414, G 61, H 12), 15 267 punktów, 15 267 rekordów dynamic (15 088 z obiektem `status`).
- Powiązania: `pool.operator_id`, `station.pool_id`, `point.station_id`, `dynamic.point_id`. Bazy mają też opcjonalne `operator_name/phone/website/email` (nadpisanie danych operatora).
- **Ceny są stringami** (`"price": "2.69"`, kropka dziesiętna), czasem `null`. Jednostki: kWh, min, m3, kg, null.
- **`prices[]` miesza trzy rzeczy:**
  1. **historię** — niektórzy operatorzy dopisują wpis co godzinę (do 7657 wpisów na punkt, różne `ts`) → cena bieżąca = wpisy z najnowszym `ts` (grupa wpisów z tym samym znacznikiem, ±60 s);
  2. **warianty** — np. dzień/noc (`literal`: „opłata za kWh DZIEŃ/NOC”), dwie ceny kWh bez opisu (prawdopodobnie AC/DC, np. Power Dot 2.15 / 2.72), okna godzinowe z limitem („20:00-8:00 max. 16.20 zł”), opłata startowa, minimalna kwota sesji;
  3. **opłaty minutowe** — osobny wpis `unit: min` albo warunek wpisany w `literal` ceny kWh (np. Power Dot: „0.50 zł/min (naliczany po 75 min)”).
  Najczęstsze `literal`: „See operator's website for more information”, daty („01-10-2026”), warunki postojowe, okna godzinowe.
- Jakość: ceny kWh 0,00 zł (NOXO, Elocity, Tauron, EV Plus), wartości odstające (Power Dot max 163 zł/kWh, Elocity 12,30), ceny Power Dot z `ts` z 2024 r. — możliwie nieaktualne.
- GreenWay ma dwa identyfikatory operatora (1834, 1850). Najwięksi operatorzy wg liczby punktów: GreenWay, Lidl, Power Dot, Energa Obrót, Elocity, Kaufland, Orlen.

Pozostałe do sprawdzenia:
- [ ] Czy ceny w EIPA są brutto (porównać z cennikiem operatora na 2–3 punktach)
- [ ] Odpowiedź przy przekroczeniu limitu (jeśli wystąpi)
- [ ] Pliki DATEX II (`eipa.udt.gov.pl/static/datex/*.xml`) — czy dostępne publicznie?
- [ ] Warunki ponownego wykorzystania danych (regulamin konta EIPA)
