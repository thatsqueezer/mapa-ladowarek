/**
 * Minimal safe DOM builder. Text is always set with textContent / text nodes;
 * there is no way to pass HTML. Event-handler attributes, `style` and
 * `srcdoc` are refused, and `href` accepts only https: URLs or in-page
 * anchors (PLAN §4.0, §8 pt 6).
 *
 *   h('p', {className: 'note'}, 'Tekst z danych: ', name)
 *   h('a', {href: 'https://…', target: '_blank'}, 'źródło')
 */

import { safeHttpsUrl } from './model.js';

const FORBIDDEN_ATTR = /^(on|style$|srcdoc$|formaction$)/i;

function setProp(el, name, value) {
  if (value == null || value === false) return;
  if (name === 'className') {
    el.className = value;
  } else if (name === 'text') {
    el.textContent = String(value);
  } else if (name === 'dataset') {
    for (const [key, v] of Object.entries(value)) el.dataset[key] = String(v);
  } else if (name === 'href') {
    const href = typeof value === 'string' && value.startsWith('#') ? value : safeHttpsUrl(value);
    if (href) el.setAttribute('href', href);
  } else if (FORBIDDEN_ATTR.test(name)) {
    throw new Error(`h(): attribute ${name} is not allowed`);
  } else if (name === 'value' || name === 'checked' || name === 'disabled' || name === 'selected' || name === 'hidden') {
    el[name] = value;
  } else {
    el.setAttribute(name, value === true ? '' : String(value));
  }
}

/** Create an element; children: Node | string | number | null | array of those. */
export function h(tag, props, ...children) {
  const el = document.createElement(tag);
  if (props) for (const [name, value] of Object.entries(props)) setProp(el, name, value);
  append(el, children);
  return el;
}

/** Append children (strings become text nodes). */
export function append(parent, children) {
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false) continue;
    parent.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return parent;
}

/** Remove all children. */
export function clear(el) {
  el.replaceChildren();
  return el;
}

/** External link (https only; otherwise plain text). */
export function externalLink(url, text) {
  const href = safeHttpsUrl(url);
  if (!href) return document.createTextNode(text);
  return h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, text);
}
