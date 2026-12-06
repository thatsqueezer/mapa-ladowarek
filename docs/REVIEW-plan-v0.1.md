# Recenzja planu „Mapa cen ładowarek EV w Polsce” — wersja 0.1

Recenzent: niezależny agent (bez kontekstu wcześniejszych rozmów) · Data: 2026-12-05
Przedmiot: `docs/PLAN.md` w wersji 0.1 (sam plan nie był zmieniany).

Oznaczenia: **[F]** to fakt sprawdzony w źródle (link w sekcji „Zweryfikowane fakty”). **[P]** to przypuszczenie lub ocena recenzenta, której nie dało się potwierdzić. Odwołania do planu podaję jako „§4.2”, „WP5” itd.

---

## Werdykt

Plan nadaje się do realizacji po poprawkach. Architektura statyczna (Actions + Pages + liczenie cen w przeglądarce) jest wykonalna przy obecnej skali danych (ok. 13,5 tys. punktów) [F], a podział na pakiety pracy jest rozsądny. Trzy rzeczy trzeba jednak poprawić, zanim ruszy WP1:

- **Dostęp do EIPA jest nieopisany.** Dokumentacja EIPA nie podaje ani mechanizmu uwierzytelnienia, ani adresów pobierania [F], więc agent WP2 musiałby je zgadywać.
- **Model taryf nie wyrazi kilku cenników, które już działają w Polsce** (opłata postojowa GreenWay ze zwolnieniem nocnym i liczona od startu, rabaty Electroverse liczone od ceny Electroverse, a nie od ceny ad hoc, punkty z gniazdami AC i DC jednocześnie).
- **Kontrakt §4.2 nie zgadza się z formatem EIPA** (`access_notes`, `current` na poziomie punktu, brak filtra stacji gazowych i wodorowych).

MVP warto przyciąć: najpierw dobowy import z cenami ad hoc i taryfami, a statusy co 10–15 min, radar i zgłoszenia przenieść później.

---

## Problemy krytyczne

### K1. §4.1, WP2, F0 — sposób dostępu do EIPA jest nieznany i nie ma go kto ustalić
- **Opis.** Plan zakłada, że WP2 zaimplementuje uwierzytelnienie „wg dokumentacji EIPA”. Strona `reader/docs` mówi jednak tylko, że dostęp jest po rejestracji i że obowiązuje godzinowy limit pobrań. Nie podaje adresów plików, nagłówków, tokenów ani wartości limitu [F]. Jednocześnie agent z założenia (§6, §8.3) nie ma dostępu do prawdziwego EIPA.
- **Dlaczego to problem.** Agent WP2 napisze `eipa_client.py` pod wymyślony protokół. Po pierwszym prawdziwym pobraniu klienta trzeba będzie przepisać, a fixtures z WP1 mogą się różnić od rzeczywistości, np. w typach pól, kodowaniu, kompresji czy liczbach podanych jako stringi. To blokuje F2 albo marnuje jego wynik.
- **Poprawka.** Do F0 dodać zadanie właściciela: „pierwsze ręczne pobranie wszystkich 6 plików”. Wynik zapisać w nowym pliku `docs/EIPA_ACCESS.md`, bez sekretów: URL-e z placeholderami, typ uwierzytelnienia, nazwy nagłówków, wartość limitu, rozmiary plików, `Content-Encoding`, przykładowy rekord każdego pliku. Do `fixtures/eipa/real-sample/` zacommitować przycięty prawdziwy wycinek, np. 30–50 lokalizacji z kilku sieci. WP1 buduje fixtures syntetyczne **na wzór tego wycinka**, a nie samej dokumentacji. Bez tego WP2 nie startuje.
- **Alternatywa do sprawdzenia [P].** Krajowy Punkt Dostępowy (GDDKiA) wskazuje pliki DATEX II pod `eipa.udt.gov.pl/static/datex/` (`datex_energy.xml`, `datex_status.xml`) i nie wspomina o rejestracji [F]. Nie udało mi się ich pobrać, więc nie wiem, czy są publiczne i jaki mają format. Jeśli są otwarte, mogą usunąć problem sekretów i limitów. Warto to sprawdzić w F0 i zapisać w `DECISIONS.md`.

### K2. §4.2 — `current` na poziomie punktu jest błędne, a punkty łączą AC i DC
- **Opis.** Kontrakt ma jedno `current` na punkt, wyznaczane „z typu złącza/mocy”. W EIPA tryb ładowania jest w `charging_solutions[].mode`, gdzie słownik `charging_mode` zawiera nazwy w rodzaju `Mode1-AC-1p` [F]. Złącza mają własną moc w `connectors[].power` [F]. Według Licznika Elektromobilności 21% punktów DC może też ładować prądem AC [F].
- **Dlaczego to problem.** Na takim punkcie reguła `current: "DC"` dopasuje się także do ładowania z gniazda AC 22–43 kW (albo na odwrót). Cennik, który rozróżnia AC i DC (Powerdot, GreenWay, Orlen [F]), da wtedy złą cenę. To prowadzi wprost do złych danych.
- **Poprawka.** W §4.2 przenieść `current` i `power_kw` na poziom złącza (`connectors[].current`). Do punktu dodać `currents: ["AC","DC"]` oraz `max_power_kw_ac` i `max_power_kw_dc`. Prąd wyznaczać ze słownika `charging_mode` (nazwy zawierające AC/DC), a nie z mocy. Silnik cen (§5) liczy cenę dla pary (punkt, prąd); UI pokazuje dwa wiersze, gdy punkt ma oba prądy.

### K3. §4.2, §4.1 — niezgodności kontraktu z formatem EIPA
- **Pole `access_notes: "24/7"`.** W EIPA `pool.accessibility` to „wskazówki dotarcia do bazy” [F], a godziny otwarcia są strukturą `operating_hours` (`weekday` 1–7, `from_time`/`to_time`) [F]. Do tego dochodzi `closing_hours` z czasowymi wyłączeniami, np. na czas modernizacji [F]. Poprawka: `directions` (z `accessibility`), `opening_hours` (struktura jak w EIPA, w strefie Europe/Warsaw) i `closed_now_until` (z `closing_hours`).
- **Brak filtra typu stacji.** `station.type` przyjmuje wartości E, G lub H [F], a `point.json` zawiera także punkty CNG, LNG i wodorowe [F]. Plan nigdzie nie każe ich odfiltrować. Poprawka: w §4.2 i WP2 dopisać „tylko `station.type == "E"`; punkty bez złącza elektrycznego są pomijane i liczone w `quality.json`”.
- **Pool kontra station.** „Dokładne mapowanie ustala WP2”, ale schematy (WP1) i fixtures powstają wcześniej. Stacja ma opcjonalne własne współrzędne, a gdy ich brak, obowiązują współrzędne bazy [F]. Poprawka: zdecydować w planie, że Feature = `pool`. `id` ma postać liczbową `pool_id` (zgodnie z konwencją §4, a nie `"pool-12345"`), współrzędne pochodzą z bazy, a `station_ids` trzymamy jako listę. Jeśli stacja ma współrzędne odległe od bazy o więcej niż 200 m, osobna Feature z `id` stacji i flagą.
- **Konwencja identyfikatorów.** Plan mówi „identyfikatory EIPA zachowane jako liczby całkowite”, a przykład ma `"id": "pool-12345"`. Poprawka jak wyżej. Klucze słownika w §4.3 są z natury stringami JSON, co warto dopisać.
- **Ceny „brutto”.** Dokumentacja EIPA mówi tylko „price (PLN)” [F] i nie rozstrzyga brutto/netto. Konwencja §4 („ceny w PLN brutto”) dla danych EIPA to [P]. Poprawka: dodać do checklisty F0/WP2 „potwierdzić brutto/netto w EIPA”.

