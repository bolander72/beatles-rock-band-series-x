// Optional UI integration test. All Tauri commands are simulated.
const { chromium } = require('playwright');
const path = require('path'),
  url = require('url'),
  assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 980, height: 674 } });
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.addInitScript(() => {
      window.__TAURI__ = {
        core: {
          Channel: class {},
          invoke: async (k, v) => {
            if (k === 'discover') {
              const a = {
                name: 'Living Room',
                address: '192.168.1.20:11443',
                pin: 'ab'.repeat(32),
                login: false,
              };
              const b = {
                name: 'Studio',
                address: '192.168.1.21:11443',
                pin: 'cd'.repeat(32),
                login: true,
              };
              if (location.hash === '#two') return [a, b];
              if (location.hash === '#one') return [a];
              if (location.hash === '#wait')
                return new Promise((resolve) => (window.resolveDiscovery = () => resolve([a])));
              return [];
            }
            if (k === 'choose')
              return { name: v.folder ? 'folder' : 'Beatles.iso', bytes: 4400000000, count: 63 };
            if (k === 'connect') return '01'.repeat(32);
            if (k === 'install') {
              window.lastRequest = v.request;
              if (!v.request.user)
                throw 'Access refused. Check the Device Portal login set in Dev Home.';
              v.events.onmessage({
                stage: 'transfer',
                message: 'File 22 of 63  ·  gen/main_xbox_1.ark',
                done: 1723000000,
                total: 4400000000,
              });
              return new Promise((resolve) => (window.complete = resolve));
            }
          },
        },
      };
    });
    const base = url.pathToFileURL(path.resolve('tools/installer/ui/index.html')).href;
    page.setDefaultTimeout(3500);
    await page.goto(base + '#one');
    await page.waitForSelector('#verify');
    assert.equal(await page.inputValue('#address'), '192.168.1.20:11443');
    await page.check('#existing');
    assert(await page.isEnabled('#install'));
    await page.click('#install');
    assert.equal(await page.evaluate(() => window.lastRequest.address), '192.168.1.20:11443');
    assert.equal(await page.evaluate(() => window.lastRequest.pin), 'ab'.repeat(32));
    await page.goto('about:blank');
    await page.goto(base + '#two');
    await page.check('#existing');
    assert(await page.isDisabled('#install'));
    await page.selectOption('#consoles', '1');
    assert.equal(await page.textContent('#network'), 'Login required');
    await page.click('#install');
    assert(await page.isVisible('#credentials'));
    assert.equal(await page.evaluate(() => window.lastRequest), undefined);
    await page.fill('#user', 'dev');
    await page.fill('#password', 'test');
    await page.click('#credentials button');
    await page.selectOption('#consoles', '0');
    assert.equal(await page.inputValue('#address'), '192.168.1.20:11443');
    assert.equal(await page.textContent('#auth'), 'Portal login');
    await page.click('#scan');
    assert(await page.isDisabled('#install'));
    await page.goto('about:blank');
    await page.goto(base + '#wait');
    await page.click('#manual');
    await page.fill('#address', '192.168.1.30');
    await page.evaluate(() => window.resolveDiscovery());
    await page.waitForSelector('#verify');
    assert.equal(await page.inputValue('#address'), '192.168.1.30');
    await page.goto('about:blank');
    await page.goto(base);
    await page.waitForSelector('#address');
    assert(await page.isDisabled('#install'));
    await page.fill('#address', '192.168.1.30:11443');
    await page.click('#iso');
    await page.waitForSelector('#verify');
    await page.click('#install');
    await page.waitForSelector('#credentials');
    await page.fill('#user', 'dev');
    await page.fill('#password', 'test');
    await page.click('#credentials button');
    await page.click('#install');
    await page.waitForSelector('#running');
    await page.evaluate(() => window.complete(63));
    await page.waitForSelector('#complete');
    await page.setViewportSize({ width: 750, height: 575 });
    assert(
      await page.evaluate(
        () =>
          document.querySelector('main').scrollWidth <= document.querySelector('main').clientWidth
      )
    );
    assert.deepEqual(errors, []);
    console.log(
      'PASS setup, connect, native picker result, login, progress and finish states, no JS errors'
    );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
