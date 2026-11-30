const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/email-preview-size.js', 'utf8');

function setup(width = 600) {
  const nodes = [], listeners = {}, callbacks = [];
  let height = 220;
  function element(tag, values = {}) {
    const node = {tagName:tag.toUpperCase(), childNodes:[], attrs:{},
      style:{getPropertyValue:key => values[key] || '', setProperty(key, value) {this[key] = value;}},
      append(child) {this.childNodes.push(child);},
      setAttribute(key, value) {this.attrs[key] = value;},
      attachShadow() {this.shadow = element('div'); return this.shadow;},
      getBoundingClientRect:() => ({height}), remove() {this.removed = true;}};
    nodes.push(node); return node;
  }
  const body = element('body', {'font-size':'15px', 'background':'url(https://invalid.test/tracker)'});
  body.append(element('script')); body.append(element('img')); body.append(element('iframe'));
  const link = element('a', {'color':'#42526b', 'display':'inline-block'});
  link.attrs = {href:'https://invalid.test/', onclick:'bad()'};
  link.append({nodeType:3, textContent:'Design guide'}); body.append(link);
  const frame = {clientWidth:width, srcdoc:'generated email', style:{}, getClientRects:() => width ? [{}] : []};
  const document = {querySelectorAll:() => [frame], createElement:element,
    createTextNode:text => ({nodeType:3, textContent:text}), body:element('body')};
  const window = {addEventListener:(name, handler) => {listeners[name] = handler;}};
  vm.runInNewContext(source, {document, window,
    DOMParser:class {parseFromString() {return {body};}}, requestAnimationFrame:fn => callbacks.push(fn)});
  return {frame, document, nodes, listeners, callbacks, resize(value) {height = value; listeners.resize();}, window};
}

test('fits content without changing the iframe document or sandbox', () => {
  const p = setup();
  assert.equal(p.frame.style.height, '222px');
  assert.equal(p.frame.srcdoc, 'generated email');
  const host = p.document.body.childNodes[0];
  assert.equal(host.removed, true);
  assert.equal(host.inert, true);
  assert.equal(host.attrs['aria-hidden'], 'true');
});

test('measurement copy omits active elements, attributes and URL styles', () => {
  const p = setup(), host = p.document.body.childNodes[0];
  const body = host.shadow.childNodes[0].childNodes[0];
  assert.equal(body.style['font-size'], '15px');
  assert.equal(body.style.background, undefined);
  assert.deepEqual(body.childNodes.slice(0, 3).map(n => n.textContent), ['', '', '']);
  const link = body.childNodes[3];
  assert.deepEqual(link.attrs, {});
  assert.equal(link.style.color, '#42526b');
  assert.equal(link.childNodes[0].textContent, 'Design guide');
});

test('resize recomputes content height and coalesces repeated events', () => {
  const p = setup(); p.resize(400); p.resize(400);
  assert.equal(p.callbacks.length, 1);
  p.callbacks.shift()();
  assert.equal(p.frame.style.height, '402px');
  p.resize(180); p.callbacks.shift()();
  assert.equal(p.frame.style.height, '182px');
});

test('closed disclosures do not receive zero-height previews', () => {
  const p = setup(0);
  assert.equal(p.frame.style.height, undefined);
  assert.equal(p.document.body.childNodes.length, 0);
});
