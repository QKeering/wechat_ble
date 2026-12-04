import fs from 'node:fs';import vm from 'node:vm';import ts from 'typescript';import {createRequire} from 'node:module';import {parse,compileScript} from '@vue/compiler-sfc';
const require=createRequire(import.meta.url),vue=require('vue');
const source=fs.readFileSync('src/pagesA/mines/device.vue','utf8');const descriptor=parse(source).descriptor;
const script=compileScript(descriptor,{id:'device-test'}).content;
const ref=v=>vue.ref(v),hooks=[];
const ring={metrics:ref({}),healthData:ref({}),deviceInfo:ref({}),normalizedData:ref([]),receivedData:ref([]),currentDeviceTail:ref('-'),currentDeviceIdentity:ref(''),normalMac:ref(''),iosMacId:ref(''),isConnected:ref(false),businessDataFreshnessText:ref('未读取')};
const ctrl={isRefreshingBusinessData:ref(false),isRestoringDevice:ref(false),isReady:ref(false),refreshFailedText:ref('')};
const battery={rawValue:ref(null),status:ref(''),displayText:ref('-'),observedAt:ref(0)};
const fake={useAppearancePage:()=>({isV13:ref(false)}),useDisplayPreferences:()=>({displayStyle:ref({}),motionClass:ref('')}),useUserStore:()=>({token:'',userInfo:{},deviceInfo:{}}),useRingStore:()=>({deviceInfo:{}}),useRingBusinessData:()=>ring,useRingBusinessController:()=>ctrl,useUnifiedBatteryDisplay:()=>battery,onShow:fn=>hooks.push(fn),onUnload:()=>{},appendRingDiagnosticLog:()=>{},RW_DIAGNOSTIC_BUILD_TAG:'test'};
const exports={};const module={exports};
vm.runInNewContext(ts.transpileModule(script,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText,{exports,module,require:name=>name==='vue'?vue:new Proxy(fake,{get:(t,k)=>t[k]??(()=>undefined)}),uni:{},console,setTimeout,clearTimeout});
const bindings=exports.default.setup({}, {expose:()=>{}});
for(const [key,value] of Object.entries(bindings)){if(vue.isRef(value)){try{value.value}catch(e){console.log('FAIL',key,e.message);throw e;}}}
console.log('PASS device setup and computed bindings with disconnected/empty device');
const compiledPage=fs.readFileSync('dist/build/mp-weixin/pagesA/mines/device.js','utf8');
let component;
const vendor={...vue,onShow:fake.onShow,onUnload:fake.onUnload,_export_sfc:c=>c,e:(...args)=>Object.assign({},...args),t:String,o:fn=>fn,p:p=>p,n:()=>'',s:()=>'',sr:()=>null,index:{}};
vm.runInNewContext(compiledPage,{require:name=>name.endsWith('vendor.js')?vendor:new Proxy(fake,{get:(t,k)=>t[k]??(()=>undefined)}),wx:{createPage:c=>component=c},console,setTimeout,clearTimeout});
const render=component.setup({});render({},{});
console.log('PASS compiled device page setup/render with empty binding');

