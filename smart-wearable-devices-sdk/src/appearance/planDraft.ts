let session='',drafts:Record<string,any>={};
export function readPlanDraft(owner:string,review:boolean,scope=''){if(session!==owner){session=owner;drafts={};}const value=drafts[(review?'review':'edit')+':'+scope];return value?JSON.parse(JSON.stringify(value)):null;}
export function keepPlanDraft(owner:string,review:boolean,value:unknown,scope=''){if(session===owner)drafts[(review?'review':'edit')+':'+scope]=JSON.parse(JSON.stringify(value));}
