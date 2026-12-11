<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref} from 'vue';
import { useI18n } from '@/i18n';
import { METABOLIC_OBSERVATION_ENABLED } from '@/features/health';
const { t } = useI18n();
const expanded=ref(false),referenceOpen=ref(false);
const requirements=[['评估方法','明确具体方法，不把不同算法的年龄数字当作同一能力。'],['输入样本','核对实际使用血检、PPG或其他资料，记录采样时间与质量。'],['适用人群','核对方法的适用范围，不能直接外推到所有人群。'],['验证依据','研究估计、来源待核验和本产品已验证结果分别说明。'],['方法与处理版本','保留模型、设备与处理版本，版本不同不直接拼接改善趋势。'],['不确定性','说明资料缺项、质量限制和结果的可解释边界。']];
const go=(url:string)=>uni.navigateTo({url});
const body=()=>uni.switchTab({url:'/pages/health/health'});
function returnToReports(){
 const open=()=>go('/pagesA/mines/v2Center?section=reports');
 try{
  const pages=getCurrentPages(),previous=pages[pages.length-2] as {route?:string;options?:{section?:string}}|undefined;
  if(previous?.route==='pagesA/mines/v2Center'&&previous.options?.section==='reports'){uni.navigateBack({fail:open});return;}
 }catch{open();return;}
 open();
}
</script>
<template><view><text class="heading">{{ t('关于生物年龄，') }}<br/>{{ t('先看依据与适用范围。') }}</text><view class="section"><text class="copy">{{ t('戒指日常数据、单项试纸结果与生物年龄评估是不同能力，不直接等同。PPG血管年龄也不等于血检PhenoAge或全身生物年龄。') }}</text></view><text class="copy">{{ t('理解年龄结果前，先核对评估方法、输入样本、适用人群、验证依据、版本与不确定性，再决定如何使用。') }}</text><text class="copy">{{ t('本页不生成或推算年龄、排名及“逆龄”变化。用户录入且来源待核验的报告，不自动成为已验证结论。') }}</text><button class="primary" @tap="returnToReports">{{ t('返回报告与记录 →') }}</button><button @tap="body">{{ t('先看今天能理解的资料 ›') }}</button><button :aria-expanded="expanded" @tap="expanded=!expanded">{{ t('结果先核对哪些依据？') }} {{expanded?'⌃':'⌄'}}</button><view v-if="expanded"><view v-for="item in requirements" :key="item[0]" class="row"><text>{{ t(item[0]) }}</text><text class="copy">{{ t(item[1]) }}</text></view></view><button v-if="METABOLIC_OBSERVATION_ENABLED" :aria-expanded="referenceOpen" @tap="referenceOpen=!referenceOpen">{{ t('现有参考项目与用途') }} {{referenceOpen?'⌃':'⌄'}}</button><view v-if="METABOLIC_OBSERVATION_ENABLED && referenceOpen"><button @tap="go('/pagesA/healths/metabolic/index')">{{ t('查看现有PPG与代谢参考项目 ›') }}</button><text class="copy">{{ t('现有参考项目按其实际返回的方法与来源标记分别展示，不与化验实测或已验证生物年龄混用。') }}</text></view></view></template>
<style scoped>.heading{font-weight:400;display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;margin:32rpx 0}.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.8;margin:24rpx 0}.section{padding:12rpx 24rpx;background:rgba(255,255,255,.78);border-radius:24rpx}.row{padding:20rpx 0;border-bottom:1rpx solid #dce5eb;font-size:var(--v2-body-size,32rpx);line-height:1.8;overflow-wrap:anywhere}button{height:auto;white-space:normal;overflow-wrap:anywhere;max-width:100%;box-sizing:border-box;background:transparent;color:#225b83;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;margin:24rpx 0;text-align:left}button::after{border:0}.primary{background:#d5e7f3;padding:26rpx;border-radius:24rpx;text-align:center}</style>
