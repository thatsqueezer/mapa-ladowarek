"""Generator of the synthetic EIPA fixture and the matching site-data example.

Usage (from the repository root):

    python3 fixtures/eipa/synthetic/generate.py            # rewrite the files
    python3 fixtures/eipa/synthetic/generate.py --check    # compare only (exit 1 on difference)

Writes:
* fixtures/eipa/synthetic/{dictionary,operator,pool,station,point,dynamic}.json —
  EXACTLY the format of fixtures/eipa/real-sample (same keys and types: prices
  as strings, `dictionary` without the `data` wrapper, timestamps with offsets);
* fixtures/site-data/{stations,dynamic,meta,network_stats,quality}.json —
  the output of the importer (importer.main.run_full, WP2) for these inputs,
  using data/networks.json and data/adhoc_interpretation.json, with the
  import time fixed to IMPORT_AT. This is the contract example for the
  frontend (WP5); the importer is the single source of truth for it.

Standard library only; deterministic (no clock, no randomness).
"""

import argparse
import json
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, REPO)

from importer import main as importer_main  # noqa: E402

EIPA_DIR = os.path.join(REPO, "fixtures", "eipa", "synthetic")
SITE_DIR = os.path.join(REPO, "fixtures", "site-data")
REAL_DICTIONARY = os.path.join(REPO, "fixtures", "eipa", "real-sample", "dictionary.json")

GEN_STATIC = "2026-12-06T10:35:06+01:00"
GEN_OTHER = "2026-12-06T10:40:07+01:00"
IMPORT_AT = "2026-12-06T09:50:00Z"

# Interfaces for which the synthetic `charging_solutions` get a DC mode.
DC_INTERFACES = {29, 30, 11, 35, 36}

FULL_WEEK = [{"weekday": d, "from_time": "00:00", "to_time": "23:59"} for d in range(1, 8)]
SHOP_HOURS = [{"weekday": d, "from_time": "07:00", "to_time": "22:00"} for d in range(1, 7)]

# --------------------------------------------------------------------------
# model
# --------------------------------------------------------------------------

