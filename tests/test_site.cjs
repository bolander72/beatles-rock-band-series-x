// Run with Playwright and Chrome against a local server or the deployed site.
// The clipboard is simulated and no installer is downloaded.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const base = process.argv[2] || 'http://127.0.0.1:8000/';
(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    for (const [platform, width, suffix] of [
      ['MacIntel', 1440, '-Mac.zip'],
      ['Win32', 1024, '-Windows.zip'],
      ['Linux x86_64', 768, '#downloads'],
      ['iPhone', 390, '#downloads'],
      ['Linux armv8l', 320, '#downloads'],
    ]) {
      const page = await browser.newPage({ viewport: { width, height: 810 }, reducedMotion: 'reduce' });
      const errors = [];
      page.on('pageerror', (e) => errors.push(e.message));
      page.on('response', (r) => {
        if (r.status() >= 400) errors.push(r.url());
      });
      await page.addInitScript((platform) => {
        Object.defineProperty(navigator, 'userAgentData', { value: undefined });
        Object.defineProperty(navigator, 'platform', { value: platform });
        Object.defineProperty(navigator, 'clipboard', {
          value: {
            writeText: async (text) => {
              window.copied = text;
            },
          },
        });
      }, platform);
      await page.goto(base);
      await page.evaluate(() => document.fonts.ready);
      assert((await page.getAttribute('#primary', 'href')).endsWith(suffix));
      const [sleeve, vinyl] = await page.evaluate(() =>
        ['.sleeve', '.vinyl'].map((selector) => {
          const element = document.querySelector(selector);
          return [element.offsetWidth, element.offsetHeight];
        })
      );
      assert.equal(sleeve[0], sleeve[1]);
      assert.equal(vinyl[0], vinyl[1]);
      assert(vinyl[0] > 0 && vinyl[0] < sleeve[0]);
      const art = page.locator('.art');
      assert.equal(await art.evaluate((el) => el.getAnimations({ subtree: true }).length), 0);
      await page.emulateMedia({ reducedMotion: 'no-preference' });
      const effects = await art.evaluate((el) =>
        el.getAnimations({ subtree: true }).map(({ animationName, effect }) => ({
          name: animationName,
          end: effect.getComputedTiming().endTime,
        }))
      );
      assert.deepEqual(effects.map((e) => e.name).sort(), [
        'follow-stripe',
        'slide-record',
        'twinkle',
        'twinkle',
        'twinkle',
        'twinkle',
      ]);
      assert(
        effects.every((e) => e.end <= 5000),
        'Hero effects should settle within five seconds'
      );
      await page.emulateMedia({ reducedMotion: 'reduce' });
      assert.equal(await art.evaluate((el) => el.getAnimations({ subtree: true }).length), 0);
      const resolution = await page
        .locator('.sleeve img')
        .evaluate((img) => Math.min(img.naturalWidth, img.naturalHeight));
      assert(resolution >= 2 * sleeve[0], 'Provide enough cover detail for a 2x display');
      assert.doesNotMatch(await page.locator('body').textContent(), /\u2197/);
      assert.equal(await page.locator('a[href^="https:"]:not(.button) svg').count(), 0);
      assert.deepEqual(await page.locator('#contribute .links a').allTextContents(), [
        'Read the agent guide',
        'Browse GitHub',
        'Share a playtest report',
      ]);
      const checks = await page.evaluate(() => ({
        overflow: document.documentElement.scrollWidth > innerWidth,
        missingTargets: [...document.querySelectorAll('a[href^="#"]')]
          .filter((a) => !document.querySelector(a.hash))
          .map((a) => a.hash),
        broken: [...document.images].filter((i) => !i.naturalWidth).map((i) => i.src),
        downloads: document.querySelectorAll('.kits a.button').length,
      }));
      assert.deepEqual(checks, { overflow: false, missingTargets: [], broken: [], downloads: 3 });
      await page.click('.contribute');
      await page.click('#copy-line');
      const line = await page.evaluate(() => window.copied);
      assert.equal(line, await page.textContent('#line'));
      assert(!line.includes('\n'));
      assert(line.includes('/protocol.txt'));
      await page.click('a[href="#mac-help"]');
      await page.waitForSelector('#mac-help[open]');
      const guide = await page.request.get(new URL('protocol.txt', base).href);
      assert.equal(guide.status(), 200);
      assert((await guide.text()).includes('https://github.com/bolander72/beatles-rock-band-series-x'));
      assert.deepEqual(errors, []);
      await page.close();
      console.log('PASS', platform, width);
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
