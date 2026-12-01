import fs from 'node:fs';
import assert from 'node:assert/strict';
const source=fs.readFileSync('src/pages/awareness/awareness.vue','utf8').replace(/\r/g, '');
const assignment=(name)=>{const match=source.match(new RegExp('^        '+name+' =\\n([\\s\\S]*?);','m'));assert(match,name);return match[1];};
const evaluate=(expression,state)=>Function(...Object.keys(state),`return (${expression});`)(...Object.values(state));
function run(overrides={}){
 const state={primaryHistoryReadError:null,legacyHistoryReadSucceeded:true,legacyHistoryReadStatus:'empty',legacyHistoryParsedComplete:true,legacyHistoryReadRecordCount:1,cloudCoverageMissingForDate:true,legacyHistoryReadReachedDate:false,...overrides};
 for(const name of ['legacyHistoryL19ExplicitEmptyTerminal','legacyHistoryL19ShortResultUnresolved','legacyHistoryIncrementalNoNewDataTerminal'])state[name]=evaluate(assignment(name),state);
 const complete=source.match(/^      legacyHistoryReadCompleted =\n([\s\S]*?);/m);assert(complete);
 return {...state,complete:evaluate(complete[1],state)};
}
assert.equal(run().complete,true,'old merged record must not override explicit empty');
assert.equal(run().legacyHistoryIncrementalNoNewDataTerminal,false,'remaining record must still reach uploader');
assert.equal(run({legacyHistoryReadRecordCount:0}).complete,true);
assert.equal(run({legacyHistoryReadStatus:'partial'}).complete,false);
assert.equal(run({legacyHistoryParsedComplete:false}).complete,false);
assert.equal(run({primaryHistoryReadError:new Error('disconnect'),legacyHistoryReadSucceeded:false}).complete,false);
assert.equal(run({legacyHistoryReadStatus:'success'}).complete,false,'short success without empty proof still needs recovery');
console.log('7 history terminal regression checks passed');
