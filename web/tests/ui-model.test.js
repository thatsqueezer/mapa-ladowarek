// WP5: UI data logic on fixtures/site-data + data/*.json (web/ui/model.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import { loadJson } from './helpers.js';
import { pointContext, rankTariffs } from '../pricing.js';
import * as model from '../ui/model.js';

const stations = loadJson('fixtures/site-data/stations.json');
const dynamic = loadJson('fixtures/site-data/dynamic.json');
const stats = loadJson('fixtures/site-data/network_stats.json');
const quality = loadJson('fixtures/site-data/quality.json');
const tariffs = loadJson('data/tariffs.json').tariffs;
const networks = loadJson('data/networks.json').networks;
const interpretation = loadJson('data/adhoc_interpretation.json');

const NOW = '2026-12-06T09:00:00Z';
const NOW_MS = Date.parse(NOW);
const engine = {
  now: NOW,
  interpretation,
  tariffsById: new Map(tariffs.map((t) => [t.id, t])),
  networksById: Object.fromEntries(networks.map((n) => [n.id, n])),
};
const records = model.buildStations(stations);
const byKey = new Map(records.map((r) => [r.key, r]));
const find = (key) => byKey.get(key);
const adhocOf = (point) => dynamic.points[String(point.id)]?.adhoc ?? [];

test('buildStations: one record per Feature, keys unique, max power per current', () => {
  assert.equal(records.length, stations.features.length);
  assert.equal(byKey.size, records.length);
  const warsaw = find('pool:1001');
  assert.deepEqual(warsaw.maxKw, { AC: 43, DC: 150 });
  assert.equal(warsaw.hasAC && warsaw.hasDC, true);
  assert.equal(find('station:2007').props.kind, 'station');
  assert.equal(model.buildStations({ features: [{ properties: { id: 1, kind: 'pool' }, geometry: { coordinates: ['x', 1] } }] }).length, 0);
  assert.deepEqual(model.buildStations(null), []);
});

test('statuses: fresh, stale (> 60 min) and out of service', () => {
  const dyn = { availability: 1, status: 0, status_ts: '2026-12-06T08:30:00Z' };
  assert.equal(model.pointStatus(dyn, NOW_MS, 60), 'occupied');
  assert.equal(model.pointStatus(dyn, NOW_MS + 3600000, 60), 'unknown');
  assert.equal(model.pointStatus({ ...dyn, availability: 0 }, NOW_MS, 60), 'out_of_service');
  assert.equal(model.pointStatus({ availability: null, status: null, status_ts: null }, NOW_MS, 60), 'unknown');
  assert.equal(model.pointStatus(undefined, NOW_MS, 60), 'unknown');
  const described = model.describePointStatus(dyn, NOW_MS + 3600000, 60);
  assert.equal(described.status, 'unknown');
  assert.equal(described.last.status, 'occupied');
  assert.equal(model.stationStatus(find('pool:1001'), dynamic.points, NOW_MS, 60), 'free');
  assert.equal(model.stationStatus(find('pool:1001'), dynamic.points, Date.parse('2026-12-07T00:00:00Z'), 60), 'unknown');
  // Żagań: only point has a 2024 status ⇒ unknown, not "out of service" from stale data.
  assert.equal(model.stationStatus(find('pool:1011'), dynamic.points, NOW_MS, 60), 'unknown');
});

test('filters: current, minimum power, network, no network', () => {
  const base = { ac: true, dc: true, minPowerKw: 0, network: 'all' };
  assert.equal(model.filterStations(records, base).length, records.length);
  assert.equal(model.filterStations(records, { ...base, ac: false, dc: false }).length, 0);
  const dcOnly = model.filterStations(records, { ...base, ac: false });
  assert.ok(dcOnly.every((r) => r.hasDC));
  const fast = model.filterStations(records, { ...base, ac: false, minPowerKw: 150 });
  assert.ok(fast.length > 0 && fast.every((r) => r.maxKw.DC >= 150));
  const greenway = model.filterStations(records, { ...base, network: 'greenway' });
  assert.ok(greenway.length > 0 && greenway.every((r) => r.props.network_id === 'greenway'));
  const none = model.filterStations(records, { ...base, network: model.NO_NETWORK });
  assert.ok(none.length > 0 && none.every((r) => r.props.network_id == null));
  // AC 43 kW at Warsaw does not satisfy "AC ≥ 50 kW".
  assert.equal(model.matchesFilters(find('pool:1001'), { ...base, dc: false, minPowerKw: 50 }), false);
});

