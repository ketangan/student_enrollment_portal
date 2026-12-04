const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/session-fields.js','utf8');

for (const split of [false, true]) test(`recurrence summary and date/time visibility preserve ${split ? 'class' : 'workshop'} presentation`, () => {
  const handlers = {}, fields = {};
  const input = value => ({value, parent:{}, closest(){return this.parent;}});
  Object.assign(fields, {mode:input('repeat'), starts_at:input(''), repeat_date:input('2030-01-07'),
    shared_start_time:input('16:00'), last_date:input('2030-01-21'), interval:input('1'),
    teacher:{value:'1',selectedIndex:0,options:[{textContent:'Music Teacher'}]}});
  const days = [{value:'0',checked:true}], count = {}, summary = {}, submit = {}, unit = {};
  const list = {items:[],replaceChildren(){this.items=[];},append(item){this.items.push(item);}};
  const dates = {querySelector:s=>({'[data-recurrence-count]':count,'[data-recurrence-summary]':split?summary:null,ul:list})[s]};
  const form = {dataset:split?{sessionSingular:'class',sessionPlural:'classes'}:{},
    hasAttribute:name=>split && name==='data-split-start',
    querySelector:s=>({'[data-recurrence-dates]':dates,'[data-repeat-unit]':unit,'button[type="submit"]':submit})[s] || fields[s.match(/^\[name="(.+)"\]$/)?.[1]],
    querySelectorAll:()=>days,addEventListener:(name,fn)=>{handlers[name]=fn;}};
  const area = {dataset:{},hasAttribute:()=>false,closest:s=>s==='form'?form:null,querySelectorAll:()=>[]};
  vm.runInNewContext(source,{window:{},document:{querySelectorAll:s=>s==='[data-weekday-times]'?[area]:[],createElement:()=>({})}});
  assert.equal(submit.textContent,split?'Create 3 classes':'Create 3 sessions');
  assert.equal(count.textContent,split?'3 classes with Music Teacher':'3 sessions');
  assert.equal(list.items.length,3);
  fields.mode.value='once';handlers.change();
  assert.equal(area.hidden,!split);assert.equal(fields.repeat_date.parent.hidden,!split);
  assert.equal(fields.shared_start_time.required,split);assert.equal(dates.hidden,true);
  assert.equal(submit.textContent,split?'Create class':'Create session');
  fields.mode.value='repeat';fields.interval.value='2';handlers.input();
  assert.equal(list.items.length,2);
  days[0].checked=false;handlers.change();assert.equal(list.items.length,0);
  assert.equal(submit.textContent,split?'Create 0 classes':'Create 0 sessions');
});

test('availability reuses weekday visibility for both times without changing recurrence mode', () => {
  const start = {value:'09:00'}, end = {value:'12:00'}, day = {checked:true,value:'0'};
  const row = {dataset:{timeDay:'0'},querySelectorAll:()=>[start,end]};
  const handlers = {};
  const form = {querySelector:()=>null,querySelectorAll:()=>[day],addEventListener:(name,fn)=>{handlers[name]=fn;}};
  const area = {dataset:{},hasAttribute:name=>name==='data-availability-hours',
    closest:selector=>selector==='form'?form:null,querySelectorAll:()=>[row]};
  const document = {querySelectorAll:selector=>selector==='[data-weekday-times]'?[area]:[]};
  vm.runInNewContext(source,{document,window:{}});
  assert.equal(area.hidden,false);assert.equal(row.hidden,false);
  assert.equal(start.required,true);assert.equal(end.required,true);
  day.checked=false;handlers.change();
  assert.equal(row.hidden,true);assert.equal(start.disabled,true);assert.equal(end.disabled,true);
  day.checked=true;handlers.change();
  assert.equal(end.disabled,false);assert.equal(end.value,'12:00');
});

