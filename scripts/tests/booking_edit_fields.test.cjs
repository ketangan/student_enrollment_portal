const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('static/scheduling/booking-edit-fields.js', 'utf8');

test('notification summary follows changes, preserves opt-out, and hides on revert', () => {
  const node = () => ({children:[], append(...children) {this.children.push(...children);}, replaceChildren() {this.children=[];}});
  const rows=node(), summary={}, note={}, toggle={checked:true}, save={dataset:{reservationSave:'save'}};
  const control={value:'Maya',tagName:'INPUT'};
  const handlers={};
  const form={elements:{namedItem:()=>control},querySelector:s=>s==='[data-reservation-save]'?save:({textContent:JSON.stringify([{name:'purchaser_name',label:'Customer',value:'Maya'}])}),addEventListener:(name,fn)=>handlers[name]=fn};
  const notice={dataset:{},closest:()=>form,querySelector:s=>({'[data-booking-change-rows]':rows,'[name=notify_customer]':toggle,'[data-booking-changes]':summary,'[data-customer-note]':note})[s]};
  const root={querySelector:s=>s==='[data-booking-notification]'?notice:null,createElement:node};
  const window={};vm.runInNewContext(source,{window,document:root});
  assert.equal(notice.hidden,true);
  assert.equal(save.textContent,'Save');
  control.value='<New name>';handlers.input();
  assert.equal(notice.hidden,false);assert.equal(rows.children.length,1);
  assert.equal(save.textContent,'Save and notify');
  assert.equal(rows.children[0].children[3].textContent,'<New name>');
  toggle.checked=false;handlers.change();assert.equal(note.hidden,true);
  assert.equal(save.textContent,'Save');
  control.value='Maya';handlers.input();assert.equal(notice.hidden,true);
  control.value='Changed';handlers.input();assert.equal(toggle.checked,false);
  save.dataset.reservationSave='confirm';
  save.textContent='Confirm changes';
  for (const checked of [true, false]) {
    toggle.checked=checked;
    handlers.change();
    assert.equal(save.textContent,'Confirm changes');
  }
  window.BookingEditFields.mount(root);assert.equal(notice.dataset.mounted,'1');
});

test('participant removal appears only for a reduction, and hidden choices cannot be submitted', () => {
  const choices = [{checked:true}, {checked:false}], hint = {}, quantity = {value:'3',addEventListener(_event, fn) {this.update=fn;}};
  const removals = {dataset:{originalCount:'3'},querySelectorAll:()=>choices,querySelector:()=>hint};
  const root = {querySelector:selector=>selector === '[data-booking-notification]' ? null : selector === '[data-original-count]' ? removals : quantity};
  const window = {};
  vm.runInNewContext(source,{window,document:root});
  assert.equal(removals.hidden,true);
  assert.equal(choices[0].checked,false);
  assert.ok(choices.every(choice=>choice.disabled));
  quantity.value='2'; quantity.update();
  assert.equal(removals.hidden,false); assert.match(hint.textContent,/Select 1 participant to remove/);
  assert.ok(choices.every(choice=>!choice.disabled));
  quantity.value='1'; quantity.update(); assert.match(hint.textContent,/Select 2 participants/);
  quantity.value='4'; quantity.update(); assert.equal(removals.hidden,true);
  window.BookingEditFields.mount({querySelector:()=>null});
});