### K4. §4.5 — `percent_of_adhoc` nie pasuje do aplikacji roamingowych, w tym do przykładu z planu
- **Opis.** Przykład w §4.5 zapisuje „Electroverse + subskrypcja Powerdot” jako −28% od ceny ad hoc z EIPA. Według Octopus subskrypcje Electroverse dają **procentowy rabat na ładowanie u danego operatora w aplikacji**, a wysokość rabatu zależy od kraju i lokalizacji [F]. Podstawą rabatu jest cena w aplikacji Electroverse. To, że cena Electroverse na Powerdot w Polsce równa się cenie ad hoc z EIPA, jest niepotwierdzonym przypuszczeniem [P]. Elocity działa też jako operator z cenami ad hoc mocno różnymi między punktami (AC od 1,09 do 4,90 zł/kWh) [F]. Taryfa „Elocity” jako jedna cena sieciowa będzie więc myląca.
- **Dlaczego to problem.** Główna funkcja projektu, czyli porównanie aplikacji roamingowych, może systematycznie pokazywać złe ceny.
- **Poprawka.** Rozszerzyć `energy` o `percent_of_tariff` (rabat od innej taryfy, np. `electroverse-payg`) oraz `adhoc_plus` (cena ad hoc + stała marża w PLN/kWh, opcjonalnie z `min`/`max`). Dodać wymóg w `TARIFFS_HOWTO.md` (WP8): dla każdej taryfy aplikacyjnej właściciel porównuje cenę w aplikacji z ceną ad hoc z EIPA na 3–5 konkretnych stacjach. Wynik (zrzut ekranu, data, `pool_id`) zapisuje w `notes`. Szczegóły modelu w sekcji „Proponowane zmiany”.

### K5. §4.3, §5 — składniki ad hoc z EIPA są nieinterpretowalne maszynowo
- **Opis.** EIPA podaje `prices[]` z `unit` (`kWh`, `min`, …) i dowolnym tekstem `literal` [F]. Przykład w §4.3 pokazuje, że warunek („po 60 min”) siedzi w tekście. §5 każe „zawsze uwzględniać pozostałe składniki ceny ad hoc (min, sesja)”.
- **Dlaczego to problem.** Silnik nie wie, czy opłata minutowa liczy się od pierwszej minuty, czy po 60/600/720 min. Realne progi to GreenWay: 60 min DC i 600 min AC [F], Orlen: 60 min DC i 720 min AC [F]. Nie wie też, czy dwie ceny `kWh` to AC i DC, czy dzień i noc. `sessionCost` dla ad hoc, a więc i break-even, będzie błędny w najczęstszym przypadku (DC z opłatą postojową).
- **Poprawka.** Dodać ręczny plik `data/adhoc_interpretation.json` (lub sekcję w `networks.json`): per sieć, a opcjonalnie per operator, reguła interpretacji składników EIPA, np. `{"unit":"min","as":"idle","from_min":60,"clock":"session_start"}`. Jeśli punkt ma składniki nieobjęte interpretacją, silnik zwraca `per_kwh` oraz `reason: "adhoc_time_fee_uninterpreted"`, a UI pokazuje cenę z gwiazdką i oryginalny `literal`. Przy więcej niż jednej cenie `kWh` na punkcie silnik ma zwracać zakres (`per_kwh_min`/`per_kwh_max`), a nie wybierać po cichu jedną z nich.

### K6. §4.5 — reguła specyficzności jest niepełna i niejednoznaczna
- **Opis.** Kolejność „sieć+prąd+moc > sieć+prąd > sieć > wszystkie” pomija m.in. „wszystkie sieci + prąd” (typowe dla aplikacji roamingowych: inna cena AC i DC wszędzie), „wszystkie + moc” oraz remisy (dwie reguły o tej samej specyficzności i nakładających się przedziałach mocy). Nie ma też definicji granic przedziałów mocy (`[min, max)` czy `[min, max]`), sposobu zapisu „wszystkich sieci”, ani tego, *którą* moc porównujemy (maksymalną punktu, złącza czy auta). API zwraca `rule_id`, ale reguły nie mają pola `id`.
- **Dlaczego to problem.** Agenci WP1 (walidacja) i WP4 (silnik) zinterpretują to różnie. Na granicy 50 kW cena może się „przeskakiwać” zależnie od implementacji.
- **Poprawka.** Każda reguła dostaje `id` i blok `match`. Specyficzność liczyć jako sumę: sieć = 4, prąd = 2, przedział mocy = 1. Wszystkie sieci zapisywać jako `"networks": "*"`. Przedziały są półotwarte `[min, max)` po mocy **złącza** danego prądu. Dwie pasujące reguły o tej samej specyficzności to błąd walidacji WP1, wykrywany w Pythonie (lub opcjonalne pole `priority`). Zestaw testów granicznych (49,9 / 50 / 150 kW) zapisać w planie, żeby WP1 i WP4 dostały te same oczekiwane wyniki.

---

## Problemy istotne

### I1. §4.5 — brakujące konstrukcje cenników, które już działają w Polsce
Dla każdego przypadku: czy da się zapisać w v0.1 i jakie minimalne rozszerzenie wystarczy (szczegóły schematu w „Proponowanych zmianach”).

