<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { ref, watch, onUnmounted } from 'vue';
import { useI18n } from '@/i18n';
import { validDiaryDate } from '@/appearance/diaryDate';
import { localDate } from '@/appearance/useBodyRecords';
import { onShow } from '@dcloudio/uni-app';
import { getAiLabStatus } from '@/common/api/aiLab';
import { useUserStore } from '@/stores/user';

const props=defineProps<{reflection?:boolean;appearance?:boolean;reportId?:string;compact?:boolean;scopeOnly?:boolean;diaryDate?:string}>();
const { t } = useI18n();
const user = useUserStore();
const busy = ref(false), message = ref(''),accessApproved=ref(false);
let accessRevision=0;
let revision = 0;
const owner = () => JSON.stringify([user.userInfo?.id, user.token]);
watch(() => JSON.stringify([owner(),props.reportId,props.appearance,props.diaryDate,props.reflection]), () => { revision++; busy.value = false; message.value = '';accessApproved.value=false;void checkAccess(); }, { flush: 'sync' });
onShow(() => { revision++; busy.value = false; message.value = '';void checkAccess(); });
onUnmounted(() => { revision++;accessRevision++;accessApproved.value=false; });
const serviceStatus = () => uni.navigateTo({ url: '/pagesA/mines/aiService' });

async function checkAccess(){
 const id=++accessRevision,session=owner(),context=JSON.stringify([props.reportId,props.appearance,props.diaryDate,props.reflection]);accessApproved.value=false;
 if(!user.token)return;
 try{
  const status:any=await getAiLabStatus({custom:{toast:false,catch:true}});
  if(id===accessRevision&&session===owner()&&context===JSON.stringify([props.reportId,props.appearance,props.diaryDate,props.reflection]))accessApproved.value=status?.status===1;
 }catch{/* Unknown eligibility keeps companion management entries hidden. */}
}

async function open(view: 'scope' | 'memory' | 'display' | 'reflection') {
  if (busy.value) return;
  if (!user.token) { message.value = t('请先登录，再管理自己的小轻资料'); return; }
  const id = ++revision, session = owner(), reportId=props.reportId, appearance=props.appearance,diaryDate=props.diaryDate,reflection=props.reflection;
  busy.value = true; message.value = '';let statusChecked=false;
  try {
    const status: any = await getAiLabStatus({ custom: { toast: false, catch: true } });
    if (id !== revision || session !== owner() || reportId!==props.reportId || appearance!==props.appearance || diaryDate!==props.diaryDate || reflection!==props.reflection) return;
    if (status?.status !== 1) { accessApproved.value=false;message.value = t('当前账号尚未开放小轻服务，可先查看申请状态'); return; }
    statusChecked=true;
    const configured = String(status.jumpUrl || '').trim();
    if (!/^https:\/\/sh\.qkeering\.com\/xiaoqing3(?:\/|[?#]|$)/i.test(configured)) {
      message.value = t('小轻 V3 管理入口尚未配置，现有小轻版本保持不变'); return;
    }
    const hashAt = configured.indexOf('#');
    const base = hashAt < 0 ? configured : configured.slice(0, hashAt);
    const hash = hashAt < 0 ? '' : configured.slice(hashAt);
    // A fresh single-use ticket is obtained by the WebView page, never here.
    const queryAt = base.indexOf('?');
    const path = queryAt < 0 ? base : base.slice(0, queryAt);
    const params = (queryAt < 0 ? '' : base.slice(queryAt + 1)).split('&').filter(Boolean)
      .filter(param => decodeURIComponent(param.split('=', 1)[0]).toLowerCase() !== 'v3view');
    if(reportId&&!/^[0-9a-f]{32}$/.test(reportId))throw Error(t('报告标识无效，请重新读取'));
    if(diaryDate&&!validDiaryDate(diaryDate,localDate()))throw Error(t('日记日期无效，请重新核对'));
    const clean=params.filter(param=>!['v3report','v3date'].includes(decodeURIComponent(param.split('=',1)[0]).toLowerCase()));
    const target = `${path}?${[...clean, `v3View=${view}`,...(reportId&&view==='scope'?[`v3Report=${reportId}`]:[]),...(diaryDate&&view==='scope'?[`v3Date=${diaryDate}`]:[])].join('&')}${hash}`;
    const handoff = `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    const key = `qkeer:webview-handoff:${handoff}`;
    uni.setStorageSync(key, target);
    if (uni.getStorageSync(key) !== target) throw Error(t('入口暂不可用，请重试'));
    await new Promise<void>((resolve, reject) => uni.navigateTo({
      url: `/pages/webview-custom/webview-custom?handoff=${handoff}&xiaoqingTicket=1`,
      success: () => resolve(), fail: () => { uni.removeStorageSync(key); reject(Error(t('页面打开失败，请重试'))); }
    }));
  } catch (error) {
    if (id === revision && session === owner()){if(!statusChecked)accessApproved.value=false;message.value = error instanceof Error ? error.message : t('状态读取失败，请重试');}
  } finally { if (id === revision) busy.value = false; }
}
</script>

<template>
  <view v-if="accessApproved" class="management" :class="{compact}">
    <button v-if="reflection" :disabled="busy" @tap="open('reflection')">{{ t('如果困扰持续，整理这段感受 ›') }}</button><button v-else-if="diaryDate" :disabled="busy" @tap="open('scope')">{{ t('核对本次日记与资料范围 ›') }}</button><button v-else-if="reportId" :disabled="busy" @tap="open('scope')">{{ t('带这份报告核对本次范围 ›') }}</button>
    <button v-else-if="appearance" :disabled="busy" @tap="open('display')">{{ t('小轻形象 · 精灵、现代与古典 ›') }}</button>
    <template v-else><button :disabled="busy" @tap="open('scope')"><text>{{compact?t('本次资料范围'):t('本次 AI 资料范围')}}</text><uv-icon v-if="compact" name="arrow-right" size="13" color="#225b83"/><text v-else> ›</text></button>
    <button v-if="!scopeOnly" :disabled="busy" @tap="open('memory')"><text>{{ t('长期记忆与纠正') }}</text><uv-icon v-if="compact" name="arrow-right" size="13" color="#225b83"/><text v-else> ›</text></button></template>
    <text v-if="busy || message" class="status" role="status">{{ busy ? t('正在核对账号与服务入口…') : message }}</text>
    <button v-if="message" @tap="serviceStatus">{{ t('查看小轻服务状态 ›') }}</button>
  </view>
</template>

<style scoped>
button{background:transparent;color:#225b83;font-size:var(--v2-body-size,28rpx);line-height:1.7;min-height:44px;margin:24rpx 0;text-align:left}
button::after{border:0}button[disabled]{opacity:.55}
.status{display:block;color:#526b7c;font-size:var(--v2-caption-size,27rpx);line-height:1.8;margin:24rpx 0;overflow-wrap:anywhere}
.compact button{display:flex;justify-content:space-between;align-items:center;gap:20rpx;flex-wrap:wrap;min-height:100rpx;margin:0;padding:26rpx 0;border-bottom:1rpx solid #dce5eb;font-size:var(--v2-body-size,32rpx);color:#163348;box-sizing:border-box}.compact button text{min-width:0;overflow-wrap:anywhere}
</style>
