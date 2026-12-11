<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import {ref,watch,onBeforeUnmount} from 'vue';
import {useI18n} from '@/i18n';
import {useUserStore} from '@/stores/user';
const {t}=useI18n();
const props=defineProps<{day:string;revision?:string}>(),user=useUserStore(),text=ref(''),loading=ref(false),hasConclusion=ref(false);let generation=0;
watch(()=>[props.day,props.revision,user.token],async()=>{
 const g=++generation,token=user.token,owner=user.userInfo?.id; text.value='';loading.value=false;hasConclusion.value=false;
 if(!props.day||!token)return;
 loading.value=true;
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 try{
  const value:any=await new Promise((resolve,reject)=>uni.request({url:base+'/app/data/sleep/insight/analyze?day='+encodeURIComponent(props.day),method:'POST',timeout:65000,header:{Authorization:token,token},success:r=>{const result=r.data as any;if(r.statusCode===200&&result?.code===200)resolve(result.data);else reject(new Error(typeof result?.detail==='string'?result.detail:result?.msg||t('睡眠结论暂不可用')));},fail:()=>reject(new Error(t('睡眠结论暂未加载，请稍后重新进入查看')))}));
  if(g===generation&&user.token===token&&user.userInfo?.id===owner){text.value=String(value.text||'').trim();hasConclusion.value=!!text.value;}
 }catch(e:any){if(g===generation)text.value=e.message||t('睡眠结论暂不可用');}
 finally{if(g===generation)loading.value=false;}
},{immediate:true});
onBeforeUnmount(()=>generation++);
</script>
<template><view class="conclusion"><view v-if="hasConclusion&&!loading" class="gentle-face" aria-hidden="true"><view class="face-eye left-eye"/><view class="face-eye right-eye"/><view class="face-smile"/></view><text class="conclusion-text">{{loading?t('正在结合近7天记录生成睡眠结论…'):text||t('暂无足够记录生成睡眠结论')}}</text></view></template>
<style scoped>.conclusion{margin-top:26rpx;padding:24rpx 26rpx;background:#f4f7fc;border-radius:18rpx;color:#52677c;font-size:27rpx;line-height:1.85;text-align:left;white-space:pre-wrap;word-break:break-word}</style>
<style scoped>
.conclusion{display:flex;align-items:flex-start;gap:16rpx}.conclusion-text{flex:1;min-width:0}
.gentle-face{position:relative;flex-shrink:0;width:42rpx;height:42rpx;margin-top:5rpx;border-radius:50%;background:#fff0ce;border:2rpx solid #ead5a3;box-sizing:border-box}
.face-eye{position:absolute;top:12rpx;width:4rpx;height:5rpx;border-radius:50%;background:#9c7840}.left-eye{left:10rpx}.right-eye{right:10rpx}
.face-smile{position:absolute;left:11rpx;top:20rpx;width:16rpx;height:8rpx;border:2rpx solid #9c7840;border-top:0;border-radius:0 0 16rpx 16rpx;box-sizing:border-box}
</style>
