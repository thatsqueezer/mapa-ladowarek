# Celowo zepsute przykłady (WP1)

Każdy plik to lista przypadków. Przypadek bierze poprawną bazę, psuje ją operacjami `ops` i sprawdza, że walidator odrzuca wynik z czytelnym komunikatem zawierającym wszystkie teksty z `expect`.

- `target`: `networks` | `interpretation` | `tariffs` — baza: dane osadzone w `fixtures/pricing-cases.json` (`shared`, zamrożona kopia przykładów); `stations` | `dynamic` | `quality` — baza: `fixtures/site-data/<plik>.json`.
- `layer`: `rules` — `importer/validate.py` (biblioteka standardowa, działa zawsze); `schema` — JSON Schema (`jsonschema`, test pomijany lokalnie, gdy pakietu brak).
- `ops`: `set` / `append` (wartość z `value` albo skopiowana z `value_from`) i `remove`. Ścieżka `path` to lista kluczy; element `{"id": "…"}` wybiera z listy obiekt o tym `id`.
- `operators` (opcjonalnie): lista operatorów EIPA do sprawdzenia konfliktów wzorców nazw.
