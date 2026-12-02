// Run after build:mp-weixin: verify the native mini-program event boundary.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';

const root = 'dist/build/mp-weixin/components/RecordDateCalendar';
const wxml = readFileSync(`${root}.wxml`, 'utf8');
let component;
vm.runInNewContext(readFileSync(`${root}.js`, 'utf8'), {
  wx: { createComponent(value) { component = value; } },
  require(name) {
    if (name.endsWith('vendor.js')) return {
      defineComponent: value => value,
      ref: value => ({ value }),
      sr() {}, o: handler => handler, p: props => props,
    };
    if (name.endsWith('user.js')) return { useUserStore: () => ({ token: '', userInfo: {} }) };
    return {};
  },
});
const received = [];
const render = component.setup({}, {
  expose() {}, emit: (name, value) => received.push({ name, value }),
});
const bindings = render({ $attrs: { 'end-date': '2026-12-02', insert: false } }, {});
for (const name of ['confirm', 'change', 'close']) {
  const key = wxml.match(new RegExp(`bind${name}="\\{\\{(\\w+)\\}\\}"`))?.[1];
  assert.ok(key, `missing native ${name} event binding`);
  const payload = { fulldate: '2026-11-30', date: 30, year: 2026, month: 11 };
  bindings[key](payload);
  assert.equal(received.at(-1).name, name);
  assert.equal(received.at(-1).value, payload, 'date payload must reach the page unchanged');
}
console.log('Calendar native confirm/change/close forwarding passed');
