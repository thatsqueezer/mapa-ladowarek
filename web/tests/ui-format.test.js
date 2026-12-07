// WP5: display formatting and Polish texts (web/ui/format.js, web/ui/messages.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ageHours, entryCostValue, formatAgo, formatAmount, formatDate, formatDateTime, formatDistanceKm, formatEntryCost, formatKw,
  formatKwhPerMonth, formatMinutes, formatNumber, formatOpeningHours, formatPerKwh, formatPln, plural,
} from '../ui/format.js';
import {
  REASON_TEXT, WARNING_TEXT, connectorText, reasonText, timeFeeText, warningText,
} from '../ui/messages.js';
import { REASONS, WARNINGS } from '../pricing.js';

const NBSP = ' ';
const clean = (s) => s.replaceAll(NBSP, ' ').replaceAll(' ', ' ');

test('formatPln rounds only for display, Polish decimal comma', () => {
  assert.equal(clean(formatPln(2.4)), '2,40 zł');
  assert.equal(clean(formatPln(2.005)), '2,01 zł');
  assert.equal(clean(formatPln(0)), '0,00 zł');
  assert.equal(clean(formatPln(12345.678)), '12 345,68 zł');
  assert.equal(formatPln(null), '–');
  assert.equal(formatPln(NaN), '–');
  assert.equal(formatAmount(1.6), '1,60');
});

test('formatPerKwh handles single price, range and unavailable', () => {
  assert.equal(clean(formatPerKwh({ available: true, per_kwh: 2.15, per_kwh_range: null })), '2,15 zł/kWh');
  assert.equal(clean(formatPerKwh({ available: true, per_kwh: null, per_kwh_range: { min: 2.15, max: 2.72 } })),
    '2,15–2,72 zł/kWh');
  assert.equal(formatPerKwh({ available: false }), '–');
  assert.equal(formatPerKwh(null), '–');
});

test('formatEntryCost / entryCostValue for cost, range and missing cost', () => {
  assert.equal(clean(formatEntryCost({ cost: 45 })), '45,00 zł');
  assert.equal(clean(formatEntryCost({ cost: null, cost_range: { min: 40, max: 50.5 } })), '40,00–50,50 zł');
  assert.equal(formatEntryCost({ cost: null, cost_range: null }), '–');
  assert.equal(entryCostValue({ cost: 45 }), 45);
  assert.equal(entryCostValue({ cost: null, cost_range: { min: 40, max: 50 } }), 40);
  assert.equal(entryCostValue({ cost: null, cost_range: null }), null);
});

test('units: kW, distance, minutes, kWh per month', () => {
  assert.equal(clean(formatKw(150)), '150 kW');
  assert.equal(clean(formatKw(7.4)), '7,4 kW');
  assert.equal(clean(formatDistanceKm(0.42)), '420 m');
  assert.equal(clean(formatDistanceKm(3.456)), '3,5 km');
  assert.equal(clean(formatMinutes(25.2)), 'ok. 26 min');
  assert.equal(clean(formatMinutes(65)), 'ok. 1 h 5 min');
  assert.equal(clean(formatMinutes(120)), 'ok. 2 h');
  assert.equal(formatMinutes(null), '–');
  assert.equal(clean(formatKwhPerMonth(51.2)), '52 kWh/mies.');
  assert.equal(clean(formatKwhPerMonth(52)), '52 kWh/mies.');
  assert.equal(formatNumber(1234.5, 0, 0), '1235');
});

test('dates in Europe/Warsaw', () => {
  assert.equal(formatDateTime('2026-12-06T09:50:00Z'), '06.12.2026, 10:50');
  assert.equal(formatDateTime('2026-07-01T09:50:00Z'), '01.07.2026, 11:50');
  assert.equal(formatDateTime('nonsense'), '–');
  assert.equal(formatDate('2027-01-10'), '10.01.2027');
  assert.equal(formatDate('2026-12-31T23:30:00Z'), '01.01.2027');
  assert.equal(formatDate(null), '–');
  assert.equal(ageHours('2026-12-06T00:00:00Z', Date.parse('2026-12-08T12:00:00Z')), 60);
});

test('plural forms', () => {
  assert.equal(plural(1, 'punkt', 'punkty', 'punktów'), 'punkt');
  assert.equal(plural(3, 'punkt', 'punkty', 'punktów'), 'punkty');
  assert.equal(plural(5, 'punkt', 'punkty', 'punktów'), 'punktów');
  assert.equal(plural(12, 'punkt', 'punkty', 'punktów'), 'punktów');
  assert.equal(plural(22, 'punkt', 'punkty', 'punktów'), 'punkty');
});

test('opening hours summary', () => {
  const allDay = [1, 2, 3, 4, 5, 6, 7].map((weekday) => ({ weekday, from: '00:00', to: '23:59' }));
  assert.deepEqual(formatOpeningHours(allDay), ['całodobowo']);
  assert.deepEqual(formatOpeningHours([]), ['brak danych']);
  const partial = formatOpeningHours([{ weekday: 1, from: '06:00', to: '22:00' }, { weekday: 1, from: '22:30', to: '23:59' }]);
  assert.equal(partial.length, 7);
  assert.equal(partial[0], 'pn 06:00–22:00, 22:30–23:59');
  assert.match(partial[6], /^nd /);
});

test('every engine reason and warning has a Polish text', () => {
  for (const code of Object.values(REASONS)) assert.ok(REASON_TEXT[code], `missing reason text: ${code}`);
  for (const code of Object.values(WARNINGS)) assert.ok(WARNING_TEXT[code], `missing warning text: ${code}`);
  assert.match(reasonText('new_code'), /new_code/);
  assert.match(warningText('new_code'), /new_code/);
  assert.equal(reasonText(null), '');
});

test('timeFeeText describes the fee', () => {
  const fee = {
    kind: 'idle', per_min: 0.4, from_min: 60, to_min: null, clock: 'session_start', increment_min: 1, cap_pln: 16.2,
    free_windows: [{ from: '21:00', to: '07:00' }],
  };
  assert.equal(timeFeeText(fee, formatAmount), 'postojowa 0,40 zł/min, od 60. min, maks. 16,20 zł, bez opłat 21:00–07:00');
  assert.equal(timeFeeText({ ...fee, kind: 'time', from_min: 0, cap_pln: null, free_windows: [], increment_min: 15 }, formatAmount),
    'za czas ładowania 0,40 zł/min, naliczana co 15 min');
  assert.equal(connectorText('Type2'), 'Typ 2');
  assert.equal(connectorText('Weird'), 'Weird');
});

test('formatAgo: relative status age (UX-R1, P12)', () => {
  const now = Date.parse('2026-12-06T22:30:00Z');
  const n = (s) => s?.replaceAll(' ', ' ');
  assert.equal(n(formatAgo('2026-12-06T22:29:40Z', now)), 'przed chwilą');
  assert.equal(n(formatAgo('2026-12-06T22:05:00Z', now)), '25 min temu');
  assert.equal(n(formatAgo('2026-12-06T09:30:00Z', now)), '13 h temu');
  assert.equal(n(formatAgo('2026-12-01T09:30:00Z', now)), '5 dni temu');
  assert.equal(formatAgo('bad', now), null);
});
