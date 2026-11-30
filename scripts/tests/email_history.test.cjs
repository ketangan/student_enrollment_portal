const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/email-history.js', 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));

class Element {
  constructor() {this.dataset = {}; this.listeners = {}; this.attrs = {}; this.children = []; this.textContent = '';}
  querySelector(selector) {return this[selector] || null;}
  querySelectorAll() {return this.buttons || this.children.flatMap(child => child.querySelectorAll());}
  addEventListener(name, handler) {this.listeners[name] = handler;}
  setAttribute(name, value) {this.attrs[name] = value;}
  removeAttribute(name) {delete this.attrs[name];}
  replaceChildren(...nodes) {this.children = nodes;}
  focus() {this.focused = true;}
  fire(name, values = {}) {
    const event = {preventDefault() {this.prevented = true;}, ...values};
    this.listeners[name](event);
    return event;
  }
}

function setup(count = 1) {
  const rows = Array.from({length:count}, (_, index) => {
    const row = new Element();
    row.dataset = {messageId:String(index), messageUrl:`/protected/messages/${index}/`};
    row.open = false;
    for (const key of ['target', 'load-status', 'reload', 'status']) row[`[data-message-${key}]`] = new Element();
    return row;
  });
  const requests = [], responses = [];
  vm.runInNewContext(source, {
    window:{},
    document:{querySelectorAll:selector => selector === '[data-message-url]' ? rows : []},
    DOMParser:class {parseFromString(doc) {return doc;}},
    FormData:class {constructor(form) {this.form = form; this.values = [];} append(...value) {this.values.push(value);}},
    async fetch(url, options) {
      requests.push({url, ...options});
      const response = responses.shift();
      if (response instanceof Error) throw response;
      return response;
    }
  });
  function response({id = '0', ok = true, status = 200, content = true, form = true, label = 'Queued'} = {}) {
    const root = new Element(), editor = new Element(), submit = new Element();
    root.dataset.messageId = id;
    if (form) {root.form = editor; root.children = [editor]; editor.buttons = [submit];}
    const badge = new Element();
    badge.childNodes = [{textContent:label}];
    const doc = {querySelector:selector => selector === '[data-message-content]' ? content && root : badge};
    return {value:{ok, status, async text() {return doc;}}, root, editor, submit};
  }
  function toggle(index = 0, open = true) {rows[index].open = open; rows[index].fire('toggle');}
  return {rows, requests, responses, response, toggle,
    target:rows[0]?.['[data-message-target]'], status:rows[0]?.['[data-message-load-status]'],
    reload:rows[0]?.['[data-message-reload]'], badge:rows[0]?.['[data-message-status]']};
}

test('native disclosures load only the opened email and retain it when collapsed', async () => {
  const p = setup(2);
  assert.equal(p.requests.length, 0);
  const first = p.response(); p.responses.push(first.value);
  p.toggle(); await tick();
  assert.equal(p.requests.length, 1);
  assert.equal(p.requests[0].url, '/protected/messages/0/');
  assert.equal(p.requests[0].credentials, 'same-origin');
  assert.equal(p.target.children[0], first.root);
  assert.equal(p.status.textContent, '');
  p.toggle(0, false); p.toggle(); await tick();
  assert.equal(p.requests.length, 1);
  p.responses.push(p.response({id:'1'}).value); p.toggle(1); await tick();
  assert.equal(p.requests.length, 2);
  assert.equal(p.requests[1].url, '/protected/messages/1/');
  assert.equal(p.target.children[0], first.root);
});

test('inline history is read-only and never attaches delivery action handlers', async () => {
  const p = setup(); const first = p.response(); p.responses.push(first.value); p.toggle(); await tick();
  assert.equal(first.editor.listeners.submit, undefined);
  assert.equal(p.requests.length, 1);
  assert.equal(p.status.textContent, '');
});

test('busy loads prevent duplicate requests without forcing disclosures open', async () => {
  const p = setup(); const first = p.response(); let finish;
  p.responses.push(new Promise(resolve => {finish = resolve;}));
  p.toggle(); p.toggle(0, false); p.toggle();
  assert.equal(p.requests.length, 1);
  assert.equal(p.target.attrs['aria-busy'], 'true');
  p.toggle(0, false); finish(first.value); await tick();
  assert.equal(p.rows[0].open, false);
  assert.equal(p.status.focused, undefined);
  assert.equal(p.target.attrs['aria-busy'], undefined);
});

test('unavailable, logged-out and wrong-message responses never replace email details', async () => {
  for (const bad of [new Error('offline'), {ok:false, status:403}, {content:false}, {id:'other'}]) {
    const p = setup();
    p.responses.push(bad instanceof Error ? bad : p.response(bad).value); p.toggle(); await tick();
    assert.equal(p.target.children.length, 0);
    assert.match(p.status.textContent, /Could not load/);
    assert.equal(p.reload.hidden, false);
    p.responses.push(p.response().value); p.reload.fire('click'); await tick();
    assert.equal(p.target.children.length, 1);
    assert.equal(p.requests[1].method, undefined);
  }
});

