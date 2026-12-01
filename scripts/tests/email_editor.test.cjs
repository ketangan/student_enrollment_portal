const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/email-editor.js', 'utf8');
const tokensSource = fs.readFileSync('static/admin/email-template-tokens.js', 'utf8');

function element(extra = {}) {
  return {listeners: {}, attributes: {}, value: '', hidden: true, textContent: '', innerHTML: '',
    addEventListener(name, fn) { const previous = this.listeners[name]; this.listeners[name] = previous ? (...args) => { previous(...args); fn(...args); } : fn; },
    dispatchEvent(event) { this.listeners[event.type]?.(event); },
    setAttribute(name, value) { this.attributes[name] = value; },
    focus() { this.focused = true; this.listeners.focus?.(); },
    ...extra};
}

function page({empty = false, template = false, saved = false, deletable = false, response = {message:'Test accepted'}, reject = false} = {}) {
  const textarea = element({value: saved ? '<p>Draft</p>' : ''});
  const editor = element({contains: node => node === editor});
  const toolbar = element();
  const label = {};
  const subject = element({selectionStart: 0, selectionEnd: 0,
    setRangeText(text) { this.value += text; }});
  const heading = element({selectionStart: 0, selectionEnd: 0,
    setRangeText(text) { this.value += text; }});
  const selector = template ? null : element();
  const token = element({dataset: {token: 'first_name'}});
  const menuSummary = element();
  const menu = element({open: true, querySelector: () => menuSummary});
  const linkToken = template ? null : element();
  const linkNote = element(), linkHint = element(), testStatus = element();
  const deleteOpen = element(), deleteKeep = element(), deleteFooter = element({hidden:false}), deleteInput = element({disabled:true});
  const deleteConfirm = element({querySelector:() => deleteInput});
  const wrapper = {querySelector: selector => ({textarea, '[contenteditable]': editor,
    '[role="toolbar"]': toolbar, label}[selector])};
  const form = element({querySelector: name => ({'[data-email-editor]': wrapper, '[name="subject"]': subject,
    '[name="template"]': selector, '[name="link_token"]': linkToken,
    '[data-email-link-note]': linkNote, '[data-email-link-hint]': linkHint,
    '[data-test-email-status]': testStatus, '[data-template-delete-open]': deletable ? deleteOpen : null,
    '[data-template-delete-confirm]':deleteConfirm, '[data-template-footer]':deleteFooter,
    '[data-template-delete-keep]':deleteKeep}[name]), getAttribute: () => '/template/',
    querySelectorAll: name => ({'[name="heading"]': [heading], '[data-token]': [token], '.email-insert-fields': [menu]}[name] || [])});
  const payload = {subject: 'Welcome', body: '<p>Ready</p>', link_token: 'signed-link', link_hint: 'Adds a guest details button.'};
  const range = {commonAncestorContainer: editor, cloneRange() { return this; },
    selectNodeContents() {}, collapse() {}, deleteContents() {}, insertNode(node) { editor.innerHTML += node.textContent; }};
  const selection = {rangeCount: 0, anchorNode: editor, focusNode: editor,
    getRangeAt: () => range,
    removeAllRanges() { this.removed = true; }, addRange() { this.added = true; }};
  const commands = [], alerts = [];
  const window = {getSelection: () => selection, confirm: () => true, prompt: () => 'https://example.invalid', alert: text => alerts.push(text)};
  const document = element({querySelector: name => ({'[data-email-form]': empty ? null : form}[name]),
    createRange: () => range, createTextNode: text => ({textContent: text}),
    getElementById: id => template ? null : ({textContent: JSON.stringify({'': {subject:'',body:''}, '1': payload,
      '2': {subject: 'Visit update', body: '<p>Please review the changes.</p>'}})}),
    execCommand(command, _, value) { commands.push({command, value}); if (command === 'insertText') editor.innerHTML += value; }});
  const requests = [];
  const context = vm.createContext({document, window, Event,
    FormData: class extends Map { constructor() { super(); } },
    fetch: async (url, options) => { requests.push({url, options});
      if (reject) throw new Error('network');
      return {json: async () => response}; }});
  vm.runInContext(tokensSource, context, {filename: 'static/admin/email-template-tokens.js'});
  vm.runInContext(source, context, {filename: 'static/scheduling/email-editor.js'});
  return {form, textarea, editor, subject, heading, selector, token, toolbar, linkToken, linkNote, linkHint,
    selection, commands, alerts, document, window, testStatus, requests, menu, menuSummary,
    deleteOpen, deleteKeep, deleteFooter, deleteInput, deleteConfirm};
}
const click = (element, button) => element.listeners.click({target: {closest: () => button}});

