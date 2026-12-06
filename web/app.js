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
import { ADHOC_TARIFF_ID, localDate, pointContext, rankTariffs, tariffFreshness } from './pricing.js';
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
  nearby: { geo: null, circle: null, timer: null, message: '' },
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
  });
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
const MARKER_SIZE = 20;
const SELECTED_MARKER_SIZE = 30;
/** Selected marker above the others (riseOnHover adds 250). */
const SELECTED_Z_OFFSET = 10000;

function markerIcon(status, suspect, selected = false) {
  const key = `${status}:${suspect}:${selected}`;
  if (!iconCache.has(key)) {
    const size = selected ? SELECTED_MARKER_SIZE : MARKER_SIZE;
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
  if (state.panel.view === 'nearby' && view !== 'nearby') removeNearbyCircle();
  state.panel.view = view;
  if (opener !== undefined) state.panel.opener = opener;
  setPanelTitle(title);
  clear($('panel-body'));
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
  if (state.panel.view === 'nearby') removeNearbyCircle();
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
  if (!state.data) return;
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
// Station panel
// ---------------------------------------------------------------------------

function openStation(key, opener, pointId = null) {
  const record = state.recordsByKey.get(key);
  if (!record) return;
  if (!state.data) {
    // Prices not loaded yet: open as soon as dynamic.json arrives.
    state.pending = { key, opener };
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

function renderStation(body, record) {
  const p = record.props;
  body.append(stationDetails(p));
  if (p.suspect) {
    body.append(h('p', { className: 'warn', role: 'note' },
      'Uwaga: położenie tej lokalizacji w EIPA wygląda na błędne (współrzędne poza Polską lub zamienione).'));
  }
  if (p.closed_until) body.append(h('p', { className: 'warn' }, `Zamknięte do ${formatDateTime(p.closed_until)}.`));

  const points = p.points ?? [];
  if (state.panel.pointId == null || !points.some((pt) => pt.id === state.panel.pointId)) {
    state.panel.pointId = points[0]?.id ?? null;
  }
  const pointBox = h('div', { className: 'point-box' });
  const renderPoint = (box) => {
    const point = points.find((pt) => pt.id === state.panel.pointId);
    if (point) renderPointPrices(box, record, point);
  };
  const choosePoint = (id) => {
    state.panel.pointId = id;
    state.panel.connectors = {};
    rerender(pointBox, renderPoint);
  };
  const mode = model.pointChoiceMode(points.length, CONFIG.pointSelectFrom);
  if (mode !== 'none') {
    const choices = model.pointChoices(points, state.data.dynamic.points, state.now.nowMs, CONFIG.statusMaxAgeMin);
    body.append(mode === 'radio'
      ? pointRadios(choices, state.panel.pointId, choosePoint)
      : select('point-select', `Punkt ładowania (${points.length})`, choices.map((c) => [c.id, c.label]), state.panel.pointId,
        (value) => choosePoint(Number(value))));
  }
  body.append(kwhControl('station-kwh', () => rerender(pointBox, renderPoint)));
  body.append(pointBox);
  renderPoint(pointBox);
  body.append(h('p', { className: 'disclaimer' },
    'Ceny orientacyjne, liczone z danych EIPA i ręcznie weryfikowanych cenników. Przed ładowaniem sprawdź cenę w aplikacji lub na ładowarce.'));
}

function renderPointPrices(box, record, point) {
  const dyn = state.data.dynamic.points[String(point.id)];
  const st = model.describePointStatus(dyn, state.now.nowMs, CONFIG.statusMaxAgeMin);
  let statusLine = `Status: ${st.text}`;
  if (st.last) statusLine += ` (ostatni znany: ${st.last.text}, ${formatDateTime(st.last.ts)})`;
  append(box, [
    h('p', { className: `status status-${st.status}` }, statusLine),
    h('p', { className: 'connectors' }, `Złącza: ${(point.connectors ?? []).map((c) => (
      `${connectorText(c.type)} ${formatKw(c.power_kw)} ${c.current}${c.cable_attached ? ' (z kablem)' : ''}`
    )).join('; ')}`),
  ]);
  // One price table: the current last chosen by the user when the point has it, else DC (D-048).
  const current = model.defaultCurrent(point.currents, state.prefs.current);
  if (current == null) return;
  const refresh = () => rerender(box, (b) => renderPointPrices(b, record, point));
  box.append(renderCurrentSection(record, point, current, dyn?.adhoc ?? [], refresh));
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

function renderCurrentSection(record, point, current, adhoc, refresh) {
  const ctx = pointContext(record.props, point);
  const options = model.currentOptions(point);
  const both = options.length > 1;
  const section = h('section', { className: 'current-section', 'aria-labelledby': 'prices-heading' },
    h('h3', { id: 'prices-heading' }, both ? 'Ceny' : `Ceny — ${CURRENT_TEXT[current]}`));
  if (both) {
    section.append(currentSwitch(options, current, (value) => {
      state.prefs.current = value;
      persist();
      refresh();
    }));
  }
  const connectors = model.connectorOptions(point, current);
  let connector = connectors[0]?.connector ?? null;
  if (model.pricesDependOnConnector(ctx, current, adhoc, state.tariffs, state.engine)) {
    const chosen = connectors.find((o) => o.key === state.panel.connectors[current]) ?? connectors[0];
    connector = chosen.connector;
    section.append(select(`connector-${current}`, 'Złącze (ceny zależą od złącza)', connectors.map((o) => [o.key, o.label]),
      chosen.key, (value) => {
        state.panel.connectors[current] = value;
        refresh();
      }));
  }
  const ranked = rankTariffs(ctx, current, adhoc, state.tariffs, { ...engineOptions(), connector });
  const { rows, unavailable } = model.buildPriceRows(ranked, { tariffsById: state.engine.tariffsById, adhocEntries: adhoc });
  const minutes = ranked[0]?.minutes;
  section.append(h('p', { className: 'session-info' },
    `Sesja ${state.prefs.kwh} kWh, złącze ${connector ? `${connectorText(connector.type)} ${formatKw(connector.power_kw)}` : '–'}, `
    + `auto ${formatKw(state.prefs.carPower[current])}: czas ${formatMinutes(minutes)}.`));
  section.append(priceTable(rows, current));
  const footnotes = rows.filter((r) => r.asterisk);
  if (footnotes.length > 0) {
    section.append(h('p', { className: 'footnote' },
      '* Koszt nie obejmuje opłaty minutowej z EIPA, której nie umiemy zinterpretować',
      footnotes[0].asteriskTexts.length ? `: ${footnotes[0].asteriskTexts.join('; ')}` : '', '.'));
  }
  if (unavailable.length > 0) {
    section.append(h('details', { className: 'unavailable' },
      h('summary', null, `Taryfy niedostępne na tym punkcie (${unavailable.length})`),
      h('ul', null, unavailable.map((u) => h('li', null, `${u.title}${u.mine ? ' (moja)' : ''}: ${u.reason}`)))));
  }
  section.append(renderBreakEven(ctx, current, adhoc, connector));
  return section;
}

function priceTable(rows, current) {
  if (rows.length === 0) return h('p', null, 'Brak cen dla tego prądu.');
  const header = h('tr', null, ['Taryfa', 'Cena energii', 'Opłaty', `Koszt ${state.prefs.kwh} kWh`]
    .map((text) => h('th', { scope: 'col' }, text)));
  const body = rows.map((row) => {
    const nameCell = h('td', { 'data-label': 'Taryfa' },
      h('span', { className: 'tariff-name' }, row.title),
      row.mine && !row.isAdhoc ? h('span', { className: 'badge badge-mine' }, '★ moja') : null,
      row.promoUntil ? h('span', { className: 'badge badge-promo' }, `promocja do ${row.promoUntil}`) : null,
      h('span', { className: 'tariff-sub' }, row.subtitle),
      row.notes.length ? h('ul', { className: 'notes' }, row.notes.map((n) => h('li', null, n))) : null,
      row.sourceUrl ? h('span', { className: 'tariff-source' }, externalLink(row.sourceUrl, 'źródło cennika')) : null);
    return h('tr', { className: [row.mine ? 'mine' : '', row.grey ? 'grey' : ''].join(' ').trim() || null },
      nameCell,
      h('td', { 'data-label': 'Cena energii', className: 'price' }, row.perKwh),
      h('td', { 'data-label': 'Opłaty', className: 'fees' }, row.fees.length ? row.fees.join('; ') : 'brak'),
      h('td', { 'data-label': `Koszt ${state.prefs.kwh} kWh`, className: 'cost' }, row.cost, row.asterisk ? '*' : ''));
  });
  return h('div', { className: 'table-wrap' },
    h('table', { className: 'prices' },
      h('caption', null, `Ceny ${current} — od najtańszej sesji; moje pakiety wyróżnione`),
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
    h('br'), `Na tym punkcie: ${row.atPointText}`,
    h('br'), `${result.networkLabel}: ${row.atNetworkText}`))));
  return box;
}

// ---------------------------------------------------------------------------
// "Moje pakiety"
// ---------------------------------------------------------------------------

function renderPackages(opener) {
  const body = openPanel('packages', 'Moje pakiety', opener);
  const today = localDate(state.now.nowIso);
  const mine = new Set(state.prefs.tariffs);
  const byProvider = new Map();
  for (const tariff of state.tariffs) {
    if (tariff.kind === 'adhoc_override') continue;
    if (!byProvider.has(tariff.provider)) byProvider.set(tariff.provider, []);
    byProvider.get(tariff.provider).push(tariff);
  }
  body.append(h('p', null, 'Zaznacz taryfy, z których korzystasz. Ad hoc (bez umowy) jest zawsze uwzględniane.'));
  const groups = [...byProvider.entries()].map(([provider, list]) => h('fieldset', { className: 'tariff-group' },
    h('legend', null, provider),
    list.map((tariff) => {
      const id = `tariff-${tariff.id}`;
      const input = h('input', { type: 'checkbox', id, checked: mine.has(tariff.id) });
      input.addEventListener('change', () => {
        const set = new Set(state.prefs.tariffs);
        if (input.checked) set.add(tariff.id);
        else set.delete(tariff.id);
        state.prefs.tariffs = [...set];
        persist();
      });
      const details = [kindText(tariff.kind)];
      if (tariff.monthly_fee > 0) details.push(`${formatPln(tariff.monthly_fee)}/mies.`);
      if (tariff.valid_to) details.push(`promocja do ${formatDate(tariff.valid_to)}`);
      if (tariff.valid_from > today) details.push(`obowiązuje od ${formatDate(tariff.valid_from)}`);
      if (tariff.valid_to && tariff.valid_to < today) details.push('już nie obowiązuje');
      const freshness = tariffFreshness(tariff, state.now.nowIso);
      details.push(`weryfikacja ${formatDate(tariff.verified_at)}`);
      if (freshness && FRESHNESS_TEXT[freshness.status]) details.push(FRESHNESS_TEXT[freshness.status]);
      return h('div', { className: 'check' }, input,
        h('label', { for: id }, h('span', { className: 'tariff-name' }, tariff.name),
          h('span', { className: 'tariff-sub' }, details.join(' · '))));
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
  const change = () => {
    persist();
    applyFilters();
  };
  const checkbox = (key, label) => {
    const input = h('input', { type: 'checkbox', id: `filter-${key}`, checked: f[key] });
    input.addEventListener('change', () => {
      f[key] = input.checked;
      change();
    });
    return h('div', { className: 'check' }, input, h('label', { for: `filter-${key}` }, label));
  };
  body.append(h('fieldset', null, h('legend', null, 'Rodzaj prądu'),
    checkbox('ac', 'AC (prąd przemienny)'), checkbox('dc', 'DC (prąd stały, szybkie)')));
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
  if (!f.ac && !f.dc) body.append(h('p', { className: 'hint' }, 'Zaznacz AC lub DC, aby zobaczyć stacje.'));
}

// ---------------------------------------------------------------------------
// "Najtaniej w okolicy"
// ---------------------------------------------------------------------------

function nearbyCenter() {
  if (state.nearby.geo) return { ...state.nearby.geo, source: 'geo' };
  const c = visibleCenter();
  return { lat: c.lat, lon: c.lng, source: 'map' };
}

function removeNearbyCircle() {
  if (state.nearby.circle) {
    state.nearby.circle.remove();
    state.nearby.circle = null;
  }
}

function renderNearby(opener) {
  const body = openPanel('nearby', 'Najtaniej w okolicy', opener);
  if (!state.nearby.current) state.nearby.current = state.prefs.filters.dc || !state.prefs.filters.ac ? 'DC' : 'AC';
  const results = h('div', { id: 'nearby-results' });
  const refresh = () => rerender(results, fillNearbyResults);
  body.append(select('nearby-current', 'Prąd', [['DC', 'DC (szybkie)'], ['AC', 'AC']], state.nearby.current, (value) => {
    state.nearby.current = value;
    refresh();
  }));
  body.append(select('nearby-radius', 'Promień', CONFIG.radiiKm.map((r) => [r, `${r} km`]), state.prefs.radiusKm, (value) => {
    state.prefs.radiusKm = Number(value);
    persist();
    refresh();
  }));
  body.append(kwhControl('nearby-kwh', refresh));
  const geoButton = h('button', { type: 'button', id: 'nearby-geo', className: 'button' }, 'Użyj mojej lokalizacji');
  const mapButton = h('button', { type: 'button', id: 'nearby-map', className: 'button' }, 'Szukaj wokół środka mapy');
  const geoAvailable = 'geolocation' in navigator && window.isSecureContext;
  if (!geoAvailable) geoButton.disabled = true;
  geoButton.addEventListener('click', () => {
    state.nearby.message = 'Ustalanie lokalizacji…';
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
    }, (error) => {
      state.nearby.geo = null;
      state.nearby.message = error.code === 1
        ? 'Nie udostępniono lokalizacji — szukam wokół środka mapy.'
        : 'Nie udało się ustalić lokalizacji — szukam wokół środka mapy.';
      refresh();
    }, { enableHighAccuracy: false, timeout: 15000, maximumAge: 300000 });
  });
  mapButton.addEventListener('click', () => {
    state.nearby.geo = null;
    state.nearby.message = '';
    refresh();
  });
  body.append(h('div', { className: 'buttons' }, geoButton, mapButton));
  if (!geoAvailable) body.append(h('p', { className: 'hint' }, 'Geolokalizacja jest niedostępna w tej przeglądarce lub na stronie bez HTTPS.'));
  body.append(h('p', { className: 'hint' }, 'Lokalizacja jest pobierana tylko po kliknięciu i nie jest nigdzie zapisywana. Wyniki uwzględniają Twoje pakiety i cenę ad hoc.'));
  body.append(results);
  fillNearbyResults(results);
}

function fillNearbyResults(container) {
  const center = nearbyCenter();
  const radius = state.prefs.radiusKm;
  const current = state.nearby.current;
  removeNearbyCircle();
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
  append(container, [
    state.nearby.message ? h('p', { className: 'warn', role: 'status' }, state.nearby.message) : null,
    h('p', { role: 'status' }, `${radius} km od ${where}: ${considered} ${plural(considered, 'lokalizacja', 'lokalizacje', 'lokalizacji')} z ${current}, `
      + `z ceną dla Twoich taryf: ${priced}. Koszt sesji ${state.prefs.kwh} kWh.`),
    suspectSkipped > 0
      ? h('p', { className: 'hint' }, `Pominięto ${suspectSkipped} ${plural(suspectSkipped, 'lokalizację', 'lokalizacje', 'lokalizacji')} z podejrzaną ceną w EIPA (widoczne w panelu stacji).`)
      : null,
  ]);
  if (results.length === 0) {
    container.append(h('p', null, 'Brak wyników. Przesuń mapę, zwiększ promień albo zmień prąd.'));
    return;
  }
  const tariffTitle = (entry) => {
    if (entry.tariff_id === ADHOC_TARIFF_ID) return 'ad hoc';
    const t = state.engine.tariffsById.get(entry.tariff_id);
    return t ? `${t.name} (${t.provider})` : entry.tariff_id;
  };
  container.append(h('ol', { className: 'nearby-list' }, results.map((item) => {
    const button = h('button', { type: 'button', className: 'linklike nearby-name' }, item.record.props.name || 'Lokalizacja bez nazwy');
    button.addEventListener('click', () => {
      openStation(item.record.key, $('toolbar').querySelector('[data-view="nearby"]'), item.point.id);
      revealOnMap(item.record);
    });
    const asterisk = item.entry.price.reason === 'adhoc_time_fee_uninterpreted' ? '*' : '';
    return h('li', null, button,
      h('span', { className: 'nearby-detail' },
        `${formatDistanceKm(item.distanceKm)} · ${formatEntryCost(item.entry)}${asterisk} · ${formatPerKwh(item.entry.price)} · ${tariffTitle(item.entry)}`),
      item.record.props.suspect ? h('span', { className: 'warn small' }, 'położenie niepewne') : null);
  })));
  if (results.some((r) => r.entry.price.reason === 'adhoc_time_fee_uninterpreted')) {
    container.append(h('p', { className: 'footnote' }, '* bez opłaty minutowej, której nie umiemy zinterpretować — szczegóły w panelu stacji.'));
  }
}

function onMapMoved() {
  if (state.panel.view !== 'nearby' || state.nearby.geo) return;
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
  const { meta, quality } = state.data;
  const notes = model.qualityNotes(quality);
  const counts = quality?.counts ?? {};
  append(body, [
    h('p', null, `Lokalizacje i ceny ad hoc: EIPA (Ewidencja Infrastruktury Paliw Alternatywnych, UDT), stan na ${formatDateTime(meta.stations_generated_at)}; `
      + `ceny i statusy: ${formatDateTime(meta.dynamic_generated_at)}.`),
    h('p', null, `Na mapie: ${formatNumber(counts.features ?? state.records.length, 0, 0)} lokalizacji, ${formatNumber(counts.points ?? 0, 0, 0)} punktów ładowania.`),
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
  const { meta, quality } = state.data;
  $('footer-data').textContent = `Dane: EIPA (UDT), stan na ${formatDateTime(meta.stations_generated_at)}`;
  const messages = [];
  const staleHours = model.stationsStaleHours(meta, state.now.nowMs, CONFIG.stationsMaxAgeHours);
  if (staleHours != null) {
    messages.push(`Dane o stacjach są nieaktualne: ostatnia aktualizacja ${formatDateTime(meta.stations_generated_at)} (ponad ${CONFIG.stationsMaxAgeHours} h temu).`);
  }
  const notes = model.qualityNotes(quality);
  if (notes.forcePublish || !notes.ok) messages.push('Dane opublikowano mimo ostrzeżeń kontroli jakości — mogą być niepełne.');
  if (state.now.overridden) messages.push(`Tryb testowy: czas strony ustawiony na ${formatDateTime(state.now.nowIso)}.`);
  const banner = $('banner');
  banner.textContent = messages.join(' ');
  banner.hidden = messages.length === 0;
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
    if (state.data) openFromHash();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && state.panel.view != null) {
      event.preventDefault();
      closePanel();
    }
  });
}

async function main() {
  const loading = $('loading');
  const fail = (text, error) => {
    loading.textContent = text;
    loading.setAttribute('role', 'alert');
    loading.hidden = false;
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
  state.records = model.buildStations(base.stations);
  state.recordsByKey = new Map(state.records.map((r) => [r.key, r]));
  buildMarkers();
  applyFilters();
  loading.textContent = 'Wczytywanie cen i statusów…';

  let rest;
  try {
    rest = await loadDynamic(base.meta);
  } catch (error) {
    fail('Nie udało się wczytać cen. Spróbuj odświeżyć stronę.', error);
    return;
  }
  state.data = { meta: base.meta, ...rest };
  updateMarkerStatuses();
  state.map.on('moveend', onMapMoved);
  renderFooterAndBanner();
  loading.hidden = true;
  if (state.pending) {
    const { key, opener } = state.pending;
    state.pending = null;
    openStation(key, opener);
  } else {
    openFromHash();
  }
  document.body.dataset.ready = 'true';
}

main();
