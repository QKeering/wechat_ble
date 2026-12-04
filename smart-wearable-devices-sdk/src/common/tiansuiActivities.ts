import {useUserStore} from '@/stores/user';
export function activityRequest(path='',method:'GET'|'POST'='GET'):Promise<any>{
 const user=useUserStore(),token=user.token,owner=user.userInfo?.id;
 if(!token)return Promise.reject(new Error('请先登录'));
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 return new Promise((resolve,reject)=>uni.request({url:base+(path===''||path.startsWith('?')?'/app/activities':'/app/tiansui-activities')+path,method,timeout:15000,
 header:{Authorization:token,token},success:r=>{const body=r.data as any;
 if(user.token!==token||user.userInfo?.id!==owner)return reject(new Error('账号已切换'));
 if(r.statusCode===200&&body?.code===200)resolve(body.data);else reject(new Error('活动暂不可用'));},fail:()=>reject(new Error('网络连接失败'))}));
}
