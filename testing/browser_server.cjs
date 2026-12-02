// Share only the browser process. Each Python test owns a new isolated context.
const {chromium} = require('playwright');
const {version} = require('playwright/package.json');

(async () => {
  const server = await chromium.launchServer({host: '127.0.0.1'});
  let closing = false;
  async function close() {
    if (closing) return;
    closing = true;
    await server.close();
    process.exit(0);
  }
  process.on('SIGTERM', close);
  process.on('SIGINT', close);
  process.stdin.resume();
  process.stdin.on('end', close);
  console.log(JSON.stringify({endpoint: server.wsEndpoint(), version}));
})().catch(error => { console.error(error); process.exit(1); });
