<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref} from 'vue';
import { useI18n } from '@/i18n';
import {onLoad} from '@dcloudio/uni-app';
import V13Body from '@/appearance/V13Body.vue';
import V13Header from '@/appearance/V13Header.vue';
import {validDiaryDate} from '@/appearance/diaryDate';
import {localDate} from '@/appearance/useBodyRecords';
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const { t } = useI18n();
const {displayStyle,motionClass}=useDisplayPreferences();
const date=ref(''),error=ref(''),noOrigin=ref(false),openingPlans=ref(false);
function back(){if(getCurrentPages().length<=1){noOrigin.value=true;error.value=t('当前没有可返回的原反馈页面，请到计划与回顾选择原计划');return;}uni.navigateBack({fail:()=>{error.value=t('暂未返回原反馈，请重试；没有提交或修改反馈');}});}
function openPlans(){if(openingPlans.value)return;openingPlans.value=true;uni.navigateTo({url:'/pagesA/mines/v2Center?section=plans&review=1',fail:()=>{error.value=t('计划与回顾暂未打开，请重试；没有提交或修改反馈');},complete:()=>{openingPlans.value=false;}});}
onLoad(query=>{if(validDiaryDate(query?.date,localDate()))date.value=String(query?.date);else error.value=t('记录日期待核对，请返回原反馈');});
</script>
<template><view :style="displayStyle" :class="motionClass"><view v-if="error" role="alert" class="return-error"><V13Header v-if="!date" :title="t('身体记录')" back :back-action="back"/><text>{{error}}</text><button v-if="noOrigin" :disabled="openingPlans" @tap="openPlans">{{ t('打开计划与回顾') }}</button><button v-else @tap="back">{{ t('返回原反馈') }}</button></view><V13Body v-if="date" :initial-date="date" :return-to-feedback="back" record-context/></view></template>
<style scoped>.return-error{padding:24rpx 46rpx;color:#163348;background:#edf5f8;font-size:var(--v2-body-size,32rpx);line-height:1.8}.return-error button{background:#d5e7f3;color:#225b83;min-height:44px;font-size:inherit;white-space:normal}</style>
