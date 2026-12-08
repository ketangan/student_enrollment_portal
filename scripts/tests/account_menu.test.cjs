const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const filename = path.resolve(__dirname, '../../static/admin/account-menu.js');
const source = fs.readFileSync(filename, 'utf8');

function element() {
  return {attrs: {}, listeners: {}, hidden: true, focused: false,
    addEventListener(name, fn) { this.listeners[name] = fn; },
    setAttribute(key, value) { this.attrs[key] = value; },
    contains(target) { return target === this; },
    focus() { this.focused = true; }};
}
function page() {
  const document = element(), button = element(), panel = element();
  document.getElementById = id => id === 'user-menu-btn' ? button : panel;
  vm.runInNewContext(source, {document}, {filename});
  return {document, button, panel};
}
test('shared menu toggles, stays open inside, closes outside and restores focus with Escape', () => {
  const {document, button, panel} = page();
  button.listeners.click();
  assert.equal(panel.hidden, false);
  assert.equal(button.attrs['aria-expanded'], 'true');
  document.listeners.click({target: button});
  document.listeners.click({target: panel});
  document.listeners.keydown({key: 'Tab'});
  assert.equal(panel.hidden, false);
  document.listeners.keydown({key: 'Escape'});
  assert.equal(panel.hidden, true);
  assert.equal(button.focused, true);
  document.listeners.keydown({key: 'Escape'});
  button.listeners.click();
  button.listeners.click();
  assert.equal(panel.hidden, true);
  button.listeners.click();
  document.listeners.click({target: {}});
  assert.equal(panel.hidden, true);
});

