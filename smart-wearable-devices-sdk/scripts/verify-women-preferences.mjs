import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { transform } from 'esbuild';
const source=readFileSync('src/pagesA/mines/components/womenPreference.ts','utf8');
const compiled=await transform(source,{loader:'ts',format:'esm',target:'es2022'});
const {parseWomenPreference,persistWomenPreference,womenPreferenceKey}=await import('data:text/javascript;base64,'+Buffer.from(compiled.code).toString('base64'));
const values=new Map();let fail=false;
const storage={getStorageSync:key=>values.get(key),setStorageSync:(key,value)=>{if(fail)throw Error('disk full');values.set(key,structuredClone(value));}};
const a=womenPreferenceKey(4),b=womenPreferenceKey(6);
const initial={enabled:false,note:'  optional  ',labels:[],version:0};
const first=persistWomenPreference(storage,a,initial);
assert.equal(first.version,1);assert.equal(first.note,'optional');
assert.equal(parseWomenPreference(storage.getStorageSync(b)),null,'Other account has no selection');
assert.throws(()=>persistWomenPreference(storage,a,{...initial,enabled:true}),/另一页面/,'Stale page must not overwrite saved preference');
assert.equal(storage.getStorageSync(a).enabled,false);
fail=true;
assert.throws(()=>persistWomenPreference(storage,a,{...first,note:'retained input'}),/disk full/);
assert.equal(storage.getStorageSync(a).note,'optional','Failed write must preserve saved record');
assert.equal(first.note,'optional');fail=false;
const draft={...first,note:'unsaved',enabled:true};storage.setStorageSync(a+':draft',draft);
assert.equal(storage.getStorageSync(a).enabled,false,'Retaining draft must not activate saved choice');
assert.equal(parseWomenPreference(storage.getStorageSync(a+':draft')).note,'unsaved');
const next=persistWomenPreference(storage,a,draft);
assert.equal(next.version,2);assert.equal(next.enabled,true);
assert.throws(()=>parseWomenPreference({...initial,labels:['inferred stage']}));
assert.throws(()=>parseWomenPreference({...initial,enabled:'yes'}));
console.log('PASS women preferences: draft separate from saved choice, account keys, write failure, stale version conflict and malformed data');

