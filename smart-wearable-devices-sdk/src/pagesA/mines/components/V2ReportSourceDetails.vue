<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref,watch} from 'vue';
import { useI18n } from '@/i18n';
import {sourceValue,sourceValidity,sourceTime} from './reportSource';
const { t } = useI18n();
const props=defineProps<{record:any;limits?:boolean}>();
const emit=defineEmits<{(event:'limits'):void;(event:'back'):void;(event:'carry'):void}>();
const expanded=ref(false),sourceOpen=ref(false),referenceOpen=ref(false),limitsExpanded=ref(false);
watch(()=>JSON.stringify([props.record?.id,props.record?.version]),()=>{expanded.value=false;sourceOpen.value=false;referenceOpen.value=false;limitsExpanded.value=false;},{flush:'sync'});
const metadata=[['unit','原报告单位'],['projectId','项目编号'],['sampleType','样本类型'],['assessor','判读机构或评估方'],['method','检测方法'],['methodVersion','方法版本'],['timezone','原报告时区'],['qualityNote','补充质量说明']];
</script>
<template><view><template v-if="limits"><text class="copy">{{ t('基础说明 · 无需开通小轻') }}</text><text class="heading">{{ t('先看结果说了什么，') }}<br/>{{ t('再看它还不能说明什么。') }}</text><text class="copy">{{ t('本份资料由用户提供，来源与有效性需核对。保留原始结果、单位和参考依据，不据此自动判断正常、异常或诊断。') }}</text><view class="row"><text>{{ t('报告项目') }}</text><text>{{sourceValue(record?.declared?.projectName)}}</text></view><view class="row"><text>{{ t('原报告参考依据') }}</text><text>{{sourceValue(record?.declared?.referenceSource)}}</text></view><button :aria-expanded="limitsExpanded" @tap="limitsExpanded=!limitsExpanded">{{ t('与戒指记录如何放在一起？') }} {{limitsExpanded?'⌃':'⌄'}}</button><text v-if="limitsExpanded" class="copy">{{ t('与戒指记录一起查看时，检测项目、采样时间、统计时段及本人感受分别核对；同时变化不代表因果，不能据此推导生物年龄。') }}</text><button class="primary" @tap="emit('back')">{{ t('返回本次报告 →') }}</button><button v-if="record&&!record.withdrawn&&record.validity!=='withdrawn'" @tap="emit('carry')">{{ t('了解带报告问小轻 ›') }}</button><text v-else class="copy">{{ t('该报告当前不可带入，请返回报告核对资料状态。') }}</text></template><template v-else>
 <text class="heading">{{ t('结果、来源与依据，') }}<br/>{{ t('清楚地放在一起。') }}</text><text class="project">{{sourceValue(record?.declared?.projectName)}}</text>
 <text class="copy">{{sourceValidity(record)}}{{ t(' · 资料第{version}版', { version: record?.version ?? t('未确认') }) }}</text>

 <view class="report-result"><text class="copy">{{ t('原报告录入结果') }}</text><view class="report-result-value"><text>{{record?.declared?.result==null||record?.declared?.result===''?'—':sourceValue(record?.declared?.result)}}</text><text class="result-unit">{{sourceValue(record?.declared?.unit)}}</text></view></view><button :aria-expanded="expanded" @tap="expanded=!expanded">{{ t('检测项目与单位') }} {{expanded?'⌃':'⌄'}}</button><view v-if="expanded"><view v-for="[key,label] in metadata" :key="key" class="row"><text>{{ t(label) }}</text><text>{{sourceValue(record?.declared?.[key])}}</text></view></view><button class="metadata-toggle" :aria-expanded="referenceOpen" @tap="referenceOpen=!referenceOpen">{{ t('参考依据') }} {{referenceOpen?'⌃':'⌄'}}</button><text v-if="referenceOpen" class="copy">{{sourceValue(record?.declared?.referenceSource)}}</text>
 <button :aria-expanded="sourceOpen" @tap="sourceOpen=!sourceOpen">{{ t('检测时间与结果来源') }} {{sourceOpen?'⌃':'⌄'}}</button><view v-if="sourceOpen"> <view class="identity"><text class="copy">{{ t('记录ID：{id}', { id: sourceValue(record?.id) }) }}</text><text class="copy">{{ t('采样或检测时间：{time}', { time: sourceTime(record) }) }}</text><text class="copy">{{ t('来源：{source}', { source: sourceValue(record?.declared?.sourceName) }) }}</text><text class="copy">{{ t('质量标记：{quality}', { quality: record?.quality==='user_declared_not_verified'?t('用户提供，未经核验'):t('质量信息待确认') }) }}</text></view></view>

 <text class="copy">{{ t('保留原结果与单位，不自动判断正常、异常或推导生物年龄。保存、选择本次资料与对外分享分别确认。') }}</text>
<button class="primary" @tap="emit('limits')">{{ t('查看报告会说明什么 →') }}</button></template></view></template>
<style scoped>
.heading{font-weight:400;display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;margin:32rpx 0;color:#163348}.project{display:block;font-size:var(--v2-body-size,32rpx);font-weight:400;line-height:1.8}.copy{display:block;font-size:var(--v2-caption-size,26rpx);line-height:1.8;color:#526b7c;margin:24rpx 0;overflow-wrap:anywhere}.identity{padding:4rpx 28rpx;background:rgba(255,255,255,.78);border-radius:28rpx}.row{display:flex;flex-wrap:wrap;justify-content:space-between;gap:20rpx;font-size:var(--v2-body-size,32rpx);line-height:1.8;padding:24rpx 0;border-bottom:1rpx solid #dce5eb;overflow-wrap:anywhere}.row text:last-child{color:#526b7c}button{background:transparent;color:#225b83;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;padding:20rpx 0;margin:24rpx 0;text-align:left}button::after{border:0}
.primary{width:100%;padding:26rpx;border-radius:24rpx;background:#d5e7f3;text-align:center;white-space:normal;height:auto}</style>

<style scoped>.report-result{margin:48rpx 0}.report-result-value{display:flex;align-items:baseline;flex-wrap:wrap;gap:16rpx;font-size:calc(80rpx * var(--v2-text-scale,1));line-height:1.4;color:#526b7c;overflow-wrap:anywhere}.report-result-value .result-unit{font-size:var(--v2-caption-size,26rpx);line-height:1.8}.metadata-toggle{width:100%;border-bottom:1rpx solid #dce5eb;white-space:normal}</style>
