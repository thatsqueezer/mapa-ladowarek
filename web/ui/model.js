/**
 * UI data logic independent of the DOM and of Leaflet: station index,
 * statuses, filters, "najtaniej w okolicy", price-table rows, break-even rows,
 * data freshness. Tested in Node (web/tests/ui-*.test.js).
 *
 * Values from the data files are returned as plain strings; the DOM layer
 * (app.js, ui/dom.js) renders them with textContent only.
 */

import {
  ADHOC_TARIFF_ID, REASONS, WARNINGS, breakEvenKwhPerMonth, defaultConnector, pointContext, priceForPoint, rankTariffs,
} from '../pricing.js';
import {
  entryCostValue, formatAgo, formatAmount, formatDate, formatDateTime, formatEntryCost, formatKw, formatKwhPerMonth, formatPerKwh,
  formatPln, plural,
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

/** Fallback texts of the station panel heading. */
export const NO_OPERATOR_TEXT = 'Inny operator';
export const NO_NAME_TEXT = 'Lokalizacja bez nazwy';

function nonEmpty(value) {
  return typeof value === 'string' && value.trim() !== '' ? value.trim() : null;
}

/**
 * Station panel heading: {title, subtitle}. title = network name
 * (networks.json, by network_id), else the operator name from the data, else
 * "Inny operator"; subtitle = location name.
 */
export function stationHeading(props, networksById) {
  const title = networkName(props?.network_id, networksById) ?? nonEmpty(props?.operator_name) ?? NO_OPERATOR_TEXT;
  return { title, subtitle: nonEmpty(props?.name) ?? NO_NAME_TEXT };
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

/** Short status words for the panel (without the "status" prefix of STATUS_TEXT.unknown). */
const STATUS_WORD = Object.freeze({ free: 'wolny', occupied: 'zajęty', out_of_service: 'nieczynny', unknown: 'nieznany' });

/**
 * Status line of a point for the panel (P12): no "Status: status nieznany"
 * tautology and an honest age of the data:
 * "Status: wolny (25 min temu)", "Status: nieznany · ostatnio nieczynny, 13 h temu",
 * "Status: nieznany (EIPA nie podaje statusu tego punktu)".
 * Returns {status, text, ts}.
 */
export function pointStatusLine(dyn, nowMs, maxAgeMin) {
  const st = describePointStatus(dyn, nowMs, maxAgeMin);
  if (st.status !== 'unknown') {
    const ago = formatAgo(dyn.status_ts, nowMs);
    return { status: st.status, text: `Status: ${STATUS_WORD[st.status]}${ago ? ` (${ago})` : ''}`, ts: dyn.status_ts };
  }
  if (st.last) {
    const ago = formatAgo(st.last.ts, nowMs);
    return {
      status: 'unknown',
      text: `Status: nieznany · ostatnio ${STATUS_WORD[st.last.status]}${ago ? `, ${ago}` : ''} (${formatDateTime(st.last.ts)})`,
      ts: st.last.ts,
    };
  }
  const text = dyn && dyn.status_ts != null
    ? `Status: nieznany (ostatnia informacja z EIPA: ${formatAgo(dyn.status_ts, nowMs) ?? 'brak daty'})`
    : 'Status: nieznany (EIPA nie podaje statusu tego punktu)';
  return { status: 'unknown', text, ts: dyn?.status_ts ?? null };
}

/**
 * Point selected by default in the station panel (P12): a point that may work
 * is preferred over one whose (current or last known) status is "nieczynny":
 * free > unknown > occupied > unknown but last known out of service > out of
 * service; ties keep the data order. null for no points.
 */
export function defaultPointId(points, dynamicPoints, nowMs, maxAgeMin) {
  let best = null;
  let bestRank = Infinity;
  for (const point of points ?? []) {
    const st = describePointStatus(dynamicPoints?.[String(point.id)], nowMs, maxAgeMin);
    let rank;
    if (st.status === 'free') rank = 0;
    else if (st.status === 'occupied') rank = 2;
    else if (st.status === 'out_of_service') rank = 4;
    else rank = st.last?.status === 'out_of_service' ? 3 : 1;
    if (rank < bestRank) {
      best = point.id;
      bestRank = rank;
    }
  }
  return best;
}

/**
 * Freshness of statuses on the map (P12): {total, unknown, unknownShare,
 * newestTs} over all points of dynamic.json. newestTs = newest status_ts (the
 * moment statuses were measured, not the file time).
 */
export function statusOverview(dynamicPoints, nowMs, maxAgeMin) {
  let total = 0;
  let unknown = 0;
  let newest = null;
  let newestMs = -Infinity;
  for (const dyn of Object.values(dynamicPoints ?? {})) {
    total += 1;
    if (pointStatus(dyn, nowMs, maxAgeMin) === 'unknown') unknown += 1;
    const ms = dyn?.status_ts != null ? Date.parse(dyn.status_ts) : NaN;
    if (Number.isFinite(ms) && ms > newestMs) {
      newestMs = ms;
      newest = dyn.status_ts;
    }
  }
  return { total, unknown, unknownShare: total ? unknown / total : 1, newestTs: newest };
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

/** Default filters (no filter active). */
export const DEFAULT_FILTERS = Object.freeze({ ac: true, dc: true, minPowerKw: 0, network: 'all' });

/**
 * Number of active filters for the "Filtry (N)" label (P17): one current
 * switched off, minimum power, network.
 */
export function activeFilterCount(filters) {
  if (!filters) return 0;
  let n = 0;
  if (filters.ac !== filters.dc) n += 1;
  if (filters.minPowerKw > 0) n += 1;
  if ((filters.network ?? 'all') !== 'all') n += 1;
  return n;
}

/**
 * AC/DC checkbox change that never leaves both currents off (P17): returns
 * {filters, blocked}; blocked = true when the change was refused.
 */
export function toggleCurrentFilter(filters, key, checked) {
  const next = { ...filters, [key]: checked };
  if (!next.ac && !next.dc) return { filters: { ...filters }, blocked: true };
  return { filters: next, blocked: false };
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

/**
 * Whether "Najtaniej w okolicy" should search around the map centre now:
 * not on a country-wide view (zoom below `minZoom`) unless the user asked
 * explicitly or shared the location — the first opening shows an
 * instruction instead of a misleading "Brak wyników" for the middle of Poland (P18).
 */
export function nearbyShouldSearch({ zoom, minZoom, hasGeo, explicit }) {
  return Boolean(hasGeo || explicit || zoom >= minZoom);
}

/**
 * Second line of a nearby result (P18): network (or operator), current and
 * power of the point, status and distance — "Power Dot · DC 50 kW · wolny · 21 km".
 */
export function nearbyResultInfo(item, current, networksById, dynamicPoints, nowMs, maxAgeMin) {
  const props = item.record.props;
  const network = networkName(props.network_id, networksById) ?? nonEmpty(props.operator_name) ?? NO_OPERATOR_TEXT;
  const power = item.point.max_power_kw?.[current] ?? defaultConnector(item.point, current)?.power_kw;
  const status = pointStatus(dynamicPoints?.[String(item.point.id)], nowMs, maxAgeMin);
  const parts = [network, `${current} ${formatKw(power)}`, STATUS_TEXT[status]];
  return parts.join(' · ');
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

/** Currents of a point in AC, DC order with their max power: [{current, label: "DC 150 kW"}]. */
export function currentOptions(point) {
  return CURRENTS.filter((c) => (point?.currents ?? []).includes(c))
    .map((c) => ({ current: c, label: `${c} ${formatKw(point.max_power_kw?.[c] ?? defaultConnector(point, c)?.power_kw)}` }));
}

/** Short description of a point for a selector: "AC 22 kW · DC 150 kW — wolny". */
export function pointLabel(point, statusText) {
  const parts = currentOptions(point).map((o) => o.label);
  return `${parts.join(' · ')}${statusText ? ` — ${statusText}` : ''}`;
}

/**
 * How the station panel lets the user pick a point: "none" (0–1 points),
 * "radio" (a list of radio buttons) or "select" (from `selectFrom` points
 * on, a long radio list would push the prices off the screen).
 */
export function pointChoiceMode(count, selectFrom) {
  if (!(count > 1)) return 'none';
  return count >= selectFrom ? 'select' : 'radio';
}

/**
 * Choices for the point selector: [{id, label, status}], label e.g.
 * "Punkt 1: AC 43 kW · DC 150 kW — wolny", status for the coloured dot.
 */
export function pointChoices(points, dynamicPoints, nowMs, maxAgeMin) {
  return (points ?? []).map((point, i) => {
    const st = describePointStatus(dynamicPoints?.[String(point.id)], nowMs, maxAgeMin);
    return { id: point.id, label: `Punkt ${i + 1}: ${pointLabel(point, st.text)}`, status: st.status };
  });
}

/**
 * Current whose prices the panel shows for a point: the one the user chose
 * last (`preferred`, from the preferences) when the point has it, else DC,
 * else the point's only current; null for a point without currents.
 */
export function defaultCurrent(pointCurrents, preferred) {
  const currents = CURRENTS.filter((c) => (pointCurrents ?? []).includes(c));
  if (preferred && currents.includes(preferred)) return preferred;
  if (currents.includes('DC')) return 'DC';
  return currents[0] ?? null;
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

/** Days since an ISO instant (adhoc `ts`), or null. */
function ageDays(iso, nowMs) {
  const ms = typeof iso === 'string' ? Date.parse(iso) : NaN;
  if (!Number.isFinite(ms) || !Number.isFinite(nowMs)) return null;
  return (nowMs - ms) / 86400000;
}

/** Default age (days) from which an EIPA ad hoc price gets the "old price" note (UX-R1, P13). */
export const ADHOC_OLD_DAYS = 180;

/**
 * Rows for the price table from rankTariffs entries.
 * ctx: {tariffsById, adhocEntries, nowMs?, adhocOldDays?}
 * Returns {rows, unavailable}. Row fields are display strings/flags:
 * {tariffId, kind, title, subtitle, mine, isAdhoc, perKwh, fees[], cost, costValue,
 *  asterisk, asteriskTexts[], notes[], grey, freshness, promoUntil, sourceUrl,
 *  monthlyFee, monthlyFeeText, suspect, rankable}.
 *
 * - The EIPA date of an ad hoc price is a note only when the price is older
 *   than `adhocOldDays` (default 180) — a note on every price is noise (P13).
 *   Without `nowMs` the note is always added (behaviour before UX-R1).
 * - A suspect ad hoc price (warning `adhoc_suspect`, e.g. 0,00 zł) gets
 *   `suspect: true` and cost "—": the number must not look like a real cost (P14).
 * - `monthlyFee` (number, 0 without a fee) and `monthlyFeeText`
 *   ("+ 79,99 zł/mies.") let the UI show the fee next to the session cost (P10).
 */
export function buildPriceRows(ranked, ctx) {
  const rows = [];
  const unavailable = [];
  const oldDays = ctx.adhocOldDays ?? ADHOC_OLD_DAYS;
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
      unavailable.push({
        tariffId: entry.tariff_id, title, subtitle, mine: entry.mine && !isAdhoc, reason: reasonText(price.reason), reasonCode: price.reason,
      });
      continue;
    }
    const notes = [];
    if (isAdhoc && !price.warnings.includes('adhoc_overridden')) {
      const ts = adhocTimestamp(ctx.adhocEntries);
      const age = ctx.nowMs == null ? null : ageDays(ts, ctx.nowMs);
      if (ts && (ctx.nowMs == null || (age != null && age > oldDays))) {
        notes.push(age == null
          ? `cena zgłoszona do EIPA ${formatDate(ts)}`
          : `cena zgłoszona do EIPA ${formatDate(ts)} (${formatAgeDays(age)} temu) — może być nieaktualna`);
      }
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
    const suspect = price.warnings.includes(WARNINGS.ADHOC_SUSPECT);
    const monthlyFee = tariff?.monthly_fee > 0 ? tariff.monthly_fee : 0;
    rows.push({
      tariffId: entry.tariff_id,
      kind: isAdhoc ? ADHOC_TARIFF_ID : (tariff?.kind ?? entry.kind ?? null),
      title,
      subtitle,
      mine: entry.mine,
      isAdhoc,
      perKwh: formatPerKwh(price),
      fees: feeTexts(price),
      cost: suspect ? '—' : formatEntryCost(entry),
      costValue: entryCostValue(entry),
      asterisk,
      asteriskTexts: asterisk ? uninterpretedFeeTexts(ctx.adhocEntries, price) : [],
      notes,
      grey: freshness?.status === 'outdated',
      freshness: freshness?.status ?? null,
      verifiedAt: freshness?.verified_at ?? null,
      promoUntil,
      sourceUrl: safeHttpsUrl(tariff?.source_url),
      monthlyFee,
      monthlyFeeText: monthlyFee > 0 ? `+ ${formatPln(monthlyFee)}/mies.` : null,
      suspect,
      rankable: entry.rankable !== false && !suspect,
    });
  }
  return { rows, unavailable };
}

/** "16 dni", "9 mies.", "2 lata" — rough age for notes. */
export function formatAgeDays(days) {
  const d = Math.max(0, Math.floor(days));
  if (d < 60) return `${d} ${plural(d, 'dzień', 'dni', 'dni')}`;
  const months = Math.floor(d / 30.44);
  if (months < 24) return `${months} mies.`;
  const years = Math.floor(d / 365.25);
  return `${years} ${plural(years, 'rok', 'lata', 'lat')}`;
}

function rowOrder(a, b) {
  const group = (r) => (r.grey ? 2 : r.suspect || r.costValue == null ? 1 : 0);
  return group(a) - group(b) || (a.costValue ?? Infinity) - (b.costValue ?? Infinity);
}

/**
 * Price table in two sections (P02, P10):
 * - `mine`: the user's tariffs and ad hoc (always available without a contract),
 *   cheapest session first; suspect and outdated prices last;
 * - `others`: tariffs the user does not have — first those without a monthly
 *   fee (cheapest first), then the ones that need a subscription (cheapest
 *   session first), so a subscription never looks "cheapest" by its session
 *   cost alone; each keeps `monthlyFeeText`.
 */
export function splitPriceRows(rows) {
  const mine = rows.filter((r) => r.mine).sort(rowOrder);
  const others = rows.filter((r) => !r.mine)
    .sort((a, b) => (a.monthlyFee > 0) - (b.monthlyFee > 0) || rowOrder(a, b));
  return { mine, others };
}

/**
 * Answer card of the station panel ("najpierw odpowiedź", P01/P02/P10).
 * rows/unavailable: buildPriceRows; options: {hasPackages, breakEven(tariffId,
 * baselineTariffId) → kWh/month | null | undefined}.
 * Returns {hasPackages, best, adhoc, alternative, myUnavailable[]}:
 * - best: cheapest rankable row among mine (ad hoc included), suspect prices
 *   never win; null when nothing has a price;
 * - adhoc: the ad hoc row (also when suspect — the card says "niepewna"), or null;
 * - alternative: a cheaper option the user does not have:
 *   {row, monthlyFee, breakEvenKwh}. A tariff without a monthly fee
 *   (cheapest) wins; otherwise the subscription that pays off at the lowest
 *   monthly energy against `best` (subscriptions that never pay off are skipped);
 * - myUnavailable: the user's tariffs that do not work here (P11), except
 *   tariffs not valid today (expired promotions are selected with their plan).
 */
export function stationAnswer(rows, unavailable, options = {}) {
  const usable = (r) => r.rankable && !r.suspect && r.costValue != null;
  const mine = rows.filter((r) => r.mine && usable(r)).sort(rowOrder);
  const best = mine[0] ?? null;
  const adhoc = rows.find((r) => r.isAdhoc) ?? null;
  let alternative = null;
  if (best) {
    const cheaper = rows.filter((r) => !r.mine && usable(r) && r.costValue < best.costValue - 0.005);
    const free = cheaper.filter((r) => !(r.monthlyFee > 0)).sort(rowOrder)[0];
    if (free) {
      alternative = { row: free, monthlyFee: 0, breakEvenKwh: null };
    } else {
      let bestSub = null;
      for (const row of cheaper) {
        const kwh = options.breakEven ? options.breakEven(row.tariffId, best.tariffId) : undefined;
        if (kwh == null) continue;
        if (bestSub == null || kwh < bestSub.breakEvenKwh) bestSub = { row, monthlyFee: row.monthlyFee, breakEvenKwh: kwh };
      }
      alternative = bestSub;
    }
  }
  return {
    hasPackages: Boolean(options.hasPackages),
    best,
    adhoc,
    alternative,
    // A promotion that is not valid today is not "my tariff does not work here" (it is applied by date).
    myUnavailable: (unavailable ?? []).filter((u) => u.mine && u.reasonCode !== REASONS.TARIFF_NOT_VALID)
      .map((u) => ({ title: u.title, reason: u.reason })),
  };
}

/**
 * Texts of the answer card (plain strings, rendered with textContent):
 * {headline, value, lines[{label, text, kind}], prompt}
 * kind: "adhoc" | "alternative" | "unavailable".
 */
export function answerTexts(answer, kwh) {
  const kwhText = `${kwh}\u00a0kWh`;
  const costLine = (row) => `${row.cost}${row.asterisk ? '*' : ''} za ${kwhText} (${row.perKwh})`;
  const out = { headline: null, value: null, lines: [], prompt: null };
  const { best, adhoc, alternative } = answer;
  if (!answer.hasPackages) {
    out.prompt = 'Wybierz swoje pakiety, aby zobaczyć Twoją cenę.';
  }
  if (best && answer.hasPackages && !best.isAdhoc) {
    out.headline = `Najtaniej z Twoimi pakietami: ${best.title}`;
    out.value = costLine(best);
  } else if (best && best.isAdhoc) {
    out.headline = answer.hasPackages ? 'Najtaniej: bez umowy (ad hoc) — Twoje pakiety nie dają tu niższej ceny' : 'Bez pakietów (ad hoc)';
    out.value = costLine(best);
  } else if (!best) {
    out.headline = 'Brak wiarygodnej ceny dla tego punktu i prądu';
  }
  const adhocShownAsBest = best && best.isAdhoc;
  if (!adhocShownAsBest) {
    let text;
    if (!adhoc) text = 'brak ceny w EIPA';
    else if (adhoc.suspect) text = `${adhoc.perKwh} — cena niepewna, sprawdź u operatora`;
    else text = costLine(adhoc);
    out.lines.push({ label: 'Bez pakietów (ad hoc):', text, kind: 'adhoc' });
  }
  if (alternative) {
    const row = alternative.row;
    if (alternative.monthlyFee > 0) {
      out.lines.push({
        label: `Taniej z abonamentem ${row.title} (${formatPln(alternative.monthlyFee)}/mies.):`,
        text: `${costLine(row)}; opłaca się od ${formatKwhPerMonth(alternative.breakEvenKwh)}`,
        kind: 'alternative',
      });
    } else {
      out.lines.push({ label: `Taniej z aplikacją ${row.title}:`, text: costLine(row), kind: 'alternative' });
    }
  }
  for (const u of answer.myUnavailable) {
    out.lines.push({ label: `Twoja taryfa ${u.title} tu nie działa:`, text: u.reason, kind: 'unavailable' });
  }
  return out;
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
 * Network-wide ad hoc price the "network" break-even compares against:
 * - {source: "network_tariff", perKwh, ruleId} when an `adhoc_override`
 *   tariff (e.g. the Power Dot price list) has a rule for this network,
 *   current and connector — the map shows that price as ad hoc, so the
 *   EIPA median (often years old) would be misleading;
 * - {source: "eipa_median", perKwh} — median ad hoc price from
 *   network_stats.json;
 * - null — no network or no median.
 * The override is checked on a virtual own station of the network (no pool:
 * a network-wide price, not a pool-specific one), with the point's connector.
 */
export function networkBaseline(pointCtx, current, connector, networkStats, engine) {
  const networkId = pointCtx?.network_id ?? null;
  if (networkId == null) return null;
  const listed = priceForPoint(virtualStation(networkId, current, connector), current, [], ADHOC_TARIFF_ID,
    { ...engine, connector: connector ?? null });
  if (listed.available && listed.per_kwh != null && listed.warnings.includes(WARNINGS.ADHOC_OVERRIDDEN)) {
    return { source: 'network_tariff', perKwh: listed.per_kwh, ruleId: listed.rule_id };
  }
  const median = networkStats?.networks?.[networkId]?.[current]?.median_per_kwh;
  return typeof median === 'number' ? { source: 'eipa_median', perKwh: median } : null;
}

function virtualStation(networkId, current, connector) {
  return {
    virtual: true, network_id: networkId, operator_id: null, pool_id: null, currents: [current],
    connectors: connector ? [connector] : [],
  };
}

/** Label of the network break-even line, e.g. "Cennik sieci (ad hoc 2,47 zł/kWh)". */
export function networkBaselineLabel(baseline) {
  if (baseline == null) return 'Mediana sieci';
  const price = formatPerKwh({ available: true, per_kwh: baseline.perKwh });
  return baseline.source === 'network_tariff'
    ? `Cennik sieci (ad hoc ${price})`
    : `Mediana sieci (ad hoc z EIPA ${price})`;
}

/**
 * Break-even of every subscription/membership with a monthly fee that is
 * available on this point and current, against ad hoc:
 * {rows: [{tariffId, title, provider, monthlyFee, mine, atPoint, atNetwork,
 *   atPointText, atNetworkText}], adhocAvailable, median, network, networkLabel}.
 * atPoint undefined = no unambiguous ad hoc price on the point; atNetwork
 * undefined = no network baseline (networkBaseline). null = never pays off.
 * median = EIPA median from network_stats.json (or null); network = the
 * baseline actually used (network price list or EIPA median).
 */
export function breakEvenRows(pointCtx, current, adhocPrices, tariffs, ctx) {
  const { engine, connector, networkStats, userTariffIds } = ctx;
  const mine = new Set(userTariffIds ?? []);
  const opts = { ...engine, connector };
  const adhoc = priceForPoint(pointCtx, current, adhocPrices, ADHOC_TARIFF_ID, opts);
  const adhocAvailable = adhoc.available && adhoc.per_kwh != null;
  const stat = pointCtx.network_id != null ? networkStats?.networks?.[pointCtx.network_id]?.[current] : null;
  const median = typeof stat?.median_per_kwh === 'number' ? stat.median_per_kwh : null;
  const network = networkBaseline(pointCtx, current, connector, networkStats, engine);
  let networkContext = null;
  if (network?.source === 'network_tariff') {
    networkContext = {
      ...engine, point: virtualStation(pointCtx.network_id, current, connector), current, connector: connector ?? null, adhocPrices: [],
    };
  } else if (network) {
    networkContext = { ...engine, network_median: { network_id: pointCtx.network_id, current, median_per_kwh: network.perKwh } };
  }
  const rows = [];
  for (const tariff of tariffs ?? []) {
    if ((tariff.kind !== 'subscription' && tariff.kind !== 'membership') || !(tariff.monthly_fee > 0)) continue;
    const price = priceForPoint(pointCtx, current, adhocPrices, tariff, opts);
    if (!price.available) continue;
    const atPoint = adhocAvailable
      ? breakEvenKwhPerMonth(tariff, ADHOC_TARIFF_ID, { ...opts, point: pointCtx, current, adhocPrices })
      : undefined;
    const atNetwork = networkContext ? breakEvenKwhPerMonth(tariff, ADHOC_TARIFF_ID, networkContext) : undefined;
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
      // One line when the point and the network give the same rounded result (P08).
      sameAsNetwork: atPoint !== undefined && atNetwork !== undefined && breakEvenText(atPoint) === breakEvenText(atNetwork),
    });
  }
  rows.sort((a, b) => (b.mine - a.mine) || ((a.atPoint ?? Infinity) - (b.atPoint ?? Infinity)));
  return { rows, adhocAvailable, median, network, networkLabel: networkBaselineLabel(network) };
}

// ---------------------------------------------------------------------------
// "Moje pakiety": plans grouped by provider, promotions as sub-items (P16)
// ---------------------------------------------------------------------------

/**
 * Base plan of a promotional variant, from the data only: a tariff with
 * `valid_to` whose id is "<id of another tariff of the same provider>-…"
 * (e.g. greenway-plus-promo-15 → greenway-plus). Longest matching id wins.
 * Returns the base tariff or null.
 */
export function promoBase(tariff, tariffs) {
  if (!tariff?.valid_to) return null;
  let base = null;
  for (const other of tariffs ?? []) {
    if (other === tariff || other.id === tariff.id || other.provider !== tariff.provider || other.valid_to) continue;
    if (other.kind === 'adhoc_override') continue;
    if (tariff.id.startsWith(`${other.id}-`) && (base == null || other.id.length > base.id.length)) base = other;
  }
  return base;
}

/**
 * Groups for "Moje pakiety": [{provider, verifiedAt (shared date or null),
 * plans: [{tariff, variants: [tariff]}]}], in data order, without
 * `adhoc_override`. A promotion becomes a variant of its plan (promoBase),
 * not a separate choice; a promotion without a base plan stays a plan.
 */
export function packageGroups(tariffs) {
  const list = (tariffs ?? []).filter((t) => t.kind !== 'adhoc_override');
  const groups = new Map();
  const plans = new Map();
  for (const tariff of list) {
    if (promoBase(tariff, list)) continue;
    if (!groups.has(tariff.provider)) groups.set(tariff.provider, { provider: tariff.provider, plans: [], verifiedAt: null });
    const plan = { tariff, variants: [] };
    plans.set(tariff.id, plan);
    groups.get(tariff.provider).plans.push(plan);
  }
  for (const tariff of list) {
    const base = promoBase(tariff, list);
    if (base && plans.has(base.id)) plans.get(base.id).variants.push(tariff);
  }
  for (const group of groups.values()) {
    const dates = new Set(group.plans.flatMap((p) => [p.tariff, ...p.variants]).map((t) => t.verified_at));
    group.verifiedAt = dates.size === 1 ? [...dates][0] ?? null : null;
  }
  return [...groups.values()];
}

/** Ids of a plan and its promotional variants. */
export function planIds(plan) {
  return [plan.tariff.id, ...plan.variants.map((t) => t.id)];
}

/** Whether a plan counts as selected (the plan or any of its variants is in `ids`). */
export function planSelected(plan, ids) {
  const set = new Set(ids ?? []);
  return planIds(plan).some((id) => set.has(id));
}

/** Select or unselect a plan together with its promotions; returns new ids (order kept). */
export function setPlanSelected(ids, plan, selected) {
  const remove = new Set(planIds(plan));
  const out = (ids ?? []).filter((id) => !remove.has(id));
  return selected ? [...out, ...planIds(plan)] : out;
}

/**
 * Normalise stored tariff ids: a selected plan always brings its promotions
 * (they are applied automatically by date — the engine skips expired ones),
 * and a promotion selected alone (older preferences) brings its plan.
 */
export function expandPlanSelection(ids, tariffs) {
  let out = [...new Set(ids ?? [])];
  for (const group of packageGroups(tariffs)) {
    for (const plan of group.plans) {
      if (planSelected(plan, out)) out = setPlanSelected(out, plan, true);
    }
  }
  return out;
}

/** Number of selected plans (promotions not counted separately) — "Moje pakiety · N". */
export function selectedPlanCount(ids, tariffs) {
  let n = 0;
  for (const group of packageGroups(tariffs)) for (const plan of group.plans) if (planSelected(plan, ids)) n += 1;
  return n;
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
