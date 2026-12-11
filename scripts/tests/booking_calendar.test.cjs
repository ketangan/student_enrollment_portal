const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const filename = require('node:path').resolve('static/scheduling/calendar.js');
const source = fs.readFileSync(filename, 'utf8');

test('session deep link highlights and focuses only the requested occurrence', () => {
  const p = page({search:'?view=calendar&focus=lesson-7'});
  const el = element();
  const classes = new Set();
  el.classList = {add:value=>classes.add(value)};
  let scrolled = 0, focused = 0;
  el.scrollIntoView = () => scrolled++;
  el.focus = () => focused++;
  p.options.eventDidMount({el, event:{id:'lesson-7',title:'Piano',extendedProps:{editorUrl:'/edit/'}}});
  assert.ok(classes.has('calendar-session-highlight'));
  assert.equal(scrolled, 1);
  assert.equal(focused, 1);
  const other = element();
  p.options.eventDidMount({el:other,event:{id:'lesson-8',title:'Piano',extendedProps:{}}});
  assert.equal(other.classList, undefined);
});

test('school editor opens directly from month events as well as week events', () => {
  const p = page({search:'?view=calendar&range=month'});
  p.options.eventClick({event:{id:'lesson-7',extendedProps:{editorUrl:'/edit/7/'}}});
  assert.equal(p.editors[0].url, '/edit/7/');
});

test('agenda details use the same modal without navigation', () => {
  const p = page({agenda:true, config:{listView:true}});
  const link = element('button');
  link.getAttribute = () => null;
  link.closest = () => ({dataset:{calendarEventId:'lesson-7'}});
  p.nodes['calendar-agenda-rows'].querySelectorAll = () => [link];
  const event = {id:'lesson-7',extendedProps:{editorUrl:'/edit/7/',agendaHtml:'<tr></tr>'}};
  p.options.eventSources[0].events({startStr:'2030-01-01',endStr:'2030-01-08'}, () => {});
  p.requests.at(-1).resolve({ok:true,json:async()=>({events:[event]})});
  return new Promise(resolve=>setImmediate(resolve)).then(() => {
    let prevented = false;
    link.listeners.click({preventDefault(){prevented=true;}});
    assert.ok(prevented);
    assert.equal(p.editors[0].url, '/edit/7/');
    assert.equal(link.href, undefined);
  });
});

test('opt-in calendar scrolls only for visible sessions outside display hours', async () => {
  const config = {scrollOutsideHoursOnly:true, slotMinTime:'09:00:00', slotMaxTime:'18:00:00', compactDensity:true, resourceDay:false};
  const p = page({config});
  const load = async events => {
    p.options.eventSources[0].events({startStr:'2030-01-01',endStr:'2030-01-08'}, () => {});
    p.requests.at(-1).resolve({ok:true,json:async()=>({events})});
    await new Promise(resolve=>setImmediate(resolve));
  };
  const event = (start,end) => ({start:`2030-01-01T${start}`,end:`2030-01-01T${end}`,extendedProps:{}});
  assert.equal(p.options.height,'auto');
  await load([event('09:00:00','18:00:00')]);
  assert.equal(p.options.height,'auto');
  await load([event('08:30:00','09:30:00')]);
  assert.equal(p.options.height,'612px');
  await load([event('17:30:00','18:00:01')]);
  assert.equal(p.options.height,'612px');
  await load([]);
  assert.equal(p.options.height,'auto');
  p.ranges[2].listeners.click();
  assert.equal(p.options.height,'612px');
  p.ranges[0].listeners.click();
  assert.equal(p.options.height,'auto');
  assert.equal(page().options.height,'680px');
});

test('configured calendar hours and larger slots preserve phone targets and outside-hour events', () => {
  const config = {compactSlots:true, compactDensity:true, slotMinTime:'09:00:00', slotMaxTime:'18:00:00', slotHeight:36};
  const p = page({config});
  assert.equal(p.options.slotMinTime, '09:00:00');
  assert.equal(p.options.slotMaxTime, '18:00:00');
  assert.equal(p.options.slotHeight, 36);
  assert.equal(p.options.flexibleSlotTimeLimits, true);
  assert.equal(page({touch:true,config}).options.slotHeight, 48);
});

test('compact school presentation preserves shared defaults and labels formats without HTML', () => {
  const normal = page();
  const compact = page({config:{compactCalendar:true, slotMaxTime:'22:00:00', compactSlots:true}});
  assert.equal(compact.options.slotHeight,24);
  assert.equal(compact.options.slotMaxTime,'22:00:00');
  assert.equal(compact.options.height,normal.options.height);
  const dense = page({config:{compactCalendar:true,compactSlots:true,compactDensity:true}});
  assert.equal(dense.options.slotHeight,22);
  assert.equal(dense.options.height,'612px');
  const phone = page({touch:true,config:{compactCalendar:true,compactSlots:true,compactDensity:true}});
  assert.equal(phone.options.slotHeight,48);
  assert.equal(phone.options.height,'612px');
  assert.equal(normal.options.slotMaxTime,'19:00:00');
  for (const [kind, css, label] of [['Lesson','session-private','Private'],['Trial lesson','session-trial','Trial'],['Class','session-group','Group']]) {
    const event={title:'<not markup>',extendedProps:{url:'/session/',kind,program:'Piano',person:'Student',room:'Room',teacher:'Teacher',occupancy:'2/4 seats'}};
    assert.deepEqual(Array.from(compact.options.eventClassNames({event})),[css]);
    const nodes=compact.options.eventContent({event,timeText:'3–4 pm'}).domNodes;
    assert.equal(nodes[0].children[1].textContent,`Piano · ${label}`);
    assert.equal(nodes[1].textContent,'Student');
    assert.equal(nodes[2].textContent,'Teacher · Room · 2/4 seats');
  }
});

test('compact school format and program filters combine on event load', async () => {
  const event=(programId,kind)=>({extendedProps:{programId,kind},start:'2030-01-01',end:'2030-01-02'});
  const events=[event('2','Lesson'),event('2','Trial lesson'),event('3','Lesson')];
  const p=page({search:'?program=2&formats=Lesson',config:{compactCalendar:true,groupSimultaneous:false,events,initialWindow:['2030-01-01','2030-01-08']}});
  let result;
  p.options.eventSources[0].events({startStr:'2030-01-01',endStr:'2030-01-08'}, data=>result=data);
  assert.equal(result.length,1);
  assert.equal(result[0].extendedProps.programId,'2');
  assert.equal(result[0].extendedProps.kind,'Lesson');
});

test('open slots include catalog program names without changing assigned or group titles', () => {
  for (const touch of [false,true]) {
    const p = page({touch,config:{compactCalendar:true}});
    for (const [kind,format] of [['Trial lesson','Trial'],['Lesson','Private']]) {
      const event = {title:'Original',extendedProps:{url:'/session/',kind,program:'Piano Lessons',occupancyState:'empty',occupancyLabel:'Open'}};
      const title = () => p.options.eventContent({event,timeText:'3 pm'}).domNodes[0].children[1].textContent;
      assert.equal(title(),`${format} Piano Lessons slot`);
      event.extendedProps.program = '<Cello & strings>';
      assert.equal(title(),`${format} <Cello & strings> slot`);
      event.extendedProps.program = '';
      assert.equal(title(),`${format} slot`);
      event.extendedProps.occupancyState = 'full'; event.extendedProps.person = 'Maya';
      assert.equal(title(),'Maya');
      event.extendedProps.kind = 'Class'; event.extendedProps.occupancyState = 'empty'; event.extendedProps.person = '';
      assert.equal(title(),'Original');
    }
  }
});

