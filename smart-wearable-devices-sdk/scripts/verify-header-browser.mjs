// Offline fixture geometry; actual Header/Today components, no production APIs.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');
const browser = await chromium.launch({ channel: 'chrome', headless: true });
try {
  for (const width of [390, 320]) {
    const page = await browser.newPage({ viewport: { width, height: 844 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
    await page.addInitScript(() => {
      window.__headerFixture = { status: 24, safe: 48, capsuleTop: 56, legacyThrows: true };
      let api;
      Object.defineProperty(window, 'uni', {
        configurable: true, get: () => api,
        set(value) {
          api = value;
          api.getWindowInfo = () => ({ statusBarHeight: window.__headerFixture.status, safeArea: { top: window.__headerFixture.safe }, windowWidth: innerWidth });
          api.getSystemInfoSync = () => {
            if (window.__headerFixture.legacyThrows) throw Error('legacy API unavailable');
            return { statusBarHeight: 24, windowWidth: innerWidth };
          };
          api.getMenuButtonBoundingClientRect = () => ({ top: window.__headerFixture.capsuleTop, height: 32, left: innerWidth - 100 });
        }
      });
    });
    await page.goto('http://127.0.0.1:4178/?screen=today');
    const line = page.locator('.v13-header__line');
    await line.waitFor();
    const rect = await line.boundingBox();
    assert.ok(rect.y >= 48, 'Title line stays below the 48px status/safe region despite failed legacy API');
    assert.ok(Math.abs(rect.y + rect.height / 2 - 72) < 1, 'Title aligns with WeChat capsule');
    assert.ok((await page.getByText('轻刻', { exact: true }).boundingBox()).y >= 48);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: `docs/qa/v13-appearance/header-statusbar-${width}.png` });
    await page.evaluate(() => {
      window.__headerFixture = { status: 60, safe: 60, capsuleTop: 68, legacyThrows: false };
      dispatchEvent(new Event('resize'));
    });
    await page.waitForFunction(() => parseFloat(getComputedStyle(document.querySelector('.v13-header')).paddingTop) === 60);
    assert.ok((await line.boundingBox()).y >= 60, 'Header refreshes its geometry after a window change');
    assert.deepEqual(errors, []);
    await page.close();
  }
  console.log('Actual V13 header: 390/320 safe-area, capsule alignment, failed legacy API and resize rendering checks passed.');
} finally { await browser.close(); }
