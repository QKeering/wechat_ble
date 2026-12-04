import {useUserStore} from '@/stores/user';
export async function reportRequest(path='',data?:Record<string,unknown>):Promise<any>{
 const user=useUserStore(),token=user.token,owner=user.userInfo?.id;
 if(!token||owner==null)throw Error('登录后整理自己的报告');
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 return new Promise((resolve,reject)=>uni.request({url:base+'/app/reports'+path,method:data?'POST':'GET',data,timeout:30000,header:{Authorization:token,token},success:r=>{
  if(token!==user.token||owner!==user.userInfo?.id){reject(Error('账号已切换，请重新读取'));return;}
  const body=r.data as any;
  if(r.statusCode===200&&body?.code===200)resolve(body.data);
  else reject(Object.assign(Error(typeof body?.detail==='string'?body.detail:body?.msg||'报告暂时不可用，请重新读取'),{status:r.statusCode}));
 },fail:()=>reject(Error(data?'提交结果未确认，请继续本次保存或重新读取':'报告读取失败，请重试'))}));
}
