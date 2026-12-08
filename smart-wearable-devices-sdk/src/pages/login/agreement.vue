<script setup>
import { ref } from 'vue';
import { onLoad, onUnload } from '@dcloudio/uni-app';
import { privacyPolicy, userAgreement } from '@/common/api/login';
import { getApiBase } from '@/utils/apiBase';
import { useI18n, usePageTitle } from '@/i18n';
import { useAppearancePage } from '@/appearance/useAppearance';
import { useDisplayPreferences } from '@/appearance/displayPreferences';
const { t } = useI18n();
const {isV13}=useAppearancePage(),{displayStyle}=useDisplayPreferences();
const content=ref(''),loading=ref(false),error=ref('');
let type='user',revision=0;
usePageTitle(() => t(type === 'privacy' ? '隐私政策' : '用户协议'));
async function load(){
 const id=++revision;loading.value=true;error.value='';content.value='';
 try{
  const result=await (type==='privacy'?privacyPolicy:userAgreement)({}, {custom:{auth:false}});
  if(id!==revision)return;
  if(typeof result?.value!=='string'||!result.value.trim())throw Error('empty');
  content.value=result.value;
 }catch{if(id===revision)error.value='协议暂未加载成功，请重试后再阅读';}
 finally{if(id===revision)loading.value=false;}
}
onLoad(q=>{type=q?.type==='privacy'?'privacy':'user';void load();});
onUnload(()=>{revision++;});
// Policy bodies may contain links (e.g. /app/account-deletion) and mailto
// contacts. uv-parse does not navigate them on its own, so hand them to the
// system browser / mail client.
function handleLinkTap(detail){
 const href=String(detail?.href||'').trim();
 if(!href)return;
 const isMailto=/^mailto:/i.test(href);
 const base=getApiBase();
 const absolute=isMailto||/^https?:\/\//i.test(href)?href:`${base}${href.startsWith('/')?'':'/'}${href}`;
 if(!isMailto&&!/^https:\/\//i.test(absolute))return;
 // #ifdef APP-PLUS
 plus.runtime.openURL(absolute);
 // #endif
 // #ifdef H5
 window.open(absolute,'_blank');
 // #endif
}
</script>
<template>
 <view class="agreement-page" :class="{'v2-agreement':isV13}" :style="isV13?displayStyle:{}">
  <view class="agreement-content">
   <text v-if="loading||error" class="status" role="status">{{loading ? t('正在读取协议…') : t(error)}}</text>
   <button v-if="error" :disabled="loading" @tap="load">{{ t('重新读取协议') }}</button>
   <uv-parse v-if="content" :content="content" @linktap="handleLinkTap"/>
  </view>
 </view>
</template>
<style scoped>
.agreement-content{padding:30rpx}.v2-agreement{min-height:100vh;background:linear-gradient(160deg,#e0edf4,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}
.v2-agreement .agreement-content{padding:32rpx 46rpx;font-size:var(--v2-body-size,30rpx);line-height:1.85;overflow-wrap:anywhere}
.status{display:block;font-size:var(--v2-caption-size,27rpx);line-height:1.8;color:#526b7c;margin:24rpx 0}
button{background:#d5e7f3;border-radius:24rpx;color:#225b83;font-size:var(--v2-body-size,30rpx);min-height:44px;line-height:1.7;padding:24rpx}button::after{border:0}
</style>
