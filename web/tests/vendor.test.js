// WP5: vendored libraries match the recorded SHA-256 sums (docs/DECISIONS.md D-033)
// and come with their licence files.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, statSync } from 'node:fs';

const VENDOR = new URL('../vendor/', import.meta.url);

function listFiles(dir, prefix = '') {
  const out = [];
  for (const name of readdirSync(new URL(prefix, dir))) {
    const rel = `${prefix}${name}`;
    if (statSync(new URL(rel, dir)).isDirectory()) out.push(...listFiles(dir, `${rel}/`));
    else out.push(rel);
  }
  return out;
}

test('every vendored file is listed in SHA256SUMS with the right hash', () => {
  const sums = new Map(readFileSync(new URL('SHA256SUMS', VENDOR), 'utf8').trim().split('\n').map((line) => {
    const [hash, file] = line.split(/\s+\*?/);
    return [file, hash];
  }));
  const files = listFiles(VENDOR).filter((f) => f !== 'SHA256SUMS').sort();
  assert.deepEqual(files, [...sums.keys()].sort(), 'SHA256SUMS must list exactly the vendored files');
  for (const file of files) {
    const actual = createHash('sha256').update(readFileSync(new URL(file, VENDOR))).digest('hex');
    assert.equal(actual, sums.get(file), `${file}: SHA-256 mismatch`);
  }
});

test('licences and versions', () => {
  assert.match(readFileSync(new URL('leaflet-1.9.4/LICENSE', VENDOR), 'utf8'), /BSD 2-Clause/);
  assert.match(readFileSync(new URL('leaflet-1.9.4/leaflet.js', VENDOR), 'utf8').slice(0, 200), /Leaflet 1\.9\.4\b/);
  assert.match(readFileSync(new URL('leaflet.markercluster-1.5.3/MIT-LICENCE.txt', VENDOR), 'utf8'), /Permission is hereby granted/);
});

test('index.html loads the vendored files (no CDN)', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(html, /src="vendor\/leaflet-1\.9\.4\/leaflet\.js"/);
  assert.match(html, /href="vendor\/leaflet-1\.9\.4\/leaflet\.css"/);
  assert.match(html, /href="vendor\/leaflet\.markercluster-1\.5\.3\/MarkerCluster\.css"/);
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(app, /import '\.\/vendor\/leaflet\.markercluster-1\.5\.3\/src\/index\.js'/);
});

test('index.html modulepreloads every ES module of the page (and only existing files)', () => {
  const web = new URL('../', import.meta.url);
  const html = readFileSync(new URL('index.html', web), 'utf8');
  const preloaded = [...html.matchAll(/<link rel="modulepreload" href="([^"]+)">/g)].map((m) => m[1]).sort();
  const expected = ['config.js', 'pricing.js',
    ...readdirSync(new URL('ui/', web)).filter((f) => f.endsWith('.js')).map((f) => `ui/${f}`),
    ...readdirSync(new URL('vendor/leaflet.markercluster-1.5.3/src/', web)).map((f) => `vendor/leaflet.markercluster-1.5.3/src/${f}`),
  ].sort();
  assert.deepEqual(preloaded, expected);
});
