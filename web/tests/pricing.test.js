// Pricing engine tests (WP4): every case from fixtures/pricing-cases.json plus
// edge cases (DST, midnight in free_windows, cycles, missing ad hoc price,
// rounding only for display, freshness, ranking).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ADHOC_TARIFF_ID, breakEvenKwhPerMonth, defaultConnector, estimateMinutes, localDate, localDateTime,
  pointContext, priceForPoint, rankTariffs, roundPln, sessionCost, tariffFreshness,
} from '../pricing.js';
import { buildOptions, diff, loadJson, runCase } from './helpers.js';

const doc = loadJson('fixtures/pricing-cases.json');
const shared = doc.shared;

// ---------------------------------------------------------------------------
// fixtures/pricing-cases.json
// ---------------------------------------------------------------------------

test('pricing-cases.json: every case matches the expected result', async (t) => {
  assert.ok(doc.cases.length >= 55);
  for (const case_ of doc.cases) {
    await t.test(case_.id, () => {
      const differences = diff(case_.expected, runCase(shared, case_));
      assert.deepEqual(differences, [], `${case_.title}\n${case_.calc ?? ''}`);
    });
  }
});

test('the comparison detects a wrong expectation', () => {
  const case_ = doc.cases[0];
  const wrong = { ...case_.expected, price: { ...case_.expected.price, per_kwh: 9.99 } };
  assert.notDeepEqual(diff(wrong, runCase(shared, case_)), []);
});

// ---------------------------------------------------------------------------
// Fixtures for edge tests
// ---------------------------------------------------------------------------

const NOW = '2026-12-06T12:00:00Z';
const baseOptions = buildOptions(shared, { input: { now: NOW } });
const TYPE2_22 = { type: 'Type2', current: 'AC', power_kw: 22, cable_attached: true };
const CCS_150 = { type: 'CCS2', current: 'DC', power_kw: 150, cable_attached: true };
const testPoint = { pool_id: 901, network_id: 'testnet', operator_id: 9001, currents: ['AC', 'DC'], connectors: [TYPE2_22, CCS_150] };

function matchAny(extra = {}) {
  return {
    networks: '*', own_stations_only: false, pool_ids: null, connector_types: null, current: 'any',
    power_kw_min: null, power_kw_max: null, exclude_pool_ids: [], schedule: null, ...extra,
  };
}

function makeTariff(id, rules, extra = {}) {
  return {
    id, provider: 'Test', name: id, kind: 'payg', monthly_fee: 0, currency: 'PLN', prices_include_vat: true,
    included_kwh: null, discount_cap_kwh: null, trial_months: 0, min_commitment_months: 0,
    valid_from: '2026-01-01', valid_to: null, source_url: 'https://example.invalid/test', source_type: 'website',
    verified_at: '2026-12-06', verified_by: 'TEST', notes: null, rules, ...extra,
  };
}

function rule(id, energy, extra = {}) {
  return { id, match: matchAny(extra.match), energy, session_fee: extra.session_fee ?? 0, time_fees: extra.time_fees ?? [], adhoc_time_fees: extra.adhoc_time_fees ?? 'ignore' };
}

function fee(extra) {
  return {
    kind: 'time', per_min: 0.1, from_min: 0, to_min: null, clock: 'session_start', increment_min: 1, cap_pln: null,
    free_windows: [], ...extra,
  };
}

/** Price with a single fixed tariff carrying the given time fee. */
function priceWithFee(timeFee, perKwh = 1) {
  const tariff = makeTariff('t', [rule('r', { type: 'fixed_per_kwh', value: perKwh }, { time_fees: [timeFee] })]);
  return priceForPoint(testPoint, 'AC', [], tariff, { ...baseOptions, connector: TYPE2_22 });
}

function options(tariffs, extra = {}) {
  const tariffsById = new Map([...baseOptions.tariffsById, ...tariffs.map((t) => [t.id, t])]);
  return { ...baseOptions, tariffsById, ...extra };
}

const kwh = (price) => ({ price, unit: 'kWh', literal: null, ts: '2026-11-20T10:00:00Z', suspect: false });

// ---------------------------------------------------------------------------
// Time zone and DST
// ---------------------------------------------------------------------------