const ts=await import('typescript');
const component=readFileSync('src/pagesA/mines/components/V2WomenSelfReport.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.default.createSourceFile('self.ts',component,ts.default.ScriptTarget.Latest,true);
const fn=ast.statements.find(n=>ts.default.isFunctionDeclaration(n)&&n.name?.text==='reloadSaved');
const code=(await transform(fn.getText(ast),{loader:'ts',target:'es2022'})).code;
for(const mode of ['read-fail','remove-fail','success','cancel','account-change']){
 const ref=value=>({value});let reads=0;
 const d={owner:()=> 'owner-A',key:()=> a,enabled:ref(true),note:ref('unsaved input'),labels:ref(['睡眠']),version:ref(2),ready:ref(true),message:ref(''),parseWomenPreference,
  uni:{showModal:async()=>({confirm:mode!=='cancel'}),getStorageSync:()=>{reads++;if(mode==='read-fail')throw Error('unavailable');return {enabled:false,note:'saved',labels:[],version:3};},removeStorageSync:()=>{if(mode==='remove-fail')throw Error('unavailable');}}};
 if(mode==='account-change')d.uni.showModal=async()=>{d.owner=()=> 'owner-B';return {confirm:true};};
 const run=new Function('d',`let loadedOwner='owner-A';const {key,enabled,note,labels,version,ready,message,parseWomenPreference,uni}=d;const owner=()=>d.owner();${code};return reloadSaved;`)(d);
 await run();assert.equal(d.note.value,mode==='success'?'saved':'unsaved input');assert.equal(d.enabled.value,mode==='success'?false:true);assert.equal(d.version.value,mode==='success'?3:2);
 if(['cancel','account-change'].includes(mode))assert.equal(reads,0);
}
console.log('PASS actual self-report reload: read/remove failure preserves input, cancel and switched account do not replace draft, success restores saved version');

// Execute the overview preference reader: failed reads remain unknown, never disabled.
const overviewSource=readFileSync('src/pagesA/mines/components/V2WomenHealth.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const overviewAst=ts.default.createSourceFile('overview.ts',overviewSource,ts.default.ScriptTarget.Latest,true);
const preferenceReader=overviewAst.statements.find(n=>ts.default.isFunctionDeclaration(n)&&n.name?.text==='readPreference');
assert.ok(preferenceReader);
const readerCode=(await transform(preferenceReader.getText(overviewAst),{loader:'ts',target:'es2022'})).code;
const overviewUser={token:'owner-a',userInfo:{id:4}}, enabled={value:null}, preferenceError={value:''};
let preferenceReadFails=false, preferenceValue;
const readOverview=new Function('user','enabled','preferenceError','parseWomenPreference','womenPreferenceKey','uni',readerCode+';return readPreference;')(
 overviewUser,enabled,preferenceError,parseWomenPreference,womenPreferenceKey,{getStorageSync:()=>{if(preferenceReadFails)throw Error('read failed');return preferenceValue;}}
);
readOverview();assert.equal(enabled.value,false,'Missing choice is not enabled');
preferenceValue={enabled:true,note:'',version:1};readOverview();assert.equal(enabled.value,true);
preferenceReadFails=true;readOverview();assert.equal(enabled.value,null,'Read error must not become a disabled choice');assert.ok(preferenceError.value);
preferenceReadFails=false;readOverview();assert.equal(enabled.value,true);assert.equal(preferenceError.value,'','Successful reread clears stale failure');
overviewUser.token='';readOverview();assert.equal(enabled.value,null,'Logged-out owner must not inherit previous choice');
console.log('PASS overview preferences: explicit selection, unknown read failure, recovery and account isolation');

const choiceFn=ast.statements.find(n=>ts.default.isFunctionDeclaration(n)&&n.name?.text==='changeEnabled');
const choiceCode=(await transform(choiceFn.getText(ast),{loader:'ts',target:'es2022'})).code;
const choice={value:false};let draftWrites=0;
const changeChoice=new Function('enabled','draft',choiceCode+';return changeEnabled;')(choice,()=>draftWrites++);
changeChoice({detail:{value:['enabled']}});assert.equal(choice.value,true);
changeChoice({detail:{value:[]}});assert.equal(choice.value,false);
assert.equal(draftWrites,2,'Checkbox changes preserve a draft without activating saved preferences');
console.log('PASS explicit opt-in checkbox: checking/unchecking update draft only');

for(const value of [false,0,true,[],{},'invalid'])assert.throws(()=>parseWomenPreference(value));
for(const value of [null,undefined,''])assert.equal(parseWomenPreference(value),null);
const before=structuredClone(storage.getStorageSync(a));
for(const patch of [{enabled:'yes'},{note:'x'.repeat(1001)},{labels:['inferred stage']},{version:-1}])assert.throws(()=>persistWomenPreference(storage,a,{...next,...patch}));
assert.deepEqual(storage.getStorageSync(a),before);
console.log('PASS corrupt local preferences are not treated as absence; invalid new content cannot overwrite saved choice');

for(const mode of ['noop','changed','read-error']){let stored,reads=0;const unreliable={getStorageSync:()=>{if(++reads>1&&mode==='read-error')throw Error('unreadable');return stored;},setStorageSync:(_key,value)=>{if(mode!=='noop')stored={...value,note:mode==='changed'?'different':value.note};}};assert.throws(()=>persistWomenPreference(unreliable,a,initial));}
const draftFn=ast.statements.find(n=>ts.default.isFunctionDeclaration(n)&&n.name?.text==='draft');
const draftCode=(await transform(draftFn.getText(ast),{loader:'ts'})).code;
for(const mode of ['ok','noop','read-error']){let stored;const d={ready:{value:true},enabled:{value:true},note:{value:'retained'},labels:{value:['身体感受']},version:{value:2},message:{value:''},owner:()=> 'a',key:()=>a,parseWomenPreference,uni:{setStorageSync:(_k,v)=>{if(mode!=='noop')stored=v;},getStorageSync:()=>{if(mode==='read-error')throw Error();return stored;}}};const run=new Function(...Object.keys(d),'let loadedOwner="a";'+draftCode+';return draft;')(...Object.values(d));assert.equal(run(),mode==='ok');assert.equal(d.note.value,'retained');if(mode!=='ok')assert.match(d.message.value,/草稿未能保留/);}
console.log('PASS actual saved choice and draft: silent no-op, changed content and readback error never confirm success; draft failure retains inputs');