test('distance and stationsWithin', () => {
  const d = model.distanceKm(52.2297, 21.0122, 50.0647, 19.945);
  assert.ok(Math.abs(d - 252) < 3, `Warszawa–Kraków ≈ 252 km, got ${d}`);
  const near = model.stationsWithin(records, { lat: 52.2297, lon: 21.0122 }, 25);
  assert.ok(near.length > 0);
  assert.ok(near.every((x) => x.distanceKm <= 25));
  assert.deepEqual(near.map((x) => x.distanceKm), [...near.map((x) => x.distanceKm)].sort((a, b) => a - b));
  assert.equal(near[0].record.key, 'pool:1001');
});

test('cheapestNearby uses my tariffs, rankable entries and skips suspect prices', () => {
  const center = { lat: 52.23, lon: 21.01 };
  const options = {
    current: 'DC', kwh: 30, carPowerKw: { AC: 11, DC: 100 }, userTariffIds: ['greenway-plus'], tariffs, engine,
    dynamicPoints: dynamic.points, limit: 10,
  };
  const result = model.cheapestNearby(records, center, 50, options);
  assert.ok(result.results.length > 0);
  const values = result.results.map((r) => r.value);
  assert.deepEqual(values, [...values].sort((a, b) => a - b));
  for (const item of result.results) {
    assert.ok(item.entry.mine && item.entry.rankable);
    assert.ok(['adhoc', 'greenway-plus'].includes(item.entry.tariff_id));
    assert.ok(!item.entry.price.warnings.includes('adhoc_suspect'));
    assert.ok(item.distanceKm <= 50);
  }
  // Warsaw GreenWay with "Energia Plus" (2,40 zł/kWh DC) is cheaper than its ad hoc 3,25.
  const warsaw = result.results.find((r) => r.record.key === 'pool:1001');
  assert.equal(warsaw.entry.tariff_id, 'greenway-plus');
  assert.ok(Math.abs(warsaw.value - 72) < 1e-9);
  // "58/72, Warszawa" has a suspect 12,30 zł/kWh DC price only.
  assert.equal(result.suspectSkipped, 1);
  assert.ok(!result.results.some((r) => r.record.key === 'pool:1039'));
  assert.equal(model.cheapestNearby(records, center, 50, { ...options, limit: 1 }).results.length, 1);
  assert.equal(model.cheapestNearby(records, { lat: 0, lon: 0 }, 10, options).considered, 0);
});

test('outdated tariffs (> 90 days) never win "najtaniej w okolicy"', () => {
  const later = { ...engine, now: '2027-04-01T09:00:00Z' };
  const result = model.cheapestNearby(records, { lat: 52.23, lon: 21.01 }, 50, {
    current: 'DC', kwh: 30, carPowerKw: { DC: 100 }, userTariffIds: ['greenway-plus'], tariffs, engine: later,
    dynamicPoints: dynamic.points,
  });
  assert.ok(result.results.every((r) => r.entry.tariff_id === 'adhoc'));
});

test('connector choice only when prices depend on the connector (Power Dot CCS2 vs CHAdeMO)', () => {
  const opole = find('pool:1015');
  const point = opole.props.points[0];
  const ctx = pointContext(opole.props, point);
  const options = model.connectorOptions(point, 'DC');
  assert.deepEqual(options.map((o) => o.connector.type), ['CCS2', 'CHAdeMO']);
  assert.equal(model.pricesDependOnConnector(ctx, 'DC', adhocOf(point), tariffs, engine), true);
  assert.equal(model.pricesDependOnConnector(ctx, 'AC', adhocOf(point), tariffs, engine), false);
  // GreenWay: CCS2 150 kW + CHAdeMO 50 kW priced the same.
  const gw = find('pool:1001').props.points[1];
  assert.equal(model.pricesDependOnConnector(pointContext(find('pool:1001').props, gw), 'DC', adhocOf(gw), tariffs, engine), false);
});

