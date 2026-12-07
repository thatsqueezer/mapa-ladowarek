/**
 * Display formatting (Polish locale). Pure functions, no DOM — tested in Node.
 *
 * The pricing engine returns full precision; rounding happens only here
 * (roundPln from pricing.js, PLAN §5).
 */

import { roundPln, TIME_ZONE } from '../pricing.js';

const NBSP = ' ';

const numberFormats = new Map();

function numberFormat(minDigits, maxDigits) {
  const key = `${minDigits}:${maxDigits}`;
  let fmt = numberFormats.get(key);
  if (!fmt) {
    fmt = new Intl.NumberFormat('pl-PL', { minimumFractionDigits: minDigits, maximumFractionDigits: maxDigits });
    numberFormats.set(key, fmt);
  }
  return fmt;
}

function isNumber(value) {
  return typeof value === 'number' && Number.isFinite(value);
}

/** Number with a decimal comma, e.g. formatNumber(7.4, 0, 1) → "7,4". */
export function formatNumber(value, minDigits = 0, maxDigits = 2) {
  if (!isNumber(value)) return '–';
  return numberFormat(minDigits, maxDigits).format(value);
}

/** Amount in PLN, 2 decimal places: 2.4 → "2,40 zł". */
export function formatPln(value) {
  if (!isNumber(value)) return '–';
  return `${numberFormat(2, 2).format(roundPln(value))}${NBSP}zł`;
}

/** Plain amount without the unit: 2.4 → "2,40". */
export function formatAmount(value) {
  if (!isNumber(value)) return '–';
  return numberFormat(2, 2).format(roundPln(value));
}

/** Energy price of a priceForPoint result: "2,40 zł/kWh" or "2,15–2,72 zł/kWh". */
export function formatPerKwh(price) {
  if (!price || !price.available) return '–';
  if (isNumber(price.per_kwh)) return `${formatAmount(price.per_kwh)}${NBSP}zł/kWh`;
  if (price.per_kwh_range) {
    return `${formatAmount(price.per_kwh_range.min)}–${formatAmount(price.per_kwh_range.max)}${NBSP}zł/kWh`;
  }
  return '–';
}

/** Session cost of a rankTariffs entry: "45,00 zł", "45,00–50,00 zł" or "–". */
export function formatEntryCost(entry) {
  if (!entry) return '–';
  if (isNumber(entry.cost)) return formatPln(entry.cost);
  if (entry.cost_range && isNumber(entry.cost_range.min) && isNumber(entry.cost_range.max)) {
    return `${formatAmount(entry.cost_range.min)}–${formatAmount(entry.cost_range.max)}${NBSP}zł`;
  }
  return '–';
}

/** Comparable value of a rankTariffs entry (cost, lower end of a range), or null. */
export function entryCostValue(entry) {
  if (!entry) return null;
  if (isNumber(entry.cost)) return entry.cost;
  if (entry.cost_range && isNumber(entry.cost_range.min)) return entry.cost_range.min;
  return null;
}

/** Power: 150 → "150 kW", 7.4 → "7,4 kW". */
export function formatKw(value) {
  if (!isNumber(value)) return '–';
  return `${formatNumber(value, 0, 1)}${NBSP}kW`;
}

/** Distance: 0.42 → "420 m", 3.456 → "3,5 km". */
export function formatDistanceKm(km) {
  if (!isNumber(km)) return '–';
  if (km < 1) return `${Math.round(km * 1000 / 10) * 10}${NBSP}m`;
  return `${formatNumber(km, 0, 1)}${NBSP}km`;
}

/** Charging time: 25.3 → "ok. 26 min", 65 → "ok. 1 h 5 min". */
export function formatMinutes(minutes) {
  if (!isNumber(minutes) || minutes < 0) return '–';
  const total = Math.ceil(minutes - 1e-9);
  if (total < 60) return `ok.${NBSP}${total}${NBSP}min`;
  const h = Math.floor(total / 60);
  const m = total % 60;
  return m === 0 ? `ok.${NBSP}${h}${NBSP}h` : `ok.${NBSP}${h}${NBSP}h ${m}${NBSP}min`;
}

