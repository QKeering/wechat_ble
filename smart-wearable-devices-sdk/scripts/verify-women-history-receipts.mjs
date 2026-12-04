import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/api/womenHistory.ts','utf8').replace(/^import .*$/gm,'').replaceAll('export ','').replace('(import.meta as any).env?.VITE_API_BASE',"''");
const code=(await transform(source,{loader:'ts'})).code;
const day='2026-10-01',valid={date:day,source:'user_confirmed_date',confirmedAt:'2026-10-02T00:00:00Z'};
for(const edit of [false,true])for(const [payload,ok] of [[valid,true],[null,false],[{},false],[{...valid,date:'2026-09-30'},false],[{...valid,source:'existing_cycle_profile'},false],[{...valid,confirmedAt:''},false],[{...valid,confirmedAt:'not-a-timeZ'},false],[{...valid,confirmedAt:'2026-10-02T00:00:00'},false]]){
 const store={token:'qa',userInfo:{id:4}},requests=[];
 const api=new Function('useUserStore','uni',code+';return womenHistoryRequest;')(()=>store,{request:r=>{requests.push(r);r.success({statusCode:200,data:{code:200,data:payload}});}});
 const result=api(day,edit?{original:'2026-09-30',expectedConfirmedAt:valid.confirmedAt}:undefined);
 if(ok)assert.deepEqual(await result,valid);else await assert.rejects(result,/回执未确认/);
 assert.equal(requests[0].method,edit?'PUT':'POST');assert.equal(requests[0].data.date,day);
}
for(const [payload,ok] of [[{deleted:true},true],[{deleted:false},false],[{},false],[null,false]]){
 const api=new Function('useUserStore','uni',code+';return womenHistoryRequest;')(()=>({token:'qa',userInfo:{id:4}}),{request:r=>r.success({statusCode:200,data:{code:200,data:payload}})});
 const result=api(undefined,{original:day,expectedConfirmedAt:valid.confirmedAt,remove:true});if(ok)await result;else await assert.rejects(result,/回执未确认/);
}
{
 const store={token:'qa',userInfo:{id:4}};let respond;
 const api=new Function('useUserStore','uni',code+';return womenHistoryRequest;')(()=>store,{request:r=>respond=r.success});
 const result=api(day);store.userInfo.id=5;respond({statusCode:200,data:{code:200,data:valid}});await assert.rejects(result,/账号已切换/);
}
console.log('PASS actual cycle POST/PUT exact date/source/timestamp receipt, explicit DELETE acknowledgement, late identity rejection; no network requests');
