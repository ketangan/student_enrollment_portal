const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const filename = path.resolve(__dirname, '../../static/pontora/disclosure.js');
const source = fs.readFileSync(filename, 'utf8');

// Minimal DOM: elements with attributes, parent links for contains/closest, and attribute queries.
function page() {
  const listeners = {};
  const all = [];
  function el(attrs = {}, parent = null) {
    const node = {attrs: {...attrs}, parent, focused: false,
      get id() { return this.attrs.id; },
      getAttribute(key) { return key in this.attrs ? this.attrs[key] : null; },
      setAttribute(key, value) { this.attrs[key] = String(value); },
      removeAttribute(key) { delete this.attrs[key]; },
      hasAttribute(key) { return key in this.attrs; },
      contains(other) { for (let n = other; n; n = n.parent) if (n === this) return true; return false; },
      closest(selector) { for (let n = this; n; n = n.parent) if (matches(n, selector)) return n; return null; },
      focus() { document.activeElement = this; this.focused = true; }};
    all.push(node);
    return node;
  }
  // Supports the selectors disclosure.js uses: [a], [a][b] and [a="v"].
  function matches(node, selector) {
    return [...selector.matchAll(/\[([\w-]+)(?:="([^"]*)")?\]/g)].every(
      ([, key, value]) => key in node.attrs && (value === undefined || node.attrs[key] === value));
  }
  const document = {activeElement: null,
    addEventListener(name, fn) { listeners[name] = fn; },
    getElementById(id) { return all.find((n) => n.attrs.id === id) || null; },
    querySelector(selector) { return all.find((n) => matches(n, selector)) || null; },
    querySelectorAll(selector) { return all.filter((n) => matches(n, selector)); }};
  vm.runInNewContext(source, {document}, {filename});
  return {el, document, click: (target) => listeners.click({target}), key: (k) => listeners.keydown({key: k})};
}

test('a toggle opens and closes its target and keeps aria-expanded in step', () => {
  const {el, click} = page();
  const button = el({'data-pt-toggle': 'details', 'aria-expanded': 'false'});
  const details = el({id: 'details'});
  click(button);
  assert.ok(details.hasAttribute('data-open'));
  assert.equal(button.attrs['aria-expanded'], 'true');
  click(button);
  assert.ok(!details.hasAttribute('data-open'));
  assert.equal(button.attrs['aria-expanded'], 'false');
});

test('a click on an icon inside the toggle still toggles', () => {
  const {el, click} = page();
  const button = el({'data-pt-toggle': 'details'});
  const icon = el({}, button);
  const details = el({id: 'details'});
  click(icon);
  assert.ok(details.hasAttribute('data-open'));
});

test('a toggle whose target is missing does nothing', () => {
  const {el, click} = page();
  const button = el({'data-pt-toggle': 'missing', 'aria-expanded': 'false'});
  click(button);
  assert.equal(button.attrs['aria-expanded'], 'false');
});

test('dismissible popovers close on an outside click but stay open for clicks inside', () => {
  const {el, click} = page();
  const button = el({'data-pt-toggle': 'menu'});
  const menu = el({id: 'menu', 'data-pt-dismiss': ''});
  const item = el({}, menu);
  click(button);
  click(item);
  assert.ok(menu.hasAttribute('data-open'));
  click(el());
  assert.ok(!menu.hasAttribute('data-open'));
  assert.equal(button.attrs['aria-expanded'], 'false');
});

test('opening one dismissible popover closes the other; plain disclosures are left alone', () => {
  const {el, click} = page();
  const navButton = el({'data-pt-toggle': 'nav'});
  const nav = el({id: 'nav', 'data-pt-dismiss': ''});
  const menuButton = el({'data-pt-toggle': 'menu'});
  const menu = el({id: 'menu', 'data-pt-dismiss': ''});
  const rowButton = el({'data-pt-toggle': 'row'});
  const row = el({id: 'row'});
  click(rowButton);
  click(navButton);
  click(menuButton);
  assert.ok(!nav.hasAttribute('data-open'));
  assert.ok(menu.hasAttribute('data-open'));
  assert.ok(row.hasAttribute('data-open'));
  click(el());
  assert.ok(row.hasAttribute('data-open'), 'an expanded row is not a popover');
});

test('Escape closes dismissible popovers and returns focus to the trigger only when focus was inside', () => {
  const {el, click, key, document} = page();
  const button = el({'data-pt-toggle': 'menu'});
  const menu = el({id: 'menu', 'data-pt-dismiss': ''});
  const item = el({}, menu);
  click(button);
  item.focus();
  key('Tab');
  assert.ok(menu.hasAttribute('data-open'));
  key('Escape');
  assert.ok(!menu.hasAttribute('data-open'));
  assert.equal(document.activeElement, button);

  click(button);
  const elsewhere = el();
  elsewhere.focus();
  key('Escape');
  assert.ok(!menu.hasAttribute('data-open'));
  assert.equal(document.activeElement, elsewhere);
});
