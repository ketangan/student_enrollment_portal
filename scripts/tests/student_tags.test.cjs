const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/admin/student_tags.js', 'utf8');

class Element {
  constructor() { this.events = {}; this.attrs = {}; this.value = ''; this.hidden = false; }
  addEventListener(name, callback) { this.events[name] = callback; }
  fire(name, event = {}) { return this.events[name]?.({preventDefault() {}, ...event}); }
  dispatchEvent(event) { this.fire(event.type); }
  setAttribute(name, value) { this.attrs[name] = value; }
  focus() { this.focused = true; }
}

function setup(reply, {method = 'post', allowNew = true, dialog = false} = {}) {
  const picker = new Element(), form = new Element(), toggle = new Element(), search = new Element();
  const candidate = new Element(), candidateName = new Element(), candidateCheck = new Element(), name = new Element(), error = new Element();
  const button = new Element(), empty = new Element(), document = new Element();
  const options = ['Monday', "Emily's studio"].map(text => Object.assign(new Element(), {textContent: text}));
  form.hidden = candidate.hidden = true;
  candidate.querySelector = selector => selector === 'input' ? candidateCheck : candidateName;
  form.action = '/student/tags/';
  form.method = method;
  let resets = 0, reloads = 0;
  const requests = [];
  form.reset = () => { resets++; name.value = ''; };
  form.querySelectorAll = () => options;
  form.querySelector = selector => ({
    'input[type="search"]': search, '.student-tags__candidate': allowNew ? candidate : null,
    '[name="new_name"]': name, '[role="alert"]': error,
    'button[type="submit"]': button,
  })[selector];
  picker.querySelector = selector => selector === 'form' ? form : dialog ? null : toggle;
  picker.contains = target => target === search;
  document.querySelectorAll = () => [picker];
  vm.runInNewContext(source, {
    document, Event: class { constructor(type) { this.type = type; } },
    FormData: class { constructor(value) { this.form = value; this.newName = name.value; } },
    window: {location: {reload() {reloads++;}}},
    async fetch(url, request) { requests.push({url, ...request}); return await reply; },
  });
  return {picker, form, toggle, search, candidate, candidateName, candidateCheck, name, error, button, empty, options, document, requests,
    get resets() { return resets; }, get reloads() { return reloads; }};
}
const json = (body, ok = true) => ({ok, headers: {get: () => 'application/json'}, json: async () => body});

test('picker filters without creating partial searches and discards unsaved edits on Escape', () => {
  const p = setup();
  p.toggle.fire('click');
  assert.equal(p.form.hidden, false);
  assert.equal(p.toggle.attrs['aria-expanded'], 'true');
  assert.equal(p.search.focused, true);
  p.search.value = ' mon ';
  p.search.fire('input');
  assert.equal(p.options[0].hidden, false);
  assert.equal(p.options[1].hidden, true);
  assert.equal(p.candidateName.textContent, 'mon');
  assert.equal(p.candidateCheck.checked, false);
  p.picker.fire('keydown', {key:'Escape'});
  assert.equal(p.form.hidden, true);
  assert.equal(p.toggle.focused, true);
  assert.equal(p.resets, 1);
  assert.equal(p.search.value, '');
});

test('empty search results and outside dismissal do not save anything', () => {
  const p = setup(); p.toggle.fire('click');
  p.search.value = 'missing'; p.search.fire('input');
  assert.equal(p.candidate.hidden, false);
  assert.equal(p.candidateCheck.checked, true);
  p.document.fire('click', {target:p.search});
  assert.equal(p.form.hidden, false);
  p.document.fire('click', {target:{}});
  assert.equal(p.form.hidden, true);
  assert.equal(p.requests.length, 0);
});

test('Apply submits the protected form once and reloads only after confirmed save', async () => {
  let finish;
  const p = setup(new Promise(resolve => {finish = resolve;}));
  const saving = p.form.fire('submit');
  await p.form.fire('submit');
  assert.equal(p.requests.length, 1);
  assert.equal(p.requests[0].method, 'POST');
  assert.equal(p.requests[0].body.form, p.form);
  assert.equal(p.reloads, 0);
  finish(json({saved:true})); await saving;
  assert.equal(p.reloads, 1);
});

test('validation failures retain edits and allow correction', async () => {
  const p = setup(json({error:'Reload before applying changes.'}, false));
  p.search.value = 'New group'; p.search.fire('input');
  await p.form.fire('submit');
  assert.equal(p.error.textContent, 'Reload before applying changes.');
  assert.equal(p.error.hidden, false);
  assert.equal(p.button.disabled, false);
  assert.equal(p.name.value, 'New group');
  assert.equal(p.reloads, 0);
});

test('expired login or non-JSON response shows a useful error instead of a parser exception', async () => {
  const p = setup({ok:true, headers:{get: () => 'text/html'}});
  await p.form.fire('submit');
  assert.match(p.error.textContent, /Reload and try again/);
  assert.equal(p.reloads, 0);
});

test('Apply creates a typed unmatched tag without an extra create action', async () => {
  const p = setup(json({saved:true}));
  p.search.value = '  New   students  '; p.search.fire('input');
  assert.equal(p.candidateName.textContent, 'New students');
  assert.equal(p.candidateCheck.checked, true);
  await p.form.fire('submit');
  assert.equal(p.requests[0].body.newName, 'New students');
});

test('exact matching, clearing, and unchecking a new option never create a tag', async () => {
  for (const action of ['exact', 'clear', 'uncheck', 'partial']) {
    const p = setup(json({saved:true}));
    p.search.value = 'New group'; p.search.fire('input');
    if (action === 'uncheck') p.candidateCheck.checked = false;
    else {
      p.search.value = {exact:' MONDAY ', clear:'', partial:'mon'}[action];
      p.search.fire('input');
    }
    await p.form.fire('submit');
    assert.equal(p.requests[0].body.newName, '', action);
  }
});

test('a partial search can explicitly be chosen as a new tag', async () => {
  const p = setup(json({saved:true}));
  p.search.value = 'Mon'; p.search.fire('input');
  p.candidateCheck.checked = true;
  await p.form.fire('submit');
  assert.equal(p.requests[0].body.newName, 'Mon');
});

test('Enter does not submit while an input method is composing', () => {
  const p = setup();
  let prevented = false;
  p.picker.fire('keydown', {key:'Enter', isComposing:true, preventDefault() {prevented = true;}});
  assert.equal(prevented, true);
});

test('filter uses native GET and never saves tags while searching or submitting', async () => {
  const p = setup(undefined, {method:'get', allowNew:false});
  p.toggle.fire('click');
  p.search.value = 'Monday'; p.search.fire('input');
  assert.equal(p.options[0].hidden, false);
  assert.equal(p.options[1].hidden, true);
  let prevented = false;
  await p.form.fire('submit', {preventDefault() {prevented = true;}});
  assert.equal(prevented, false);
  assert.equal(p.requests.length, 0);
});

test('bulk dialog searches and saves existing tags without requiring a new-tag option or toggle', async () => {
  const p = setup(json({saved:true}), {allowNew:false, dialog:true});
  p.search.value = 'Studio'; p.search.fire('input');
  assert.equal(p.options[0].hidden, true);
  assert.equal(p.options[1].hidden, false);
  p.picker.fire('keydown', {key:'Escape'});
  p.document.fire('click', {target:{}});
  await p.form.fire('submit');
  assert.equal(p.requests.length, 1);
  assert.equal(p.reloads, 1);
});
