/**
 * Map application entry point (browser only, ES module) — docs/PLAN.md §6 WP5.
 *
 * Leaflet 1.9.4 (global `L`, loaded with `defer` before this module) and
 * Leaflet.markercluster 1.5.3 (ES module sources, extend the global `L`).
 * Data logic lives in ui/model.js (tested in Node); this file only wires the
 * DOM, the map and the panels.
 *
 * Security: every text from the data is rendered with textContent (ui/dom.js
 * h()/append()); no innerHTML, no bindPopup/bindTooltip; links only https:
 * (web/tests/ui-security.test.js checks this statically).
 */

import { CONFIG } from './config.js';
import {
  ADHOC_TARIFF_ID, breakEvenKwhPerMonth, localDate, pointContext, rankTariffs, tariffFreshness,
} from './pricing.js';
import { append, clear, externalLink, h } from './ui/dom.js';
import {
  formatDate, formatDateTime, formatDistanceKm, formatEntryCost, formatKw, formatMinutes, formatNumber,
  formatOpeningHours, formatPerKwh, formatPln, plural,
} from './ui/format.js';
import { CURRENT_TEXT, FRESHNESS_TEXT, STATUS_TEXT, connectorText, kindText } from './ui/messages.js';
import * as model from './ui/model.js';
import { getStorage, loadPrefs, savePrefs } from './ui/storage.js';
import './vendor/leaflet.markercluster-1.5.3/src/index.js';

const L = window.L;
const $ = (id) => document.getElementById(id);

const state = {
  now: model.resolveNow(window.location.search, Date.now(), CONFIG.allowNowOverride),
  data: null,
  engine: null,
  tariffs: [],
  records: [],
  recordsByKey: new Map(),
  markers: new Map(),
  visibleCount: 0,
  prefs: null,
  storage: null,
  storageError: null,
  panel: { view: null, opener: null, stationKey: null, pointId: null, connectors: {} },
  /** Key of the station shown in the panel; its marker is highlighted (marker-selected). */
  selectedKey: null,
  pending: null,
  /** meta.json (stage 1); state.data holds the dynamic files (stage 2) or null. */
  meta: null,
  /** Dynamic data (dynamic.json, network_stats.json, quality.json): loading | ok | error (P21). */
  dynStatus: 'loading',
  nearby: { geo: null, circle: null, pins: null, timer: null, message: '', explicit: false },
  toastTimer: 0,
  map: null,
  clusters: null,
};

// ---------------------------------------------------------------------------
// Data loading
// ---------------------------------------------------------------------------

async function fetchJson(name, version) {
  const url = new URL(CONFIG.dataBaseUrl + name, document.baseURI);
  if (version) url.searchParams.set('v', version);
  const response = await fetch(url, { credentials: 'same-origin', cache: version ? 'default' : 'no-cache' });
  if (!response.ok) throw new Error(`${name}: HTTP ${response.status}`);
  return response.json();
}

/**
 * Load in two stages so the map shows stations as early as possible on a slow
 * connection: stage 1 = meta + stations (+ the small manual files), stage 2 =
 * dynamic prices/statuses, network_stats, quality — requested only after
 * stations.json arrived, so the two big files do not share the bandwidth.
 * `?v=` follows meta (PLAN §4.3).
 */
async function loadStations() {
  const manual = Promise.all(['tariffs.json', 'networks.json', 'adhoc_interpretation.json'].map((n) => fetchJson(n)));
  const meta = await fetchJson('meta.json');
  const stations = await fetchJson('stations.json', meta.stations_generated_at);
  const [tariffsDoc, networksDoc, interpretation] = await manual;
  return { meta, stations, tariffsDoc, networksDoc, interpretation };
}

/** Retry button for dynamic data (prices and statuses), used in the panels and the loading box (P21). */
function retryButton(id) {
  const button = h('button', { type: 'button', id, className: 'button' }, 'Spróbuj ponownie');
  button.addEventListener('click', () => retryDynamic());
  if (state.dynStatus === 'loading') {
    button.disabled = true;
    button.textContent = 'Wczytywanie…';
  }
  return button;
}

/** Notice in a panel when dynamic data did not load: the static parts still work. */
function dynamicNotice(text) {
  return h('div', { className: 'notice', role: 'status' },
    h('p', null, text), retryButton(`retry-${state.panel.view ?? 'panel'}`));
}

async function loadDynamic(meta) {
  const v = meta.dynamic_generated_at;
  const [dynamic, stats, quality] = await Promise.all([
    fetchJson('dynamic.json', v), fetchJson('network_stats.json', v), fetchJson('quality.json', v),
  ]);
  return { dynamic, stats, quality };
}

// ---------------------------------------------------------------------------
// Map and markers
// ---------------------------------------------------------------------------

function initMap() {
  const map = L.map('map', {
    center: CONFIG.map.center,
    zoom: CONFIG.map.zoom,
    minZoom: CONFIG.tiles.minZoom,
    maxZoom: CONFIG.tiles.maxZoom,
    keyboard: true,
    zoomControl: false,
  });
  L.control.zoom({ zoomInTitle: 'Przybliż', zoomOutTitle: 'Oddal' }).addTo(map);
  L.tileLayer(CONFIG.tiles.url, {
    attribution: CONFIG.tiles.attribution,
    minZoom: CONFIG.tiles.minZoom,
    maxZoom: CONFIG.tiles.maxZoom,
    keepBuffer: CONFIG.tiles.keepBuffer,
    updateWhenZooming: false,
  }).addTo(map);
  const clusters = L.markerClusterGroup({
    chunkedLoading: true,
    maxClusterRadius: CONFIG.map.clusterRadius,
    showCoverageOnHover: false,
    spiderfyOnMaxZoom: true,
    iconCreateFunction: clusterIcon,
  });
  // Keyboard: Enter/Space on a focused cluster zooms in (or spiderfies at max zoom), like a click.
  clusters.on('clusterkeydown', (event) => {
    if (!isActivationKey(event.originalEvent)) return;
    event.originalEvent.preventDefault();
    const cluster = event.layer;
    if (map.getZoom() >= map.getMaxZoom()) cluster.spiderfy();
    else cluster.zoomToBounds({ padding: [20, 20] });
    map.getContainer().focus();
  });
  map.addLayer(clusters);
  state.map = map;
  state.clusters = clusters;
}

function isActivationKey(event) {
  return event && (event.key === 'Enter' || event.key === ' ');
}

function clusterIcon(cluster) {
  const n = cluster.getChildCount();
  const size = n < 10 ? 'small' : n < 100 ? 'medium' : 'large';
  const label = h('span', null, String(n),
    h('span', { className: 'sr-only' }, ` ${plural(n, 'lokalizacja', 'lokalizacje', 'lokalizacji')} — przybliż`));
  return L.divIcon({ html: label, className: `cluster cluster-${size}`, iconSize: L.point(40, 40) });
}

const iconCache = new Map();
/** Selected marker above the others (riseOnHover adds 250). */
const SELECTED_Z_OFFSET = 10000;

function markerIcon(status, suspect, selected = false) {
  const key = `${status}:${suspect}:${selected}`;
  if (!iconCache.has(key)) {
    // The icon element is the (invisible) touch area; the visible dot is drawn by CSS (::after) — P20.
    const size = selected ? CONFIG.marker.selectedHit : CONFIG.marker.hit;
    iconCache.set(key, L.divIcon({
      className: `marker marker-${status}${suspect ? ' marker-suspect' : ''}${selected ? ' marker-selected' : ''}`,
      iconSize: L.point(size, size),
    }));
  }
  return iconCache.get(key);
}

function markerTitle(record) {
  const selected = state.selectedKey === record.key ? ' (wybrana)' : '';
  return `${record.props.name || 'Lokalizacja bez nazwy'} — ${STATUS_TEXT[record.status]}${selected}`;
}

/** Re-apply icon and title (status or selection changed). DivIcon reuses the element, so focus stays. */
function refreshMarker(record) {
  const marker = state.markers.get(record.key);
  if (!marker) return;
  const selected = state.selectedKey === record.key;
  marker.options.title = markerTitle(record);
  marker.setIcon(markerIcon(record.status, record.props.suspect === true, selected));
  // Leaflet sets `title` only on a new icon element; a reused DivIcon element keeps the old one.
  const el = marker.getElement();
  if (el) el.title = marker.options.title;
  marker.setZIndexOffset(selected ? SELECTED_Z_OFFSET : 0);
}

