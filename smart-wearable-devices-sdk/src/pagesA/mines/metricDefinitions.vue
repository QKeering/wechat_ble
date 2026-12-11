<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref,nextTick} from 'vue';
import { useI18n } from '@/i18n';
import {onLoad,onReady} from '@dcloudio/uni-app';
import V13Header from '@/appearance/V13Header.vue';
import {useDisplayPreferences} from '@/appearance/displayPreferences';
import {validDiaryDate} from '@/appearance/diaryDate';
import {localDate} from '@/appearance/useBodyRecords';
const { t } = useI18n();
const {displayStyle,motionClass}=useDisplayPreferences(),date=ref(''),focus=ref('sleep'),message=ref(''),expanded=ref<string[]>(['sleep']);
const sections=[
 {id:'sleep',title:'睡眠时长与记录区间',definition:'睡眠时长是设备估计的累计睡着时间。记录开始到结束的区间，不等于全部睡着，也不直接代表睡眠质量。',boundary:'没有明确的分段起止时，不补画清醒时刻，也不添加未提供的深浅睡或REM。'},
 {id:'awake',title:'清醒次数与时长',definition:'次数对应设备已记录的清醒事件；时长对应已记录清醒片段的累计。两者不是同一个指标。',boundary:'未记录不等于实际没有清醒；缺失区间不计为清醒。没有可用记录时保持空白。'},
 {id:'heart',title:'心率的时间口径',definition:'当日平均、睡眠期间平均、最低心率和静息心率是不同口径，需按指标名称及覆盖时间分别查看。',boundary:'日均值不能替代夜间平均或最低值。不同口径不直接作个人高低比较。'},
 {id:'hrv',title:'HRV',definition:'HRV描述相邻心跳间隔的变化。比较时需核对采样条件、统计方式及个人参考。',boundary:'估算值与睡眠期间实测分别标明；单次变化不能直接解释为疾病、恢复等级或激素状态。'},
 {id:'temperature',title:'皮肤温度',definition:'戒指记录的是皮肤温度，不等同于核心体温或基础体温；日均与睡眠期间平均需分别查看。',boundary:'缺少同条件的个人参考时，不补造温度差，也不依据单晚数据推断身体阶段。'},
 {id:'score',title:'评分、自定目标与个人参考',definition:'总评分、各项指标和评分贡献需要分别核对。自定目标是你选择的安排，不是个人历史基线。',boundary:'没有返回评分贡献时，不从时长差异推算扣分。个人参考不足时，不补造历史中位数或改善幅度。'},
 {id:'activity',title:'活动累计',definition:'步数和活动时长按所选日期已记录的内容累计；当天数据可能尚未覆盖完整全天。',boundary:'没有反馈不等于计划未执行；记录与感受同时变化，也不直接说明因果。'}
];
onLoad(query=>{const day=String(query?.date||query?.selectedDate||'');if(validDiaryDate(day,localDate()))date.value=day;const key=String(query?.metric||'sleep');if(sections.some(item=>item.id===key))focus.value=key;expanded.value=[focus.value];});
const back=()=>{message.value='';uni.navigateBack({fail:()=>{try{if(date.value)uni.setStorageSync('qkeer:v2-body-date',date.value);uni.switchTab({url:'/pages/health/health',fail:()=>{message.value=t('暂未返回，原日期保留，请重试');}});}catch{message.value=t('原日期暂未保存，请重试返回');}}});};
const toggle=(id:string)=>{expanded.value=expanded.value.includes(id)?expanded.value.filter(value=>value!==id):[...expanded.value,id];};
const jump=async(id:string)=>{if(!expanded.value.includes(id))expanded.value=[...expanded.value,id];await nextTick();uni.pageScrollTo({selector:`#definition-${id}`,duration:0});};
onReady(()=>{if(focus.value!=='sleep')jump(focus.value);});
</script>
<template><view :style="displayStyle" :class="motionClass" class="page"><V13Header :title="t('指标怎么理解')" back :back-action="back"/><view class="content"><text class="caption">{{date?date+' · ':''}}{{ t('定义说明 · 与个人评估分开') }}</text><text class="heading">{{ t('先知道记录是什么，') }}<br/>{{ t('再看它能说明什么。') }}</text>
<view class="links"><button v-for="item in sections" :key="item.id" @tap="jump(item.id)">{{ t(item.title) }}</button></view>
<view v-for="item in sections" :id="`definition-${item.id}`" :key="item.id" class="section"><button class="section-toggle" :aria-expanded="expanded.includes(item.id)" @tap="toggle(item.id)">{{ t(item.title) }} {{expanded.includes(item.id)?"⌃":"⌄"}}</button><view v-if="expanded.includes(item.id)"><text class="section-title">{{ t('定义') }}</text><text class="copy">{{ t(item.definition) }}</text><text class="section-title">{{ t('一般知识与限制') }}</text><text class="caption">{{ t(item.boundary) }}</text><text class="caption">{{ t('本次数值、来源与质量请返回所选记录核对。本页不自动读取或推算个人参考。') }}</text></view></view>
<text class="heading">{{ t('来源与个人参考') }}</text><text class="copy">{{ t('设备记录、本人自述与专业报告分别保留来源和时间。一般知识帮助理解定义，不能代替你的个人参考或专业判断。') }}</text><text class="caption">{{ t('未提供的指标、质量标记和参考值保持未知。可返回原记录继续核对。') }}</text>
<text v-if="message" class="caption" role="status">{{message}}</text><button class="return-task" @tap="back">{{ t('返回刚才的记录 →') }}</button></view></view></template>
<style scoped>.page{min-height:100vh;background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}.content{padding:36rpx 46rpx 80rpx}.heading{display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;margin:36rpx 0}.caption{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.8;margin:24rpx 0}.copy{display:block;font-size:var(--v2-body-size,32rpx);line-height:1.8;margin:24rpx 0}.section{padding:32rpx 0;border-bottom:1rpx solid #dbe6ed;scroll-margin-top:24rpx;overflow-wrap:anywhere}.section-title{display:block;font-size:var(--v2-body-size,32rpx);font-weight:600;line-height:1.7}.links{display:flex;flex-wrap:wrap;gap:16rpx}.links button{margin:0;min-height:44px;font-size:var(--v2-caption-size,26rpx);line-height:1.8;padding:14rpx 20rpx;color:#225b83;background:#e7f1f6;border-radius:20rpx;white-space:normal}.links button::after{border:0}.section-toggle,.return-task{background:transparent;color:#225b83;white-space:normal;text-align:left;font-size:var(--v2-body-size,32rpx);line-height:1.7;padding:18rpx 0;margin:0;min-height:44px}.section-toggle::after,.return-task::after{border:0}.return-task{margin-top:32rpx}</style>
