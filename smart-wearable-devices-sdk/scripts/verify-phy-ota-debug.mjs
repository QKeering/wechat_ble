import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
const result = await build({ entryPoints: ['src/pagesA/mines/phyOtaDebug.ts'], bundle: true, platform: 'node', format: 'cjs', write: false });
const module = { exports: {} };
new Function('module','exports','require',result.outputFiles[0].text)(module,module.exports,createRequire(import.meta.url));
const { inspectPhyHex, inspectPhyOtaServices, createPhyReadOnlyCheck } = module.exports;
const valid = ':020000041100E9\n:0400000001020304F2\n:00000001FF';
assert.equal(inspectPhyHex('ring.hex16', valid).issues.length, 0);
assert.equal(inspectPhyHex('ring.hex16', valid).dataBytes, 4);
assert.match(inspectPhyHex('ring.hex16', valid.replace('E9','EA')).issues.join(), /校验和/);
assert.match(inspectPhyHex('ring.bin', valid).issues.join(), /未加密/);
assert.match(inspectPhyHex('ring.hex16',valid.replace(':00000001FF','')).issues.join(), /EOF/);
assert.match(inspectPhyHex('ring.hex16', ':020000021100EB\n:0400000001020304F2\n:00000001FF').issues.join(), /左移4位/);
assert.match(inspectPhyHex('ring.hex16',':0400000001020304F2\n:00000001FF').issues.join(), /丢失数据/);
const service='5833FF01-9B8B-5191-6142-22A4536EF123';
const characteristics=[['02','write'],['03','notify'],['04','writeNoResponse']].map(([suffix,prop])=>({uuid:service.replace('FF01','FF'+suffix),properties:{[prop]:true}}));
const services=[{uuid:service,characteristics}];
assert.equal(inspectPhyOtaServices(services,247).issues.length,0);
assert.equal(inspectPhyOtaServices(services,247).upgradeVerified,false);
assert.match(inspectPhyOtaServices(services,23).issues.join(), /237/);
assert.match(inspectPhyOtaServices(services).issues.join(), /未读回/);
assert.equal(inspectPhyOtaServices([...services,{uuid:'0000FEB3-0000-1000-8000-00805F9B34FB',characteristics:[]}],247).mode,'conflict');
let route={deviceId:'D9',connected:true,resolvedProtocol:'rw',adapterProtocol:'rw'};
let locks=0, releaseCount=0, hold=false, held;
const calls=[];
const api=new Proxy({
  getConnectedBluetoothDevices(o){o.success({devices:[{deviceId:'D9'}]});},
  getBLEDeviceServices(o){if(hold) held=o; else o.success({services});},
  getBLEDeviceCharacteristics(o){o.success({characteristics});},
  getBLEMTU(o){o.success({mtu:247});}
},{get(target,key){assert.ok(key in target,`Unexpected BLE API ${String(key)}`);return o=>{calls.push(key);target[key](o);};}});
const check=createPhyReadOnlyCheck({api,snapshot:()=>route,acquire:()=>{locks++;return()=>{locks--;releaseCount++;};}});
const report=await check.run(); assert.equal(report.mode,'single-bank-ota'); assert.equal(locks,0);
route={...route,resolvedProtocol:'legacy'}; await assert.rejects(check.run(), /L19/); assert.equal(releaseCount,1);
route={...route,resolvedProtocol:'rw'}; hold=true;
const pending=check.run(); await new Promise(r=>setTimeout(r,0)); check.stop(); await assert.rejects(pending,/停止/); assert.equal(locks,0);
const before=calls.length; held.success({services}); await new Promise(r=>setTimeout(r,0)); assert.equal(calls.length,before,'late callbacks cannot advance');
const page=readFileSync('src/pagesA/mines/bleCommandDebug.vue','utf8');
assert.ok(page.includes('PhyOTA / Single Bank 安全验证')); assert.ok(page.includes('onHide(() => phyOtaCheck.stop())'));
console.log('PASS: HEX checksum/EOF/type/address, service properties/MTU, read-only API allowlist, L19 refusal, cancel/late callbacks and lock release');