/** Highlight the marker of the station in the panel (null: none); the previous one loses the highlight. */
function selectMarker(key) {
  const previous = state.selectedKey;
  if (previous === key) return;
  state.selectedKey = key;
  for (const k of [previous, key]) {
    const record = k == null ? null : state.recordsByKey.get(k);
    if (record) refreshMarker(record);
  }
}

/** Markers are created with status "unknown"; updateMarkerStatuses() recolours them when dynamic.json arrives. */
function buildMarkers() {
  for (const record of state.records) {
    record.status = 'unknown';
    const marker = L.marker([record.lat, record.lon], {
      icon: markerIcon(record.status, record.props.suspect === true),
      title: markerTitle(record),
      keyboard: true,
      riseOnHover: true,
    });
    marker.on('click', () => openStation(record.key, marker.getElement() ?? null));
    marker.on('keydown', (event) => {
      if (isActivationKey(event.originalEvent)) {
        event.originalEvent.preventDefault();
        openStation(record.key, marker.getElement() ?? null);
      }
    });
    state.markers.set(record.key, marker);
  }
}

function updateMarkerStatuses() {
  const { nowMs } = state.now;
  for (const record of state.records) {
    const status = model.stationStatus(record, state.data.dynamic.points, nowMs, CONFIG.statusMaxAgeMin);
    if (status === record.status) continue;
    record.status = status;
    refreshMarker(record);
  }
}

function applyFilters() {
  const visible = model.filterStations(state.records, state.prefs.filters);
  state.clusters.clearLayers();
  state.clusters.addLayers(visible.map((record) => state.markers.get(record.key)));
  state.visibleCount = visible.length;
  const counter = $('filter-count');
  if (counter) counter.textContent = visibleText();
  updateToolbarLabels();
}

/** Toolbar labels with state: "Moje pakiety · 2" (P03/P16) and "Filtry (1)" (P17). */
function updateToolbarLabels() {
  if (!state.prefs) return;
  const label = (view, text, count, sr, format) => {
    const button = $('toolbar').querySelector(`[data-view="${view}"]`);
    if (!button) return;
    clear(button);
    append(button, [text, count > 0
      ? [h('span', { 'aria-hidden': 'true' }, format(count)), h('span', { className: 'sr-only' }, `, ${sr}: ${count}`)]
      : null]);
    button.classList.toggle('tool-active', count > 0);
  };
  label('packages', 'Moje pakiety', model.selectedPlanCount(state.prefs.tariffs, state.tariffs), 'wybrane', (n) => ` · ${n}`);
  label('filters', 'Filtry', model.activeFilterCount(state.prefs.filters), 'aktywne', (n) => ` (${n})`);
}

/** Short confirmation at the bottom of the screen, announced by screen readers (role=status). */
function toast(text) {
  const el = $('toast');
  if (!el) return;
  el.textContent = text;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    el.textContent = '';
  }, 4000);
}

function visibleText() {
  return `Widoczne lokalizacje: ${formatNumber(state.visibleCount, 0, 0)} z ${formatNumber(state.records.length, 0, 0)}.`;
}

// ---------------------------------------------------------------------------
// Preferences
// ---------------------------------------------------------------------------

function persist() {
  const ok = savePrefs(state.storage, CONFIG, state.prefs);
  state.storageError = ok ? null : 'save';
  const note = $('storage-note');
  if (note) note.textContent = storageText();
}

function storageText() {
  if (!state.storage || state.storageError) {
    return 'Nie udało się zapisać ustawień w pamięci przeglądarki — działają do zamknięcia strony.';
  }
  return 'Ustawienia zapisują się tylko w tej przeglądarce (localStorage).';
}

function engineOptions() {
  return { ...state.engine, kwh: state.prefs.kwh, carPowerKw: state.prefs.carPower, userTariffIds: state.prefs.tariffs };
}

// ---------------------------------------------------------------------------
// Panel
// ---------------------------------------------------------------------------

function setExpanded(view) {
  for (const button of document.querySelectorAll('.tool[data-view]')) {
    button.setAttribute('aria-expanded', String(button.dataset.view === view));
  }
}

/** Station links: #stacja=pool:1001 (shareable; read once on load, kept in sync with the panel). */
const HASH_PREFIX = 'stacja=';
const HASH_RE = /^#stacja=((?:pool|station):\d{1,12})$/;

function setHash(hash) {
  try {
    window.history.replaceState(null, '', hash || window.location.pathname + window.location.search);
  } catch {
    // History API unavailable (e.g. sandboxed frame): the link just does not update.
  }
}

function openFromHash() {
  const match = HASH_RE.exec(window.location.hash);
  const record = match ? state.recordsByKey.get(match[1]) : null;
  if (!record) return;
  openStation(record.key, null);
  revealOnMap(record);
}

/** Pixel offset of the map area not covered by the panel: {dx, dy} (half the panel size). */
function panelOffset() {
  const panel = $('panel');
  if (panel.hidden) return { dx: 0, dy: 0 };
  const mapRect = state.map.getContainer().getBoundingClientRect();
  const rect = panel.getBoundingClientRect();
  if (rect.width < mapRect.width * 0.9) return { dx: rect.width / 2, dy: 0 }; // side panel
  return { dx: 0, dy: rect.height / 2 }; // bottom drawer
}

/** Centre the map on a station in the part of the map not covered by the panel. */
function showOnMap(record) {
  const map = state.map;
  const zoom = Math.max(map.getZoom(), CONFIG.map.focusZoom);
  const size = map.getSize();
  const { dx, dy } = panelOffset();
  if (dx * 2 >= size.x || dy * 2 >= size.y) {
    map.setView([record.lat, record.lon], zoom);
    return;
  }
  const target = map.project([record.lat, record.lon], zoom).add([dx, dy]);
  map.setView(map.unproject(target, zoom), zoom);
}

/**
 * Make the station's marker visible: when it is inside a cluster, zoom in
 * (or spiderfy at max zoom) with markercluster's zoomToShowLayer, then centre
 * it next to the panel. Zooming in never re-clusters a marker, so showOnMap
 * (zoom >= focusZoom) keeps it visible.
 */
function revealOnMap(record) {
  const marker = state.markers.get(record.key);
  // __parent is set once markercluster has placed the marker (chunkedLoading may still be running).
  if (marker && state.clusters.hasLayer(marker) && marker.__parent) {
    state.clusters.zoomToShowLayer(marker, () => showOnMap(record));
  } else {
    showOnMap(record);
  }
}

/** Centre of the visible (not covered) part of the map. */
function visibleCenter() {
  const size = state.map.getSize();
  const { dx, dy } = panelOffset();
  const point = L.point(Math.max(0, size.x / 2 - dx), Math.max(0, size.y / 2 - dy));
  return state.map.containerPointToLatLng(point);
}

/** Panel heading: a string, or {title, subtitle} (station: network, then location name in smaller type). */
function setPanelTitle(heading) {
  const el = $('panel-title');
  if (typeof heading === 'string') {
    el.textContent = heading;
    return;
  }
  clear(el);
  append(el, [
    h('span', { className: 'panel-title-main' }, heading.title),
    heading.subtitle ? [h('span', { className: 'sr-only' }, ', '), h('span', { className: 'panel-subtitle' }, heading.subtitle)] : null,
  ]);
}

function openPanel(view, title, opener) {
  if (view !== 'station' && state.panel.stationKey) {
    setHash('');
    state.panel.stationKey = null;
    selectMarker(null);
  }
  const panel = $('panel');
  if (state.panel.view === 'nearby' && view !== 'nearby') removeNearbyLayers();
  hideWelcome();
  state.panel.view = view;
  if (opener !== undefined) state.panel.opener = opener;
  setPanelTitle(title);
  clear($('panel-body'));
  // A new view starts at the top (the nearby list may have been scrolled to its results).
  $('panel-body').scrollTop = 0;
  panel.hidden = false;
  panel.dataset.view = view;
  document.body.classList.add('panel-open');
  setExpanded(view);
  return $('panel-body');
}