test('local date of now uses Europe/Warsaw (validity at UTC midnight boundaries)', () => {
  assert.equal(localDate('2026-11-30T22:59:00Z'), '2026-11-30');
  assert.equal(localDate('2026-11-30T23:00:00Z'), '2026-12-01'); // CET +1
  assert.equal(localDate('2026-06-30T21:59:00Z'), '2026-06-30');
  assert.equal(localDate('2026-06-30T22:00:00Z'), '2026-07-01'); // CEST +2
  assert.equal(localDate(new Date('2026-06-30T22:00:00Z')), '2026-07-01');
  const expired = baseOptions.tariffsById.get('test-expired'); // valid_to 2026-11-30 (inclusive)
  const at = (now) => priceForPoint(testPoint, 'AC', [], expired, { ...baseOptions, now, connector: TYPE2_22 });
  assert.equal(at('2026-11-30T22:59:00Z').available, true);
  assert.equal(at('2026-11-30T23:00:00Z').reason, 'tariff_not_valid');
});

test('local wall time across DST changes', () => {
  assert.equal(localDateTime('2026-03-29T00:59:00Z'), '2026-03-29T01:59');
  assert.equal(localDateTime('2026-03-29T01:00:00Z'), '2026-03-29T03:00');
  assert.equal(localDateTime('2026-10-25T00:30:00Z'), '2026-10-25T02:30');
  assert.equal(localDateTime('2026-10-25T01:30:00Z'), '2026-10-25T02:30');
  assert.equal(localDateTime('2026-10-25T02:00:00Z'), '2026-10-25T03:00');
});

test('DST spring: a session start in the non-existent hour uses the offset from before the change', () => {
  // 02:30 does not exist on 2026-03-29 → 01:30 UTC = 03:30 CEST (zoneinfo fold=0).
  const price = priceWithFee(fee({ free_windows: [{ from: '03:00', to: '04:00' }] }));
  const cost = sessionCost(price, { kwh: 0, minutes: 60, start_local: '2026-03-29T02:30' });
  // 03:30–04:30 CEST, free 03:30–04:00 → 30 billable minutes.
  assert.equal(cost, 30 * 0.1);
  // Same instant given as UTC.
  assert.equal(sessionCost(price, { kwh: 0, minutes: 60, start: '2026-03-29T01:30:00Z' }), cost);
});

test('DST autumn: an ambiguous start is its first occurrence; the 02:00–03:00 window lasts 120 min', () => {
  const price = priceWithFee(fee({ free_windows: [{ from: '02:00', to: '03:00' }] }));
  // Start 02:30 CEST (00:30 UTC); window 02:00 CEST (00:00 UTC) – 03:00 CET (02:00 UTC).
  assert.equal(sessionCost(price, { kwh: 0, minutes: 120, start_local: '2026-10-25T02:30' }), 30 * 0.1);
  // Second occurrence of 02:30 (CET, 01:30 UTC) is reachable only via a UTC start.
  assert.equal(sessionCost(price, { kwh: 0, minutes: 120, start: '2026-10-25T01:30:00Z' }), 90 * 0.1);
});

test('DST: a whole night window on the change nights lasts 9 h (spring) and 11 h (autumn)', () => {
  const price = priceWithFee(fee({ free_windows: [{ from: '22:00', to: '08:00' }] }));
  const day = 24 * 60;
  // 24 real hours from 12:00: billable = 24 h − night window length.
  assert.equal(sessionCost(price, { kwh: 0, minutes: day, start_local: '2026-03-28T12:00' }), (day - 9 * 60) * 0.1);
  assert.equal(sessionCost(price, { kwh: 0, minutes: day, start_local: '2026-10-24T12:00' }), (day - 11 * 60) * 0.1);
  assert.equal(sessionCost(price, { kwh: 0, minutes: day, start_local: '2026-12-05T12:00' }), (day - 10 * 60) * 0.1);
});

// ---------------------------------------------------------------------------
// free_windows and midnight
// ---------------------------------------------------------------------------

