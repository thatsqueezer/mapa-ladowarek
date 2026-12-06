# Taryfy MVP — ustalenia i źródła (stan 2026-12-06, weryfikacja WP8)

Materiał wejściowy dla WP8. Wartości do weryfikacji przy wpisywaniu do `data/tariffs.json`; każda taryfa dostaje `source_url` i `verified_at`.

## Wyniki weryfikacji WP8 (2026-12-06)

Weryfikacja agenta WP8 w źródłach publicznych (WebSearch/WebFetch). Strony operatorów `powerdot.pl`, `powerdot.eu` i `15greenwaynetwork.com` były dla agenta niedostępne (brak zgody na pobranie) — dla Power Dot użyto komunikatów prasowych i mediów branżowych. Wynik wpisany do `data/tariffs.json`; decyzje modelowe: `docs/DECISIONS.md` D-025, D-026.

| Taryfa (`id`) | Ceny (zł/kWh brutto) i opłaty | Źródło (data) | Status |
|---|---|---|---|
| `greenway-standard` | 0 zł/mies.; AC 1,89 / DC 2,99; postój 0,40 zł/min po 60 min DC / 600 min AC (AC 21–7 bez opłaty) | PDF cennik od 01.05.2026 | potwierdzone; **zmienione** opłaty Plus/Max względem rankingu |
| `greenway-plus` | **29,99** zł/mies.; AC 1,75 / DC 2,40; postój jw. | PDF 01.05.2026 + elektromobilni.pl 20.11.2026 | potwierdzone |
| `greenway-max` | **79,99** zł/mies.; AC 1,60 / DC 2,10; postój jw. | jw. | potwierdzone |
| `greenway-*-promo-15` | DC −15%: Standard 2,54 / Plus 2,04 / Max 1,78; 20.11.2026–10.01.2027 | elektromobilni.pl 20.11.2026 (sponsorowany) | **nowe** |
| `powerdot-adhoc-override` | CCS2 **3,11**, CHAdeMO **2,99**, AC **2,47**; postojowe z EIPA (`inherit`) | gramwzielone.pl 21.10.2026, elektromobilni.pl 19.10.2026; lovev.pl 17.09.2026 (CHAdeMO, AC) | **zmienione** (było 3,14 / 3,01, bez AC); CCS pewne, CHAdeMO/AC średnio |
| `powerdot-sub-999` | 9,99 zł/mies.; AC 2,15 / DC 2,39; 1. miesiąc gratis; od 09.11.2026 | ISBnews/fleet.com.pl 10.11.2026, superbiz.se.pl 19.11.2026 | potwierdzone (media) |
| `powerdot-sub-2499` | 24,99 zł/mies.; AC 1,99 / DC 2,19; 1. miesiąc gratis | jw. | potwierdzone (media) |
| `orlen-charge-app` | AC 1,95 / DC 2,69 (od 01.04.2026, bez względu na moc); postój 0,40 zł/min po 60 min DC / 720 min AC | orlencharge.pl/en/pricing, aktualność Orlen 01.04.2026 | potwierdzone; brak aktywnej promocji |
| `electroverse-payg` | AC 2,26 / CCS2 2,85 / CHAdeMO 2,74 | obserwacja właściciela 2026-12-06, lovev.pl 17.09.2026, evstar.pl 07.07.2026 | aplikacyjna — brak porównania na 3–5 stacjach z `pool_id` |
| `electroverse-powerdot-sub` | 9,99 zł/mies., −28% od ceny stacji, 2 miesiące gratis | electroverse.com (aktualizacja XII 2026) | potwierdzone (oficjalne) |
| `elocity-payg` | Electroverse **+9,12%** | obserwacja właściciela + lovev.pl | hipoteza |