| Przypadek z rynku | Przykład | v0.1 | Minimalne rozszerzenie |
|---|---|---|---|
| Różna cena AC/DC w abonamencie | Powerdot 9,99 zł: 2,15 AC / 2,39 DC; 24,99 zł: 1,99 / 2,19 [F]; GreenWay Energia Plus 29,99 zł: 1,75 / 2,40 [F] | tak (2 reguły) | — |
| Opłata postojowa z progiem zależnym od prądu | GreenWay 0,40 zł/min po 600 min AC / 60 min DC [F]; Orlen 0,40 zł/min po 720 AC / 60 DC [F] | częściowo | `idle_fee` na poziomie reguły już jest; dopisać `clock` |
| Próg liczony **od startu** ładowania, nie od końca | GreenWay: „liczony od rozpoczęcia usługi” [F] | niejednoznaczne | `clock: "session_start" \| "charging_end"` |
| Okno czasowe bez opłaty postojowej | GreenWay AC: brak opłaty 21:00–7:00 [F] | nie | `free_windows: [{"from":"21:00","to":"07:00"}]` (czas lokalny Europe/Warsaw) |
| Ceny zależne od pory dnia | [P] np. Tesla, część sieci w roamingu | nie | `schedule` w `match` (dni + godziny); poza MVP można tylko oznaczać `time_of_day_pricing: true` i pokazywać zakres |
| Kilka progów opłaty minutowej | [P] np. 0 zł do 60 min, potem X, po 120 min Y | nie (jeden `after_min`) | `time_fees` jako lista progów `{from_min, to_min, per_min}` |
| Naliczanie za każdą rozpoczętą minutę | GreenWay [F] | nie | `increment_min: 1` (zaokrąglenie w górę) |
| Limit opłaty (cap) | [P] | nie | `cap_pln` w progu opłaty |
| Promocja obniżająca także postojowe | Orlen: 0,40 → 0,32 zł/min w promocji DC [F] | tak (osobna taryfa z `valid_from/to`) | — |
| Wyłączenia kanałów | Orlen: promocja nie dotyczy płatności kartą ani roamingu [F]; GreenWay: plany tylko na stacjach własnych, nie partnerskich [F] | częściowo | `match.operator_ids` / `exclude_pool_ids`; w `networks.json` rozróżnić stacje własne i partnerskie |
| Rabat % od ceny aplikacji, nie od ad hoc | Electroverse [F] | nie | `percent_of_tariff` |
| Cena ad hoc + marża | [P] typowe dla aplikacji roamingowych | nie | `adhoc_plus` |
| Limity w abonamencie (kWh w cenie, rabat do N kWh) | [P] | nie | `included_kwh`, `discount_cap_kwh` na poziomie taryfy; break-even je uwzględnia |
| Darmowe miesiące, minimalny okres | Powerdot: pierwszy miesiąc gratis [F], przez Electroverse pierwsze 2 miesiące [F] | tylko `notes` | `trial_months`, `min_commitment_months` (informacyjnie; break-even liczyć bez okresu próbnego) |
| Plan „na pojazd” | GreenWay: plan obejmuje jeden pojazd [F] | `notes` | wystarczy `notes` |
| VAT | GreenWay: „Ceny zawierają podatek VAT” [F]; cenniki flotowe bywają netto [P] | brak pola | `prices_include_vat` (wymagane); walidator odrzuca `false` w MVP albo silnik mnoży przez 1,23 |
| Waluta inna niż PLN | [P] np. subskrypcje paneuropejskie | pole `currency` bez semantyki | w MVP wymusić `"PLN"` w schemacie |
| Opłata za sesję | [F] AFIR: dla ≥50 kW cena ad hoc ma się opierać na kWh, bez opłat transakcyjnych | tak | — (rzadkie przy DC ≥50 kW) |

Dodatkowo:
- **Brak jawnej taryfy bazowej „ad hoc”.** `breakEvenKwhPerMonth(…, baselineTariff, …)` i `rankTariffs` potrzebują ad hoc jako taryfy, a ad hoc nie występuje w `tariffs.json`. `kind: adhoc_override` nie ma zdefiniowanej semantyki. Poprawka: silnik syntetyzuje taryfę `id: "adhoc"` z danych EIPA (po interpretacji z K5). `adhoc_override` oznacza wtedy „reguła zastępuje interpretację ad hoc dla sieci X”, np. gdy EIPA ma ewidentnie złe dane, a właściciel ma cennik.
- **`ignore_adhoc_time_fees`** jest opisane w liście pól, ale nie ma go w przykładzie i nie wiadomo, czy należy do taryfy, czy do reguły. Domyślne `false` (dziedziczenie opłat minutowych ad hoc) jest ryzykowne dla abonamentów, które mają własne opłaty postojowe. Grozi to podwójnym liczeniem. Poprawka: pole na poziomie reguły, `adhoc_time_fees: "inherit" | "ignore"`, wymagane i bez wartości domyślnej.

### I2. §5 — break-even „per punkt” i brak czasu jako parametru
- `breakEvenKwhPerMonth(…, point, …)` liczy opłacalność na jednym punkcie, a kierowca ładuje w wielu miejscach. Wynik bywa skrajny (np. „opłaca się od 3 kWh”, gdy akurat ten punkt ma wysoką cenę ad hoc). Poprawka: w MVP pokazywać break-even dla wybranego punktu **i** dla „mediany cen ad hoc sieci” (liczonej w importerze do `quality.json` lub osobnego `network_stats.json`). Opis w UI: „przy ładowaniu głównie na stacjach tej sieci”.
- Silnik ma być czysty, a sprawdza `valid_to w przeszłości`, więc potrzebuje „teraz”. Dodać parametr `now` (Date, strefa Europe/Warsaw) do `priceForPoint` i `rankTariffs`. Bez niego testy będą zależne od daty.
- `sessionCost(priceResult, {kwh, minutes})` wymaga minut, ale UI ma tylko suwak kWh. Poprawka: w §5 opisać wyprowadzenie `minutes = kwh / min(moc złącza, moc auta) × współczynnik` (np. 1,25 dla DC). Do UI dodać pole „moc ładowania mojego auta AC/DC” w `localStorage`.

### I3. §6 tabela, WP5, WP2, WP6 — błędne lub ukryte zależności
- **WP5** w „Gotowe gdy” wymaga uruchomienia na wyniku „WP2 `--fixtures`”, a w tabeli zależy tylko od WP1 i WP4. Poprawka: WP1 dostarcza też **przykładowe pliki wyjściowe** `fixtures/site-data/stations.json`, `dynamic.json` i `quality.json`, zgodne ze schematami. Wtedy WP5 nie zależy od WP2.
- **WP2 `quality.py`** porównuje z „poprzednią publikacją”, a sposób jej pobrania wybiera dopiero WP6. Poprawka: WP2 przyjmuje `--previous-dir PATH` (opcjonalne; gdy brak, kontrola spadku jest pomijana z ostrzeżeniem). WP6 tylko dostarcza tę ścieżkę.
- **WP3** wymaga prawdziwych danych, których agent nie ma. Kryterium „≥ 95% punktów sieci z MVP ma `network_id`” jest przy tym kołowe, bo „punkty sieci” definiuje właśnie mapowanie. Poprawka: narzędzie `list_operators.py` przenieść do WP2. Mapowanie wykonuje **właściciel** na wycinku z F0 (lub agent z zacommitowanym `operator.json` w wersji id+nazwa). Kryterium: „lista 30 największych operatorów EIPA (po liczbie punktów) jest zmapowana lub świadomie oznaczona jako `null` z komentarzem”.
- **WP8** zależy tylko od WP1, a stoi w F3. To praca o najdłuższym czasie realizacji (ręczne sprawdzanie aplikacji) i stanowi rdzeń wartości projektu. Poprawka: przenieść WP8 do F2, równolegle z WP2/WP4. Warunek wstępny: decyzje §9 pkt 2–3.
- **§9 pkt 1 (prywatne czy publiczne)** blokuje WP5 (kafelki), WP10 (formalności) i wybór widoczności repo. To ostatnie ma wpływ na koszty (I6). Poprawka: decyzja obowiązkowa w F0.

### I4. WP2, WP6 — progi jakości mogą zablokować publikację na stałe
- „> 50% punktów bez statusu” to próg absolutny przyjęty bez znajomości danych. Jeśli wielu operatorów nie raportuje statusu ([P]: obiekt `status` w EIPA jest opcjonalny/„electric only” [F]), strona nigdy się nie zaktualizuje. Podobnie „spadek > 10%” po jednorazowym czyszczeniu rejestru zatrzyma publikację bez możliwości obejścia.
- Poprawka: progi względne (spadek liczby punktów ze statusem o więcej niż 20 pp względem poprzedniej publikacji), wartości w `importer/config` z komentarzem „skalibrować po F0”. Dodać `workflow_dispatch` z wejściem `force_publish: true`, które pomija blokadę jakości i zapisuje to w `quality.json`.
- Brakuje kontroli sensowności wartości: współrzędne poza obrysem Polski lub zamienione lat/lon, ceny `kWh` poza zakresem 0,5–6 zł, ceny `min` poza zakresem 0–3 zł, `ts` ceny starszy niż 365 dni. Takie rekordy nie mają blokować publikacji, tylko dostać flagę `suspect: true` i trafić do raportu, a UI ma je pokazywać z ostrzeżeniem.
- Brak reguły nieświeżości statusu. Pole `status_ts` jest w kontrakcie, ale nikt go nie używa. Poprawka: status starszy niż 60 min (konfigurowalne) UI pokazuje jako „nieznany”.