test('free window ending at midnight ("00:00" and "24:00")', () => {
  for (const to of ['00:00', '24:00']) {
    const price = priceWithFee(fee({ free_windows: [{ from: '21:00', to }] }));
    // 20:00 → 01:00: free 21:00–24:00 = 180, billable 120.
    assert.equal(sessionCost(price, { kwh: 0, minutes: 300, start_local: '2026-12-06T20:00' }), 120 * 0.1, to);
  }
});

test('free window starting at midnight and window over midnight from the previous day', () => {
  const fromMidnight = priceWithFee(fee({ free_windows: [{ from: '00:00', to: '06:00' }] }));
  // 23:00 → 07:00: free 00:00–06:00 = 360, billable 120.
  assert.equal(sessionCost(fromMidnight, { kwh: 0, minutes: 480, start_local: '2026-12-06T23:00' }), 120 * 0.1);
  const overMidnight = priceWithFee(fee({ free_windows: [{ from: '22:00', to: '06:00' }] }));
  // Start 01:00 (inside yesterday's 22:00–06:00 window) → 08:00: free 01:00–06:00 = 300, billable 120.
  assert.equal(sessionCost(overMidnight, { kwh: 0, minutes: 420, start_local: '2026-12-07T01:00' }), 120 * 0.1);
  // Full-day window: nothing billable.
  const allDay = priceWithFee(fee({ free_windows: [{ from: '00:00', to: '24:00' }] }));
  assert.equal(sessionCost(allDay, { kwh: 0, minutes: 3000, start_local: '2026-12-06T13:17' }), 0);
});

test('overlapping windows are not counted twice; fee start offset applies before windows', () => {
  const price = priceWithFee(fee({ from_min: 60, free_windows: [{ from: '21:00', to: '23:00' }, { from: '22:00', to: '01:00' }] }));
  // 20:00 → 03:00 (420 min), fee from 21:00; free 21:00–01:00 = 240 → billable 120.
  assert.equal(sessionCost(price, { kwh: 0, minutes: 420, start_local: '2026-12-06T20:00' }), 120 * 0.1);
});

test('free_windows require a start (start_local or start); fees without windows do not', () => {
  const windowed = priceWithFee(fee({ free_windows: [{ from: '21:00', to: '07:00' }] }));
  assert.throws(() => sessionCost(windowed, { kwh: 1, minutes: 30 }), TypeError);
  assert.throws(() => sessionCost(windowed, { kwh: 1, minutes: 30, start_local: '2026-12-06T12:00Z' }), TypeError);
  const plain = priceWithFee(fee({}));
  assert.equal(sessionCost(plain, { kwh: 1, minutes: 30 }), 1 + 3);
});

test('increment_min rounds up, cap_pln limits, to_min ends a fee, charging_end is 0', () => {
  assert.equal(sessionCost(priceWithFee(fee({ increment_min: 15 })), { kwh: 0, minutes: 16 }), 30 * 0.1);
  assert.equal(sessionCost(priceWithFee(fee({ increment_min: 15 })), { kwh: 0, minutes: 15 }), 15 * 0.1);
  assert.equal(sessionCost(priceWithFee(fee({ cap_pln: 2 })), { kwh: 0, minutes: 600 }), 2);
  assert.equal(sessionCost(priceWithFee(fee({ from_min: 10, to_min: 40 })), { kwh: 0, minutes: 100 }), 30 * 0.1);
  assert.equal(sessionCost(priceWithFee(fee({ clock: 'charging_end' })), { kwh: 0, minutes: 600 }), 0);
});

// ---------------------------------------------------------------------------
// percent_of_tariff: recursion and cycles
// ---------------------------------------------------------------------------

