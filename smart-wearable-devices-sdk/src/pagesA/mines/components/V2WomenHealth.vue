<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {computed,ref,watch,onMounted,onUnmounted} from 'vue';
import { useI18n } from '@/i18n';
import {onShow} from '@dcloudio/uni-app';
import {useUserStore} from '@/stores/user';
import {womenHistoryRequest,type WomenDate} from '@/api/womenHistory';
import {womenPreferenceKey,parseWomenPreference} from './womenPreference';
import {localDate} from '@/appearance/useBodyRecords';
import {validDiaryDate as validRecordedDate} from '@/appearance/diaryDate';
const { t } = useI18n();
const emit=defineEmits<{(event:'title',title:string):void;(event:'self'):void;(event:'diary'):void}>();
const user=useUserStore(),view=ref<'overview'|'history'>('overview'),items=ref<WomenDate[]>([]),day=ref(localDate()),ready=ref(false),busy=ref(false),message=ref('');
const enabled=ref<boolean|null>(null);
const preferenceError=ref('');
function readPreference(){
 enabled.value=null;preferenceError.value='';
 if(!user.token||user.userInfo?.id==null)return;
 try{enabled.value=parseWomenPreference(uni.getStorageSync(womenPreferenceKey(user.userInfo.id)))?.enabled??false;}
 catch{preferenceError.value=t('本机关注选择读取失败，可进入我的关注重新读取');}
}
const preferenceAction=computed(()=>enabled.value===null?t('核对我的关注'):enabled.value?t('查看周期记录'):t('了解并主动开启'));
const historyStatus=computed(()=>busy.value&&!ready.value?t('正在读取'):!ready.value?t('记录未确认'):items.value.length?t('已有保存日期'):t('尚无记录'));
onMounted(readPreference);onShow(readPreference);
let generation=0;const pending=ref(''),editing=ref<WomenDate|null>(null),mustReload=ref(false);
watch(view,v=>emit('title',v==='overview'?t('女性健康'):t('周期记录')),{immediate:true});
function knownHistory(value:any){return value?.predictionsIncluded===false&&Array.isArray(value.items)&&value.items.every((row:any)=>row&&validRecordedDate(row.date,localDate())&&(['existing_cycle_profile','user_confirmed_date'].includes(row.source))&&(row.source==='user_confirmed_date'?typeof row.confirmedAt==='string'&&/(?:Z|[+-]\d{2}:\d{2})$/.test(row.confirmedAt)&&Number.isFinite(Date.parse(row.confirmedAt)):row.confirmedAt===null))&&new Set(value.items.map((row:any)=>row.date)).size===value.items.length;}
async function load(){const id=++generation;busy.value=true;ready.value=false;message.value='';try{const result=await womenHistoryRequest();if(id!==generation)return;if(!knownHistory(result))throw Error(t('周期记录来源或日期尚未核对，请重新读取；原输入保留'));items.value=result.items;ready.value=true;pending.value='';editing.value=null;mustReload.value=false;}catch(e){if(id===generation)message.value=e instanceof Error?e.message:t('读取失败');}finally{if(id===generation)busy.value=false;}}
watch(()=>JSON.stringify([user.userInfo?.id,user.token]),()=>{generation++;readPreference();items.value=[];pending.value='';editing.value=null;mustReload.value=false;day.value=localDate();ready.value=false;void load();},{flush:'sync'});
onMounted(load);onShow(()=>{if(!busy.value&&!pending.value&&!editing.value)void load();});onUnmounted(()=>{generation++;});
async function refresh(){
 if(busy.value)return;
 const id=generation;
 if(pending.value||editing.value||day.value!==localDate()){
  const choice=await uni.showModal({title:t('重新读取记录'),content:t('重新读取会放弃当前未保存的日期修改。是否继续？'),confirmText:t('重新读取'),cancelText:t('保留修改')});
  if(!choice.confirm||id!==generation||busy.value)return;
 }
 await load();if(id+1===generation&&ready.value)day.value=localDate();
}
async function save(){if(!ready.value||busy.value||mustReload.value)return;const selected=pending.value||day.value;pending.value=selected;const id=generation;busy.value=true;message.value='';try{const original=editing.value;const record=await womenHistoryRequest(selected,original?{original:original.date,expectedConfirmedAt:original.confirmedAt!}:undefined);if(id!==generation)return;items.value=[record,...items.value.filter(r=>r.date!==record.date&&r.date!==original?.date)].sort((a,b)=>b.date.localeCompare(a.date));pending.value='';editing.value=null;message.value=t('已保存这个日期。没有自动补齐相邻日期或生成预测。');}catch(e){if(id===generation){if(editing.value)mustReload.value=true;message.value=e instanceof Error?e.message:t('保存结果未确认');}}finally{if(id===generation)busy.value=false;}}
function edit(record:WomenDate){if(!ready.value||busy.value||pending.value||mustReload.value)return;editing.value={...record};day.value=record.date;message.value=t('正在修改所选日期；确认后保存。');}
async function remove(record:WomenDate){
 if(!ready.value||busy.value||mustReload.value||pending.value||record.source!=='user_confirmed_date'||!record.confirmedAt)return;
 const id=generation,target={...record};
 busy.value=true;
 try{
  const choice=await uni.showModal({title:t('删除确认日期'),content:t('删除{date}的用户确认记录？原周期资料不会被删除。',{date:target.date}),confirmText:t('删除')});
  if(!choice.confirm||id!==generation)return;
  message.value='';
  await womenHistoryRequest(undefined,{original:target.date,expectedConfirmedAt:target.confirmedAt!,remove:true});
  if(id!==generation)return;
  await load();
 }catch(e){if(id===generation){mustReload.value=true;message.value=e instanceof Error?e.message:t('删除结果未确认，请重新读取');}}
 finally{if(id===generation)busy.value=false;}
}
function handleBack(){if(view.value==='history'){view.value='overview';return true;}return false;}
defineExpose({handleBack});
const legacySettings=()=>uni.navigateTo({url:'/homeDetail/periodQuestionnaire/periodQuestionnaire'});
function changeDate(e:any){const value=e?.detail?.value;if(busy.value||pending.value||!validRecordedDate(value,localDate()))return;day.value=value;message.value='';}
</script>
<template><view class="women"><template v-if="view==='overview'"><text class="copy">{{ t('女性健康 · 按需关注') }}</text><text class="heading">{{ t('你想关注什么，') }}<br/>{{ t('从你自己的记录开始。') }}</text><text class="copy">{{ t('周期与阶段记录由你主动开启；不根据年龄推断阶段或生殖目标。') }}</text><button class="primary" :disabled="busy" @tap="enabled?view='history':emit('self')">{{preferenceAction}} →</button><button class="row" :disabled="busy" @tap="view='history'"><text>{{ t('周期记录与历史') }}</text><text class="row-meta">{{historyStatus}} ›</text></button><button class="row" @tap="emit('self')"><text>{{ t('阶段与感受自述') }}</text><text class="row-meta">{{ t('可跳过 ›') }}</text></button><button @tap="emit('diary')">{{ t('只记录今天的感受 ›') }}</button></template><template v-else><text class="copy">{{ t('周期记录 · 不自动推断') }}</text><text class="heading">{{!ready?t('周期记录尚未确认，'):items.length?t('已保存的日期，'):t('还没有周期记录，')}}<br/>{{!ready?t('请先读取账号记录。'):items.length?t('可以继续核对。'):t('不用急着补齐。')}}</text><text class="copy">{{ t('只有你确认的日期才新增到记录；未记录日期保持空白。原周期设置中的日期保留原来源，不冒充本次确认。') }}</text><text class="copy date-label">{{ t('记录日期') }}</text><picker mode="date" :value="day" :end="localDate()" :disabled="busy||!!pending" @change="changeDate"><view class="date-field"><text>{{day}}</text><uv-icon name="calendar" size="18" color="#526b7c" /></view></picker><button class="primary" :disabled="!ready||busy||mustReload" @tap="save">{{busy?t('正在处理…'):pending?t('重试保存这个日期'):editing?t('确认修改日期'):t('确认记录这个日期')}}</button><button v-if="editing&&!busy&&!pending" @tap="editing=null">{{ t('取消修改，保留所选日期') }}</button><text v-if="mustReload" class="copy">{{ t('操作结果待核对，请重新读取后继续编辑。') }}</text><view v-for="record in (ready?items:[])" :key="record.date" class="row"><text>{{record.date}}</text><text>{{record.source==='user_confirmed_date'?t('用户确认日期'):t('原周期资料日期')}}</text><template v-if="record.source==='user_confirmed_date'"><button :disabled="!ready||busy||!!pending||mustReload" @tap="edit(record)">{{ t('修改') }}</button><button :disabled="!ready||busy||!!pending||mustReload" @tap="remove(record)">{{ t('删除') }}</button></template><button v-else @tap="legacySettings">{{ t('原设置管理') }}</button></view><button @tap="emit('self')">{{ t('阶段与感受自述 ›') }}</button><button @tap="view='overview'">{{ t('返回女性健康概览 ›') }}</button></template><text v-if="preferenceError" class="copy" role="status">{{preferenceError}}</text><text v-if="message" class="copy" role="status">{{message}}</text><button v-if="view==='history'||!ready" :disabled="busy" @tap="refresh">{{busy?t('正在读取或保存…'):t('重新读取账号记录')}}</button><text class="copy">{{ t('本页不计算预测排卵日、风险或生殖阶段。保存日期不代表同意AI使用或对外共享。') }}</text></view></template>
<style scoped>.women{color:#163348}.heading{font-weight:400;display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;margin:32rpx 0}.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.8;margin:24rpx 0}.row{display:flex;flex-wrap:wrap;justify-content:space-between;gap:24rpx;min-height:52px;align-items:center;border-bottom:1rpx solid #dce5eb;font-size:var(--v2-body-size,32rpx)}button{background:transparent;color:#225b83;text-align:left;min-height:44px;font-size:var(--v2-body-size,32rpx);line-height:1.6;margin:24rpx 0}button::after{border:0}.primary{padding:26rpx;background:#d5e7f3;border-radius:24rpx;text-align:center}button[disabled]{opacity:.55}.row-meta{color:#526b7c;font-size:var(--v2-caption-size,26rpx);text-align:right;max-width:100%;overflow-wrap:anywhere}.date-label{margin-bottom:12rpx}.date-field{display:flex;justify-content:space-between;align-items:center;gap:20rpx;min-height:56px;padding:12rpx 28rpx;box-sizing:border-box;background:rgba(255,255,255,.7);border-radius:20rpx;font-size:var(--v2-body-size,32rpx)}</style>
