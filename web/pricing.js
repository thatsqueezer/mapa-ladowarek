/**
 * Pricing engine (docs/PLAN.md §4.5, §4.6, §5).
 *
 * Pure ES module: no DOM, no network, no Date.now() — the current time is
 * always passed explicitly (`now`). No dependencies; time zone handling uses
 * the built-in Intl API (Europe/Warsaw, DST included).
 *
 * Semantics (reason/warning codes, fee order, session model, break-even
 * formulas) follow fixtures/pricing-cases.json → `conventions`; the executable
 * specification is tools/pricing_reference.py. All numbers are returned at
 * full precision — round only for display (roundPln).
 *
 * Public API:
 *   priceForPoint(point, current, adhocPrices, tariff, {now, interpretation, tariffsById, networksById, connector})
 *   sessionCost(priceResult, {kwh, minutes, start_local | start})
 *   breakEvenKwhPerMonth(subscription, baseline, priceContext)
 *   rankTariffs(point, current, adhocPrices, tariffs, {kwh, minutes, userTariffIds, now, ...})
 *   estimateMinutes, tariffFreshness, pointContext, roundPln
 */

export const ADHOC_TARIFF_ID = 'adhoc';
export const TIME_ZONE = 'Europe/Warsaw';
/** Default k factor for the minutes-from-kWh estimate (§5). */
export const K_DEFAULT = Object.freeze({ AC: 1.05, DC: 1.25 });
/** verified_at older than this many days ⇒ warning (§4.6). */
export const FRESHNESS_WARN_DAYS = 45;
/** verified_at older than this many days ⇒ grey price, not ranked (§4.6). */
export const FRESHNESS_EXCLUDE_DAYS = 90;

export const REASONS = Object.freeze({
  TARIFF_NOT_VALID: 'tariff_not_valid',
  NO_MATCHING_RULE: 'no_matching_rule',
  NO_ADHOC_PRICE: 'no_adhoc_price',
  BASE_TARIFF_UNAVAILABLE: 'base_tariff_unavailable',
  ADHOC_TIME_FEE_UNINTERPRETED: 'adhoc_time_fee_uninterpreted',
});

export const WARNINGS = Object.freeze({
  ADHOC_MULTIPLE_KWH_PRICES: 'adhoc_multiple_kwh_prices',
  ADHOC_SUSPECT: 'adhoc_suspect',
  ADHOC_LITERAL_UNINTERPRETED: 'adhoc_literal_uninterpreted',
  ADHOC_LITERAL_RULE_UNKNOWN: 'adhoc_literal_rule_unknown',
  ADHOC_UNKNOWN_UNIT: 'adhoc_unknown_unit',
  ADHOC_VARIANT_STRATEGY_APPLIED: 'adhoc_variant_strategy_applied',
  ADHOC_VARIANT_FEES_AMBIGUOUS: 'adhoc_variant_fees_ambiguous',
  ADHOC_OVERRIDDEN: 'adhoc_overridden',
  RULE_SPECIFICITY_TIE: 'rule_specificity_tie',
});

const R = REASONS;
const W = WARNINGS;
const EPS = 1e-9;
const MINUTE_MS = 60000;
const HOUR_MS = 3600000;
const DAY_MS = 86400000;

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------

/** Value by id from a Map or a plain object (own properties only). */
function lookup(collection, id) {
  if (collection == null || id == null) return undefined;
  if (collection instanceof Map) return collection.get(id);
  return Object.prototype.hasOwnProperty.call(collection, id) ? collection[id] : undefined;
}

function valuesOf(collection) {
  if (collection == null) return [];
  if (collection instanceof Map) return [...collection.values()];
  if (Array.isArray(collection)) return collection;
  return Object.values(collection);
}

function sortedUnique(list) {
  return [...new Set(list)].sort();
}

/** Round to 2 decimal places for display only (the engine never rounds). */
export function roundPln(value) {
  if (value == null || !Number.isFinite(value)) return value;
  const sign = value < 0 ? -1 : 1;
  return (sign * Math.round(Math.abs(value) * 100 + 1e-7)) / 100;
}

// ---------------------------------------------------------------------------
// Time: Europe/Warsaw wall clock <-> UTC (Intl only, DST aware)
// ---------------------------------------------------------------------------

let warsawFormatter = null;
const offsetCache = new Map();

/** UTC offset of Europe/Warsaw (minutes) at the given UTC instant (ms). */
function offsetMinutesAt(utcMs) {
  // Offsets change only on whole hours UTC, so 15-minute buckets are exact.
  const bucket = Math.floor(utcMs / (15 * MINUTE_MS));
  let offset = offsetCache.get(bucket);
  if (offset !== undefined) return offset;
  warsawFormatter ??= new Intl.DateTimeFormat('en-US', {
    timeZone: TIME_ZONE, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric',
    hour: 'numeric', minute: 'numeric', second: 'numeric',
  });
  const at = bucket * 15 * MINUTE_MS;
  const parts = {};
  for (const part of warsawFormatter.formatToParts(new Date(at))) parts[part.type] = Number(part.value);
  const wall = Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour % 24, parts.minute, parts.second);
  offset = Math.round((wall - at) / MINUTE_MS);
  if (offsetCache.size > 50000) offsetCache.clear();
  offsetCache.set(bucket, offset);
  return offset;
}

