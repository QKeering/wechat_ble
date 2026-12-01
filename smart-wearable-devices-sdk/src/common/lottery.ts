import {useUserStore} from '@/stores/user';
export function lotteryRequest(path:string, method:'GET'|'POST'='GET'):Promise<any>{
 const user=useUserStore(),token=user.token,owner=user.userInfo?.id;
 if(!token)return Promise.reject(new Error('请先登录'));
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 return new Promise((resolve,reject)=>uni.request({url:base+'/app/activity-lottery/'+path,method,timeout:20000,header:{Authorization:token,token},success:r=>{
  if(user.token!==token||user.userInfo?.id!==owner)return reject(new Error('账号已切换，请重新加载'));
  const body=r.data as any;if(r.statusCode===200&&body?.code===200)resolve(body.data);
  else reject(new Error(typeof body?.detail==='string'?body.detail:body?.msg||'活动暂不可用'));
 },fail:()=>reject(new Error('网络异常，请查询抽奖结果后再试'))}));
}
