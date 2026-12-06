// Parity of web/pricing.js with the reference implementation tools/pricing_reference.py
// on realistic inputs: every point/current/connector of fixtures/site-data with the
// manual data from data/*.json, several sessions (including nights with a DST change)
// and break-even for every subscription. Skipped when python3 is not available.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { diff, loadJson, REPO, runCase } from './helpers.js';

const PYTHON = process.env.PYTHON || 'python3';
const hasPython = spawnSync(PYTHON, ['--version']).status === 0;

function matchAny() {
  return {
    networks: '*', own_stations_only: false, pool_ids: null, connector_types: null, current: 'any',
    power_kw_min: null, power_kw_max: null, exclude_pool_ids: [], schedule: null,
  };
}

function testTariff(id, energy, timeFees, adhocTimeFees) {
  return {
    id, provider: 'Test', name: id, kind: 'payg', monthly_fee: 0, currency: 'PLN', prices_include_vat: true,
    included_kwh: null, discount_cap_kwh: null, trial_months: 0, min_commitment_months: 0,
    valid_from: '2026-01-01', valid_to: null, source_url: 'https://example.invalid/test', source_type: 'website',
    verified_at: '2026-12-06', verified_by: 'TEST', notes: null,
    rules: [{ id: 'all', match: matchAny(), energy, session_fee: 0.5, time_fees: timeFees, adhoc_time_fees: adhocTimeFees }],
  };
}

const NIGHT_FEE = {
  kind: 'time', per_min: 0.05, from_min: 0, to_min: null, clock: 'session_start', increment_min: 5, cap_pln: 20,
  free_windows: [{ from: '22:00', to: '06:00' }, { from: '12:00', to: '12:30' }],
};

const EXTRA_TARIFFS = [
  testTariff('parity-night', { type: 'fixed_per_kwh', value: 1.0 }, [NIGHT_FEE], 'ignore'),
  testTariff('parity-pct', { type: 'percent_of_tariff', base_tariff: 'parity-night', value: -10 }, [], 'inherit'),
  testTariff('parity-plus', { type: 'adhoc_plus', value: 0.2, min: 1, max: 4 }, [], 'inherit'),
];

const NOWS = ['2026-12-06T12:00:00Z', '2026-10-31T23:30:00Z'];
const SESSIONS = [
  { kwh: 30, minutes: 45, start_local: '2026-12-06T12:00' },
  { kwh: 20, minutes: 700, start_local: '2026-12-06T20:00' },
  { kwh: 40, minutes: 900, start_local: '2026-03-28T22:00' },
  { kwh: 15, minutes: 900, start_local: '2026-10-24T22:30' },
  { kwh: 25, minutes: null, car_power_kw: 50, start_local: '2026-03-29T02:30' },
  { kwh: 50, minutes: 1500, start_local: '2026-10-25T02:30' },
];

function buildBatch() {
  const shared = {
    networks: loadJson('data/networks.json').networks,
    interpretation: loadJson('data/adhoc_interpretation.json'),
    tariffs: [...loadJson('data/tariffs.json').tariffs, ...EXTRA_TARIFFS],
  };
  const stations = loadJson('fixtures/site-data/stations.json');
  const dynamic = loadJson('fixtures/site-data/dynamic.json');
  const stats = loadJson('fixtures/site-data/network_stats.json');
  const tariffIds = ['adhoc', ...shared.tariffs.map((t) => t.id)];
  const subscriptions = shared.tariffs.filter((t) => t.kind === 'subscription').map((t) => t.id);
  const baselines = ['adhoc', ...shared.tariffs.filter((t) => t.kind === 'payg').map((t) => t.id)];
  const cases = [];
  for (const feature of stations.features) {
    const p = feature.properties;
    const pool = { pool_id: p.pool_id, network_id: p.network_id, operator_id: p.operator_id };
    for (const point of p.points) {
      const adhoc = dynamic.points[String(point.id)]?.adhoc ?? [];
      for (const connector of point.connectors) {
        const current = connector.current;
        const base = { pool, point: { id: point.id, currents: point.currents, connectors: point.connectors }, current, connector, adhoc };
        for (const now of NOWS) {
          for (const tariffId of tariffIds) {
            for (const session of SESSIONS) {
              cases.push({ id: `${point.id}/${connector.type}/${tariffId}/${now}`, call: 'priceForPoint', input: { ...base, tariff_id: tariffId, now, session } });
            }
          }
          for (const sub of subscriptions) {
            for (const baseline of baselines) {
              cases.push({ id: `be/${point.id}/${connector.type}/${sub}/${baseline}`, call: 'breakEvenKwhPerMonth', input: { subscription_id: sub, baseline_id: baseline, context: base, now } });
            }
          }
        }
      }
    }
  }
  for (const [networkId, byCurrent] of Object.entries(stats.networks)) {
    for (const [current, stat] of Object.entries(byCurrent)) {
      if (stat.median_per_kwh == null) continue;
      for (const sub of subscriptions) {
        for (const baseline of baselines) {
          cases.push({
            id: `be-median/${networkId}/${current}/${sub}/${baseline}`, call: 'breakEvenKwhPerMonth',
            input: { subscription_id: sub, baseline_id: baseline, context: { network_median: { network_id: networkId, current, median_per_kwh: stat.median_per_kwh } }, now: NOWS[0] },
          });
        }
      }
    }
  }
  return { shared, cases };
}

test('JS engine == Python reference on site-data × data/*.json', { skip: !hasPython && 'python3 not available' }, () => {
  const batch = buildBatch();
  const script = fileURLToPath(new URL('tools/pricing_reference.py', REPO));
  const proc = spawnSync(PYTHON, [script], { input: JSON.stringify(batch), maxBuffer: 512 * 1024 * 1024, encoding: 'utf8' });
  assert.equal(proc.status, 0, proc.stderr);
  const expected = JSON.parse(proc.stdout);
  assert.equal(expected.length, batch.cases.length);
  const failures = [];
  batch.cases.forEach((case_, index) => {
    const differences = diff(expected[index], runCase(batch.shared, case_));
    if (differences.length) failures.push(`${case_.id}: ${differences.join('; ')}`);
  });
  assert.deepEqual(failures.slice(0, 20), [], `${failures.length} of ${batch.cases.length} differ`);
  // Sanity: the batch exercises the interesting paths.
  const prices = expected.filter((r) => r.price);
  assert.ok(prices.some((r) => r.price.available && r.price.time_fees.some((f) => f.free_windows.length)));
  assert.ok(prices.some((r) => r.price.per_kwh_range));
  assert.ok(prices.some((r) => r.price.reason === 'adhoc_time_fee_uninterpreted'));
  assert.ok(expected.some((r) => typeof r.break_even_kwh === 'number'));
});
