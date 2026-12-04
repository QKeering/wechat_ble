let activeOwner='';let draft:any=null;
export function readReportDraft(owner:string){if(owner!==activeOwner){activeOwner=owner;draft=null;}return draft?JSON.parse(JSON.stringify(draft)):null;}
export function keepReportDraft(owner:string,value:any){if(owner===activeOwner)draft=JSON.parse(JSON.stringify(value));}
