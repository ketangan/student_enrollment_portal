const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/admin/email-delivery.js', 'utf8');

function page(fetch) {
  const custom = {}, info = {}, status = {}, handlers = {};
  const radios = ['pontora', 'custom'].map(value => ({value, addEventListener: (_, fn) => {handlers[value] = fn;}}));
  const button = {addEventListener: (_, fn) => {handlers.test = fn;}};
  const form = {dataset: {testUrl: '/delivery/test/'}, querySelectorAll: () => radios,
    querySelector: s => ({'[data-custom-delivery]': custom, '[data-default-delivery]': info,
      '[data-delivery-status]': status, '[data-test-delivery]': button}[s])};
  vm.runInNewContext(source, {document: {querySelectorAll: () => [form]}, fetch,
    FormData: class {set(k, v) {this[k] = v;}}});
  return {custom, info, status, handlers, button};
}

test('delivery mode changes reveal only relevant fields and clear stale feedback', () => {
  const p = page();
  p.handlers.custom();
  assert.equal(p.custom.hidden, false); assert.equal(p.info.hidden, true);
  p.status.textContent = 'Old feedback'; p.handlers.pontora();
  assert.equal(p.custom.hidden, true); assert.equal(p.info.hidden, false);
  assert.equal(p.status.textContent, '');
});

test('test connection submits unsaved settings without saving them', async () => {
  let call;
  const p = page(async (url, options) => {call = {url, options}; return {json: async () => ({message:'Test accepted'})};});
  await p.handlers.test({currentTarget:p.button});
  assert.equal(call.url, '/delivery/test/'); assert.equal(call.options.body.action, 'test_delivery');
  assert.equal(call.options.credentials, 'same-origin');
  assert.equal(p.status.textContent, 'Test accepted'); assert.equal(p.button.disabled, false);
});

test('network errors leave test connection usable and explain the failure', async () => {
  const p = page(async () => {throw new Error('offline');});
  await p.handlers.test({currentTarget:p.button});
  assert.match(p.status.textContent, /could not be verified/); assert.equal(p.button.disabled, false);
});
