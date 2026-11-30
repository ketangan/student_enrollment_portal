const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/email-preview.js', 'utf8');

test('preview hides and returns without replacing the frame, form or draft', () => {
  let click;
  const attributes = {};
  const toggle = {addEventListener: (_, fn) => {click = fn;},
    setAttribute: (key, value) => {attributes[key] = value;}};
  const panel = {hidden:false};
  const frame = {srcdoc:'Saved preview'};
  const classes = new Map();
  const form = {draft:'Unsaved message', addEventListener: () => {}, querySelector: () => null,
    classList: {toggle: (key, value) => classes.set(key, value)}};
  const root = {querySelector: key => ({form, '[data-preview-frame]':frame,
    '[data-preview-status]':{}, '[data-preview-toggle]':toggle, '.email-preview-panel':panel}[key])};
  vm.runInNewContext(source, {document: {querySelectorAll: selector => selector === '[data-email-preview]' ? [root] : []}});
  click();
  assert.equal(panel.hidden, true);
  assert.equal(toggle.textContent, 'Show preview');
  assert.equal(attributes['aria-expanded'], 'false');
  assert.equal(classes.get('email-preview-hidden'), true);
  click();
  assert.equal(panel.hidden, false);
  assert.equal(toggle.textContent, 'Hide preview');
  assert.equal(attributes['aria-expanded'], 'true');
  assert.equal(form.draft, 'Unsaved message');
  assert.equal(frame.srcdoc, 'Saved preview');
});
