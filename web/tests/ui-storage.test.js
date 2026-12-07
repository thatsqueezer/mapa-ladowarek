// WP5: preferences in localStorage with errors (web/ui/storage.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import { CONFIG } from '../config.js';
import { defaultPrefs, getStorage, loadPrefs, sanitizePrefs, savePrefs } from '../ui/storage.js';

class MemoryStorage {
  constructor(initial = {}) { this.map = new Map(Object.entries(initial)); }
  getItem(key) { return this.map.has(key) ? this.map.get(key) : null; }
  setItem(key, value) { this.map.set(key, String(value)); }
}

const throwing = (name) => ({
  getItem() { throw new DOMException('blocked', name); },
  setItem() { throw new DOMException('full', name); },
});

const KNOWN = ['greenway-plus', 'powerdot-sub-999'];

test('defaults when nothing is stored', () => {
  const { prefs, error } = loadPrefs(new MemoryStorage(), CONFIG, KNOWN);
  assert.equal(error, null);
  assert.deepEqual(prefs, defaultPrefs(CONFIG));
  assert.deepEqual(prefs.carPower, { AC: CONFIG.carPowerDefault.AC, DC: CONFIG.carPowerDefault.DC });
});

test('round trip save → load', () => {
  const storage = new MemoryStorage();
  const prefs = { ...defaultPrefs(CONFIG), tariffs: ['greenway-plus'], carPower: { AC: 7.4, DC: 150 }, kwh: 40, radiusKm: 50 };
  assert.equal(savePrefs(storage, CONFIG, prefs), true);
  const loaded = loadPrefs(storage, CONFIG, KNOWN);
  assert.equal(loaded.error, null);
  assert.deepEqual(loaded.prefs, prefs);
});

test('blocked or missing storage never throws', () => {
  assert.deepEqual(loadPrefs(null, CONFIG).error, 'unavailable');
  const blocked = throwing('SecurityError');
  assert.equal(loadPrefs(blocked, CONFIG).error, 'read');
  assert.deepEqual(loadPrefs(blocked, CONFIG).prefs, defaultPrefs(CONFIG));
  assert.equal(savePrefs(throwing('QuotaExceededError'), CONFIG, defaultPrefs(CONFIG)), false);
  assert.equal(savePrefs(null, CONFIG, defaultPrefs(CONFIG)), false);
  const win = {};
  Object.defineProperty(win, 'localStorage', { get() { throw new DOMException('no', 'SecurityError'); } });
  assert.equal(getStorage(win), null);
  assert.equal(getStorage(undefined), null);
});

test('garbage JSON gives defaults with error "parse"', () => {
  const storage = new MemoryStorage({ [CONFIG.storageKey]: '{not json' });
  const { prefs, error } = loadPrefs(storage, CONFIG, KNOWN);
  assert.equal(error, 'parse');
  assert.deepEqual(prefs, defaultPrefs(CONFIG));
});

test('sanitizePrefs drops unknown tariffs and clamps numbers', () => {
  const raw = {
    tariffs: ['greenway-plus', 'removed-tariff', 42, 'greenway-plus', { x: 1 }],
    carPower: { AC: 1000, DC: -5 },
    kwh: 33,
    radiusKm: 13,
    filters: { ac: 'yes', dc: false, minPowerKw: 49, network: '<img src=x>' },
    lat: 52.2, lon: 21.0,
  };
  const prefs = sanitizePrefs(raw, CONFIG, KNOWN);
  assert.deepEqual(prefs.tariffs, ['greenway-plus']);
  assert.equal(prefs.carPower.AC, CONFIG.carPowerLimits.AC[1]);
  assert.equal(prefs.carPower.DC, CONFIG.carPowerLimits.DC[0]);
  assert.equal(prefs.kwh % CONFIG.kwh.step, 0);
  assert.equal(prefs.radiusKm, CONFIG.defaultRadiusKm);
  assert.deepEqual(prefs.filters, { ac: true, dc: false, minPowerKw: 0, network: 'all' });
  assert.ok(!('lat' in prefs) && !('lon' in prefs), 'coordinates must never be kept');
  assert.deepEqual(sanitizePrefs([1, 2], CONFIG), defaultPrefs(CONFIG));
  assert.deepEqual(sanitizePrefs('x', CONFIG), defaultPrefs(CONFIG));
});

test('current last chosen in the station panel: AC/DC kept, anything else → null', () => {
  assert.equal(defaultPrefs(CONFIG).current, null);
  for (const value of ['AC', 'DC']) {
    const storage = new MemoryStorage();
    savePrefs(storage, CONFIG, { ...defaultPrefs(CONFIG), current: value });
    assert.equal(loadPrefs(storage, CONFIG).prefs.current, value);
  }
  for (const bad of ['ac', 'XX', 1, true, null, undefined, ['DC'], { DC: 1 }]) {
    assert.equal(sanitizePrefs({ current: bad }, CONFIG).current, null, String(bad));
  }
});

test('UX-R1: onboarded flag and AC/DC never both off after loading', () => {
  assert.equal(defaultPrefs(CONFIG).onboarded, false);
  assert.equal(sanitizePrefs({ onboarded: true }, CONFIG).onboarded, true);
  assert.equal(sanitizePrefs({ onboarded: 'yes' }, CONFIG).onboarded, false);
  const both = sanitizePrefs({ filters: { ac: false, dc: false } }, CONFIG).filters;
  assert.equal(both.ac && both.dc, true);
  const dcOnly = sanitizePrefs({ filters: { ac: false, dc: true } }, CONFIG).filters;
  assert.deepEqual([dcOnly.ac, dcOnly.dc], [false, true]);
});
