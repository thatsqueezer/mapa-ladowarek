// Shared helpers for the pricing tests: loading fixtures/pricing-cases.json,
// running a case through web/pricing.js and comparing results the same way as
// tools/pricing_reference.py (numbers with tolerance 1e-9, relative for |x| > 1).
import { readFileSync } from 'node:fs';
import {
  breakEvenKwhPerMonth, estimateMinutes, priceForPoint, sessionCost,
} from '../pricing.js';

export const REPO = new URL('../../', import.meta.url);

export function loadJson(relativePath) {
  return JSON.parse(readFileSync(new URL(relativePath, REPO), 'utf8'));
}

/** Options for the engine from shared data + case tariffs (same order as build_opts in Python). */
export function buildOptions(shared, case_) {
  const tariffs = [...shared.tariffs, ...(case_.tariffs ?? [])];
  return {
    now: case_.input.now,
    interpretation: shared.interpretation,
    tariffsById: new Map(tariffs.map((t) => [t.id, t])),
    networksById: Object.fromEntries(shared.networks.map((n) => [n.id, n])),
  };
}

export function pointFromInput(input) {
  return { ...input.pool, currents: input.point.currents, connectors: input.point.connectors };
}

/** Same shape as tools/pricing_reference.py run_case. */
export function runCase(shared, case_) {
  const input = case_.input;
  const options = buildOptions(shared, case_);
  if (case_.call === 'breakEvenKwhPerMonth') {
    const context = input.context;
    const priceContext = context.network_median
      ? { ...options, network_median: context.network_median }
      : {
        ...options,
        point: pointFromInput(context),
        current: context.current,
        connector: context.connector,
        adhocPrices: context.adhoc,
      };
    return { break_even_kwh: breakEvenKwhPerMonth(input.subscription_id, input.baseline_id, priceContext) };
  }
  const price = priceForPoint(pointFromInput(input), input.current, input.adhoc, input.tariff_id,
    { ...options, connector: input.connector });
  const result = { price };
  const session = input.session;
  if (session != null) {
    let minutes = session.minutes;
    if (minutes == null) {
      minutes = estimateMinutes(session.kwh, input.connector.power_kw, session.car_power_kw, input.current, session.k ?? null);
      result.minutes = minutes;
    }
    result.session_cost = sessionCost(price, { kwh: session.kwh, minutes, start_local: session.start_local ?? null });
  }
  return result;
}

const fmt = (value) => JSON.stringify(value);

/** List of human-readable differences (port of pricing_reference.diff). */
export function diff(expected, actual, path = 'expected', tol = 1e-9) {
  const out = [];
  if (typeof expected === 'boolean' || typeof actual === 'boolean' || expected == null || actual == null) {
    if (expected !== actual) out.push(`${path}: expected ${fmt(expected)}, got ${String(fmt(actual))}`);
    return out;
  }
  if (typeof expected === 'number' && typeof actual === 'number') {
    if (!(Math.abs(expected - actual) <= tol * Math.max(1, Math.abs(expected)))) {
      out.push(`${path}: expected ${expected}, got ${actual}`);
    }
    return out;
  }
  if (Array.isArray(expected) && Array.isArray(actual)) {
    if (expected.length !== actual.length) {
      return [`${path}: length ${expected.length} != ${actual.length} (got ${fmt(actual)})`];
    }
    expected.forEach((item, index) => out.push(...diff(item, actual[index], `${path}[${index}]`, tol)));
    return out;
  }
  if (typeof expected === 'object' && typeof actual === 'object' && !Array.isArray(expected) && !Array.isArray(actual)) {
    const keys = [...new Set([...Object.keys(expected), ...Object.keys(actual)])].sort();
    for (const key of keys) {
      if (!(key in actual)) out.push(`${path}.${key}: missing in result`);
      else if (!(key in expected)) out.push(`${path}.${key}: unexpected field (${fmt(actual[key])})`);
      else out.push(...diff(expected[key], actual[key], `${path}.${key}`, tol));
    }
    return out;
  }
  if (expected !== actual) out.push(`${path}: expected ${fmt(expected)}, got ${fmt(actual)}`);
  return out;
}