test('buildPriceRows: rows for available tariffs, mine flagged, promo date, unavailable with reason', () => {
  const rec = find('pool:1001');
  const point = rec.props.points[0];
  const ranked = rankTariffs(pointContext(rec.props, point), 'DC', adhocOf(point), tariffs,
    { ...engine, kwh: 30, carPowerKw: { DC: 100 }, userTariffIds: ['greenway-plus'] });
  const { rows, unavailable } = model.buildPriceRows(ranked, { tariffsById: engine.tariffsById, adhocEntries: adhocOf(point) });
  assert.ok(rows.length >= 4);
  const ids = rows.map((r) => r.tariffId);
  assert.ok(ids.includes('adhoc') && ids.includes('greenway-plus') && ids.includes('greenway-plus-promo-15'));
  const plus = rows.find((r) => r.tariffId === 'greenway-plus');
  assert.equal(plus.mine, true);
  assert.match(plus.perKwh, /^2,40/);
  assert.match(plus.cost, /^72,00/);
  assert.equal(plus.sourceUrl.startsWith('https://'), true);
  assert.equal(rows.find((r) => r.tariffId === 'greenway-plus-promo-15').promoUntil, '10.01.2027');
  const adhoc = rows.find((r) => r.tariffId === 'adhoc');
  assert.equal(adhoc.isAdhoc, true);
  assert.ok(adhoc.notes.some((n) => n.includes('EIPA 20.11.2026')));
  assert.ok(unavailable.some((u) => u.tariffId === 'powerdot-sub-999' && u.reason.length > 0));
  assert.ok(!ids.includes('powerdot-adhoc-override'));
});

test('buildPriceRows: uninterpreted per-minute fee gets an asterisk with the original text', () => {
  const rec = find('pool:1037');
  const point = rec.props.points[0];
  const ranked = rankTariffs(pointContext(rec.props, point), 'DC', adhocOf(point), tariffs, { ...engine, kwh: 30 });
  const { rows } = model.buildPriceRows(ranked, { tariffsById: engine.tariffsById, adhocEntries: adhocOf(point) });
  const adhoc = rows.find((r) => r.tariffId === 'adhoc');
  assert.equal(adhoc.asterisk, true);
  assert.deepEqual(adhoc.asteriskTexts.map((t) => t.replaceAll(' ', ' ')), ['0,40 zł/min (bez opisu)']);
});

test('buildPriceRows: literal and name with HTML stay plain text (XSS fixture)', () => {
  const rec = find('pool:1051');
  assert.equal(rec.props.name, '<img src=x onerror=alert(1)>');
  const point = rec.props.points[0];
  const ranked = rankTariffs(pointContext(rec.props, point), 'AC', adhocOf(point), tariffs, { ...engine, kwh: 30 });
  const { rows } = model.buildPriceRows(ranked, { tariffsById: engine.tariffsById, adhocEntries: adhocOf(point) });
  const adhoc = rows.find((r) => r.tariffId === 'adhoc');
  assert.ok(adhoc.notes.includes("Dopisek w EIPA: „<script>alert('literal')</script>”"));
  assert.equal(model.pointLabel(point, 'wolny').includes('<'), false);
});

test('safeHttpsUrl accepts only https', () => {
  assert.equal(model.safeHttpsUrl('https://greenwaynetwork.com/x.pdf'), 'https://greenwaynetwork.com/x.pdf');
  for (const bad of ['javascript:alert(1)', 'http://example.com', 'data:text/html,x', '//example.com', '', null, 5,
    'https://user:pw@example.com/']) {
    assert.equal(model.safeHttpsUrl(bad), null, String(bad));
  }
});

test('breakEvenRows: on the point and for the network median', () => {
  const rec = find('pool:1001');
  const point = rec.props.points[0];
  const ctx = pointContext(rec.props, point);
  const result = model.breakEvenRows(ctx, 'DC', adhocOf(point), tariffs, {
    engine, connector: point.connectors[0], networkStats: stats, userTariffIds: ['greenway-plus'],
  });
  assert.equal(result.adhocAvailable, true);
  assert.equal(result.median, 3.25);
  const plus = result.rows.find((r) => r.tariffId === 'greenway-plus');
  // 29,99 / (3,25 − 2,40) ≈ 35,3 kWh both on the point (3,25) and for the median (3,25).
  assert.ok(Math.abs(plus.atPoint - 29.99 / 0.85) < 1e-9);
  assert.ok(Math.abs(plus.atNetwork - 29.99 / 0.85) < 1e-9);
  assert.match(plus.atPointText, /^od 36/);
  assert.equal(result.rows[0].mine, true);
  assert.ok(!result.rows.some((r) => r.tariffId.startsWith('powerdot')));
  // Point without an ad hoc price: no comparison on the point, median still shown.
  const lublin = find('pool:1013').props.points[0];
  const noAdhoc = model.breakEvenRows(pointContext(find('pool:1013').props, lublin), 'DC', adhocOf(lublin), tariffs, {
    engine, connector: lublin.connectors.find((c) => c.current === 'DC'), networkStats: stats, userTariffIds: [],
  });
  assert.ok(noAdhoc.rows.length > 0);
});

