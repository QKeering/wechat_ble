import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parse, compileScript } from '@vue/compiler-sfc';
import { build } from 'esbuild';
import { ref, effectScope, nextTick } from 'vue';
const source = readFileSync('src/pagesA/mines/connectDevice.vue', 'utf8');
const compiled = compileScript(parse(source).descriptor, { id: 'direct-scan-flow-test' });
const fixtures = {
  '@/appearance/useAppearance': "import {ref} from 'vue';export const useAppearancePage=()=>({isV13:ref(globalThis.__v13ScanTest===true)});",
  '@/appearance/displayPreferences': "export const useDisplayPreferences=()=>({displayStyle:'',motionClass:''});",
  '@dcloudio/uni-app': 'export const onLoad=fn=>globalThis.__scanFixture.hooks.load=fn;export const onUnload=fn=>globalThis.__scanFixture.hooks.unload=fn;',
  '@/composables/useRingBusinessController': `export const useRingBusinessController=()=>globalThis.__scanFixture.ring;export const getRingBusinessPlatformDeviceId=d=>d.platformDeviceId||d.deviceId||'';export const getRingBusinessDeviceName=d=>d.name||'';export const getRingBusinessDeviceKey=d=>d.deviceId;export const getRingBusinessDeviceTail=d=>d.deviceId;`,
  '@/composables/useRingBleSdk': 'export const getRingDeviceStableIdentity=d=>d.mac||d.uniMacId||d.deviceId;export const isSameRingDevice=(a,b)=>a.deviceId===b.deviceId;',
  '@/common/api/device': 'export const getBindInfo=async()=>null;export const deviceModelList=async()=>[];',
  '@/utils/bleError': "export const formatBleErrorMessage=(e,f)=>e?.message||f;export const showBluetoothSystemPermissionGuide=()=>false;",
  '@/utils/bleConnectionDiagnostic': 'export const describeBleConnectionError=e=>({message:e.message,errCode:e.errCode});export const probeBleConnectionState=()=>{};',
  '@/utils/ringConnectionTroubleshooting': 'export const showRingConnectionTroubleshootingPrompt=()=>globalThis.__scanFixture.prompts++;',
  '@/utils/wechatBluetoothPrivacy': "export const BLUETOOTH_PRIVACY_REQUIRED_HINT='privacy';export const isBluetoothPrivacyError=()=>false;export const isWechatBluetoothPrivacyScopeBlocked=()=>false;",
  '@/utils/ringBinding': 'export const hasBoundRingIdentity=()=>false;',
  '@/composables/useRwForegroundMeasurement': "export const RW_DIAGNOSTIC_BUILD_TAG='test';export const appendRingDiagnosticLog=(s,e,d)=>globalThis.__scanFixture.logs.push({event:e,details:d});"
};
await build({ stdin: { contents: compiled.content, loader: 'ts', resolveDir: process.cwd() }, bundle: true, platform: 'node', format: 'esm', external: ['vue'], outfile: 'node_modules/.cache/direct-scan-page.mjs', plugins: [{name:'isolated-page',setup(b){
  b.onResolve({filter:/^@\//},a=> a.path==='@/utils/directScanGate'?{path:process.cwd()+'/src/utils/directScanGate.ts'}:{path:a.path,namespace:'fixture'});
  b.onResolve({filter:/^@dcloudio\/uni-app$/},a=>({path:a.path,namespace:'fixture'}));
  b.onLoad({filter:/.*/,namespace:'fixture'},a=>{assert.ok(fixtures[a.path],a.path);return{contents:fixtures[a.path]};});
}}] });
const component = (await import('../node_modules/.cache/direct-scan-page.mjs')).default;
const realNow=Date.now, realSet=globalThis.setTimeout, realClear=globalThis.clearTimeout;
let now=1000000, timerId=0;const timers=new Map();
Date.now=()=>now;globalThis.setTimeout=(fn,delay)=>{const id=++timerId;timers.set(id,{fn,at:now+delay});return id;};globalThis.clearTimeout=id=>timers.delete(id);
const flush=async()=>{for(let i=0;i<12;i++)await nextTick();};
const advance=async(ms)=>{now+=ms;for(const [id,t]of [...timers])if(t.at<=now){timers.delete(id);t.fn();}await flush();};
const target='AA:BB:CC:DD:EE:01';
const candidate=()=>({deviceId:target,name:'QKeerL19EE01',protocol:'legacy',mac:target,uniMacId:target,advertisHex:'11FF01EEDDCCBBAA',lastSeenAt:now,RSSI:-55});
let scope;
async function setup(errors=[],earlyRadio=false,direct=true,v13=false,queryOverride){
 globalThis.__v13ScanTest=v13;
 const listeners=new Set([()=>{}]);const state={hooks:{},toasts:[],logs:[],prompts:0,modals:[],calls:[],scans:0,navigations:0,listeners};
 const devices=ref([candidate()]);
 state.ring={devices,businessDevices:devices,isScanning:ref(false),isConnected:ref(false),isReady:ref(false),isBluetoothReady:ref(true),deviceInfo:ref({}),stopScan:async()=>{state.ring.isScanning.value=false;},scanForBusinessDevices:async()=>{state.scans++;state.ring.isScanning.value=true;},isCurrentBusinessDevice:()=>false,restoreLastBusinessDevice:async()=>false,refreshDeviceInfoData:async()=>({}),connectBusinessDevice:async(d)=>{state.calls.push(d);state.ring.isScanning.value=false;const error=errors.shift();if(error)throw error;state.ring.deviceInfo.value=d;state.ring.isConnected.value=true;state.ring.isReady.value=true;}};
 globalThis.__scanFixture=state;
 globalThis.uni={showToast:toast=>state.toasts.push(toast),onBluetoothDeviceFound:fn=>listeners.add(fn),offBluetoothDeviceFound:fn=>listeners.delete(fn),showModal:modal=>state.modals.push(modal),setStorageSync:()=>{},navigateBack:()=>state.navigations++,switchTab:()=>state.navigations++};
 if(earlyRadio) state.ring.scanForBusinessDevices=async()=>{
   state.scans++;state.ring.isScanning.value=true;
   for(const fn of [...listeners])fn({devices:[{deviceId:target}]});
   devices.value=[candidate()];
   await Promise.resolve();
 };
 scope=effectScope();state.page=scope.run(()=>component.setup({}, {expose:()=>{}}));await state.hooks.load(queryOverride??(direct?{directScan:'1',scanTarget:target}:{}));await flush();
 return state;
}
const radio=async state=>{for(const fn of [...state.listeners])fn({devices:[{deviceId:target}]});state.ring.devices.value=[candidate()];await flush();};
const cleanup=async state=>{state.hooks.unload();scope.stop();await flush();assert.equal(state.listeners.size,1,'Only the page listener is removed');timers.clear();};
try{
 let pending=await setup([],false,true,true);assert.equal(pending.scans,0,'V13 entry waits for a user search action');await radio(pending);assert.equal(pending.calls.length,0,'Ambient advertisements cannot bind before search confirmation');pending.page.beginConnectionSearch();await flush();assert.equal(pending.scans,1,'Explicit V13 action starts search');await cleanup(pending);
 let early=await setup([],true);assert.equal(early.calls.length,1,'First radio event during startup connects without a second search');await cleanup(early);
 let sdkOnly=await setup();
 sdkOnly.ring.devices.value=[{...candidate(),nativeRadioSeenAt:now-1}];await flush();
 assert.equal(sdkOnly.calls.length,0,'Previous-round SDK evidence must not open the gate');
 sdkOnly.ring.devices.value=[{...candidate(),nativeRadioSeenAt:now}];await flush();
 assert.equal(sdkOnly.calls.length,1,'SDK native observation connects even if page callback was missed');await cleanup(sdkOnly);
 let state=await setup([Object.assign(new Error('connection failed'),{errCode:10003})]);
 assert.equal(state.calls.length,0,'Old target present before scanning must not be connected');
 state.ring.devices.value=[candidate()];await flush();assert.equal(state.calls.length,0,'A cache poll with a new lastSeenAt is still not radio evidence');
 await radio(state);assert.equal(state.calls.length,1);assert.equal(state.prompts,0,'A recoverable attempt does not show the generic troubleshooting dialog');
 await advance(1500);assert.equal(state.scans,2);assert.equal(state.calls.length,1,'Automatic re-search waits for its own new advertisement');
 await radio(state);assert.equal(state.calls.length,2);assert.ok(state.logs.some(x=>x.event==='connect-page-success'));
 await radio(state);assert.equal(state.calls.length,2,'Broadcast bursts after success cannot duplicate binding');
 await cleanup(state);await advance(2000);assert.equal(state.navigations,0,'Leaving cancels delayed navigation');
 state=await setup();assert.equal(state.calls.length,0,'Reentering after unbind does not trust the previous page cache');await radio(state);assert.equal(state.calls.length,1);await cleanup(state);
 state=await setup([1,2,3,4].map(()=>Object.assign(new Error('connection failed'),{errCode:10003})));
 for(let n=1;n<=3;n++){await radio(state);assert.equal(state.calls.length,n);if(n<3)await advance(1500);}
 await advance(3000);await radio(state);assert.equal(state.calls.length,3,'Page flow actually enforces the automatic retry limit');assert.equal(state.prompts,0);assert.equal(state.modals.at(-1).title,'连接未完成');await cleanup(state);
 state=await setup([new Error('设备信号已过期，请重新搜索')],false,false);
 state.page.handleConnect(candidate());await state.page.confirmConnect();await flush();
 assert.equal(state.prompts,0,'Manual failure must not open generic troubleshooting');
 assert.match(state.modals.at(-1).content,/设备信号已过期/);
 await state.modals.at(-1).success({confirm:true});await flush();assert.equal(state.scans,2,'Explicit research restarts scanning');await cleanup(state);
 state=await setup([Object.assign(new Error('Bluetooth unavailable'),{errCode:10001})]);await radio(state);await advance(3000);assert.equal(state.scans,1,'Bluetooth/permission failures are not retried in a loop');await cleanup(state);
 for(const query of [{directScan:'1',scanTarget:'%'},{directScan:'1',scanTarget:target,scanName:'%E0%A4%A'},{directScan:'1',scanTarget:['invalid']}]){
  state=await setup([],false,true,true,query);assert.equal(state.page.scanTarget.value,'');assert.equal(state.page.directScan.value,false);assert.equal(state.scans,0);assert.equal(state.calls.length,0);assert.equal(state.toasts.length,1);assert.match(state.toasts[0].title,/重新扫码/);await cleanup(state);
 }
 console.log('Actual QR page flow passed: no cached/polled auto-connect, fresh radio connects, recoverable retry, success deduplication, unbind/reentry, 3-attempt cap and unload cleanup.');
}finally{scope?.stop();Date.now=realNow;globalThis.setTimeout=realSet;globalThis.clearTimeout=realClear;}
{
 const line=source.split('\n').find(line=>line.startsWith('function decodeScanQuery'));assert.ok(line);
 const {transform}=await import('esbuild');const helper=(await transform(line,{loader:'ts'})).code;const decode=new Function(helper+';return decodeScanQuery;')();
 for(const [input,expected] of [['B0%3A06%3A02','B0:06:02'],['戒指','戒指'],['',''],[undefined,''],['%E0%A4%A',null],['%',null],[{},null],[['B0'],null],[42,null]])assert.equal(decode(input),expected);
}
console.log('PASS actual QR query decoder: valid names/address retained, malformed encoding and non-string inputs recover without throwing');
