<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref,watch,onUnmounted} from 'vue';
import { useI18n } from '@/i18n';
import {onLoad} from '@dcloudio/uni-app';
import V13Header from '@/appearance/V13Header.vue';
import {useDisplayPreferences} from '@/appearance/displayPreferences';
import {useUserStore} from '@/stores/user';
import {planRequest} from '@/api/smallPlans';
import {validReminderState} from '@/appearance/reminderState';
const { t } = useI18n();
const {displayStyle,motionClass}=useDisplayPreferences(),user=useUserStore();
const planId=ref(''),data=ref<any>(null),ready=ref(false),busy=ref(false),selected=ref(false),confirm=ref(false),message=ref('');
const integrationOpen=ref(false);
const pending=ref<Record<string,unknown>|null>(null);let generation=0,live=true;
const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);
function chooseNone(){if(!ready.value||busy.value||pending.value||['cancelled','none'].includes(data.value?.choice))return;selected.value=true;confirm.value=true;}
const back=()=>uni.navigateBack({fail:()=>uni.redirectTo({url:'/pagesA/mines/v2Center?section=plans',fail:()=>uni.switchTab({url:'/pages/mine/mine'})})});
async function load(){if(!planId.value||busy.value)return;const request=++generation,session=owner();busy.value=true;ready.value=false;data.value=null;selected.value=false;message.value='';confirm.value=false;
 try{const result=await planRequest(`/${planId.value}/reminder`);if(!live||request!==generation||session!==owner())return;if(!validReminderState(result,planId.value))throw Error(t('提醒状态未完整返回'));data.value=result;selected.value=result.choice==='none';pending.value=null;ready.value=true;}
 catch(e){if(live&&request===generation&&session===owner())message.value=(e instanceof Error?e.message:t('提醒状态暂未读取'))+t('；当前提醒状态未确认，请重新读取。');}
 finally{if(live&&request===generation)busy.value=false;}
}
async function save(){if(!ready.value||busy.value||!selected.value||data.value?.choice==='cancelled')return;const request=generation,session=owner();
 if(!pending.value)pending.value={version:data.value.version,planVersion:data.value.planVersion,choice:'none'};
 busy.value=true;confirm.value=false;message.value='';
 try{const result=await planRequest(`/${planId.value}/reminder`,pending.value);if(!live||request!==generation||session!==owner())return;if(!validReminderState(result,planId.value)||result.choice!=='none'||result.version!==Number(pending.value?.version)+1||result.planVersion!==pending.value?.planVersion)throw Error(t('本次提醒选择尚未核对一致，请继续原请求核对'));data.value=result;pending.value=null;message.value=t('本次不提醒已保存；未申请订阅或启动发送。');}
 catch(e:any){if(live&&request===generation&&session===owner()){message.value=e.message||t('结果未确认，可重试或重新读取');if([400,404,409,422].includes(e.status)){ready.value=false;message.value+=t('，请重新读取后核对');}}}
 finally{if(live&&request===generation)busy.value=false;}
}
watch(owner,()=>{generation++;data.value=null;ready.value=false;busy.value=false;selected.value=false;confirm.value=false;pending.value=null;void load();},{flush:'sync'});
onLoad(query=>{const id=String(query?.planId||'');if(!/^[0-9a-f]{32}$/.test(id)){message.value=t('请从已保存计划进入提醒管理');return;}planId.value=id;void load();});
onUnmounted(()=>{live=false;generation++;});
</script>
<template><view :style="displayStyle" :class="motionClass" class="page"><V13Header :title="t('本次提醒')" back :back-action="back"/><view class="content"><text class="caption">{{ t('计划与提醒分别确认') }}</text><text class="heading">{{ t('是否提醒，') }}<br/>{{ t('是另外一次选择。') }}</text>
<text v-if="busy" class="caption" role="status">{{ t('正在核对提醒状态…') }}</text><text v-if="message" class="caption" role="status">{{message}}</text>
<template v-if="data"><text class="caption">{{ t('计划第{version}版', { version: data.planVersion }) }}</text><view class="section"><text>{{data.choice==='none'?t('本版本已选择不提醒'):data.choice==='cancelled'?t('计划已停止，原提醒选择不再有效'):data.choice==='invalidated'?t('计划已修改，需要重新选择'):t('尚未选择本次提醒')}}</text><text class="caption">{{data.permission==='not_requested_by_service'?t('本服务未申请订阅权限'):t('订阅权限状态未确认')}}</text><text class="caption">{{data.sending==='not_started'?t('发送未启动'):t('发送状态未确认')}}{{ t(' · 送达未确认') }}</text></view></template>
<button class="primary" :disabled="!ready||busy||data?.choice==='cancelled'||data?.choice==='none'" @tap="pending?save():chooseNone()">{{pending?t('继续本次保存'):data?.choice==='none'?t('本次选择已保存'):t('这次不提醒 →')}}</button>
<view v-if="confirm" class="section"><text class="caption">{{ t('为当前计划第{version}版保存“不提醒”？不会申请订阅或发送通知。', { version: data?.planVersion }) }}</text><button class="primary" @tap="save">{{ t('保存不提醒') }}</button><button @tap="confirm=false">{{ t('返回选择') }}</button></view>
<button :aria-expanded="integrationOpen" @tap="integrationOpen=!integrationOpen">{{integrationOpen?t('收起接入说明'):t('查看接入说明')}}</button><text v-if="integrationOpen" class="caption">{{ t('一次提醒、持续提醒：发送服务尚未接入，当前不可选择。不会因保存计划而自动开启。提醒选择、微信订阅许可、发送和送达分别核对。') }}</text><button :disabled="busy||!planId" @tap="load">{{ t('重新读取提醒状态') }}</button>
<button @tap="back">{{ t('回到这份安排 ›') }}</button></view></view></template>
<style scoped>.page{min-height:100vh;background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}.content{padding:36rpx 46rpx 80rpx}.caption{display:block;font-size:var(--v2-caption-size,26rpx);line-height:1.8;color:#526b7c;margin:24rpx 0}.heading{font-weight:400;display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;margin:32rpx 0}.section{font-size:var(--v2-body-size,32rpx);padding:24rpx;background:white;border-radius:24rpx;margin:24rpx 0;overflow-wrap:anywhere}.row{display:flex;align-items:center;justify-content:space-between;gap:24rpx;min-height:52px;font-size:var(--v2-body-size,32rpx)}button{font-size:var(--v2-body-size,32rpx);min-height:44px;background:transparent;line-height:1.8;color:#225b83;margin:24rpx 0}button::after{border:0}.primary{height:auto;white-space:normal;background:#d5e7f3;border-radius:26rpx;padding:24rpx}</style>
