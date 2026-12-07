const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/teacher-create.js', 'utf8');

function control(values = {}) {
  return {value: '', style: {setProperty() {}}, classList: {add() {}, toggle() {}},
    addEventListener(name, fn) {this[name] = fn;}, setAttribute(name, value) {this[name] = value;},
    focus() {this.focused = true;}, ...values};
}
function editor(initial = ['', '']) {
  const rows = Array.from({length: 7}, () => {
    const input = {checked: false};
    const selects = initial.map(value => control({value}));
    const handles = [control({value: 540}), control({value: 1020})];
    const button = control(), range = control(), exact = control({querySelector() {return null;}});
    return control({input, selects, handles, button, exact,
      querySelector(selector) {return {'[name=weekdays]': input, '.teacher-range': range,
        '[data-time-label]': button, '.teacher-exact-times': exact}[selector];},
      querySelectorAll(selector) {return selector === '[data-exact-time]' ? selects : handles;}});
  });
  const copy = {addEventListener(name, fn) {this[name] = fn;}};
  const submit = {};
  const form = {classList: {add() {}}, querySelectorAll() {return rows;},
    querySelector(selector) {return selector === '[data-copy-monday]' ? copy : submit;},
    addEventListener(name, fn) {this[name] = fn;}};
  const window = {addEventListener(name, fn) {this[name] = fn;}};
  vm.runInNewContext(source, {document: {querySelector() {return form;}}, window});
  return {rows, copy, submit, form, window};
}

test('days start disabled and copying affects Tuesday through Friday only', () => {
  const e = editor();
  assert.ok(e.copy.disabled);
  assert.ok(e.rows.every(row => row.selects.every(select => select.disabled)));
  e.rows[0].input.checked = true;
  e.rows[0].selects[0].value = '15:00';
  e.form.change(); assert.ok(e.copy.disabled);
  e.rows[0].selects[1].value = '20:00';
  e.form.change(); assert.equal(e.copy.disabled, false);
  e.copy.click();
  for (const row of e.rows.slice(0, 5)) {
    assert.ok(row.input.checked);
    assert.deepEqual(row.selects.map(s => s.value), ['15:00', '20:00']);
    assert.ok(row.selects.every(s => !s.disabled));
  }
  assert.ok(e.rows.slice(5).every(row => !row.input.checked));
  e.rows[1].input.checked = false;
  e.form.change();
  assert.ok(e.rows[1].selects.every(s => s.disabled));
});

test('repeat submits are blocked and browser return restores submit', () => {
  const e = editor();
  let prevented = 0;
  const event = {preventDefault() {prevented++;}};
  e.form.submit(event); e.form.submit(event);
  assert.equal(prevented, 1);
  assert.ok(e.submit.disabled);
  e.window.pageshow();
  assert.equal(e.submit.disabled, false);
  e.form.submit(event);
  assert.equal(prevented, 1);
});

test('unrelated pages are left untouched', () => {
  vm.runInNewContext(source, {document: {querySelector() {return null;}}});
});

test('precise values survive rendering, toggling and copying without rounding', () => {
  const e = editor(['07:15', '23:45']);
  const row = e.rows[0];
  row.input.checked = true; e.form.change();
  assert.equal(row.button.textContent, '7:15 am\u201311:45 pm');
  row.button.click(); assert.equal(row.exact.hidden, false);
  assert.ok(row.selects[0].focused);
  e.copy.click();
  assert.equal(e.rows[4].selects[1].value, '23:45');
  row.input.checked = false; e.form.change();
  assert.equal(row.button.textContent, 'Off');
  row.input.checked = true; e.form.change();
  assert.equal(row.selects[0].value, '07:15');
});

test('keyboard adjusts by 30 minutes, retains the other handle, and cannot cross', () => {
  const e = editor(['15:15', '20:00']);
  const row = e.rows[0]; row.input.checked = true; e.form.change();
  const key = (handle, name) => handle.keydown({key: name, preventDefault() {}});
  key(row.handles[0], 'ArrowRight');
  assert.equal(row.selects[0].value, '15:45');
  assert.equal(row.selects[1].value, '20:00');
  key(row.handles[0], 'End');
  assert.equal(row.selects[0].value, '19:59');
  key(row.handles[1], 'Home');
  assert.equal(row.selects[1].value, '20:00');
  key(row.handles[0], 'Home'); key(row.handles[1], 'End');
  assert.deepEqual(row.selects.map(s => s.value), ['08:00', '22:00']);
});

test('off-scale hours are preserved and sliders never cross exact endpoints', () => {
  const e = editor(['06:00', '07:15']);
  const row = e.rows[0]; row.input.checked = true; e.form.change();
  row.handles[0].keydown({key: 'ArrowRight', preventDefault() {}});
  assert.deepEqual(row.selects.map(s => s.value), ['06:00', '07:15']);
  row.selects[1].value = '23:45'; e.form.change();
  row.handles[0].value = 600; row.handles[0].input();
  assert.deepEqual(row.selects.map(s => s.value), ['10:00', '23:45']);
});

test('drag snaps only the moved endpoint and exact invalid values remain for validation', () => {
  const e = editor(['15:15', '20:15']);
  const row = e.rows[0]; row.input.checked = true; e.form.change();
  row.handles[0].value = 935; row.handles[0].input();
  assert.deepEqual(row.selects.map(s => s.value), ['15:30', '20:15']);
  row.selects[1].value = '14:00'; row.selects[1].input();
  assert.equal(row.selects[1].value, '14:00');
  assert.ok(e.copy.disabled);
});