### I5. WP5, §4.3, §10 — odświeżanie co 5 min jest niewykonalne na GitHub Pages
- GitHub Pages wysyła `Cache-Control: max-age=600` i tego nie da się zmienić [F, źródło z odpowiedzi supportu GitHub; stan bieżący — P]. Harmonogramy Actions się opóźniają, zwłaszcza na początku godziny, a przy dużym obciążeniu zadania mogą być porzucane [F]. Statusy w EIPA same w sobie mają opóźnienie [P].
- W praktyce status na stronie będzie miał 10–30 min opóźnienia, a odpytywanie w UI co 5 min bez cache-bustingu zwraca kopię z cache.
- Poprawka: UI odpytuje co 10 min z parametrem `?t=<generated_at>`. Lepiej, żeby `stations.json` zawierał wskazanie na plik `dynamic-<timestamp>.json` lub żeby był mały `latest.json` z `generated_at`. W UI zawsze widać „statusy z HH:MM”. W §1.1 napisać uczciwie, że status jest orientacyjny (opóźnienie do ok. 30 min). Cron ustawić na minuty inne niż :00, np. `7-59/15 * * * *`.

### I6. §2, WP6 — koszty i widoczność repo nie są ustalone
- Actions na standardowych runnerach w **publicznych** repo są darmowe [F]. W repo prywatnym limit planu Free jest wyrażony kwotą (12 USD/mies.) [F]. Uruchomienie co 10–15 min to ok. 3–4,5 tys. uruchomień miesięcznie, co przy ≥1 min na uruchomienie przekroczy darmowy limit [P, szacunek]. Pages z repo prywatnego wymaga płatnego planu [P].
- Poprawka: w F0 zapisać decyzję „repo publiczne”. Skutek: fixtures, taryfy i issues są publiczne, więc tym bardziej K1 nie może wymagać sekretów w plikach.

### I7. WP6 — współbieżność i kolejność dwóch harmonogramów
- W domyślnym trybie `concurrency` nowo zakolejkowane uruchomienie **anuluje** wcześniejsze oczekujące w tej samej grupie [F]. Jeśli w trakcie szybkiego odświeżenia zakolejkuje się nocny pełny import, a po nim kolejne szybkie odświeżenie, pełny import zostanie anulowany. Dobowe dane mogą się wtedy po cichu nie odświeżać.
- Poprawka: grupa `concurrency` z `queue: max` (dostępne [F]) albo logika „szybki job robi pełny import, jeśli `stations.json` jest starszy niż 24 h”. Ta druga opcja jest odporniejsza na porzucone uruchomienia crona. Dodać alarm: pełny import starszy niż 48 h otwiera issue.

### I8. WP6, §10 — utrzymanie crona: 60 dni nieaktywności
- Fakt potwierdzony: w publicznym repo harmonogramy są wyłączane po 60 dniach bez aktywności w repozytorium [F]. Powiadomienia o harmonogramach trafiają do osoby, która ostatnio zmieniła składnię crona [F].
- Plan proponuje „comiesięczny workflow podtrzymujący”. Nie jest pewne, czy uruchomienia workflowów i wdrożenia Pages liczą się jako „aktywność” [P]. Poprawka: podtrzymywanie przez wywołanie API `PUT /repos/{owner}/{repo}/actions/workflows/{id}/enable` z `permissions: actions: write`, zamiast pustych commitów. Dodać zewnętrzny wskaźnik świeżości: UI pokazuje czerwony baner, gdy `generated_at` jest starszy niż 2 h (statusy) lub 48 h (stacje).
- Warunki GitHub Actions zabraniają m.in. aktywności obciążającej serwery nieproporcjonalnie do korzyści i np. używania Actions „jako CDN lub części aplikacji serverless” [F]. Cykliczny ETL publikujący stronę projektu jest raczej dozwolony, ale to granica interpretacyjna [P]. Wpisać do ryzyk z mitygacją „ścieżka migracji na VPS” (już jest w §2.1).

### I9. §2, WP5, WP11 — bezpieczeństwo frontendu: XSS z danych EIPA
- Nazwy, adresy, `accessibility` i `literal` w EIPA wpisują operatorzy, a strona pokaże je w popupach Leaflet. `bindPopup` przyjmuje HTML. Plan nie wspomina o escapowaniu. Dotyczy to też `notes` taryf i `website` sieci (schemat `javascript:`).
- Poprawka: w §8 dodać zasadę: „Dane zewnętrzne i ręczne renderujemy wyłącznie przez `textContent` lub jawną funkcję `escapeHtml`; URL-e tylko `https:`”. Do WP5 dodać test z fixture zawierającym `<img src=x onerror=…>` w nazwie stacji. W WP0 dodać nagłówek CSP przez `<meta http-equiv="Content-Security-Policy">` (Pages nie pozwala ustawiać nagłówków HTTP [P]).

### I10. §2, WP5 — łańcuch dostaw CDN i prywatność
- Biblioteki z publicznego CDN oznaczają zależność od jego dostępności oraz przekazywanie IP użytkownika stronie trzeciej. Same SRI nie chronią przed niedostępnością.
- Poprawka: skopiować przypięte wersje Leaflet (BSD-2-Clause [P: licencja wg wiedzy recenzenta, nie potwierdzona w pobranym źródle]) i Leaflet.markercluster (MIT [F]) do `web/vendor/` razem z plikami licencji. To nie jest krok budowania, a eliminuje problem.
- Przypiąć **Leaflet 1.9.x**. Gałąź 2.0 (alfa) usuwa globalne `L`, przechodzi na ESM i wymaga polyfillu dla starszych wtyczek [F]. Markercluster deklaruje wymaganie Leaflet 1.x [F]. Agent wybierający „najnowszą” wersję może trafić na niezgodność.
- Akcje GitHub przypiąć do SHA commita, nie do tagu (WP0 zamiast WP11).

### I11. WP5 — kafelki mapy
- Zasady OSM [F]: wyraźna atrybucja, poprawny Referer (przeglądarki go wysyłają), zakaz pobierania z wyprzedzeniem i użycia offline, brak SLA, możliwa blokada bez uprzedzenia (szczególnie dla serwisów komercyjnych lub zbierających darowizny).
- Darmowe progi dostawców: Stadia Free to 200 000 kredytów miesięcznie, **bez użycia komercyjnego** [F]. MapTiler Free to 100 tys. zapytań API i 5 tys. sesji miesięcznie, „personal/non-commercial”, z logo [F].
- Klucz API w stronie statycznej jest publiczny, więc trzeba go ograniczyć do domeny. Przy reklamach, darowiznach lub afiliacji oba darmowe plany mogą być niedozwolone.
- Poprawka: w §9 pkt 5 dopisać kryterium decyzji „czy serwis będzie zbierał darowizny/reklamy”. Do WP5 dodać limit `maxZoom`/`minZoom` i zakaz prefetchu. Wymagania co do klucza: ograniczenie do domeny, przechowywanie w `config.js`.