function focusPanelTitle() {
  $('panel-title').focus({ preventScroll: false });
}

function closePanel() {
  if (state.panel.view == null) return;
  if (state.panel.view === 'nearby') removeNearbyLayers();
  $('panel').hidden = true;
  document.body.classList.remove('panel-open');
  state.panel.view = null;
  if (state.panel.stationKey) setHash('');
  state.panel.stationKey = null;
  selectMarker(null);
  setExpanded(null);
  const opener = state.panel.opener;
  state.panel.opener = null;
  if (opener && document.contains(opener)) opener.focus();
  else $('toolbar').focus();
}

/** Re-render a container keeping focus on the control with the same id. */
function rerender(container, render) {
  const activeId = document.activeElement?.id || null;
  clear(container);
  render(container);
  if (activeId) {
    const el = document.getElementById(activeId);
    if (el && container.contains(el)) el.focus();
  }
}

function openView(view, opener) {
  // Stations and tariffs are enough for every view; prices/statuses may still be missing (P21).
  if (!state.engine) return;
  if (view === 'packages') renderPackages(opener);
  else if (view === 'filters') renderFilters(opener);
  else if (view === 'nearby') renderNearby(opener);
  else if (view === 'about') renderAbout(opener);
  focusPanelTitle();
}

// ---------------------------------------------------------------------------
// Shared controls
// ---------------------------------------------------------------------------

function kwhControl(id, onChange) {
  const { min, max, step } = CONFIG.kwh;
  const label = h('label', { for: id }, `Energia w sesji: ${state.prefs.kwh} kWh`);
  const input = h('input', {
    id, type: 'range', min, max, step, value: String(state.prefs.kwh), 'aria-valuetext': `${state.prefs.kwh} kWh`,
  });
  let frame = 0;
  input.addEventListener('input', () => {
    const value = Number(input.value);
    state.prefs.kwh = value;
    label.textContent = `Energia w sesji: ${value} kWh`;
    input.setAttribute('aria-valuetext', `${value} kWh`);
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(onChange);
  });
  input.addEventListener('change', persist);
  return h('div', { className: 'field' }, label, input);
}

function select(id, labelText, options, value, onChange) {
  const el = h('select', { id },
    options.map(([v, text]) => h('option', { value: String(v) }, text)));
  el.value = String(value);
  el.addEventListener('change', () => onChange(el.value));
  return h('div', { className: 'field' }, h('label', { for: id }, labelText), el);
}

// ---------------------------------------------------------------------------
// Station panel — "najpierw odpowiedź" (UX-R1, P01)
//
// Order (phone drawer, first screen = switch + answer card):
//   warnings → AC/DC switch (+ connector when prices depend on it) → answer card
//   → kWh slider → point choice, status, connectors → address accordion
//   → price table (mine, then others) → break-even → disclaimer.
// ---------------------------------------------------------------------------

function openStation(key, opener, pointId = null) {
  const record = state.recordsByKey.get(key);
  if (!record || !state.engine) return;
  if (state.dynStatus === 'loading' && !state.data) {
    // Prices not loaded yet: open as soon as dynamic.json arrives (or fails).
    state.pending = { key, opener, pointId };
    return;
  }
  if (state.panel.stationKey !== key || pointId != null) {
    state.panel.pointId = pointId;
    state.panel.connectors = {};
  }
  const body = openPanel('station', model.stationHeading(record.props, state.engine.networksById), opener);
  state.panel.stationKey = key;
  selectMarker(key);
  setHash(`#${HASH_PREFIX}${key}`);
  renderStation(body, record);
  focusPanelTitle();
}

/** Address as an accordion header (collapsed); details: network, operator, directions, opening hours. */
function stationDetails(p) {
  const network = model.networkName(p.network_id, state.engine.networksById);
  const hours = formatOpeningHours(p.opening_hours);
  return h('details', { className: 'station-info' },
    h('summary', { className: 'station-address' },
      p.address || p.city || 'Adres nieznany',
      h('span', { className: 'sr-only' }, ' — szczegóły lokalizacji')),
    h('div', { className: 'station-meta' },
      h('p', null, network ? `Sieć: ${network}` : 'Operator spoza obsługiwanych sieci'),
      h('p', null, `Operator: ${p.operator_name || 'brak danych'}`),
      p.directions ? h('p', { className: 'station-directions' }, `Dojazd: ${p.directions}`) : null,
      hours.length === 1
        ? h('p', null, `Godziny otwarcia: ${hours[0]}`)
        : [h('p', null, 'Godziny otwarcia:'), h('ul', { className: 'hours' }, hours.map((line) => h('li', null, line)))]));
}

/** Radio list of points (fewer than CONFIG.pointSelectFrom); arrows move between them natively. */
function pointRadios(choices, selectedId, onChange) {
  return h('fieldset', { className: 'point-choice' },
    h('legend', null, `Punkt ładowania (${choices.length})`),
    choices.map((choice) => {
      const id = `point-${choice.id}`;
      const input = h('input', { type: 'radio', name: 'point', id, value: String(choice.id), checked: choice.id === selectedId });
      input.addEventListener('change', () => {
        if (input.checked) onChange(choice.id);
      });
      return h('div', { className: 'radio' }, input,
        h('label', { for: id }, h('span', { className: `dot dot-${choice.status}`, 'aria-hidden': 'true' }), choice.label));
    }));
}

/**
 * Everything the station panel shows for the selected point, current and
 * connector: {point, current, options, connectors, connector, connectorChoice,
 * adhoc, ctx, ranked, rows, unavailable, split, answer, priced}.
 * priced = false when dynamic data is missing (static panel, P21).
 */
function stationView(record) {
  const points = record.props.points ?? [];
  const point = points.find((pt) => pt.id === state.panel.pointId) ?? null;
  const view = { point, current: null, options: [], connectors: [], connector: null, connectorChoice: false, priced: false };
  if (!point) return view;
  view.current = model.defaultCurrent(point.currents, state.prefs.current);
  view.options = model.currentOptions(point);
  if (view.current == null) return view;
  view.connectors = model.connectorOptions(point, view.current);
  view.connector = view.connectors[0]?.connector ?? null;
  if (!state.data) return view;
  const dyn = state.data.dynamic.points[String(point.id)];
  view.adhoc = dyn?.adhoc ?? [];
  view.ctx = pointContext(record.props, point);
  if (model.pricesDependOnConnector(view.ctx, view.current, view.adhoc, state.tariffs, state.engine)) {
    const chosen = view.connectors.find((o) => o.key === state.panel.connectors[view.current]) ?? view.connectors[0];
    view.connector = chosen.connector;
    view.connectorKey = chosen.key;
    view.connectorChoice = true;
  }
  view.ranked = rankTariffs(view.ctx, view.current, view.adhoc, state.tariffs, { ...engineOptions(), connector: view.connector });
  const built = model.buildPriceRows(view.ranked, {
    tariffsById: state.engine.tariffsById, adhocEntries: view.adhoc, nowMs: state.now.nowMs, adhocOldDays: CONFIG.adhocOldDays,
  });
  view.rows = built.rows;
  view.unavailable = built.unavailable;
  view.split = model.splitPriceRows(view.rows);
  const breakEvenContext = { ...state.engine, point: view.ctx, current: view.current, connector: view.connector, adhocPrices: view.adhoc };
  view.answer = model.stationAnswer(view.rows, view.unavailable, {
    hasPackages: state.prefs.tariffs.length > 0,
    breakEven: (tariffId, baselineId) => breakEvenKwhPerMonth(tariffId, baselineId, breakEvenContext),
  });
  view.priced = true;
  return view;
}

