<script setup lang="ts">
import {ref,watch,onUnmounted} from 'vue';
import {useUserStore} from '@/stores/user';
import { useI18n } from '@/i18n';
const props=defineProps<{date:string}>();
const user=useUserStore(),data=ref<any>(null),error=ref(''),busy=ref(false);
const { t } = useI18n();
let revision=0,live=true;
onUnmounted(()=>{live=false;revision++;});
async function load(){const id=++revision,day=props.date,token=user.token;data.value=null;error.value='';busy.value=false;if(!token||!/^\d{4}-\d{2}-\d{2}$/.test(day))return;busy.value=true;
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 try{const result:any=await new Promise((resolve,reject)=>uni.request({url:base+'/app/hrv-personal-reference?date='+encodeURIComponent(day),header:{Authorization:token,token},timeout:30000,success:r=>r.statusCode===200&&(r.data as any)?.code===200?resolve((r.data as any).data):reject(Error(t('个人参考暂未读取，请重试'))),fail:()=>reject(Error(t('个人参考暂未读取，请重试')))}));
  if(!live||id!==revision||day!==props.date||token!==user.token)return;
  if(result?.ruleVersion!=='hrv-personal-reference-v1'||result.date!==day||!['ready','building','quality_unconfirmed'].includes(result.status)||!Number.isInteger(result.validNights)||result.validNights<0||result.validNights>28)throw Error(t('个人参考返回尚未确认'));
  if(result.status==='ready'&&(!Number.isFinite(result.referenceMs)||result.referenceMs<=0||!Number.isFinite(result.currentValueMs)||result.currentValueMs<=0||!Number.isFinite(result.differencePercent)))throw Error(t('个人参考返回尚未确认'));
  data.value=result;
 }catch(e:any){if(live&&id===revision)error.value=e.message;}finally{if(live&&id===revision)busy.value=false;}}
watch(()=>JSON.stringify([props.date,user.token,user.userInfo?.id]),load,{immediate:true,flush:'sync'});
</script>
<template><view class="reference"><text class="copy">{{ t('个人近期参考') }}</text><text v-if="busy" class="copy">{{ t('正在核对个人参考…') }}</text><template v-else-if="data"><text v-if="data.status==='ready'" class="copy">{{ t('本晚 {current} ms，近期参考 {reference} ms，{difference}。', { current: data.currentValueMs, reference: data.referenceMs, difference: data.differencePercent===0?t('与参考一致'):data.differencePercent<0?t('低{percent}%', { percent: Math.abs(data.differencePercent) }):t('高{percent}%', { percent: Math.abs(data.differencePercent) }) }) }}</text><text v-else-if="data.status==='building'" class="copy">{{ t('个人参考建立中，已有 {nights}/14 晚有效记录；最近7天需至少3晚。', { nights: data.validNights }) }}</text><text v-else class="copy">{{ t('本晚 HRV 质量尚未确认，暂不参与比较。已有 {nights}/14 晚同口径有效记录。', { nights: data.validNights }) }}</text><text class="copy">{{ t('参考窗口：{start} 至 {end}，不含本晚。按有效夜间值中位数计算。', { start: data.windowStart, end: data.windowEnd }) }}</text><text v-if="data.trend7MedianMs!=null" class="copy">{{ t('最近7天中位数 {median} ms · {nights}晚有效记录', { median: data.trend7MedianMs, nights: data.trendValidNights }) }}</text><text class="copy">{{ t('规则：{ruleVersion}。单次差异不代表恢复分级，不影响睡眠评分。', { ruleVersion: data.ruleVersion }) }}</text></template><text v-if="error" class="copy" role="status">{{error}}</text><button v-if="error" :disabled="busy" @tap="load">{{ t('重新读取个人参考') }}</button></view></template>
<style scoped>.reference{padding:24rpx 0;border-top:1rpx solid #dce5ea}.copy{display:block;margin:16rpx 0;font-size:var(--v2-body-size,30rpx);line-height:1.8;color:#526b7c;overflow-wrap:anywhere}button{background:transparent;color:#225b83;min-height:44px;font-size:var(--v2-body-size,30rpx)}button::after{border:0}</style>
