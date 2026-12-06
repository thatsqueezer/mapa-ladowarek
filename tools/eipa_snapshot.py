"""EIPA snapshot (faza F0): jednorazowe pobranie wszystkich plików EIPA,
raport struktury i przycięty prawdziwy wycinek do fixtures/eipa/real-sample/.

Uruchamiane przez .github/workflows/eipa-snapshot.yml (sekret EIPA_HASH).
Lokalnie: EIPA_HASH=... python3 tools/eipa_snapshot.py --out out

Zużywa 5 z 10 godzinowych pobrań danych statycznych i 1 z 240 dynamicznych.
Każdy plik pobierany dokładnie raz, bez ponowień. Klucz nigdy nie trafia do logów.
Tylko biblioteka standardowa.
"""

import argparse
import collections
import gzip
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request
import zlib

BASE = "https://eipa.udt.gov.pl/reader/export-data/{resource}/{key}"
RESOURCES = ["dictionary", "operator", "pool", "station", "point", "dynamic"]
NETWORK_PATTERNS = ["greenway", "power dot", "orlen", "ionity", "tesla", "elocity", "ekoen", "lidl", "kaufland", "energa", "noxo"]
PER_NETWORK = 4
OTHERS = 10


def log(msg):
    print(msg, flush=True)


def fetch(resource, key):
    url = BASE.format(resource=resource, key=key)
    req = urllib.request.Request(url, headers={
        "Accept-Encoding": "gzip, deflate",
        "User-Agent": "mapa-ladowarek-snapshot/0.1 (+https://github.com/thatsqueezer/mapa-ladowarek)",
    })
    t0 = time.time()
    info = {"resource": resource}
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            raw = resp.read()
            info["status"] = resp.status
            headers = dict(resp.headers.items())
    except urllib.error.HTTPError as e:
        body = e.read()[:500]
        info.update(status=e.code, error=body.decode("utf-8", "replace"))
        return info, None
    except Exception as e:  # noqa: BLE001 - raport, nie ponawiamy
        info.update(status=None, error=f"{type(e).__name__}: {e}")
        return info, None
    enc = headers.get("Content-Encoding", "")
    info["headers"] = {k: v for k, v in headers.items()
                       if k.lower() in ("content-type", "content-encoding", "content-length",
                                        "last-modified", "etag", "cache-control")}
    info["bytes_on_wire"] = len(raw)
    if "gzip" in enc:
        raw = gzip.decompress(raw)
    elif "deflate" in enc:
        raw = zlib.decompress(raw)
    info["bytes_decoded"] = len(raw)
    info["seconds"] = round(time.time() - t0, 1)
    try:
        return info, json.loads(raw)
    except json.JSONDecodeError as e:
        info["error"] = f"JSON decode: {e}; start: {raw[:300]!r}"
        return info, None


def records(obj):
    if isinstance(obj, dict) and isinstance(obj.get("data"), list):
        return obj["data"]
    if isinstance(obj, list):
        return obj
    return []


def with_records(obj, recs):
    if isinstance(obj, dict) and "data" in obj:
        out = dict(obj)
        out["data"] = recs
        return out
    return recs


def key_like(rec, *names):
    for n in names:
        if n in rec:
            return n
    return None


def describe(obj):
    d = {"top_level_type": type(obj).__name__}
    if isinstance(obj, dict):
        d["top_level_keys"] = list(obj.keys())
        d["generated"] = obj.get("generated")
    recs = records(obj)
    d["record_count"] = len(recs)
    keys = collections.Counter()
    for r in recs[:2000]:
        if isinstance(r, dict):
            keys.update(r.keys())
    d["record_keys_in_first_2000"] = dict(keys.most_common())
    d["first_record"] = recs[0] if recs else None
    return d