test('percent_of_tariff cycles and missing bases give base_tariff_unavailable, never an exception', () => {
  const pct = (id, base, value) => makeTariff(id, [rule(`${id}-r`, { type: 'percent_of_tariff', base_tariff: base, value })]);
  const self = pct('self', 'self', 10);
  const a = pct('a', 'b', -10);
  const b = pct('b', 'c', 5);
  const c = pct('c', 'a', 5);
  const orphan = pct('orphan', 'does-not-exist', 5);
  const opts = { ...options([self, a, b, c, orphan]), connector: TYPE2_22 };
  for (const [tariff, ruleId] of [[self, 'self-r'], [a, 'a-r'], [b, 'b-r'], [c, 'c-r'], [orphan, 'orphan-r']]) {
    const result = priceForPoint(testPoint, 'AC', [], tariff, opts);
    assert.equal(result.available, false, tariff.id);
    assert.equal(result.reason, 'base_tariff_unavailable', tariff.id);
    assert.equal(result.rule_id, ruleId, tariff.id);
  }
  // A ranking with cyclic tariffs still works.
  const ranked = rankTariffs(testPoint, 'AC', [kwh(2)], [self, a, b, c], { ...opts, kwh: 10, minutes: 30 });
  assert.equal(ranked[0].tariff_id, ADHOC_TARIFF_ID);
  assert.ok(ranked.slice(1).every((e) => !e.price.available));
});

test('percent_of_tariff on an expired base tariff → base_tariff_unavailable', () => {
  const sub = makeTariff('sub', [rule('r', { type: 'percent_of_tariff', base_tariff: 'test-expired', value: -10 })]);
  const result = priceForPoint(testPoint, 'AC', [], sub, { ...options([sub]), connector: TYPE2_22 });
  assert.equal(result.reason, 'base_tariff_unavailable');
});

// ---------------------------------------------------------------------------
// Missing ad hoc price, effects, overrides
// ---------------------------------------------------------------------------

test('no ad hoc price: adhoc and adhoc-relative tariffs unavailable, fixed tariffs unaffected', () => {
  const opts = { ...baseOptions, connector: TYPE2_22 };
  assert.equal(priceForPoint(testPoint, 'AC', [], ADHOC_TARIFF_ID, opts).reason, 'no_adhoc_price');
  const relative = priceForPoint(testPoint, 'AC', [], 'test-adhoc-relative', opts);
  assert.equal(relative.reason, 'no_adhoc_price');
  assert.equal(relative.rule_id, 'ac');
  assert.equal(priceForPoint(testPoint, 'AC', [], 'test-power-tiers', opts).per_kwh, 1.5);
  // Only min entries (no kWh price) — still no ad hoc price.
  const minOnly = [{ price: 0.4, unit: 'min', literal: null, ts: '2026-11-20T10:00:00Z', suspect: false }];
  assert.equal(priceForPoint(testPoint, 'AC', minOnly, ADHOC_TARIFF_ID, opts).reason, 'no_adhoc_price');
  assert.equal(sessionCost(priceForPoint(testPoint, 'AC', [], ADHOC_TARIFF_ID, opts), { kwh: 10, minutes: 30 }), null);
});

test('literal effects: ignore, info, energy with current, session_fee/min_session_cost per current', () => {
  const interpretation = {
    ...shared.interpretation,
    literal_rules: [
      { id: 'skip', effect: { type: 'ignore' } },
      { id: 'note', effect: { type: 'info' } },
      { id: 'dc-only', effect: { type: 'energy', current: 'DC', label: 'DC' } },
      { id: 'start-dc', effect: { type: 'session_fee', current: 'DC' } },
      { id: 'minimum', effect: { type: 'min_session_cost' } },
    ],
  };
  const entries = [
    { ...kwh(9.99), literal: 'x', lit_rule: 'skip', params: {} },
    { ...kwh(2), literal: 'y', lit_rule: 'note', params: {} },
    { ...kwh(3), literal: 'DC', lit_rule: 'dc-only', params: {} },
    { price: 5, unit: null, literal: 'Opłata', ts: '2026-11-20T10:00:00Z', suspect: false, lit_rule: 'start-dc', params: {} },
    { price: 0, unit: 'kWh', literal: 'Min', ts: '2026-11-20T10:00:00Z', suspect: false, lit_rule: 'minimum', params: { amount: 12 } },
  ];
  const opts = { ...baseOptions, interpretation };
  const ac = priceForPoint(testPoint, 'AC', entries, ADHOC_TARIFF_ID, { ...opts, connector: TYPE2_22 });
  assert.deepEqual([ac.per_kwh, ac.session_fee, ac.min_session_cost, ac.warnings], [2, 0, 12, []]);
  const dc = priceForPoint(testPoint, 'DC', entries, ADHOC_TARIFF_ID, { ...opts, connector: CCS_150 });
  assert.deepEqual(dc.per_kwh_range, { min: 2, max: 3 });
  assert.equal(dc.session_fee, 5);
  assert.deepEqual(dc.warnings, ['adhoc_multiple_kwh_prices']);
  assert.equal(sessionCost(ac, { kwh: 1, minutes: 10 }), 12); // max(2, minimum 12)
});

