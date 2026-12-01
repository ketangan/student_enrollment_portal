'use strict';

function validateEnvironment(env) {
  if (env.DJANGO_SETTINGS_MODULE !== 'testing.settings') {
    throw new Error('E2E requires DJANGO_SETTINGS_MODULE=testing.settings');
  }
  const db = new URL(env.PONTORA_TEST_DATABASE_URL || '');
  if (!['postgres:', 'postgresql:'].includes(db.protocol) ||
      !['localhost', '127.0.0.1', '[::1]'].includes(db.hostname) ||
      !/^\/test_pontora_[a-z0-9_]+$/.test(db.pathname) || db.search || db.hash) {
    throw new Error('E2E requires an explicit disposable loopback test_pontora_* database');
  }
  const server = new URL(env.BASE_URL || 'http://127.0.0.1:8000');
  if (server.protocol !== 'http:' || !['localhost', '127.0.0.1'].includes(server.hostname) ||
      server.username || server.password || server.pathname !== '/' || server.search || server.hash) {
    throw new Error('E2E requires a loopback HTTP origin');
  }
  return server.origin;
}
module.exports = {validateEnvironment};
