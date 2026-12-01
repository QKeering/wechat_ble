import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parse, compileScript } from '@vue/compiler-sfc';
import { build } from 'esbuild';
const compiled = compileScript(parse(readFileSync('src/pagesA/mines/ringSizeRecognition.vue','utf8')).descriptor,{id:'photo-picker-test'});
const fixtures={
 '@/appearance/useAppearance': "export const useAppearancePage=()=>({isV13:false});",
 '@/api/ringSizeRecognition': 'export const recognizeRingSizePhoto=async()=>{globalThis.__photo.uploads++;return globalThis.__photo.response || {status:"failed"}};export const submitRingSizeCorrection=async()=>{};',
 '@/utils/ringDiagnosticLog': 'export const appendRingDiagnosticLog=(s,e,d)=>globalThis.__photo.logs.push({e,d});'
};
await build({stdin:{contents:compiled.content,loader:'ts',resolveDir:process.cwd()},bundle:true,platform:'node',format:'esm',external:['vue'],outfile:'node_modules/.cache/ring-size-photo-test.mjs',plugins:[{name:'fixtures',setup(b){b.onResolve({filter:/^@\//},a=>({path:a.path,namespace:'fixture'}));b.onLoad({filter:/.*/,namespace:'fixture'},a=>({contents:fixtures[a.path]}));}}]});
const page=(await import('../node_modules/.cache/ring-size-photo-test.mjs?'+Date.now())).default;
let pending;
const f=globalThis.__photo={uploads:0,logs:[],modals:[],toasts:[]};
globalThis.uni={showToast:o=>f.toasts.push(o),showModal:o=>f.modals.push(o),showLoading(){},hideLoading(){},chooseImage:o=>{pending=o;}};
globalThis.wx={chooseMedia:o=>{pending=o;}};
const vm=page.setup({}, {expose(){}});
vm.chooseImage();assert.equal(pending,undefined);assert.equal(f.toasts.length,1);
vm.selectHand('left');vm.selectFinger('index');vm.chooseImage();assert.deepEqual(pending.mediaType,['image']);
const first=pending;vm.chooseImage();assert.equal(first,pending);
pending.fail({errMsg:'chooseMedia:fail auth deny'});assert.match(f.modals.at(-1).content,/iPhone/);assert.equal(vm.isChoosingPhoto.value,false);assert.equal(f.uploads,0);
vm.chooseImage();pending.fail({errMsg:'chooseMedia:fail api scope is not declared in the privacy agreement',errno:112});assert.match(f.modals.at(-1).content,/配置/);
const modalCount=f.modals.length;vm.chooseImage();pending.fail({errMsg:'chooseMedia:fail cancel'});assert.equal(f.modals.length,modalCount);
vm.chooseImage();pending.success({tempFiles:[{tempFilePath:'private-photo',size:11*1024*1024}]});assert.equal(f.uploads,0);
vm.chooseImage();pending.success({tempFiles:[{tempFilePath:'private-photo',size:100}]});await Promise.resolve();await Promise.resolve();assert.equal(f.uploads,1);
wx.chooseMedia=undefined;vm.chooseImage();assert.equal(pending.mediaType,undefined);pending.fail({errMsg:'chooseImage:fail unknown'});assert.equal(vm.isChoosingPhoto.value,false);
wx.chooseMedia=()=>{throw new Error('native failure');};vm.chooseImage();assert.equal(vm.isChoosingPhoto.value,false);
assert.ok(f.logs.some(l=>l.e==='photo-picker-failed'));assert.ok(!JSON.stringify(f.logs).includes('private-photo'));
console.log('PASS: actual photo page picker prerequisites, media API, deduplication, permission/privacy/cancel/errors, image size, upload, legacy fallback and synchronous throw');

uni.createSelectorQuery=()=>{const q={select(){return q},selectViewport(){return q},boundingClientRect(){return q},scrollOffset(){return q},exec(){}};return q};
// Exercise the actual page's new response gate without a camera or network.
for (const calculationVersion of ['local-card-v2','local-card-v3']) {
f.response={status:'ok',calculationVersion,recognitionRelease:'ring-size-20261028.3',measurementRelease:'ring-outline-20261028.3',provider:'local',ringSize:9,knuckleDiameterMm:19.3,requiresTryOn:true};
await vm.recognizePhoto('fixture');
assert.equal(vm.result.value.ringSize,9);
assert.equal(vm.result.value.wearingPositionDiameterMm,undefined);
assert.equal(vm.hasSingleJointMeasurement(vm.result.value),true);
}
f.response={status:'needs_retry',failureCode:'size_out_of_range',message:'out of range fixture'};
await vm.recognizePhoto('fixture');
assert.equal(vm.result.value,null);
assert.equal(vm.recognitionMessage.value,'out of range fixture');
console.log('PASS: v2/v3 measurement response displays without fabricated wearing width; rejected response clears previous size');

f.response={status:'ok',calculationVersion:'local-card-v3',ringSize:12,knuckleDiameterMm:23.73,recognitionRelease:'ring-size-20261028.2'};
await vm.recognizePhoto('private-photo');
assert.equal(vm.result.value,null);
assert.equal(vm.lastRecognitionDetails.value.ringSize,12);
let copied=''; uni.setClipboardData=options=>{copied=options.data};
vm.copyRecognitionDetails();
assert.equal(JSON.parse(copied).recognitionRelease,'ring-size-20261028.2');
assert.ok(!copied.includes('private-photo'));
console.log('PASS: stale v3 service is blocked and diagnostics copy excludes photo path');
