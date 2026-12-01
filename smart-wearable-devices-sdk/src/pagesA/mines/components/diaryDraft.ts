export type DiaryDraft={feeling:string;note:string;version:number;pending:{date:string;feeling:string;note:string;version:number}|null};
let activeOwner='',drafts:Record<string,DiaryDraft>={};
export function diaryDrafts(owner:string){if(owner!==activeOwner){activeOwner=owner;drafts={};}return drafts;}
