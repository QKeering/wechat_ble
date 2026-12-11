<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref,computed,watch,onUnmounted} from 'vue';
import { useI18n } from '@/i18n';
import {onShow,onLoad} from '@dcloudio/uni-app';
import V13Header from '@/appearance/V13Header.vue';
import {useDisplayPreferences} from '@/appearance/displayPreferences';
import {planRequest,type SmallPlan} from '@/api/smallPlans';
import {weekWindowMatches,knownWeekSleep} from '@/appearance/weekWindow';
import {useUserStore} from '@/stores/user';
import {validCalendarDate} from './components/historyCalendar';
import {durationParts,duration,count,execution,rows,weeklyDetails,knownFeedbackCounts} from './components/weekReviewFormat';
const { t } = useI18n();
const {displayStyle,motionClass}=useDisplayPreferences(),user=useUserStore();
const data=ref<any>(null),plans=ref<SmallPlan[]>([]),busy=ref(false),error=ref('');
const todayBeijing=()=>new Date(Date.now()+8*60*60*1000).toISOString().slice(0,10);
const weekEnd=ref(todayBeijing());
let generation=0,live=true;
const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);
const feedbackRows=computed(()=>weeklyDetails(data.value,'feedback')),diaryRows=computed(()=>weeklyDetails(data.value,'diary'));
const average=computed(()=>durationParts(data.value?.sleep?.averageMinutes));
async function load(){
 if(busy.value)return;const request=++generation,session=owner(),end=weekEnd.value;busy.value=true;error.value='';
 try{const results=await Promise.allSettled([planRequest('/review?endDate='+encodeURIComponent(end)),planRequest()]);if(!live||request!==generation||session!==owner())return;
  if(results[0].status==='fulfilled'){if(!weekWindowMatches(results[0].value,end))error.value=t('返回周范围不一致或时区未确认，请核对后重试');else{const value=results[0].value;if(value.sleep!=null&&!knownWeekSleep(value.sleep,value.windowStart,value.windowEnd)){data.value={...value,sleep:null};error.value=t('睡眠逐晚记录与统计未核对一致，暂不显示睡眠统计；其他记录保留');}else data.value=value;}}else error.value=results[0].reason?.message||t('本周回顾读取失败');
  if(results[1].status==='fulfilled'){const list=results[1].value?.items;if(Array.isArray(list)&&list.every((p:any)=>p&&typeof p.id==='string'&&/^[0-9a-f]{32}$/.test(p.id)&&typeof p.title==='string'&&p.title.trim()&&Number.isInteger(p.version)&&p.version>0))plans.value=list;else{plans.value=[];error.value=[error.value,t('计划名称与版本暂未确认，反馈仍可查看')].filter(Boolean).join('；');}} 
 }finally{if(live&&request===generation)busy.value=false;}
}
watch(owner,()=>{generation++;weekEnd.value=todayBeijing();data.value=null;plans.value=[];busy.value=false;void load();},{immediate:true,flush:'sync'});
function selectWeek(value:string){if(busy.value||!validCalendarDate(value)||value>todayBeijing())return;weekEnd.value=value;data.value=null;void load();}
onLoad(query=>{const end=String(query?.endDate||'');if(validCalendarDate(end)&&end<=todayBeijing()){generation++;busy.value=false;weekEnd.value=end;data.value=null;void load();}});
onShow(()=>{if(!busy.value)void load();});onUnmounted(()=>{live=false;generation++;});
const openNight=(date:string)=>uni.navigateTo({url:`/homeDetail/sleepPage/sleepPage?selectedDate=${encodeURIComponent(date)}&selectedDayIndex=3`});
const feedback=()=>uni.navigateTo({url:'/pagesA/mines/v2Center?section=plans&review=1'});
const sleepOpen=ref(false),feedbackOpen=ref(false),diaryOpen=ref(false);
</script>
<template><view :style="displayStyle" :class="motionClass" class="page"><V13Header :title="t('一周回顾')" back/><view class="content">
<picker mode="date" :value="weekEnd" :end="todayBeijing()" :disabled="busy" @change="selectWeek($event.detail.value)"><view class="row">{{ t('周结束日期：{date} · 选择 ›', { date: weekEnd }) }}</view></picker><text class="caption">{{data?t('{start} 至 {end}',{start:data.windowStart,end:data.windowEnd}):t('{end}结束的7天',{end:weekEnd})}} · {{ t('北京时间，含结束日期') }}</text>
<text v-if="busy" class="caption" role="status">{{ t('正在读取所选周回顾…') }}</text><text v-if="error" class="caption" role="alert">{{error}}{{data?t('；下方保留上次读取结果'):''}}</text>
<template v-if="data"><text class="caption">{{ t('睡眠记录 · 已提供时长的平均') }}</text><view v-if="average" class="value" :aria-label="t('平均睡眠时长')"><text>{{average.hours}}</text><text class="unit">{{ t('小时') }}</text><text>{{average.minutes}}</text><text class="unit">{{ t('分') }}</text></view><text v-else class="caption">{{ t('暂无可计算时长') }}</text>
<template v-if="data.sleep"><text class="caption">{{ t('{available}晚有可用时长 · {missing}晚暂无时长 · {failed}晚暂未读取', { available: count(data.sleep.reportedNights), missing: count(data.sleep.missingNights), failed: count(data.sleep.failedNights) }) }}</text><text class="caption">{{ t('缺失不填0；当前未提供逐晚质量信息。') }}</text><text class="caption">{{data.sleep.limits}}</text><view class="detail-group"><button class="detail-toggle" :aria-expanded="sleepOpen" @tap="sleepOpen=!sleepOpen">{{ t('看看睡眠趋势 · 逐晚查看') }} {{sleepOpen?'⌃':'⌄'}}</button><view v-if="sleepOpen"><button v-for="night in rows(data.sleep.items)" :key="night.date" class="row" :disabled="!validCalendarDate(String(night.date||''))" @tap="openNight(night.date)">{{night.date}} · {{night.state==='unavailable'?t('暂未读取'):duration(night.minutes)}} ›</button></view></view></template><text v-else class="caption">{{ t('接口尚未返回睡眠部分，不以反馈条数代替晚数。') }}</text>
<view class="detail-group"><button class="detail-toggle" :aria-expanded="feedbackOpen" @tap="feedbackOpen=!feedbackOpen">{{ t('查看计划与反馈') }} {{feedbackOpen?'⌃':'⌄'}}</button><view v-if="feedbackOpen"><text v-if="knownFeedbackCounts(data)" class="caption">{{ t('本人填写{total}条 · 做了{done}条 · 暂时没做{notDone}条 · 跳过{skipped}条 · 暂不反馈{skip}条', { total: count(data.total), done: count(data.counts?.done), notDone: count(data.counts?.not_done), skipped: count(data.counts?.skipped), skip: count(data.counts?.skip) }) }}</text><text v-else class="caption">{{ t('本周执行统计尚未核对一致，暂不显示总数或各项数量；已确认的明细仍可查看。') }}</text><text v-if="knownFeedbackCounts(data)&&data.truncated" class="caption">{{ t('以下显示最近100条，统计包含窗口内全部反馈。') }}</text><view v-for="(entry,i) in (feedbackRows||[])" :key="i" class="section"><text>{{plans.find(p=>p.id===entry.planId)?.title||t('已有计划')}} · {{execution(entry.execution)}}</text><text class="caption">{{ t('计划第{version}版 · {feeling}', { version: entry.planVersion, feeling: entry.feeling || t('未补充感受') }) }}</text></view>
<text v-if="!feedbackRows" class="caption">{{ t('反馈明细待核对，不推断为没有执行。') }}</text></view></view><view class="detail-group"><button class="detail-toggle" :aria-expanded="diaryOpen" @tap="diaryOpen=!diaryOpen">{{ t('身体日记 · 用户自述') }} {{diaryOpen?'⌃':'⌄'}}</button><view v-if="diaryOpen"><text v-if="data.diary?.state==='unavailable'" class="caption">{{ t('日记暂未读取，不能记为没有感受。') }}</text><template v-else-if="data.diary?.state==='loaded'"><text v-if="!diaryRows" class="caption">{{ t('日记内容待核对，不推断为没有记录。') }}</text><text v-else-if="!diaryRows.length" class="caption">{{ t('这7天暂无账号日记，不推断为感觉还好。') }}</text><view v-for="entry in (diaryRows||[])" :key="entry.date" class="section"><text>{{entry.date}} · {{entry.feeling}}</text><text class="caption">{{entry.note||t('未补充文字')}}</text></view></template><text v-else class="caption">{{ t('接口尚未返回日记部分。') }}</text>
</view></view><text class="caption">{{ t('记录变化、计划执行与感受分别保留，不将同时变化当作因果。') }}</text></template>
<button class="primary" :disabled="busy" @tap="load">{{ t('重新读取这周回顾') }}</button><button class="row" @tap="feedback">{{ t('记录某个计划的反馈 ›') }}</button>
</view></view></template>
<style scoped>.page{min-height:100vh;background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}.content{padding:36rpx 46rpx 80rpx}.caption{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.8;margin:24rpx 0}.heading{display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;margin:36rpx 0}.value{display:flex;flex-wrap:wrap;align-items:baseline;gap:12rpx;font-size:calc(var(--v2-heading-size,44rpx)*2.4);line-height:1.25;margin:32rpx 0;font-variant-numeric:tabular-nums}.value .unit{font-size:var(--v2-body-size,32rpx);color:#526b7c;margin-right:12rpx}.section{padding:26rpx 0;border-bottom:1rpx solid #dbe6ed;overflow-wrap:anywhere;font-size:var(--v2-body-size,32rpx)}button{min-height:44px;font-size:var(--v2-body-size,32rpx);line-height:1.8;background:transparent;color:#225b83;margin:24rpx 0;white-space:normal;text-align:left}button::after{border:0}.row{padding:20rpx 0;border-bottom:1rpx solid #dbe6ed}.primary{padding:24rpx;background:#d5e7f3;border-radius:26rpx;text-align:center}.heading{font-weight:400}.detail-group{border-bottom:1rpx solid #dbe6ed}.detail-toggle{width:100%;padding:20rpx 0;margin:0;text-align:left;white-space:normal}.primary{height:auto;white-space:normal}</style>