test('pages without email history need no initialization or network requests', () => {
  assert.equal(setup(0).requests.length, 0);
});

function paging() {
  const history = new Element(), list = new Element(), status = new Element();
  const filters = ['all', 'sent', 'not_sent', 'failed'].map(value => {
    const filter = new Element(); filter.dataset.emailFilter = value; return filter;
  });
  history['[data-email-list]'] = list;
  history['[data-email-list-status]'] = status;
  history.querySelectorAll = () => filters;
  list.append = page => {list.children.push(page);};
  const requests = [], responses = [];
  vm.runInNewContext(source, {URL,
    document:{querySelectorAll:s => s === '[data-email-history]' ? [history] : []},
    DOMParser:class {parseFromString(doc) {return doc;}},
    async fetch(url, options) {
      requests.push({url:String(url), ...options});
      const value = responses.shift(); if (value instanceof Error) throw value; return value;
    }
  });
  function page(selected = 'all', before = '', count = 20) {
    const root = new Element(); root.dataset = {emailStatus:selected, emailBefore:before};
    root.summary = new Element();
    // Disclosures are initialized separately; counting models the returned rows here.
    let initialized = false;
    root.querySelectorAll = () => {if (!initialized) {initialized = true; return [];} return Array(count).fill({});};
    return {root, value:{ok:true, async text() {return {querySelector:() => root};}}};
  }
  function click(selected = 'all', before = '', values = {}) {
    const link = {href:`https://app.test/history/?email_status=${selected}${before ? '&before='+before : ''}#recent-emails-heading`,
      hasAttribute:() => !!before, remove() {this.removed = true;}};
    const event = history.fire('click', {target:{closest:() => link}, ...values});
    return {link, event};
  }
  return {list, status, filters, requests, responses, page, click};
}

test('load more appends batches, initializes rows and focuses the first added summary', async () => {
  const p = paging(), first = p.page(); p.responses.push(first.value); p.click(); await tick();
  assert.equal(p.list.children[0], first.root);
  const next = p.page('all', '20', 5); p.responses.push(next.value);
  const {link} = p.click('all', '20'); await tick();
  assert.equal(p.list.children.length, 2);
  assert.equal(p.list.children[1], next.root);
  assert.equal(link.removed, true);
  assert.equal(next.root.summary.focused, true);
  assert.equal(p.status.textContent, '');
  assert.match(p.requests[1].url, /before=20&email_history=1$/);
  assert.equal(p.requests[1].credentials, 'same-origin');
});

test('filters replace batches and only mark a filter selected after successful loading', async () => {
  const p = paging(); p.responses.push(p.page().value); p.click(); await tick();
  const sent = p.page('sent'); p.responses.push(sent.value); p.click('sent'); await tick();
  assert.equal(p.list.children.length, 1);
  assert.equal(p.list.children[0], sent.root);
  assert.equal(p.filters[1].attrs['aria-current'], 'true');
  assert.equal(p.filters[0].attrs['aria-current'], undefined);
  p.responses.push(new Error('offline')); p.click('failed'); await tick();
  assert.equal(p.list.children[0], sent.root);
  assert.equal(p.filters[1].attrs['aria-current'], 'true');
  assert.match(p.status.textContent, /Could not load/);
});

test('failed or unexpected pagination leaves the retry link and current messages intact', async () => {
  for (const bad of [new Error('offline'), {ok:false}, {ok:true, async text() {return {querySelector:() => null};}}]) {
    const p = paging(); p.list.children = ['existing']; p.responses.push(bad);
    const {link} = p.click('all', '20'); await tick();
    assert.deepEqual(p.list.children, ['existing']);
    assert.equal(link.removed, undefined);
    assert.match(p.status.textContent, /Could not load/);
    assert.equal(p.list.attrs['aria-busy'], undefined);
  }
  const p = paging(); p.responses.push(p.page('sent').value); p.click('all', '20'); await tick();
  assert.equal(p.list.children.length, 0);
});

test('pagination prevents duplicate requests and leaves modified-click navigation alone', async () => {
  const p = paging();
  assert.equal(p.click('all', '', {ctrlKey:true}).event.prevented, undefined);
  assert.equal(p.requests.length, 0);
  let finish; p.responses.push(new Promise(resolve => {finish = resolve;}));
  p.click(); p.click();
  assert.equal(p.requests.length, 1);
  finish(p.page().value); await tick();
  assert.equal(p.list.children.length, 1);
});
