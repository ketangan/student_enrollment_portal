const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/integrations/accounts.js', 'utf8');

test('account panels toggle independently, preserve drafts and restore focus without submitting', () => {
  let focused;
  function control(id, rename) {
    const attributes = {'aria-controls': id};
    const button = {textContent: rename ? 'Manage' : 'Add Square account',
      getAttribute: key => attributes[key], setAttribute: (key, value) => { attributes[key] = value; },
      hasAttribute: () => rename, focus: () => { focused = button; },
      addEventListener: (_, handler) => { button.click = handler; }};
    const input = {value: 'Unsaved name', focus: () => { focused = input; }};
    const close = {addEventListener: (_, handler) => { close.click = handler; }};
    const panel = {hidden: true, querySelector: () => input, querySelectorAll: () => rename ? [] : [close]};
    return {button, input, close, panel, attributes};
  }
  const add = control('add', false), manage = control('manage', true);
  vm.runInNewContext(source, {document: {
    querySelectorAll: () => [add.button, manage.button],
    getElementById: id => ({add, manage}[id].panel),
  }});
  add.button.click();
  assert.equal(add.panel.hidden, false);
  assert.equal(focused, add.input);
  assert.equal(add.attributes['aria-expanded'], 'true');
  manage.button.click();
  assert.equal(manage.button.textContent, 'Close');
  assert.equal(manage.panel.hidden, false);
  assert.equal(add.panel.hidden, false);
  manage.button.click();
  assert.equal(manage.panel.hidden, true);
  assert.equal(manage.button.textContent, 'Manage');
  assert.equal(focused, manage.button);
  add.close.click();
  assert.equal(add.panel.hidden, true);
  assert.equal(add.attributes['aria-expanded'], 'false');
  assert.equal(add.button.textContent, 'Add Square account');
  assert.equal(add.input.value, 'Unsaved name');
  assert.equal(focused, add.button);
});

test('pages without Square controls do not require panels', () => {
  vm.runInNewContext(source, {document: {querySelectorAll: () => []}});
});