test('occupancy styling stays separate from format and preserves shared defaults', () => {
  const compact = page({config:{compactCalendar:true}});
  const normal = page();
  for (const [kind, css] of [['Lesson','session-private'],['Trial lesson','session-trial'],['Class','session-group']]) {
    for (const state of ['empty','partial','full']) {
      const event = {title:'<class>', extendedProps:{url:'/session/', kind, occupancyState:state,
        occupancyLabel:state === 'empty' ? 'Open' : state === 'partial' ? '6/8' : 'Full',
        occupancyPercent:75, openSpots:state !== 'full'}};
      const classes = Array.from(compact.options.eventClassNames({event}));
      assert.ok(classes.includes(css)); assert.ok(classes.includes(`occupancy-${state}`));
      assert.ok(classes.includes(state === 'full' ? 'no-open-spots' : 'has-open-spots'));
      const nodes = compact.options.eventContent({event,timeText:'3 pm'}).domNodes;
      assert.equal(nodes[0].children[2].textContent,event.extendedProps.occupancyLabel);
      assert.equal(nodes.length, kind === 'Class' && state === 'partial' ? 3 : 2);
      assert.ok(!Array.from(normal.options.eventClassNames({event})).includes(css));
    }
  }
  const event = {title:'Held trial',extendedProps:{url:'/session/',kind:'Trial lesson',
    occupancyState:'full',occupancyLabel:'Awaiting payment',openSpots:false}};
  assert.ok(Array.from(compact.options.eventClassNames({event})).includes('no-open-spots'));
  event.extendedProps.status = 'Draft'; event.extendedProps.occupancyLabel = 'Cancelled';
  assert.ok(Array.from(compact.options.eventClassNames({event})).includes('session-cancelled'));
  event.start = new Date('2030-01-01T15:00:00Z'); event.end = new Date('2030-01-01T15:30:00Z');
  assert.equal(compact.options.eventContent({event,timeText:'3 pm'}).domNodes.length,1);
});

function element(tag = 'div') {
  return {tag, children: [], listeners: {}, attrs: {}, dataset: {}, style: {setProperty(name, value) {this[name] = value;}}, textContent: '', clientWidth: 1200,
    getBoundingClientRect() {return {left:20,top:60,right:1000,bottom:100,width:200,height:40};},
    contains(other) {return other === this || this.children.includes(other);},
    showPopover() {this.open=true;}, hidePopover() {this.open=false;},
    addEventListener(name, fn) {this.listeners[name] = fn;},
    append(...children) {this.children.push(...children);},
    replaceChildren(...children) {this.children = children;},
    setAttribute(name, value) {this.attrs[name] = value;},
    removeAttribute(name) {delete this.attrs[name];},
    querySelector() {return this.children[0] || null;},
    querySelectorAll() {return [];},
    showModal() {this.open = true;}, close() {this.open = false; this.listeners.close?.();},
  };
}

function page({focused=false, form=false, editable=false, agenda=false, tooltip=false, search='?view=calendar', config={}, omit=[], library=true, touch=false, clock=()=>Date.now()} = {}) {
  const ids = ['booking-calendar', 'calendar-config', 'calendar-error', 'calendar-count',
    'calendar-hide-empty', 'calendar-detail', 'calendar-detail-body', 'calendar-detail-title',
    'calendar-detail-close', 'calendar-range', 'calendar-offerings', 'calendar-retry',
    'calendar-unpaid', 'calendar-balances', 'calendar-empty', 'calendar-detail-badges', 'calendar-detail-print', 'calendar-save-status', 'calendar-new-menu'];
  const nodes = Object.fromEntries(ids.map(id => [id, element()]));
  if (tooltip) nodes['calendar-session-tooltip'] = Object.assign(element(), {id:'calendar-session-tooltip',hidden:true});
  if (agenda) {
    for (const id of ['calendar-agenda','calendar-agenda-rows','calendar-agenda-pages','calendar-agenda-page-label']) nodes[id]=element();
    nodes['booking-calendar'].parentElement=element();
    nodes['calendar-agenda'].querySelector=()=>({focus(){}});
  }
  if (editable) {
    nodes['calendar-add-session'] = element('button');
  }
  nodes['calendar-error'].append(element('span'));
  if (form) {
    nodes['dashboard-location-filter']=element('form');
    nodes['dashboard-location-filter'].querySelector=selector=>nodes['dashboard-location-filter'].children.find(child=>selector===`input[name="${child.name}"]`) || null;
  }
  nodes['calendar-config'].textContent = JSON.stringify({location:focused?'1':'',today:'2026-10-20',
    eventsUrl:'/calendar/events/',resources:[{id:'2',title:'East',zone:'America/New_York'}],offerings:[{id:'1',locationId:'1',title:'<script>not markup</script>'},{id:'2',locationId:'2',title:'Workshop',createUrl: editable ? '/sessions/new/' : ''}], ...config});
  for (const id of omit) delete nodes[id];
  const ranges = ['day','week','month'].map(value => Object.assign(element('button'),{dataset:{calendarRange:value}}));
  const views = ['calendar','list'].map(value => Object.assign(element('a'),{dataset:{calendarView:value}}));
  const agendaPages = ['previous','next'].map(value=>Object.assign(element('a'),{dataset:{agendaPage:value}}));
  const actions = ['prev','next','today'].map(value => Object.assign(element('button'),{dataset:{calendarAction:value}}));
  const filters = ['all','none'].map(value => Object.assign(element('button'),{dataset:{calendarFilter:value}}));
  const newChoices = ['session','reservation'].map(value => Object.assign(element('button'),{dataset:{calendarNew:value}}));
  const popup = Object.assign(element('a'), {href:'/classes/new/', textContent:'Group class'});
  const requests = [], timers = [];
  const opened = [], editors = [], mutationObservers = [];
  const media = {matches:touch, addEventListener(_name, listener) {this.listener=listener;}};
  let options, refetches=0, prints=0;
  const location = {href:`http://localhost/bookings/test/${search}`,origin:'http://localhost',search,assign(url){this.href=new URL(url, this.href).href;}};
  const calendar = {setOption(key,value) {options[key]=value;},getOption(key) {return key==='date'?new Date(options.date):options[key];},
    addEvent(event) {this.selection=event;}, removeEventById() {this.selection=null;},
    refetchEvents() {refetches++;},next() {this.nextCalled=true;},prev() {this.prevCalled=true;}};
  const document = {...element(),getElementById:id=>nodes[id] || null,createElement:element,
    querySelectorAll(selector) {
      if(selector==='[data-calendar-range]')return ranges;
      if(selector==='[data-calendar-view]')return views;
      if(selector==='[data-agenda-page]')return agendaPages;
      if(selector==='[data-calendar-action]')return actions;
      if(selector==='[data-calendar-filter]')return filters;
      if(selector==='[data-calendar-new]')return newChoices;
      if(selector==='[data-calendar-popup]')return [popup];
      if(selector==='#calendar-offerings input')return nodes['calendar-offerings'].children.map(label=>label.children[0]);
      return [];
    }};
  const window = {...element(),innerWidth:1200,innerHeight:800,matchMedia:()=>media,BookingCalendarEditor:{open(options){editors.push(options);}},print(){prints++;},open(...args){opened.push(args);}};
  class MutationObserver {constructor(callback) {this.callback=callback; mutationObservers.push(this);} observe(target, init) {this.target=target; this.init=init;}}
  vm.runInNewContext(source,{document,location,URL,URLSearchParams,AbortController,Intl,window,MutationObserver,
    history:{replaceState(_a,_b,url){location.href=String(url);}},Date:class extends Date {static now(){return clock();}},queueMicrotask,requestAnimationFrame:fn=>fn(),setTimeout:fn=>timers.push(fn),
    fetch:(url,opts)=>new Promise((resolve,reject)=>requests.push({url,opts,resolve,reject})),
    ...(library ? {EventCalendar:{create(_root,opts){options=opts;return calendar;}}} : {})}, {filename});
  return {nodes,document,window,ranges,views,agendaPages,actions,filters,newChoices,popup,requests,timers,calendar,location,opened,editors,media,mutationObservers,get prints(){return prints;},get options(){return options;},get refetches(){return refetches;}};
}

