"""Generator of a large synthetic EIPA dataset for performance tests (WP1).

Usage (from the repository root):

    python3 fixtures/eipa/perf/generate.py                      # ~6 100 pools / ~15 300 points
    python3 fixtures/eipa/perf/generate.py --pools 500 --out /tmp/eipa-perf

Writes the six EIPA files (dictionary, operator, pool, station, point,
dynamic .json) in the format of fixtures/eipa/real-sample to --out
(default: fixtures/eipa/perf/out/, ignored by git — never commit the output).

Proportions follow docs/eipa-snapshot/report.json (2026-12-06): 513
operators, 6 089 pools, 7 487 stations (E 7 414, G 61, H 12), 15 267 points,
~10% points without a price, ~12% with two prices, Tesla-like and hourly
price histories (up to 7 657 entries per point; dynamic.json ≈ 9 MB).
Deterministic for a given --seed. Standard library only.
"""

import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REAL_DICTIONARY = os.path.join(HERE, "..", "real-sample", "dictionary.json")
GENERATED = "2026-12-06T10:40:07+01:00"
GENERATED_STATIC = "2026-12-06T10:35:06+01:00"

# (operator id, name, share of pools, price style) — the biggest real operators first.
BIG_OPERATORS = [
    (1834, "GreenWay Polska Sp. z o.o.", 0.11, "greenway"),
    (62, "Lidl sp. z o.o. sp. k.", 0.10, "simple"),
    (233, "Power Dot Poland Sp. z o.o.", 0.09, "powerdot"),
    (41, "Energa Obrót S. A.", 0.06, "kwh_min"),
    (27, "Elocity Sp. z o.o.", 0.045, "simple"),
    (63, "Kaufland Polska Markety Sp. z o.o. Sp. j.", 0.033, "simple"),
    (44, "ORLEN S.A.", 0.028, "kwh_min"),
    (1850, "GreenWay Polska Sp. z o.o.", 0.045, "greenway"),
    (96, "NOXO ENERGY Sp. z o.o.", 0.037, "simple"),
    (11, "TAURON NOWE TECHNOLOGIE S.A.", 0.03, "simple"),
    (527, "Tesla Poland sp. z o.o.", 0.004, "tesla"),
    (408, "Qwello Polska Spółka z Ograniczoną Odpowiedzialnością", 0.01, "qwello"),
    (4, "EV PLUS Spółka z ograniczoną odpowiedzialnością", 0.02, "daynight"),
    (237, "EKOEN Sp. z o.o.", 0.004, "ekoen"),
]
N_OPERATORS = 513
CITIES = [("Warszawa", "mazowieckie", 52.23, 21.01), ("Kraków", "małopolskie", 50.06, 19.94),
          ("Wrocław", "dolnośląskie", 51.11, 17.04), ("Poznań", "wielkopolskie", 52.41, 16.93),
          ("Gdańsk", "pomorskie", 54.35, 18.65), ("Łódź", "łódzkie", 51.76, 19.46),
          ("Katowice", "śląskie", 50.26, 19.02), ("Lublin", "lubelskie", 51.25, 22.57),
          ("Białystok", "podlaskie", 53.13, 23.16), ("Szczecin", "zachodniopomorskie", 53.43, 14.55),
          ("Rzeszów", "podkarpackie", 50.04, 22.00), ("Olsztyn", "warmińsko-mazurskie", 53.78, 20.49),
          ("Opole", "opolskie", 50.67, 17.93), ("Kielce", "świętokrzyskie", 50.87, 20.63),
          ("Bydgoszcz", "kujawsko-pomorskie", 53.12, 18.01), ("Zielona Góra", "lubuskie", 51.94, 15.51)]
FULL_WEEK = [{"weekday": d, "from_time": "00:00", "to_time": "23:59"} for d in range(1, 8)]


def money(value):
    return f"{value:.2f}"