### I12. WP7 — radar: duży koszt, mała pewność, zbędny w MVP
- Hashowanie znormalizowanego HTML da dużo fałszywych alarmów (banery cookies, losowe identyfikatory) [P]. Strony cenników w formie SPA zwrócą pusty szablon [P]. PDF-y bywają generowane ponownie z nowym hashem bez zmian treści [P]. Cache Actions jest usuwany po 7 dniach bez dostępu i nie da się nadpisać istniejącego klucza [F], więc stan trzeba zapisywać pod nowym kluczem z `restore-keys`.
- Poprawka: w MVP zostawić tylko część „taryfa starsza niż 45 dni → issue” (prosta i niezawodna). Radar treści przenieść do F5. Jeśli zostaje: dla PDF porównywać wyekstrahowany tekst (wymaga zależności spoza biblioteki standardowej; do uzasadnienia), a stan trzymać w gałęzi `radar-state`.

### I13. WP1 — własny walidator JSON Schema to zbędne ryzyko
- Ręczna implementacja „podzbioru JSON Schema” to osobny projekt o dużej powierzchni błędów, a zasada „tylko stdlib” chroni głównie runtime importera.
- Poprawka: dopuścić `jsonschema` (przypięte z hashem w `requirements-dev.txt`) **wyłącznie w CI i testach**. Importer w runtime dalej działa na stdlib i waliduje kluczowe niezmienniki ręcznie (typy, wymagane pola, zakresy). WP1 skupia się na regułach ponad schematem (unikalność, konflikty, specyficzność).

### I14. WP9 — zgłoszenia wymagają konta GitHub i są publiczne
- Issue forms obsługują prewypełnianie pól z URL [F], ale zgłoszenie wymaga konta GitHub [P, standard], co dla kierowców jest barierą. Treść, w tym zrzuty ekranu z aplikacji, jest publiczna. Na zrzutach mogą być imiona, numery kart czy historia ładowań, czyli dane osobowe, za które właściciel odpowiada jako moderator.
- Poprawka: w formularzu ostrzeżenie „zamaskuj dane osobowe na zrzucie”, checkbox potwierdzenia i etykieta do moderacji. Rozważyć prostszą alternatywę na MVP: link `mailto:` lub formularz zewnętrzny. WP9 przesunąć do F5.

### I15. §10 — pominięte ryzyka
Do tabeli ryzyk dopisać:

| Ryzyko | Wpływ | Mitygacja |
|---|---|---|
| Warunki ponownego wykorzystania danych EIPA nieznane (strona dokumentacji nie podaje licencji [F]; UDT nie odpowiada za aktualność danych operatorów [F]) | Ryzyko prawne przy publikacji | F0: sprawdzić regulamin konta i warunki; atrybucja „Źródło: EIPA/UDT”; zastrzeżenie o aktualności |
| Błędne ceny ad hoc wpisane przez operatorów (ceny w groszach, zamienione jednostki, stare `ts`) | Złe ceny bazowe, a przez `percent_of_adhoc` także złe ceny pakietowe | Kontrole sensowności (I4), flaga `suspect`, pokazywanie `ts` ceny |
| Ceny aplikacji roamingowych ≠ ad hoc | Systematycznie błędne porównania | K4: weryfikacja na próbie stacji, `percent_of_tariff` |
| XSS przez dane operatorów | Przejęcie strony w przeglądarce użytkownika | I9 |
| Kompromitacja akcji GitHub lub CDN | Wstrzyknięcie kodu, wyciek sekretu EIPA | Przypięcie SHA, vendoring, minimalne `permissions`, sekret tylko w jobie importu |
| Prywatność: geolokalizacja i kafelki | Dostawca kafelków widzi IP i obszar mapy; GitHub Pages loguje IP [P] | Geolokalizacja tylko na żądanie (przycisk), nigdy automatycznie; współrzędnych nie zapisywać w `localStorage` ani URL; opis w „O projekcie” |
| Dane osobowe w zgłoszeniach | RODO, moderacja | I14 |
| Pojedynczy opiekun (bus factor), zmęczenie ręczną weryfikacją co 45 dni | Taryfy nieświeże | Mniej taryf w MVP; 45 dni → wygaszanie (szara cena) po 90 dniach |
| Zmiany w Leaflet 2.0 | Niezgodność wtyczek | I10 |
| Odbiór jako porównywarka z błędnymi cenami (reklamacje sieci, znaki towarowe) | Prawne/wizerunkowe | Zastrzeżenia, ścieżka korekty, brak logotypów (już jest) |
| Istniejąca konkurencja (np. finwire.pl publikuje mediany cen ad hoc per sieć z EIPA [F]) | Mniejsza wartość dodana | Wyróżnik: ceny pakietowe i break-even; skupić MVP właśnie na tym |

---

## Drobne uwagi

1. **§4.2, GeoJSON.** `generated_at` i `source` jako „foreign members” w `FeatureCollection` są dopuszczalne [P: RFC 7946 pozwala na foreign members], ale lepiej trzymać je w osobnym `meta.json`, żeby nie łamać narzędzi GeoJSON.
2. **§4.3.** Zdefiniować `availability`/`status` jako `null`, gdy brak danych w EIPA (obiekt `status` dotyczy tylko punktów elektrycznych i nie zawsze występuje [F]).
3. **§4.4.** Regex w stylu `(?i)powerdot` działa w Pythonie, ale nie w JS (`(?i)` nie jest obsługiwane w JS) [P]. Jeśli wzorce mają kiedyś działać po stronie przeglądarki, zapisać flagę osobno (`"flags": "i"`) albo zastrzec, że dopasowanie wykonuje tylko Python.
4. **WP0.** `node --test web/tests` na pustym katalogu może zakończyć się błędem [P]. Dodać test-zaślepkę. Przypiąć wersje: `actions/setup-python` 3.12 i `actions/setup-node` (np. 22 LTS). Dodać `web/package.json` z `"type": "module"` (bez zależności), żeby `pricing.js` był jednoznacznie ESM w Node.
5. **WP0.** Dodać `.editorconfig` i jedną komendę `make test` / `scripts/test.sh`, żeby każdy agent uruchamiał testy identycznie.
6. **§4.5.** Wartość `kind: "payg"` jest sensowna. Warto dodać `kind: "membership"` (opłata stała bez rabatu energii, np. pakiety z dostępem). Opcjonalne.
7. **§4.5.** Doprecyzować: `monthly_fee` jest brutto i pokazywany w UI zawsze, także gdy taryfa nie ma reguły na punkcie.
8. **§4.5.** Taryfa „nieświeża” po 45 dniach: dodać drugi próg (np. 90 dni), po którym cena nie bierze udziału w „najtaniej w okolicy”.
9. **§4.6.** Pole `selector_hint` występuje tylko w jednym przykładzie, a `keywords` tylko dla RSS. Schemat powinien to wyrazić przez `oneOf` po `kind`.
10. **WP5.** „< 3 s na średnim telefonie” jest niemierzalne. Podać metodę: Lighthouse, profil „Moto G Power”, throttling 4G, wynik LCP < 3 s na danych wielkości produkcyjnej. WP1 powinien wygenerować syntetyczny zbiór 8 tys. lokalizacji i 14 tys. punktów do testu wydajności. Markercluster deklaruje obsługę 10–50 tys. znaczników z `chunkedLoading` [F].
11. **WP5.** Geolokalizacja: tylko po kliknięciu przycisku, z obsługą odmowy. Środek mapy jako domyślny.
12. **WP6.** „Cron działa 48 h” to kryterium dla właściciela, nie dla agenta. Zapisać to wprost.
13. **WP11.** „Testy na prawdziwych danych” bez sekretów: pozwolić agentowi pobrać opublikowane `site/data/*.json` z Pages, bo te dane są publiczne.
14. **§8.4.** Agent WP8 potrzebuje dostępu do sieci (cenniki publiczne). Zaznaczyć, że to wyjątek od „testy offline” i że należy szanować `robots.txt` i regulaminy stron.
15. **§1.1.** „Wszystkich ogólnodostępnych ładowarek”: zakres EIPA to infrastruktura zgłoszona przez operatorów. Sformułować jako „wszystkich zgłoszonych w EIPA”.
16. **Strefa czasowa.** Dane w UTC, okna czasowe taryf w czasie lokalnym Europe/Warsaw (z DST). Zapisać w konwencjach §4.
17. **§9.** Brak pytania o domenę i nazwę projektu (wpływa na klucze API kafelków ograniczane do domeny).