test('compact tooltip uses server-local times, safe roster text, focus and dismissal without fetching', () => {
  const p = page({tooltip:true,config:{compactCalendar:true}}), el = element();
  const event = {title:'Piano',extendedProps:{url:'/session/',kind:'Class',occupancyState:'partial',
    sessionTooltip:'Group · 4–5 pm\nMaya Chen, <Noah Smith>',editorUrl:'/edit/'}};
  p.options.eventDidMount({el,event});
  const tip = p.nodes['calendar-session-tooltip'];
  el.listeners.mouseenter();
  assert.equal(tip.textContent,event.extendedProps.sessionTooltip);
  assert.equal(tip.children.length,0);
  assert.equal(el.attrs['aria-describedby'],tip.id);
  el.listeners.mouseleave({relatedTarget:tip}); assert.equal(tip.hidden,false);
  tip.listeners.mouseleave(); assert.equal(tip.hidden,true);
  el.listeners.focus(); assert.equal(tip.hidden,false);
  p.document.activeElement = el;
  p.window.listeners.scroll({target:p.nodes['booking-calendar']}); assert.equal(tip.hidden,false);
  p.document.listeners.keydown({key:'Escape'}); assert.equal(tip.hidden,true);
  el.listeners.focus(); p.options.eventWillUnmount({el}); assert.equal(tip.hidden,true);
  assert.equal(el.attrs['aria-describedby'],undefined);
  assert.equal(p.requests.length,0);
  const normal = page({tooltip:true}); const other = element();
  normal.options.eventDidMount({el:other,event}); assert.equal(other.listeners.mouseenter,undefined);
});

test('configured class action opens the existing calendar editor without navigation', () => {
  const p=page(); let prevented=false;
  p.nodes['calendar-new-menu'].open=true;
  p.popup.listeners.click({preventDefault(){prevented=true;}});
  assert.ok(prevented);
  assert.equal(p.nodes['calendar-new-menu'].open,false);
  assert.equal(p.editors[0].url,'/classes/new/');
  assert.equal(p.editors[0].title,'Group class');
});

test('configured lesson events open the shared editor and refresh after save', async () => {
  const p = page();
  const event = {title: 'Piano', extendedProps: {kind:'Lesson', url:'/old-record/', editorUrl:'/sessions/private/1/edit/'}};
  await p.options.eventClick({event});
  assert.equal(p.editors[0].url, '/sessions/private/1/edit/');
  const el = element(); p.options.eventDidMount({el, event});
  assert.equal(el.attrs.role, 'button');
  assert.equal(p.requests.length, 0);
  p.editors[0].onSaved({saved:true});
});

test('scheduling-only class rosters name the teacher and omit every payment field', async () => {
  const p=page();
  const pending=p.options.eventClick({event:{title:'Class',extendedProps:{detailUrl:'/details/'}}});
  p.requests[0].resolve({ok:true,json:async()=>({title:'Class',time:'Monday',location:'Studio',teacher:'Teacher Name',show_payments:false,
    summary:detailSummary,reservations:[{name:'Alex',quantity:1,total:3000,received:0,currency:'usd',payment_status:'Unpaid',url:'/reservation/'}]})});
  await pending;
  const all=item=>[item,...item.children.flatMap(all)];
  const content=all(p.nodes['calendar-detail-body']);
  assert.ok(content.some(item=>item.textContent==='Teacher: Teacher Name'));
  assert.ok(!content.some(item=>/Payment|due|\$30/.test(item.textContent)));
  const row=content.find(item=>item.tag==='tbody').children[0];
  assert.deepEqual(Array.from(row.children,item=>item.attrs['data-label']),['Customer','Participants','']);
  assert.ok(content.some(item=>item.attrs['aria-label']==='View reservation for Alex'));
});

test('compact half-hours match hourly calendar density and expand for touch without changing workshop defaults', () => {
  const p = page({config:{compactSlots:true, slotDuration:'00:30:00'}});
  assert.equal(p.options.slotHeight,24);
  const event={start:new Date('2026-12-07T10:00:00Z'),end:new Date('2026-12-07T10:30:00Z'),title:'Class',extendedProps:{url:'/class/',kind:'Class',occupancy:'0/4 seats'}};
  assert.ok(p.options.eventClassNames({event}).includes('event-compact'));
  assert.match(p.options.eventContent({event,timeText:'10 AM'}).domNodes[0].textContent,/0\/4 seats/);
  p.media.matches=true; p.media.listener();
  assert.equal(p.options.slotHeight,48);
  assert.ok(!p.options.eventClassNames({event}).includes('event-compact'));
  p.media.matches=false; p.media.listener();
  assert.equal(p.options.slotHeight,24);
  p.ranges[2].listeners.click();
  assert.ok(!p.options.eventClassNames({event}).includes('event-compact'));
  assert.equal(page().options.slotHeight,48);
  assert.equal(page({touch:true,config:{compactSlots:true}}).options.slotHeight,48);
});

test('compact density is opt-in and preserves touch slot targets', () => {
  const compact = page({config:{compactSlots:true, compactCalendar:true}});
  const shortEvent = {start:new Date('2026-12-07T10:00:00Z'),end:new Date('2026-12-07T10:30:00Z'),title:'Piano',extendedProps:{url:'/lesson/',kind:'Trial lesson',person:'Alex'}};
  const content = compact.options.eventContent({event:shortEvent,timeText:'10 AM'}).domNodes;
  assert.equal(content.length,1);
  assert.equal(content[0].textContent,'10 AM · Alex');
  const p = page({config:{compactSlots:true, compactDensity:true}});
  assert.equal(p.options.slotHeight,22);
  assert.equal(p.options.height,'612px');
  p.media.matches=true; p.media.listener();
  assert.equal(p.options.slotHeight,48);
  p.media.matches=false; p.media.listener();
  assert.equal(p.options.slotHeight,22);
  assert.equal(page().options.height,'680px');
});