test('qualityNotes, resolveNow, stationsStaleHours', () => {
  const notes = model.qualityNotes(quality);
  assert.equal(notes.skippedPoints, 2);
  assert.ok(notes.messages.some((m) => m.includes('bez złączy')));
  assert.equal(notes.ok, true);
  assert.deepEqual(model.qualityNotes(null), { skippedPoints: null, messages: [], forcePublish: false, ok: true });

  const clock = Date.parse('2026-12-06T12:00:00Z');
  assert.equal(model.resolveNow('?now=2026-12-01T10:00:00Z', clock, true).nowIso, '2026-12-01T10:00:00.000Z');
  assert.equal(model.resolveNow('?now=2026-12-01T10:00:00Z', clock, false).nowMs, clock);
  assert.equal(model.resolveNow('?now=<script>', clock, true).overridden, false);
  assert.equal(model.resolveNow('', clock, true).nowMs, clock);

  const meta = { stations_generated_at: '2026-12-06T00:00:00Z' };
  assert.equal(model.stationsStaleHours(meta, Date.parse('2026-12-07T23:00:00Z'), 48), null);
  assert.equal(model.stationsStaleHours(meta, Date.parse('2026-12-08T01:00:00Z'), 48), 49);
  assert.equal(model.stationsStaleHours({}, clock, 48), null);
});

test('stationHeading: network name, else operator, else "Inny operator"; location name below', () => {
  const nets = engine.networksById;
  assert.deepEqual(model.stationHeading(find('pool:1015').props, nets), { title: 'Power Dot', subtitle: 'Stokrotka Syntetyczna Opole' });
  assert.deepEqual(model.stationHeading(find('pool:1040').props, nets), { title: 'IONITY GmbH Sp. z o.o.', subtitle: 'IONITY Syntetyczne Stryków' });
  assert.deepEqual(model.stationHeading({ network_id: null, operator_name: '  ', name: '' }, nets),
    { title: model.NO_OPERATOR_TEXT, subtitle: model.NO_NAME_TEXT });
  // Unknown network id (not in networks.json) falls back to the operator.
  assert.equal(model.stationHeading({ network_id: 'nowa', operator_name: 'Operator X', name: 'A' }, nets).title, 'Operator X');
  // HTML in the data stays a plain string (rendered with textContent).
  assert.equal(model.stationHeading(find('pool:1051').props, nets).title, 'Comarch <i>Sp. z o.o.</i>');
  assert.equal(model.stationHeading(undefined, nets).title, model.NO_OPERATOR_TEXT);
});

test('pointChoiceMode: radio list below the threshold, <select> from it, nothing for one point', () => {
  assert.equal(model.pointChoiceMode(0, 10), 'none');
  assert.equal(model.pointChoiceMode(1, 10), 'none');
  assert.equal(model.pointChoiceMode(2, 10), 'radio');
  assert.equal(model.pointChoiceMode(9, 10), 'radio');
  assert.equal(model.pointChoiceMode(10, 10), 'select');
  assert.equal(model.pointChoiceMode(40, 10), 'select');
});

test('pointChoices: numbered labels with currents, power and status', () => {
  const rec = find('pool:1001');
  const choices = model.pointChoices(rec.props.points, dynamic.points, NOW_MS, 60);
  assert.equal(choices.length, 3);
  assert.deepEqual(choices.map((c) => c.id), rec.props.points.map((p) => p.id));
  assert.equal(choices[0].label.replaceAll('\u00a0', ' '), 'Punkt 1: AC 43 kW · DC 150 kW — wolny');
  assert.equal(choices[0].status, 'free');
  assert.ok(choices.every((c) => ['free', 'occupied', 'out_of_service', 'unknown'].includes(c.status)));
  assert.deepEqual(model.pointChoices(null, dynamic.points, NOW_MS, 60), []);
});

test('defaultCurrent: last chosen when the point has it, else DC, else AC', () => {
  assert.equal(model.defaultCurrent(['AC', 'DC'], null), 'DC');
  assert.equal(model.defaultCurrent(['AC', 'DC'], 'AC'), 'AC');
  assert.equal(model.defaultCurrent(['AC', 'DC'], 'DC'), 'DC');
  assert.equal(model.defaultCurrent(['AC'], 'DC'), 'AC');
  assert.equal(model.defaultCurrent(['DC'], 'AC'), 'DC');
  assert.equal(model.defaultCurrent(['DC', 'AC'], 'XX'), 'DC');
  assert.equal(model.defaultCurrent([], 'AC'), null);
  assert.equal(model.defaultCurrent(undefined, null), null);
});

