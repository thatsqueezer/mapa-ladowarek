// WP0 placeholder tests. Real pricing tests (fixtures/pricing-cases.json) arrive in WP4.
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

test('index.html declares a restrictive CSP', async () => {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8');
  const match = html.match(/<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]+)"/i);
  assert.ok(match, 'CSP meta tag is missing');
  const directives = new Map(
    match[1].split(';').map((d) => d.trim()).filter(Boolean).map((d) => {
      const [name, ...values] = d.split(/\s+/);
      return [name, values];
    }),
  );
  assert.deepEqual(directives.get('default-src'), ["'none'"]);
  assert.deepEqual(directives.get('script-src'), ["'self'"]);
  assert.deepEqual(directives.get('style-src'), ["'self'"]);
  assert.deepEqual(directives.get('connect-src'), ["'self'"]);
  assert.ok(directives.get('img-src')?.includes("'self'"), "img-src must allow 'self'");
  assert.ok(!match[1].includes('unsafe-'), 'CSP must not contain unsafe-* sources');
});

test('index.html loads no external scripts or styles', async () => {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8');
  assert.doesNotMatch(html, /<script[^>]+src="(https?:)?\/\//i);
  assert.doesNotMatch(html, /<link[^>]+href="(https?:)?\/\//i);
});
