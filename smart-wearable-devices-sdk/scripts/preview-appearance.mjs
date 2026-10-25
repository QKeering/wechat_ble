// Offline visual QA of the actual V13 Vue components. Fixtures never enter src/dist.
import { createServer } from 'vite';
import vue from '@vitejs/plugin-vue';
import fs from 'node:fs';
import path from 'node:path';
const root = process.cwd();
const runtime = `
import {createApp,ref,h,onMounted,watch} from 'vue';
import Today from '/src/appearance/V13Today.vue';
import Body from '/src/appearance/V13Body.vue';
import Mine from '/src/appearance/V13Mine.vue';
import Appearance from '/src/pagesA/mines/appearance.vue';
import icons from '/src/uni_modules/uv-icon/components/uv-icon/icons.js';
import '/src/styles/appearance-v13.scss';
const screen=ref(new URLSearchParams(location.search).get('screen')||'today');
window.addEventListener('preview-route',event=>{if(event.detail.includes('/appearance'))screen.value='appearance';});
window.addEventListener('preview-back',()=>screen.value='mine');
const app=createApp({components:{Today,Body,Mine,Appearance},setup(){
 const empty=new URLSearchParams(location.search).has('empty');
 const navigate=path=>uni.navigateTo({url:path});
 return {screen,empty,navigate};
},template:\`
 <main>
 <Today v-if="screen==='today'" :sleep-minutes="empty?0:380" :goal-minutes="480" date="2026-10-25" status="已连接" @body="screen='body'" @sleep="navigate('/homeDetail/sleepPage/sleepPage')" @connect="screen='mine'" />
 <Body v-else-if="screen==='body'" @report="navigate('/legacy-health-report')" @measure="navigate('/pagesA/healths/deviceData')" />
 <Mine v-else-if="screen==='mine'" nickname="轻刻用户" connected-text="已连接" battery="80%" logged-in version="开发预览 · 演示数据" @navigate="navigate" @reconnect="navigate('/reconnect')" />
 <Appearance v-else />
 <nav v-if="screen!=='appearance'" class="preview-tabs"><button v-for="(label,index) in ['今日','身体','我的']" @click="screen=['today','body','mine'][index]" :class="{active:screen===['today','body','mine'][index]}"><img :src="index===0?'/static/appearance-v13/today.png':index===1?'/static/tabbar/health.png':'/static/tabbar/mine.png'">{{label}}</button></nav>
 </main>\`});
app.component('uv-icon',{props:['name','size','color'],setup(props){return()=>h('span',{class:'preview-icon',style:{fontSize:(props.size||18)+'px',color:props.color}},String.fromCodePoint(parseInt(icons['uvicon-'+props.name]||'e63c',16)));}});
app.component('uni-calendar',{setup(){return()=>null;}});
app.mount('#app');
`;
const shim = `import {onMounted,onUnmounted} from 'vue'; export const onShow=onMounted; export const onLoad=onMounted; export const onUnload=onUnmounted;`;
const records = `
import {ref} from 'vue';
export const localDate=()=> '2026-10-25';
export const useBodyRecords=()=>{
 const empty=new URLSearchParams(location.search).has('empty');
 return {date:ref(localDate()),sleep:ref(empty?{}:{sleepDuration:380,awakeCount:0}),vital:ref(empty?{}:{heartRateAvg:62,hrvAvg:45,spo2Avg:98,temperatureAvg:36.4}),activity:ref(empty?{}:{step:3200,motionTime:22}),goal:ref(480),loading:ref(false),error:ref(''),load:async()=>{}};
};`;
const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>V13 离线组件预览（演示数据）</title>
<script>window.getCurrentPages=()=>[{route:'pages/mine/mine'}];window.uni={getSystemInfoSync:()=>({statusBarHeight:24,windowWidth:innerWidth}),getMenuButtonBoundingClientRect:()=>({left:innerWidth-100}),getStorageSync:key=>localStorage.getItem(key),setStorageSync:(key,value)=>localStorage.setItem(key,value),setTabBarItem:()=>{},setTabBarStyle:()=>{},setNavigationBarColor:()=>{},navigateBack:()=>dispatchEvent(new Event('preview-back')),navigateTo:({url})=>{window.__lastRoute=url;dispatchEvent(new CustomEvent('preview-route',{detail:url}));},showToast:({title})=>console.log(title)};</script>
<style>@font-face{font-family:uvicons;src:url('/src/uni_modules/uv-icon/components/uv-icon/uvicons.ttf')}*{box-sizing:border-box}body{margin:0;background:#fbf9f5;color:#102640;font-family:'PingFang SC','Microsoft YaHei',sans-serif}main{padding-bottom:74px}button{border:0;font-family:inherit;cursor:pointer}button:after{border:0}.preview-icon{font-family:uvicons;display:inline-block}.preview-tabs{height:74px;position:fixed;bottom:0;left:0;right:0;display:flex;background:#fbf9f5;border-top:1px solid #dce3ea;z-index:100}.preview-tabs button{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px;background:none;color:#586a7d;font-size:12px}.preview-tabs button.active{color:#2459b8}.preview-tabs img{width:23px;height:23px}img{object-fit:cover}</style></head><body><div id="app"></div><script type="module" src="/preview-entry.js"></script></body></html>`;

const server = await createServer({ configFile: false, root, publicDir: 'src/static', server: { host: '127.0.0.1', port: 4178, strictPort: true },
  resolve: { alias: { '@': path.join(root, 'src'), '/static': path.join(root, 'src/static'), 'vue': path.join(root, 'node_modules/vue/dist/vue.esm-bundler.js') } },
  plugins: [
    { name: 'offline-preview', enforce: 'pre',
      configureServer(server) { server.middlewares.use((req,res,next)=>{
        const pathname=req.url.split('?')[0];
        if(pathname==='/favicon.ico'){res.statusCode=204;res.end();return;}
        if(pathname==='/'){res.setHeader('Content-Type','text/html');res.end(html);return;}
        if(pathname.startsWith('/static/')){const file=path.join(root,'src',pathname);if(fs.existsSync(file)){res.setHeader('Content-Type',file.endsWith('.jpg')?'image/jpeg':'image/png');fs.createReadStream(file).pipe(res);return;}}
        next();
      });},
      resolveId(id) {
        if(id==='/preview-entry.js')return '\0preview';
        if(id==='@dcloudio/uni-app')return '\0uni';
        if(id==='./useBodyRecords')return '\0records';
        if(id==='@/stores'||id.replace(/\\/g,'/').endsWith('/src/stores'))return '\0ring-store';
        if(id==='@/sdk/ring-ble'||id.replace(/\\/g,'/').endsWith('/src/sdk/ring-ble'))return '\0protocol';
      },
      load(id) {
        if(id==='\0preview')return runtime;
        if(id==='\0uni')return shim;
        if(id==='\0records')return records;
        if(id==='\0ring-store')return 'export const useRingStore=()=>({});';
        if(id==='\0protocol')return 'export const resolveRingProtocol=()=>"legacy";';
      },
      transform(code,id){if(id.endsWith('.vue')) return code.replace(/@tap/g,'@click').replace(/<view\b/g,'<div').replace(/<\/view>/g,'</div>').replace(/<text\b/g,'<span').replace(/<\/text>/g,'</span>').replace(/<image\b/g,'<img');}
    },
    vue({ template: { transformAssetUrls: false } }),
    { name:'rpx-preview',enforce:'post',transform(code,id){if(id.includes('type=style')||/\.(css|scss)$/.test(id))return code.replace(/(-?\d+(?:\.\d+)?)rpx/g,(_,n)=>'calc('+n+' * 100vw / 750)').replace(/ text(?=[\s.\[:{])/g,' span');} }
  ]
});
await server.listen();
console.log('Offline V13 visual QA: http://127.0.0.1:4178 — fixtures only, no network APIs.');
