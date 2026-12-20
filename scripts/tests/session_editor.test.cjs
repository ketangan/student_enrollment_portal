const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/scheduling/session-editor.js', 'utf8');

function editor(group = false, validation = false, directory = false) {
  const node = () => ({hidden:false, value:'', textContent:'', children:[], handlers:{},
    attrs:{}, addEventListener(key, fn) {const previous=this.handlers[key]; this.handlers[key]=previous ? event=>{previous(event);return fn(event);} : fn;},
    hasAttribute(key) {return Object.hasOwn(this.attrs, key);},
    setAttribute(key,value) {this.attrs[key]=value;}, getAttribute(key) {return this.attrs[key] || null;}, focus() {},
    replaceChildren(...children) {this.children=children;}, append(...children) {this.children.push(...children);},
    add(child) {this.children.push(child);}});
  const names = ['student','enrollment','teacher','room','repeats','start_time','duration_minutes','capacity','roster','first_date','last_date'];
  const fields = Object.fromEntries(names.map(name => [name,node()]));
  Object.assign(fields.student,{value:'12'});
  Object.assign(fields.teacher,{value:'3'});
  Object.assign(fields.repeats,{value:'once'});
  Object.assign(fields.duration_minutes,{value:'30'});
  fields.capacity.value = '2';
  const selectors = ['#session-student-query','[data-student-results]','[data-show-students]',
    '[data-more-students]','[data-cancel-student-change]','[data-student-name]',
    '[data-student-email]','[data-selected-student]','[data-student-search]',
    '[data-resource-status]','[data-preview-dates]','[data-session-count]',
    '[data-save-session]','[data-finish-time]','[data-change-student]', '#group-roster-data',
    '[data-group-roster]', '[data-group-count]', '[data-group-capacity]'];
  const nodes = Object.fromEntries(selectors.map(key=>[key,node()]));
  if (directory) nodes['[data-show-students]'].setAttribute('data-student-directory','');
  nodes['[data-student-name]'].textContent='Original Student';
  nodes['[data-student-email]'].textContent='original@example.invalid';
  nodes['#group-roster-data'].textContent = '[]';
  const feedback=[];
  if (validation) {
    nodes['#session-date-limits']={textContent:JSON.stringify({today:'2026-12-04',latest:'2027-06-02'})};
    nodes['.session-form-error']=node();
    for (const name of ['first_date','start_time','capacity','teacher']) {
      const box={...node(),hidden:true,id:`${name}_feedback`,dataset:{fieldError:name},message:node(),today:node()};
      box.querySelector=selector=>selector==='[data-error-message]' ? box.message : name==='first_date' ? box.today : null;
      feedback.push(box);
      fields[name].type='text';
    }
  }
  const form = {...node(), dataset:{format:group ? 'group' : 'trial'}, isConnected:true,
    elements:{namedItem:name=>fields[name]}, querySelector:key=>nodes[key] || null,
    querySelectorAll:selector=>selector==='[data-field-error]' ? feedback :
      selector.startsWith('[name="') ? [fields[selector.slice(7,-2)]].filter(Boolean) : []};
  fields.first_date.dispatchEvent=()=>form.handlers.change({target:{name:'first_date'}});
  const timers=[];
  const window={location:{origin:'http://localhost'}};
  vm.runInNewContext(source, {window, URL, Intl, Date, Number, String, Event:class {},
    FormData:class { *[Symbol.iterator]() { for(const [key,field] of Object.entries(fields)) yield [key,field.value]; } },
    Option:class {constructor(text,value) {this.text=text;this.value=value;}},
    document:{createElement:()=>node()}, setTimeout:fn=>{timers.push(fn);return timers.length;},clearTimeout(){},
    fetch:async url=>({ok:true, json:async()=>url.searchParams.get('mode')==='validate' ?
      {date_limits:{today:'2026-12-04',latest:'2027-06-02'},errors:{
        first_date:fields.first_date.value && fields.first_date.value<'2026-12-04' ? [{message:"Can't start in the past.",code:'past_date'}] : [],
        teacher:fields.teacher.value ? [] : [{message:'This field is required.'}],
        start_time:fields.first_date.value==='2026-12-04' && fields.start_time.value==='10:00' ? [{message:'Choose a time in the future.'}] : []}} :
      url.searchParams.get('mode')==='students' ?
      directory ? {count:1,students:[{id:7,name:'Class Student',email:'family@example.invalid'}]} :
      {count:1,students:[{id:'',enrollment:39,name:'Enrolled Student',email:'parent@example.invalid'}]} :
      {teachers:[{id:3,name:'Selected',available:false,reason:'Busy'}, {id:4,name:'Other',available:false,reason:'Busy'}],rooms:[],dates:[]}})
  });
  window.LessonSessionEditor.mount({querySelector:()=>form},'/editor/');
  return {fields,nodes,form,timers,feedback};
}

