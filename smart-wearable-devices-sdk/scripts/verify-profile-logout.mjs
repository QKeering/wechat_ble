import assert from 'node:assert/strict';
import fs from 'node:fs';
const s=fs.readFileSync('src/pagesA/mines/profile.vue','utf8');const a=s.indexOf('const handleLogout ='),b=s.indexOf('\nconst handleClick',a);assert.ok(a>0&&b>a);
for(const outcome of ['cancel','modal-failed','disconnect-failed','success','account-changed']){
 let options,modals=0,logouts=0,navigation=0;const logoutPending={value:false},userStore={userInfo:{id:1},token:'A',logout:()=>logouts++};
 const uni={showModal:o=>{options=o;modals++;},navigateTo:()=>navigation++};
 const handler=new Function('logoutPending','userStore','uni','disconnect',s.slice(a,b)+';return handleLogout;')(logoutPending,userStore,uni,async()=>{if(outcome==='disconnect-failed')throw Error('bluetooth');});
 handler();handler();assert.equal(modals,1);
 if(outcome==='modal-failed')options.fail();else{if(outcome==='account-changed'){userStore.userInfo={id:2};userStore.token='B';}await options.success({confirm:outcome!=='cancel'});}
 const expected=['success','disconnect-failed'].includes(outcome)?1:0;assert.equal(logouts,expected);assert.equal(navigation,expected);assert.equal(logoutPending.value,false);
}
console.log('PASS actual profile logout: cancel/failure unlock, duplicate confirmation prevented, BLE failure does not block logout, switched account remains signed in');
