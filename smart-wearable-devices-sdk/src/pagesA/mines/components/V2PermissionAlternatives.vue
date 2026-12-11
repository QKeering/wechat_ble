<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import AiLab from '@/pages/awareness/aiLab.vue';
import { useI18n } from '@/i18n';
const { t } = useI18n();
const go=(url:string)=>uni.navigateTo({url});
function returnToTask(){const fallback=()=>uni.switchTab({url:'/pages/health/health'});try{if(getCurrentPages().length<=1){fallback();return;}uni.navigateBack({fail:fallback});}catch{fallback();}}
const records=()=>uni.switchTab({url:'/pages/health/health'});
</script>
<template><view><text class="heading">{{ t('不开放这个权限，') }}<br/>{{ t('仍有其他路径。') }}</text>
<AiLab approved-only v2 text-only/>
<button class="row" @tap="go('/pagesA/mines/v2Center?section=detectionGuide')"><text>{{ t('相机不可用，先看检测说明') }}</text><uv-icon name="arrow-right" size="13" color="#225b83"/></button>
<button class="row" @tap="records"><text>{{ t('蓝牙不可用，先看历史') }}</text><uv-icon name="arrow-right" size="13" color="#225b83"/></button>
<button class="primary" @tap="go('/pagesA/mines/v2Center?section=privacy')">{{ t('回到隐私与权限 →') }}</button>
<button class="return-task" @tap="returnToTask">{{ t('返回刚才的任务 ›') }}</button><text class="copy">{{ t('权限按任务需要申请，不反复打扰。小轻文字交流按申请资格开放；尚未开放时仍可查看已有记录和检测说明。') }}</text>
</view></template>
<style scoped>.heading{display:block;font-size:var(--v2-heading-size,44rpx);font-weight:400;line-height:1.6;margin:32rpx 0 64rpx;color:#163348}.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.8;margin:28rpx 0}button{background:transparent;color:#163348;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;padding:26rpx 0;margin:0;text-align:left}button::after{border:0}.row{display:flex;justify-content:space-between;align-items:center;gap:20rpx;flex-wrap:wrap;min-height:100rpx;box-sizing:border-box;border-bottom:1rpx solid #dce5eb}.row text{min-width:0;overflow-wrap:anywhere}.primary{height:auto;white-space:normal;background:#d5e7f3;border-radius:26rpx;padding:24rpx;text-align:center;margin:48rpx 0 36rpx}</style>
