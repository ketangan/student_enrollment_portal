const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const filename = require('node:path').resolve('static/scheduling/lesson-fields.js');
const source = fs.readFileSync(filename, 'utf8');

function picker(serviceValue = '', teacherValue = '', choiceLabel = '') {
  const service = {value: serviceValue, dataset: {choiceLabel}, addEventListener(name, handler) {this[name] = handler;}};
  const teacher = {value: teacherValue, dataset: {}, options: [
    {value: ''}, {value: '1', dataset: {services: '10 20'}},
    {value: '2', dataset: {services: '10'}}, {value: '3', dataset: {services: ''}},
  ], form: {querySelector() {return service;}}, replaceChildren(...options) {this.options = options;}};
  vm.runInNewContext(source, {window: {}, document: {
    querySelectorAll(selector) {return selector === '[data-service-teacher]' ? [teacher] : [];}, createElement() {return {};},
  }}, {filename});
  return {teacher, service, values: () => teacher.options.map(option => option.value),
    choose(value) {service.value = value; service.change();}};
}

test('teachers appear only after choosing an assigned lesson type, including empty results', () => {
  const p = picker();
  assert.equal(p.teacher.disabled, true);
  assert.match(p.teacher.options[0].textContent, /lesson type first/);
  p.choose('10'); assert.deepEqual(p.values(), ['', '1', '2']);
  assert.equal(p.teacher.disabled, false);
  p.choose('99'); assert.deepEqual(p.values(), ['']);
  assert.match(p.teacher.options[0].textContent, /No teachers/);
  assert.equal(p.teacher.disabled, true);
  p.choose('20'); assert.deepEqual(p.values(), ['', '1']);
});

test('changing lesson type clears only incompatible teachers and preserves valid posted selections', () => {
  const p = picker('10', '2');
  assert.equal(p.teacher.value, '2');
  p.choose('20'); assert.equal(p.teacher.value, '');
  p.teacher.value = '1'; p.choose('10'); assert.equal(p.teacher.value, '1');
  p.choose(''); assert.equal(p.teacher.value, '');
  const invalid = picker('20', '2'); assert.equal(invalid.teacher.value, '');
});

test('program catalog uses program labels without changing legacy wording', () => {
  const p = picker('', '', 'program');
  assert.equal(p.teacher.options[0].textContent, 'Choose a program first');
  p.choose('99');
  assert.equal(p.teacher.options[0].textContent, 'No teachers offer this program');
});

test('rooms filter by program, location and capacity without losing compatible choices', () => {
  const field = value => ({value, addEventListener(name, fn) {this[name] = fn;}});
  const service = field('10'); service.selectedOptions = [{dataset:{program:'5'}}];
  const location = field('1'), capacity = field('2');
  const room = {value:'1', dataset:{roomService:'service'}, form:{elements:{service, location, capacity}},
    options:[{value:''}, {value:'1', dataset:{programs:'5',location:'1',capacity:'4'}},
      {value:'2',dataset:{programs:'6',location:'1',capacity:'10'}},
      {value:'3',dataset:{programs:'',location:'2',capacity:'10'}}],
    replaceChildren(...options) {this.options=options;}};
  vm.runInNewContext(source, {window:{}, document:{
    querySelectorAll(selector) {return selector==='[data-program-room]' ? [room] : [];},
    createElement() {return {};},
  }}, {filename});
  assert.deepEqual(room.options.map(o=>o.value), ['', '1']);
  assert.equal(room.value, '1');
  capacity.value='5'; capacity.change();
  assert.deepEqual(room.options.map(o=>o.value), ['']);
  assert.equal(room.value, '');
  service.selectedOptions=[{dataset:{program:'6'}}]; service.change();
  assert.deepEqual(room.options.map(o=>o.value), ['', '2']);
  location.value='2'; location.change();
  assert.deepEqual(room.options.map(o=>o.value), ['', '3']);
});