function renderStation(body, record) {
  const p = record.props;
  const points = p.points ?? [];
  const dynPoints = state.data?.dynamic.points ?? null;
  if (state.panel.pointId == null || !points.some((pt) => pt.id === state.panel.pointId)) {
    state.panel.pointId = model.defaultPointId(points, dynPoints, state.now.nowMs, CONFIG.statusMaxAgeMin);
  }
  if (p.suspect) {
    body.append(h('p', { className: 'warn', role: 'note' },
      'Uwaga: położenie tej lokalizacji w EIPA wygląda na błędne (współrzędne poza Polską lub zamienione).'));
  }
  if (p.closed_until) body.append(h('p', { className: 'warn' }, `Zamknięte do ${formatDateTime(p.closed_until)}.`));
  if (!state.data) {
    body.append(dynamicNotice('Ceny i statusy są chwilowo niedostępne. Poniżej punkty, złącza i adres tej lokalizacji.'));
  }

  const topBox = h('div', { className: 'station-top' });
  const pointsBox = h('div', { className: 'station-points' });
  const pricesBox = h('div', { className: 'station-prices' });
  let view = stationView(record);
  const update = (what) => {
    const scroll = body.scrollTop;
    view = stationView(record);
    rerender(topBox, (box) => renderStationTop(box, view, update));
    if (what !== 'kwh') rerender(pointsBox, (box) => renderPointDetails(box, record, view, update));
    rerender(pricesBox, (box) => renderPrices(box, view));
    body.scrollTop = scroll;
  };
  renderStationTop(topBox, view, update);
  renderPointDetails(pointsBox, record, view, update);
  renderPrices(pricesBox, view);
  append(body, [
    topBox,
    state.data ? kwhControl('station-kwh', () => update('kwh')) : null,
    pointsBox,
    stationDetails(p),
    pricesBox,
    h('p', { className: 'disclaimer' },
      'Ceny orientacyjne, liczone z danych EIPA i ręcznie weryfikowanych cenników. Przed ładowaniem sprawdź cenę w aplikacji lub na ładowarce.'),
  ]);
}

/** AC/DC switch: radio group styled as segments (arrows switch, the choice is remembered). */
function currentSwitch(options, current, onChange) {
  return h('fieldset', { className: 'segmented' },
    h('legend', { className: 'sr-only' }, 'Rodzaj prądu'),
    options.map((option) => {
      const id = `current-${option.current}`;
      const input = h('input', { type: 'radio', name: 'current', id, value: option.current, checked: option.current === current });
      input.addEventListener('change', () => {
        if (input.checked) onChange(option.current);
      });
      return [input, h('label', { for: id }, option.label)];
    }));
}

/** Top of the station panel: AC/DC switch, connector (when prices depend on it) and the answer card. */
function renderStationTop(box, view, update) {
  if (!view.point) {
    box.append(h('p', null, 'Ta lokalizacja nie ma punktów ładowania ze złączami w EIPA.'));
    return;
  }
  // Without prices (dynamic data missing) the switch would change nothing: points and connectors are below.
  if (view.current == null || !state.data) return;
  const controls = h('div', { className: 'station-controls' });
  if (view.options.length > 1) {
    controls.append(currentSwitch(view.options, view.current, (value) => {
      state.prefs.current = value;
      persist();
      update();
    }));
  } else {
    controls.append(h('p', { className: 'current-only' }, `${CURRENT_TEXT[view.current]} · ${view.options[0]?.label ?? ''}`));
  }
  if (view.connectorChoice) {
    controls.append(select(`connector-${view.current}`, 'Złącze (ceny zależą od złącza)',
      view.connectors.map((o) => [o.key, o.label]), view.connectorKey, (value) => {
        state.panel.connectors[view.current] = value;
        update();
      }));
  }
  box.append(controls);
  if (view.priced) box.append(answerCard(view));
}

function answerCard(view) {
  const texts = model.answerTexts(view.answer, state.prefs.kwh);
  const minutes = view.ranked[0]?.minutes;
  const connector = view.connector;
  const meta = `${view.current}, złącze ${connector ? `${connectorText(connector.type)} ${formatKw(connector.power_kw)}` : '–'}, `
    + `auto ${formatKw(state.prefs.carPower[view.current])}: sesja ${state.prefs.kwh} kWh trwa ${formatMinutes(minutes)}.`;
  let prompt = null;
  if (texts.prompt) {
    const button = h('button', { type: 'button', className: 'button button-primary', id: 'answer-packages' }, 'Wybierz moje pakiety');
    button.addEventListener('click', () => openView('packages', $('toolbar').querySelector('[data-view="packages"]')));
    prompt = h('div', { className: 'answer-prompt' }, h('p', null, texts.prompt), button);
  }
  return h('section', { className: 'answer', 'aria-labelledby': 'answer-heading' },
    h('h3', { id: 'answer-heading', className: 'sr-only' }, `Ile zapłacisz (${view.current})`),
    texts.headline ? h('p', { className: 'answer-headline' }, texts.headline) : null,
    texts.value ? h('p', { className: 'answer-value' }, texts.value) : null,
    texts.lines.map((line) => h('p', { className: `answer-line answer-${line.kind}` },
      h('span', { className: 'answer-label' }, line.label), ' ', line.text)),
    prompt,
    h('p', { className: 'answer-meta' }, meta));
}

/** Point choice, status and connectors of the selected point. */
function renderPointDetails(box, record, view, update) {
  const points = record.props.points ?? [];
  const dynPoints = state.data?.dynamic.points ?? null;
  const choosePoint = (id) => {
    state.panel.pointId = id;
    state.panel.connectors = {};
    update();
  };
  const mode = model.pointChoiceMode(points.length, CONFIG.pointSelectFrom);
  if (mode !== 'none') {
    const choices = model.pointChoices(points, dynPoints, state.now.nowMs, CONFIG.statusMaxAgeMin);
    box.append(mode === 'radio'
      ? pointRadios(choices, state.panel.pointId, choosePoint)
      : select('point-select', `Punkt ładowania (${points.length})`, choices.map((c) => [c.id, c.label]), state.panel.pointId,
        (value) => choosePoint(Number(value))));
  }
  const point = view.point;
  if (!point) return;
  const st = dynPoints
    ? model.pointStatusLine(dynPoints[String(point.id)], state.now.nowMs, CONFIG.statusMaxAgeMin)
    : { status: 'unknown', text: 'Status: chwilowo niedostępny' };
  append(box, [
    h('p', { className: `status status-${st.status}` }, st.text),
    h('p', { className: 'connectors' }, `Złącza: ${(point.connectors ?? []).map((c) => (
      `${connectorText(c.type)} ${formatKw(c.power_kw)} ${c.current}${c.cable_attached ? ' (z kablem)' : ''}`
    )).join('; ')}`),
  ]);
}

function renderPrices(box, view) {
  if (!view.priced) return;
  const hasPackages = state.prefs.tariffs.length > 0;
  const section = h('section', { className: 'current-section', 'aria-labelledby': 'prices-heading' },
    h('h3', { id: 'prices-heading' }, `Wszystkie ceny — ${CURRENT_TEXT[view.current]}`));
  const { mine, others } = view.split;
  section.append(h('h4', null, hasPackages ? 'Twoje opcje' : 'Bez umowy (ad hoc)'));
  section.append(mine.length ? priceTable(mine, 'mine', hasPackages
    ? `Twoje taryfy i cena bez umowy, od najtańszej sesji ${state.prefs.kwh} kWh`
    : `Cena bez umowy, sesja ${state.prefs.kwh} kWh`) : h('p', null, 'Brak ceny bez umowy na tym punkcie.'));
  if (others.length) {
    section.append(h('h4', { className: 'others-heading' }, 'Inne taryfy na tym punkcie'));
    section.append(h('p', { className: 'hint' }, hasPackages
      ? 'Wymagają aplikacji lub abonamentu, których nie zaznaczono w „Moich pakietach”. Najpierw bez opłaty stałej, potem abonamenty; koszt sesji nie obejmuje opłaty miesięcznej.'
      : 'Wymagają aplikacji lub abonamentu. Najpierw bez opłaty stałej, potem abonamenty; koszt sesji nie obejmuje opłaty miesięcznej.'));
    section.append(priceTable(others, 'others', `Inne taryfy, sesja ${state.prefs.kwh} kWh`));
  }
  const footnotes = view.rows.filter((r) => r.asterisk);
  if (footnotes.length > 0) {
    section.append(h('p', { className: 'footnote' },
      '* Koszt nie obejmuje opłaty minutowej z EIPA, której nie umiemy zinterpretować',
      footnotes[0].asteriskTexts.length ? `: ${footnotes[0].asteriskTexts.join('; ')}` : '', '.'));
  }
  if (view.unavailable.length > 0) {
    section.append(h('details', { className: 'unavailable' },
      h('summary', null, `Taryfy niedostępne na tym punkcie (${view.unavailable.length})`),
      h('ul', null, view.unavailable.map((u) => h('li', null, `${u.title}${u.mine ? ' (moja)' : ''}: ${u.reason}`)))));
  }
  section.append(renderBreakEven(view.ctx, view.current, view.adhoc, view.connector));
  box.append(section);
}