**Co się zmieniło względem materiału wejściowego:**
- **GreenWay — sprzeczność rozstrzygnięta.** Aktualny jest cennik PDF od 01.05.2026 (plany 0 / 29,99 / 79,99 zł). Ranking elektromobilni.pl (PLUS 4,99 / MAX 39,99) powtarza **wakacyjną promocję abonamentów** z 01.07.2026 „do końca wakacji” (elektromobilni.pl 30.06.2026: Plus 29,99 → 4,99, Max 79,99 → 39,99), która się skończyła. Artykuł z 20.11.2026 o promocji 15-lecia podaje znowu 29,99 i 79,99 zł. Ceny kWh planów w rankingu są zgodne z PDF. Cena „Jednorazowa” (ad hoc) w PDF: AC 2,05 / DC 3,25 — w EIPA operator 1834 ma DC 3,25 i AC 2,06.
- **GreenWay — promocje:** „15 lat” (DC −15% na stacjach własnych w planach Standard/Plus/Max, 20.11.2026–10.01.2027, AC bez zmian) oraz „Mapa Dobrych Cen” (wybrane stacje DC od 1,50 zł/kWh, bez listy stacji — nie wpisana).
- **Power Dot — standardowa stawka DC obniżona z 3,14 do 3,11 zł/kWh w X 2026**; na ponad 40% stacji DC stawki niższe niż bazowa (najniższa 1,97). Ranking elektromobilni.pl (CCS 3,14 / CHAdeMO 3,01) jest pod tym względem nieaktualny. Ceny Elocity (lovev.pl: CCS2 3,11, CHAdeMO 2,99, AC 2,47 — kolumna „standardowa cena Powerdot (Elocity)”) pokrywają się ze standardową stawką Power Dot.
- **Power Dot — opłaty postojowe:** aktualnego cennika nie znaleziono. W EIPA tylko literały z 2022 r. i I 2024 r. („0.50 zł/min (naliczany po 60 / 75 / 180 min)” — 60 przy CCS, 75 przy CHAdeMO, 180 przy AC); wpisy od VIII 2024 mają pusty literal.
- **Power Dot — abonamenty:** wprowadzone 09.11.2026; „24% taniej” odnosi się do DC (2,39 vs 3,14). Nazw planów i minimalnego okresu źródła nie podają.
- **Orlen Charge:** promocja DC −20% ze strony cennika obowiązywała 17.04–25.05.2026; ostatnia promocja (aplikacja ORLEN Vitay: DC 2,19 / AC 1,59, postój 0,33 zł/min) trwała 30.10–16.11.2026. W dniu weryfikacji brak promocji. Opłata postojowa liczona „od rozpoczęcia ładowania”.
- **Elocity:** dokładnie +9% daje AC 2,46 zamiast obserwowanych 2,47; wszystkie pomiary (2,26→2,47; 2,85→3,11; 3,00→3,27; 2,74→2,99) pasują dla +9,07…9,16% → przyjęto +9,12%.
- **Electroverse:** strona subskrypcji potwierdza 9,99 zł, 28%, 2 miesiące gratis (stan XII 2026). evstar.pl: są stacje tańsze od typowych (DC od 2,74, AC od 1,82; z subskrypcją od 1,97 / 1,31).

**Nie zweryfikowano (do sprawdzenia przez właściciela w aplikacjach):** cena AC i CHAdeMO Power Dot bez umowy w aplikacji Power Dot; czy Power Dot pobiera dziś opłaty postojowe (stawka, próg, AC/DC); czy abonamenty Power Dot dają tę samą cenę na stacjach z obniżoną stawką; `pool_id` stacji z DC 3,00 w Electroverse; porównanie Electroverse/Elocity na 3–5 stacjach z `pool_id`.

## Decyzje właściciela (2026-12-06)

- Użytek głównie osobisty, mały ruch → kafelki OSM z atrybucją, strona z `noindex`, bez promocji. Decyzja o publicznym starcie później.
- Sieci MVP: **GreenWay, Power Dot, Orlen Charge**.
- Taryfy MVP: ad hoc (EIPA) dla trzech sieci, plany GreenWay, abonamenty Power Dot (9,99 / 24,99 zł), Orlen (ceny w aplikacji/stronie), **Electroverse** (bez i z subskrypcją Power Dot), **Elocity** na stacjach Power Dot.

