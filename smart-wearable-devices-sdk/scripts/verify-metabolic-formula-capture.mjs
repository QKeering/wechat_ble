import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parse, compileScript } from '@vue/compiler-sfc';
import { build } from 'esbuild';
import { effectScope, reactive, nextTick } from 'vue';
const source = compileScript(parse(readFileSync('src/pagesA/mines/ppgCollection.vue','utf8')).descriptor,{id:'formula-capture-test'}).content;
const fixtures={
  '@/appearance/useAppearance': 'export const useAppearancePage=()=>({isV13:false});',
  '@dcloudio/uni-app': 'export const onLoad=fn=>globalThis.__f.load=fn;export const onHide=fn=>globalThis.__f.hide=fn;',
  '@/composables/useRingBLE': 'export const useRingBLE=()=>({ensureCommunicationReady:async()=>true});',
  '@/composables/useRingBleStoreSdk': 'export const useRingBleStoreSdk=()=>({sendBytes:async()=>{},subscribeRawNotifications:fn=>{globalThis.__f.radio=fn;return ()=>globalThis.__f.radio=null;}});',
  '@/stores': 'export const useRingStore=()=>globalThis.__f.ring;export const useUserStore=()=>globalThis.__f.user;',
  '@/sdk/ring-ble': "export const resolveRingProtocol=()=> 'legacy';",
  '@/sdk/ring-ble/legacy/commandSession': 'export const tryClaimLegacyBleCommandSession=()=>()=>{};',
  '@/sdk/ring-ble/legacy/protocol': 'export const buildLegacyCommandBytes=()=>new Uint8Array();export const buildLegacyBloodOxygenPpgWaveformProbePayload=()=>[];',
  '@/api/metabolic': 'export const grantFormulaConsent=async()=>({state:"succeeded"});export const createFormulaAssessment=(key,ppg)=>globalThis.__f.send(key,ppg);'
};
await build({stdin:{contents:source,loader:'ts',resolveDir:process.cwd()},bundle:true,platform:'node',format:'esm',external:['vue'],outfile:'node_modules/.cache/formula-capture-test.mjs',plugins:[{name:'fixture',setup(b){
 b.onResolve({filter:/^(@\/|@dcloudio)/},a=>fixtures[a.path]?{path:a.path,namespace:'fixture'}:{path:process.cwd()+'/src/'+a.path.slice(2)+'.ts'});
 b.onLoad({filter:/.*/,namespace:'fixture'},a=>({contents:fixtures[a.path]}));
}}]});
const component=(await import('../node_modules/.cache/formula-capture-test.mjs')).default;
const originalSet=globalThis.setInterval, originalClear=globalThis.clearInterval;
globalThis.setInterval=()=>1;globalThis.clearInterval=()=>{};
const good={state:'succeeded',requestId:'request-fixture',result:{assessmentId:'fixture-report',resultKind:'formula_simulation',isSimulated:true,displayNotice:'公式模拟值，不代表真实浓度'}};
let scope;
const setup=()=>{
 const f=globalThis.__f={ring:{deviceInfo:{deviceId:'fixture-device',name:'QKeerL19',protocol:'legacy'}},user:reactive({token:'fixture-session',userInfo:{id:6}}),calls:[],responses:[good]};
 f.send=async(key,ppg)=>{f.calls.push({key,ppg:structuredClone(ppg)});return f.responses.shift()||good;};
 globalThis.uni={setStorageSync:()=>{},redirectTo:()=>{},navigateBack:()=>{},setClipboardData:()=>{}};
 scope=effectScope();f.page=scope.run(()=>component.setup({}, {expose:()=>{}}));f.load({mode:'metabolic-formula'});return f;
};
const feed=(f,hz)=>{
 const start=f.page.startedAt.value;
 for(let i=0;i<hz*120/10;i++){
   const raw=Array(146).fill(0);raw[2]=0x32;raw[3]=1;raw[4]=i%256;raw[5]=10;
   for(let j=0;j<10;j++){const at=6+j*14;raw[at]=50+i%150;raw[at+4]=80+i%120;raw[at+8]=100;}
   f.radio({protocol:'legacy',deviceId:'fixture-device',receivedAt:start+(i+1)*10/hz*1000,raw});
 }
};
try{
 let f=setup();await f.page.start();feed(f,25);f.responses=[{state:'unknown',requestId:'request-fixture'},good];await f.page.submit();
 assert.equal(f.calls.length,1);assert.equal(f.calls[0].ppg.sampling_hz,25);assert.ok(f.calls[0].ppg.samples.length>=750&&f.calls[0].ppg.samples.length<=3000);
 assert.equal(f.calls[0].ppg.wavelength_nm,null);assert.equal(f.calls[0].ppg.gain_constant,null);assert.equal(f.page.state.value,'error');
 await f.page.start();assert.equal(f.calls.length,2);assert.deepEqual(f.calls[0],f.calls[1],'Uncertain reply retries the frozen key and waveform');assert.equal(f.page.state.value,'done');
 f.page.cleanup();scope.stop();
 f=setup();await f.page.start();feed(f,50);await f.page.submit();assert.equal(f.calls.length,0,'50Hz is rejected, never relabelled or resampled to25Hz');f.page.cleanup();scope.stop();
 f=setup();await f.page.start();f.user.token='new-session';await nextTick();assert.equal(f.radio,null);assert.equal(f.page.assessmentId.value,'');scope.stop();
 console.log('PASS: actual PPG page captures25Hz, serializes truthful metadata, retries original waveform/key, rejects50Hz and cleans account-switch state');
}finally{scope?.stop();globalThis.setInterval=originalSet;globalThis.clearInterval=originalClear;}
