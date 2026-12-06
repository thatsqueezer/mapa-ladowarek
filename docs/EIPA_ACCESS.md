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

## Z pierwszego pobrania — DO UZUPEŁNIENIA

- [ ] Kod HTTP i nagłówki odpowiedzi (`Content-Type`, `Content-Encoding`, `Content-Length`)
- [ ] Rozmiar każdego pliku (MB)
- [ ] Struktura najwyższego poziomu (`data`, `generated`) — zgodna z dokumentacją?
- [ ] Przykładowy rekord każdego pliku (z prawdziwymi wartościami, bez klucza)
- [ ] Czy ceny w `dynamic` są brutto (porównać z cennikiem operatora na 2–3 punktach)
- [ ] Odpowiedź przy przekroczeniu limitu (jeśli wystąpi)
- [ ] Wycinek 30–50 lokalizacji (GreenWay, Powerdot, Orlen Charge + kilka innych) w `fixtures/eipa/real-sample/`
- [ ] Pliki DATEX II (`eipa.udt.gov.pl/static/datex/*.xml`) — czy dostępne publicznie?
- [ ] Warunki ponownego wykorzystania danych (regulamin konta EIPA)