## Power Dot — ceny różnią się per stacja i per złącze

- Cennik własny Power Dot (ranking elektromobilni.pl, IX 2026): CCS 3,14 zł/kWh, CHAdeMO 3,01 zł/kWh. **WP8: nieaktualne — od X 2026 standardowo DC 3,11.** https://elektromobilni.pl/ranking-cen-ladowania-w-polsce/
- Abonamenty własne Power Dot (XI 2026): 9,99 zł → AC 2,15 / DC 2,39; 24,99 zł → AC 1,99 / DC 2,19; pierwszy miesiąc gratis. https://superbiz.se.pl/firma/powerdot-tnie-ceny-ladowania-nowy-abonament-juz-w-polsce-aa-YW78-L2Yq-hCtQ.html
- EIPA: ceny Power Dot w dużej części z 2024 r., dwie ceny kWh bez opisu, ~490 punktów bez ceny — **nie nadają się jako podstawa** dla taryf Power Dot. Mediany z EIPA (finwire.pl): AC 1,91, DC 50–149 kW 2,71, ≥150 kW 3,08. https://finwire.pl/sieci-ladowania/power-dot

## Electroverse na Power Dot

- Oficjalnie: subskrypcja Power Dot w Electroverse 9,99 zł/mies., **−28% na wszystkie ładowania Power Dot w Polsce**. https://electroverse.com/community/electroverse-features/electroverse-subscriptions-what-are-they-and-how-to-sign-up
- Ceny Electroverse bez subskrypcji (typowe): DC CCS2 2,85, DC CHAdeMO 2,74, AC 2,26 zł/kWh. https://lovev.pl/octopus-electroverse-powerdot-ceny/
- Rabat liczony **od ceny konkretnej stacji w Electroverse**; typowo DC 2,05 / AC 1,63 po rabacie, na najtańszych stacjach DC 1,97 / AC 1,31; 2 miesiące gratis. https://evstar.pl/artykuly/powerdot-abonament-electroverse
- Obserwacje właściciela (2026-12-06): większość stacji AC 2,26 / DC 120 kW 2,85; znaleziona stacja z DC 3,00. Brak opłat postojowych w obserwacjach.

## Elocity na Power Dot

- Obserwacje właściciela (2026-12-06), te same stacje: Electroverse 2,26 / 2,85 → Elocity 2,47 / 3,11; Electroverse 2,26 / 3,00 → Elocity 2,47 / 3,27.
- **Hipoteza (do potwierdzenia na kolejnych stacjach):** cena Elocity ≈ cena Electroverse × 1,09 (2,26→2,46; 2,85→3,11; 3,00→3,27 — zgodne co do grosza po zaokrągleniu). Jeśli się potwierdzi, Elocity = `percent_of_tariff` +9% od `electroverse-payg`.

## Model w `tariffs.json` (propozycja dla WP8)

- `electroverse-payg` (`payg`): reguły sieć `powerdot`: AC `fixed_per_kwh` 2,26; DC CCS2 2,85; DC CHAdeMO 2,74; + reguły `match.pool_ids` dla stacji o innych cenach (np. DC 3,00 — `pool_id` do ustalenia).
- `electroverse-powerdot-sub` (`subscription`, 9,99 zł, `trial_months: 2`): reguła `"networks": ["powerdot"]`, `percent_of_tariff` `electroverse-payg` −28%.
- `elocity-payg`: `percent_of_tariff` `electroverse-payg` +9% (po potwierdzeniu hipotezy; inaczej `fixed_per_kwh` jak wyżej).
- `powerdot-sub-999`, `powerdot-sub-2499`: `fixed_per_kwh` AC/DC.
- `adhoc_override` dla Power Dot: CCS 3,14, CHAdeMO 3,01 (AC do ustalenia), bo EIPA jest nieaktualne.