function priceTable(rows, kind, caption) {
  const header = h('tr', null, ['Taryfa', 'Cena energii', 'Opłaty', `Koszt ${state.prefs.kwh} kWh`]
    .map((text) => h('th', { scope: 'col' }, text)));
  const body = rows.map((row) => {
    const nameCell = h('td', { 'data-label': 'Taryfa' },
      h('span', { className: 'tariff-name' }, row.title),
      row.mine && !row.isAdhoc ? h('span', { className: 'badge badge-mine' }, '★ moja') : null,
      row.promoUntil ? h('span', { className: 'badge badge-promo' }, `promocja do ${row.promoUntil}`) : null,
      !row.mine && row.monthlyFee > 0 ? h('span', { className: 'badge badge-sub' }, 'wymaga abonamentu') : null,
      h('span', { className: 'tariff-sub' }, row.subtitle),
      row.notes.length ? h('ul', { className: 'notes' }, row.notes.map((n) => h('li', null, n))) : null,
      row.sourceUrl ? h('span', { className: 'tariff-source' }, externalLink(row.sourceUrl, 'źródło cennika')) : null);
    const costCell = row.suspect
      ? h('td', { 'data-label': `Koszt ${state.prefs.kwh} kWh`, className: 'cost cost-uncertain' },
        '—', h('span', { className: 'cost-note' }, 'cena niepewna — sprawdź u operatora'))
      : h('td', { 'data-label': `Koszt ${state.prefs.kwh} kWh`, className: 'cost' }, row.cost, row.asterisk ? '*' : '',
        !row.mine && row.monthlyFeeText ? h('span', { className: 'cost-fee' }, `${row.monthlyFeeText} abonamentu`) : null);
    const classes = [row.mine && kind === 'mine' ? 'mine' : '', row.grey ? 'grey' : '', row.suspect ? 'suspect' : ''].join(' ').trim();
    return h('tr', { className: classes || null },
      nameCell,
      h('td', { 'data-label': 'Cena energii', className: 'price' }, row.perKwh),
      h('td', { 'data-label': 'Opłaty', className: 'fees' }, row.fees.length ? row.fees.join('; ') : 'brak'),
      costCell);
  });
  return h('div', { className: 'table-wrap' },
    h('table', { className: `prices prices-${kind}` },
      h('caption', null, caption),
      h('thead', null, header), h('tbody', null, body)));
}

function renderBreakEven(ctx, current, adhoc, connector) {
  const result = model.breakEvenRows(ctx, current, adhoc, state.tariffs, {
    engine: state.engine, connector, networkStats: state.data.stats, userTariffIds: state.prefs.tariffs,
  });
  const box = h('div', { className: 'break-even' }, h('h4', null, `Czy abonament się opłaca? (${current}, względem ceny ad hoc)`));
  if (result.rows.length === 0) {
    box.append(h('p', null, 'Żaden abonament z naszej listy nie obejmuje tego punktu.'));
    return box;
  }
  box.append(h('ul', null, result.rows.map((row) => h('li', { className: row.mine ? 'mine' : null },
    h('strong', null, row.title), ` (${row.provider}, ${row.monthlyFee}/mies.${row.mine ? ', moja' : ''})`,
    row.sameAsNetwork
      ? [h('br'), `Na tym punkcie i w całej sieci: ${row.atPointText}`]
      : [h('br'), `Na tym punkcie: ${row.atPointText}`, h('br'), `${result.networkLabel}: ${row.atNetworkText}`]))));
  return box;
}

// ---------------------------------------------------------------------------
// "Moje pakiety"
// ---------------------------------------------------------------------------

function tariffDetails(tariff, today, withVerification) {
  const details = [kindText(tariff.kind)];
  if (tariff.monthly_fee > 0) details.push(`${formatPln(tariff.monthly_fee)}/mies.`);
  if (tariff.valid_from > today) details.push(`obowiązuje od ${formatDate(tariff.valid_from)}`);
  if (tariff.valid_to && tariff.valid_to < today) details.push('już nie obowiązuje');
  if (withVerification) details.push(`weryfikacja ${formatDate(tariff.verified_at)}`);
  const freshness = tariffFreshness(tariff, state.now.nowIso);
  if (freshness && FRESHNESS_TEXT[freshness.status]) details.push(FRESHNESS_TEXT[freshness.status]);
  return details.join(' · ');
}

/**
 * "Moje pakiety" (P16): plans grouped by provider; a promotion is a sub-item
 * of its plan, selected together with it (the engine applies it only within
 * its dates). The verification date is shown once per provider when shared.
 */
function renderPackages(opener) {
  const body = openPanel('packages', 'Moje pakiety', opener);
  const today = localDate(state.now.nowIso);
  body.append(h('p', null, 'Zaznacz aplikacje i abonamenty, z których korzystasz. Cena bez umowy (ad hoc) jest zawsze uwzględniana.'));
  if (!state.data && state.dynStatus === 'error') {
    body.append(dynamicNotice('Ceny i statusy na mapie są chwilowo niedostępne, ale wybór pakietów działa i zapisze się.'));
  }
  const onChange = () => {
    persist();
    updateToolbarLabels();
    const n = model.selectedPlanCount(state.prefs.tariffs, state.tariffs);
    toast(n > 0 ? `Zapisano — wybrane pakiety: ${n}. Ceny je uwzględniają.` : 'Zapisano — bez pakietów, pokazujemy ceny bez umowy.');
  };
  const groups = model.packageGroups(state.tariffs).map((group) => h('fieldset', { className: 'tariff-group' },
    h('legend', null, group.provider),
    group.verifiedAt ? h('p', { className: 'hint group-verified' }, `Cenniki zweryfikowane ${formatDate(group.verifiedAt)}`) : null,
    group.plans.map((plan) => {
      const tariff = plan.tariff;
      const id = `tariff-${tariff.id}`;
      const input = h('input', { type: 'checkbox', id, checked: model.planSelected(plan, state.prefs.tariffs) });
      input.addEventListener('change', () => {
        state.prefs.tariffs = model.setPlanSelected(state.prefs.tariffs, plan, input.checked);
        onChange();
      });
      const promos = plan.variants.map((variant) => {
        const active = !(variant.valid_from > today) && !(variant.valid_to && variant.valid_to < today);
        // "Energia Plus — promocja 15 lat (DC −15%)" → "15 lat (DC −15%)" under the plan.
        const name = (variant.name.startsWith(tariff.name) ? variant.name.slice(tariff.name.length) : variant.name)
          .replace(/^\s*[—–-]\s*/, '').replace(/^promocja\s+/i, '') || variant.name;
        let when = 'zakończona';
        if (active) when = `do ${formatDate(variant.valid_to)}, uwzględniana automatycznie`;
        else if (variant.valid_from > today) when = `od ${formatDate(variant.valid_from)}, uwzględniana automatycznie`;
        return h('span', { className: 'tariff-promo' }, h('span', { className: 'badge badge-promo' }, 'promocja'), ` ${name} — ${when}`);
      });
      return h('div', { className: 'check' }, input,
        h('label', { for: id }, h('span', { className: 'tariff-name' }, tariff.name),
          h('span', { className: 'tariff-sub' }, tariffDetails(tariff, today, !group.verifiedAt)),
          promos));
    })));
  append(body, groups);

  const carFields = model.CURRENTS.map((current) => {
    const id = `car-${current}`;
    const [min, max] = CONFIG.carPowerLimits[current];
    const input = h('input', { id, type: 'number', inputmode: 'decimal', min, max, step: '0.1', value: String(state.prefs.carPower[current]) });
    input.addEventListener('change', () => {
      const value = Number(input.value);
      if (Number.isFinite(value) && value >= min && value <= max) {
        state.prefs.carPower[current] = value;
        input.removeAttribute('aria-invalid');
        persist();
      } else {
        input.setAttribute('aria-invalid', 'true');
      }
    });
    return h('div', { className: 'field' }, h('label', { for: id }, `Maks. moc ładowania auta ${current} (kW, ${min}–${max})`), input);
  });
  body.append(h('fieldset', null, h('legend', null, 'Moje auto'), carFields,
    h('p', { className: 'hint' }, 'Moc auta służy do szacowania czasu sesji (opłaty za czas i postój).')));
  body.append(h('p', { id: 'storage-note', className: 'hint', role: 'status' }, storageText()));
}

