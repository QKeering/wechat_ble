/** Restore the existing task stack after authentication; never replay a write. */
export function returnAfterLogin():Promise<void>{
 return new Promise((resolve,reject)=>{
  let settled=false,openingHome=false;
  const done=()=>{if(!settled){settled=true;resolve();}};
  const failed=()=>{if(!settled){settled=true;reject(Object.assign(new Error('账号已登录，但原页面暂未打开，请返回后重新进入'),{loginApplied:true,stage:'return'}));}};
  const home=()=>{
   if(settled||openingHome)return;
   openingHome=true;
   try{uni.reLaunch({url:'/pages/awareness/awareness',success:done,fail:failed});}catch{failed();}
  };
  let pages:ReturnType<typeof getCurrentPages>;
  try{pages=getCurrentPages();}catch{home();return;}
  let delta=0;
  for(let i=pages.length-1;i>=0&&/^pages\/login\/(login|login-mobile)$/.test(pages[i].route||'');i--)delta++;
  if(delta&&delta<pages.length){try{uni.navigateBack({delta,success:()=>{if(!openingHome)done();},fail:home});}catch{home();}}
  else home();
 });
}