test('currentOptions: AC then DC with max power (one switch segment each)', () => {
  const both = model.currentOptions(find('pool:1001').props.points[0]);
  assert.deepEqual(both.map((o) => o.current), ['AC', 'DC']);
  assert.deepEqual(both.map((o) => o.label.replaceAll('\u00a0', ' ')), ['AC 43 kW', 'DC 150 kW']);
  assert.deepEqual(model.currentOptions(find('pool:1001').props.points[1]).map((o) => o.current), ['DC']);
  assert.deepEqual(model.currentOptions(null), []);
});

test('break-even for the network uses the adhoc_override price list (Power Dot), not the EIPA median', () => {
  const opole = find('pool:1015');
  const point = opole.props.points[0];
  const ctx = pointContext(opole.props, point);
  const run = (current, connector) => model.breakEvenRows(ctx, current, adhocOf(point), tariffs, {
    engine, connector, networkStats: stats, userTariffIds: [],
  });
  // AC: the map shows ad hoc 2,47 (override); EIPA median 2,15 equals the 9,99 plan price ⇒ "never" before the fix.
  const ac = run('AC', point.connectors.find((c) => c.current === 'AC'));
  assert.equal(ac.median, 2.15);
  assert.deepEqual(ac.network, { source: 'network_tariff', perKwh: 2.47, ruleId: 'ac' });
  assert.equal(ac.networkLabel.replaceAll('\u00a0', ' '), 'Cennik sieci (ad hoc 2,47 zł/kWh)');
  const sub = ac.rows.find((r) => r.tariffId === 'powerdot-sub-999');
  assert.ok(Math.abs(sub.atNetwork - 9.99 / (2.47 - 2.15)) < 1e-9);
  assert.equal(sub.atNetwork, sub.atPoint, 'network price list = price on this point');
  assert.match(sub.atNetworkText, /^od 32/);
  // DC: the baseline follows the connector (CCS2 3,11 / CHAdeMO 2,99).
  const ccs = run('DC', point.connectors.find((c) => c.type === 'CCS2'));
  const chademo = run('DC', point.connectors.find((c) => c.type === 'CHAdeMO'));
  assert.equal(ccs.network.perKwh, 3.11);
  assert.equal(chademo.network.perKwh, 2.99);
  assert.ok(Math.abs(ccs.rows.find((r) => r.tariffId === 'powerdot-sub-999').atNetwork - 9.99 / (3.11 - 2.39)) < 1e-9);
  assert.ok(Math.abs(chademo.rows.find((r) => r.tariffId === 'powerdot-sub-2499').atNetwork - 24.99 / (2.99 - 2.19)) < 1e-9);
  // Without a connector the connector-specific DC rules do not match ⇒ EIPA median.
  const noConnector = model.networkBaseline(ctx, 'DC', null, stats, engine);
  assert.deepEqual(noConnector, { source: 'eipa_median', perKwh: 2.72 });
});

test('break-even for the network: EIPA median for networks without adhoc_override, label says so', () => {
  const rec = find('pool:1001');
  const point = rec.props.points[0];
  const result = model.breakEvenRows(pointContext(rec.props, point), 'AC', adhocOf(point), tariffs, {
    engine, connector: point.connectors.find((c) => c.current === 'AC'), networkStats: stats, userTariffIds: [],
  });
  assert.deepEqual(result.network, { source: 'eipa_median', perKwh: 1.9 });
  assert.equal(result.networkLabel.replaceAll('\u00a0', ' '), 'Mediana sieci (ad hoc z EIPA 1,90 zł/kWh)');
  // Operator without a network: no baseline, rows say so.
  const other = find('pool:1040');
  const op = other.props.points[0];
  const none = model.breakEvenRows(pointContext(other.props, op), 'DC', adhocOf(op), tariffs, {
    engine, connector: op.connectors[0], networkStats: stats, userTariffIds: [],
  });
  assert.equal(none.network, null);
  assert.ok(none.rows.every((r) => r.atNetwork === undefined));
  assert.equal(model.networkBaselineLabel(null), 'Mediana sieci');
  // An override tariff that is not valid yet is ignored (EIPA median again).
  const future = tariffs.map((t) => (t.kind === 'adhoc_override' ? { ...t, valid_from: '2027-01-01' } : t));
  const futureEngine = { ...engine, tariffsById: new Map(future.map((t) => [t.id, t])) };
  const opole = find('pool:1015');
  assert.deepEqual(model.networkBaseline(pointContext(opole.props, opole.props.points[0]), 'AC', null, stats, futureEngine),
    { source: 'eipa_median', perKwh: 2.15 });
});
