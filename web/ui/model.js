/**
 * UI data logic independent of the DOM and of Leaflet: station index,
 * statuses, filters, "najtaniej w okolicy", price-table rows, break-even rows,
 * data freshness. Tested in Node (web/tests/ui-*.test.js).
 *
 * Values from the data files are returned as plain strings; the DOM layer
 * (app.js, ui/dom.js) renders them with textContent only.
 */

import {
  ADHOC_TARIFF_ID, REASONS, breakEvenKwhPerMonth, defaultConnector, pointContext, priceForPoint, rankTariffs,
} from '../pricing.js';
import {
  entryCostValue, formatAmount, formatDate, formatEntryCost, formatKw, formatKwhPerMonth, formatPerKwh, formatPln,
} from './format.js';
import {
  FRESHNESS_TEXT, STATUS_TEXT, connectorText, kindText, reasonText, timeFeeText, warningText,
} from './messages.js';

export const CURRENTS = Object.freeze(['AC', 'DC']);
export const NO_NETWORK = 'none';

// ---------------------------------------------------------------------------
// Time
// ---------------------------------------------------------------------------

const NOW_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?Z$/;

/**
 * Current time for the UI: the clock, or ?now=YYYY-MM-DDTHH:MM[:SS]Z when
 * allowed (testing on fixtures). Returns {nowMs, nowIso, overridden}.
 */
export function resolveNow(search, clockMs, allowOverride) {
  if (allowOverride && typeof search === 'string' && search.length > 1) {
    const value = new URLSearchParams(search).get('now');
    if (value && NOW_RE.test(value)) {
      const ms = Date.parse(value);
      if (Number.isFinite(ms)) return { nowMs: ms, nowIso: new Date(ms).toISOString(), overridden: true };
    }
  }
  return { nowMs: clockMs, nowIso: new Date(clockMs).toISOString(), overridden: false };
}

/** Hours since meta.stations_generated_at when older than maxHours, else null. */
export function stationsStaleHours(meta, nowMs, maxHours) {
  const ms = Date.parse(meta?.stations_generated_at ?? '');
  if (!Number.isFinite(ms)) return null;
  const hours = (nowMs - ms) / 3600000;
  return hours > maxHours ? hours : null;
}

// ---------------------------------------------------------------------------
// Station index
// ---------------------------------------------------------------------------

/** Unique key of a Feature (pool and station ids are different EIPA sequences). */
export function featureKey(properties) {
  return `${properties.kind}:${properties.id}`;
}

/**
 * Station records from stations.json: {key, lat, lon, props, hasAC, hasDC, maxKw}.
 * Features without valid coordinates are skipped.
 */
export function buildStations(stationsDoc) {
  const out = [];
  for (const feature of stationsDoc?.features ?? []) {
    const props = feature?.properties;
    const coords = feature?.geometry?.coordinates;
    if (!props || !Array.isArray(coords) || coords.length < 2) continue;
    const [lon, lat] = coords;
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue;
    const maxKw = { AC: null, DC: null };
    for (const point of props.points ?? []) {
      for (const connector of point.connectors ?? []) {
        const cur = connector.current;
        if ((cur === 'AC' || cur === 'DC') && typeof connector.power_kw === 'number'
          && (maxKw[cur] == null || connector.power_kw > maxKw[cur])) {
          maxKw[cur] = connector.power_kw;
        }
      }
      for (const cur of point.currents ?? []) if ((cur === 'AC' || cur === 'DC') && maxKw[cur] == null) maxKw[cur] = 0;
    }
    out.push({ key: featureKey(props), lat, lon, props, hasAC: maxKw.AC != null, hasDC: maxKw.DC != null, maxKw });
  }
  return out;
}

/** Network name from networks.json, or null. */
export function networkName(networkId, networksById) {
  if (networkId == null || !networksById) return null;
  const network = networksById instanceof Map ? networksById.get(networkId) : networksById[networkId];
  return network?.name ?? null;
}

// ---------------------------------------------------------------------------
// Statuses (PLAN §4.3: status older than STATUS_MAX_AGE_MIN = unknown)
// ---------------------------------------------------------------------------

function rawStatus(dyn) {
  if (!dyn) return 'unknown';
  if (dyn.availability === 0) return 'out_of_service';
  if (dyn.status === 1) return 'free';
  if (dyn.status === 0) return 'occupied';
  return 'unknown';
}