test('time fee without a rate (invalid interpretation) is reported as uninterpreted, not NaN', () => {
  const interpretation = {
    ...shared.interpretation,
    literal_rules: [{ id: 'rate-less', effect: { type: 'time_fee', kind: 'idle', clock: 'session_start', increment_min: 1 } }],
  };
  const entries = [{ ...kwh(2), literal: 'x', lit_rule: 'rate-less', params: { from_min: 30 } }];
  const result = priceForPoint(testPoint, 'AC', entries, ADHOC_TARIFF_ID, { ...baseOptions, interpretation, connector: TYPE2_22 });
  assert.equal(result.reason, 'adhoc_time_fee_uninterpreted');
  assert.deepEqual(result.time_fees, []);
  assert.equal(sessionCost(result, { kwh: 10, minutes: 120 }), 20);
});

test('exclude_pool_ids and own_stations_only on a virtual point', () => {
  const tariff = makeTariff('ex', [rule('r', { type: 'fixed_per_kwh', value: 1 }, { match: { exclude_pool_ids: [901] } })]);
  assert.equal(priceForPoint(testPoint, 'AC', [], tariff, { ...options([tariff]), connector: TYPE2_22 }).reason, 'no_matching_rule');
  assert.equal(priceForPoint({ ...testPoint, pool_id: 902 }, 'AC', [], tariff, { ...options([tariff]), connector: TYPE2_22 }).available, true);
  const virtual = { virtual: true, network_id: 'greenway', operator_id: null, pool_id: null, currents: ['DC'] };
  assert.equal(priceForPoint(virtual, 'DC', [], 'greenway-plus', { ...baseOptions, connector: null }).per_kwh, 2.4);
});

test('connector option: rules with connector types or power limits need a connector', () => {
  const powerdot = { pool_id: 202, network_id: 'powerdot', operator_id: 233, currents: ['DC'] };
  const noConnector = priceForPoint(powerdot, 'DC', [], 'electroverse-payg', { ...baseOptions, connector: null });
  assert.equal(noConnector.reason, 'no_matching_rule');
  const ccs = priceForPoint(powerdot, 'DC', [], 'electroverse-payg', { ...baseOptions, connector: { type: 'CCS2', power_kw: 120 } });
  assert.equal(ccs.per_kwh, 2.85);
});

// ---------------------------------------------------------------------------
// Full precision; rounding only for display
// ---------------------------------------------------------------------------

test('engine returns full precision; roundPln is for display only', () => {
  const chain = doc.cases.find((c) => c.id === 'percent-of-tariff-chain');
  const result = runCase(shared, chain).price;
  assert.equal(result.per_kwh, 2.85 * (1 + 9 / 100) * (1 + -5 / 100)); // 2.951175…, not 2.95
  assert.notEqual(result.per_kwh, roundPln(result.per_kwh));
  const cost = sessionCost(result, { kwh: 33.3, minutes: 20 });
  assert.equal(cost, 33.3 * result.per_kwh);
  assert.equal(roundPln(result.per_kwh), 2.95);
  assert.equal(roundPln(1.005), 1.01);
  assert.equal(roundPln(2.675), 2.68);
  assert.equal(roundPln(-1.005), -1.01);
  assert.equal(roundPln(null), null);
});

// ---------------------------------------------------------------------------
// Inputs, minutes estimate, freshness
// ---------------------------------------------------------------------------

