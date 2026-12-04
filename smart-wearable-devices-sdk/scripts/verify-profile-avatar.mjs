import assert from 'node:assert/strict';
import fs from 'node:fs';
const source=fs.readFileSync('src/pagesA/mines/profile.vue','utf8');const a=source.indexOf('const onChooseAvatar ='),b=source.indexOf('\nconst logoutPending',a);assert.ok(a>0&&b>a);
for(const outcome of ['upload-failed','save-failed','account-changed','empty-upload','object-success','success']){
 let finish,uploads=0,saves=0,toasts=0;const userStore={userInfo:{id:1},token:'A',refreshUserInfo:async()=>{saves++;if(outcome==='save-failed')throw Error('save');}},avatarUploading={value:false},avatarLoadFailed={value:true},userInfo={value:{avatar:'original'}};
 const uploadFilePromise=()=>{uploads++;return new Promise((resolve,reject)=>finish={resolve,reject});};
 const handler=new Function('avatarUploading','avatarLoadFailed','userStore','userInfo','uploadFilePromise','uni',source.slice(a,b)+';return onChooseAvatar;')(avatarUploading,avatarLoadFailed,userStore,userInfo,uploadFilePromise,{showToast:()=>toasts++});
 const flight=handler({detail:{avatarUrl:'local'}});await handler({detail:{avatarUrl:'local'}});assert.equal(uploads,1);
 if(outcome==='account-changed'){userStore.userInfo={id:2};userStore.token='B';}
 if(outcome==='upload-failed')finish.reject(Error('upload'));else finish.resolve(outcome==='empty-upload'?'':outcome==='object-success'?{url:'uploaded'}:'uploaded');await flight;
 assert.equal(userInfo.value.avatar,['success','object-success'].includes(outcome)?'uploaded':'original');assert.equal(saves,['success','object-success','save-failed'].includes(outcome)?1:0);assert.equal(toasts,['upload-failed','save-failed','empty-upload'].includes(outcome)?1:0);assert.equal(avatarUploading.value,false);
}
console.log('PASS actual avatar upload: single flight, upload/save failure retains original, malformed upload blocked, switched-account upload cannot save, confirmed success only');

{
 const a=source.indexOf('const uploadFilePromise ='),b=source.indexOf('\nconst onChooseAvatar',a);let options;
 const upload=new Function('uni','uploadImage',source.slice(a,b)+';return uploadFilePromise;')({showLoading:()=>{},hideLoading:()=>{}},async o=>{options=o;return {data:{},originalResponse:{data:{url:'/app/files/qa.png'}}};});
 assert.equal(await upload('local'),'/app/files/qa.png');assert.equal(options.custom.returnAll,true);assert.equal(options.custom.catch,true);
}
console.log('PASS actual upload wrapper preserves top-level backend URL through returnAll response contract');
