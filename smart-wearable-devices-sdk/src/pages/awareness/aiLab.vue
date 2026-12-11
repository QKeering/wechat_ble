<script setup lang="ts">
import { useI18n } from '@/i18n';
const companionLogo = "/static/images/ai-health-agent-blue.png";
const { t } = useI18n();
import { computed, ref, watch, onMounted, onUnmounted } from 'vue';
import { onLoad, onShow, onUnload } from '@dcloudio/uni-app';
import { getAiLabStatus } from '@/common/api/aiLab';
import AiHealthAgentEntry from '@/pages/health/components/AiHealthAgentEntry.vue';

import { useUserStore } from '@/stores/user';
const props=defineProps<{approvedOnly?:boolean; v2?:boolean; textOnly?:boolean; introduction?:boolean}>();
const serviceIntroduction=()=>uni.navigateTo({url:'/pagesA/mines/aiService'});
const user=useUserStore();
const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);
let revision=0;
enum APPLY_STATUS {
  not_apply = -1,
  applying = 0,
  passed = 1,
  rejected = 2
}

const applyStatus = ref<APPLY_STATUS>(APPLY_STATUS.not_apply);
const jumpUrl = ref('');
const remark = ref('');
const isLoading = ref(false);
const isOpeningH5 = ref(false);
const isXiaoqingH5Url = (value: string) =>
  /^https:\/\/sh\.qkeering\.com\/(?:xiaoqin|xiaoqing|xiaoqing2|xiaoqing3)(?:\/|[?#]|$)/i.test(String(value || '').trim());
const openFullWebviewUrl = (value: string, needsXiaoqingTicket = false) => {
  const handoffId = `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  const storageKey = `qkeer:webview-handoff:${handoffId}`;
  const targetPage = '/pages/webview-custom/webview-custom';
  const ticketFlag = needsXiaoqingTicket ? '&xiaoqingTicket=1' : '';
  // Passing a complete URL through the mini-program route query is fragile:
  // some runtimes decode it before splitting `&`, which drops ticket params.
  // Hand off the short-lived URL through Storage and put only an opaque key in
  // the page route. The WebView page consumes and removes it immediately.
  try {
    // iOS WebView can invoke the asynchronous storage callback before the
    // value is visible to the newly opened page. A synchronous write plus a
    // read-back makes the handoff deterministic.
    uni.setStorageSync(storageKey, value);
    const storedValue = String(uni.getStorageSync(storageKey) || '').trim();
    if (storedValue !== value.trim()) throw new Error('WebView URL handoff verification failed');
    uni.navigateTo({ url: `${targetPage}?handoff=${encodeURIComponent(handoffId)}${ticketFlag}` });
  } catch (error) {
    console.warn('[AiLab] URL Storage 交接失败，使用路由参数降级', error);
    // Keep the authentication marker on the fallback route as well. Missing
    // this flag caused iOS to open Xiaoqing without requesting a ticket.
    uni.navigateTo({
      url: `${targetPage}?url=${encodeURIComponent(value)}${ticketFlag}`
    });
  }
};

const actionText = computed(() => {
  if (isLoading.value || isOpeningH5.value) return t('加载中');
  switch (applyStatus.value) {
    case APPLY_STATUS.applying:
      return t('审核中');
    case APPLY_STATUS.passed:
      return t('进入');
    case APPLY_STATUS.rejected:
      return t('重新申请');
    default:
      return t('申请体验');
  }
});

const openApprovedPage = async () => {
  const configuredUrl = jumpUrl.value.trim();
  if (!configuredUrl) {
    uni.showToast({ title: t('体验页面暂未配置，请稍后再试'), icon: 'none' });
    return;
  }

  if (isOpeningH5.value) return;
  const url = configuredUrl;
  if (url.startsWith('/pages/')) {
    uni.navigateTo({ url });
    return;
  }

  if (!/^https?:\/\//i.test(url) && url.includes('#')) {
    const route = url.substring(url.indexOf('#'));
    uni.navigateTo({
      url: `/pages/webview-custom/webview-custom?route=${encodeURIComponent(route)}`
    });
    return;
  }

  console.info('[AiLab] H5 地址已生成', {
    isXiaoqing: isXiaoqingH5Url(url),
    hasTicket: /[?&]ticket=/.test(url),
    hasSceneId: /[?&]sceneId=xiaoqing_today(?:&|#|$)/.test(url)
  });
  openFullWebviewUrl(url, isXiaoqingH5Url(configuredUrl));
};

const handleApplyClick = async () => {
  if (isLoading.value || isOpeningH5.value || applyStatus.value === APPLY_STATUS.applying) return;

  if (props.approvedOnly) {
    const valid=await fetchApplyStatus();
    if (!valid || applyStatus.value!==APPLY_STATUS.passed) return;
  }
  if (applyStatus.value === APPLY_STATUS.passed) {
    void openApprovedPage();
    return;
  }

  if (applyStatus.value === APPLY_STATUS.rejected && remark.value) {
    uni.showModal({
      title: t('申请未通过'),
      content: t('拒绝原因：{reason}', { reason: remark.value }),
      confirmText: t('重新申请'),
      success: ({ confirm }) => {
        if (confirm) uni.navigateTo({ url: '/pages/awareness/aiApply' });
      }
    });
    return;
  }

  uni.navigateTo({ url: '/pages/awareness/aiApply' });
};

const fetchApplyStatus = async () => {
  const generation=++revision, session=owner();
  applyStatus.value=APPLY_STATUS.not_apply;jumpUrl.value='';remark.value='';
  if(!user.token){isLoading.value=false;return false;}
  isLoading.value=true;
  try {
    const result:any=await getAiLabStatus({custom:{toast:false,catch:true}});
    if(generation!==revision||session!==owner())return false;
    if(result&&typeof result.status==='number'){
      applyStatus.value=result.status as APPLY_STATUS;jumpUrl.value=result.jumpUrl||'';remark.value=result.remark||'';return true;
    }
    return false;
  } catch { return false; }
  finally {if(generation===revision)isLoading.value=false;}
};
watch(owner,()=>{void fetchApplyStatus();},{flush:'sync'});
onMounted(()=>{uni.$on('refreshAiStatus',fetchApplyStatus);void fetchApplyStatus();});
onShow(()=>{void fetchApplyStatus();});
onUnmounted(()=>{revision++;uni.$off('refreshAiStatus',fetchApplyStatus);});
</script>

<template>
  <view
    v-if="!approvedOnly || (!isLoading && applyStatus === APPLY_STATUS.passed)"
    class="ai-lab-container"
    :class="{ disabled: isLoading || isOpeningH5 || applyStatus === APPLY_STATUS.applying }"
  >
    <button v-if="textOnly" class="v2-text-entry" @tap="handleApplyClick"><text>{{ t('录音不可用，改用文字') }}</text><uv-icon name="arrow-right" size="13" color="#225b83"/></button><view v-else-if="v2" class="v2-xiaoqing" role="button" :aria-label="t('与小轻聊聊')" @tap="handleApplyClick"><image :src="companionLogo" mode="aspectFit"/><view><text class="v2-xiaoqing__title">{{ t('小轻，陪你一起看') }}</text><text class="v2-xiaoqing__copy">{{ t('从你关心的事聊起') }}</text></view><text>›</text></view><AiHealthAgentEntry v-else @tap="handleApplyClick" />
    <view v-if="!v2" class="ai-lab-action" @tap.stop="handleApplyClick">
      <text>{{ actionText }}</text>
    </view>
    <!-- 审核要求：AI 输出的定位与医疗边界必须在 App 内可见。 -->
    <view class="ai-lab-disclaimer">
      <text>{{ t('AI 内容仅用于健康趋势参考，不构成医疗诊断或治疗建议；如有身体不适，请及时就医。') }}</text>
    </view>
  </view><button v-else-if="approvedOnly&&introduction&&!isLoading" class="v2-service-intro" @tap="serviceIntroduction">{{ t('了解小轻服务与申请 ›') }}</button>
</template>

<style lang="scss" scoped>
.ai-lab-container {
  position: relative;

  &.disabled {
    opacity: 0.82;
  }
}

.ai-lab-action {
  position: absolute;
  z-index: 3;
  top: 28rpx;
  left: 300rpx;
  min-width: 88rpx;
  height: 48rpx;
  padding: 0 18rpx;
  border-radius: 24rpx;
  background: rgba(255, 255, 255, 0.88);
  color: #2e70fc;
  font-size: 22rpx;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 6rpx 18rpx rgba(46, 112, 252, 0.1);
}
.ai-lab-disclaimer {
  padding: 16rpx 8rpx 0;
  color: #979797;
  font-size: 22rpx;
  line-height: 1.5;
  text-align: center;
}
</style>

<style scoped>.v2-xiaoqing{display:flex;align-items:center;gap:24rpx;padding:28rpx 24rpx;margin:28rpx 0;background:#e3eff5;border-radius:28rpx;color:#24485c;min-height:64px}.v2-xiaoqing image{width:100rpx;height:100rpx;flex-shrink:0}.v2-xiaoqing>view{flex:1;min-width:0}.v2-xiaoqing__title{display:block;font-size:var(--v2-body-size,30rpx);line-height:1.6}.v2-xiaoqing__copy{display:block;font-size:var(--v2-caption-size,25rpx);color:#586a7d;line-height:1.7;margin-top:8rpx}</style>

<style scoped>.v2-text-entry{display:flex;justify-content:space-between;align-items:center;gap:20rpx;flex-wrap:wrap;width:100%;min-height:100rpx;padding:26rpx 0;margin:0;border-radius:0;border-bottom:1rpx solid #dce5eb;background:transparent;color:#163348;text-align:left;font-size:var(--v2-body-size,32rpx);line-height:1.7}.v2-text-entry::after{border:0}</style>

<style scoped>.v2-service-intro{background:transparent;color:#225b83;border-radius:0;min-height:44px;padding:20rpx 0;margin:18rpx 0;text-align:left;font-size:var(--v2-caption-size,26rpx);line-height:1.8}.v2-service-intro::after{border:0}</style>
