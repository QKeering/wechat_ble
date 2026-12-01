import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/appearance/displayPreferences.ts','utf8').replace(/^import .*$/gm,'').replace('export function','function');
const code=(await transform(source,{loader:'ts',target:'es2022'})).code;
let stored={scale:1,reducedMotion:false},failed=false;const callbacks=[];
const uni={getStorageSync:()=>stored,setStorageSync:(key,value)=>{if(failed)throw Error('disk unavailable');stored=value;}};
const use=new Function('ref','computed','onShow','uni',code+';return useDisplayPreferences;')(value=>({value}),fn=>({get value(){return fn();}}),fn=>callbacks.push(fn),uni);
const prefs=use();assert.equal(prefs.motionClass.value,'');prefs.saveDisplay(1.5,true);assert.equal(prefs.motionClass.value,'v2-reduced-motion');assert.ok(prefs.displayStyle.value.includes('--v2-body-size:48rpx'));
failed=true;assert.throws(()=>prefs.saveDisplay(1,false));assert.equal(prefs.motionClass.value,'v2-reduced-motion');assert.equal(prefs.scale.value,1.5);failed=false;
prefs.saveDisplay(1,false);assert.equal(prefs.motionClass.value,'');assert.throws(()=>prefs.saveDisplay(2,true));assert.equal(prefs.scale.value,1);
stored={scale:1.25,reducedMotion:true};callbacks[0]();assert.equal(prefs.motionClass.value,'v2-reduced-motion');assert.equal(prefs.scale.value,1.25);
console.log('PASS actual display preferences: selected motion class only, font values, persistence failure retains active preference and show refresh follows stored choice');

for(const size of [1,1.25,1.5]){prefs.saveDisplay(size,false);assert.ok(prefs.displayStyle.value.includes(`--v2-small-size:${26*size}rpx`),'Secondary small text follows chosen scale');assert.ok(prefs.displayStyle.value.includes(`--v2-heading-size:${44*size}rpx`));assert.ok(prefs.displayStyle.value.includes(`--v2-header-size:${42*size}rpx`),'Navigation title follows chosen scale');}
console.log('PASS small-text and heading tokens scale consistently at 100/125/150 percent');

prefs.saveDisplay(1.5,true);
for(const corrupt of [false,0,[],{}, {scale:2,reducedMotion:false},{scale:1,reducedMotion:'false'}]){stored=corrupt;callbacks[0]();assert.equal(prefs.scale.value,1.5);assert.equal(prefs.reducedMotion.value,true);assert.ok(prefs.readError.value);}
uni.getStorageSync=()=>{throw Error('storage read unavailable');};callbacks[0]();assert.equal(prefs.scale.value,1.5);assert.equal(prefs.reducedMotion.value,true);assert.ok(prefs.readError.value);
uni.getStorageSync=()=>({scale:1.25,reducedMotion:false});prefs.readDisplay();assert.equal(prefs.scale.value,1.25);assert.equal(prefs.reducedMotion.value,false);assert.equal(prefs.readError.value,'');
uni.getStorageSync=()=>'';prefs.readDisplay();assert.equal(prefs.scale.value,1);assert.equal(prefs.reducedMotion.value,false);assert.equal(prefs.readError.value,'');
console.log('PASS display read failure/corruption preserves active size/motion; explicit retry adopts valid saved settings, missing settings use defaults');

const active=prefs.scale.value,motion=prefs.reducedMotion.value;
for(const result of ['different','missing','throws']){
 uni.getStorageSync=()=>{if(result==='throws')throw Error('read failed');return result==='missing'?'':{scale:1,reducedMotion:false};};
 assert.throws(()=>prefs.saveDisplay(1.5,true));assert.equal(prefs.scale.value,active);assert.equal(prefs.reducedMotion.value,motion);
}
assert.throws(()=>prefs.saveDisplay(1,'false'));
uni.getStorageSync=()=>stored;prefs.saveDisplay(1.5,true);assert.equal(prefs.scale.value,1.5);assert.equal(prefs.reducedMotion.value,true);
console.log('PASS display persistence acknowledgement: failed/mismatched readback never activates requested settings; valid retry does');
