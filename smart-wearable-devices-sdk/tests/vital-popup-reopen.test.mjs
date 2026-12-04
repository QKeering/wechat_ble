import fs from 'node:fs';import vm from 'node:vm';import assert from 'node:assert/strict';
for(const [file,kind] of [['heartRate.vue','heart_rate'],['oxyGen.vue','blood_oxygen'],['heartRateVariability.vue','hrv'],['temperature.vue','temperature']]){
 const s=fs.readFileSync('src/homeDetail/vitalSigns/components/'+file,'utf8');const a=s.indexOf('const reopenActiveMeasurement =');const b=s.indexOf('const handleMeasure',a);let opened=0,handler,removed=false;
 const context={isVitalMeasurementLocked:{value:true},vitalMeasurementLockKind:{value:kind},popup:{value:{open:()=>opened++}},showMeasureWaitingPopup:()=>opened++,uni:{$on:(_,f)=>handler=f,$off:()=>removed=true},onBeforeUnmount:f=>context.cleanup=f};vm.runInNewContext(s.slice(a,b),context);handler();assert.equal(opened,1);context.vitalMeasurementLockKind.value='other';handler();assert.equal(opened,1);context.cleanup();assert(removed);
 assert(s.includes("uni.$emit('qkeer:reopen-vital-measurement')"));
}
console.log('PASS four metric popup routing, lock-kind isolation and listener cleanup');
