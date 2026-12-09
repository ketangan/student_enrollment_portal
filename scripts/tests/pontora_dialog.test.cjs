const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const filename = path.resolve(__dirname, '../../static/pontora/dialog.js');
const source = fs.readFileSync(filename, 'utf8');

function page({valid = true} = {}) {
  let onClick;
  const dialog = {open: false, opened: 0, closed: 0,
    showModal() { this.open = true; this.opened += 1; }, close() { this.open = false; this.closed += 1; }};
  const form = {checked: 0, reportValidity() { this.checked += 1; return valid; }};
  const document = {
    addEventListener(name, handler) { if (name === 'click') onClick = handler; },
    getElementById(id) { return {'edit-guest': dialog, 'reset-form': form}[id] || null; },
  };
  vm.runInNewContext(source, {document}, {filename});
  // A clicked element: closest() matches the bracketed attribute selectors dialog.js asks for.
  const element = (attrs, owner) => {
    const self = {
      getAttribute: (key) => (key in attrs ? attrs[key] : null),
      closest(selector) {
        if (selector === 'dialog') return owner || null;
        return selector.slice(1, -1) in attrs ? self : null;
      },
    };
    return self;
  };
  return {dialog, form, click: (target) => onClick({target}), element};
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

test('an opener that names a form opens the dialog only when the form is valid', () => {
  const valid = page();
  valid.click(valid.element({'data-pt-dialog-open': 'edit-guest', 'data-pt-dialog-validate': 'reset-form'}));
  assert.equal(valid.form.checked, 1);
  assert.equal(valid.dialog.opened, 1);

  const invalid = page({valid: false});
  invalid.click(invalid.element({'data-pt-dialog-open': 'edit-guest', 'data-pt-dialog-validate': 'reset-form'}));
  assert.equal(invalid.form.checked, 1);
  assert.equal(invalid.dialog.opened, 0);
});

test('a validate target that does not exist does not block the dialog', () => {
  const {dialog, form, click, element} = page({valid: false});
  click(element({'data-pt-dialog-open': 'edit-guest', 'data-pt-dialog-validate': 'missing-form'}));
  assert.equal(form.checked, 0);
  assert.equal(dialog.opened, 1);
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