/** UTC instant (ms) → Warsaw wall clock expressed as "UTC" ms. */
function utcToWall(utcMs) {
  return utcMs + offsetMinutesAt(utcMs) * MINUTE_MS;
}

/**
 * Warsaw wall clock (as "UTC" ms) → UTC instant (ms). Same rule as Python's
 * zoneinfo with fold=0: an ambiguous time (autumn) is its first occurrence,
 * a non-existent time (spring gap) uses the offset from before the change.
 */
function wallToUtc(wallMs) {
  const before = offsetMinutesAt(wallMs - 12 * HOUR_MS);
  const after = offsetMinutesAt(wallMs + 12 * HOUR_MS);
  const u1 = wallMs - before * MINUTE_MS;
  if (before === after) return u1;
  const u2 = wallMs - after * MINUTE_MS;
  const ok1 = offsetMinutesAt(u1) === before;
  const ok2 = offsetMinutesAt(u2) === after;
  if (ok1 && ok2) return Math.min(u1, u2);
  if (ok2 && !ok1) return u2;
  return u1;
}

const LOCAL_RE = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?$/;

/** "YYYY-MM-DDTHH:MM[:SS]" (Warsaw local, no zone) → wall ms. */
function parseLocal(text) {
  const m = typeof text === 'string' ? LOCAL_RE.exec(text) : null;
  if (!m) throw new TypeError(`start_local must be a local ISO time without zone, got ${JSON.stringify(text)}`);
  const seconds = Number(m[6] ?? 0) + Number(m[7] ?? 0);
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5])) + seconds * 1000;
}

const ZONED_RE = /(Z|[+-]\d{2}:?\d{2})$/i;

/** `now` / `start` (ISO string with zone, Date or epoch ms) → UTC ms. */
function toUtcMs(value, name = 'now') {
  if (value instanceof Date) {
    const ms = value.getTime();
    if (Number.isFinite(ms)) return ms;
  } else if (typeof value === 'number' && Number.isFinite(value)) {
    return value;
  } else if (typeof value === 'string' && ZONED_RE.test(value.trim())) {
    const ms = Date.parse(value.trim());
    if (Number.isFinite(ms)) return ms;
  }
  throw new TypeError(`${name} must be an ISO 8601 instant with zone, a Date or epoch ms, got ${JSON.stringify(value)}`);
}

function wallDateString(wallMs) {
  return new Date(wallMs).toISOString().slice(0, 10);
}

let lastNowMs = null;
let lastNowDate = null;

/** Local (Europe/Warsaw) date "YYYY-MM-DD" of an instant. */
export function localDate(now) {
  const ms = toUtcMs(now);
  if (ms !== lastNowMs) {
    lastNowDate = wallDateString(utcToWall(ms));
    lastNowMs = ms;
  }
  return lastNowDate;
}

/** Local (Europe/Warsaw) wall time "YYYY-MM-DDTHH:MM" of an instant. */
export function localDateTime(instant) {
  return new Date(utcToWall(toUtcMs(instant, 'instant'))).toISOString().slice(0, 16);
}

// ---------------------------------------------------------------------------
// Tariff validity, freshness, rule matching
// ---------------------------------------------------------------------------

function tariffValidOn(tariff, today) {
  return tariff.valid_from <= today && (tariff.valid_to == null || today <= tariff.valid_to);
}

function daysBetween(fromDate, toDate) {
  const a = Date.UTC(+fromDate.slice(0, 4), +fromDate.slice(5, 7) - 1, +fromDate.slice(8, 10));
  const b = Date.UTC(+toDate.slice(0, 4), +toDate.slice(5, 7) - 1, +toDate.slice(8, 10));
  return Math.round((b - a) / DAY_MS);
}

/**
 * Freshness of a tariff's verification (§4.6): age in days of `verified_at`
 * relative to the local date of `now`. status: "fresh" | "stale" (> 45 days,
 * warning) | "outdated" (> 90 days: grey, excluded from "cheapest nearby").
 * The synthetic ad hoc tariff has no verification date ⇒ null.
 */
export function tariffFreshness(tariff, now) {
  if (tariff == null || tariff === ADHOC_TARIFF_ID || tariff.id === ADHOC_TARIFF_ID || !tariff.verified_at) return null;
  const ageDays = daysBetween(tariff.verified_at, localDate(now));
  let status = 'fresh';
  if (ageDays > FRESHNESS_EXCLUDE_DAYS) status = 'outdated';
  else if (ageDays > FRESHNESS_WARN_DAYS) status = 'stale';
  return { verified_at: tariff.verified_at, age_days: ageDays, status };
}

function specificity(match) {
  return (
    16 * (match.pool_ids != null)
    + 8 * (match.networks !== '*')
    + 4 * ((match.current ?? 'any') !== 'any')
    + 2 * (match.connector_types != null)
    + 1 * (match.power_kw_min != null || match.power_kw_max != null)
  );
}

function isOwnStation(ctx, networksById) {
  if (ctx.virtual) return true;
  const network = lookup(networksById, ctx.network_id);
  return Boolean(network) && (network.own_operator_ids ?? []).includes(ctx.operator_id);
}