test('saved message deletion requires inline confirmation and Keep restores focus', async () => {
  const p = page({template:true, deletable:true});
  p.deleteOpen.listeners.click();
  assert.equal(p.deleteConfirm.hidden, false);
  assert.equal(p.deleteFooter.hidden, true);
  assert.equal(p.deleteInput.disabled, false);
  assert.equal(p.deleteKeep.focused, true);
  p.deleteKeep.listeners.click();
  assert.equal(p.deleteConfirm.hidden, true);
  assert.equal(p.deleteFooter.hidden, false);
  assert.equal(p.deleteInput.disabled, true);
  assert.equal(p.deleteOpen.focused, true);
  await p.form.listeners.submit({submitter:{value:'delete'}, preventDefault() {assert.fail('Delete must not validate unsaved body');}});
  assert.equal(p.alerts.length, 0);
});

test('insert field menu closes after selection and returns focus on Escape', () => {
  const p = page({template: true});
  click(p.menu, p.token);
  assert.equal(p.menu.open, false);
  p.menu.open = true;
  p.menu.listeners.keydown({key: 'Escape'});
  assert.equal(p.menu.open, false);
  assert.equal(p.menuSummary.focused, true);
});

test('no editor is a no-op; server-sanitized draft is restored', () => {
  page({empty: true});
  const p = page({saved: true});
  assert.equal(p.editor.innerHTML, '<p>Draft</p>');
  assert.equal(p.textarea.hidden, true);
  assert.equal(p.editor.hidden, false);
  assert.equal(p.toolbar.hidden, false);
  p.window.confirm = () => false;
  p.selector.value = '1'; p.selector.listeners.change();
  assert.equal(p.editor.innerHTML, '<p>Draft</p>');
  assert.equal(p.selector.value, '');
});

test('template selection, replacement cancellation and blank reset preserve the right link', () => {
  const p = page();
  p.selector.value = '1'; p.selector.listeners.change();
  assert.equal(p.subject.value, 'Welcome');
  assert.equal(p.textarea.value, '<p>Ready</p>');
  assert.equal(p.linkToken.value, 'signed-link');
  assert.equal(p.linkNote.hidden, false);
  assert.equal(p.linkHint.textContent, 'Adds a guest details button.');
  p.editor.innerHTML = '<p>Edited</p>'; p.editor.listeners.input();
  p.subject.listeners.input();
  p.window.confirm = () => false;
  p.selector.value = '1'; p.selector.listeners.change();
  assert.equal(p.editor.innerHTML, '<p>Edited</p>');
  assert.equal(p.selector.value, '1');
  assert.equal(p.linkToken.value, 'signed-link');
  p.window.confirm = () => true;
  p.selector.value = ''; p.selector.listeners.change();
  assert.equal(p.selector.value, '');
  assert.equal(p.editor.innerHTML, '');
  assert.equal(p.subject.value, '');
  assert.equal(p.linkToken.value, '');
  assert.equal(p.linkNote.hidden, true);
  p.selector.listeners.change();
  p.selector.value = 'missing'; p.selector.listeners.change();
  assert.equal(p.selector.value, '');
});

test('switching unedited templates updates subject and body without confirmation', () => {
  const p = page();
  p.window.confirm = () => { throw new Error('Unedited templates must switch immediately'); };
  for (const [id, subject, body] of [['1', 'Welcome', '<p>Ready</p>'],
    ['2', 'Visit update', '<p>Please review the changes.</p>'], ['1', 'Welcome', '<p>Ready</p>']]) {
    p.selector.value = id; p.selector.listeners.change();
    assert.equal(p.subject.value, subject);
    assert.equal(p.editor.innerHTML, body);
    assert.equal(p.textarea.value, body);
  }
  p.subject.value = 'My edit'; p.subject.listeners.input();
  p.window.confirm = () => false;
  p.selector.value = '2'; p.selector.listeners.change();
  assert.equal(p.selector.value, '1');
  assert.equal(p.subject.value, 'My edit');
  assert.equal(p.textarea.value, '<p>Ready</p>');
});