test('compact month events use one line so automatic overflow leaves visible sessions', () => {
  const p = page({search:'?range=month', config:{compactCalendar:true}});
  for (const kind of ['Lesson', 'Trial lesson', 'Class']) {
    const event = {title:'Piano group', extendedProps:{url:'/session/',kind,person:'Alex',teacher:'Instructor',room:'Studio'}};
    const nodes = p.options.eventContent({event,timeText:'3 PM'}).domNodes;
    assert.equal(nodes.length,1);
    assert.equal(nodes[0].textContent,'3 PM · Alex');
    assert.equal(p.options.dayMaxEvents,true);
  }
});

test('calendar writes use permission-filtered endpoints and preserve calendar context', async () => {
  const p = page({editable: true});
  assert.equal(p.options.slotEventOverlap, false);
  p.nodes['calendar-add-session'].listeners.click();
  p.newChoices[1].listeners.click();
  assert.equal(p.editors[0].choices.length, 1);
  assert.equal(p.editors[0].choices[0].createUrl, '/sessions/new/');
  p.nodes['calendar-hide-empty'].checked = true;
  p.editors[0].onSaved();
  assert.equal(p.nodes['calendar-hide-empty'].checked, true);
  p.options.datesSet({view:{title:'Week',currentStart:new Date('2026-10-18T00:00:00Z')}});
  await new Promise(resolve => setImmediate(resolve));
  const pending = p.options.eventClick({event:{title:'Session',extendedProps:{detailUrl:'/details/'}}});
  p.requests[0].resolve({ok:true,json:async()=>({title:'Workshop',time:'Saturday',location:'Studio',edit_url:'/session/edit/',cancel_session_url:'/session/cancel/',booking_url:'/booking/create/',summary:detailSummary,
    reservations:[{name:'Guest',quantity:1,payment_status:'Unpaid',received:0,total:100,currency:'usd',url:'/reservation/',cancel_url:'/reservation/cancel/',edit_url:'/reservation/edit/'}]})});
  await pending;
  const all = item => [item, ...item.children.flatMap(all)];
  const controls = all(p.nodes['calendar-detail-body']);
  const rowActions = controls.filter(item => /^(View reservation|Edit booking|Cancel reservation) for Guest$/.test(item.attrs['aria-label'] || ''));
  assert.equal(rowActions.length, 3);
  rowActions.forEach(action => {
    assert.equal(action.textContent, '');
    assert.equal(action.children.length, 1);
    assert.notEqual(action.children[0].tag, 'span');
  });
  controls.find(item => item.attrs['aria-label'] === 'Edit session').listeners.click();
  assert.equal(p.editors[1].url, '/session/edit/'); assert.equal(p.nodes['calendar-detail'].open, false);
  controls.find(item => item.attrs['aria-label'] === 'Cancel reservation for Guest').listeners.click();
  assert.equal(p.editors[2].url, '/reservation/cancel/');
  const before = p.refetches;
  p.editors[2].onSaved(); assert.equal(p.refetches, before + 1);
  controls.find(item => item.tag === 'button' && item.textContent.includes('seats open')).listeners.click();
  assert.equal(p.editors[3].url, '/booking/create/');
  controls.find(item => item.attrs['aria-label'] === 'Edit booking for Guest').listeners.click();
  assert.equal(p.editors[4].url, '/reservation/edit/');
  p.editors[4].onSaved({session_created:true});
  assert.equal(p.nodes['calendar-hide-empty'].checked, false);
  controls.find(item => item.tag === 'button' && item.children.some(child => child.textContent === 'Cancel session')).listeners.click();
  assert.equal(p.editors[5].url, '/session/cancel/');
  const topBooking = controls.find(item => item.children.some(child => child.textContent === 'Add booking'));
  assert.equal(topBooking.disabled, false);
  topBooking.listeners.click();
  assert.equal(p.editors[6].url, '/booking/create/');
  assert.equal(p.editors[6].title, 'Add Reservation');
});

test('past sessions retain disabled booking controls with an explicit reason and direct reservation actions', async () => {
  const p=page({editable:true});
  const pending=p.options.eventClick({event:{title:'Past session',extendedProps:{detailUrl:'/details/'}}});
  p.requests[0].resolve({ok:true,json:async()=>({title:'Past session',time:'Saturday',location:'Studio',
    edit_url:'/session/edit/',booking_unavailable:'This session has already started.',summary:detailSummary,
    reservations:[{name:'Guest',quantity:1,payment_status:'Paid',received:100,total:100,currency:'usd',
      url:'/reservation/',edit_url:'/reservation/edit/',cancel_url:'/reservation/cancel/'}]})});
  await pending;
  const all=item=>[item,...item.children.flatMap(all)];
  const controls=all(p.nodes['calendar-detail-body']);
  assert.equal(controls.filter(item=>item.tag==='details').length,0);
  assert(controls.some(item=>item.textContent==='This session has already started.'));
  const top=controls.find(item=>item.children.some(child=>child.textContent==='Add booking'));
  const bottom=controls.find(item=>item.tag==='button'&&item.textContent.includes('seats open'));
  assert.equal(top.disabled,true);assert.equal(bottom.disabled,true);
  assert(controls.some(item=>item.attrs['aria-label']==='Edit booking for Guest'));
});

test('saved customer bookings refresh the calendar without navigating away', () => {
  const p = page({editable: true});
  const original = p.location.href;
  const before = p.refetches;
  p.nodes['calendar-add-session'].listeners.click();
  p.newChoices[1].listeners.click();
  p.editors[0].onSaved({reservation_url:'/reservation/new/'});
  assert.equal(p.location.href, original);
  assert.equal(p.refetches, before + 1);
  assert.equal(p.nodes['calendar-save-status'].hidden, false);
  p.editors[0].onSaved({message:'Review quote',review_url:'/party/review/'});
  assert.match(p.nodes['calendar-save-status'].children[1].href, /calendar=/);
});

test('unconfirmed bookings explain their disabled edit action without a hover dependency', async () => {
  const p = page();
  const pending = p.options.eventClick({event:{title:'Party',extendedProps:{detailUrl:'/details/'}}});
  const reason = 'Check payment and confirm this booking before editing.';
  p.requests[0].resolve({ok:true,json:async()=>({title:'Party',availability:'Held - checkout needs verification',summary:detailSummary,
    reservations:[{name:'Guest',quantity:1,payment_status:'Unpaid',received:0,total:100,currency:'usd',url:'/reservation/',edit_unavailable:reason}]})});
  await pending;
  const all = item => [item, ...item.children.flatMap(all)];
  const controls = all(p.nodes['calendar-detail-body']);
  const edit = controls.find(item => item.attrs['aria-label'] === 'Edit booking for Guest');
  assert.equal(edit.disabled, true);
  assert.equal(edit.listeners.click, undefined);
  assert(controls.some(item => item.tag === 'small' && item.textContent === reason));
  assert(controls.some(item => item.attrs['aria-label'] === 'View reservation for Guest'));
});