// ---------------------------------------------------------------------------
// Filters
// ---------------------------------------------------------------------------

function renderFilters(opener) {
  const body = openPanel('filters', 'Filtry', opener);
  const f = state.prefs.filters;
  const message = h('p', { id: 'filter-message', className: 'hint', role: 'status' });
  const change = () => {
    persist();
    applyFilters();
  };
  // AC and DC can never be switched off together (P17): the last one stays checked with a message.
  const currentBox = (key, label) => {
    const input = h('input', { type: 'checkbox', id: `filter-${key}`, checked: f[key] });
    input.addEventListener('change', () => {
      const result = model.toggleCurrentFilter(state.prefs.filters, key, input.checked);
      if (result.blocked) {
        input.checked = true;
        message.textContent = 'Musi zostać zaznaczony co najmniej jeden rodzaj prądu (AC lub DC).';
        return;
      }
      message.textContent = '';
      Object.assign(f, result.filters);
      change();
    });
    return h('div', { className: 'check' }, input, h('label', { for: `filter-${key}` }, label));
  };
  body.append(h('fieldset', null, h('legend', null, 'Rodzaj prądu'),
    currentBox('ac', 'AC (prąd przemienny)'), currentBox('dc', 'DC (prąd stały, szybkie)'), message));
  body.append(select('filter-power', 'Minimalna moc złącza', CONFIG.powerFilterOptions.map((kw) => [kw, kw === 0 ? 'dowolna' : `co najmniej ${kw} kW`]),
    f.minPowerKw, (value) => {
      f.minPowerKw = Number(value);
      change();
    }));
  const networks = [['all', 'wszystkie'], ...[...Object.values(state.engine.networksById)].map((n) => [n.id, n.name]),
    [model.NO_NETWORK, 'inne (operatorzy spoza listy sieci)']];
  body.append(select('filter-network', 'Sieć', networks, f.network, (value) => {
    f.network = value;
    change();
  }));
  body.append(h('p', { id: 'filter-count', role: 'status' }, visibleText()));
  const reset = h('button', { type: 'button', id: 'filter-reset', className: 'button' }, 'Wyczyść filtry');
  reset.addEventListener('click', () => {
    Object.assign(f, model.DEFAULT_FILTERS);
    change();
    renderFilters(state.panel.opener);
    $('filter-reset')?.focus();
  });
  body.append(h('div', { className: 'buttons' }, reset));
}

// ---------------------------------------------------------------------------
// "Najtaniej w okolicy"
// ---------------------------------------------------------------------------

function nearbyCenter() {
  if (state.nearby.geo) return { ...state.nearby.geo, source: 'geo' };
  const c = visibleCenter();
  return { lat: c.lat, lon: c.lng, source: 'map' };
}

/** Remove the search circle and the numbered result pins from the map. */
function removeNearbyLayers() {
  if (state.nearby.circle) {
    state.nearby.circle.remove();
    state.nearby.circle = null;
  }
  if (state.nearby.pins) {
    state.nearby.pins.remove();
    state.nearby.pins = null;
  }
}

/**
 * "Najtaniej w okolicy" (P05, P18). The location button is first; after an
 * explicit search (location, "Szukaj wokół środka mapy") the results are
 * scrolled into view and get the focus, and the summary is announced once
 * (#nearby-status) — moving the map refreshes the list silently.
 */
function renderNearby(opener) {
  const body = openPanel('nearby', 'Najtaniej w okolicy', opener);
  if (!state.nearby.current) state.nearby.current = state.prefs.filters.dc || !state.prefs.filters.ac ? 'DC' : 'AC';
  if (!state.data) {
    body.append(dynamicNotice(state.dynStatus === 'loading'
      ? 'Wczytywanie cen… Wyniki pojawią się po wczytaniu.'
      : 'Ceny są chwilowo niedostępne, więc nie da się policzyć najtańszych ładowarek.'));
    return;
  }
  const results = h('div', { id: 'nearby-results' });
  const status = h('p', { id: 'nearby-status', className: 'sr-only', role: 'status' });
  const refresh = () => rerender(results, fillNearbyResults);
  const showResults = () => {
    refresh();
    status.textContent = state.nearby.summary ?? '';
    const heading = $('nearby-results-heading');
    if (heading) {
      heading.scrollIntoView({ block: 'start' });
      heading.focus({ preventScroll: true });
    }
  };
  const geoButton = h('button', { type: 'button', id: 'nearby-geo', className: 'button button-primary' }, 'Użyj mojej lokalizacji');
  const mapButton = h('button', { type: 'button', id: 'nearby-map', className: 'button' }, 'Szukaj wokół środka mapy');
  const geoAvailable = 'geolocation' in navigator && window.isSecureContext;
  if (!geoAvailable) geoButton.disabled = true;
  geoButton.addEventListener('click', () => {
    state.nearby.message = 'Ustalanie lokalizacji…';
    status.textContent = state.nearby.message;
    refresh();
    navigator.geolocation.getCurrentPosition((position) => {
      // Kept in memory only for this page view — never stored (PLAN §6 WP5).
      state.nearby.geo = { lat: position.coords.latitude, lon: position.coords.longitude };
      state.nearby.message = '';
      refresh();
      if (state.nearby.circle) {
        const { dx, dy } = panelOffset();
        state.map.fitBounds(state.nearby.circle.getBounds(), { paddingBottomRight: [dx * 2, dy * 2] });
      }
      showResults();
    }, (error) => {
      state.nearby.geo = null;
      state.nearby.explicit = true;
      state.nearby.message = error.code === 1
        ? 'Nie udostępniono lokalizacji — szukam wokół środka mapy.'
        : 'Nie udało się ustalić lokalizacji — szukam wokół środka mapy.';
      showResults();
    }, { enableHighAccuracy: false, timeout: 15000, maximumAge: 300000 });
  });
  mapButton.addEventListener('click', () => {
    state.nearby.geo = null;
    state.nearby.explicit = true;
    state.nearby.message = '';
    showResults();
  });
  body.append(h('div', { className: 'buttons' }, geoButton, mapButton));
  if (!geoAvailable) body.append(h('p', { className: 'hint' }, 'Geolokalizacja jest niedostępna w tej przeglądarce lub na stronie bez HTTPS.'));
  const options = h('div', { className: 'nearby-options' },
    select('nearby-current', 'Prąd', [['DC', 'DC (szybkie)'], ['AC', 'AC']], state.nearby.current, (value) => {
      state.nearby.current = value;
      refresh();
    }),
    select('nearby-radius', 'Promień', CONFIG.radiiKm.map((r) => [r, `${r} km`]), state.prefs.radiusKm, (value) => {
      state.prefs.radiusKm = Number(value);
      persist();
      refresh();
    }));
  body.append(options);
  body.append(kwhControl('nearby-kwh', refresh));
  body.append(h('p', { className: 'hint' }, 'Lokalizacja jest pobierana tylko po kliknięciu i nie jest nigdzie zapisywana. Wyniki uwzględniają Twoje pakiety i cenę ad hoc.'));
  body.append(status, results);
  fillNearbyResults(results);
}

/** Numbered pin of a nearby result (number = position in the list). */
function nearbyPin(item, index) {
  const name = item.record.props.name || 'Lokalizacja bez nazwy';
  const pin = L.marker([item.record.lat, item.record.lon], {
    icon: L.divIcon({ className: 'nearby-pin', html: h('span', null, String(index + 1)), iconSize: L.point(28, 28) }),
    title: `${index + 1}. ${name}`,
    keyboard: false,
    zIndexOffset: 5000,
  });
  pin.on('click', () => {
    openStation(item.record.key, $('toolbar').querySelector('[data-view="nearby"]'), item.point.id);
    revealOnMap(item.record);
  });
  return pin;
}