test('blur errors retain typed dates and Use today revalidates time',async()=>{
  const e=editor(false,true), box=e.feedback[0];
  assert.equal(box.hidden,true);
  assert.equal(e.fields.first_date.min,'2026-12-04');
  e.fields.first_date.value='2026-12-01'; e.fields.start_time.value='10:00';
  e.form.handlers.focusout({target:{name:'first_date',type:'date'}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(box.hidden,false);
  assert.equal(e.fields.first_date.value,'2026-12-01');
  assert.equal(e.fields.first_date.attrs['aria-invalid'],'true');
  assert.equal(box.today.hidden,false);
  box.today.handlers.click();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(e.fields.first_date.value,'2026-12-04');
  assert.equal(box.hidden,true);
  assert.equal(e.feedback[1].hidden,false);
});

test('untouched required fields stay quiet until blur and clear after correction',async()=>{
  const e=editor(false,true), box=e.feedback[3]; e.fields.teacher.value='';
  e.form.handlers.focusout({target:{name:'first_date',type:'date'}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(box.hidden,true);
  e.form.handlers.focusout({target:{name:'teacher',type:'select-one'}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(box.hidden,false);
  e.fields.teacher.value='3'; e.form.handlers.change({target:{name:'teacher'}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(box.hidden,true);
});

test('Change and Cancel change preserve the original student and email',async()=>{
  const e=editor();
  e.nodes['[data-change-student]'].handlers.click();
  assert.equal(e.fields.student.value,'12');
  assert.equal(e.nodes['[data-cancel-student-change]'].hidden,false);
  e.nodes['[data-cancel-student-change]'].handlers.click();
  assert.equal(e.fields.student.value,'12');
  assert.equal(e.nodes['[data-student-name]'].textContent,'Original Student');
  assert.equal(e.nodes['[data-student-email]'].textContent,'original@example.invalid');
  assert.equal(e.nodes['[data-student-search]'].hidden,true);
  await new Promise(resolve=>setImmediate(resolve));
});

test('selecting enrolled application replaces student only after choosing a result',async()=>{
  const e=editor();
  e.nodes['[data-change-student]'].handlers.click();
  await new Promise(resolve=>setImmediate(resolve));
  e.nodes['[data-student-results]'].children[0].handlers.click();
  assert.equal(e.fields.student.value,'');
  assert.equal(e.fields.enrollment.value,39);
  assert.equal(e.nodes['[data-student-email]'].textContent,'parent@example.invalid');
  assert.equal(e.nodes['[data-cancel-student-change]'].hidden,true);
  await new Promise(resolve=>setImmediate(resolve));
});

test('selected unavailable teacher remains submitted, other unavailable choices disabled',async()=>{
  const e=editor();
  await e.timers[0]();
  assert.equal(e.fields.teacher.value,'3');
  assert.equal(e.fields.teacher.children[1].disabled,false);
  assert.equal(e.fields.teacher.children[2].disabled,true);
  assert.match(e.fields.teacher.children[1].text,/Busy/);
});

test('typing exact times and durations updates finish time before blur',()=>{
  const e=editor();
  e.fields.start_time.value='15:17';
  e.fields.duration_minutes.value='47';
  e.form.handlers.input({target:{name:'duration_minutes'}});
  assert.match(e.nodes['[data-finish-time]'].textContent,/4:04|16:04/);
  e.fields.start_time.value='';
  e.form.handlers.input({target:{name:'start_time'}});
  assert.equal(e.nodes['[data-finish-time]'].textContent,'');
});

test('group selections are staged, deduplicated and removable without changing single-student fields',async()=>{
  const e=editor(true);
  await new Promise(resolve=>setImmediate(resolve));
  const choose=e.nodes['[data-student-results]'].children[0].handlers.click;
  choose(); choose();
  assert.equal(e.fields.roster.value,'["e:39"]');
  assert.equal(e.fields.student.value,'12');
  assert.match(e.nodes['[data-group-count]'].textContent,/1 of 2/);
  e.nodes['[data-group-roster]'].children[0].children[1].handlers.click();
  assert.equal(e.fields.roster.value,'[]');
  await new Promise(resolve=>setImmediate(resolve));
});

test('only directory rosters retain students when the program changes',async()=>{
  for (const directory of [false, true]) {
    const e=editor(true,false,directory);
    await new Promise(resolve=>setImmediate(resolve));
    const search=e.nodes['#session-student-query'];
    const results=e.nodes['[data-student-results]'];
    search.value='student';
    results.hidden=false;
    results.children[0].handlers.click();
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(e.fields.roster.value,directory ? '["s:7"]' : '["e:39"]');
    if (directory) {
      assert.equal(search.value,'');
      assert.equal(results.hidden,true);
      assert.equal(e.nodes['[data-show-students]'].textContent,'Show students not in this class (1)');
    }
    e.form.handlers.change({target:{name:'service'}});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(e.fields.roster.value,directory ? '["s:7"]' : '[]');
  }
});

test('group picker stops selecting students at capacity',async()=>{
  const e=editor(true);
  e.fields.capacity.value='0';
  await new Promise(resolve=>setImmediate(resolve));
  const button=e.nodes['[data-student-results]'].children[0];
  assert.equal(button.disabled,true);
  button.handlers.click();
  assert.equal(e.fields.roster.value,'[]');
});
