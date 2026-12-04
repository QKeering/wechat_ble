import fs from 'node:fs';import ts from 'typescript';import assert from 'node:assert/strict';
const source=fs.readFileSync('src/pagesA/mines/activityPresentation.ts','utf8');
const compiled=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2020}}).outputText;
const {activityTime}=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'));
assert.equal(activityTime('2026-11-10T09:00:00+08:00','2026-11-10T12:00:00+08:00'),'2026年11月10日 09:00—12:00');
assert.equal(activityTime('2026-11-10T01:00:00Z','2026-11-10T04:00:00Z'),'2026年11月10日 09:00—12:00');
assert.equal(activityTime('2026-11-10T09:00:00+08:00','2026-11-17T23:59:00+08:00'),'2026年11月10日 09:00 至 2026年11月17日 23:59');
assert.equal(activityTime('invalid','invalid'),'时间待确认');console.log('PASS Chinese/Shanghai/same-day/cross-day/invalid dates');
