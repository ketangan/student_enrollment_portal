const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/admin/tag-settings.js', 'utf8');

class Element {
  constructor() { this.events = {}; this.hidden = false; this.value = ''; this.attrs = {}; }
  addEventListener(name, fn) { this.events[name] = fn; }
  fire(name, event = {}) { return this.events[name]?.({preventDefault() {}, ...event}); }
  setAttribute(key, value) { this.attrs[key] = value; }
}
function setup() {
  const root = new Element(), searchForm = new Element(), search = new Element();
  const createForm = new Element(), button = new Element(), name = new Element();
  const results = new Element(), error = new Element(), fallback = new Element(), feedback = new Element();
  const requests = [], submissions = [];
  let scheduled;
  searchForm.action = 'http://localhost/settings/#tags';
  searchForm.querySelector = key => key.includes('search-submit') ? fallback : search;
  createForm.querySelector = key => key === 'button' ? button : name;
  createForm.requestSubmit = () => {
    let prevented = false;
    createForm.fire('submit', {preventDefault() { prevented = true; }});
    if (!prevented) submissions.push(name.value);
  };
  root.querySelector = key => ({
    '.tag-settings-search': searchForm, '.tag-settings-create': createForm,
    '#tag-settings-results': results, '[data-tag-search-error]': error,
    '[data-tag-management-feedback]': feedback,
  })[key];
  vm.runInNewContext(source, {
    document: {querySelector: () => root}, URL, URLSearchParams, AbortController,
    setTimeout(fn) { scheduled = fn; return 1; }, clearTimeout() {},
    fetch(url, options) { return new Promise(resolve => requests.push({url, options, resolve})); },
  });
  return {search, searchForm, createForm, button, name, results, error, feedback, requests, submissions,
    type(value) { search.value = value; search.fire('input'); return scheduled(); },
    reply(index, data) { requests[index].resolve({ok: true, headers: {get: () => 'application/json'}, json: async () => data}); },
  };
}

test('typing filters without saving and ignores an older response', async () => {
  const p = setup();
  const first = p.type('Mon'), second = p.type('Monday');
  assert.equal(p.requests[0].options.signal.aborted, true);
  assert.equal(p.submissions.length, 0);
  p.reply(1, {html: 'Monday: Restore', can_create: false, has_matches: true}); await second;
  p.reply(0, {html: 'old result', can_create: true, has_matches: false}); await first;
  assert.equal(p.results.innerHTML, 'Monday: Restore');
  assert.equal(p.createForm.hidden, true);
  assert.equal(p.feedback.hidden, true);
  assert.equal(p.requests[1].url.searchParams.get('tag_q'), 'Monday');
});

test('Enter adds an unmatched name once, never a partial match or archived exact match', async () => {
  for (const [can_create, has_matches, expected] of [[true, false, 1], [true, true, 0], [false, true, 0]]) {
    const p = setup(); p.search.value = 'Monday';
    const submit = p.searchForm.fire('submit');
    p.reply(0, {html: 'results', can_create, has_matches}); await submit;
    assert.equal(p.submissions.length, expected);
    if (expected) { p.createForm.requestSubmit(); assert.equal(p.submissions.length, 1); }
  }
});

test('editing invalidates the add action until the new search finishes', async () => {
  const p = setup();
  const first = p.type('New'); p.reply(0, {html: '', can_create: true, has_matches: false}); await first;
  assert.equal(p.createForm.hidden, false);
  const second = p.type('Existing');
  p.createForm.requestSubmit();
  assert.equal(p.submissions.length, 0);
  p.reply(1, {html: 'Existing', can_create: false, has_matches: true}); await second;
  assert.equal(p.button.disabled, true);
});

test('expired login disables creation and exposes a recoverable search error', async () => {
  const p = setup(); const pending = p.type('New');
  p.requests[0].resolve({ok: true, headers: {get: () => 'text/html'}}); await pending;
  assert.equal(p.error.hidden, false);
  assert.equal(p.createForm.hidden, true);
  assert.equal(p.button.disabled, true);
});

test('composing Enter does not submit and clearing never offers creation', async () => {
  const p = setup(); let prevented = false;
  p.search.fire('keydown', {key: 'Enter', isComposing: true, preventDefault() { prevented = true; }});
  assert.equal(prevented, true);
  const pending = p.type(''); p.reply(0, {html: 'All tags', can_create: false, has_matches: true}); await pending;
  assert.equal(p.createForm.hidden, true);
  assert.equal(p.results.innerHTML, 'All tags');
});