OPERATORS = [
    {"id": 4, "name": "EV PLUS Spółka z ograniczoną odpowiedzialnością", "code": "PL-GJC", "phone": "+48533708555", "email": "biuro@evplus.com.pl", "website": "http://evplus.com.pl", "short_name": "EV PLUS Sp. z o.o.", "type": 1, "country": "pl"},
    {"id": 5, "name": "GreenWay Polska Sp. z o.o.", "code": "PL-7R5", "phone": "+48583251017", "email": "bok@greenwaypolska.pl", "website": "http://greenwaypolska.pl/", "short_name": "GWPL", "type": 1, "country": "pl"},
    {"id": 12, "name": "myORLEN sp. z o.o.", "code": "PL-79P", "phone": "+48225151515", "email": "cng@myorlen.pl", "website": "http://www.myorlen.pl", "short_name": "myORLEN sp. z o.o.", "type": 1, "country": "pl"},
    {"id": 27, "name": "Elocity Sp. z o.o.", "code": "PL-JMG", "phone": "+48222907992", "email": "kontakt@elo.city", "website": "http://elo.city", "short_name": "Elocity", "type": 1, "country": "pl"},
    {"id": 41, "name": "Energa Obrót S. A.", "code": "PL-KM8", "phone": "+48555555537", "email": "emobility@energa.pl", "website": "https://emobility.pl/", "type": 1, "country": "pl"},
    {"id": 44, "name": "ORLEN S.A.", "code": "PL-PKN", "phone": "+48502167536", "website": "https://opinie.orlen.pl/", "short_name": "ORLEN", "type": 3, "country": "pl"},
    {"id": 62, "name": "Lidl sp. z o.o. sp. k.", "code": "PL-Q55", "phone": "+48800012071", "website": "http://www.lidl.pl", "type": 1, "country": "pl"},
    {"id": 96, "name": "NOXO ENERGY Sp. z o.o.", "code": "PL-NOX", "phone": "224794040", "email": "zamow@noxo.energy", "website": "http://www.noxo.energy", "short_name": "NOXO.", "type": 1, "country": "pl"},
    {"id": 233, "name": "Power Dot Poland Sp. z o.o.", "code": "PL-WUA", "phone": "+48221042777", "email": "support@powerdot.pl", "short_name": "Power Dot Poland", "type": 1, "country": "pl"},
    {"id": 237, "name": "EKOEN Sp. z o.o.", "code": "PL-P2W", "phone": "+48699585858", "email": "kontakt@ekoen.pl", "website": "https://ekoen.pl/", "short_name": "EKOEN", "type": 3, "country": "pl"},
    {"id": 408, "name": "Qwello Polska Spółka z Ograniczoną Odpowiedzialnością", "code": "PL-QWC", "phone": "+48607309874", "email": "lce@qwello.eu", "website": "http://qwello.eu", "short_name": "Qwello Polska Sp. z o.o.", "type": 1, "country": "pl"},
    {"id": 420, "name": "IONITY GmbH Sp. z o.o.", "code": "PL-IOY", "phone": "+4989414178585", "email": "info@ionity.eu", "website": "http://www.ionity.eu", "type": 1, "country": "pl"},
    {"id": 527, "name": "Tesla Poland sp. z o.o.", "code": "PL-TSL", "phone": "+48223072645", "website": "http://www.tesla.com", "short_name": "Tesla", "type": 3, "country": "pl"},
    {"id": 1834, "name": "GreenWay Polska Sp. z o.o.", "code": "PL-GWN", "phone": "+48583251077", "email": "bok@greenwaypolska.pl", "website": "https://greenwaypolska.pl", "type": 3, "country": "pl"},
    {"id": 1850, "name": "GreenWay Polska Sp. z o.o.", "code": "PL-GWP", "phone": "+48583251017", "email": "bok@greenwaypolska.pl", "website": "https://greenwaypolska.pl/", "short_name": "GreenWay", "type": 3, "country": "pl"},
    {"id": 1984, "name": "Comarch Sp. z o.o.", "code": "PL-U8S", "phone": "+48126461000", "email": "info@comarch.pl", "website": "http://www.comarch.pl", "short_name": "Comarch", "type": 1, "country": "pl"},
    {"id": 9101, "name": "Syntetyczny Operator Historia Sp. z o.o.", "code": "PL-SY1", "phone": "+48000000001", "email": "test@example.invalid", "type": 1, "country": "pl"},
    {"id": 9201, "name": "Syntetyczny Operator Opłaty Sp. z o.o.", "code": "PL-SY2", "phone": "+48000000002", "short_name": "SynOpłaty", "type": 1, "country": "pl"},
    {"id": 9301, "name": "Syntetyczny Operator AC DC Sp. z o.o.", "code": "PL-SY3", "phone": "+48000000003", "type": 3, "country": "pl"},
    {"id": 9401, "name": "Syntetyczny Wodór Sp. z o.o.", "code": "PL-SY4", "phone": "+48000000004", "type": 1, "country": "pl"},
]


def price(value, unit="kWh", ts="2026-11-20T11:00:00+01:00", literal=""):
    return {"literal": literal, "price": value, "unit": unit, "ts": ts}


def conn(interface, power, cable=True, ts="2025-06-02T10:00:00+02:00"):
    return {"interfaces": [interface], "power": power, "cable_attached": cable, "ts": ts}


def pt(pid, connectors, prices=None, status=(1, 1, "2026-12-06T09:30:00+01:00"), solutions="auto", ts="2025-06-02T10:00:00+02:00"):
    return {"id": pid, "connectors": connectors, "prices": prices or [], "status": status, "solutions": solutions, "ts": ts}


def st(sid, points, type="E", coords=None, suspended=False, auth=(32,), pay=(2,), province=None, location=None):
    return {"id": sid, "points": points, "type": type, "coords": coords, "suspended": suspended,
            "auth": list(auth), "pay": list(pay), "location": location}


def pl(pid, op, name, lat, lon, city, province, street, house, postal, stations, hours=FULL_WEEK,
       accessibility=None, operator_name=None, elevation=None, features=("energy",), ts="2024-05-10T12:00:00+02:00"):
    return {"id": pid, "op": op, "name": name, "lat": lat, "lon": lon, "city": city, "province": province,
            "street": street, "house": house, "postal": postal, "stations": stations, "hours": hours,
            "accessibility": accessibility, "operator_name": operator_name, "elevation": elevation,
            "features": list(features), "ts": ts}