function ruleMatches(match, ctx, current, connector, networksById) {
  const networks = match.networks;
  if (networks !== '*' && !(Array.isArray(networks) && networks.includes(ctx.network_id))) return false;
  if (match.own_stations_only && !isOwnStation(ctx, networksById)) return false;
  const cur = match.current ?? 'any';
  if (cur !== 'any' && cur !== current) return false;
  const poolId = ctx.pool_id ?? null;
  if (match.pool_ids != null && !match.pool_ids.includes(poolId)) return false;
  if (poolId != null && match.exclude_pool_ids && match.exclude_pool_ids.includes(poolId)) return false;
  if (match.connector_types != null) {
    if (connector == null || !match.connector_types.includes(connector.type)) return false;
  }
  const low = match.power_kw_min ?? null;
  const high = match.power_kw_max ?? null;
  if (low != null || high != null) {
    const power = connector?.power_kw ?? null;
    if (power == null) return false;
    if (low != null && power < low) return false;
    if (high != null && power >= high) return false;
  }
  return true;
}

/** Most specific matching rule; ties (invalid data) → first in file order + tie flag. */
function selectRule(tariff, ctx, current, connector, networksById) {
  let best = null;
  let bestSpec = -1;
  let tie = false;
  for (const rule of tariff.rules ?? []) {
    if (!ruleMatches(rule.match, ctx, current, connector, networksById)) continue;
    const spec = specificity(rule.match);
    if (spec > bestSpec) {
      best = rule;
      bestSpec = spec;
      tie = false;
    } else if (spec === bestSpec) {
      tie = true;
    }
  }
  return { rule: best, tie };
}

// ---------------------------------------------------------------------------
// Ad hoc price (EIPA + adhoc_interpretation.json, §4.5)
// ---------------------------------------------------------------------------

function scopeMatches(rule, ctx) {
  const net = rule.network_id ?? '*';
  if (net !== '*' && net !== ctx.network_id) return false;
  const ops = rule.operator_ids ?? null;
  return ops == null || ops.includes(ctx.operator_id);
}

function scopeRank(rule) {
  return 4 * (rule.operator_ids != null) + 2 * ((rule.network_id ?? '*') !== '*');
}

function makeFee(kind, perMin, fromMin, toMin, clock, incrementMin, capPln, freeWindows, source) {
  return {
    kind,
    per_min: perMin,
    from_min: fromMin,
    to_min: toMin,
    clock,
    increment_min: incrementMin,
    cap_pln: capPln,
    free_windows: [...(freeWindows ?? [])],
    source,
  };
}

function tariffFee(fee) {
  return makeFee(fee.kind, fee.per_min, fee.from_min, fee.to_min ?? null, fee.clock, fee.increment_min,
    fee.cap_pln ?? null, fee.free_windows, 'tariff');
}