test('empty timed cells open the shared editor with venue wall time and location scope', () => {
  for (const range of ['day', 'week']) {
    const p = page({editable:true, search:`?range=${range}`});
    p.options.dateClick({date:new Date('2026-12-14T22:30:00Z'),dateStr:'2026-12-14T14:30:00',allDay:false,resource:{id:2}});
    assert.equal(p.editors.length, 0);
    assert.equal(p.calendar.selection.start, '2026-12-14T14:30');
    assert.notEqual(p.nodes['calendar-new-menu'].open, true, 'Do not open during pointerup light dismissal.');
    p.timers.shift()();
    assert.equal(p.nodes['calendar-new-menu'].open, true);
    assert.equal(p.newChoices[1].hidden, true);
    p.newChoices[1].listeners.click();
    assert.equal(p.editors.length, 0);
    p.newChoices[0].listeners.click();
    assert.equal(p.editors.length, 1);
    assert.equal(p.editors[0].initialStart, '2026-12-14T14:30');
    assert.equal(p.editors[0].choices.length, 1);
    assert.equal(p.editors[0].choices[0].locationId, '2');
    assert.equal(p.options.snapDuration, '00:30:00');
    p.options.dateClick({dateStr:'2026-12-14T14:30:00',resource:{id:'another-location'}});
    p.newChoices[0].listeners.click();
    assert.equal(p.editors[1].choices.length, 0);
    p.options.dateClick({dateStr:'invalid'}); assert.equal(p.editors.length, 2);
  }
  const selectedLocation = page({editable:true, focused:true});
  selectedLocation.options.dateClick({dateStr:'2026-12-14T14:30:00'});
  selectedLocation.newChoices[0].listeners.click();
  assert.equal(selectedLocation.editors[0].choices.length, 0, 'Never offer a different location.');
  const all = page({editable:true}); all.options.dateClick({dateStr:'2026-12-14T14:30:00'});
  all.newChoices[0].listeners.click();
  assert.equal(all.editors[0].choices.length, 1);
  all.filters[1].listeners.click(); all.options.dateClick({dateStr:'2026-12-14T14:30:00'});
  all.newChoices[0].listeners.click();
  assert.equal(all.editors[1].choices.length, 0);
  all.nodes['calendar-add-session'].listeners.click();
  assert.equal(all.newChoices[1].hidden, false, 'Toolbar New still offers reservations.');
});

test('month and read-only calendar clicks navigate, never open a writer', () => {
  for (const options of [{editable:true,search:'?range=month'}, {editable:false}]) {
    const p = page(options);
    p.options.dateClick({dateStr:'2026-12-14T00:00:00', date:new Date('2026-12-15T08:00:00Z')});
    assert.equal(p.options.date, '2026-12-14'); assert.equal(p.editors.length, 0);
  }
});

