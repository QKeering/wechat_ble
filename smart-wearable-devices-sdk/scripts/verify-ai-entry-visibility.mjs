import assert from 'node:assert/strict';
import fs from 'node:fs';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
const {descriptor}=parse(fs.readFileSync('src/pages/awareness/aiLab.vue','utf8'));
const render=new Function('Vue',compile(descriptor.template.content,{mode:'function'}).code)(Vue);
for(const status of [-1,0,1,2,99])for(const loading of [false,true]){
 let actions=0;
 const app=Vue.createSSRApp({render,setup:()=>({approvedOnly:true,v2:true,introduction:true,textOnly:false,isLoading:loading,isOpeningH5:false,applyStatus:status,APPLY_STATUS:{passed:1,applying:0},handleApplyClick:()=>actions++,serviceIntroduction:()=>actions++})});
 app.config.warnHandler=()=>{};app.component('uv-icon',{render:()=>null});app.component('AiHealthAgentEntry',{render:()=>null});
 const html=await renderToString(app);assert.equal(actions,0);assert.equal(html.includes('小轻，陪你一起看'),status===1&&!loading);assert.equal(html.includes('了解小轻服务与申请'),status!==1&&!loading);
}
const today=parse(fs.readFileSync('src/appearance/V13Today.vue','utf8')).descriptor.template.content;
assert.ok(today.includes('<AiLab approved-only v2 introduction/>'));
console.log('PASS production entry template across pending/approved/rejected/unknown/loading: approved-only companion, separate introduction, no render-time action; Today uses introduction mode');
