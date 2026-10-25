// Run preview-appearance.mjs first. Use an installed Playwright package via NODE_PATH.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
const errors = [];
page.on('pageerror', error => errors.push(error.message));
page.on('console', message => { if (message.type() === 'error' || message.type() === 'warning') errors.push(message.text()); });
const external = [];
await page.route('**/*', route => {
  if (new URL(route.request().url()).hostname !== '127.0.0.1') { external.push(route.request().url()); return route.abort(); }
  return route.continue();
});
const output = 'docs/qa/v13-appearance';
mkdirSync(output, { recursive: true });
const visit = async screen => {
  await page.goto(`http://127.0.0.1:4178/?screen=${screen}`);
  await page.locator('.v13-page').waitFor();
  await page.evaluate(() => document.fonts.ready);
};
try {
  for (const screen of ['today', 'body', 'mine', 'appearance']) {
    await visit(screen);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${screen}: no horizontal overflow`);
    await page.screenshot({ path: `${output}/${screen}-390.png` });
  }
  await visit('today');
  await page.getByRole('button', { name: '有些累', exact: true }).click();
  await page.getByText('今天可以慢一点，给自己留些余地。').waitFor();
  await page.getByRole('button', { name: /查看这次记录/ }).click();
  assert.equal(await page.evaluate(() => window.__lastRoute), '/homeDetail/sleepPage/sleepPage');
  await visit('body');
  await page.getByText('今天的活动', { exact: true }).click();
  assert.match(await page.evaluate(() => window.__lastRoute), /exercise\/exercise\?selectedDate=2026-10-25/);
  await page.getByText('全面测量', { exact: true }).click();
  assert.equal(await page.evaluate(() => window.__lastRoute), '/pagesA/healths/deviceData');
  await visit('mine');
  await page.getByText('外观设置', { exact: true }).click();
  await page.getByRole('radio', { name: '轻刻 V13 外观', exact: true }).click();
  await page.getByRole('button', { name: '使用此外观', exact: true }).click();
  assert.equal(await page.evaluate(() => localStorage.getItem('qkeer:appearance-template:v1')), 'v13');
  await visit('appearance');
  assert.equal(await page.getByRole('radio', { name: '轻刻 V13 外观', exact: true }).getAttribute('aria-checked'), 'true');
  await page.getByRole('radio', { name: '经典外观', exact: true }).click();
  await page.getByRole('button', { name: '使用此外观', exact: true }).click();
  assert.equal(await page.evaluate(() => localStorage.getItem('qkeer:appearance-template:v1')), 'classic');
  for (const screen of ['today', 'body']) {
    await visit(`${screen}&empty=1`);
    await page.getByText(screen === 'today' ? '等待同步' : '暂无睡眠记录', { exact: true }).waitFor();
    await page.screenshot({ path: `${output}/${screen}-empty-390.png` });
  }
  await page.setViewportSize({ width: 320, height: 740 });
  for (const screen of ['today', 'body', 'mine', 'appearance']) {
    await visit(screen);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${screen}: no 320px horizontal overflow`);
  }
  await page.screenshot({ path: `${output}/appearance-320.png` });
  assert.deepEqual(external, [], 'Offline preview never calls production APIs');
  assert.deepEqual(errors, [], 'No Vue or browser errors');
  console.log('V13 component browser checks passed: 390/320px, navigation, selection, persistence, rollback, empty records.');
} finally { await browser.close(); }