SEE = "See operator's website for more information"
OLD_PD = "2024-10-30T15:44:37+01:00"


def hourly_history(start_day, hours, value, last_value):
    """Hourly price history like 'Auto Tim' in EIPA (one entry per hour)."""
    out = [price("2.50", literal="02.02.2024", ts="2024-02-02T16:02:09+01:00")]
    for h in range(hours):
        day, hour = divmod(h, 24)
        stamp = f"2026-12-{start_day + day:02d}T{hour:02d}:52:{43 + h % 10:02d}+01:00"
        out.append(price(last_value if h == hours - 1 else value, ts=stamp))
    return out


def tesla_history():
    """Tesla-like: many identical entries per ts, several price changes."""
    groups = [("2025-01-10T00:00:00+01:00", "2.20", 6), ("2025-09-06T00:00:00+02:00", "2.41", 7),
              ("2026-04-29T00:00:00+02:00", "2.50", 8), ("2026-09-24T00:00:00+02:00", "2.30", 8),
              ("2026-11-06T00:00:00+01:00", "2.40", 9)]
    return [price(value, ts=ts) for ts, value, n in groups for _ in range(n)]


POOLS = [
    # --- GreenWay (network greenway) -------------------------------------
    pl(1001, 1834, "Galeria Syntetyczna Warszawa", 52.2297, 21.0122, "Warszawa", "mazowieckie", "ul. Przykładowa", "1", "00-001",
       [st(2001, [pt(3001, [conn(29, 150), conn(17, 43)], [price("3.25", literal=SEE), price("2.15", literal=SEE, ts="2025-01-10T10:00:00+01:00")]),
                  pt(3002, [conn(29, 150), conn(11, 50)], [price("3.25", literal=SEE)])]),
        st(2002, [pt(3003, [conn(10, 22, False)], [price("1.90", literal=SEE), price("0.40", "min")])])],
       accessibility="Parking podziemny, poziom -1, miejsca przy windach.", elevation=110),
    pl(1002, 1834, "Stacja Paliw Testowa Chinów", 51.40487, 19.66026, "Piotrków Trybunalski", "łódzkie", "Aleja Sikorskiego", "13/17", "97-300",
       [st(2003, [pt(3004, [conn(29, 100), conn(11, 50)], [price("3.25", literal=SEE)]),
                  pt(3005, [conn(29, 100)], [price("3.25", literal=SEE)], status=None)])]),
    pl(1003, 1850, "Salon Syntetyczny Poznań (P)", 52.4064, 16.9252, "Poznań", "wielkopolskie", "ul. Sanocka", "8", "60-101",
       [st(2004, [pt(3006, [conn(17, 22)], [price("1.90", literal=SEE)]), pt(3007, [conn(17, 22)], [price("1.90", literal=SEE)])])],
       operator_name="GreenWay Polska Sp. z o.o. (Salon Syntetyczny)", accessibility="Parking przy salonie, wjazd od ul. Sanockiej."),
    pl(1004, 5, "CH Syntetyczne Lublin", 51.2465, 22.5684, "Lublin", "lubelskie", "ul. Lipowa", "13", "20-020",
       [st(2005, [pt(3008, [conn(10, 22, False)], [price("1.90", literal=SEE)])])], operator_name="GreenWay Polska Sp. z o.o. (GreenWay PL)"),
    pl(1005, 1834, "Hub Autostradowy Syntetyczny A2", 52.2205, 17.0750, "Kórnik", "wielkopolskie", "MOP Testowy", "1", "62-035",
       [st(2006, [pt(3009, [conn(29, 300), conn(29, 300)], [price("3.25", literal=SEE)])]),
        st(2007, [pt(3010, [conn(17, 22)], [price("1.90", literal=SEE)])], coords=(52.2230, 17.0800))],
       accessibility="Stacja AC po drugiej stronie MOP-u (ok. 450 m)."),
    pl(1006, 1834, "Hotel Syntetyczny Gdańsk", 54.3520, 18.6466, "Gdańsk", "pomorskie", "ul. Długa", "4A", "80-827",
       [st(2008, [pt(3011, [conn(17, 11)], [price("1.90", literal=SEE)])], suspended=True)], hours=SHOP_HOURS),
    # --- Power Dot (network powerdot) ------------------------------------
    pl(1011, 233, "Biedronka Syntetyczna Żagań", 51.6176, 15.3150, "Żagań", "lubuskie", "ul. Emilii Plater", "10", "68-100",
       [st(2011, [pt(3021, [conn(10, 22, False), conn(11, 50)],
                     [price("1.91", ts="2024-01-24T09:28:14+01:00", literal="0.50 zł/min (naliczany po 180 min)"),
                      price("2.52", ts="2024-01-24T09:28:14+01:00", literal="0.50 zł/min (naliczany po 75 min)")],
                     status=(0, 0, "2024-01-24T09:26:52+01:00"))])]),
    pl(1012, 233, "Lidl Syntetyczny Kraków", 50.0647, 19.9450, "Kraków", "małopolskie", "ul. Pawia", "5", "31-154",
       [st(2012, [pt(3022, [conn(10, 11, False), conn(29, 120)], [price("2.15", ts=OLD_PD), price("2.72", ts=OLD_PD)])])]),
    pl(1013, 233, "E.Leclerc Syntetyczny Lublin", 51.2511, 22.6000, "Lublin", "lubelskie", "Turystyczna", "1", "20-207",
       [st(2013, [pt(3023, [conn(10, 11, False), conn(11, 50)], []), pt(3024, [conn(10, 11, False), conn(29, 50)], [])])],
       accessibility="Parking przed sklepem"),
    pl(1014, 233, "Dino Syntetyczne Września", 52.3251, 17.5650, "Września", "wielkopolskie", "ul. Kościuszki", "2", "62-300",
       [st(2014, [pt(3025, [conn(10, 22, False)], [price("163.00", ts="2026-10-01T12:00:00+02:00")])])]),
    pl(1015, 233, "Stokrotka Syntetyczna Opole", 50.6751, 17.9213, "Opole", "opolskie", "ul. Ozimska", "48", "45-368",
       [st(2015, [pt(3026, [conn(10, 22, False), conn(29, 60), conn(11, 50)],
                     [price("2.15", ts="2026-11-02T10:00:00+01:00"), price("2.72", ts="2026-11-02T10:00:00+01:00"),
                      price("2.15", ts="2024-10-30T15:44:37+01:00"), price("2.61", ts="2024-10-30T15:44:37+01:00")])])]),
    # --- Orlen (network orlen) -------------------------------------------
    pl(1021, 44, "ORLEN Stacja nr 9001 Syntetyczna", 52.2600, 20.9800, "Warszawa", "mazowieckie", "ul. Górczewska", "200", "01-460",
       [st(2021, [pt(3031, [conn(29, 150), conn(11, 50)], [price("2.69", ts="2026-12-04T23:29:54+01:00"), price("0.40", "min", ts="2026-12-04T23:29:55+01:00")]),
                  pt(3032, [conn(17, 22)], [price("1.95", ts="2026-12-04T23:29:55+01:00"), price("0.40", "min", ts="2026-12-04T23:29:56+01:00")])])]),
    pl(1022, 44, "ORLEN Stacja nr 9002 Syntetyczna", 50.2649, 19.0238, "Katowice", "śląskie", "ul. Chorzowska", "100", "40-101",
       [st(2022, [pt(3033, [conn(29, 150)], [price("2.69", ts="2026-12-04T23:33:13+01:00"), price("0.40", "min", ts="2026-12-04T23:33:13+01:00")], status=None)])]),
    pl(1023, 44, "ORLEN Stacja nr 9003 Syntetyczna", 53.1235, 18.0084, "Bydgoszcz", "kujawsko-pomorskie", "ul. Fordońska", "50", "85-719",
       [st(2023, [pt(3034, [conn(29, 400), conn(29, 400)], [price("2.69", ts="2026-12-04T23:35:41+01:00"), price("0.40", "min", ts="2026-12-04T23:35:41+01:00"),
                                                           price(None, ts="2026-12-04T23:35:41+01:00")])])]),
    # --- other operators (no network in data/networks.json) ----------------
    pl(1031, 62, "Lidl Syntetyczny Wrocław", 51.1079, 17.0385, "Wrocław", "dolnośląskie", "ul. Legnicka", "48", "54-202",
       [st(2031, [pt(3041, [conn(17, 22)], [price("2.40", ts="2026-03-01T10:00:00+01:00")]),
                  pt(3042, [conn(29, 50)], [price("2.40", ts="2026-03-01T10:00:00+01:00")])])],
       operator_name="Lidl Polska sp. z o. o.", hours=SHOP_HOURS),
    pl(1032, 527, "Tesla Supercharger Syntetyczny", 52.1700, 20.8100, "Raszyn", "mazowieckie", "Al. Krakowska", "29", "05-090",
       [st(2032, [pt(3043, [conn(29, 250, False), conn(17, 150, False)], tesla_history(), solutions=[]),
                  pt(3044, [conn(29, 250, False)], tesla_history(), solutions=[])])]),
    pl(1033, 9101, "Parking Syntetyczny z historią cen", 50.0413, 21.9990, "Rzeszów", "podkarpackie", "ul. Cicha", "1", "35-001",
       [st(2033, [pt(3045, [conn(17, 22)], hourly_history(4, 48, "2.50", "2.50")),
                  pt(3046, [conn(29, 60)], hourly_history(4, 48, "1.90", "1.95"))])]),
    pl(1034, 4, "Biurowiec Syntetyczny EV+", 51.1169, 16.9973, "Wrocław", "dolnośląskie", "ul. Legnicka", "48G-H", "54-202",
       [st(2034, [pt(3047, [conn(10, 22, False)], [price("3.00", ts="2023-11-13T16:04:30+01:00", literal="opłata za kWh DZIEŃ"),
                                                   price("3.50", ts="2023-11-13T16:04:30+01:00", literal="opłata za kWh NOC")])], auth=(0, 32), pay=(1, 2))]),
    pl(1035, 408, "Opole_Syntetyczna 98", 50.6600, 17.9400, "Opole", "opolskie", "ul. Chabrów", "98", "45-221",
       [st(2035, [pt(3048, [conn(10, 22, False)], [price("1.75", ts="2026-01-16T09:46:24+01:00"),
                                                   price("0.09", "min", ts="2024-07-04T10:38:07+02:00", literal="8:00-20:00"),
                                                   price("0.09", "min", ts="2024-07-04T10:38:07+02:00", literal="20:00-8:00 max. 16.20 zł")],
                  solutions=[{"mode": 6, "power": 17}])])]),
    pl(1036, 237, "EKOEN - Syntetyczny Kisielin - ul. Rozwojowa 7, Zielona Góra,", 51.9356, 15.5062, "Zielona Góra", "lubuskie", "ul. Rozwojowa", "7", "66-002",
       [st(2036, [pt(3049, [conn(29, 150)], [price("1.99", ts="2026-10-02T12:00:12+02:00",
                                                   literal="60.00 zł/h parkowania (naliczane od 15 min po zakończenia sesji) | Szczegółowe ceny dla stacji dostępne na https://ekoen.pl/ceny/")]),
                  pt(3050, [conn(29, 50)], [price("1.99", ts="2026-10-02T12:00:12+02:00",
                                                  literal="30.00 zł/h ładowania (naliczane od 50 min po rozpoczęcia sesji) | 60.00 zł/h parkowania (naliczane od 15 min po zakończe")])])]),
    pl(1037, 41, "Energa Syntetyczna Gdynia", 54.5189, 18.5305, "Gdynia", "pomorskie", "ul. Świętojańska", "1", "81-368",
       [st(2037, [pt(3051, [conn(29, 50)], [price("1.95", ts="2026-07-03T23:08:52+02:00"), price("0.40", "min", ts="2026-07-03T23:08:52+02:00")]),
                  pt(3052, [conn(17, 22)], [price("1.95", ts="2026-07-03T23:10:35+02:00"), price("0.40", "min", ts="2026-07-03T23:10:36+02:00")],
                     status=(0, 0, "2026-04-13T09:49:32+02:00"))])]),
    pl(1038, 96, "Parkowa 2, 32-640 Zator", 49.9958, 19.4380, "Zator", "małopolskie", "Parkowa", "2", "32-640",
       [st(2038, [pt(3053, [conn(29, 60)], [price("0.00", ts="2026-09-01T10:00:00+02:00")])])],
       accessibility="Stacja położona na parkingu, bezpośrednio przy wejściu do parku."),
    pl(1039, 27, "58/72, Warszawa", 52.2475, 20.9794, "Warszawa", "mazowieckie", "ul. Okopowa", "58/72", "01-042",
       [st(2039, [pt(3054, [conn(17, 22)], [price("2.00", ts="2026-08-01T10:00:00+02:00", literal="Energia 2,00 zł/kWh + Czas 0,08 zł/min")])]),
        st(2040, [pt(3055, [conn(29, 60)], [price("12.30", ts="2026-08-01T10:00:00+02:00")])])],
       accessibility="Wjazd na parking wielopoziomowy, poziom „O”"),
    pl(1040, 420, "IONITY Syntetyczne Stryków", 51.9000, 19.6000, "Stryków", "łódzkie", "MOP Stryków", "1", "95-010",
       [st(2041, [pt(3056, [conn(29, 350, False)], [price("3.39", ts="2026-11-01T00:00:00+01:00")], status=None),
                  pt(3057, [conn(29, 350, False)], [price("3.39", ts="2026-11-01T00:00:00+01:00")], status=None)])]),
    pl(1041, 9201, "Centrum Syntetyczne Opłaty", 53.4285, 14.5528, "Szczecin", "zachodniopomorskie", "ul. Krzywoustego", "9", "70-250",
       [st(2042, [pt(3058, [conn(29, 60)], [price("2.29", ts="2026-10-10T10:00:00+02:00", literal="Energia 2,29 PLN/kWh"),
                                            price("1.00", ts="2026-10-10T10:00:00+02:00", literal="Opłata startowa"),
                                            price("0.00", ts="2026-10-10T10:00:00+02:00", literal="Minimalna kwota sesji: 2,00 zł")])])]),
    pl(1042, 9301, "Parking Syntetyczny AC/DC", 50.8661, 20.6286, "Kielce", "świętokrzyskie", "ul. Sienkiewicza", "1", "25-001",
       [st(2043, [pt(3059, [conn(10, 22, False), conn(29, 50)], [price("1.95", ts="2026-11-11T11:00:00+01:00", literal="AC"),
                                                                 price("2.69", ts="2026-11-11T11:00:00+01:00", literal="DC")]),
                  pt(3060, [conn(10, 22, False), conn(29, 50)], [price("1.95", ts="2026-11-11T11:00:00+01:00"),
                                                                 price("2.69", ts="2026-11-11T11:00:00+01:00")]),
                  pt(3061, [conn(29, 120)], [price("2.20", ts="2026-11-11T11:00:00+01:00", literal="CHEAP mode"),
                                             price("2.90", ts="2026-11-11T11:00:00+01:00", literal="FAST mode")])])]),
    # --- XSS in texts, coordinates outside Poland ---------------------------
    pl(1051, 1984, "<img src=x onerror=alert(1)>", 50.0880, 19.9790, "Kraków", "małopolskie", "ul. Życzkowskiego", "29a", "31-864",
       [st(2051, [pt(3071, [conn(17, 22)], [price("2.10", ts="2026-11-01T00:00:00+01:00", literal="<script>alert('literal')</script>")])])],
       accessibility="<b onmouseover=alert(2)>za szlabanem</b>", operator_name="Comarch <i>Sp. z o.o.</i>"),
    pl(1052, 9301, "Parking Syntetyczny Wiedeń (poza Polską)", 48.2082, 16.3738, "Wien", "mazowieckie", "Ringstraße", "1", "00-000",
       [st(2052, [pt(3072, [conn(17, 22)], [price("2.00", ts="2026-11-11T11:00:00+01:00")])])]),
    pl(1053, 9301, "Parking Syntetyczny zamienione współrzędne", 19.9450, 50.0647, "Kraków", "małopolskie", "ul. Pawia", "6", "31-154",
       [st(2053, [pt(3073, [conn(17, 22)], [price("2.00", ts="2026-11-11T11:00:00+01:00")])])]),
    # --- filtered by the importer ------------------------------------------
    pl(1061, 12, "Stacja CNG Syntetyczna", 50.1712, 19.4725, "Trzebinia", "małopolskie", "ul. Fabryczna", "1", "32-540",
       [st(2061, [{"gas": True, "id": 3081, "prices": [price("9.30", "m3", ts="2026-11-02T10:08:23+01:00", literal="01.11.2026"),
                                                       price("8.60", "m3", ts="2026-10-06T19:10:23+02:00", literal="01-10-2026")]}], type="G")],
       features=("gas", "cng"), accessibility="Stacja Paliw Syntetyczna SA"),
    pl(1062, 9401, "Stacja Wodorowa Syntetyczna", 52.4000, 16.9000, "Poznań", "wielkopolskie", "ul. Wodorowa", "1", "60-001",
       [st(2062, [{"hydrogen": True, "id": 3082, "prices": [price("69.00", "kg", ts="2026-11-02T10:00:00+01:00")]}], type="H")],
       features=("hydrogen",)),
    pl(1063, 1834, "Stacja Syntetyczna bez złącza", 52.0000, 19.0000, "Łęczyca", "łódzkie", "ul. Pusta", "1", "99-100",
       [st(2063, [pt(3083, [], [], status=None, solutions=[])])]),
    pl(1064, 62, "Lidl Syntetyczny Mieszany", 51.7592, 19.4560, "Łódź", "łódzkie", "ul. Piotrkowska", "1", "90-001",
       [st(2064, [pt(3084, [conn(29, 150)], [price("2.40", ts="2026-03-01T10:00:00+01:00")]),
                  pt(3085, [], [], status=None, solutions=[])])], hours=[]),
]