/** Status of one point: free | occupied | out_of_service | unknown. */
export function pointStatus(dyn, nowMs, maxAgeMin) {
  if (!dyn || dyn.status_ts == null) return 'unknown';
  const ts = Date.parse(dyn.status_ts);
  if (!Number.isFinite(ts) || nowMs - ts > maxAgeMin * 60000) return 'unknown';
  return rawStatus(dyn);
}

/**
 * Status with the last known value when it is too old:
 * {status, text, last: null | {status, text, ts}}.
 */
export function describePointStatus(dyn, nowMs, maxAgeMin) {
  const status = pointStatus(dyn, nowMs, maxAgeMin);
  let last = null;
  if (status === 'unknown' && dyn && dyn.status_ts != null) {
    const raw = rawStatus(dyn);
    if (raw !== 'unknown') last = { status: raw, text: STATUS_TEXT[raw], ts: dyn.status_ts };
  }
  return { status, text: STATUS_TEXT[status], last };
}

/** Station status for the marker colour: any free > any occupied > all out of service > unknown. */
export function stationStatus(record, dynamicPoints, nowMs, maxAgeMin) {
  let occupied = false;
  let out = 0;
  let total = 0;
  for (const point of record.props.points ?? []) {
    total += 1;
    const status = pointStatus(dynamicPoints?.[String(point.id)], nowMs, maxAgeMin);
    if (status === 'free') return 'free';
    if (status === 'occupied') occupied = true;
    else if (status === 'out_of_service') out += 1;
  }
  if (occupied) return 'occupied';
  if (total > 0 && out === total) return 'out_of_service';
  return 'unknown';
}

// ---------------------------------------------------------------------------
// Filters
// ---------------------------------------------------------------------------

/**
 * filters: {ac, dc, minPowerKw, network}; network: "all" | network id | "none"
 * (operators without a network). A station passes when one of the selected
 * currents reaches minPowerKw (connector power).
 */
export function matchesFilters(record, filters) {
  const network = filters.network ?? 'all';
  if (network !== 'all') {
    const id = record.props.network_id ?? null;
    if (network === NO_NETWORK ? id != null : id !== network) return false;
  }
  const min = filters.minPowerKw || 0;
  const ac = filters.ac && record.hasAC && record.maxKw.AC >= min;
  const dc = filters.dc && record.hasDC && record.maxKw.DC >= min;
  return Boolean(ac || dc);
}

export function filterStations(records, filters) {
  return records.filter((record) => matchesFilters(record, filters));
}

// ---------------------------------------------------------------------------
// Geometry and "najtaniej w okolicy"
// ---------------------------------------------------------------------------

const EARTH_RADIUS_KM = 6371.0088;
const RAD = Math.PI / 180;

/** Great-circle distance in km (haversine). */
export function distanceKm(lat1, lon1, lat2, lon2) {
  const dLat = (lat2 - lat1) * RAD;
  const dLon = (lon2 - lon1) * RAD;
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * RAD) * Math.cos(lat2 * RAD) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(a)));
}

/** Records within radiusKm of center {lat, lon}: [{record, distanceKm}] sorted by distance. */
export function stationsWithin(records, center, radiusKm) {
  const latDelta = radiusKm / 110.5;
  const lonDelta = radiusKm / (111.32 * Math.max(0.05, Math.cos(center.lat * RAD)));
  const out = [];
  for (const record of records) {
    if (Math.abs(record.lat - center.lat) > latDelta || Math.abs(record.lon - center.lon) > lonDelta) continue;
    const d = distanceKm(center.lat, center.lon, record.lat, record.lon);
    if (d <= radiusKm) out.push({ record, distanceKm: d });
  }
  out.sort((a, b) => a.distanceKm - b.distanceKm);
  return out;
}

/**
 * Cheapest session near `center` with the user's tariffs (ad hoc always
 * included) — PLAN §6 WP5, uses rankTariffs. Only "rankable" entries count
 * (available, verification not older than 90 days, PLAN §4.6); a price range
 * counts with its lower end (D-024). Prices flagged `adhoc_suspect` (e.g.
 * 0 zł or 12 zł/kWh in EIPA) are left out so they cannot top the list
 * (D-036); they are counted in `suspectSkipped`.
 *
 * options: {current, kwh, carPowerKw, userTariffIds, tariffs (all), engine
 *   {now, interpretation, tariffsById (all), networksById}, dynamicPoints, limit}
 * Returns {results: [{record, distanceKm, point, entry, value}], considered, priced, suspectSkipped}.
 */