/** Break-even energy, rounded up to whole kWh: 51.2 → "52 kWh/mies.". */
export function formatKwhPerMonth(kwh) {
  if (!isNumber(kwh)) return '–';
  return `${formatNumber(Math.max(0, Math.ceil(kwh - 1e-9)), 0, 0)}${NBSP}kWh/mies.`;
}

const dateTimeFormat = new Intl.DateTimeFormat('pl-PL', {
  timeZone: TIME_ZONE, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
});
const dateOnlyFormat = new Intl.DateTimeFormat('pl-PL', {
  timeZone: TIME_ZONE, day: '2-digit', month: '2-digit', year: 'numeric',
});

const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

/** ISO instant → "06.12.2026, 10:50" (Europe/Warsaw); invalid → "–". */
export function formatDateTime(iso) {
  const ms = typeof iso === 'string' ? Date.parse(iso) : NaN;
  if (!Number.isFinite(ms)) return '–';
  return dateTimeFormat.format(ms);
}

/** "2027-01-10" → "10.01.2027"; an ISO instant → its Warsaw date; invalid → "–". */
export function formatDate(value) {
  if (typeof value !== 'string') return '–';
  const match = DATE_RE.exec(value);
  if (match) return `${match[3]}.${match[2]}.${match[1]}`;
  const ms = Date.parse(value);
  return Number.isFinite(ms) ? dateOnlyFormat.format(ms) : '–';
}

/** Age in hours between two instants (ms), or null. */
export function ageHours(isoOrMs, nowMs) {
  const ms = typeof isoOrMs === 'number' ? isoOrMs : Date.parse(isoOrMs);
  if (!Number.isFinite(ms) || !Number.isFinite(nowMs)) return null;
  return (nowMs - ms) / 3600000;
}

/**
 * Relative age for status texts: "przed chwilą", "25 min temu", "13 h temu",
 * "3 dni temu"; null for an invalid instant. Future instants count as "przed chwilą".
 */
export function formatAgo(isoOrMs, nowMs) {
  const hours = ageHours(isoOrMs, nowMs);
  if (hours == null) return null;
  const minutes = Math.floor(hours * 60);
  if (minutes < 1) return 'przed chwilą';
  if (minutes < 60) return `${minutes}${NBSP}min temu`;
  if (hours < 48) return `${Math.floor(hours)}${NBSP}h temu`;
  const days = Math.floor(hours / 24);
  return `${days}${NBSP}${plural(days, 'dzień', 'dni', 'dni')} temu`;
}

/** Polish plural: plural(5, 'punkt', 'punkty', 'punktów') → "punktów". */
export function plural(n, one, few, many) {
  if (n === 1) return one;
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 >= 2 && mod10 <= 4 && !(mod100 >= 12 && mod100 <= 14)) return few;
  return many;
}

const WEEKDAYS = ['pn', 'wt', 'śr', 'cz', 'pt', 'sb', 'nd'];

/**
 * Opening hours (stations.json opening_hours) as short text lines:
 * [] → ["brak danych"], all week 00:00–23:59/24:00 → ["całodobowo"],
 * otherwise one line per weekday with data ("pn 06:00–22:00").
 */
export function formatOpeningHours(hours) {
  if (!Array.isArray(hours) || hours.length === 0) return ['brak danych'];
  const byDay = new Map();
  for (const item of hours) {
    if (!item || !Number.isInteger(item.weekday) || item.weekday < 1 || item.weekday > 7) continue;
    const list = byDay.get(item.weekday) ?? [];
    list.push(`${item.from}–${item.to}`);
    byDay.set(item.weekday, list);
  }
  const allDay = (list) => list && list.length === 1 && /^00:00–(23:59|24:00)$/.test(list[0]);
  if ([1, 2, 3, 4, 5, 6, 7].every((d) => allDay(byDay.get(d)))) return ['całodobowo'];
  const lines = [];
  for (let d = 1; d <= 7; d += 1) {
    const list = byDay.get(d);
    lines.push(`${WEEKDAYS[d - 1]} ${list ? list.join(', ') : 'zamknięte / brak danych'}`);
  }
  return lines;
}
