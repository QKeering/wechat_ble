import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import ts from 'typescript';

const source = fs.readFileSync('src/utils/ppgAssessmentResult.ts', 'utf8');
const output = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
const sandbox = { exports: {} };
vm.runInNewContext(output, sandbox);
const { PPG_ASSESS_PATH, validatePpgAssessmentResponse: check } = sandbox.exports;
assert.equal(PPG_ASSESS_PATH, '/app/h5/xiaoqing/bioage/ppg-assess');
for (const bad of [{}, undefined, '<html>fallback</html>', { data: {} }, { code: 500, data: {} },
  { requestId: 'r', state: 'review_required', report: { assessmentId: 'a', dataKind: 'synthetic' } }]) {
  assert.throws(() => check(bad));
}
const valid = { requestId: 'r', state: 'review_required', message: '硬件参数待确认',
  report: { assessmentId: 'a', dataKind: 'real', safeToDisplay: false } };
assert.equal(check(valid).assessmentId, 'a');
assert.equal(check({ code: 200, data: valid }).message, '硬件参数待确认');
assert.throws(() => check({ ...valid, state: 'report_ready' }));
assert.ok(check({ ...valid, state: 'report_ready', report: { ...valid.report, safeToDisplay: true, biologicalAge: 39 } }).message.includes('39.0'));
const page = fs.readFileSync('src/pagesA/mines/ppgCollection.vue', 'utf8');
assert.ok(page.includes('.post(PPG_ASSESS_PATH,'));
const checkedAt = page.indexOf('validatePpgAssessmentResponse(response)');
assert.ok(checkedAt < page.indexOf("state.value = 'done'", checkedAt));
console.log('PPG route and assessment receipt checks passed.');

assert.equal(check({code:200,data:{code:200,data:valid}}).assessmentId, valid.report.assessmentId);
assert.throws(()=>check({code:200,data:{...valid,report:{dataKind:"real"}}}), /assessmentId缺失/);

assert.throws(() => check({detail:{code:"report_user_id_not_found",requestId:"r-4"}}), /r-4/);