export function cheapestNearby(records, center, radiusKm, options) {
  const { current, kwh, carPowerKw, userTariffIds, tariffs, engine, dynamicPoints } = options;
  const limit = options.limit ?? 10;
  const mine = new Set(userTariffIds ?? []);
  const myTariffs = (tariffs ?? []).filter((t) => mine.has(t.id));
  const rankOptions = { ...engine, kwh, carPowerKw, userTariffIds: [...mine] };
  const results = [];
  let considered = 0;
  let suspectSkipped = 0;
  for (const { record, distanceKm: d } of stationsWithin(records, center, radiusKm)) {
    if (current === 'AC' ? !record.hasAC : !record.hasDC) continue;
    considered += 1;
    let best = null;
    let suspect = false;
    for (const point of record.props.points ?? []) {
      if (!(point.currents ?? []).includes(current)) continue;
      const adhoc = dynamicPoints?.[String(point.id)]?.adhoc ?? [];
      const ranked = rankTariffs(pointContext(record.props, point), current, adhoc, myTariffs, rankOptions);
      for (const entry of ranked) {
        if (!entry.mine || !entry.rankable) continue;
        const value = entryCostValue(entry);
        if (value == null) continue;
        if (entry.price.warnings.includes('adhoc_suspect')) {
          suspect = true;
          continue;
        }
        if (best == null || value < best.value) best = { point, entry, value };
      }
    }
    if (best) results.push({ record, distanceKm: d, ...best });
    else if (suspect) suspectSkipped += 1;
  }
  results.sort((a, b) => a.value - b.value || a.distanceKm - b.distanceKm);
  return { results: results.slice(0, limit), considered, priced: results.length, suspectSkipped };
}

// ---------------------------------------------------------------------------
// Points and connectors
// ---------------------------------------------------------------------------

/** Distinct connectors of one current, most powerful first: [{key, connector, label}]. */
export function connectorOptions(point, current) {
  const seen = new Map();
  for (const connector of point?.connectors ?? []) {
    if (connector.current !== current) continue;
    const key = `${connector.type}|${connector.power_kw}`;
    if (!seen.has(key)) seen.set(key, { key, connector, label: `${connectorText(connector.type)} · ${formatKw(connector.power_kw)}` });
  }
  return [...seen.values()].sort((a, b) => (b.connector.power_kw ?? 0) - (a.connector.power_kw ?? 0));
}

function priceSignature(price) {
  if (!price.available) return `x:${price.reason}`;
  return JSON.stringify([price.per_kwh, price.per_kwh_range, price.time_fees, price.session_fee, price.reason]);
}

/**
 * True when at least one tariff (or ad hoc) prices the connectors of this
 * current differently (e.g. Power Dot CCS2 vs CHAdeMO) — then the UI shows a
 * connector selector.
 */
export function pricesDependOnConnector(pointCtx, current, adhocPrices, tariffs, engine) {
  const options = connectorOptions(pointCtx, current);
  if (options.length < 2) return false;
  const ids = [ADHOC_TARIFF_ID, ...(tariffs ?? []).filter((t) => t.kind !== 'adhoc_override').map((t) => t.id)];
  for (const id of ids) {
    let first = null;
    for (const option of options) {
      const sig = priceSignature(priceForPoint(pointCtx, current, adhocPrices, id, { ...engine, connector: option.connector }));
      if (first == null) first = sig;
      else if (sig !== first) return true;
    }
  }
  return false;
}

/** Short description of a point for a selector: "AC 22 kW · DC 150 kW — wolny". */
export function pointLabel(point, statusText) {
  const parts = CURRENTS.filter((c) => (point.currents ?? []).includes(c))
    .map((c) => `${c} ${formatKw(point.max_power_kw?.[c] ?? defaultConnector(point, c)?.power_kw)}`);
  return `${parts.join(' · ')}${statusText ? ` — ${statusText}` : ''}`;
}

// ---------------------------------------------------------------------------
// Price table rows (station panel)
// ---------------------------------------------------------------------------

function lookup(collection, id) {
  if (!collection) return undefined;
  return collection instanceof Map ? collection.get(id) : collection[id];
}

