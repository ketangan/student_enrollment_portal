const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/pontora/dialog.js', 'utf8');

function page() {
  let onClick;
  const dialog = {open: false, opened: 0, closed: 0,
    showModal() { this.open = true; this.opened += 1; }, close() { this.open = false; this.closed += 1; }};
  const document = {
    addEventListener(name, handler) { if (name === 'click') onClick = handler; },
    getElementById(id) { return id === 'edit-guest' ? dialog : null; },
  };
  vm.runInNewContext(source, {document});
  const element = (attrs, owner) => ({
    closest(selector) {
      if (selector === 'dialog') return owner || null;
      const name = selector.slice(1, -1);
      return name in attrs ? {getAttribute: () => attrs[name], closest: (s) => (s === 'dialog' ? owner || null : null)} : null;
    },
  });
  return {dialog, click: (target) => onClick({target}), element};
}

test('an opener shows its dialog once, even when clicked again', () => {
  const {dialog, click, element} = page();
  click(element({'data-pt-dialog-open': 'edit-guest'}));
  click(element({'data-pt-dialog-open': 'edit-guest'}));
  assert.equal(dialog.open, true);
  assert.equal(dialog.opened, 1);
});

test('an opener for a missing dialog does nothing', () => {
  const {dialog, click, element} = page();
  click(element({'data-pt-dialog-open': 'missing'}));
  assert.equal(dialog.opened, 0);
});

test('a close control closes the dialog that contains it', () => {
  const {dialog, click, element} = page();
  dialog.open = true;
  click(element({'data-pt-dialog-close': ''}, dialog));
  assert.equal(dialog.open, false);
  assert.equal(dialog.closed, 1);
});

test('close controls outside a dialog and unrelated clicks are ignored', () => {
  const {dialog, click, element} = page();
  click(element({'data-pt-dialog-close': ''}));
  click(element({}));
  assert.equal(dialog.closed, 0);
  assert.equal(dialog.opened, 0);
});
