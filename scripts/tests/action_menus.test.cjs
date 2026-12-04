const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/action-menus.js', 'utf8');

function page() {
  const listeners = {};
  const menu = {open: true, focused: false,
    contains(target) { return target === this; },
    querySelector() { return {focus: () => { menu.focused = true; }}; }};
  const document = {
    addEventListener(name, handler) { listeners[name] = handler; },
    querySelectorAll() { return menu.open ? [menu] : []; }
  };
  vm.runInNewContext(source, {document});
  return {menu, listeners};
}

test('shared action menu works without a reservation workspace and closes outside', () => {
  const {menu, listeners} = page();
  listeners.click({target: menu});
  assert.equal(menu.open, true);
  listeners.click({target: {}});
  assert.equal(menu.open, false);
});

test('Escape closes the menu and restores focus; unrelated keys leave it open', () => {
  const {menu, listeners} = page();
  listeners.keydown({key: 'Tab'});
  assert.equal(menu.open, true);
  listeners.keydown({key: 'Escape'});
  assert.equal(menu.open, false);
  assert.equal(menu.focused, true);
  menu.focused = false;
  listeners.keydown({key: 'Escape'});
  assert.equal(menu.focused, false);
});