test('formatting restores selection; link prompts reject unsafe schemes and allow cancellation', () => {
  const p = page();
  p.document.listeners.selectionchange();
  p.selection.rangeCount = 1;
  p.selection.focusNode = {};
  p.document.listeners.selectionchange();
  p.selection.focusNode = p.editor;
  p.document.listeners.selectionchange();
  click(p.toolbar, null);
  click(p.toolbar, {dataset: {command: 'bold'}});
  assert.ok(p.selection.removed && p.selection.added);
  click(p.toolbar, {dataset: {command: 'createLink'}});
  assert.equal(p.commands[1].value, 'https://example.invalid');
  p.window.prompt = () => null;
  click(p.toolbar, {dataset: {command: 'createLink'}});
  p.window.prompt = () => 'javascript:bad()';
  click(p.toolbar, {dataset: {command: 'createLink'}});
  assert.equal(p.commands.length, 2);
  assert.equal(p.alerts.length, 1);
});

test('paste uses plain text and drop is blocked', () => {
  const p = page();
  let prevented = 0;
  p.editor.listeners.paste({preventDefault() { prevented++; }, clipboardData: {getData(type) { assert.equal(type, 'text/plain'); return 'Pasted'; }}});
  p.editor.listeners.drop({preventDefault() { prevented++; }});
  assert.equal(prevented, 2);
  assert.equal(p.commands[0].command, 'insertText');
  assert.equal(p.textarea.value, 'Pasted');
});

test('reservation tokens insert into focused subject or message', () => {
  const p = page({template: true});
  p.token.listeners.click();
  assert.equal(p.editor.innerHTML, '{{first_name}}');
  p.subject.focus(); p.token.listeners.click();
  assert.equal(p.subject.value, '{{first_name}}');
  p.editor.focus(); p.token.listeners.click();
  assert.equal(p.editor.innerHTML, '{{first_name}}{{first_name}}');
  p.selection.rangeCount = 1;
  p.document.listeners.selectionchange();
  p.token.listeners.click();
  assert.equal(p.editor.innerHTML, '{{first_name}}{{first_name}}{{first_name}}');
});

test('booking heading tokens use the focused input without changing the message', () => {
  const p = page({template: true});
  p.heading.focus(); p.token.listeners.click();
  assert.equal(p.heading.value, '{{first_name}}');
  assert.equal(p.editor.innerHTML, '');
});

test('shared Enrollment token insertion works without a booking form or change callback', () => {
  const p = page({empty: true});
  p.window.EmailTemplateTokens.attach({editor: p.editor, subject: p.subject, buttons: [p.token]});
  p.token.listeners.click();
  assert.equal(p.editor.innerHTML, '{{first_name}}');
  p.subject.focus(); p.token.listeners.click();
  assert.equal(p.subject.value, '{{first_name}}');
  p.window.getSelection = () => null;
  p.document.listeners.selectionchange();
});

test('submission syncs rich text; blank and oversized messages stay in the form', () => {
  const p = page();
  let prevented = 0;
  const event = {preventDefault() { prevented++; }};
  p.form.listeners.submit(event);
  assert.equal(prevented, 1);
  p.editor.textContent = 'Hello'; p.editor.innerHTML = '<b>Hello</b>';
  p.form.listeners.submit(event);
  assert.equal(p.textarea.value, '<b>Hello</b>');
  assert.equal(prevented, 1);
  p.editor.innerHTML = 'x'.repeat(20001);
  p.form.listeners.submit(event);
  assert.equal(prevented, 2);
});

test('test send stays in editor, sends current draft once and reports result', async () => {
  const p = page({template:true});
  p.editor.textContent = 'New draft'; p.editor.innerHTML = '<b>New draft</b>';
  const button = {value:'send_test'};
  let prevented = false;
  await p.form.listeners.submit({submitter:button, preventDefault() { prevented = true; }});
  assert.ok(prevented);
  assert.equal(p.requests.length, 1);
  assert.equal(p.requests[0].options.body.get('action'), 'send_test');
  assert.equal(p.textarea.value, '<b>New draft</b>');
  assert.equal(p.testStatus.textContent, 'Test accepted');
  assert.equal(button.disabled, false);
});

test('test send explains validation and uncertain delivery without retrying', async () => {
  for (const options of [{response:{errors:{test_recipient:['Enter a valid email address.']}}}, {reject:true}]) {
    const p = page(options);
    p.editor.textContent = 'Hello';
    await p.form.listeners.submit({submitter:{value:'send_test'}, preventDefault() {}});
    assert.equal(p.requests.length, 1);
    assert.match(p.testStatus.textContent, options.reject ? /could not be confirmed/ : /Email address:/);
  }
});