def build(n_pools, seed):
    rnd = random.Random(seed)
    operators = []
    for op_id, name, _, _ in BIG_OPERATORS:
        operators.append({"id": op_id, "name": name, "code": f"PL-{op_id:03d}"[:6], "phone": "+48000000000",
                          "type": 1, "country": "pl"})
    next_id = 2000
    while len(operators) < N_OPERATORS:
        operators.append({"id": next_id, "name": f"Operator Wydajnościowy {next_id} Sp. z o.o.", "code": f"PL-P{next_id % 1000:03d}",
                          "phone": "+48000000000", "email": "test@example.invalid", "type": rnd.choice([1, 3]), "country": "pl"})
        next_id += 1
    weights = [share for _, _, share, _ in BIG_OPERATORS]
    rest = (1 - sum(weights)) / (N_OPERATORS - len(BIG_OPERATORS))
    weights += [rest] * (N_OPERATORS - len(BIG_OPERATORS))
    styles = {op_id: style for op_id, _, _, style in BIG_OPERATORS}

    pools, stations, points, dynamic = [], [], [], []
    station_id, point_id = 100000, 300000
    hourly_left = 3
    for index in range(n_pools):
        pool_id = 10000 + index
        op = rnd.choices(operators, weights)[0]
        city, province, lat, lon = rnd.choice(CITIES)
        lat += rnd.uniform(-0.6, 0.6)
        lon += rnd.uniform(-0.8, 0.8)
        kind = "G" if index % 100 == 7 else ("H" if index % 500 == 11 else "E")
        pools.append({"operator_id": op["id"], "charging": kind == "E", "refilling": kind == "G", "h2refilling": kind == "H",
                      "features": ["energy"] if kind == "E" else (["gas", "cng"] if kind == "G" else ["hydrogen"]),
                      "legalized": True, "filling": kind == "G", "code": f"{op['code']}-P{pool_id:08d}", "id": pool_id,
                      "name": f"Lokalizacja wydajnościowa {pool_id}", "latitude": round(lat, 6), "longitude": round(lon, 6),
                      "street": "ul. Testowa", "house_number": str(1 + index % 200), "postal_code": "00-001", "city": city,
                      "operating_hours": FULL_WEEK if rnd.random() < 0.9 else [], "closing_hours": [], "images": [],
                      "ts": "2024-05-10T12:00:00+02:00"})
        n_stations = 1 if rnd.random() < 0.85 else rnd.randint(2, 3)
        for _ in range(n_stations):
            station_id += 1
            stations.append({"authentication_methods": [32], "pool_id": pool_id, "payment_methods": [2],
                             "longitude": round(lon, 6), "latitude": round(lat, 6), "suspended": False, "id": station_id,
                             "type": kind, "images": [], "ts": "2025-05-07T02:00:00+02:00",
                             "location": {"province": province, "district": city, "community": city, "city": city}})
            n_points = rnd.choices([1, 2, 3], [0.2, 0.55, 0.25])[0]
            for _ in range(n_points):
                point_id += 1
                code = f"{op['code']}-E{point_id:08d}"
                if kind != "E":
                    unit = "m3" if kind == "G" else "kg"
                    points.append({"gas_connector_interfaces": [1] if kind == "G" else [], "hydrogen_refill_solutions": [2] if kind == "H" else [],
                                   "fuel_types": [], "station_id": station_id, "max_output_unit": "Nm3/h" if kind == "G" else "kg/h",
                                   "code": code, "id": point_id, "charging_solutions": [], "max_output": 600,
                                   "ts": "2019-01-11T13:17:09+01:00", "connectors": []})
                    dynamic.append({"point_id": point_id, "max_output_unit": "Nm3/h" if kind == "G" else "kg/h", "code": code,
                                    "prices": [{"literal": "01-11-2026", "price": "9.30", "unit": unit, "ts": "2026-11-02T10:08:23+01:00"}]})
                    continue
                dc = rnd.random() < 0.45
                both = rnd.random() < 0.25
                connectors, solutions = [], []
                if dc:
                    power = rnd.choice([50, 60, 100, 120, 150, 180, 300, 400])
                    connectors.append({"interfaces": [rnd.choice([29, 29, 29, 11])], "power": power, "cable_attached": True, "ts": "2025-06-02T10:00:00+02:00"})
                    solutions.append({"mode": 7, "power": power})
                if not dc or both:
                    power = rnd.choice([11, 22, 22, 43])
                    connectors.append({"interfaces": [rnd.choice([10, 17])], "power": power, "cable_attached": rnd.random() < 0.3, "ts": "2025-06-02T10:00:00+02:00"})
                    solutions.append({"mode": 6, "power": power})
                points.append({"gas_connector_interfaces": [], "hydrogen_refill_solutions": [], "fuel_types": [], "station_id": station_id,
                               "code": code, "id": point_id, "charging_solutions": solutions, "ts": "2025-06-02T10:00:00+02:00",
                               "connectors": connectors})
                style = styles.get(op["id"], "simple")
                if style == "simple" and hourly_left and rnd.random() < 0.01:
                    style, hourly_left = "hourly", hourly_left - 1
                rec = {"point_id": point_id, "code": code}
                if rnd.random() < 0.988:
                    rec["status"] = {"availability": rnd.choice([0, 1, 1]), "status": rnd.choice([0, 1, 1]), "ts": "2026-12-06T09:30:00+01:00"}
                rec["prices"] = [] if rnd.random() < 0.10 else prices_for(style, rnd, dc)
                dynamic.append(rec)
    with open(REAL_DICTIONARY, encoding="utf-8") as handle:
        dictionary = json.load(handle)
    return {
        "dictionary": dictionary,
        "operator": {"data": operators, "generated": GENERATED},
        "pool": {"data": pools, "generated": GENERATED_STATIC},
        "station": {"data": stations, "generated": GENERATED},
        "point": {"data": points, "generated": GENERATED_STATIC},
        "dynamic": {"data": dynamic, "generated": GENERATED},
    }


