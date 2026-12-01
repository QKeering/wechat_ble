import assert from 'node:assert/strict';
import {mkdtempSync,mkdirSync,writeFileSync,existsSync,rmSync} from 'node:fs';
import {resolve,join,sep,dirname} from 'node:path';
import {spawnSync} from 'node:child_process';
const workspace=resolve(process.cwd()),script=join(workspace,'scripts/patch-mp-weixin-artifact.mjs');
for(const asset of ['bg04.png','mine/logo.png','mine/warning.png'])for(const referenced of [false,true]){
 const temporary=mkdtempSync(join(workspace,'.tmp-prune-check-'));
 try{
  const dist=join(temporary,'dist/build/mp-weixin');
  for(const folder of ['common','assets','static/images','homeDetail/vitalSignsHeartDetail'])mkdirSync(join(dist,folder),{recursive:true});
  writeFileSync(join(dist,'common/assets.js'),referenced?`const image="/static/images/${asset}";`:'module.exports={};');
  const candidate=join(dist,'static/images',asset);mkdirSync(dirname(candidate),{recursive:true});writeFileSync(candidate,'synthetic fixture');
  const result=spawnSync(process.execPath,[script],{cwd:temporary,encoding:'utf8'});
  if(referenced){assert.notEqual(result.status,0);assert.ok(result.stderr.includes('Asset scheduled for pruning is referenced'));assert.equal(existsSync(candidate),true);}
  else{assert.equal(result.status,0,result.stderr);assert.equal(existsSync(candidate),false);}
 }finally{
  const checked=resolve(temporary);assert.ok(checked.startsWith(workspace+sep+'.tmp-prune-check-'));rmSync(checked,{recursive:true,force:true});
 }
}
console.log('PASS actual artifact patch: unreferenced asset omitted, future reference fails build and preserves asset; source files untouched');