test('now is required and must carry a zone; inputs are not mutated', () => {
  assert.throws(() => priceForPoint(testPoint, 'AC', [], 'test-power-tiers', { ...baseOptions, now: undefined }), TypeError);
  assert.throws(() => priceForPoint(testPoint, 'AC', [], 'test-power-tiers', { ...baseOptions, now: '2026-12-06T12:00' }), TypeError);
  assert.throws(() => priceForPoint(testPoint, 'AC', [], 'no-such-tariff', baseOptions), RangeError);
  const deepFreeze = (value) => {
    if (value && typeof value === 'object') {
      Object.values(value).forEach(deepFreeze);
      Object.freeze(value);
    }
    return value;
  };
  for (const case_ of doc.cases) {
    const frozen = deepFreeze(structuredClone(case_));
    const frozenShared = deepFreeze(structuredClone(shared));
    assert.deepEqual(diff(case_.expected, runCase(frozenShared, frozen)), [], case_.id);
  }
});

test('estimateMinutes: §5 formula, k configurable, missing powers', () => {
  assert.equal(estimateMinutes(30, 150, 100, 'DC'), 22.5);
  assert.equal(estimateMinutes(11, 22, 11, 'AC'), 60 * 1.05);
  assert.equal(estimateMinutes(11, 22, 11, 'AC', 1), 60);
  assert.equal(estimateMinutes(30, 150, null, 'DC'), 30 / 150 * 60 * 1.25);
  assert.equal(estimateMinutes(30, null, null, 'DC'), null);
});

test('tariffFreshness: 45 / 90 day thresholds on the Warsaw local date', () => {
  const at = (verified) => tariffFreshness({ id: 'x', verified_at: verified }, NOW);
  assert.deepEqual(at('2026-10-22'), { verified_at: '2026-10-22', age_days: 45, status: 'fresh' });
  assert.equal(at('2026-10-21').status, 'stale');
  assert.equal(at('2026-09-07').status, 'stale'); // 90 days
  assert.equal(at('2026-09-06').status, 'outdated'); // 91 days
  assert.equal(tariffFreshness({ id: ADHOC_TARIFF_ID }, NOW), null);
});

// ---------------------------------------------------------------------------
// Break-even
// ---------------------------------------------------------------------------

test('breakEvenKwhPerMonth accepts tariff objects and returns null for ranges', () => {
  const gw = { pool_id: 101, network_id: 'greenway', operator_id: 1834, currents: ['AC', 'DC'] };
  const plus = baseOptions.tariffsById.get('greenway-plus');
  const context = { ...baseOptions, point: gw, current: 'DC', connector: CCS_150, adhocPrices: [kwh(3.25)] };
  assert.equal(breakEvenKwhPerMonth(plus, ADHOC_TARIFF_ID, context), 4.99 / (3.25 - 2.4));
  const range = { ...context, adhocPrices: [kwh(3.0), kwh(3.5)] };
  assert.equal(breakEvenKwhPerMonth(plus, ADHOC_TARIFF_ID, range), null);
});

// ---------------------------------------------------------------------------
// rankTariffs
// ---------------------------------------------------------------------------

const gwFeature = loadJson('fixtures/site-data/stations.json').features.find((f) => f.properties.network_id === 'greenway' && f.properties.operator_id === 1834);

test('rankTariffs: sorted by session cost, user tariffs marked, overrides not listed', () => {
  const point = pointContext(gwFeature.properties, gwFeature.properties.points[0]);
  const tariffs = [...baseOptions.tariffsById.values()];
  const ranked = rankTariffs(point, 'DC', [kwh(3.25)], tariffs, {
    ...baseOptions, kwh: 30, minutes: 40, userTariffIds: ['greenway-plus'],
  });
  assert.ok(!ranked.some((e) => e.kind === 'adhoc_override'));
  const available = ranked.filter((e) => e.price.available);
  // test-adhoc-relative DC: 3.25 + 0.30 capped at 3.00; adhoc ties with test-same-as-adhoc (3.25) and,
  // being always "mine", goes first.
  assert.deepEqual(available.map((e) => e.tariff_id), [
    'greenway-max', 'greenway-plus', 'greenway-standard', 'test-adhoc-relative', ADHOC_TARIFF_ID, 'test-same-as-adhoc',
  ]);
  for (let i = 1; i < available.length; i += 1) assert.ok(available[i - 1].cost <= available[i].cost);
  assert.equal(ranked.find((e) => e.tariff_id === 'greenway-plus').mine, true);
  assert.equal(ranked.find((e) => e.tariff_id === 'greenway-max').mine, false);
  assert.equal(ranked.find((e) => e.tariff_id === ADHOC_TARIFF_ID).mine, true);
  assert.equal(ranked.find((e) => e.tariff_id === 'greenway-plus').cost, 30 * 2.4);
  // Unavailable tariffs go last.
  const firstUnavailable = ranked.findIndex((e) => !e.price.available);
  assert.ok(ranked.slice(firstUnavailable).every((e) => !e.price.available));
});