function has(obj, key) {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

function effectFee(effect, params, entryPrice) {
  return makeFee(
    effect.kind,
    has(params, 'per_min') ? params.per_min : entryPrice,
    has(params, 'from_min') ? params.from_min : (effect.from_min ?? 0),
    has(params, 'to_min') ? params.to_min : (effect.to_min ?? null),
    effect.clock ?? 'session_start',
    effect.increment_min ?? 1,
    has(params, 'cap_pln') ? params.cap_pln : (effect.cap_pln ?? null),
    effect.free_windows,
    'adhoc',
  );
}

/** Interpret a plain unit=min entry with `rules` (most specific) or `default` (unknown ⇒ null). */
function minRuleFee(ctx, current, price, interpretation) {
  let best = null;
  let bestRank = -1;
  for (const rule of interpretation?.rules ?? []) {
    const cur = rule.current ?? 'any';
    if (!scopeMatches(rule, ctx) || (cur !== 'any' && cur !== current)) continue;
    const rank = scopeRank(rule) + (cur !== 'any' ? 1 : 0);
    if (rank > bestRank) {
      best = rule;
      bestRank = rank;
    }
  }
  if (best == null || best.as === 'unknown') return null;
  return makeFee(best.as, price, best.from_min, best.to_min ?? null, best.clock, best.increment_min,
    best.cap_pln ?? null, best.free_windows, 'adhoc');
}

function variantStrategy(ctx, interpretation) {
  let best = null;
  let bestRank = -1;
  for (const item of interpretation?.kwh_variants ?? []) {
    if (scopeMatches(item, ctx) && scopeRank(item) > bestRank) {
      best = item;
      bestRank = scopeRank(item);
    }
  }
  return best ? best.strategy : 'range';
}

const literalRulesCache = new WeakMap();

function literalRulesById(interpretation) {
  if (interpretation == null) return new Map();
  let map = literalRulesCache.get(interpretation);
  if (!map) {
    map = new Map((interpretation.literal_rules ?? []).map((rule) => [rule.id, rule]));
    literalRulesCache.set(interpretation, map);
  }
  return map;
}

function feeKey(fees) {
  return JSON.stringify(fees);
}

function resolveEipaAdhoc(ctx, current, entries, interpretation) {
  const litRules = literalRulesById(interpretation);
  const energy = [];
  const plainFees = [];
  const sessions = [];
  const minimums = [];
  const wEnergy = [];
  const wFees = [];
  for (const entry of entries ?? []) {
    let effect = null;
    const ruleId = entry.lit_rule ?? null;
    if (ruleId != null) {
      const rule = litRules.get(ruleId);
      if (rule) effect = rule.effect;
      else wEnergy.push(W.ADHOC_LITERAL_RULE_UNKNOWN);
    }
    const params = entry.params ?? {};
    const etype = effect ? effect.type : null;
    const ecur = effect ? (effect.current ?? null) : null;
    if (etype === 'ignore') continue;
    if (etype === 'session_fee') {
      sessions.push({ amount: has(params, 'amount') ? params.amount : entry.price, current: ecur, suspect: entry.suspect });
      continue;
    }
    if (etype === 'min_session_cost') {
      minimums.push({ amount: has(params, 'amount') ? params.amount : entry.price, current: ecur, suspect: entry.suspect });
      continue;
    }
    const unit = entry.unit ?? null;
    if (unit === 'kWh') {
      const comp = { price: entry.price, current: ecur, suspect: entry.suspect, fees: [] };
      if (etype === 'time_fee') comp.fees.push(effectFee(effect, params, null));
      if (effect == null && ruleId == null && entry.literal) wEnergy.push(W.ADHOC_LITERAL_UNINTERPRETED);
      energy.push(comp);
    } else if (unit === 'min') {
      if (etype === 'time_fee') {
        plainFees.push({ fee: effectFee(effect, params, entry.price), current: ecur, suspect: entry.suspect });
      } else {
        plainFees.push({ fee: 'rules', price: entry.price, current: null, suspect: entry.suspect });
      }
    } else {
      wEnergy.push(W.ADHOC_UNKNOWN_UNIT);
    }
  }

  // kWh variant strategy (before filtering by current).
  if (variantStrategy(ctx, interpretation) === 'lower_ac_higher_dc') {
    const currents = ctx.currents ?? [];
    if (currents.includes('AC') && currents.includes('DC') && energy.length === 2
        && energy.every((c) => c.current == null)) {
      const [low, high] = [...energy].sort((a, b) => a.price - b.price);
      if (low.price !== high.price) {
        low.current = 'AC';
        high.current = 'DC';
        wEnergy.push(W.ADHOC_VARIANT_STRATEGY_APPLIED);
      }
    }
  }

  const mine = energy.filter((c) => c.current == null || c.current === current);
  const prices = [...new Set(mine.map((c) => c.price))].sort((a, b) => a - b);
  let perKwh = null;
  let range = null;
  if (prices.length === 1) {
    perKwh = prices[0];
  } else if (prices.length > 1) {
    range = { min: prices[0], max: prices[prices.length - 1] };
    wEnergy.push(W.ADHOC_MULTIPLE_KWH_PRICES);
  }
  if (mine.some((c) => c.suspect)) wEnergy.push(W.ADHOC_SUSPECT);

  const fees = [];
  let unknown = false;
  if (mine.length > 0) {
    const first = feeKey(mine[0].fees);
    if (mine.every((c) => feeKey(c.fees) === first)) fees.push(...mine[0].fees);
    else if (mine.some((c) => c.fees.length > 0)) wFees.push(W.ADHOC_VARIANT_FEES_AMBIGUOUS);
  }
  for (const item of plainFees) {
    if (item.current != null && item.current !== current) continue;
    let fee = item.fee;
    if (fee === 'rules') fee = minRuleFee(ctx, current, item.price, interpretation);
    if (fee == null || fee.per_min == null) {
      unknown = true;
      continue;
    }
    fees.push(fee);
    if (item.suspect) wFees.push(W.ADHOC_SUSPECT);
  }
  // Defensive: a time fee pinned to a kWh price without a rate (validate.py rejects such rules).
  for (let i = fees.length - 1; i >= 0; i -= 1) {
    if (fees[i].per_min == null) {
      fees.splice(i, 1);
      unknown = true;
    }
  }

  const mySessions = sessions.filter((s) => s.current == null || s.current === current);
  const myMinimums = minimums.filter((m) => m.current == null || m.current === current);
  if (mySessions.some((s) => s.suspect) || myMinimums.some((m) => m.suspect)) wEnergy.push(W.ADHOC_SUSPECT);
  let sessionFee = 0;
  for (const s of mySessions) sessionFee += s.amount;
  let minSessionCost = null;
  for (const m of myMinimums) if (minSessionCost == null || m.amount > minSessionCost) minSessionCost = m.amount;
  return {
    hasPrice: perKwh != null || range != null,
    perKwh,
    range,
    fees,
    unknownFee: unknown,
    sessionFee,
    minSessionCost,
    wEnergy,
    wFees,
    overrideRuleId: null,
  };
}

const overridesCache = new WeakMap();

function overrideTariffs(tariffsById) {
  if (tariffsById == null) return [];
  let list = overridesCache.get(tariffsById);
  if (!list) {
    list = valuesOf(tariffsById).filter((t) => t && t.kind === 'adhoc_override');
    overridesCache.set(tariffsById, list);
  }
  return list;
}

/** Ad hoc base price for the point: adhoc_override if one applies, else EIPA. Memoised per env. */
function adhocBase(env) {
  if (env.base) return env.base;
  const { ctx, current, connector } = env;
  const eipa = resolveEipaAdhoc(ctx, current, env.entries, env.interpretation);
  let rule = null;
  for (const tariff of overrideTariffs(env.tariffsById)) {
    if (!tariffValidOn(tariff, env.today)) continue;
    rule = selectRule(tariff, ctx, current, connector, env.networksById).rule;
    if (rule) break;
  }
  if (rule == null) {
    env.base = eipa;
    return eipa;
  }
  const inherit = rule.adhoc_time_fees === 'inherit';
  const fees = (rule.time_fees ?? []).map(tariffFee);
  if (inherit) fees.push(...eipa.fees);
  env.base = {
    hasPrice: true,
    perKwh: rule.energy.value,
    range: null,
    fees,
    unknownFee: inherit ? eipa.unknownFee : false,
    sessionFee: rule.session_fee,
    minSessionCost: null,
    wEnergy: [W.ADHOC_OVERRIDDEN],
    wFees: inherit ? eipa.wFees : [],
    overrideRuleId: rule.id,
  };
  return env.base;
}

// ---------------------------------------------------------------------------
// Tariff price
// ---------------------------------------------------------------------------

function unavailable(reason, ruleId = null) {
  return {
    available: false,
    per_kwh: null,
    per_kwh_range: null,
    time_fees: [],
    session_fee: null,
    min_session_cost: null,
    rule_id: ruleId,
    reason,
    warnings: [],
  };
}

function makeEnv(ctx, current, adhocPrices, options) {
  if (options == null || options.now == null) throw new TypeError('options.now is required (the engine never reads the clock)');
  return {
    ctx,
    current,
    connector: options.connector ?? null,
    entries: adhocPrices ?? [],
    interpretation: options.interpretation ?? null,
    tariffsById: options.tariffsById ?? null,
    networksById: options.networksById ?? null,
    today: localDate(options.now),
    base: null,
    results: new Map(),
  };
}

function priceAdhoc(env) {
  const base = adhocBase(env);
  if (!base.hasPrice) return unavailable(R.NO_ADHOC_PRICE);
  return {
    available: true,
    per_kwh: base.perKwh,
    per_kwh_range: base.range ? { ...base.range } : null,
    time_fees: [...base.fees],
    session_fee: base.sessionFee,
    min_session_cost: base.minSessionCost,
    rule_id: base.overrideRuleId,
    reason: base.unknownFee ? R.ADHOC_TIME_FEE_UNINTERPRETED : null,
    warnings: sortedUnique([...base.wEnergy, ...base.wFees]),
  };
}

function adhocTransform(energy) {
  switch (energy.type) {
    case 'same_as_adhoc':
      return (p) => p;
    case 'percent_of_adhoc':
      return (p) => p * (1 + energy.value / 100);
    default: // adhoc_plus
      return (p) => {
        let value = p + energy.value;
        if (energy.min != null) value = Math.max(value, energy.min);
        if (energy.max != null) value = Math.min(value, energy.max);
        return value;
      };
  }
}

function priceTariff(env, tariff, stack) {
  const id = tariff.id;
  if (id === ADHOC_TARIFF_ID) return priceAdhoc(env);
  const cached = env.results.get(id);
  if (cached) return cached;
  const result = computeTariff(env, tariff, stack);
  env.results.set(id, result);
  return result;
}

function computeTariff(env, tariff, stack) {
  if (!tariffValidOn(tariff, env.today)) return unavailable(R.TARIFF_NOT_VALID);
  const { rule, tie } = selectRule(tariff, env.ctx, env.current, env.connector, env.networksById);
  if (rule == null) return unavailable(R.NO_MATCHING_RULE);
  const warnings = tie ? [W.RULE_SPECIFICITY_TIE] : [];
  const energy = rule.energy;
  const etype = energy.type;
  const usesAdhocEnergy = etype === 'same_as_adhoc' || etype === 'percent_of_adhoc' || etype === 'adhoc_plus';
  const inherit = rule.adhoc_time_fees === 'inherit';
  const base = usesAdhocEnergy || inherit ? adhocBase(env) : null;

  let perKwh = null;
  let range = null;
  if (etype === 'fixed_per_kwh') {
    perKwh = energy.value;
  } else if (usesAdhocEnergy) {
    if (!base.hasPrice) return unavailable(R.NO_ADHOC_PRICE, rule.id);
    const transform = adhocTransform(energy);
    if (base.perKwh != null) perKwh = transform(base.perKwh);
    else range = { min: transform(base.range.min), max: transform(base.range.max) };
    warnings.push(...base.wEnergy);
  } else if (etype === 'percent_of_tariff') {
    const baseId = energy.base_tariff;
    const baseTariff = baseId === ADHOC_TARIFF_ID ? { id: ADHOC_TARIFF_ID } : lookup(env.tariffsById, baseId);
    // Cycle (a validation error, WP1) or a missing base tariff: unavailable, never an exception.
    const path = [...stack, tariff.id];
    if (baseTariff == null || path.includes(baseId)) return unavailable(R.BASE_TARIFF_UNAVAILABLE, rule.id);
    const sub = priceTariff(env, baseTariff, path);
    if (!sub.available) return unavailable(R.BASE_TARIFF_UNAVAILABLE, rule.id);
    const factor = 1 + energy.value / 100;
    if (sub.per_kwh != null) perKwh = sub.per_kwh * factor;
    else range = { min: sub.per_kwh_range.min * factor, max: sub.per_kwh_range.max * factor };
    warnings.push(...sub.warnings);
  } else {
    throw new TypeError(`unknown energy.type ${JSON.stringify(etype)} in tariff ${tariff.id}`);
  }

  const fees = (rule.time_fees ?? []).map(tariffFee);
  let reason = null;
  if (inherit) {
    fees.push(...base.fees);
    warnings.push(...base.wFees);
    if (base.unknownFee) reason = R.ADHOC_TIME_FEE_UNINTERPRETED;
  }
  return {
    available: true,
    per_kwh: perKwh,
    per_kwh_range: range,
    time_fees: fees,
    session_fee: rule.session_fee,
    min_session_cost: null,
    rule_id: rule.id,
    reason,
    warnings: sortedUnique(warnings),
  };
}

function resolveTariff(tariff, tariffsById) {
  if (tariff === ADHOC_TARIFF_ID || tariff?.id === ADHOC_TARIFF_ID) return { id: ADHOC_TARIFF_ID };
  if (typeof tariff === 'string') {
    const found = lookup(tariffsById, tariff);
    if (!found) throw new RangeError(`unknown tariff id ${JSON.stringify(tariff)}`);
    return found;
  }
  if (tariff == null || typeof tariff !== 'object') throw new TypeError('tariff must be a tariff object or id');
  return tariff;
}

/** Normalise a point: {pool_id, network_id, operator_id, currents, connectors?, virtual?}. */
function toCtx(point) {
  if (point == null) throw new TypeError('point is required');
  return point;
}

/**
 * Price of one tariff on one point for one current and connector (§5).
 *
 * @param point  {pool_id, network_id, operator_id, currents[, connectors]} — see pointContext()
 * @param current "AC" | "DC"
 * @param adhocPrices  dynamic.json → points[id].adhoc (current EIPA prices)
 * @param tariff  tariff object from tariffs.json, its id, or "adhoc" (synthetic ad hoc tariff)
 * @param options {now, interpretation, tariffsById, networksById, connector}
 *   now — ISO instant with zone / Date / epoch ms (validity uses the Warsaw local date);
 *   tariffsById — Map or object of ALL tariffs (adhoc_override and percent_of_tariff bases);
 *   networksById — Map or object of networks.json entries (own_stations_only);
 *   connector — {type, power_kw} of the connector used (null: rules with connector/power limits do not match).
 * @returns {available, per_kwh, per_kwh_range, time_fees, session_fee, min_session_cost, rule_id, reason, warnings}
 */
export function priceForPoint(point, current, adhocPrices, tariff, options) {
  const env = makeEnv(toCtx(point), current, adhocPrices, options);
  return priceTariff(env, resolveTariff(tariff, env.tariffsById), []);
}

// ---------------------------------------------------------------------------
// Session cost
// ---------------------------------------------------------------------------

/**
 * Minutes of [startMin + fromOff, startMin + toOff) (epoch minutes, real time)
 * whose Warsaw wall-clock time falls into any window. Windows are "HH:MM"
 * ranges in local time and may cross midnight; DST changes are respected.
 */
function minutesInWindows(startMin, fromOff, toOff, windows) {
  if (toOff <= fromOff || !windows || windows.length === 0) return 0;
  const absFrom = startMin + fromOff;
  const absTo = startMin + toOff;
  const fromWall = utcToWall(absFrom * MINUTE_MS);
  const toWall = utcToWall(absTo * MINUTE_MS);
  let day = Math.floor(fromWall / DAY_MS) * DAY_MS - DAY_MS;
  const lastDay = Math.floor(toWall / DAY_MS) * DAY_MS;
  const intervals = [];
  for (; day <= lastDay; day += DAY_MS) {
    for (const window of windows) {
      const [h1, m1] = window.from.split(':').map(Number);
      const [h2, m2] = window.to.split(':').map(Number);
      const wStart = day + h1 * HOUR_MS + m1 * MINUTE_MS;
      let wEnd = day + h2 * HOUR_MS + m2 * MINUTE_MS;
      if (wEnd <= wStart) wEnd += DAY_MS;
      const a = wallToUtc(wStart) / MINUTE_MS;
      const b = wallToUtc(wEnd) / MINUTE_MS;
      if (b > a) intervals.push([a, b]);
    }
  }
  intervals.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  const merged = [];
  for (const [a, b] of intervals) {
    const last = merged[merged.length - 1];
    if (last && a <= last[1]) last[1] = Math.max(last[1], b);
    else merged.push([a, b]);
  }
  let total = 0;
  for (const [a, b] of merged) {
    const lo = Math.max(a, absFrom);
    const hi = Math.min(b, absTo);
    if (hi > lo) total += hi - lo;
  }
  return total;
}

function feeCost(fee, minutes, startMinOf) {
  if (fee.clock === 'charging_end') return 0; // session model: the car leaves when charging ends
  const end = fee.to_min == null ? minutes : Math.min(minutes, fee.to_min);
  const span = Math.max(0, end - fee.from_min);
  if (span <= 0) return 0;
  let free = 0;
  if (fee.free_windows && fee.free_windows.length > 0) {
    free = minutesInWindows(startMinOf(), fee.from_min, end, fee.free_windows);
  }
  const billable = span - free;
  if (billable <= EPS) return 0;
  const increments = Math.ceil(billable / fee.increment_min - EPS);
  let cost = increments * fee.increment_min * fee.per_min;
  if (fee.cap_pln != null) cost = Math.min(cost, fee.cap_pln);
  return cost;
}

function sessionStartResolver(session) {
  let cached = null;
  return () => {
    if (cached != null) return cached;
    if (session.start_local != null) cached = wallToUtc(parseLocal(session.start_local)) / MINUTE_MS;
    else if (session.start != null) cached = toUtcMs(session.start, 'start') / MINUTE_MS;
    else throw new TypeError('sessionCost: start_local (or start) is required when a time fee has free_windows');
    return cached;
  };
}

/**
 * Cost of a session (§5, conventions.session_cost):
 * kwh × per_kwh + session_fee + Σ time fees, then max(·, min_session_cost).
 * `minutes` = plug-in to departure = charging time; `start_local` = Warsaw local
 * start ("YYYY-MM-DDTHH:MM"), or `start` = UTC instant; needed only for free_windows.
 * Returns null when the price is unavailable or a range (per_kwh = null).
 */
export function sessionCost(priceResult, session) {
  if (!priceResult || !priceResult.available || priceResult.per_kwh == null) return null;
  const { kwh, minutes } = session ?? {};
  if (typeof kwh !== 'number' || !Number.isFinite(kwh)) throw new TypeError('sessionCost: kwh must be a number');
  if (typeof minutes !== 'number' || !Number.isFinite(minutes)) {
    throw new TypeError('sessionCost: minutes must be a number (see estimateMinutes)');
  }
  const startMinOf = sessionStartResolver(session);
  let total = kwh * priceResult.per_kwh + (priceResult.session_fee || 0);
  for (const fee of priceResult.time_fees) total += feeCost(fee, minutes, startMinOf);
  if (priceResult.min_session_cost != null) total = Math.max(total, priceResult.min_session_cost);
  return total;
}

/**
 * Charging time estimate when the user gives only kWh (§5):
 * kwh / min(connector power, car power) × 60 × k (k: 1.25 DC, 1.05 AC by default).
 * A missing (null) power is ignored; both missing ⇒ null.
 */
export function estimateMinutes(kwh, connectorPowerKw, carPowerKw, current, k = null) {
  const powers = [connectorPowerKw, carPowerKw].filter((p) => typeof p === 'number' && p > 0);
  if (powers.length === 0 || typeof kwh !== 'number') return null;
  const factor = k ?? K_DEFAULT[current];
  return kwh / Math.min(...powers) * 60 * factor;
}

// ---------------------------------------------------------------------------
// Break-even
// ---------------------------------------------------------------------------

/**
 * Monthly energy (kWh) from which `subscription` is cheaper than `baseline`
 * (conventions.break_even); null = never pays off (or a price is unavailable/a range).
 *
 * priceContext: common {now, interpretation, tariffsById, networksById} plus either
 *   {point, current, connector, adhocPrices}  — a concrete point, or
 *   {network_median: {network_id, current, median_per_kwh}} — network median
 *   (network_stats.json); the subscription is priced on a virtual own station of
 *   that network (no pool, connector or power), the "adhoc" baseline = the median.
 */
export function breakEvenKwhPerMonth(subscription, baseline, priceContext) {
  const tariffsById = priceContext?.tariffsById ?? null;
  const sub = resolveTariff(subscription, tariffsById);
  const base = resolveTariff(baseline, tariffsById);
  let env;
  let basePrice;
  const median = priceContext.network_median ?? priceContext.networkMedian;
  if (median) {
    const ctx = { virtual: true, network_id: median.network_id, operator_id: null, pool_id: null, currents: [median.current] };
    const entries = [{ price: median.median_per_kwh, unit: 'kWh', literal: null, ts: '1970-01-01T00:00:00Z', suspect: false }];
    env = makeEnv(ctx, median.current, entries, { ...priceContext, connector: null });
    basePrice = base.id === ADHOC_TARIFF_ID ? median.median_per_kwh : priceTariff(env, base, []).per_kwh;
  } else {
    env = makeEnv(toCtx(priceContext.point), priceContext.current, priceContext.adhocPrices, priceContext);
    basePrice = priceTariff(env, base, []).per_kwh;
  }
  const subPrice = priceTariff(env, sub, []).per_kwh;
  if (basePrice == null || subPrice == null) return null;
  const fee = sub.monthly_fee ?? 0;
  const b = basePrice;
  const s = subPrice;
  const included = sub.included_kwh ?? null;
  const cap = sub.discount_cap_kwh ?? null;
  if (included != null) {
    if (b <= 0) return null;
    if (fee <= included * b) return fee / b;
    if (b > s) return (fee - included * s) / (b - s);
    return null;
  }
  if (b <= s) return null;
  const energy = fee / (b - s);
  if (cap != null && energy > cap) return null;
  return energy;
}

// ---------------------------------------------------------------------------
// Ranking
// ---------------------------------------------------------------------------

/**
 * Point context for the engine from a stations.json Feature's properties and
 * one of its points.
 */
export function pointContext(properties, point) {
  return {
    id: point?.id ?? null,
    pool_id: properties.pool_id ?? null,
    network_id: properties.network_id ?? null,
    operator_id: properties.operator_id ?? null,
    currents: point?.currents ?? [],
    connectors: point?.connectors ?? [],
  };
}

/** Most powerful connector of the given current (first on ties), or null. */
export function defaultConnector(point, current) {
  let best = null;
  for (const connector of point?.connectors ?? []) {
    if (connector.current !== current) continue;
    if (best == null || (connector.power_kw ?? 0) > (best.power_kw ?? 0)) best = connector;
  }
  return best;
}

const indexCache = new WeakMap();

function indexTariffs(tariffs) {
  let index = indexCache.get(tariffs);
  if (!index) {
    index = new Map(tariffs.map((t) => [t.id, t]));
    indexCache.set(tariffs, index);
  }
  return index;
}

function carPowerFor(carPowerKw, current) {
  if (carPowerKw == null) return null;
  if (typeof carPowerKw === 'number') return carPowerKw;
  return carPowerKw[current] ?? null;
}

function sortKey(entry) {
  if (entry.cost != null) return entry.cost;
  if (entry.cost_range) return entry.cost_range.min;
  if (entry.price.per_kwh != null) return entry.price.per_kwh;
  if (entry.price.per_kwh_range) return entry.price.per_kwh_range.min;
  return Infinity;
}

/**
 * All tariffs (plus the synthetic "adhoc") priced on one point/current, sorted
 * from the cheapest session. adhoc_override tariffs are not listed (they change
 * the ad hoc price, D-019).
 *
 * options: {now, kwh, minutes?, userTariffIds?, interpretation, networksById,
 *   tariffsById? (default: from `tariffs`), connector? (default: most powerful of
 *   this current), carPowerKw? (number or {AC, DC}), k?, start_local? | start?
 *   (default: now)}
 *
 * Entry: {tariff_id, kind, mine, price, minutes, cost, cost_range, freshness, rankable}
 *   cost — sessionCost (null: unavailable, range or unknown minutes/kWh);
 *   cost_range — {min, max} session cost at the ends of per_kwh_range;
 *   freshness — tariffFreshness (null for "adhoc");
 *   rankable — available and verification not older than 90 days ("cheapest nearby").
 * Order: rankable by cost (range: lower end; no cost: per kWh), then available
 * but outdated, then unavailable; ties: the user's tariffs first, then input order.
 */
export function rankTariffs(point, current, adhocPrices, tariffs, options) {
  const opts = options ?? {};
  const list = tariffs ?? [];
  const tariffsById = opts.tariffsById ?? indexTariffs(list);
  const connector = opts.connector !== undefined ? opts.connector : defaultConnector(point, current);
  const env = makeEnv(toCtx(point), current, adhocPrices, { ...opts, tariffsById, connector });
  const kwh = typeof opts.kwh === 'number' ? opts.kwh : null;
  let minutes = typeof opts.minutes === 'number' ? opts.minutes : null;
  if (minutes == null && kwh != null) {
    minutes = estimateMinutes(kwh, connector?.power_kw ?? null, carPowerFor(opts.carPowerKw, current), current, opts.k ?? null);
  }
  const session = { kwh, minutes, start_local: opts.start_local ?? null, start: opts.start ?? opts.now };
  const canCost = kwh != null && minutes != null;
  const mine = new Set(opts.userTariffIds ?? []);

  const entries = [];
  const candidates = [{ id: ADHOC_TARIFF_ID, kind: ADHOC_TARIFF_ID }, ...list.filter((t) => t.kind !== 'adhoc_override')];
  for (const tariff of candidates) {
    const price = priceTariff(env, tariff, []);
    let cost = null;
    let costRange = null;
    if (canCost && price.available) {
      if (price.per_kwh != null) {
        cost = sessionCost(price, session);
      } else if (price.per_kwh_range) {
        costRange = {
          min: sessionCost({ ...price, per_kwh: price.per_kwh_range.min }, session),
          max: sessionCost({ ...price, per_kwh: price.per_kwh_range.max }, session),
        };
      }
    }
    const isAdhoc = tariff.id === ADHOC_TARIFF_ID;
    const freshness = isAdhoc ? null : tariffFreshness(tariff, opts.now);
    entries.push({
      tariff_id: tariff.id,
      kind: tariff.kind,
      mine: isAdhoc || mine.has(tariff.id),
      price,
      minutes,
      cost,
      cost_range: costRange,
      freshness,
      rankable: price.available && freshness?.status !== 'outdated',
    });
  }
  const group = (e) => (e.rankable ? 0 : e.price.available ? 1 : 2);
  return entries
    .map((entry, index) => ({ entry, index, group: group(entry), key: sortKey(entry) }))
    .sort((a, b) => a.group - b.group || a.key - b.key || (b.entry.mine - a.entry.mine) || a.index - b.index)
    .map((item) => item.entry);
}
