<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {computed,getCurrentInstance,ref,watch,onUnmounted} from 'vue';
import { useI18n } from '@/i18n';
import {onLoad, onBackPress} from '@dcloudio/uni-app';
import V13Header from '@/appearance/V13Header.vue';
import {useDisplayPreferences} from '@/appearance/displayPreferences';
import {localDate} from '@/appearance/useBodyRecords';
import {calendarCells,moveCalendarMonth,validCalendarDate} from './components/historyCalendar';
import {calendarIndex} from './components/calendarIndex';
import {useUserStore} from '@/stores/user';
const { t } = useI18n();
const {displayStyle,motionClass}=useDisplayPreferences(),selected=ref(localDate()),month=ref(localDate().slice(0,7)),message=ref(''),confirming=ref(false),committed=ref(''),sourceOpen=ref(false);
const proxy=getCurrentInstance()?.proxy as any;
const cells=computed(()=>calendarCells(month.value)),monthLabel=computed(()=>t('{year}年{month}月',{year:month.value.slice(0,4),month:Number(month.value.slice(5))}));
const weekdays=['一','二','三','四','五','六','日'];
const user=useUserStore(),recordIndex=ref<Record<string,string>>({}),indexError=ref(''),indexBusy=ref(false);let serial=0,live=true;
const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);
async function loadIndex(){const request=++serial,session=owner(),requestedMonth=month.value;recordIndex.value={};indexError.value='';indexBusy.value=true;try{const result=await calendarIndex(requestedMonth);if(live&&request===serial&&session===owner()&&requestedMonth===month.value)recordIndex.value=result;}catch(e){if(live&&request===serial&&session===owner())indexError.value=e instanceof Error?e.message:t('日期索引暂未读取');}finally{if(live&&request===serial)indexBusy.value=false;}}
watch([owner,month],()=>{void loadIndex();},{immediate:true,flush:'sync'});onUnmounted(()=>{live=false;serial++;});
const selectedIndexText=computed(()=>recordIndex.value[selected.value]==='sleep_record'?t('该日期已有汇总睡眠记录'):recordIndex.value[selected.value]==='summary_without_sleep'?t('该日期已有汇总，尚无可用睡眠时长'):t('该日期尚未建立索引，可打开记录核对'));
onLoad(q=>{const day=String(q?.date||'');if(validCalendarDate(day)&&day<=localDate()){selected.value=day;month.value=day.slice(0,7);}});
function selectDate(day:string){if(confirming.value||!validCalendarDate(day)||day>localDate())return;selected.value=day;message.value='';}
function move(offset:number){if(confirming.value)return;const next=moveCalendarMonth(month.value,offset);if(next&&next<=localDate().slice(0,7))month.value=next;}
let gestureStart:{x:number;y:number}|null=null;
function startMonthGesture(event:any){
 gestureStart=null;
 if(event.touches?.length!==1)return;
 const touch=event.touches[0];
 if(Number.isFinite(touch.clientX)&&Number.isFinite(touch.clientY))gestureStart={x:touch.clientX,y:touch.clientY};
}
function endMonthGesture(event:any){
 const start=gestureStart;gestureStart=null;
 if(!start||event.changedTouches?.length!==1)return;
 const touch=event.changedTouches[0],dx=touch.clientX-start.x,dy=touch.clientY-start.y;
 if(!Number.isFinite(dx)||!Number.isFinite(dy)||Math.abs(dx)<60||Math.abs(dx)<Math.abs(dy)*1.5)return;
 move(dx<0?1:-1);
}
function confirm(){if(confirming.value||!validCalendarDate(selected.value)||selected.value>localDate())return;confirming.value=true;message.value='';try{const channel=proxy?.getOpenerEventChannel?.();if(typeof channel?.emit!=='function'){confirming.value=false;message.value=t('请从身体或睡眠页面选择日期后返回查看记录。');return;}if(committed.value!==selected.value){channel.emit('selectedDate',{date:selected.value});committed.value=selected.value;}uni.navigateBack({fail:()=>{confirming.value=false;message.value=t('日期已选择，但暂未返回；可再次点击返回，不会重复选择。');}});}catch{confirming.value=false;message.value=committed.value===selected.value?t('日期已选择，但暂未返回；可重试返回。'):t('日期选择结果未确认，请重试或取消返回。');}}
const back=()=>{if(confirming.value)return;uni.navigateBack({fail:()=>uni.switchTab({url:'/pages/health/health'})});};
// Android 物理返回键沿用页面返回逻辑，避免在确认过程中直接退页。
onBackPress(()=>{if(confirming.value)return true;back();return true;});
</script>
<template><view class="page" :style="displayStyle" :class="motionClass"><V13Header :title="t('选择日期')" back :back-action="back"/><view class="content"><text class="copy">{{ t('记录按睡眠结束日归属') }}</text><text class="heading">{{ t('回到想看的那一天。') }}</text><view class="month"><button :aria-label="t('上个月')" :disabled="confirming" @tap="move(-1)">‹</button><text>{{monthLabel}}</text><button :aria-label="t('下个月')" :disabled="confirming||month>=localDate().slice(0,7)" @tap="move(1)">›</button></view><view class="grid" @touchstart="startMonthGesture" @touchend="endMonthGesture" @touchcancel="gestureStart=null"><text v-for="week in weekdays" :key="week" class="weekday">{{ t('周' + week) }}</text><view v-for="(day,index) in cells" :key="day||`blank-${index}`" class="cell"><button v-if="day" :class="{selected:day===selected,recorded:recordIndex[day]==='sleep_record'}" :disabled="confirming||day>localDate()" :aria-label="day+(recordIndex[day]==='sleep_record'?t('，已有汇总睡眠记录'):t('，睡眠记录尚未确认'))" :aria-pressed="day===selected" @tap="selectDate(day)">{{Number(day.slice(8))}}</button></view></view><text v-if="indexBusy" class="copy" role="status">{{ t('正在读取已有记录日期…') }}</text><text v-if="indexError" class="copy" role="status">{{indexError}}</text><button v-if="indexError" :disabled="indexBusy" @tap="loadIndex">{{ t('重新读取日期索引') }}</button><text class="copy">{{selectedIndexText}}</text><text v-if="message" class="copy" role="status">{{message}}</text><button class="primary" :disabled="confirming" @tap="confirm">{{ t('查看{month}月{day}日记录 →', { month: Number(selected.slice(5,7)), day: Number(selected.slice(8)) }) }}</button><button :disabled="confirming" @tap="back">{{ t('暂不切换，返回 ›') }}</button><button :aria-expanded="sourceOpen" @tap="sourceOpen=!sourceOpen">{{ t('来源与日期口径') }} {{sourceOpen?"⌃":"⌄"}}</button><view v-if="sourceOpen"><text class="copy">{{ t('圆点：已有汇总睡眠记录。其他日期未确认，不代表实际没有睡眠。') }}</text><text class="copy">{{ t('日期可选不代表当天已有记录。未同步或缺失的指标保持为空，不补数值；跨午夜睡眠按结束日查看。') }}</text></view></view></view></template>
<style scoped>.page{min-height:100vh;background:linear-gradient(160deg,#e0edf4,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}.content{padding:40rpx 42rpx}.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.85;margin:24rpx 0}.heading{font-weight:400;display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.7;margin:32rpx 0}.month{display:flex;align-items:center;justify-content:space-between;font-size:var(--v2-body-size,32rpx);margin-top:40rpx}.month button{font-size:44rpx;min-width:44px;margin:0}.grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:6rpx;margin:24rpx -14rpx}.weekday{min-height:44px;display:flex;align-items:center;justify-content:center;font-size:var(--v2-caption-size,26rpx);color:#526b7c}.cell button{display:flex;align-items:center;justify-content:center;min-height:44px;width:100%;padding:0;margin:0;border-radius:16rpx;font-size:var(--v2-body-size,32rpx)}button{font-size:var(--v2-body-size,32rpx);min-height:44px;margin:24rpx 0;background:transparent;color:#225b83;line-height:1.6}button::after{border:0}.cell button.selected{background:#d5e7f3;color:#163348}button[disabled]{opacity:.3}.primary{white-space:normal;height:auto;padding:24rpx;background:#d5e7f3;border-radius:24rpx}.cell button{position:relative}.cell button.recorded::before{content:'';position:absolute;bottom:4rpx;width:7rpx;height:7rpx;border-radius:50%;background:#225b83}</style>