/** Original EIPA texts behind an uninterpreted per-minute fee (shown with an asterisk). */
export function uninterpretedFeeTexts(adhocEntries, price) {
  const interpreted = new Set((price?.time_fees ?? []).filter((f) => f.source === 'adhoc').map((f) => f.per_min));
  const out = [];
  for (const entry of adhocEntries ?? []) {
    if (entry.unit !== 'min' || entry.lit_rule != null) continue;
    if (interpreted.has(entry.price)) continue;
    const amount = `${formatAmount(entry.price)} zł/min`;
    out.push(entry.literal ? `„${entry.literal}” (${amount})` : `${amount} (bez opisu)`);
  }
  return out;
}

/** kWh price notes from EIPA without a matching literal rule ("adhoc_literal_uninterpreted"). */
export function uninterpretedLiterals(adhocEntries) {
  const out = [];
  for (const entry of adhocEntries ?? []) {
    if (entry.unit === 'kWh' && entry.literal && entry.lit_rule == null) out.push(`„${entry.literal}”`);
  }
  return [...new Set(out)];
}

/** Newest `ts` of the ad hoc entries, or null. */
export function adhocTimestamp(adhocEntries) {
  let best = null;
  for (const entry of adhocEntries ?? []) {
    if (typeof entry.ts === 'string' && (best == null || Date.parse(entry.ts) > Date.parse(best))) best = entry.ts;
  }
  return best;
}

function feeTexts(price) {
  const out = (price.time_fees ?? []).map((fee) => timeFeeText(fee, formatAmount));
  if (price.session_fee) out.push(`opłata startowa ${formatPln(price.session_fee)}`);
  if (price.min_session_cost != null) out.push(`minimalna kwota sesji ${formatPln(price.min_session_cost)}`);
  return out;
}

