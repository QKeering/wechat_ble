export type ApplicationDraft={invite:string;showInvite:boolean;pending:{inviteCode?:string}|null;uncertain:boolean;view:'intro'|'status'};
let activeOwner='';let draft:ApplicationDraft|null=null;
export function readApplicationDraft(owner:string):ApplicationDraft|null{if(owner!==activeOwner){activeOwner=owner;draft=null;}return draft?JSON.parse(JSON.stringify(draft)):null;}
export function keepApplicationDraft(owner:string,value:ApplicationDraft){if(owner===activeOwner)draft=JSON.parse(JSON.stringify(value));}