test('seat controls respect bounds, emit input for pricing and mount once', () => {
  const nodes = [], handlers = {}, events = [];
  const seats = {value:'2', min:'1', max:'3', disabled:false,
    before(node){this.controls=node;},
    stepDown(){this.value=String(Math.max(Number(this.min),Number(this.value)-1));},
    stepUp(){this.value=String(Math.min(Number(this.max),Number(this.value)+1));},
    dispatchEvent(event){events.push(event);handlers.input();}};
  const form = {dataset:{},hasAttribute:()=>false,querySelector:s=>s.includes('capacity') ? seats : null,
    addEventListener:(name, fn)=>{handlers[name]=fn;}};
  const document = {querySelectorAll:selector=>selector==='[data-weekday-times]' ? [] : [form],createElement(tag){
    const node={tag,dataset:{},children:[],attrs:{},handlers:{},
      append(...items){this.children.push(...items);},
      setAttribute(name,value){this.attrs[name]=value;},
      addEventListener(name,fn){this.handlers[name]=fn;}};
    nodes.push(node);return node;
  }};
  const window = {};
  vm.runInNewContext(source,{document,window,Event:class {constructor(type,options){this.type=type;this.bubbles=options.bubbles;}}});
  const [,minus,plus]=nodes;
  assert.equal(minus.attrs['aria-label'],'Decrease seats');
  plus.handlers.click();assert.equal(seats.value,'3');assert.equal(plus.disabled,true);
  plus.handlers.click();assert.equal(seats.value,'3');
  seats.max='4';handlers.seatlimit();assert.equal(plus.disabled,false);
  seats.max='3';handlers.seatlimit();assert.equal(plus.disabled,true);
  minus.handlers.click();minus.handlers.click();assert.equal(seats.value,'1');assert.equal(minus.disabled,true);
  assert(events.every(e=>e.type==='input' && e.bubbles));
  seats.disabled=true;handlers.change();assert.equal(plus.disabled,true);
  seats.disabled=false;seats.value='';plus.handlers.click();assert.equal(seats.value,'1');
  window.SessionFields.mount(document);assert.equal(nodes.length,3);
});

test('session picker remains intact; repeat fields and notification choice stay synchronized', () => {
  function node() {return {dataset:{},children:[],handlers:{},append(...items){this.children.push(...items);},
    addEventListener(name,fn){this.handlers[name]=fn;},querySelector(selector){
      return this.children.flatMap(item=>item.children).find(item=>selector.includes(item.dataset.startPart));
    }};}
  const parent={querySelector:()=>({remove(){}}),prepend(pair){this.pair=pair;}};
  const start={type:'datetime-local',value:'2026-11-17T10:15',required:true,closest:()=>parent};
  let pickerDestroyed = false;
  start._flatpickr = {destroy(){pickerDestroyed = true;}};
  const notifications = [];
  const mode={...node(),value:'once'}, notify={...node(),checked:true}, hidden={value:'1',dispatchEvent(event){notifications.push(event);}};
  const interval={parent:{},closest(){return this.parent;}}, through={parent:{},closest(){return this.parent;}};
  const weekdays={parent:{},closest(){return this.parent;}};
  const fields={'input[name="starts_at"]':start,'[name="mode"]':mode,
    '[name="interval"]':interval,'[name="last_date"]':through,
    '.session-weekdays':weekdays,
    '[data-notify-customers]':notify,'[name="notify_customers"]':hidden};
  const form={dataset:{},querySelector:selector=>fields[selector] || null};
  const document={querySelectorAll:selector=>selector==='[data-weekday-times]' ? [] : [form],createElement:()=>node()};
  vm.runInNewContext(source,{document,window:{},Event});
  assert.equal(pickerDestroyed,false);
  assert.equal(start.type,'datetime-local');assert.equal(start.required,true);
  assert.equal(parent.pair,undefined);
  assert.equal(interval.parent.hidden,true);assert.equal(through.required,false);
  assert.equal(weekdays.parent.hidden,true);
  mode.value='repeat';mode.handlers.change();assert.equal(interval.parent.hidden,false);assert.equal(through.required,true);
  assert.equal(weekdays.parent.hidden,false);
  mode.value='once';mode.handlers.change();assert.equal(weekdays.parent.hidden,true);
  notify.checked=false;notify.handlers.change();assert.equal(hidden.value,'0');
  notify.checked=true;notify.handlers.change();assert.equal(hidden.value,'1');
  assert.equal(notifications.length,2);
  assert(notifications.every(event=>event.type==='input' && event.bubbles));
});

for (const attribute of ['data-session-preflight', 'data-new-session']) test(`${attribute} capacity retains its compact number input without a custom stepper`, () => {
  let wrapped = false;
  const capacity = {before(){wrapped = true;}};
  const form = {dataset:{},hasAttribute:name=>name===attribute,
    querySelector:selector=>selector.includes('capacity') ? capacity : null};
  vm.runInNewContext(source,{window:{},document:{querySelectorAll:selector=>selector==='[data-weekday-times]' ? [] : [form]}});
  assert.equal(wrapped,false);
});
