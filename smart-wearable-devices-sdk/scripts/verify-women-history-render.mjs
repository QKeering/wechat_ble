import assert from 'node:assert/strict';
import fs from 'node:fs';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
const {descriptor}=parse(fs.readFileSync('src/pagesA/mines/components/V2WomenHealth.vue','utf8'));
const render=new Function('Vue',compile(descriptor.template.content,{mode:'function',isCustomElement:()=>true}).code)(Vue);
for(const [ready,items] of [[false,[{date:'2026-10-01',source:'user_confirmed_date'}]],[true,[]],[true,[{date:'2026-10-01',source:'user_confirmed_date'}]]]){
 const context={view:'history',ready,items,busy:false,pending:'',editing:null,mustReload:false,day:'2026-11-05',localDate:()=> '2026-11-05',preferenceError:'',message:'',save(){},changeDate(){},edit(){},remove(){},legacySettings(){},emit(){},refresh(){}};
 const app=Vue.createSSRApp({render,setup:()=>context});app.config.warnHandler=()=>{};
 const html=await renderToString(app);
 if(!ready){assert.match(html,/周期记录尚未确认/);assert.doesNotMatch(html,/已保存的日期|2026-10-01|用户确认日期/);}
 else if(items.length){assert.match(html,/已保存的日期/);assert.match(html,/2026-10-01/);assert.match(html,/用户确认日期/);}
 else{assert.match(html,/还没有周期记录/);assert.doesNotMatch(html,/用户确认日期/);}
}
console.log('PASS actual cycle template: failed refresh hides retained rows and unverified saved claim; confirmed empty and confirmed dates remain distinct');