---

## Zweryfikowane fakty

| Co sprawdzono | Wynik | Źródło |
|---|---|---|
| Dokumentacja EIPA: pliki | 6 plików (`dictionary`, `operator`, `pool`, `station`, `point`, `dynamic`), każdy z tablicą `data` i znacznikiem `generated` — **zgodne z §4.1** | https://eipa.udt.gov.pl/reader/docs |
| EIPA: uwierzytelnienie i limit | Dostęp „po zarejestrowaniu się”, godzinowy limit pobrań; **brak opisu auth, URL-i i wartości limitu** w dokumentacji | jw. |
| EIPA: `dynamic.json` | `point_id`, `prices[]` (`price` PLN, `unit` np. min/kWh/m3, opcjonalnie `literal`, `ts`), ceny dla klientów bez umowy; `status` (tylko elektryczne): `availability` 1/0, `status` 1 wolny / 0 zajęty — **zgodne z §4.1** | jw. |
| EIPA: `pool.accessibility` | „wskazówki dotarcia do bazy”, nie godziny; godziny w `operating_hours`, wyłączenia w `closing_hours` — **niezgodne z `access_notes` w §4.2** | jw. |
| EIPA: typy stacji | `station.type` E/G/H; `point.json` obejmuje też CNG/LNG/wodór — **plan nie filtruje** | jw. |
| EIPA: AC/DC | Tryb w `charging_solutions[].mode` → słownik `charging_mode` (np. `Mode1-AC-1p`); `connectors[].power` w kW | jw. |
| EIPA: licencja | Dokumentacja nie podaje licencji; UDT nie odpowiada za aktualność danych operatorów | jw. |
| Alternatywne źródło DATEX II | KPD (GDDKiA) wskazuje `datex_energy.xml`, `datex_status.xml` na `eipa.udt.gov.pl/static/datex/`; dostępności nie udało się potwierdzić (pobranie nieudane) | https://kpd.gddkia.gov.pl/?p=3789 |
| Skala danych | Koniec lipca 2026: 13 454 ogólnodostępne punkty, 6 751 DC; 21% punktów DC może ładować też AC | https://www1.pzpm.org.pl/pl/content/download/22387/269384/file/Licznik_Elektromobilnosci_PZPM_PSNM_informacja_prasowa_2026-08-21.pdf |
| GitHub Actions `schedule` | Min. interwał 5 min; możliwe opóźnienia (m.in. na początku godziny) i porzucanie zadań przy dużym obciążeniu; tylko gałąź domyślna; w publicznym repo wyłączenie po 60 dniach bez aktywności — **§6 WP6 poprawnie** | https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows |
| GitHub Actions `concurrency` | Domyślnie nowe oczekujące uruchomienie anuluje poprzednie oczekujące; dostępne `queue: max` (do 100 oczekujących) | https://docs.github.com/en/actions/writing-workflows/choosing-what-your-workflow-does/control-the-concurrency-of-workflows-and-jobs |
| Cache Actions | Usuwanie po 7 dniach bez dostępu; 10 GB/repo domyślnie; nie można zmienić zawartości istniejącego klucza | https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching |
| Koszt Actions | Standardowe runnery w publicznych repo darmowe; plan Free dla prywatnych: limit kwotowy 12 USD/mies. | https://docs.github.com/en/billing/concepts/product-billing/github-actions |
| Warunki Actions | Zakaz aktywności obciążającej nieproporcjonalnie do korzyści, m.in. „jako CDN lub część aplikacji serverless” | https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features |
| GitHub Pages limity | Witryna ≤ 1 GB; wdrożenie timeout 10 min; miękki limit 100 GB/mies. transferu; limit 10 buildów/h **nie dotyczy** własnych workflowów Actions; zakaz użycia jako darmowego hostingu biznesu online; możliwe 429 | https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits |
| Cache GitHub Pages | `Cache-Control: max-age=600`, bez możliwości zmiany (odpowiedź supportu GitHub, źródło archiwalne — aktualność [P]) | https://backiee.wasmer.app/http_webapps_stackexchange_com/questions/119286/caching-assets-in-website-served-from-github-pages |
| Issue forms z URL | Można prewypełniać pola tekstowe formularzy parametrami URL; zbyt długi URL → 414 | https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-an-issue |
| Zasady kafelków OSM | Wyraźna atrybucja, poprawny User-Agent/Referer, nie omijać cache, zakaz pobierania z wyprzedzeniem i offline, brak SLA, możliwa blokada bez uprzedzenia | https://operations.osmfoundation.org/policies/tiles/ |
| Stadia Maps Free | 200 000 kredytów/mies., „Commercial use not allowed” | https://stadiamaps.com/pricing/ |
| MapTiler Free | 100 tys. zapytań API, 5 tys. sesji/mies., „personal, or non-commercial use”, logo MapTiler | https://www.maptiler.com/cloud/plans |
| Leaflet | Najnowsza stabilna 1.9.4; 2.0 tylko alfa; 2.0 usuwa globalne `L`, ESM domyślnie, polyfill dla starych wtyczek | https://github.com/Leaflet/Leaflet/releases |
| Leaflet.markercluster | Licencja MIT; wymaga Leaflet 1.x; 10–50 tys. znaczników z `chunkedLoading` | https://github.com/Leaflet/Leaflet.markercluster |
| Cennik GreenWay (od 01.05.2026) | Plany 0 / 29,99 / 79,99 zł; ceny AC/DC różne; postojowe 0,40 zł/min po 600 min AC / 60 min DC, liczone od startu, za każdą rozpoczętą minutę; brak opłaty AC 21:00–7:00; plany tylko na stacjach własnych; „Ceny zawierają VAT” | https://greenwaynetwork.com/wp-content/uploads/2026/04/GWPL_pricelist_PL_01_05_2026.pdf |
| Abonament Powerdot (XI 2026) | 9,99 zł (2,15 AC / 2,39 DC) i 24,99 zł (1,99 / 2,19); pierwszy miesiąc gratis — **potwierdza §9 pkt 3** | https://superbiz.se.pl/firma/powerdot-tnie-ceny-ladowania-nowy-abonament-juz-w-polsce-aa-YW78-L2Yq-hCtQ.html |
| Subskrypcje Electroverse | Per operator, opłata miesięczna, rabat procentowy na ładowanie u operatora, zależny od kraju i lokalizacji; Powerdot w PL — pierwsze 2 miesiące gratis | https://electroverse.com/community/electroverse-features/electroverse-subscriptions-what-are-they-and-how-to-sign-up |
| Orlen Charge | AC 1,95 / DC 2,69 zł/kWh; postojowe 0,40 zł/min po 60 min DC / 720 min AC; promocja DC −20% z wyłączeniem płatności kartą i roamingu | https://orlencharge.pl/en/pricing/ |
| Elocity (dane EIPA) | Ceny ad hoc AC 1,09–4,90 zł/kWh (mediana 1,91), 254 punkty bez ceny — duża zmienność per punkt | https://finwire.pl/sieci-ladowania/elocity |
| AFIR | Dla ≥50 kW cena ad hoc oparta na kWh, dopuszczalna opłata postojowa za minutę, bez opłat transakcyjnych; MSP muszą pokazać cenę przed sesją | https://alternative-fuels-observatory.ec.europa.eu/node/941 |

