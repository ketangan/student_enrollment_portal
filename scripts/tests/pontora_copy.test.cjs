const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const filename = path.resolve(__dirname, '../../static/pontora/copy.js');
const source = fs.readFileSync(filename, 'utf8');

function page({clipboard = 'ok', sources = {}} = {}) {
  let onClick;
  const timers = [];
  const written = [];
  const navigator = clipboard === 'missing' ? {} : {clipboard: {
    writeText(text) { written.push(text); return clipboard === 'ok' ? Promise.resolve() : Promise.reject(new Error('denied')); },
  }};
  const document = {
    addEventListener(name, fn) { if (name === 'click') onClick = fn; },
    getElementById: (id) => sources[id] || null,
  };
  const window = {setTimeout: (fn) => timers.push(fn)};
  vm.runInNewContext(source, {document, navigator, window}, {filename});
  // A copy button; without a label element the script writes to the button itself.
  function button(target, label) {
    const self = {
      textContent: 'Copy', attrs: {'data-pt-copy': target},
      getAttribute(key) { return this.attrs[key] || null; },
      setAttribute(key, value) { this.attrs[key] = value; },
      closest: (selector) => (selector === '[data-pt-copy]' ? self : null),
      querySelector: () => label || null,
    };
    return self;
  }
  function label(text) {
    return {textContent: text, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k] || null; }};
  }
  const flush = () => new Promise((resolve) => setImmediate(resolve));
  return {click: (target) => onClick({target}), button, label, written, timers, flush};
}

test('copies an input value, shows Copied, then restores the label', async () => {
  const p = page({sources: {link: {value: 'https://demo.example.test/x'}}});
  const label = p.label('Copy link');
  p.click(p.button('link', label));
  await p.flush();
  assert.deepEqual(p.written, ['https://demo.example.test/x']);
  assert.equal(label.textContent, 'Copied');
  p.timers.forEach((fn) => fn());
  assert.equal(label.textContent, 'Copy link');
});

test('copies the visible text of an element without a value', async () => {
  const p = page({sources: {report: {innerText: 'Root cause: timeout'}}});
  p.click(p.button('report', p.label('Copy')));
  await p.flush();
  assert.deepEqual(p.written, ['Root cause: timeout']);
});

test('a second click while Copied is showing keeps the original label to restore', async () => {
  const p = page({sources: {link: {value: 'x'}}});
  const label = p.label('Copy link');
  const control = p.button('link', label);
  p.click(control);
  await p.flush();
  p.click(control);
  await p.flush();
  p.timers.forEach((fn) => fn());
  assert.equal(label.textContent, 'Copy link');
});

test('a refused clipboard write says so instead of failing silently', async () => {
  const p = page({clipboard: 'denied', sources: {link: {value: 'x'}}});
  const label = p.label('Copy');
  p.click(p.button('link', label));
  await p.flush();
  assert.equal(label.textContent, 'Copy failed');
  p.timers.forEach((fn) => fn());
  assert.equal(label.textContent, 'Copy');
});

test('a button without its own label element updates the button text', async () => {
  const p = page({sources: {link: {value: 'x'}}});
  const control = p.button('link');
  p.click(control);
  await p.flush();
  assert.equal(control.textContent, 'Copied');
});

test('unrelated clicks, missing sources and browsers without a clipboard do nothing', async () => {
  const p = page({sources: {}});
  p.click({closest: () => null});
  p.click(p.button('missing', p.label('Copy')));
  const none = page({clipboard: 'missing', sources: {link: {value: 'x'}}});
  none.click(none.button('link', none.label('Copy')));
  await p.flush();
  assert.deepEqual(p.written, []);
  assert.deepEqual(none.written, []);
});
