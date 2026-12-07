/**
 * Frontend configuration (docs/PLAN.md §6 WP5, §9 pt 1 and 5).
 *
 * This file is trusted code: the tile attribution below is HTML and Leaflet
 * renders it as HTML. Never put data from EIPA or data/*.json here.
 *
 * Tiles: standard OpenStreetMap tiles with attribution (personal use, low
 * traffic — PLAN §9 pt 1). When switching to a production provider
 * (PLAN §9 pt 5) change `tiles` AND the img-src directive of the CSP in
 * index.html (web/tests/skeleton.test.js checks that they match).
 */

export const CONFIG = Object.freeze({
  /** Data directory relative to the page (site/data/ in the published site). */
  dataBaseUrl: 'data/',

  tiles: Object.freeze({
    url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    minZoom: 5,
    maxZoom: 18,
    /** No prefetching beyond the viewport (OSM tile usage policy). */
    keepBuffer: 1,
  }),

  map: Object.freeze({
    center: Object.freeze([52.07, 19.48]),
    zoom: 6,
    /** Zoom used when a station is opened from a list. */
    focusZoom: 15,
    /** Cluster radius in px (Leaflet.markercluster maxClusterRadius). */
    clusterRadius: 60,
  }),

  /** Status older than this is shown as "unknown" (PLAN §4.3 STATUS_MAX_AGE_MIN). */
  statusMaxAgeMin: 60,
  /** Banner when stations.json is older than this (PLAN §6 WP5). */
  stationsMaxAgeHours: 48,

  /** "Najtaniej w okolicy" (PLAN §6 WP5). */
  radiiKm: Object.freeze([10, 25, 50]),
  defaultRadiusKm: 25,
  nearbyLimit: 10,
  /**
   * Below this zoom (country/region view) the nearby panel does not search
   * around the map centre by itself — it asks to zoom in or share the location (UX-R1, P18).
   */
  nearbyMinZoom: 9,

  /** An EIPA ad hoc price older than this (days) gets the "may be outdated" note (UX-R1, P13). */
  adhocOldDays: 180,

  /** Markers: visible dot and the (larger, invisible) click/touch area in px (UX-R1, P20). */
  marker: Object.freeze({ dot: 20, hit: 40, selectedDot: 30, selectedHit: 44 }),

  /**
   * Station panel: points are listed as radio buttons; from this many points
   * on, a <select> is used instead (a long list would push the prices down).
   */
  pointSelectFrom: 10,

  /** Session energy slider. */
  kwh: Object.freeze({ min: 5, max: 100, step: 5, default: 30 }),

  /** Car charging power defaults (kW), editable in "Moje pakiety". */
  carPowerDefault: Object.freeze({ AC: 11, DC: 100 }),
  carPowerLimits: Object.freeze({ AC: Object.freeze([1, 43]), DC: Object.freeze([1, 400]) }),

  /** Minimum power filter options (kW). */
  powerFilterOptions: Object.freeze([0, 11, 22, 50, 100, 150]),

  /** localStorage key; only user preferences are stored, never coordinates. */
  storageKey: 'mapa-ladowarek:prefs:v1',

  /** Accept ?now=YYYY-MM-DDTHH:MM:SSZ (testing on fixtures with a fixed clock). */
  allowNowOverride: true,
});