function fillNearbyResults(container) {
  const center = nearbyCenter();
  const radius = state.prefs.radiusKm;
  const current = state.nearby.current;
  removeNearbyLayers();
  container.append(h('h3', { id: 'nearby-results-heading', tabindex: '-1' }, 'Wyniki'));
  if (state.nearby.message) container.append(h('p', { className: 'warn' }, state.nearby.message));
  if (!model.nearbyShouldSearch({
    zoom: state.map.getZoom(), minZoom: CONFIG.nearbyMinZoom, hasGeo: Boolean(state.nearby.geo), explicit: state.nearby.explicit,
  })) {
    state.nearby.summary = '';
    container.append(h('p', { className: 'nearby-intro' },
      'Użyj swojej lokalizacji albo przybliż mapę do miejsca, w którym chcesz ładować — pokażemy najtańsze ładowarki '
      + `w promieniu ${radius} km dla Twoich pakietów.`));
    return;
  }
  state.nearby.circle = L.circle([center.lat, center.lon], { radius: radius * 1000, className: 'nearby-circle', interactive: false })
    .addTo(state.map);
  const { results, considered, priced, suspectSkipped } = model.cheapestNearby(state.records, center, radius, {
    current,
    kwh: state.prefs.kwh,
    carPowerKw: state.prefs.carPower,
    userTariffIds: state.prefs.tariffs,
    tariffs: state.tariffs,
    engine: state.engine,
    dynamicPoints: state.data.dynamic.points,
    limit: CONFIG.nearbyLimit,
  });
  const where = center.source === 'geo' ? 'Twojej lokalizacji' : 'środka mapy';
  const summary = `${radius} km od ${where}: ${considered} ${plural(considered, 'lokalizacja', 'lokalizacje', 'lokalizacji')} z ${current}, `
    + `z ceną dla Twoich taryf: ${priced}. Koszt sesji ${state.prefs.kwh} kWh.`;
  state.nearby.summary = results.length ? `${summary} Najtaniej: ${results[0].record.props.name || 'lokalizacja bez nazwy'}.` : summary;
  append(container, [
    h('p', { className: 'nearby-summary' }, summary),
    suspectSkipped > 0
      ? h('p', { className: 'hint' }, `Pominięto ${suspectSkipped} ${plural(suspectSkipped, 'lokalizację', 'lokalizacje', 'lokalizacji')} z podejrzaną ceną w EIPA (widoczne w panelu stacji).`)
      : null,
  ]);
  if (results.length === 0) {
    container.append(h('p', null, 'Brak wyników. Przesuń mapę, zwiększ promień albo zmień prąd.'));
    return;
  }
  const tariffTitle = (entry) => {
    if (entry.tariff_id === ADHOC_TARIFF_ID) return 'bez umowy (ad hoc)';
    const t = state.engine.tariffsById.get(entry.tariff_id);
    return t ? `${t.name} (${t.provider})` : entry.tariff_id;
  };
  const pins = L.layerGroup();
  const pinList = results.map((item, i) => nearbyPin(item, i).addTo(pins));
  pins.addTo(state.map);
  state.nearby.pins = pins;
  const highlight = (i, on) => {
    const el = pinList[i]?.getElement();
    if (el) el.classList.toggle('nearby-pin-active', on);
  };
  container.append(h('ol', { className: 'nearby-list' }, results.map((item, i) => {
    const button = h('button', { type: 'button', className: 'linklike nearby-name' }, item.record.props.name || 'Lokalizacja bez nazwy');
    button.addEventListener('click', () => {
      openStation(item.record.key, $('toolbar').querySelector('[data-view="nearby"]'), item.point.id);
      revealOnMap(item.record);
    });
    const asterisk = item.entry.price.reason === 'adhoc_time_fee_uninterpreted' ? '*' : '';
    const li = h('li', null, button,
      h('span', { className: 'nearby-detail' },
        `${model.nearbyResultInfo(item, current, state.engine.networksById, state.data.dynamic.points, state.now.nowMs, CONFIG.statusMaxAgeMin)}`
        + ` · ${formatDistanceKm(item.distanceKm)}`),
      h('span', { className: 'nearby-price' },
        h('strong', null, `${formatEntryCost(item.entry)}${asterisk}`),
        ` · ${formatPerKwh(item.entry.price)} · ${tariffTitle(item.entry)}`),
      item.record.props.suspect ? h('span', { className: 'warn small' }, 'położenie niepewne') : null);
    for (const [type, on] of [['mouseenter', true], ['mouseleave', false], ['focusin', true], ['focusout', false]]) {
      li.addEventListener(type, () => highlight(i, on));
    }
    return li;
  })));
  if (results.some((r) => r.entry.price.reason === 'adhoc_time_fee_uninterpreted')) {
    container.append(h('p', { className: 'footnote' }, '* bez opłaty minutowej, której nie umiemy zinterpretować — szczegóły w panelu stacji.'));
  }
  container.append(h('p', { className: 'hint' }, 'Numery na liście odpowiadają numerom na mapie.'));
}

function onMapMoved() {
  if (state.panel.view !== 'nearby' || state.nearby.geo || !state.data) return;
  clearTimeout(state.nearby.timer);
  state.nearby.timer = setTimeout(() => {
    const results = $('nearby-results');
    if (results && state.panel.view === 'nearby') rerender(results, fillNearbyResults);
  }, 300);
}

// ---------------------------------------------------------------------------
// "O danych", footer, banner
// ---------------------------------------------------------------------------

function renderAbout(opener) {
  const body = openPanel('about', 'O danych', opener);
  const meta = state.meta;
  const quality = state.data?.quality ?? null;
  const notes = model.qualityNotes(quality);
  const counts = quality?.counts ?? {};
  const overview = state.data ? model.statusOverview(state.data.dynamic.points, state.now.nowMs, CONFIG.statusMaxAgeMin) : null;
  append(body, [
    h('p', null, `Lokalizacje i ceny ad hoc: EIPA (Ewidencja Infrastruktury Paliw Alternatywnych, UDT), stan na ${formatDateTime(meta.stations_generated_at)}.`),
    state.data
      ? h('p', null, `Plik z cenami i statusami: ${formatDateTime(meta.dynamic_generated_at)}`,
        overview?.newestTs ? `; najnowszy status punktu zmierzono ${formatDateTime(overview.newestTs)}.` : '.')
      : dynamicNotice('Ceny i statusy są chwilowo niedostępne.'),
    h('p', null, `Na mapie: ${formatNumber(counts.features ?? state.records.length, 0, 0)} lokalizacji`,
      counts.points != null ? `, ${formatNumber(counts.points, 0, 0)} punktów ładowania.` : '.'),
    notes.skippedPoints
      ? h('p', null, `Nie pokazujemy ${formatNumber(notes.skippedPoints, 0, 0)} ${plural(notes.skippedPoints, 'punktu', 'punktów', 'punktów')} ładowania, `
        + 'dla których EIPA nie podaje żadnego złącza (bez złącza nie da się ustalić prądu ani ceny). '
        + 'W pełnych danych dotyczy to głównie stacji Tesla Supercharger — sprawa otwarta.')
      : null,
    notes.messages.length ? h('ul', { className: 'notes' }, notes.messages.map((m) => h('li', null, m))) : null,
    h('p', null, 'Ceny pakietowe liczy przeglądarka z ręcznie weryfikowanych cenników (data weryfikacji przy każdej taryfie). Ceny są orientacyjne; statusy wolny/zajęty mogą być opóźnione, a status starszy niż '
      + `${CONFIG.statusMaxAgeMin} min pokazujemy jako nieznany.`),
    h('p', null, 'Prywatność: bez kont i cookies. Wybrane pakiety zapisują się tylko w tej przeglądarce (localStorage). Lokalizację pobieramy tylko po kliknięciu i jej nie zapisujemy. Kafelki mapy pobierane są z serwerów OpenStreetMap.'),
    h('p', null, 'Źródła: ', externalLink('https://eipa.udt.gov.pl/', 'EIPA (UDT)'), ', mapa © ',
      externalLink('https://www.openstreetmap.org/copyright', 'autorzy OpenStreetMap'), ', biblioteki Leaflet i Leaflet.markercluster.'),
  ]);
}

