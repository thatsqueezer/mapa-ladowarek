/**
 * User preferences in localStorage ("Moje pakiety", car power, filters,
 * current last chosen in the station panel).
 *
 * Every access is wrapped in try/catch: localStorage can be missing, blocked
 * (SecurityError in some privacy modes), full (QuotaExceededError) or hold
 * garbage. Stored values are untrusted and sanitised on load. Coordinates are
 * never stored (PLAN §6 WP5). Pure module: the storage object is injected,
 * so it is tested in Node without a DOM.
 */

export const PREFS_VERSION = 1;

/** Default preferences built from the configuration. */
export function defaultPrefs(config) {
  return {
    version: PREFS_VERSION,
    tariffs: [],
    carPower: { AC: config.carPowerDefault.AC, DC: config.carPowerDefault.DC },
    kwh: config.kwh.default,
    radiusKm: config.defaultRadiusKm,
    filters: { ac: true, dc: true, minPowerKw: 0, network: 'all' },
    /** Current last chosen in the station panel ("AC" | "DC"), null = not chosen yet (DC is shown). */
    current: null,
    /** First-visit card closed ("Pomiń" or "Wybierz moje pakiety") — UX-R1, P03. */
    onboarded: false,
  };
}

/** The page's localStorage, or null when it is unavailable or blocked. */
export function getStorage(win) {
  try {
    const storage = win?.localStorage;
    return storage ?? null;
  } catch {
    return null;
  }
}

function clampNumber(value, min, max, fallback) {
  const n = typeof value === 'number' ? value : (typeof value === 'string' && value.trim() !== '' ? Number(value) : NaN);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, n));
}

/**
 * Clean preferences from an untrusted object. Unknown tariff ids (removed from
 * tariffs.json) are dropped; numbers are clamped to the configured limits.
 */
export function sanitizePrefs(raw, config, knownTariffIds = null) {
  const defaults = defaultPrefs(config);
  if (raw == null || typeof raw !== 'object' || Array.isArray(raw)) return defaults;
  const known = knownTariffIds ? new Set(knownTariffIds) : null;
  const tariffs = Array.isArray(raw.tariffs)
    ? [...new Set(raw.tariffs.filter((id) => typeof id === 'string' && id.length <= 200 && (!known || known.has(id))))]
    : [];
  const car = raw.carPower && typeof raw.carPower === 'object' ? raw.carPower : {};
  const limits = config.carPowerLimits;
  const filters = raw.filters && typeof raw.filters === 'object' ? raw.filters : {};
  const step = config.kwh.step;
  let kwh = clampNumber(raw.kwh, config.kwh.min, config.kwh.max, defaults.kwh);
  kwh = Math.round(kwh / step) * step;
  const network = typeof filters.network === 'string' && /^[a-z0-9][a-z0-9-]{0,63}$/.test(filters.network)
    ? filters.network : 'all';
  const minPower = clampNumber(filters.minPowerKw, 0, 1000, 0);
  let ac = typeof filters.ac === 'boolean' ? filters.ac : true;
  let dc = typeof filters.dc === 'boolean' ? filters.dc : true;
  // Both currents off hides every station; the UI no longer allows it (P17), old saves are reset.
  if (!ac && !dc) {
    ac = true;
    dc = true;
  }
  return {
    version: PREFS_VERSION,
    tariffs,
    carPower: {
      AC: clampNumber(car.AC, limits.AC[0], limits.AC[1], defaults.carPower.AC),
      DC: clampNumber(car.DC, limits.DC[0], limits.DC[1], defaults.carPower.DC),
    },
    kwh,
    radiusKm: config.radiiKm.includes(raw.radiusKm) ? raw.radiusKm : defaults.radiusKm,
    filters: {
      ac,
      dc,
      minPowerKw: config.powerFilterOptions.includes(minPower) ? minPower : 0,
      network,
    },
    current: raw.current === 'AC' || raw.current === 'DC' ? raw.current : null,
    onboarded: raw.onboarded === true,
  };
}

/**
 * Load preferences: {prefs, error}. error: null | "unavailable" | "read" |
 * "parse" — the UI still works with defaults in every case.
 */
export function loadPrefs(storage, config, knownTariffIds = null) {
  if (!storage) return { prefs: defaultPrefs(config), error: 'unavailable' };
  let text;
  try {
    text = storage.getItem(config.storageKey);
  } catch {
    return { prefs: defaultPrefs(config), error: 'read' };
  }
  if (text == null) return { prefs: defaultPrefs(config), error: null };
  let raw;
  try {
    raw = JSON.parse(text);
  } catch {
    return { prefs: defaultPrefs(config), error: 'parse' };
  }
  return { prefs: sanitizePrefs(raw, config, knownTariffIds), error: null };
}

/** Save preferences; returns true on success, false when storage is unavailable or full. */
export function savePrefs(storage, config, prefs) {
  if (!storage) return false;
  try {
    storage.setItem(config.storageKey, JSON.stringify(prefs));
    return true;
  } catch {
    return false;
  }
}