## GreenWay — sprzeczne źródła (rozstrzygnięte w WP8 — patrz wyżej)

- Cennik PDF od 01.05.2026 (wg recenzji): plany 0 / 29,99 / 79,99 zł. https://greenwaynetwork.com/wp-content/uploads/2026/04/GWPL_pricelist_PL_01_05_2026.pdf
- Ranking elektromobilni.pl (IX 2026): STANDARD 0 zł (AC 1,89 / DC 2,99), PLUS 4,99 zł (AC 1,75 / DC 2,40), MAX 39,99 zł (AC 1,60 / DC 2,10). Możliwe, że to ceny promocyjne lub nowszy cennik — **sprawdzić aktualny PDF na stronie GreenWay**.

## Orlen Charge

- AC 1,95 / DC 2,69 zł/kWh niezależnie od mocy (od 1.04.2026). https://elektromobilni.pl/orlen-charge-wprowadza-jednolity-cennik-ladowania-kierowcy-elektrykow-zaoszczedza-nawet-50-groszy-na-kilowatogodzinie/
- Postojowe 0,40 zł/min po 60 min DC / 720 min AC; promocja DC −20% w aplikacji (wg recenzji, https://orlencharge.pl/en/pricing/). **WP8: postojowe potwierdzone; promocja −20% obowiązywała 17.04–25.05.2026, nieaktualna.**

## Źródła użyte w WP8

- GreenWay: https://greenwaynetwork.com/wp-content/uploads/2026/04/GWPL_pricelist_PL_01_05_2026.pdf (cennik od 01.05.2026); https://elektromobilni.pl/?p=137966 (promocja 15 lat, 20.11.2026); https://elektromobilni.pl/greenway-mocno-obniza-ceny-abonamentow-latem-nawet-o-polowe-taniej/ (promocja wakacyjna, 30.06.2026).
- Power Dot: https://www.gramwzielone.pl/?p=20382108 (21.10.2026), https://elektromobilni.pl/ceny-ladowania-samochodow-elektrycznych-przeglad/ (19.10.2026), https://fleet.com.pl/wiadomosci/branza-flotowa/elektromobilnosc/abonament-powerdot-juz-w-polsce-stawki-nizsze-nawet-o-31-proc (10.11.2026), https://pl.investing.com/news/stock-market-news/powerdot-wprowadzil-w-polsce-dwa-abonamenty-na-ladowanie-pojazdow-elektrycznych-1643267 (ISBnews, 09.11.2026), https://finwire.pl/sieci-ladowania/power-dot (mediany EIPA, 06.12.2026).
- Orlen Charge: https://orlencharge.pl/en/pricing/, https://orlencharge.pl/en/news/orlen-introduces-a-new-pricing-model-for-charging-electric-vehicles-in-the-orlen-charge-network (01.04.2026), https://elektromobilni.pl/orlen-charge-obniza-ceny-ladowania-ev/ (promocja 30.10–16.11.2026).
- Electroverse / Elocity: https://electroverse.com/community/electroverse-features/electroverse-subscriptions-what-are-they-and-how-to-sign-up, https://lovev.pl/octopus-electroverse-powerdot-ceny/ (17.09.2026), https://evstar.pl/artykuly/powerdot-abonament-electroverse (07.07.2026).

## Źródła do monitorowania (półautomatycznie)

- elektromobilni.pl — comiesięczny „Ranking cen ładowania” (ceny operatorów i abonamentów).
- finwire.pl — mediany cen z EIPA per sieć (codziennie), historia zmian.
- Strony/artykuły o Electroverse (evstar.pl, lovev.pl) i strona subskrypcji Electroverse.
- Cenniki PDF operatorów (GreenWay), strona cennika Orlen Charge.