def to_float(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def many_prices_examples(dyn, point_op, limit=4):
    """Punkty z wieloma cenami: czy to historia (różne ts), czy warianty (AC/DC, pory dnia)?"""
    out = []
    for r in sorted(records(dyn), key=lambda r: -len(r.get("prices") or [])):
        prices = r.get("prices") or []
        if len(prices) < 4:
            break
        ts = [p.get("ts") for p in prices]
        out.append({"point_id": r.get("point_id"), "operator": point_op.get(r.get("point_id")),
                    "n_prices": len(prices), "distinct_ts": len(set(ts)),
                    "units": dict(collections.Counter(str(p.get("unit")) for p in prices)),
                    "first_8": prices[:8], "last_4": prices[-4:]})
        if len(out) >= limit:
            break
    mid = [r for r in records(dyn) if 2 <= len(r.get("prices") or []) <= 3]
    return {"most_prices": out, "two_or_three_prices_examples": [
        {"point_id": r.get("point_id"), "operator": point_op.get(r.get("point_id")), "prices": r.get("prices")}
        for r in mid[:: max(1, len(mid) // 12)][:12]]}


def dynamic_stats(dyn, point_op):
    recs = records(dyn)
    units = collections.Counter()
    literals = collections.Counter()
    n_prices_per_point = collections.Counter()
    status_present = 0
    kwh_by_op = collections.defaultdict(list)
    for r in recs:
        prices = r.get("prices") or []
        n_prices_per_point[len(prices)] += 1
        if r.get("status") is not None:
            status_present += 1
        op = point_op.get(r.get("point_id"))
        for p in prices:
            units[str(p.get("unit"))] += 1
            if p.get("literal"):
                literals[str(p.get("literal"))[:120]] += 1
            if str(p.get("unit")).lower() == "kwh":
                v = to_float(p.get("price"))
                if v is not None:
                    kwh_by_op[op or "?"].append(v)
    med = {}
    for op, vals in kwh_by_op.items():
        vals.sort()
        med[op] = {"n": len(vals), "min": vals[0], "median": vals[len(vals) // 2], "max": vals[-1]}
    top_ops = dict(sorted(med.items(), key=lambda kv: -kv[1]["n"])[:30])
    return {
        "records": len(recs),
        "with_status_object": status_present,
        "prices_per_point_histogram": dict(sorted(n_prices_per_point.items())),
        "price_units": dict(units.most_common()),
        "top_literals": literals.most_common(40),
        "kwh_price_by_operator_top30": top_ops,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    args = ap.parse_args()
    key = os.environ.get("EIPA_HASH", "").strip()
    if not key:
        log("Brak zmiennej EIPA_HASH")
        return 2
    out = pathlib.Path(args.out)
    (out / "raw").mkdir(parents=True, exist_ok=True)

    data, report = {}, {"fetch": [], "files": {}}
    for res in RESOURCES:
        log(f"Pobieranie: {res}")
        info, obj = fetch(res, key)
        report["fetch"].append(info)
        log(f"  status={info.get('status')} bytes={info.get('bytes_decoded')} err={info.get('error', '')[:200]}")
        if obj is not None:
            data[res] = obj
            (out / "raw" / f"{res}.json").write_text(json.dumps(obj, ensure_ascii=False), "utf-8")
            report["files"][res] = describe(obj)

    if not {"operator", "pool", "station", "point"} <= data.keys():
        (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
        log("Nie udało się pobrać wszystkich plików statycznych — brak wycinka.")
        return 1

    ops, pools, stations, points = (records(data[r]) for r in ("operator", "pool", "station", "point"))
    op_names = {o.get("id"): (o.get("name") or o.get("short_name") or "") for o in ops}
    pool_index = {p.get("id"): p for p in pools}
    station_index = {s.get("id"): s for s in stations}
    point_index = {p.get("id"): p for p in points}

    links = {
        "pool.operator": key_like(pools[0], "operator_id", "operator") if pools else None,
        "station.pool": key_like(stations[0], "pool_id", "pool") if stations else None,
        "point.station": key_like(points[0], "station_id", "station") if points else None,
    }
    report["link_keys_detected"] = links
    report["station_type_counts"] = dict(collections.Counter(str(s.get("type")) for s in stations))

    # wybór baz: po kilka z każdej sieci + kilka innych + 2 nieelektryczne
    pool_op_key, st_pool_key, pt_st_key = links["pool.operator"], links["station.pool"], links["point.station"]
    stations_by_pool = collections.defaultdict(list)
    for s in stations:
        stations_by_pool[s.get(st_pool_key)].append(s)
    elec_pools = sorted(pid for pid, ss in stations_by_pool.items() if any(str(s.get("type")) == "E" for s in ss) and pid in pool_index)
    other_pools = sorted(pid for pid, ss in stations_by_pool.items() if all(str(s.get("type")) != "E" for s in ss) and pid in pool_index)

    chosen, per_net = [], {}
    for pat in NETWORK_PATTERNS:
        hits = [pid for pid in elec_pools
                if pat in op_names.get(pool_index[pid].get(pool_op_key), "").lower()]
        per_net[pat] = len(hits)
        step = max(1, len(hits) // PER_NETWORK) if hits else 1
        chosen += hits[::step][:PER_NETWORK]
    rest = [p for p in elec_pools if p not in set(chosen)]
    if rest:
        chosen += rest[:: max(1, len(rest) // OTHERS)][:OTHERS]
    chosen += other_pools[:2]
    chosen_set = set(chosen)
    report["sample_pools_per_network_pattern_available"] = per_net
    report["sample_pool_count"] = len(chosen_set)

    s_pools = [pool_index[p] for p in chosen]
    s_stations = [s for s in stations if s.get(st_pool_key) in chosen_set]
    st_ids = {s.get("id") for s in s_stations}
    s_points = [p for p in points if p.get(pt_st_key) in st_ids]
    pt_ids = {p.get("id") for p in s_points}
    s_ops_ids = {p.get(pool_op_key) for p in s_pools}
    s_ops = [o for o in ops if o.get("id") in s_ops_ids]

    sample_dir = out / "real-sample"
    sample_dir.mkdir(parents=True, exist_ok=True)

    def dump(name, obj):
        (sample_dir / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")

    dump("operator", with_records(data["operator"], s_ops))
    dump("pool", with_records(data["pool"], s_pools))
    dump("station", with_records(data["station"], s_stations))
    dump("point", with_records(data["point"], s_points))
    if "dictionary" in data:
        dump("dictionary", data["dictionary"])
    st_pool = {s.get("id"): s.get(st_pool_key) for s in stations}
    point_op = {}
    for p in points:
        pl = pool_index.get(st_pool.get(p.get(pt_st_key)))
        if pl is not None:
            point_op[p.get("id")] = op_names.get(pl.get(pool_op_key))
    if "dynamic" in data:
        dump("dynamic", with_records(data["dynamic"], [r for r in records(data["dynamic"]) if r.get("point_id") in pt_ids]))
        report["dynamic_stats"] = dynamic_stats(data["dynamic"], point_op)
        report["dynamic_price_examples"] = many_prices_examples(data["dynamic"], point_op)
        report["price_value_types"] = dict(collections.Counter(
            type(p.get("price")).__name__ for r in records(data["dynamic"]) for p in (r.get("prices") or [])))

    op_point_counts = collections.Counter()
    for p in points:
        pl = pool_index.get(st_pool.get(p.get(pt_st_key)))
        if pl is not None:
            op_point_counts[pl.get(pool_op_key)] += 1
    report["top_operators_by_points"] = [
        {"operator_id": oid, "name": op_names.get(oid), "points": n} for oid, n in op_point_counts.most_common(40)]

    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), "utf-8")
    log(f"Wycinek: {len(s_pools)} baz, {len(s_stations)} stacji, {len(s_points)} punktów")
    return 0


if __name__ == "__main__":
    sys.exit(main())
