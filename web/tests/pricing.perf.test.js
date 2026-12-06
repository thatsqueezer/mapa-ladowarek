// Performance of rankTariffs (WP4): 15 000 points × all tariffs from data/tariffs.json
// (all tariffs from data/tariffs.json, at least 10, + synthetic ad hoc). Target from the WP4 brief: < 300 ms in Node.
// The assertion limit is PRICING_PERF_LIMIT_MS (default 1000 ms, so that a slow CI
// runner does not fail the build); the measured time is printed as a diagnostic.
import test from 'node:test';
import assert from 'node:assert/strict';
import { performance } from 'node:perf_hooks';
import { pointContext, rankTariffs } from '../pricing.js';
import { loadJson } from './helpers.js';

const POINTS = 15000;
const LIMIT_MS = Number(process.env.PRICING_PERF_LIMIT_MS || 1000);

function buildPoints() {
  const stations = loadJson('fixtures/site-data/stations.json');
  const dynamic = loadJson('fixtures/site-data/dynamic.json');
  const templates = [];
  for (const feature of stations.features) {
    for (const point of feature.properties.points) {
      templates.push({ props: feature.properties, point, adhoc: dynamic.points[String(point.id)]?.adhoc ?? [] });
    }
  }
  const out = [];
  for (let i = 0; i < POINTS; i += 1) {
    const t = templates[i % templates.length];
    const ctx = pointContext({ ...t.props, pool_id: 100000 + i }, { ...t.point, id: 500000 + i });
    out.push({ ctx, current: ctx.currents[i % ctx.currents.length], adhoc: structuredClone(t.adhoc) });
  }
  return out;
}

test(`rankTariffs: ${POINTS} points × all data/tariffs.json tariffs (≥ 10)`, (t) => {
  const tariffs = loadJson('data/tariffs.json').tariffs;
  const options = {
    now: '2026-12-06T12:00:00Z',
    kwh: 30,
    carPowerKw: { AC: 11, DC: 100 },
    start_local: '2026-12-06T20:00',
    userTariffIds: ['greenway-plus', 'electroverse-payg'],
    interpretation: loadJson('data/adhoc_interpretation.json'),
    networksById: Object.fromEntries(loadJson('data/networks.json').networks.map((n) => [n.id, n])),
  };
  assert.ok(tariffs.length >= 10, `expected at least 10 tariffs, got ${tariffs.length}`);
  const points = buildPoints();
  const run = () => {
    let priced = 0;
    for (const p of points) {
      const ranked = rankTariffs(p.ctx, p.current, p.adhoc, tariffs, options);
      priced += ranked.filter((e) => e.price.available).length;
    }
    return priced;
  };
  run(); // warm-up (JIT, Intl offsets cache)
  const times = [];
  let priced = 0;
  for (let i = 0; i < 3; i += 1) {
    const start = performance.now();
    priced = run();
    times.push(performance.now() - start);
  }
  times.sort((a, b) => a - b);
  const median = times[1];
  t.diagnostic(`rankTariffs ${POINTS} points × ${tariffs.length} tariffs: median ${median.toFixed(1)} ms (runs: ${times.map((x) => x.toFixed(1)).join(', ')}), available prices: ${priced}`);
  assert.ok(priced > POINTS, 'ranking should price many tariffs');
  assert.ok(median < LIMIT_MS, `median ${median.toFixed(1)} ms ≥ limit ${LIMIT_MS} ms`);
});