Nie zweryfikowano (przypuszczenia): czy ceny w EIPA są brutto; format i dostępność plików DATEX; czy Ionity Passport jest dostępny w PL w PLN; czy GitHub Pages kompresuje JSON gzipem; czy uruchomienia workflowów liczą się jako „aktywność” w regule 60 dni; licencja Leaflet (BSD-2-Clause wg wiedzy recenzenta).

---

## Proponowane zmiany w planie

Gotowe do naniesienia, w kolejności sekcji.

### Z1. §1.1 Zakres MVP: przycięcie (zamienić listę)
```
- Lokalizacje, złącza (z rodzajem prądu per złącze), moc wszystkich elektrycznych lokalizacji zgłoszonych w EIPA.
- Cena ad hoc z EIPA dla każdego punktu (z datą `ts`), interpretowana wg data/adhoc_interpretation.json.
- Ceny pakietowe dla 2–3 sieci i 4–6 taryf (Powerdot ×2, GreenWay ×2, Electroverse PAYG/subskrypcja Powerdot po weryfikacji K4).
- Wybór „moich pakietów” (localStorage), porównanie cen na stacji, „najtaniej w okolicy”, próg opłacalności.
- Data weryfikacji przy każdej cenie pakietowej, zastrzeżenie o orientacyjnym charakterze cen.
- Automatyczna aktualizacja EIPA raz na dobę (stacje + ceny ad hoc). Statusy wolna/zajęta — Faza 2 (MVP+).
- Przypomnienie o taryfach starszych niż 45 dni (issue). Radar zmian cenników i formularz zgłoszeń — F5.
```

### Z2. §4 Konwencje: dopisać
```
- Czas danych w UTC; okna czasowe w taryfach (godziny) w czasie lokalnym Europe/Warsaw (z DST).
- Ceny w PLN brutto; jeśli źródło podaje netto, przelicza człowiek przy wpisie (pole prices_include_vat musi być true).
- Identyfikatory EIPA jako liczby; w kluczach słowników JSON jako stringi dziesiętne.
- Tylko stacje station.type == "E"; punkty bez złącza elektrycznego są pomijane i liczone w quality.json.
- Wszystkie teksty z EIPA i plików ręcznych są niezaufane: renderowanie tylko jako tekst.
```

### Z3. §4.1: dopisać akapit
```
Dokumentacja EIPA nie opisuje mechanizmu uwierzytelnienia ani adresów pobierania. Przed WP1 właściciel (F0)
wykonuje pierwsze ręczne pobranie i uzupełnia docs/EIPA_ACCESS.md (bez sekretów: URL-e z placeholderami,
typ auth, nazwy nagłówków, wartość limitu, rozmiary, Content-Encoding, czy ceny są brutto) oraz commituje
przycięty prawdziwy wycinek do fixtures/eipa/real-sample/. Sprawdza też dostępność plików DATEX II
(eipa.udt.gov.pl/static/datex/*.xml, wskazanych przez KPD GDDKiA) jako alternatywy bez rejestracji.
```

### Z4. §4.2: nowy przykład właściwości Feature
```json
"properties": {
  "id": 12345,
  "kind": "pool",
  "station_ids": [222, 223],
  "name": "…",
  "address": "ul. Przykładowa 1, 00-001 Warszawa",
  "city": "Warszawa", "province": "mazowieckie",
  "operator_id": 678, "operator_name": "…", "network_id": "powerdot",
  "directions": "wjazd od ul. Bocznej",
  "opening_hours": [{"weekday": 1, "from": "00:00", "to": "24:00"}],
  "closed_until": null,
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
```
Do tego: `generated_at`/`source` przenieść do `site/data/meta.json`. Prąd wyznaczać ze słownika `charging_mode` (nazwa zawiera „AC”/„DC”); regułę opisać w README importera.

### Z5. §4.3: zmiany
```
- availability/status mogą być null (brak obiektu status w EIPA).
- adhoc[] dodatkowo "suspect": bool (wynik kontroli sensowności).
- Status starszy niż STATUS_MAX_AGE_MIN (domyślnie 60) UI traktuje jako „nieznany”.
- Odświeżanie: zgodnie z decyzją §9 pkt 6, nie częściej niż co 10 min (GitHub Pages cache max-age=600);
  UI pobiera z parametrem ?v=<meta.generated_at>.
```

### Z6. Nowy §4.4a: `data/adhoc_interpretation.json`
```json
{
  "rules": [
    {"network_id": "greenway", "current": "DC", "unit": "min", "as": "idle", "from_min": 60, "clock": "session_start", "increment_min": 1},
    {"network_id": "greenway", "current": "AC", "unit": "min", "as": "idle", "from_min": 600, "clock": "session_start", "free_windows": [{"from": "21:00", "to": "07:00"}]}
  ],
  "default": {"unit": "min", "as": "unknown"}
}
```
Składnik `as: "unknown"` daje w silniku `reason: "adhoc_time_fee_uninterpreted"`, a w UI gwiazdkę i oryginalny `literal`.

### Z7. §4.5: model taryf v0.2 (zastąpić przykład i listę pól)
```json
{
  "id": "greenway-plus",
  "provider": "GreenWay", "name": "Energia Plus", "kind": "subscription",
  "monthly_fee": 29.99, "currency": "PLN", "prices_include_vat": true,
  "included_kwh": null, "discount_cap_kwh": null,
  "trial_months": 0, "min_commitment_months": 1,
  "valid_from": "2026-05-01", "valid_to": null,
  "source_url": "https://greenwaynetwork.com/…pdf", "source_type": "pdf",
  "verified_at": "2026-12-05", "verified_by": "właściciel", "notes": "Tylko stacje własne GreenWay.",
  "rules": [
    {
      "id": "dc",
      "match": {"networks": ["greenway"], "current": "DC", "power_kw_min": null, "power_kw_max": null,
                "operator_ids": null, "exclude_pool_ids": [], "schedule": null},
      "energy": {"type": "fixed_per_kwh", "value": 2.40},
      "session_fee": 0,
      "time_fees": [
        {"kind": "idle", "per_min": 0.40, "from_min": 60, "to_min": null, "clock": "session_start",
         "increment_min": 1, "cap_pln": null, "free_windows": []}
      ],
      "adhoc_time_fees": "ignore"
    }
  ]
}
```
Typy `energy.type`: `fixed_per_kwh` | `same_as_adhoc` | `percent_of_adhoc` | `adhoc_plus` (`value` PLN/kWh, opcjonalnie `min`/`max`) | `percent_of_tariff` (`base_tariff`, `value`).
`match.networks`: lista id albo `"*"`. `schedule`: `null` lub `[{"weekdays": [1,…,7], "from": "HH:MM", "to": "HH:MM"}]` (poza MVP walidator może odrzucać wartość inną niż `null`).

