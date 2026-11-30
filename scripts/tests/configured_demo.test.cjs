const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync('static/demo/configured.js', 'utf8');

function setup({local = false, lazy = false} = {}) {
  const events = {};
  const loads = {};
  const observers = [];
  let height = 900;
  const frame = {
    src: lazy ? '' : 'http://localhost:8002/form/',
    dataset: {src: 'http://localhost:8002/form/'},
    style: {}, contentWindow: {},
    getAttribute(name) { return this[name]; },
    addEventListener(name, callback) { loads[name] = callback; },
    contentDocument: local ? {body: {getBoundingClientRect: () => ({height})}} : null,
  };
  const dialog = {opened: 0, querySelector: () => frame, showModal() { this.opened++; }};
  const open = {addEventListener(name, callback) { events[name] = callback; }};
  class ResizeObserver {
    constructor(callback) { this.callback = callback; observers.push(this); }
    observe() {}
    disconnect() { this.disconnected = true; }
  }
  vm.runInNewContext(source, {
    URL, ResizeObserver,
    document: {querySelectorAll: () => [frame], getElementById: id => id === 'registration-dialog' ? dialog : open},
    window: {ResizeObserver, location: {href: 'http://localhost:8002/demo/'}, addEventListener(name, callback) { events[name] = callback; }},
  });
  return {frame, dialog, events, loads, observers, setHeight: value => { height = value; }};
}

test('resizes cross-origin frames only for a valid message from their own origin and window', () => {
  const {frame, events} = setup();
  const message = {source: frame.contentWindow, origin: 'http://localhost:8002', data: {type: 'iframeResize', height: 950.2}};
  for (const invalid of [
    {...message, source: {}}, {...message, origin: 'https://untrusted.example'},
    {...message, data: {type: 'other', height: 100}},
    ...[0, -1, 30001, NaN, '900'].map(height => ({...message, data: {type: 'iframeResize', height}})),
  ]) events.message(invalid);
  assert.equal(frame.style.height, undefined);
  events.message(message);
  assert.equal(frame.style.height, '951px');
  events.message({...message, data: {type: 'iframeResize', height: 300}});
  assert.equal(frame.style.height, '300px');
});

test('local frame follows content growth, shrinkage and confirmation navigation', () => {
  const state = setup({local: true});
  state.loads.load();
  assert.equal(state.frame.style.height, '900px');
  state.setHeight(1300);
  state.observers[0].callback();
  assert.equal(state.frame.style.height, '1300px');
  state.setHeight(450);
  state.loads.load();
  assert.equal(state.observers[0].disconnected, true);
  assert.equal(state.frame.style.height, '450px');
  state.setHeight(0);
  state.observers[1].callback();
  assert.equal(state.frame.style.height, '450px');
});

test('popup loads once and reopens the same form without resetting entered values', () => {
  const {frame, dialog, events} = setup({lazy: true});
  assert.equal(frame.src, '');
  events.click();
  assert.equal(frame.src, frame.dataset.src);
  frame.src = 'http://localhost:8002/confirmation/';
  events.click();
  assert.equal(frame.src, 'http://localhost:8002/confirmation/');
  assert.equal(dialog.opened, 2);
});
