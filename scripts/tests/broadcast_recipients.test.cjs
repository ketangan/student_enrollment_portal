const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/admin/broadcast-recipients.js', 'utf8');

class Element {
  constructor() { this.events = {}; this.children = []; this.value = ''; this.dataset = {}; this.attrs = {}; }
  addEventListener(name, fn) { this.events[name] = fn; }
  fire(name, event = {}) { return this.events[name]?.({preventDefault() {}, ...event}); }
  append(child) { this.children.push(child); }
  replaceChildren() { this.children = []; }
  querySelector() { return this.children[0]; }
  setAttribute(name, value) { this.attrs[name] = value; }
  focus() { this.focused = true; }
  contains(node) { return this.children.includes(node); }
  checkValidity() { return /^[^\s@,]+@[^\s@,]+\.[^\s@,]+$/.test(this.value); }
}

function setup(initial = {}) {
  const ids = Object.fromEntries(['bc-contact-search', 'bc-recipient-edits', 'bc-contact-options',
    'bc-contact-status',
    'bc-form', 'bc-recipient-inputs'].map(id => [id, new Element()]));
  ids['bc-recipient-edits'].textContent = JSON.stringify(initial);
  const field = ids['bc-contact-search'];
  field.parentElement = new Element(); field.parentElement.append(field);
  field.parentElement.dataset.contactsUrl = '/contacts/';
  let timer;
  const requests = [];
  const window = {fetchAudience() {}};
  vm.runInNewContext(source, {
    window, document: {getElementById: id => ids[id], createElement: () => new Element(), addEventListener() {}},
    URL, URLSearchParams, AbortController, location: {href:'http://localhost/compose/'},
    setTimeout(fn) { timer = fn; return 1; }, clearTimeout() {},
    fetch(url, options) { return new Promise(resolve => requests.push({url, options, resolve})); },
  });
  return {ids, field, requests, api:window.broadcastRecipients,
    state() { const data = new URLSearchParams(); window.broadcastRecipients.append(data); return data; },
    type(value) { field.value = value; field.fire('input'); return timer(); },
    reply(index, contacts) { requests[index].resolve({ok:true, headers:{get:()=>'application/json'}, json:async()=>({contacts})}); },
  };
}

test('exclusion persists in the draft and explicit re-adding normalizes duplicates', () => {
  const p = setup(), pill = new Element();
  p.api.addRemove(pill, {email:'PERSON@example.invalid'});
  pill.children[0].fire('click');
  assert.deepEqual(p.state().getAll('excluded_emails'), ['person@example.invalid']);
  p.field.value = ' person@example.invalid '; p.field.fire('keydown', {key:'Enter'});
  p.field.value = 'PERSON@example.invalid'; p.field.fire('keydown', {key:'Enter'});
  assert.deepEqual(p.state().getAll('extra_emails'), ['person@example.invalid']);
  assert.deepEqual(p.state().getAll('excluded_emails'), []);
  pill.children[0].fire('click'); p.ids['bc-form'].fire('submit');
  assert.deepEqual(p.ids['bc-recipient-inputs'].children.filter(el => el.name === 'excluded_emails').map(el => el.value), ['person@example.invalid']);
});

test('preview commits a complete email but refuses an unfinished contact search', () => {
  const p = setup();
  p.field.value = 'Avery'; let blocked = false;
  p.ids['bc-form'].fire('submit', {preventDefault() { blocked = true; }});
  assert.equal(blocked, true);
  assert.match(p.ids['bc-contact-status'].textContent, /Choose a matching contact/);
  p.field.value = 'new@example.invalid';
  p.ids['bc-form'].fire('submit');
  assert.equal(p.ids['bc-recipient-inputs'].children[0].value, 'new@example.invalid');
});

test('resend and additional recipients work without the removed controls', () => {
  const p = setup({resend_id:42});
  assert.equal(p.api.hasAudience(), true);
  p.ids['bc-form'].fire('submit');
  assert.deepEqual(p.ids['bc-recipient-inputs'].children.map(el => el.name), ['resend_id']);
  p.field.value = 'new@example.invalid'; p.field.fire('keydown', {key:'Enter'});
  assert.deepEqual(p.state().getAll('extra_emails'), ['new@example.invalid']);
});

test('suggestions reject stale responses and selection adds the actual email', async () => {
  const p = setup();
  const older = p.type('Av'), current = p.type('Avery');
  assert.equal(p.requests[0].options.signal.aborted, true);
  p.reply(1, [{email:'avery@example.invalid', name:'Parent', student_names:'Avery'}]); await current;
  p.reply(0, [{email:'old@example.invalid', name:'Old'}]); await older;
  const option = p.ids['bc-contact-options'].children[0];
  assert.equal(option.textContent, 'Avery'); option.fire('click');
  assert.deepEqual(p.state().getAll('extra_emails'), ['avery@example.invalid']);
});

test('IME Enter never adds and expired authentication yields an error', async () => {
  const p = setup(); p.field.value = 'new@example.invalid';
  p.field.fire('keydown', {key:'Enter', isComposing:true});
  assert.equal(p.api.hasAudience(), false);
  const pending = p.type('Avery');
  p.requests[0].resolve({ok:true, headers:{get:()=>'text/html'}}); await pending;
  assert.match(p.ids['bc-contact-status'].textContent, /Unable to search/);
  assert.equal(p.ids['bc-contact-options'].children.length, 0);
});