function renderFooterAndBanner() {
  const meta = state.meta;
  const quality = state.data?.quality ?? null;
  $('footer-data').textContent = `Dane: EIPA (UDT), stan na ${formatDateTime(meta.stations_generated_at)}`;
  const messages = [];
  const staleHours = model.stationsStaleHours(meta, state.now.nowMs, CONFIG.stationsMaxAgeHours);
  if (staleHours != null) {
    messages.push(`Dane o stacjach są nieaktualne: ostatnia aktualizacja ${formatDateTime(meta.stations_generated_at)} (ponad ${CONFIG.stationsMaxAgeHours} h temu).`);
  }
  if (quality) {
    const notes = model.qualityNotes(quality);
    if (notes.forcePublish || !notes.ok) messages.push('Dane opublikowano mimo ostrzeżeń kontroli jakości — mogą być niepełne.');
  }
  if (state.now.overridden) messages.push(`Tryb testowy: czas strony ustawiony na ${formatDateTime(state.now.nowIso)}.`);
  const banner = $('banner');
  banner.textContent = messages.join(' ');
  banner.hidden = messages.length === 0;
}

/** Legend note when most statuses are unknown (P12): the colours are not worth much then. */
function updateLegendNote() {
  const note = $('legend-note');
  if (!note) return;
  const overview = state.data ? model.statusOverview(state.data.dynamic.points, state.now.nowMs, CONFIG.statusMaxAgeMin) : null;
  if (!overview || overview.unknownShare <= 0.8) {
    note.hidden = true;
    return;
  }
  note.textContent = `Statusy z EIPA są zwykle starsze niż ${CONFIG.statusMaxAgeMin} min, więc większość znaczników jest szara (nieznany).`;
  note.hidden = false;
}

// ---------------------------------------------------------------------------
// First visit (P03)
// ---------------------------------------------------------------------------

function showWelcome() {
  if ($('welcome')) return;
  const choose = h('button', { type: 'button', id: 'welcome-packages', className: 'button button-primary' }, 'Wybierz moje pakiety');
  const skip = h('button', { type: 'button', id: 'welcome-skip', className: 'button' }, 'Pomiń');
  const card = h('section', { id: 'welcome', className: 'welcome', 'aria-labelledby': 'welcome-title' },
    h('h2', { id: 'welcome-title' }, 'Ile zapłacisz na ładowarce?'),
    h('p', null, 'Pokażemy, ile zapłacisz z Twoimi aplikacjami i abonamentami. Wybierz, z czego korzystasz.'),
    h('div', { className: 'buttons' }, choose, skip));
  choose.addEventListener('click', () => {
    dismissWelcome();
    openView('packages', $('toolbar').querySelector('[data-view="packages"]'));
  });
  skip.addEventListener('click', () => {
    dismissWelcome();
    $('toolbar').querySelector('[data-view="packages"]').focus();
  });
  document.querySelector('.layout').append(card);
}

/** Close the first-visit card for good (remembered in localStorage with the preferences). */
function dismissWelcome() {
  $('welcome')?.remove();
  if (!state.prefs.onboarded) {
    state.prefs.onboarded = true;
    persist();
  }
}

/** Hide the card for this page view (a panel was opened) without remembering it. */
function hideWelcome() {
  $('welcome')?.remove();
}

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------

function bindUi() {
  for (const button of document.querySelectorAll('[data-view]')) {
    button.addEventListener('click', () => {
      const view = button.dataset.view;
      if (state.panel.view === view) closePanel();
      else openView(view, button);
    });
  }
  $('panel-close').addEventListener('click', closePanel);
  window.addEventListener('hashchange', () => {
    if (state.engine) openFromHash();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && state.panel.view != null) {
      event.preventDefault();
      closePanel();
    }
  });
}

function setLoading(children, alert = false) {
  const loading = $('loading');
  clear(loading);
  append(loading, [children]);
  if (alert) loading.setAttribute('role', 'alert');
  else loading.setAttribute('role', 'status');
  loading.hidden = false;
}

/** Dynamic data arrived: statuses on the markers, footer, pending station, open panel refreshed. */
function onDynamicLoaded(rest) {
  state.data = { meta: state.meta, ...rest };
  state.dynStatus = 'ok';
  updateMarkerStatuses();
  updateLegendNote();
  renderFooterAndBanner();
  $('loading').hidden = true;
}

async function fetchDynamic() {
  state.dynStatus = 'loading';
  let ok = true;
  try {
    onDynamicLoaded(await loadDynamic(state.meta));
  } catch (error) {
    ok = false;
    state.dynStatus = 'error';
    console.warn('Dynamic data load failed:', error);
    setLoading(['Nie udało się wczytać cen i statusów. Mapa, adresy i „Moje pakiety” działają. ', retryButton('retry-loading')], true);
  }
  // A station clicked while loading opens now — with prices, or with the static data and a notice (P21).
  if (state.pending) {
    const { key, opener, pointId } = state.pending;
    state.pending = null;
    openStation(key, opener, pointId);
  }
  return ok;
}

/** "Spróbuj ponownie" (P21): reload the dynamic files and refresh the open panel. */
async function retryDynamic() {
  if (state.dynStatus === 'loading') return;
  const view = state.panel.view;
  setLoading('Wczytywanie cen i statusów…');
  for (const button of document.querySelectorAll('[id^="retry-"]')) {
    button.disabled = true;
    button.textContent = 'Wczytywanie…';
  }
  const ok = await fetchDynamic();
  if (state.panel.view !== view) return;
  const opener = state.panel.opener;
  if (view === 'station' && state.panel.stationKey) {
    openStation(state.panel.stationKey, opener);
  } else if (view && view !== 'station') {
    openView(view, opener);
  }
  if (ok) toast('Wczytano ceny i statusy.');
}

async function main() {
  const fail = (text, error) => {
    setLoading(text, true);
    if (error) console.error('Data load failed:', error);
  };
  if (!L || !L.markerClusterGroup) {
    fail('Nie udało się wczytać biblioteki mapy.');
    return;
  }
  initMap();
  bindUi();
  let base;
  try {
    base = await loadStations();
  } catch (error) {
    fail('Nie udało się wczytać danych. Spróbuj odświeżyć stronę.', error);
    return;
  }
  state.meta = base.meta;
  state.tariffs = base.tariffsDoc.tariffs ?? [];
  state.engine = {
    now: state.now.nowIso,
    interpretation: base.interpretation,
    tariffsById: new Map(state.tariffs.map((t) => [t.id, t])),
    networksById: Object.fromEntries((base.networksDoc.networks ?? []).map((n) => [n.id, n])),
  };
  state.storage = getStorage(window);
  const loaded = loadPrefs(state.storage, CONFIG, state.tariffs.map((t) => t.id));
  state.prefs = loaded.prefs;
  state.storageError = loaded.error;
  // A plan always comes with its promotions (P16); older saves may hold only one of them.
  state.prefs.tariffs = model.expandPlanSelection(state.prefs.tariffs, state.tariffs);
  state.records = model.buildStations(base.stations);
  state.recordsByKey = new Map(state.records.map((r) => [r.key, r]));
  buildMarkers();
  applyFilters();
  renderFooterAndBanner();
  if (state.prefs.tariffs.length === 0 && !state.prefs.onboarded && !HASH_RE.test(window.location.hash)) showWelcome();
  setLoading('Wczytywanie cen i statusów…');

  const hadPending = state.pending != null;
  await fetchDynamic();
  state.map.on('moveend', onMapMoved);
  if (!hadPending && state.panel.view !== 'station') openFromHash();
  // A panel opened while prices were loading (nearby, about) is refreshed with them.
  if (state.data && (state.panel.view === 'nearby' || state.panel.view === 'about')) openView(state.panel.view, state.panel.opener);
  document.body.dataset.ready = 'true';
}

main();
