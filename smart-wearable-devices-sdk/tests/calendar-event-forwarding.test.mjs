// Run after build:mp-weixin. Exercise the generated native date tap handlers.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import ts from 'typescript';

const root = 'dist/build/mp-weixin/components/RecordDateCalendar';
const wxml = readFileSync(`${root}.wxml`, 'utf8');
const helpers = { exports: {} };
vm.runInNewContext(ts.transpileModule(readFileSync('src/pagesA/mines/components/historyCalendar.ts', 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText, helpers);
let component;
const pending = [];
const user = { token: 'synthetic', userInfo: { id: -1 } };
vm.runInNewContext(readFileSync(`${root}.js`, 'utf8'), {
  wx: { createComponent(value) { component = value; } },
  require(name) {
    if (name.endsWith('vendor.js')) return {
      defineComponent: value => value, _export_sfc: value => value,
      ref: value => ({ value }), computed: fn => ({ get value() { return fn(); } }),
      onUnmounted() {}, index: { getSystemInfoSync: () => ({ statusBarHeight: 24 }) },
      resolveComponent() {}, unref: value => value?.value ?? value,
      e: (...values) => Object.assign({}, ...values), f: (values, fn) => values.map(fn),
      t: String, o: handler => handler, p: props => props,
    };
    if (name.endsWith('user.js')) return { useUserStore: () => user };
    if (name.endsWith('historyCalendar.js')) return helpers.exports;
    if (name.endsWith('calendarIndex.js')) return {
      calendarIndex: month => new Promise(resolve => pending.push({ month, resolve })),
    };
    throw Error(name);
  },
});
const dayLoop = wxml.match(/wx:for="\{\{(\w+)\}\}"[^>]*class="\{\{\['record-calendar__day'/)?.[1];
const dayTap = wxml.match(/class="\{\{\['record-calendar__day'[^>]*bindtap="\{\{day\.(\w+)\}\}"/)?.[1];
assert.ok(dayLoop && dayTap, 'native day tap binding is required');
let exposed;
const events = [];
const props = { date: '2026-03-08', startDate: '', endDate: '2026-12-02' };
const render = component.setup(props, { expose(value) { exposed = value; }, emit: (name, value) => events.push({ name, value }) });
const draw = () => render({}, {});
exposed.open();
let cells = draw()[dayLoop];
assert.equal(cells.length, 42, 'March 2026 uses six Monday-first rows');
assert.equal(cells[6].a, '1', 'Sunday March 1 belongs in the seventh column');
cells[0][dayTap]();
assert.equal(events.length, 0, 'blank cells cannot select dates');
cells.find(day => day.a === '9')[dayTap]();
assert.equal(events.find(event => event.name === 'confirm').value.fulldate, '2026-03-09');
assert.equal(draw().a, false, 'choosing a date closes the panel');
props.date = '2026-12-02';
exposed.open();
const count = events.length;
draw()[dayLoop].find(day => day.a === '3')[dayTap]();
assert.equal(events.length, count, 'future dates cannot emit selection');
pending.at(-1).resolve({ '2026-12-01': 'sleep_record', '2026-12-02': 'not_indexed' });
await new Promise(resolve => setImmediate(resolve));
assert.equal(draw()[dayLoop].find(day => day.a === '1').b, true);
assert.equal(draw()[dayLoop].find(day => day.a === '2').b, false);
pending[0].resolve({ '2026-03-01': 'sleep_record' });
await new Promise(resolve => setImmediate(resolve));
assert.equal(draw()[dayLoop].find(day => day.a === '1').b, true, 'old month responses cannot replace current markers');
console.log('Native calendar: Monday-first layout, date selection, close, future guard, markers and stale-response guard passed');
