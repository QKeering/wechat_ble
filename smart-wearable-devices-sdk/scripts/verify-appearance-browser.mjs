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
  for (const screen of ['today', 'body', 'mine', 'appearance', 'sleep', 'activity', 'report']) {
    await visit(screen);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${screen}: no horizontal overflow`);
    await page.screenshot({ path: `${output}/${screen}-390.png` });
  }
  await visit('today');
  await page.getByRole('button', { name: '有些累', exact: true }).click();
  await page.getByText('今天可以慢一点，给自己留些余地。').waitFor();
  await page.getByRole('button', { name: /查看这次记录/ }).click();
  assert.equal(await page.evaluate(() => window.__lastRoute), '/homeDetail/sleepPage/sleepPage');
  await visit('sleep');
  assert.equal(await page.locator('.v13-sleep-record__band--sleep').count(), 3);
  assert.ok(await page.locator('.v13-sleep-record__band--sleep').first().evaluate(element => element.getBoundingClientRect().width > 20));
  await page.getByRole('button', { name: '查看评分因素与更多指标', exact: true }).click();
  await page.getByRole('button', { name: '收起更多指标', exact: true }).waitFor();
  await visit('activity');
  await page.getByRole('button', { name: '调整我的目标', exact: true }).click();
  assert.equal(await page.evaluate(() => window.__lastRoute), '/pagesA/mines/setting');
  await page.getByText('查看消耗、强度与详细记录', { exact: true }).click();
  await page.getByText('收起详细记录', { exact: true }).waitFor();
  await visit('report');
  await page.getByText('睡眠节律', { exact: true }).click();
  assert.match(await page.evaluate(() => window.__lastRoute), /indicatorDetail\?type=sleepRhythm/);
  await page.getByRole('button', { name: '返回', exact: true }).click();
  await page.getByText('从昨晚，到今天', { exact: true }).waitFor();
  await visit('body');
  await page.getByRole('button', { name: '趋势', exact: true }).click();
  await page.getByText('近7晚平均睡眠', { exact: true }).waitFor();
  assert.equal(await page.locator('.v13-review__row').count(), 7);
  await page.screenshot({ path: `${output}/trends-390.png` });
  await page.locator('.v13-review__row').first().click();
  assert.match(await page.evaluate(() => window.__lastRoute), /selectedDate=2026-10-19/);
  assert.match(await page.evaluate(() => window.__lastRoute), /selectedDayIndex=3/);
  await page.getByRole('button', { name: '记录', exact: true }).click();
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
  for (const screen of ['today', 'body', 'mine', 'appearance', 'sleep', 'activity', 'report']) {
    await visit(screen);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${screen}: no 320px horizontal overflow`);
  }
  await page.screenshot({ path: `${output}/appearance-320.png` });
  assert.deepEqual(external, [], 'Offline preview never calls production APIs');
  assert.deepEqual(errors, [], 'No Vue or browser errors');
  console.log('V13 component browser checks passed: 390/320px, navigation, selection, persistence, rollback, empty records.');
} finally { await browser.close(); }
