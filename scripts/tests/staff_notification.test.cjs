const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/staff-notification.js', 'utf8');

function page(hiddenToggle=false) {
  const handlers={}, timers=[], requests=[];
  const button={addEventListener:(n,fn)=>{handlers.click=fn;},setAttribute(n,v){this[n]=v;}};
  const toggle={checked:true,hasAttribute:()=>hiddenToggle};
  const fields={}, note={}, saved={}, text={}, status={}, subject={}, count={};
  const template={value:'default'}, message={value:'Typed note'}, recipient={value:'2',
    replaceChildren(...options){this.options=options;this.value=options[0]?.value || '';}};
  const preview={hidden:true}, frame={srcdoc:'original',style:{},dataset:{}};
  const hidden={value:'1'};
  const contact={value:'Original customer'};
  recipient.options=[{textContent:contact.value}];
  const form={elements:{namedItem:key=>key==='purchaser_name' && !hiddenToggle ? contact : null},action:'/change/',querySelector:()=>hidden,addEventListener:(n,fn)=>{handlers[n]=fn;}};
  const module={dataset:{},isConnected:true,closest:()=>form,querySelector:s=>({
    'input[type=checkbox]':toggle, '[data-notification-fields]':fields,
    '[name=notification_template]':template, '[name=customer_message]':message,
    '[data-preview-recipient]':recipient, '[data-notification-preview]':preview,
    '[data-notification-preview-toggle]':button, '[data-notification-status]':status,
    'iframe':frame, '[data-customer-note]':note, '[data-notification-saved-message]':saved,
    '[data-preview-subject]':subject, '[data-template-message]':text, '[data-notification-recipient-count]':count,
  }[s])};
  const document={querySelectorAll:()=>[module],createElement:()=>({}),body:{}};
  const window={};
  vm.runInNewContext(source,{window,document,MutationObserver:class{observe(){}},AbortController,
    FormData:class{set(k,v){this[k]=v;}},setTimeout:fn=>{timers.push(fn);return timers.length;},clearTimeout:()=>{},
    fetch:(url,options)=>new Promise(resolve=>requests.push({url,options,resolve}))});
  return {contact,module,document,window,handlers,timers,requests,button,toggle,fields,note,saved,text,status,subject,
    template,message,recipient,preview,frame,hidden,count};
}
const settle=async(p,index,data={html:'rendered',subject:'Subject',message:'Saved wording'},ok=true)=>{
  p.requests[index].resolve({ok,json:async()=>data});
};

test('default is read-only, preview collapsed, recipient compact control is sent to shared endpoint',async()=>{
  const p=page();
  assert.equal(p.preview.hidden,true); assert.equal(p.note.hidden,true); assert.equal(p.message.disabled,true);
  const done=p.timers.pop()();
  assert.equal(p.requests[0].options.headers['X-Notification-Preview'],'1');
  assert.equal(p.requests[0].options.body.preview_recipient,'2');
  await settle(p,0); await done;
  assert.equal(p.text.textContent,'Saved wording'); assert.equal(p.subject.textContent,'Subject');
  assert.equal(p.frame.srcdoc,'rendered'); assert.equal(p.preview.hidden,true);
  p.handlers.click(); assert.equal(p.preview.hidden,false); assert.equal(p.button['aria-expanded'],'true');
  p.handlers.click(); assert.equal(p.preview.hidden,true); assert.equal(p.button['aria-expanded'],'false');
});
test('custom requires text only when enabled and preserves typed content when switching',()=>{
  const p=page(true); p.template.value='custom'; p.handlers.input({target:p.template});
  assert.equal(p.message.required,true); assert.equal(p.message.disabled,false);
  assert.equal(p.saved.hidden,true); assert.equal(p.note.hidden,false);
  p.toggle.checked=false; p.handlers.change({target:p.toggle});
  assert.equal(p.fields.hidden,true); assert.equal(p.message.required,false); assert.equal(p.hidden.value,'0');
  assert.equal(p.message.value,'Typed note');
  p.toggle.checked=true; p.template.value='default'; p.handlers.change({target:p.template});
  assert.equal(p.hidden.value,'1'); assert.equal(p.message.disabled,true); assert.equal(p.message.value,'Typed note');
});
test('stale responses cannot replace newer content, and typing never resizes the frame',async()=>{
  const p=page(); const first=p.timers.pop()();
  p.handlers.input({target:p.message});
  assert.equal(p.requests[0].options.signal.aborted,true);
  await settle(p,0,{html:'stale'}); await first;
  assert.equal(p.frame.srcdoc,'original'); assert.equal(p.frame.style.height,undefined);
  const latest=p.timers.pop()(); await settle(p,1); await latest;
  assert.equal(p.frame.srcdoc,'rendered');
});
test('errors hide stale previews instead of presenting them as current',async()=>{
  const p=page(); const done=p.timers.pop()();
  await settle(p,0,{error:'Choose an available template'},false); await done;
  assert.equal(p.status.textContent,'Choose an available template'); assert.equal(p.frame.dataset.updating,'');
});
test('off, absent recipient, detached modules and internal notes are safe',async()=>{
  const p=page(); const count=p.timers.length;
  p.handlers.input({target:{name:'reason'}}); assert.equal(p.timers.length,count);
  p.handlers.input({target:{name:'adjustment_note'}}); assert.equal(p.timers.length,count);
  p.toggle.checked=false; p.handlers.change({target:p.toggle}); await p.timers.pop()(); assert.equal(p.requests.length,0);
  p.toggle.checked=true; p.recipient.value=''; p.handlers.change({target:p.recipient}); await p.timers.pop()(); assert.equal(p.requests.length,0);
  p.recipient.value='2'; p.handlers.change({target:p.recipient}); const done=p.timers.pop()();
  p.module.isConnected=false; await settle(p,0); await done; assert.equal(p.frame.srcdoc,'original');
  const size=p.timers.length; p.window.StaffNotification.mount(p.document); assert.equal(p.timers.length,size);
});
test('recurring scope refreshes eligible recipients without resetting an eligible selection',()=>{
  const p=page();
  const update=p.handlers.notificationrecipients;
  update({detail:[{id:1,name:'Alex'},{id:2,name:'Morgan'}]});
  assert.equal(p.recipient.value,'2'); assert.equal(p.count.textContent,'2 recipients');
  const timers=p.timers.length;
  update({detail:[{id:1,name:'Alex'},{id:2,name:'Morgan'}]});
  assert.equal(p.timers.length,timers);
  update({detail:[{id:1,name:'Alex'}]});
  assert.equal(p.recipient.value,'1'); assert.equal(p.count.textContent,'1 recipient');
  assert.equal(p.frame.dataset.updating,'');
  update({detail:[]}); assert.equal(p.recipient.value,''); assert.equal(p.count.textContent,'0 recipients');
});

test('editing the contact updates the preview name without changing the reservation id',()=>{
  const p=page();
  p.contact.value='Jordan';
  p.handlers.input({target:p.contact});
  assert.equal(p.recipient.options[0].textContent,'Jordan');
  assert.equal(p.recipient.value,'2');
});
