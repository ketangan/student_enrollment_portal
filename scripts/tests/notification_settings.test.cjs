const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/notification-settings.js', 'utf8');

test('save follows all switches and returning to saved values clears dirty state', () => {
  let change, pageshow;
  const controls = [{checked:true}, {checked:false}, {checked:false}], save = {}, status = {};
  const form = {querySelectorAll:() => controls, querySelector:s => s.includes('button') ? save : status,
    addEventListener:(name, fn) => {change = fn;}};
  vm.runInNewContext(source, {document:{querySelectorAll:s => s.includes('notification') ? [form] : []},
    window:{addEventListener:(name, fn) => {pageshow = fn;}}});
  assert.equal(save.disabled, true);
  assert.equal(status.textContent, 'No unsaved changes');
  for (const control of controls) {
    control.checked = !control.checked; change();
    assert.equal(save.disabled, false);
    assert.equal(status.textContent, 'Unsaved changes');
    control.checked = !control.checked; change();
    assert.equal(save.disabled, true);
  }
  controls[2].checked = true; pageshow();
  assert.equal(save.disabled, false);
});

test('guide replacement requires a selected file and an explicit submit', () => {
  let change;
  const file = {files:[], addEventListener:(name, fn) => {change = fn;}}, picker = {}, submit = {}, selection = {};
  const controls = {'input[type=file]':file, '.communication-file-picker':picker,
    '[data-guide-submit]':submit, '[data-guide-selection]':selection};
  const form = {classList:{add:() => {}}, querySelector:s => controls[s]};
  vm.runInNewContext(source, {document:{querySelectorAll:s => s.includes('guide') ? [form] : []}});
  assert.equal(picker.hidden, false);
  assert.equal(submit.hidden, true);
  file.files = [{name:'replacement.pdf'}]; change();
  assert.equal(submit.hidden, false);
  assert.equal(selection.textContent, 'replacement.pdf');
  file.files = []; change();
  assert.equal(submit.hidden, true);
  assert.equal(selection.textContent, '');
});

test('pages without booking notification settings are unchanged', () => {
  vm.runInNewContext(source, {document:{querySelectorAll:() => []}});
});
