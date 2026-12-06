# Taryfy MVP — ustalenia i źródła (stan 2026-12-06)

Materiał wejściowy dla WP8. Wartości do weryfikacji przy wpisywaniu do `data/tariffs.json`; każda taryfa dostaje `source_url` i `verified_at`.

## Decyzje właściciela (2026-12-06)

- Użytek głównie osobisty, mały ruch → kafelki OSM z atrybucją, strona z `noindex`, bez promocji. Decyzja o publicznym starcie później.
- Sieci MVP: **GreenWay, Power Dot, Orlen Charge**.
- Taryfy MVP: ad hoc (EIPA) dla trzech sieci, plany GreenWay, abonamenty Power Dot (9,99 / 24,99 zł), Orlen (ceny w aplikacji/stronie), **Electroverse** (bez i z subskrypcją Power Dot), **Elocity** na stacjach Power Dot.

## Power Dot — ceny różnią się per stacja i per złącze

- Cennik własny Power Dot (ranking elektromobilni.pl, IX 2026): CCS 3,14 zł/kWh, CHAdeMO 3,01 zł/kWh. https://elektromobilni.pl/ranking-cen-ladowania-w-polsce/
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

## GreenWay — sprzeczne źródła, do weryfikacji w WP8

- Cennik PDF od 01.05.2026 (wg recenzji): plany 0 / 29,99 / 79,99 zł. https://greenwaynetwork.com/wp-content/uploads/2026/04/GWPL_pricelist_PL_01_05_2026.pdf
- Ranking elektromobilni.pl (IX 2026): STANDARD 0 zł (AC 1,89 / DC 2,99), PLUS 4,99 zł (AC 1,75 / DC 2,40), MAX 39,99 zł (AC 1,60 / DC 2,10). Możliwe, że to ceny promocyjne lub nowszy cennik — **sprawdzić aktualny PDF na stronie GreenWay**.

## Orlen Charge

- AC 1,95 / DC 2,69 zł/kWh niezależnie od mocy (od 1.04.2026). https://elektromobilni.pl/orlen-charge-wprowadza-jednolity-cennik-ladowania-kierowcy-elektrykow-zaoszczedza-nawet-50-groszy-na-kilowatogodzinie/
- Postojowe 0,40 zł/min po 60 min DC / 720 min AC; promocja DC −20% w aplikacji (wg recenzji, https://orlencharge.pl/en/pricing/).

## Źródła do monitorowania (półautomatycznie)

- elektromobilni.pl — comiesięczny „Ranking cen ładowania” (ceny operatorów i abonamentów).
- finwire.pl — mediany cen z EIPA per sieć (codziennie), historia zmian.
- Strony/artykuły o Electroverse (evstar.pl, lovev.pl) i strona subskrypcji Electroverse.
- Cenniki PDF operatorów (GreenWay), strona cennika Orlen Charge.
