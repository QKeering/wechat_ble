import fs from 'node:fs';
import assert from 'node:assert/strict';
const source=fs.readFileSync('src/pagesA/mines/bleCommandDebug.vue','utf8');
for(const variable of ['releaseCommandSession','releaseRetrySession']){
 const marker=`const ${variable} = config.key === 'historyAll'`;
 const start=source.indexOf(marker);assert.ok(start>=0);
 const end=source.indexOf('});',start)+3;
 const statement=source.slice(start,end);
 for(const key of ['historyAll','battery']){
  let active=false,claims=0;
  const claim=()=>{claims++;active=true;return ()=>{active=false;};};
  const release=new Function('config','commandTarget','tryClaimLegacyBleCommandSession',statement+`return ${variable};`)({key,timeoutMs:90000},{deviceId:'synthetic'},claim);
  if(key==='historyAll'){assert.equal(active,false);assert.equal(claims,0);}
  else {assert.equal(active,true);assert.equal(claims,1);}
  release();assert.equal(active,false);
 }
}
console.log('PASS: initial/retry full-history avoid self-lock; other command guards retained');