const interval = {startStr:'2026-10-18T00:00:00',endStr:'2026-10-25T00:00:00'};
function loadEvents(p, callback) {
  assert.equal(p.options.eventSources[0].events(interval, callback), undefined,
    'Callback sources must not also return a promise to the calendar library.');
  return new Promise(resolve => setImmediate(resolve));
}
test('compact calendar roster includes portrait tablets, keeping View beside the customer', () => {
  const css = fs.readFileSync('static/scheduling/calendar.css', 'utf8');
  const roster = css.split('@media screen and (max-width:800px) {')[1]?.split('@media print')[0];
  assert.ok(roster, 'The compact roster must cover the 768px tablet viewport.');
  assert.match(roster, /table \{min-width:0;\}/);
  assert.match(roster, /td:last-child \{grid-column:2;grid-row:1;/);
  assert.match(roster, /td:last-child a \{min-height:44px;/);
});
test('weekly prep print lives outside Calendar; session roster printing remains', () => {
  const template = fs.readFileSync('templates/scheduling/calendar_surface.html', 'utf8');
  assert.ok(!template.includes('calendar-prep-print'));
  assert.ok(template.includes('calendar-detail-print'));
  assert.ok(!template.includes('<details class="calendar-reservation-menu">'));
  assert.ok(!template.includes('>Print roster</button>'));
  assert.doesNotThrow(() => page());
});
const summary = {unpaid:1,balance:2,empty:3};
const detailSummary = {booked:2,capacity:6,open:4,needs_action:0,reservation_count:1,payments:[{received:2500,expected:6500,order__currency:'usd'}]};
function resolve(request,events=[]) {request.resolve({ok:true,json:async()=>({events,summary})});}

test('month event and keyboard activation open the day instead of session details',()=>{
  for (const keyboard of [false,true]) {
    const p=page({search:'?range=month'});
    const event={title:'Workshop',start:new Date('2026-10-24T10:00:00Z'),extendedProps:{kind:'session',location:'Studio',seats:1,capacity:6}};
    if (keyboard) {
      const el=element();p.options.eventDidMount({el,event});el.listeners.keydown({key:'Enter',preventDefault(){}});
    } else p.options.eventClick({event});
    assert.equal(p.options.view,'resourceTimelineDay');
    assert.equal(p.options.date,'2026-10-24');
    assert.equal(p.requests.length,0);
    assert.ok(!p.nodes['calendar-detail'].open);
  }
});

test('controls change views and navigate through the calendar library',()=>{
  const p=page();
  assert.equal(p.options.view,'timeGridWeek');
  p.ranges[0].listeners.click();assert.equal(p.options.view,'resourceTimelineDay');
  p.ranges[2].listeners.click();assert.equal(p.options.view,'dayGridMonth');
  p.actions[0].listeners.click();assert.equal(p.calendar.prevCalled,true);
  p.actions[1].listeners.click();assert.equal(p.calendar.nextCalled,true);
  p.actions[2].listeners.click();assert.equal(p.options.date,'2026-10-20');
  assert.equal(p.options.editable,false);
  assert.equal(p.options.eventDurationEditable,false);
  assert.equal(p.options.slotDuration,'01:00:00');
  assert.equal(p.options.slotHeight,48);
});

test('overflow links drill into the day without opening the vendor popup',()=>{
  for(const type of ['click','keydown']) {
    const p=page({search:'?range=month'});let stopped=false,prevented=false;
    const target={closest:()=>({querySelector:()=>({getAttribute:()=> '2026-10-24'})})};
    p.nodes['booking-calendar'].listeners[type]({type,key:'Enter',target,preventDefault(){prevented=true;},stopPropagation(){stopped=true;}});
    assert.equal(p.options.view,'resourceTimelineDay');assert.equal(p.options.date,'2026-10-24');assert.ok(stopped&&prevented);
  }
  const p=page();
  p.nodes['booking-calendar'].listeners.keydown({type:'keydown',key:'Tab'});
  p.nodes['booking-calendar'].listeners.click({type:'click',target:{closest:()=>null}});
  assert.equal(p.options.view,'timeGridWeek');
});

test('none filter does not accidentally fetch all workshops',async()=>{
  const p=page();p.filters[1].listeners.click();let events;
  await loadEvents(p,value=>{events=value;});
  assert.equal(events.length,0);assert.equal(p.requests.length,0);
  assert.equal(p.nodes['calendar-count'].textContent,'No workshops selected');
});

test('stale network responses cannot replace a newer date range',async()=>{
  const p=page(),received=[];
  const first=loadEvents(p,value=>received.push(value));
  const second=loadEvents(p,value=>received.push(value));
  resolve(p.requests[1]);await second;resolve(p.requests[0]);await first;
  assert.equal(received.length,1);assert.equal(p.requests[0].opts.signal.aborted,true);
  assert.equal(p.nodes['calendar-balances'].textContent,2);
});

test('failed loads clear stale events and expose retry',async()=>{
  const p=page();let events;
  const pending=loadEvents(p,value=>{events=value;});
  p.requests[0].resolve({ok:false,json:async()=>({error:'Unavailable'})});await pending;
  assert.equal(events.length,0);assert.equal(p.nodes['calendar-error'].hidden,false);
  const before=p.refetches;p.nodes['calendar-retry'].listeners.click();assert.ok(p.refetches>before);
});

test('crowded simultaneous sessions collapse into a day-view link',async()=>{
  const p=page();let events;
  const pending=loadEvents(p,value=>{events=value;});
  resolve(p.requests[0],[1,2,3].map(id=>({id:`session-${id}`,title:'Workshop',start:'2026-10-24T10:00:00',end:'2026-10-24T12:00:00',extendedProps:{kind:'session',location:`Studio ${id}`,seats:1,capacity:6}})));
  await pending;assert.equal(events.length,1);assert.equal(events[0].extendedProps.seats,3);
  assert.equal(p.options.eventContent({event:events[0],timeText:'10 AM'}).domNodes[0].textContent,'0 bookings · 3 sessions');
  assert.equal(events[0].extendedProps.location,'3 locations');
  assert.equal(p.options.eventContent({event:events[0],timeText:'10 AM'}).domNodes[1].textContent,'3 locations');
  assert.match(p.options.eventContent({event:events[0],timeText:'10 AM'}).domNodes[3].textContent,/3\/18 participants/);
  p.options.eventClick({event:events[0]});assert.equal(p.options.view,'resourceTimelineDay');
});

test('untrusted event titles use text nodes, not HTML',()=>{
  const p=page();
  const event={title:'<img onerror=alert(1)>',extendedProps:{location:'<script>x</script>',seats:1,capacity:6,published:true}};
  const content=p.options.eventContent({event,timeText:'10 AM'});
  assert.equal(content.domNodes[0].textContent,'0 bookings · <img onerror=alert(1)>');
  assert.equal(content.domNodes[0].innerHTML,undefined);
  assert.equal(content.domNodes[1].textContent,'<script>x</script>');
  assert.equal(content.domNodes[1].innerHTML,undefined);
  assert.equal(content.domNodes[3].textContent,'1/6 participants');
});

test('session details render verified totals and existing reservation links',async()=>{
  const p=page();
  const pending=p.options.eventClick({event:{title:'Session',extendedProps:{detailUrl:'/details/'}}});
  assert.equal(p.nodes['calendar-detail'].open,true);
  p.requests[0].resolve({ok:true,json:async()=>({title:'Workshop',time:'Saturday',location:'Studio',room:'Room',url:'/workshop/',truncated:true,summary:detailSummary,category:'Group workshop',availability:'Published',
    reservations:[{name:'<img>',quantity:2,state:'Confirmed',payment_status:'Deposit paid',received:2500,total:6500,currency:'usd',url:'/reservation/'}]})});
  await pending;
  assert.equal(p.nodes['calendar-detail-title'].textContent,'Workshop');
  const table=p.nodes['calendar-detail-body'].children[4].children[0];
  const row=table.children[1].children[0];
  assert.equal(row.children[0].children[0].children.length,2);
  assert.equal(row.children[0].children[0].children[1].children[0].textContent,'<img>');
  assert.match(row.children[2].children[0].textContent,/\$40.00 due/);
  assert.deepEqual(Array.from(row.children, cell => cell.attrs['data-label']), ['Customer', 'Participants', 'Payment', '']);
  assert.equal(row.children[3].children[0].children[0].attrs['aria-label'], 'View reservation for <img>');
  const reservationLink = new URL(row.children[3].children[0].children[0].href, 'http://localhost');
  assert.equal(reservationLink.pathname, '/reservation/');
  assert.match(reservationLink.searchParams.get('calendar'), /^\/bookings\/test\/\?view=calendar/);
  assert.equal(p.nodes['calendar-detail-body'].children.some(child => child.tag === 'a'), false);
  p.nodes['calendar-detail-print'].listeners.click();assert.equal(p.prints,1);
  p.nodes['calendar-detail-close'].listeners.click();assert.equal(p.nodes['calendar-detail'].open,false);
});

test('imported calendar bookings retain source status without zero-dollar payment claims',async()=>{
  const p=page();
  const pending=p.options.eventClick({event:{title:'Imported',extendedProps:{detailUrl:'/details/'}}});
  p.requests[0].resolve({ok:true,json:async()=>({title:'Imported',time:'Saturday',location:'Studio',
    summary:{...detailSummary,payments:[],payment_amounts_unavailable:true},
    reservations:[{name:'Customer',quantity:2,state:'Confirmed',payment_status:'Wix: Partly paid',received:null,total:null,currency:'usd',url:'/reservation/'}]})});
  await pending;
  const flatten=n=>[n.textContent||'',...(n.children||[]).map(flatten)].join(' ');
  const text=flatten(p.nodes['calendar-detail-body']);
  assert.match(text,/Payment amounts unavailable/);
  assert.match(text,/Wix: Partly paid/);
  assert.doesNotMatch(text,/\$0\.00|No payments/);
});

test('empty, failed and closed detail dialogs do not show stale results',async()=>{
  const p=page(),event={title:'Session',extendedProps:{detailUrl:'/details/'}};
  const first=p.options.eventClick({event});p.requests[0].resolve({ok:false});await first;
  assert.match(p.nodes['calendar-detail-body'].children[0].textContent,/Could not/);
  const retry=p.nodes['calendar-detail-body'].children[1].listeners.click();
  p.requests[1].resolve({ok:true,json:async()=>({title:'Empty',time:'Now',location:'Studio',reservations:[],url:'/workshop/',summary:{...detailSummary,reservation_count:0,payments:[]}})});await retry;
  assert.equal(p.nodes['calendar-detail-body'].children[4].textContent,'No active reservations.');
  assert.equal(p.nodes['calendar-detail-body'].children.length,5);
  const third=p.options.eventClick({event});p.nodes['calendar-detail'].close();
  p.requests[2].resolve({ok:true,json:async()=>({title:'Stale'})});await third;
  assert.notEqual(p.nodes['calendar-detail-title'].textContent,'Stale');
});

test('date and location controls preserve the anchor and form context',()=>{
  const p=page({form:true});
  p.options.datesSet({view:{title:'October 2026',currentStart:new Date('2026-10-01T00:00:00Z')}});
  assert.equal(p.nodes['calendar-range'].textContent,'October 2026');
  const header=p.options.dayHeaderFormat(new Date('2026-10-24T00:00:00Z'));
  header.domNodes[0].listeners.click();assert.equal(p.options.date,'2026-10-24');
  assert.equal(p.nodes['dashboard-location-filter'].children.find(item=>item.name==='date').value,'2026-10-24');
  p.ranges[2].listeners.click();assert.equal(typeof p.options.dayHeaderFormat(new Date()),'string');
  const cell=p.options.dayCellContent({date:new Date('2026-10-25T00:00:00Z')});
  cell.domNodes[0].listeners.click({stopPropagation(){}});assert.equal(p.options.date,'2026-10-25');
  assert.equal(p.options.dayCellContent({date:new Date()}),undefined);
  const resource=p.options.resourceLabelContent({resource:{id:'2',title:'East'}});
  resource.domNodes[0].listeners.click();assert.match(p.location.href,/location=2/);
  p.actions[1].listeners.click();p.options.datesSet({view:{title:'Next day',currentStart:new Date('2026-10-26T00:00:00Z')}});
});

test('single location, workshop checkbox and keyboard event controls work',async()=>{
  const p=page({focused:true});p.ranges[0].listeners.click();assert.equal(p.options.view,'timeGridDay');
  const input=p.nodes['calendar-offerings'].children[0].children[0];input.checked=false;input.listeners.change();
  p.nodes['calendar-hide-empty'].checked=true;p.nodes['calendar-hide-empty'].listeners.change();
  const pending=loadEvents(p,()=>{});
  assert.equal(p.requests[0].url.searchParams.get('offering'),'2');
  assert.equal(p.requests[0].url.searchParams.get('hide_empty'),'1');
  resolve(p.requests[0],[{id:'session-1',extendedProps:{kind:'session'}}]);await pending;
  input.checked=true;input.listeners.change();
  const el=element(),event={title:'Session',extendedProps:{detailUrl:'/details/',seats:0,capacity:6}};
  p.options.eventDidMount({el,event});assert.equal(el.attrs.role,'button');
  el.listeners.keydown({key:'Enter',preventDefault(){}});assert.equal(p.nodes['calendar-detail'].open,true);
  assert.equal(p.options.eventClassNames({event})[0],'event-empty');
  for(const [props,expected] of [[{kind:'party'},'event-party'],[{camp:true},'event-camp'],[{seats:4,capacity:6},'event-full'],[{seats:1,capacity:6},'event-partial']]) {
    assert.equal(p.options.eventClassNames({event:{extendedProps:props}})[0],expected);
  }
});

test('invalid deep-link dates fall back, valid dates persist, unrelated pages are untouched',()=>{
  vm.runInNewContext(source,{document:{getElementById:()=>null}},{filename});
  const invalid=page({search:'?date=2026-02-31&range=invalid'});assert.equal(invalid.options.date,'2026-10-20');
  const valid=page({search:'?date=2026-12-12&range=day'});assert.equal(valid.options.date,'2026-12-12');
  valid.options.dateClick({date:new Date('2026-12-14T00:00:00Z')});assert.equal(valid.options.date,'2026-12-14');
});

test('connection and aborted requests handle their distinct failure states',async()=>{
  const p=page();
  const failed=loadEvents(p,()=>{});
  p.requests[0].reject(new Error('Failed to fetch'));await failed;
  assert.match(p.nodes['calendar-error'].children[0].textContent,/connection/);
  const aborted=loadEvents(p,()=>{assert.fail('Aborted request must not publish data');});
  p.requests[1].reject(Object.assign(new Error('Canceled'),{name:'AbortError'}));await aborted;
  assert.equal(p.nodes['calendar-error'].hidden,true);
});

const lessonConfig = {offerings: [], filterOfferings: false, groupSimultaneous: false,
  resourceDay: false, slotCreation: false, firstDay: 1, slotDuration: '00:30:00',
  returnParameter: 'schedule', eventsUrl: '/school/events/?teacher=12'};
const lessonOmissions = ['calendar-hide-empty', 'calendar-detail', 'calendar-detail-close',
  'calendar-detail-print', 'calendar-unpaid', 'calendar-balances', 'calendar-empty'];

test('trial appointments have a visible type label and accessible name', () => {
  const p = page({config: {...lessonConfig, labels: {trial: 'Trial lesson'}}, omit: lessonOmissions});
  const event = {title:'Violin', extendedProps:{kind:'Trial lesson',url:'/lesson/',person:'Nora Ellis',teacher:'Emily'}};
  const content = p.options.eventContent({event,timeText:'4 PM'}).domNodes;
  assert.equal(content[0].textContent,'Trial lesson · Nora Ellis');
  assert.equal(p.options.eventClassNames({event})[0], 'event-trial');
  const el = element();p.options.eventDidMount({el,event});
  assert.match(el.attrs['aria-label'],/^Trial lesson, Violin, Nora Ellis/);
});

test('same controller supports lesson-only calendars without reservation controls', async () => {
  const p = page({config: lessonConfig, omit: lessonOmissions});
  assert.equal(p.options.firstDay, 1);
  assert.equal(p.options.slotDuration, '00:30:00');
  assert.equal(p.options.editable, false);
  p.ranges[0].listeners.click();
  assert.equal(p.options.view, 'timeGridDay');
  let events;
  const pending = loadEvents(p, value => {events = value;});
  assert.equal(p.requests.length, 1, 'No workshop selection must not suppress lessons.');
  assert.equal(p.requests[0].url.searchParams.get('teacher'), '12');
  p.requests[0].resolve({ok: true, json: async () => ({events: []})});
  await pending;
  assert.equal(events.length, 0);
  assert.equal(p.nodes['calendar-error'].hidden, true);
});

test('lesson events retain identity, safe text, keyboard access and current return context', async () => {
  const p = page({config: {...lessonConfig, labels: {lesson: 'Music lesson'}}, omit: lessonOmissions});
  for (const kind of ['Lesson', 'Class', 'Program session']) {
    const event = {title: '<img onerror=alert(1)>', extendedProps: {kind,
      url: '/record/#session-4', status: 'Draft', teacher: '', person: '', location: 'Main'}};
    const content = p.options.eventContent({event, timeText: '10 AM'}).domNodes;
    assert.equal(content[0].textContent, event.title);
    assert.equal(content[0].innerHTML, undefined);
    assert.ok(content[1].textContent.includes(kind === 'Lesson' ? 'Music lesson' : kind));
    assert.ok(content[1].textContent.includes('Draft'));
    assert.equal(p.options.eventClassNames({event})[0], kind === 'Lesson' ? 'event-partial' : kind === 'Class' ? 'event-party' : 'event-camp');
    const el = element(); p.options.eventDidMount({el, event});
    assert.equal(el.attrs.role, 'link');
    el.listeners.keydown({key: 'Enter', preventDefault() {}});
    const destination = new URL(p.location.href, 'http://localhost');
    assert.equal(destination.hash, '#session-4');
    assert.ok(destination.searchParams.has('schedule'));
    assert.equal(p.requests.length, 0, 'Existing detail routes own lesson editing.');
  }
});

test('school event refresh does not collapse simultaneous teachers or refetch initial data', async () => {
  const events = [1,2,3].map(id => ({id: `lesson-${id}`, start: interval.startStr, end: interval.endStr,
    extendedProps: {url: '/lesson/', person: `Student ${id}`}}));
  const p = page({config: {...lessonConfig, events, initialWindow: [interval.startStr.slice(0,10), interval.endStr.slice(0,10)]}, omit: lessonOmissions});
  let received;
  await loadEvents(p, value => {received = value;});
  assert.equal(received.length, 3);
  assert.equal(p.requests.length, 0);
  const refresh = loadEvents(p, value => {received = value;});
  assert.equal(p.requests.length, 1);
  p.requests[0].resolve({ok: true, json: async () => ({events})});
  await refresh;
  assert.equal(received.length, 3);
});

test('configured labels and missing-library fallback are shared', async () => {
  const p = page({config: {labels: {offerings: 'Classes'}}});
  p.filters[1].listeners.click();
  await loadEvents(p, () => {});
  assert.equal(p.nodes['calendar-count'].textContent, 'No classes selected');
  const missing = page({library: false});
  assert.equal(missing.nodes['calendar-error'].hidden, false);
  assert.match(missing.nodes['calendar-error'].children[0].textContent, /Could not display/);
});

test('school Calendar/List switches reuse a containing initial window without fetching', async () => {
  const events = [{id:'one', title:'Piano', start:'2026-10-20T14:00:00', end:'2026-10-20T15:00:00', extendedProps:{url:'/lesson/',person:'Alex'}},
    {id:'outside', start:'2026-11-02T14:00:00',end:'2026-11-02T15:00:00',extendedProps:{}},
    {id:'boundary', start:'2026-10-17T23:00:00',end:'2026-10-18T00:00:00',extendedProps:{}}];
  const p=page({config:{listView:true,groupSimultaneous:false,events,initialWindow:['2026-10-01','2026-11-12']}});
  for (const view of [1,0,1,0]) {
    p.views[view].listeners.click({preventDefault(){}});
    let result; await loadEvents(p, value=>result=value);
    assert.deepEqual(Array.from(result, item=>item.id), ['one']);
    assert.equal(p.options.view,'timeGridWeek');
    assert.equal(new URL(p.location.href).searchParams.get('view'),view ? 'list' : 'calendar');
  }
  assert.equal(p.requests.length,0);
  p.views[1].listeners.click({ctrlKey:true,preventDefault(){assert.fail('modified link click must navigate normally');}});
});

test('school event cache expires and coalesces identical in-flight loads', async () => {
  let now=0;
  const p=page({clock:()=>now,config:{listView:true,events:[],initialWindow:['2026-10-01','2026-11-12']}});
  await loadEvents(p,()=>{}); assert.equal(p.requests.length,0);
  now=30001;
  let old=false, latest=false;
  const first=loadEvents(p,()=>old=true), second=loadEvents(p,()=>latest=true);
  assert.equal(p.requests.length,1);
  p.requests[0].resolve({ok:true,json:async()=>({events:[]})});
  await first; await second;
  assert.equal(old,false); assert.equal(latest,true);
  await loadEvents(p,()=>{}); assert.equal(p.requests.length,1);
});

test('school save and retry invalidate cached events; failures remain retryable', async () => {
  const p=page({config:{listView:true,events:[],initialWindow:['2026-10-01','2026-11-12']}});
  await loadEvents(p,()=>{});
  p.popup.listeners.click({preventDefault(){}});
  p.editors[0].onSaved();
  let first=loadEvents(p,()=>{});
  assert.equal(p.requests.length,1);
  p.requests[0].resolve({ok:false,json:async()=>({error:'Unavailable'})}); await first;
  assert.equal(p.nodes['calendar-error'].hidden,false);
  p.nodes['calendar-retry'].listeners.click();
  first=loadEvents(p,()=>{});
  assert.equal(p.requests.length,2);
  p.requests[1].resolve({ok:true,json:async()=>({events:[]})}); await first;
  assert.equal(p.nodes['calendar-error'].hidden,true);
});

test('list deep links keep the original table, not the vendor list renderer', () => {
  const p=page({agenda:true,search:'?view=list&range=month',config:{listView:true}});
  assert.equal(p.options.view,'dayGridMonth');
  assert.equal(p.nodes['calendar-agenda'].hidden,false);
  assert.equal(p.nodes['booking-calendar'].parentElement.hidden,true);
  const workshop=page();
  assert.equal(workshop.views[0].listeners.click,undefined);
});

test('original table rows paginate in memory and switching does not discard the page', async () => {
  const events=Array.from({length:51},(_,id)=>({id,start:'2026-10-20T14:00:00',end:'2026-10-20T15:00:00',extendedProps:{agendaHtml:`<tr><td>${id}</td></tr>`}}));
  const p=page({agenda:true,config:{listView:true,groupSimultaneous:false,events,initialWindow:['2026-10-01','2026-11-12']}});
  await loadEvents(p,()=>{});
  assert.equal(p.nodes['calendar-agenda-page-label'].textContent,'Page 1 of 2');
  assert.equal(p.nodes['calendar-agenda-rows'].innerHTML,events.slice(0,50).map(e=>e.extendedProps.agendaHtml).join(''));
  p.agendaPages[1].listeners.click({preventDefault(){}});
  p.views[1].listeners.click({preventDefault(){}});
  await loadEvents(p,()=>{});
  assert.equal(p.nodes['calendar-agenda-page-label'].textContent,'Page 2 of 2');
  assert.equal(new URL(p.location.href).searchParams.get('page'),'2');
  assert.equal(p.nodes['calendar-agenda-rows'].innerHTML,events[50].extendedProps.agendaHtml);
  assert.equal(p.requests.length,0);
  p.views[0].listeners.click({preventDefault(){}});
  assert.equal(p.nodes['calendar-agenda'].hidden,true);
  assert.equal(p.nodes['booking-calendar'].parentElement.hidden,false);
  const reloaded=page({agenda:true,search:'?view=list&page=2',config:{listView:true,groupSimultaneous:false,events,initialWindow:['2026-10-01','2026-11-12']}});
  await loadEvents(reloaded,()=>{});
  assert.equal(reloaded.nodes['calendar-agenda-page-label'].textContent,'Page 2 of 2');
});

test('school cache does not serve a date window it has not loaded', async () => {
  const p=page({config:{listView:true,events:[],initialWindow:['2026-10-01','2026-10-08']}});
  const loading=loadEvents(p,()=>{});
  assert.equal(p.requests.length,1);
  p.requests[0].resolve({ok:true,json:async()=>({events:[]})}); await loading;
});

test('the calendar grid is presentational on every render, so events are not invalid table children', () => {
  const p = page(), root = p.nodes['booking-calendar'];
  const [observer] = p.mutationObservers;
  assert.equal(observer.target, root);
  assert.equal(observer.init.subtree, true);
  assert.deepEqual(Array.from(observer.init.attributeFilter), ['role', 'aria-colindex', 'aria-rowindex', 'aria-colspan', 'aria-rowspan']);
  const table = element(), row = element(), head = element();
  table.attrs.role = 'table'; row.attrs.role = 'row';
  head.attrs = {role: 'columnheader', 'aria-colindex': '2'};
  root.querySelectorAll = selector => selector.includes('[role="table"]') ? [table, row, head]
    : selector.includes('[aria-colindex]') ? [head] : [];
  observer.callback([]);
  for (const el of [table, row, head]) assert.equal(el.attrs.role, 'presentation');
  assert.equal('aria-colindex' in head.attrs, false);
});

test('only the week view sets a minimum column width; the day timeline keeps its own slots', () => {
  const p = page();
  assert.equal(p.options.views.timeGridWeek.columnWidth, 'minmax(var(--calendar-day-min-width, 86px), 1fr)');
  assert.equal('columnWidth' in p.options, false);
  assert.deepEqual(Object.keys(p.options.views), ['timeGridWeek']);
});
