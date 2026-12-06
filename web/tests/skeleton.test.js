// WP0 skeleton tests, CSP updated in WP5 (docs/DECISIONS.md D-007, D-034).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

test('pricing.js loads as an ES module', async () => {
  const mod = await import('../pricing.js');
  assert.equal(typeof mod, 'object');
});

test('config.js loads as an ES module', async () => {
  const mod = await import('../config.js');
  assert.equal(typeof mod, 'object');
});

async function cspDirectives() {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8');
  const match = html.match(/<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]+)"/i);
  assert.ok(match, 'CSP meta tag is missing');
  assert.ok(!match[1].includes('unsafe-'), 'CSP must not contain unsafe-* sources');
  return new Map(
    match[1].split(';').map((d) => d.trim()).filter(Boolean).map((d) => {
      const [name, ...values] = d.split(/\s+/);
      return [name, values];
    }),
  );
}

test('index.html declares a restrictive CSP', async () => {
  const directives = await cspDirectives();
  assert.deepEqual(directives.get('default-src'), ["'none'"]);
  assert.deepEqual(directives.get('script-src'), ["'self'"]);
  assert.deepEqual(directives.get('style-src'), ["'self'"]);
  assert.deepEqual(directives.get('connect-src'), ["'self'"]);
  assert.deepEqual(directives.get('base-uri'), ["'none'"]);
  assert.deepEqual(directives.get('form-action'), ["'none'"]);
  // 'self', data: (Leaflet's empty-tile GIF, D-034) and the tile host only.
  assert.deepEqual(directives.get('img-src'), ["'self'", 'data:', 'https://tile.openstreetmap.org']);
});

test('CSP img-src allows the tile host from config.js', async () => {
  const { CONFIG } = await import('../config.js');
  const directives = await cspDirectives();
  const tileOrigin = new URL(CONFIG.tiles.url.replace(/\{[a-z]\}/g, '0')).origin;
  assert.ok(CONFIG.tiles.url.startsWith('https://'), 'tiles must use https');
  assert.ok(directives.get('img-src').includes(tileOrigin), `img-src must include ${tileOrigin}`);
});

test('index.html is not indexed (PLAN §9 pt 1) and is in Polish', async () => {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(html, /<meta\s+name="robots"\s+content="noindex">/);
  assert.match(html, /<html lang="pl">/);
});

test('index.html loads no external scripts or styles', async () => {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8');
  assert.doesNotMatch(html, /<script[^>]+src="(https?:)?\/\//i);
  assert.doesNotMatch(html, /<link[^>]+href="(https?:)?\/\//i);
});
