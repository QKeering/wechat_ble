<script setup lang="ts">
import {ref,watch,onUnmounted} from 'vue';
import {useUserStore} from '@/stores/user';
const props=defineProps<{date:string}>();
const user=useUserStore(),data=ref<any>(null),error=ref(''),busy=ref(false);
let revision=0,live=true;
onUnmounted(()=>{live=false;revision++;});
async function load(){const id=++revision,day=props.date,token=user.token;data.value=null;error.value='';busy.value=false;if(!token||!/^\d{4}-\d{2}-\d{2}$/.test(day))return;busy.value=true;
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 try{const result:any=await new Promise((resolve,reject)=>uni.request({url:base+'/app/hrv-personal-reference?date='+encodeURIComponent(day),header:{Authorization:token,token},timeout:30000,success:r=>r.statusCode===200&&(r.data as any)?.code===200?resolve((r.data as any).data):reject(Error('个人参考暂未读取，请重试')),fail:()=>reject(Error('个人参考暂未读取，请重试'))}));
  if(!live||id!==revision||day!==props.date||token!==user.token)return;
  if(result?.ruleVersion!=='hrv-personal-reference-v1'||result.date!==day||!['ready','building','quality_unconfirmed'].includes(result.status)||!Number.isInteger(result.validNights)||result.validNights<0||result.validNights>28)throw Error('个人参考返回尚未确认');
  if(result.status==='ready'&&(!Number.isFinite(result.referenceMs)||result.referenceMs<=0||!Number.isFinite(result.currentValueMs)||result.currentValueMs<=0||!Number.isFinite(result.differencePercent)))throw Error('个人参考返回尚未确认');
  data.value=result;
 }catch(e:any){if(live&&id===revision)error.value=e.message;}finally{if(live&&id===revision)busy.value=false;}}
watch(()=>JSON.stringify([props.date,user.token,user.userInfo?.id]),load,{immediate:true,flush:'sync'});
</script>
<template><view class="reference"><text class="copy">个人近期参考</text><text v-if="busy" class="copy">正在核对个人参考…</text><template v-else-if="data"><text v-if="data.status==='ready'" class="copy">本晚 {{data.currentValueMs}} ms，近期参考 {{data.referenceMs}} ms，{{data.differencePercent===0?'与参考一致':(data.differencePercent<0?'低':'高')+Math.abs(data.differencePercent)+'%'}}。</text><text v-else-if="data.status==='building'" class="copy">个人参考建立中，已有 {{data.validNights}}/14 晚有效记录；最近7天需至少3晚。</text><text v-else class="copy">本晚 HRV 质量尚未确认，暂不参与比较。已有 {{data.validNights}}/14 晚同口径有效记录。</text><text class="copy">参考窗口：{{data.windowStart}} 至 {{data.windowEnd}}，不含本晚。按有效夜间值中位数计算。</text><text v-if="data.trend7MedianMs!=null" class="copy">最近7天中位数 {{data.trend7MedianMs}} ms · {{data.trendValidNights}}晚有效记录</text><text class="copy">规则：{{data.ruleVersion}}。单次差异不代表恢复分级，不影响睡眠评分。</text></template><text v-if="error" class="copy" role="status">{{error}}</text><button v-if="error" :disabled="busy" @tap="load">重新读取个人参考</button></view></template>
<style scoped>.reference{padding:24rpx 0;border-top:1rpx solid #dce5ea}.copy{display:block;margin:16rpx 0;font-size:var(--v2-body-size,30rpx);line-height:1.8;color:#526b7c;overflow-wrap:anywhere}button{background:transparent;color:#225b83;min-height:44px;font-size:var(--v2-body-size,30rpx)}button::after{border:0}</style>
