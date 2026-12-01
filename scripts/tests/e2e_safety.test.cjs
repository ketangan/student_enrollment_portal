const test = require('node:test');
const assert = require('node:assert/strict');
const {validateEnvironment} = require('../../testing/e2e-safety.cjs');
const safe = {DJANGO_SETTINGS_MODULE:'testing.settings', PONTORA_TEST_DATABASE_URL:'postgresql://localhost/test_pontora_local'};
test('browser harness refuses normal settings and unsafe databases before seeding', () => {
  assert.equal(validateEnvironment(safe), 'http://127.0.0.1:8000');
  assert.throws(() => validateEnvironment({...safe, DJANGO_SETTINGS_MODULE:'config.settings'}));
  for (const url of ['', 'postgres://remote/test_pontora_ci', 'postgres://localhost/preview',
    'sqlite:///test_pontora_ci', 'postgres://localhost/test_pontora_ci?options=x',
    'postgres://localhost/test_pontora_ci#fragment']) {
    assert.throws(() => validateEnvironment({...safe, PONTORA_TEST_DATABASE_URL:url}));
  }
});
test('browser harness refuses remote, credentialed and non-origin server targets', () => {
  for (const url of ['https://localhost', 'http://demo.mypontora.com', 'http://u:p@localhost',
    'http://localhost/bookings/', 'http://localhost?x=1', 'http://localhost#x']) {
    assert.throws(() => validateEnvironment({...safe, BASE_URL:url}));
  }
  assert.equal(validateEnvironment({...safe, BASE_URL:'http://localhost:8000'}), 'http://localhost:8000');
});