test('rankTariffs: equal cost → user tariff first, then input order', () => {
  const t1 = makeTariff('t1', [rule('r', { type: 'fixed_per_kwh', value: 2 })]);
  const t2 = makeTariff('t2', [rule('r', { type: 'fixed_per_kwh', value: 2 })]);
  const opts = { ...baseOptions, kwh: 10, minutes: 30, connector: TYPE2_22 };
  assert.deepEqual(rankTariffs(testPoint, 'AC', [], [t1, t2], opts).map((e) => e.tariff_id).slice(0, 2), ['t1', 't2']);
  assert.deepEqual(rankTariffs(testPoint, 'AC', [], [t1, t2], { ...opts, userTariffIds: ['t2'] }).map((e) => e.tariff_id).slice(0, 2), ['t2', 't1']);
});

test('rankTariffs: outdated verification (> 90 days) is not rankable and goes after rankable ones', () => {
  const cheapOld = makeTariff('cheap-old', [rule('r', { type: 'fixed_per_kwh', value: 0.5 })], { verified_at: '2026-09-01' });
  const stale = makeTariff('stale', [rule('r', { type: 'fixed_per_kwh', value: 1 })], { verified_at: '2026-10-01' });
  const ranked = rankTariffs(testPoint, 'AC', [kwh(2)], [cheapOld, stale], { ...baseOptions, kwh: 10, minutes: 30, connector: TYPE2_22 });
  assert.deepEqual(ranked.map((e) => [e.tariff_id, e.rankable, e.freshness?.status ?? null]), [
    ['stale', true, 'stale'], [ADHOC_TARIFF_ID, true, null], ['cheap-old', false, 'outdated'],
  ]);
});

test('rankTariffs: price range → cost_range; minutes estimated from kWh and car power; default connector', () => {
  const ranked = rankTariffs(testPoint, 'DC', [kwh(2), kwh(3)], [], { ...baseOptions, kwh: 30, carPowerKw: { DC: 100, AC: 11 } });
  const adhoc = ranked[0];
  assert.equal(adhoc.cost, null);
  assert.deepEqual(adhoc.cost_range, { min: 60, max: 90 });
  assert.equal(adhoc.minutes, 22.5);
  assert.deepEqual(defaultConnector(testPoint, 'DC'), CCS_150);
  assert.equal(defaultConnector(testPoint, 'XX'), null);
  // No kWh: no cost, sorted by per kWh price.
  const noKwh = rankTariffs(testPoint, 'AC', [kwh(2)], [makeTariff('c', [rule('r', { type: 'fixed_per_kwh', value: 1 })])], baseOptions);
  assert.deepEqual(noKwh.map((e) => [e.tariff_id, e.cost]), [['c', null], [ADHOC_TARIFF_ID, null]]);
});

test('rankTariffs: free windows use start_local, defaulting to now', () => {
  const night = makeTariff('night', [rule('r', { type: 'fixed_per_kwh', value: 1 }, { time_fees: [fee({ free_windows: [{ from: '22:00', to: '06:00' }] })] })]);
  const base = { ...baseOptions, kwh: 10, minutes: 60, connector: TYPE2_22 };
  const at = (extra) => rankTariffs(testPoint, 'AC', [], [night], { ...base, ...extra }).find((e) => e.tariff_id === 'night').cost;
  assert.equal(at({ now: '2026-12-06T22:00:00Z' }), 10); // 23:00 local: free
  assert.equal(at({ now: '2026-12-06T12:00:00Z' }), 10 + 6); // 13:00 local: billable
  assert.equal(at({ now: '2026-12-06T12:00:00Z', start_local: '2026-12-06T23:00' }), 10);
});
