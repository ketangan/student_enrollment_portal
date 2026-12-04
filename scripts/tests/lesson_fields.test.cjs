const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const filename = require('node:path').resolve('static/scheduling/lesson-fields.js');
const source = fs.readFileSync(filename, 'utf8');

function picker(serviceValue = '', teacherValue = '') {
  const service = {value: serviceValue, addEventListener(name, handler) {this[name] = handler;}};
  const teacher = {value: teacherValue, dataset: {}, options: [
    {value: ''}, {value: '1', dataset: {services: '10 20'}},
    {value: '2', dataset: {services: '10'}}, {value: '3', dataset: {services: ''}},
  ], form: {querySelector() {return service;}}, replaceChildren(...options) {this.options = options;}};
  vm.runInNewContext(source, {window: {}, document: {
    querySelectorAll() {return [teacher];}, createElement() {return {};},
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