/** https: URL or null (PLAN §4.0: only https links from data). */
export function safeHttpsUrl(value) {
  if (typeof value !== 'string' || value.length > 2000) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

/**
 * Rows for the price table from rankTariffs entries.
 * ctx: {tariffsById, adhocEntries}
 * Returns {rows, unavailable}. Row fields are display strings/flags:
 * {tariffId, title, subtitle, mine, isAdhoc, perKwh, fees[], cost, costValue,
 *  asterisk, asteriskTexts[], notes[], grey, freshness, promoUntil, sourceUrl}.
 */
export function buildPriceRows(ranked, ctx) {
  const rows = [];
  const unavailable = [];
  for (const entry of ranked) {
    const isAdhoc = entry.tariff_id === ADHOC_TARIFF_ID;
    const tariff = isAdhoc ? null : lookup(ctx.tariffsById, entry.tariff_id);
    const price = entry.price;
    const title = isAdhoc ? 'Ad hoc (bez umowy)' : (tariff?.name ?? entry.tariff_id);
    let subtitle;
    if (isAdhoc) {
      subtitle = price.warnings.includes('adhoc_overridden') ? 'cennik sieci' : 'cena z EIPA';
    } else {
      const fee = tariff?.monthly_fee ? `, ${formatPln(tariff.monthly_fee)}/mies.` : '';
      subtitle = `${tariff?.provider ?? ''} · ${kindText(tariff?.kind)}${fee}`;
    }
    if (!price.available) {
      unavailable.push({ tariffId: entry.tariff_id, title, subtitle, mine: entry.mine && !isAdhoc, reason: reasonText(price.reason) });
      continue;
    }
    const notes = [];
    if (isAdhoc && !price.warnings.includes('adhoc_overridden')) {
      const ts = adhocTimestamp(ctx.adhocEntries);
      if (ts) notes.push(`cena zgłoszona do EIPA ${formatDate(ts)}`);
    }
    for (const code of price.warnings) notes.push(warningText(code));
    if (price.warnings.includes('adhoc_literal_uninterpreted')) {
      for (const text of uninterpretedLiterals(ctx.adhocEntries)) notes.push(`Dopisek w EIPA: ${text}`);
    }
    const freshness = entry.freshness;
    if (freshness && FRESHNESS_TEXT[freshness.status]) {
      notes.push(`${FRESHNESS_TEXT[freshness.status]} (weryfikacja ${formatDate(freshness.verified_at)})`);
    }
    const promoUntil = tariff?.valid_to ? formatDate(tariff.valid_to) : null;
    const asterisk = price.reason === REASONS.ADHOC_TIME_FEE_UNINTERPRETED;
    rows.push({
      tariffId: entry.tariff_id,
      title,
      subtitle,
      mine: entry.mine,
      isAdhoc,
      perKwh: formatPerKwh(price),
      fees: feeTexts(price),
      cost: formatEntryCost(entry),
      costValue: entryCostValue(entry),
      asterisk,
      asteriskTexts: asterisk ? uninterpretedFeeTexts(ctx.adhocEntries, price) : [],
      notes,
      grey: freshness?.status === 'outdated',
      freshness: freshness?.status ?? null,
      verifiedAt: freshness?.verified_at ?? null,
      promoUntil,
      sourceUrl: safeHttpsUrl(tariff?.source_url),
    });
  }
  return { rows, unavailable };
}

// ---------------------------------------------------------------------------
// Break-even (PLAN §5: on the point and for the network median)
// ---------------------------------------------------------------------------

function breakEvenText(value) {
  if (value === undefined) return null;
  if (value === null) return 'nie opłaca się (nie taniej niż ad hoc)';
  return `od ${formatKwhPerMonth(value)}`;
}

/**
 * Break-even of every subscription/membership with a monthly fee that is
 * available on this point and current, against ad hoc:
 * {rows: [{tariffId, title, provider, monthlyFee, mine, grey, atPoint, atNetwork,
 *   atPointText, atNetworkText}], adhocAvailable, median}.
 * atPoint undefined = no unambiguous ad hoc price on the point; atNetwork
 * undefined = no median for the network. null = never pays off.
 */
export function breakEvenRows(pointCtx, current, adhocPrices, tariffs, ctx) {
  const { engine, connector, networkStats, userTariffIds } = ctx;
  const mine = new Set(userTariffIds ?? []);
  const opts = { ...engine, connector };
  const adhoc = priceForPoint(pointCtx, current, adhocPrices, ADHOC_TARIFF_ID, opts);
  const adhocAvailable = adhoc.available && adhoc.per_kwh != null;
  const stat = pointCtx.network_id != null ? networkStats?.networks?.[pointCtx.network_id]?.[current] : null;
  const median = typeof stat?.median_per_kwh === 'number' ? stat.median_per_kwh : null;
  const rows = [];
  for (const tariff of tariffs ?? []) {
    if ((tariff.kind !== 'subscription' && tariff.kind !== 'membership') || !(tariff.monthly_fee > 0)) continue;
    const price = priceForPoint(pointCtx, current, adhocPrices, tariff, opts);
    if (!price.available) continue;
    const atPoint = adhocAvailable
      ? breakEvenKwhPerMonth(tariff, ADHOC_TARIFF_ID, { ...opts, point: pointCtx, current, adhocPrices })
      : undefined;
    const atNetwork = median != null
      ? breakEvenKwhPerMonth(tariff, ADHOC_TARIFF_ID, {
        ...engine, network_median: { network_id: pointCtx.network_id, current, median_per_kwh: median },
      })
      : undefined;
    rows.push({
      tariffId: tariff.id,
      title: tariff.name,
      provider: tariff.provider,
      monthlyFee: formatPln(tariff.monthly_fee),
      mine: mine.has(tariff.id),
      atPoint,
      atNetwork,
      atPointText: breakEvenText(atPoint) ?? 'brak jednoznacznej ceny ad hoc do porównania',
      atNetworkText: breakEvenText(atNetwork) ?? 'brak mediany cen ad hoc dla tej sieci',
    });
  }
  rows.sort((a, b) => (b.mine - a.mine) || ((a.atPoint ?? Infinity) - (b.atPoint ?? Infinity)));
  return { rows, adhocAvailable, median };
}

// ---------------------------------------------------------------------------
// "O danych"
// ---------------------------------------------------------------------------

const ABOUT_WARNING_CODES = new Set(['points_without_connectors', 'suspended_stations']);

/**
 * Data notes from quality.json for the "O danych" section: skipped points
 * without connectors (e.g. Tesla, D-028 — open question) and suspended
 * stations. Returns {skippedPoints, messages[], forcePublish, ok}.
 */
export function qualityNotes(quality) {
  const skipped = quality?.filtered?.points_without_electric_connector;
  const messages = (quality?.warnings ?? [])
    .filter((w) => w && ABOUT_WARNING_CODES.has(w.code) && typeof w.message === 'string')
    .map((w) => w.message);
  return {
    skippedPoints: Number.isInteger(skipped) ? skipped : null,
    messages,
    forcePublish: quality?.force_publish === true,
    ok: quality?.ok !== false,
  };
}