def entry(price, unit="kWh", literal="", ts="2026-11-20T11:00:00+01:00"):
    return {"literal": literal, "price": price, "unit": unit, "ts": ts}


def prices_for(style, rnd, dc):
    base = rnd.uniform(2.3, 3.3) if dc else rnd.uniform(1.6, 2.4)
    if style == "greenway":
        return [entry(money(3.25 if dc else 1.90), literal="See operator's website for more information")]
    if style == "kwh_min":
        return [entry(money(2.69 if dc else 1.95), ts="2026-12-04T23:29:54+01:00"), entry("0.40", "min", ts="2026-12-04T23:29:54+01:00")]
    if style == "powerdot":
        roll = rnd.random()
        if roll < 0.4:
            return [entry("2.15", ts="2024-10-30T15:44:37+01:00"), entry("2.72", ts="2024-10-30T15:44:37+01:00")]
        if roll < 0.7:
            return [entry("1.91", literal="0.50 zł/min (naliczany po 180 min)", ts="2024-01-24T09:28:14+01:00"),
                    entry("2.52", literal="0.50 zł/min (naliczany po 75 min)", ts="2024-01-24T09:28:14+01:00")]
        return [entry("163.00" if roll > 0.995 else money(base), ts="2026-10-01T12:00:00+02:00")]
    if style == "tesla":
        out = []
        for ts, value in [("2025-01-10T00:00:00+01:00", "2.20"), ("2025-09-06T00:00:00+02:00", "2.41"),
                          ("2026-09-24T00:00:00+02:00", "2.30"), ("2026-11-06T00:00:00+01:00", "2.40")]:
            out += [entry(value, ts=ts)] * rnd.randint(40, 90)
        return out
    if style == "hourly":
        out = [entry("2.50", literal="02.02.2024", ts="2024-02-02T16:02:09+01:00")]
        for h in range(7656):
            day, hour = divmod(h, 24)
            month, mday = divmod(day, 28)
            out.append(entry("2.50", ts=f"2026-{1 + month % 12:02d}-{1 + mday:02d}T{hour:02d}:52:43+01:00"))
        return out
    if style == "qwello":
        return [entry("1.75", ts="2026-01-16T09:46:24+01:00"), entry("0.09", "min", "8:00-20:00", "2024-07-04T10:38:07+02:00"),
                entry("0.09", "min", "20:00-8:00 max. 16.20 zł", "2024-07-04T10:38:07+02:00")]
    if style == "daynight":
        return [entry("3.00", literal="opłata za kWh DZIEŃ", ts="2023-11-13T16:04:30+01:00"),
                entry("3.50", literal="opłata za kWh NOC", ts="2023-11-13T16:04:30+01:00")]
    if style == "ekoen":
        return [entry("1.99", literal="60.00 zł/h parkowania (naliczane od 15 min po zakończenia sesji) | Szczegółowe ceny dla stacji dostępne na https://ekoen.pl/ceny/",
                      ts="2026-10-02T12:00:12+02:00")]
    roll = rnd.random()
    if roll < 0.02:
        return [entry("0.00")]
    if roll < 0.10:
        return [entry(money(base)), entry(money(base + 0.5))]
    return [entry(money(base), literal=rnd.choice(["", "", "", "See operator's website for more information", "01-10-2026"]))]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Duży syntetyczny zbiór EIPA do testów wydajności.")
    parser.add_argument("--pools", type=int, default=6100, help="liczba baz (domyślnie 6100)")
    parser.add_argument("--seed", type=int, default=20261206)
    parser.add_argument("--out", default=os.path.join(HERE, "out"), help="katalog wyjściowy (domyślnie fixtures/eipa/perf/out)")
    args = parser.parse_args(argv)
    files = build(args.pools, args.seed)
    os.makedirs(args.out, exist_ok=True)
    for name, data in files.items():
        path = os.path.join(args.out, f"{name}.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        size = os.path.getsize(path)
        count = len(data["data"]) if "data" in data else len(data)
        print(f"{path}: {count} rekordów, {size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