ORPHAN_DYNAMIC = {"point_id": 3999, "code": "PL-SY3-E00003999", "status": {"availability": 1, "status": 1, "ts": "2026-12-01T10:00:00+01:00"},
                  "prices": [{"literal": "", "price": "2.00", "unit": "kWh", "ts": "2026-12-01T10:00:00+01:00"}]}

# --------------------------------------------------------------------------
# EIPA output (format of fixtures/eipa/real-sample)
# --------------------------------------------------------------------------

OPS = {op["id"]: op for op in OPERATORS}


def solutions_for(point):
    if point["solutions"] != "auto":
        return point["solutions"]
    out = {}
    for c in point["connectors"]:
        dc = c["interfaces"][0] in DC_INTERFACES
        mode = 7 if dc else 6
        out[mode] = max(out.get(mode, 0), c["power"])
    return [{"mode": mode, "power": power} for mode, power in sorted(out.items())]


def eipa_files():
    pools, stations, points, dynamic = [], [], [], []
    for p in POOLS:
        op = OPS[p["op"]]
        rec = {"operator_id": p["op"], "charging": "energy" in p["features"], "refilling": "gas" in p["features"],
               "h2refilling": "hydrogen" in p["features"], "features": p["features"], "legalized": True,
               "filling": "gas" in p["features"], "code": f"{op['code']}-P{p['id']:08d}", "id": p["id"], "name": p["name"],
               "latitude": p["lat"], "longitude": p["lon"]}
        if p["elevation"] is not None:
            rec["elevation"] = p["elevation"]
        rec.update({"street": p["street"], "house_number": p["house"], "postal_code": p["postal"], "city": p["city"]})
        if p["operator_name"]:
            rec["operator_name"] = p["operator_name"]
        if p["accessibility"]:
            rec["accessibility"] = p["accessibility"]
        rec.update({"operating_hours": p["hours"], "closing_hours": [], "images": [], "ts": p["ts"]})
        pools.append(rec)
        for s in p["stations"]:
            lat, lon = s["coords"] if s["coords"] else (p["lat"], p["lon"])
            stations.append({"authentication_methods": s["auth"], "pool_id": p["id"], "payment_methods": s["pay"],
                             "longitude": lon, "latitude": lat, "suspended": s["suspended"], "id": s["id"], "type": s["type"],
                             "images": [], "ts": "2025-05-07T02:00:00+02:00",
                             "location": {"province": p["province"], "district": p["city"], "community": p["city"], "city": p["city"]}})
            for point in s["points"]:
                code = f"{op['code']}-E{point['id']:08d}"
                if point.get("gas"):
                    points.append({"gas_connector_interfaces": [1], "hydrogen_refill_solutions": [], "fuel_types": [],
                                   "station_id": s["id"], "max_output_unit": "Nm3/h", "code": code, "id": point["id"],
                                   "charging_solutions": [], "gas_type": "CNG", "max_output": 600,
                                   "ts": "2019-01-11T13:17:09+01:00", "connectors": []})
                    dynamic.append({"point_id": point["id"], "max_output_unit": "Nm3/h", "code": code, "prices": point["prices"]})
                    continue
                if point.get("hydrogen"):
                    points.append({"gas_connector_interfaces": [], "hydrogen_refill_solutions": [2], "fuel_types": [],
                                   "station_id": s["id"], "max_output_unit": "kg/h", "code": code, "id": point["id"],
                                   "charging_solutions": [], "max_output": 50,
                                   "ts": "2026-02-01T10:00:00+01:00", "connectors": []})
                    dynamic.append({"point_id": point["id"], "max_output_unit": "kg/h", "code": code, "prices": point["prices"]})
                    continue
                points.append({"gas_connector_interfaces": [], "hydrogen_refill_solutions": [], "fuel_types": [],
                               "station_id": s["id"], "code": code, "id": point["id"], "charging_solutions": solutions_for(point),
                               "ts": point["ts"], "connectors": point["connectors"]})
                drec = {"point_id": point["id"], "code": code}
                if point["status"] is not None:
                    avail, stat, ts = point["status"]
                    drec["status"] = {"availability": avail, "status": stat, "ts": ts}
                drec["prices"] = point["prices"]
                dynamic.append(drec)
    dynamic.append(ORPHAN_DYNAMIC)
    with open(REAL_DICTIONARY, encoding="utf-8") as handle:
        dictionary = json.load(handle)
    return {
        "dictionary": dictionary,
        "operator": {"data": OPERATORS, "generated": GEN_OTHER},
        "pool": {"data": pools, "generated": GEN_STATIC},
        "station": {"data": stations, "generated": GEN_OTHER},
        "point": {"data": points, "generated": GEN_STATIC},
        "dynamic": {"data": dynamic, "generated": GEN_OTHER},
    }


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def render(name, data):
    if name == "dynamic" and "data" in data:
        return json.dumps(data, ensure_ascii=False) + "\n"  # real-sample dynamic.json is a single line
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def build():
    with open(os.path.join(REPO, "data", "networks.json"), encoding="utf-8") as handle:
        networks = json.load(handle)
    with open(os.path.join(REPO, "data", "adhoc_interpretation.json"), encoding="utf-8") as handle:
        interp = json.load(handle)
    files = eipa_files()
    outputs = {os.path.join(EIPA_DIR, f"{name}.json"): render(name, data) for name, data in files.items()}
    for name, data in importer_main.run_full(files, networks, interp, IMPORT_AT).items():
        outputs[os.path.join(SITE_DIR, f"{name}.json")] = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    return outputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="tylko porównaj z plikami w repozytorium")
    args = parser.parse_args(argv)
    outputs = build()
    if args.check:
        stale = []
        for path, text in outputs.items():
            try:
                with open(path, encoding="utf-8") as handle:
                    if handle.read() != text:
                        stale.append(path)
            except FileNotFoundError:
                stale.append(path)
        for path in stale:
            print(f"NIEAKTUALNE: {os.path.relpath(path, REPO)} — uruchom: python3 fixtures/eipa/synthetic/generate.py", file=sys.stderr)
        return 1 if stale else 0
    for path, text in outputs.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        print(f"zapisano {os.path.relpath(path, REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
