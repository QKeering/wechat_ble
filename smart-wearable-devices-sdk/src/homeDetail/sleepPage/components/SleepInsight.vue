<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import {computed,ref,watch} from 'vue';
import {useI18n} from '@/i18n';
import {useUserStore} from '@/stores/user';
const {t}=useI18n();
const props=defineProps<{day:string}>(),emit=defineEmits(['refresh']);
const user=useUserStore(),data=ref<any>(null),error=ref(''),confirming=ref('');let generation=0;
async function request(suffix='',method:'GET'|'POST'='GET',body?:any):Promise<any>{
 const token=user.token,owner=user.userInfo?.id,day=props.day;
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 return new Promise((resolve,reject)=>uni.request({url:base+'/app/data/sleep/insight'+suffix+'?day='+encodeURIComponent(day),method,data:body,timeout:suffix==='/analyze'?65000:20000,header:{Authorization:token,token},success:r=>{if(user.token!==token||user.userInfo?.id!==owner||props.day!==day)return reject(new Error(t('记录已切换')));const value=r.data as any;if(r.statusCode===200&&value?.code===200)resolve(value.data);else reject(new Error(typeof value?.detail==='string'?value.detail:value?.msg||t('暂时无法加载')));},fail:()=>reject(new Error(t('网络异常，请重试')))}));
}
async function load(){const g=++generation;data.value=null;error.value='';if(!user.token)return;try{const value=await request();if(g===generation)data.value=value;}catch(e:any){if(g===generation)error.value=e.message;}}
watch(()=>[props.day,user.token],load,{immediate:true});
const minutes=(value:any)=>{const n=Number(value);return Number.isFinite(n)?t('{hours}小时{minutes}分钟',{hours:Math.floor(n/60),minutes:Math.round(n%60)}):t('暂无数据');};
const interval=(v:any)=>v?.start?.slice(5,16).replace('T',' ')+' — '+v?.end?.slice(5,16).replace('T',' ');
const candidates=computed(()=>data.value?.episodes?.filter((v:any)=>v.kind==='nap_candidate'&&v.decision==='pending')||[]);
async function confirm(v:any,confirmed:boolean){if(confirming.value)return;const day=props.day;confirming.value=v.id;try{await request('/confirm','POST',{episode_id:v.id,confirmed});if(props.day===day){await load();emit('refresh');}}catch(e:any){error.value=e.message;}finally{confirming.value='';}}
</script>
<template><view v-if="candidates.length" class="insight"><view class="heading"><text>{{ t('小睡确认') }}</text></view><view v-if="error" class="notice">{{error}}<text @tap="load">{{ t(' · 重试') }}</text></view>
<view v-for="v in candidates" :key="v.id" class="candidate"><text>{{ t('疑似小睡 · {duration}', { duration: minutes(v.sleep_minutes) }) }}</text><text class="hint">{{interval(v)}}，{{ t('请确认这段时间是否确实睡着') }}</text><view class="actions"><button :disabled="!!confirming" @tap="confirm(v,true)">{{ t('确实睡了') }}</button><button :disabled="!!confirming" class="secondary" @tap="confirm(v,false)">{{ t('不是小睡') }}</button></view></view>
</view></template>
<style scoped>.insight{background:#fff;border-radius:30rpx;padding:30rpx;margin:28rpx 0;color:#1c3c51}.heading{font-size:31rpx;font-weight:600}.tag,.hint{font-size:23rpx;color:#82919b}.heading{display:flex;justify-content:space-between;align-items:center}.hint{display:block;line-height:1.8;margin-top:12rpx}.total{display:block;font-size:46rpx;font-weight:600;margin:24rpx 0 8rpx}.episode{padding:20rpx 0;border-bottom:1rpx solid #edf1f4}.row{display:flex;justify-content:space-between;align-items:center;gap:18rpx;font-size:26rpx}.candidate{padding:24rpx;background:#f2f6fc;margin-top:22rpx;border-radius:18rpx;font-size:27rpx}.actions{display:flex;gap:18rpx}.actions button{flex:1;font-size:25rpx}.section{border-top:1rpx solid #e7edf1;margin-top:28rpx;padding-top:28rpx}.score{font-size:32rpx;color:#3478ef}.evidence{margin-top:20rpx;background:#f5f7f9;padding:20rpx;border-radius:14rpx}.evidence text{display:block;font-size:24rpx;line-height:1.9}.metric{padding:16rpx 0;border-bottom:1rpx solid #eef1f5}.week{display:flex;justify-content:space-between;margin-top:24rpx;gap:6rpx}.day{display:flex;flex-direction:column;align-items:center;gap:14rpx;color:#738899;font-size:20rpx}button{background:#2e70fc;color:#fff;border-radius:36rpx;font-size:27rpx;margin-top:24rpx}button[disabled]{background:#e9eef5;color:#8a98aa}.secondary{background:white;color:#688199}.notice{display:block;color:#99784c;font-size:24rpx;line-height:1.8;margin-top:18rpx}.analysis{display:block;white-space:pre-wrap;line-height:1.9;font-size:27rpx;margin-top:24rpx}</style>
