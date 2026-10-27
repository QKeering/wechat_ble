// Offline visual QA only. All records below are fabricated fixtures.
import {createServer} from 'vite';
import vue from '@vitejs/plugin-vue';
import path from 'node:path';
const root=process.cwd();
const html=`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>代谢观察离线验收</title><style>body{margin:0;font-family:'Microsoft YaHei',sans-serif}button{border:0;line-height:2.5}*{box-sizing:border-box}input{width:100%}</style><div id="app"></div><script type="module" src="/fixture.js"></script></html>`;
const runtime=`
import {createApp} from 'vue';
import Page from '/src/pagesA/healths/metabolic/index.vue';
import Consent from '/src/pagesA/healths/metabolic/consent.vue';
import History from '/src/pagesA/healths/metabolic/history.vue';
const params=new URLSearchParams(location.search),mode=params.get('mode')||'real';
const defs=[['interstitial_glucose','mmol/L'],['total_cholesterol','mmol/L'],['ldl_cholesterol','mmol/L'],['hdl_cholesterol','mmol/L'],['triglycerides','mmol/L'],['uric_acid','μmol/L']];
const synthetic=mode==='simulated';
const report={canDownloadPdf:synthetic,assessmentId:'offline-fixture-only',assessmentAt:'2026-10-28 09:00',dataKind:synthetic?'synthetic':'real',targets:defs.map(([key,unit],i)=>({key,lastMeasurement:i===1?{value:4.8,unit,qualifier:'=',sampledAt:'2026-10-27 08:00',qcPass:true,matrix:'血清'}:null,estimate:{value:synthetic?(i===5?320:5.2):null,unit,status:synthetic?'simulated':i===2?'insufficient_data':'model_not_ready',displayable:synthetic,reasonCodes:i===2?['trained_sensor_input_missing']:[]}}))};
const storage=new Map();window.uni={getStorageSync:k=>storage.get(k),setStorageSync:(k,v)=>storage.set(k,v),removeStorageSync:k=>storage.delete(k),stopPullDownRefresh(){},navigateTo(){},request(o){
 let data;
 if(o.url.endsWith('capabilities'))data={schemaVersion:'app-metabolic-1.0',featureAccess:mode!=='closed',consentState:mode==='consent'?'required':'granted',dataKind:synthetic?'synthetic':'real',allowedActions:['read','prepare','assess','history','revoke',...(synthetic?['view_synthetic','pdf']:[])],consent:{state:mode==='consent'?'required':'granted',textVersion:'metabolic-1.0',text:'用于明确同意后的代谢研究观察、结果返回和数据存储，不包含模型训练。撤回后相关代谢资料和报告失效。'}};
 else if(o.url.includes('/history?'))data={items:[report],nextCursor:null,sortOrder:'asc'};
 else if(o.url.endsWith('/preparation'))data={canAssess:false,message:'尚无已核验收录资料，请等待来源接入；全面测量不能代替完整窗口'};
 else if(o.method==='PUT')data={state:'succeeded'};
 else data={state:mode==='empty'?'no_assessment':'ready',report};
 setTimeout(()=>o.success({statusCode:200,data:{code:200,data}}),0);
}};
const component=params.get('page')==='consent'?Consent:params.get('page')==='history'?History:Page;
createApp(component,params.get('page')==='report'?{assessmentId:'offline-fixture-only'}:{}).mount('#app');
`;
const server=await createServer({configFile:false,root,server:{host:'127.0.0.1',port:4181,strictPort:true},resolve:{alias:{'@':path.join(root,'src'),'vue':path.join(root,'node_modules/vue/dist/vue.esm-bundler.js')}},plugins:[{
name:'fixture',enforce:'pre',configureServer(s){s.middlewares.use((req,res,next)=>{if(req.url.split('?')[0]==='/'){res.setHeader('Content-Type','text/html');res.end(html);return;}next();});},
resolveId(id){if(id==='/fixture.js')return '\0fixture';if(id==='@dcloudio/uni-app')return '\0uni';if(id==='@/stores/user'||id.replace(/\\/g,'/').endsWith('/src/stores/user'))return '\0user';if(id==='@/appearance/useAppearance'||id.replace(/\\/g,'/').endsWith('/src/appearance/useAppearance'))return '\0appearance';},
load(id){if(id==='\0fixture')return runtime;if(id==='\0uni')return "import {onMounted} from 'vue';export const onShow=onMounted;export const onLoad=()=>{};export const onPullDownRefresh=()=>{};";if(id==='\0user')return 'export const useUserStore=()=>({token:"offline-fixture",userInfo:{id:"offline"}});';if(id==='\0appearance')return "export const useAppearancePage=()=>({isV13:new URLSearchParams(location.search).get('skin')!=='classic'});";},
transform(code,id){if(id.endsWith('.vue'))return code.replace(/@tap/g,'@click').replace(/<view\b/g,'<div').replace(/<\/view>/g,'</div>').replace(/<text\b/g,'<span').replace(/<\/text>/g,'</span>');}},vue(),{name:'rpx',enforce:'post',transform(code,id){if(id.includes('type=style'))return code.replace(/(-?\d+(?:\.\d+)?)rpx/g,(_,n)=>'calc('+n+' * 100vw / 750)').replace(/ text(?=[\s.\[:{])/g,' span');}}]});
await server.listen();console.log('Offline metabolic QA http://127.0.0.1:4181 (fixtures only)');
