// WP5: static checks that data never reaches HTML parsing (PLAN §4.0, §8 pt 6)
// and that index.html has no inline code/styles (CSP D-007/D-034).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';

const WEB = new URL('../', import.meta.url);

/** Our own browser code: app.js, config.js and web/ui/*.js (not vendor/, not tests/). */
function ownSources() {
  const files = ['app.js', 'config.js', 'pricing.js'];
  for (const name of readdirSync(new URL('ui/', WEB))) if (name.endsWith('.js')) files.push(`ui/${name}`);
  return files.map((file) => ({ file, code: readFileSync(new URL(file, WEB), 'utf8') }));
}

/** Code without comments, so documentation may mention the forbidden APIs. */
function stripComments(code) {
  return code.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/.*$/gm, '$1');
}

const FORBIDDEN = [
  [/\.innerHTML\b/, 'innerHTML'],
  [/\.outerHTML\b/, 'outerHTML'],
  [/insertAdjacentHTML/, 'insertAdjacentHTML'],
  [/document\.write/, 'document.write'],
  [/\.bindPopup\s*\(/, 'bindPopup'],
  [/\.bindTooltip\s*\(/, 'bindTooltip'],
  [/\.setContent\s*\(/, 'setContent (popup/tooltip HTML)'],
  [/createContextualFragment/, 'createContextualFragment'],
  [/DOMParser/, 'DOMParser'],
  [/\beval\s*\(/, 'eval'],
  [/new\s+Function\s*\(/, 'new Function'],
  [/setTimeout\s*\(\s*['"`]/, 'setTimeout with a string'],
  [/\bhtml\s*:\s*['"`]/, 'L.divIcon html string (use an Element)'],
  [/\.style\s*=|setAttribute\(\s*['"]style['"]/, 'style attribute (CSP style-src)'],
  [/\bon[a-z]+\s*=\s*['"`]|setAttribute\(\s*['"]on/, 'inline event handler'],
];

test('own JS never parses strings as HTML or code', () => {
  for (const { file, code } of ownSources()) {
    const stripped = stripComments(code);
    for (const [pattern, name] of FORBIDDEN) {
      assert.doesNotMatch(stripped, pattern, `${file}: forbidden ${name}`);
    }
  }
});

test('links from data go through safeHttpsUrl (h() href, externalLink)', () => {
  const dom = readFileSync(new URL('ui/dom.js', WEB), 'utf8');
  assert.match(dom, /safeHttpsUrl\(value\)/, 'h() must filter href through safeHttpsUrl');
  const app = stripComments(readFileSync(new URL('app.js', WEB), 'utf8'));
  // href is only ever set via h() props or externalLink(); never assigned directly.
  assert.doesNotMatch(app, /\.href\s*=/);
  assert.doesNotMatch(app, /setAttribute\(\s*['"]href/);
});

test('index.html: no inline scripts, event handlers or style attributes', () => {
  const html = readFileSync(new URL('index.html', WEB), 'utf8');
  for (const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
    assert.match(match[1], /\bsrc="/, 'inline <script> is blocked by the CSP');
    assert.equal(match[2].trim(), '', 'script with src must be empty');
  }
  assert.doesNotMatch(html, /<style\b/i, 'inline <style> is blocked by the CSP');
  assert.doesNotMatch(html, /\sstyle\s*=/i, 'style attributes are blocked by the CSP');
  assert.doesNotMatch(html, /\son[a-z]+\s*=/i, 'inline event handlers are blocked by the CSP');
});

test('style.css has no external resources', () => {
  const css = readFileSync(new URL('style.css', WEB), 'utf8');
  assert.doesNotMatch(css, /@import|url\(\s*['"]?(https?:)?\/\//i);
});

test('h() refuses dangerous attributes (fake DOM)', async () => {
  const created = [];
  const fakeEl = () => ({
    attrs: {}, children: [], dataset: {},
    setAttribute(name, value) { this.attrs[name] = value; },
    append(child) { this.children.push(child); },
    set textContent(v) { this.text = v; },
  });
  globalThis.Node = class {};
  globalThis.document = {
    createElement: () => { const el = fakeEl(); created.push(el); return el; },
    createTextNode: (text) => ({ text }),
  };
  try {
    const { h, externalLink } = await import('../ui/dom.js');
    const name = '<img src=x onerror=alert(1)>';
    const p = h('p', null, name);
    assert.deepEqual(p.children, [{ text: name }], 'strings become text nodes');
    assert.throws(() => h('div', { onclick: 'alert(1)' }), /not allowed/);
    assert.throws(() => h('div', { style: 'color:red' }), /not allowed/);
    assert.equal(h('a', { href: 'javascript:alert(1)' }).attrs.href, undefined);
    assert.equal(h('a', { href: 'https://example.com/' }).attrs.href, 'https://example.com/');
    assert.deepEqual(externalLink('http://example.com/', 'x'), { text: 'x' });
  } finally {
    delete globalThis.document;
    delete globalThis.Node;
  }
});