Specyficzność = 4·(sieć ≠ `*`) + 2·(prąd ≠ `any`) + 1·(ograniczony przedział mocy). Przedziały są półotwarte `[min, max)` po mocy złącza danego prądu. Dwie pasujące reguły o równej specyficzności to błąd walidacji.

Silnik dokłada syntetyczną taryfę `id: "adhoc"` z danych EIPA i `adhoc_interpretation.json`. `kind: "adhoc_override"` oznacza „reguły tej taryfy zastępują interpretację ad hoc dla wskazanych sieci”.

### Z8. §5: API
```js
priceForPoint(point, current, adhocPrices, tariff, {now}) → {available, per_kwh, per_kwh_range, time_fees, session_fee, rule_id, reason, warnings[]}
sessionCost(priceResult, {kwh, minutes, start_local}) → number|null
breakEvenKwhPerMonth(subscription, baseline, priceContext) → number|null   // priceContext: punkt lub mediana sieci
rankTariffs(point, current, adhocPrices, tariffs, {kwh, minutes, userTariffIds, now})
```
Do wymagań dopisać:
- minuty z kWh: `minutes = kwh / min(moc złącza, moc auta) * 60 * 1.25` (współczynnik konfigurowalny);
- wspólny plik `fixtures/pricing-cases.json` (wejście + oczekiwany wynik), używany przez testy JS (WP4) i walidator Python (WP1) dla reguł dopasowania.

### Z9. §6 tabela zależności (zastąpić wiersze)
```
| WP1 | Kontrakty + fixtures EIPA (na wzór real-sample z F0) + przykładowe site-data + pricing-cases | WP0, F0 | agent |
| WP2 | Importer EIPA (+ list_operators.py, --previous-dir, kontrole sensowności) | WP1 | agent |
| WP3 | Mapowanie operatorów → sieci (30 największych operatorów) | WP2, F0 | właściciel (+ agent na zacommitowanej liście operatorów) |
| WP5 | Frontend mapy | WP1, WP4 (API) | agent |
| WP7 | Przypomnienia o nieświeżych taryfach (radar treści → F5) | WP1 | agent |
| WP8 | Pierwsze dane taryf | WP1, decyzje §9 pkt 2–3 | właściciel + agent |
| WP9 | Zgłoszenia użytkowników | → F5 | — |
```

### Z10. §6 WP2: zastąpić punkt `quality.py`
```
quality.py: (a) blokady: plik nie przechodzi schematu; liczba lokalizacji spadła o > QUALITY_MAX_DROP_PCT (domyślnie 10)
względem --previous-dir (gdy brak — ostrzeżenie, bez blokady); udział punktów ze statusem spadł o > 20 pp.
(b) flagi bez blokady: współrzędne poza bbox Polski (49.0–54.9 N, 14.1–24.2 E), cena kWh poza 0,5–6 zł, cena min poza 0–3 zł,
ts ceny > 365 dni → suspect: true. Progi w importer/config.py z komentarzem „skalibrować po F0”.
Wejście workflow_dispatch force_publish=true pomija blokady (zapis w quality.json).
```

### Z11. §6 WP5: dopisać
```
- Leaflet 1.9.x i Leaflet.markercluster 1.x skopiowane do web/vendor/ z plikami licencji (bez CDN w runtime).
- Wszystkie teksty z danych renderowane przez textContent; test z fixture zawierającym HTML w nazwie stacji.
- <meta http-equiv="Content-Security-Policy"> ograniczające skrypty do 'self'.
- Geolokalizacja wyłącznie po kliknięciu; współrzędnych nie zapisujemy.
- Odświeżanie dynamic co 10 min z ?v=<generated_at>; baner, gdy dane starsze niż 2 h (statusy) / 48 h (stacje).
- Gotowe gdy: działa na fixtures/site-data (WP1) i na syntetycznym zbiorze 8 tys. lokalizacji; Lighthouse mobile LCP < 3 s.
```

### Z12. §6 WP6: zastąpić uwagi
```
- Jeden workflow, jedna grupa concurrency z queue: max (bez cancel-in-progress).
- Cron szybki: "7-59/15 * * * *" (unikać pełnych godzin); job sam robi pełny import, gdy meta.stations_generated_at > 24 h.
- Poprzednie pliki: pobierane z opublikowanej strony (curl) do --previous-dir.
- permissions: contents: read, pages: write, id-token: write, issues: write; sekret EIPA tylko w kroku importu.
- Akcje przypięte do SHA.
- Podtrzymanie: comiesięczny workflow wywołujący API „enable workflow” (permissions: actions: write); issue, gdy pełny import > 48 h.
- Repozytorium publiczne (koszt Actions = 0).
- „Cron 48 h bez interwencji” weryfikuje właściciel.
```

### Z13. §7 Fazy (zastąpić)
```
| F0 | Właściciel: decyzje §9 pkt 1–3, 7; repo publiczne, Pages; rejestracja EIPA; pierwsze ręczne pobranie → docs/EIPA_ACCESS.md + fixtures/eipa/real-sample; sekrety | — |
| F1 | WP0 → WP1 | nie |
| F2 | WP2, WP4, WP8 równolegle; WP5 po zamrożeniu API (Z8) | tak |
| F3 | WP3 (właściciel), WP6 z importem DOBOWYM → pierwsza publiczna wersja | częściowo |
| F4 | Statusy co 15 min (rozszerzenie WP6), WP7 (przypomnienia), WP10, WP11 | tak |
| F5 | Radar treści, zgłoszenia (WP9), więcej sieci, okazje, PWA, migracja | — |
```
Kamień milowy MVP: strona publiczna z dobowo odświeżanymi lokalizacjami i cenami ad hoc oraz taryfami 2–3 sieci z datą weryfikacji. Statusy i radar to MVP+.

### Z14. §8: dopisać zasady
```
8. Dane zewnętrzne (EIPA, taryfy, zgłoszenia) są niezaufane: escapowanie, walidacja URL (tylko https:).
9. Akcje GitHub przypięte do SHA; biblioteki JS w web/vendor/ z licencjami.
10. Gdy plan jest niejednoznaczny: wybierz najprostszy wariant zgodny z kontraktem, zapisz w DECISIONS.md i oznacz w PR jako „do potwierdzenia”, zamiast zmieniać kontrakt.
11. Python stdlib w runtime; w CI dopuszczalne przypięte narzędzia testowe (jsonschema) z requirements-dev.txt.
```

### Z15. §9: dopisać pytania
```
8. Czy serwis będzie zbierał darowizny/reklamy? (darmowe plany kafelków Stadia/MapTiler są niekomercyjne)
9. Warunki ponownego wykorzystania danych EIPA (regulamin konta) — wymagana atrybucja?
10. Czy ceny w EIPA są brutto? (potwierdzić przy pierwszym pobraniu)
11. Domena i nazwa projektu (klucze API kafelków ograniczane do domeny).
```

### Z16. §10: dopisać wiersze z tabeli w I15.
