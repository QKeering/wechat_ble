<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref,watch,onUnmounted} from 'vue';
import { useI18n } from '@/i18n';
import {onShow} from '@dcloudio/uni-app';
import {useUserStore} from '@/stores/user';
import {planRequest,type SmallPlan} from '@/api/smallPlans';
const { t } = useI18n();
const user=useUserStore(),expanded=ref(false),busy=ref(false),ready=ref(false),message=ref(''),items=ref<SmallPlan[]>([]);
let generation=0;
const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);
async function load(){
 if(busy.value)return;
 const session=owner(),id=++generation;busy.value=true;message.value='';ready.value=false;
 try{
  if(!user.token)throw Error(t('请先登录，再核对当前账号的计划与提醒'));
  const result=await planRequest();
  if(id!==generation||session!==owner())return;
  if((result?.itemsTruncated!==undefined&&typeof result.itemsTruncated!=='boolean')||!Array.isArray(result?.items)||result.items.some((p:any)=>!p||typeof p.id!=='string'||!p.id.match(/^[0-9a-f]{32}$/)||typeof p.title!=='string'||!p.title.trim()||!Number.isInteger(p.version)||p.version<1||!['active','stopped','cancelled'].includes(p.state))||new Set(result.items.map((p:any)=>p.id)).size!==result.items.length)throw Error(t('未获得明确计划列表及版本，请重试'));
  items.value=result.items;ready.value=true;if(result.itemsTruncated===true)message.value=t('当前仅返回部分计划；未列出不代表没有安排，可重新读取后核对。');
 }catch(e){if(id===generation&&session===owner())message.value=e instanceof Error?e.message:t('计划尚未读取');}
 finally{if(id===generation)busy.value=false;}
}
const plans=()=>uni.navigateTo({url:'/pagesA/mines/v2Center?section=plans'});
function toggle(){expanded.value=!expanded.value;if(expanded.value)void load();}
function open(plan:SmallPlan){if(!ready.value||busy.value)return;uni.navigateTo({url:'/pagesA/mines/planReminder?planId='+encodeURIComponent(plan.id)});}
watch(owner,()=>{generation++;expanded.value=false;busy.value=false;ready.value=false;message.value='';items.value=[];},{flush:'sync'});
onShow(()=>{if(expanded.value)void load();});onUnmounted(()=>{generation++;});
</script>
<template><view><button class="row" :aria-expanded="expanded" @tap="toggle"><text>{{ t('本次提醒与管理') }}</text><text>{{expanded?t('收起'):t('选择计划')}} ›</text></button><view v-if="expanded" class="plans"><text class="copy">{{ t('选择一份已保存计划，核对该版本的提醒选择、权限与发送状态。') }}</text><text v-if="busy||message" class="copy" role="status">{{busy?t('正在读取计划…'):message}}</text><text v-if="ready&&!items.length&&!message" class="copy">{{ t('还没有已保存计划。可先安排一件小事，再决定要不要提醒。') }}</text><button v-for="plan in (ready?items:[])" :key="plan.id" class="row" :disabled="!ready||busy" @tap="open(plan)"><text>{{plan.title}}</text><text>{{plan.state==='cancelled'?t('已取消'):plan.state==='stopped'?t('已停止'):t('已保存')}}{{ t(' · 第{version}版 ›', { version: plan.version }) }}</text></button><button :disabled="busy" @tap="load">{{ t('重新读取计划') }}</button><button @tap="plans">{{ t('查看或安排小计划 ›') }}</button></view></view></template>
<style scoped>.row{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:18rpx;border-bottom:1rpx solid #dce5eb;overflow-wrap:anywhere;min-height:100rpx;box-sizing:border-box;margin:0;padding:26rpx 0;font-size:var(--v2-body-size,32rpx)}.row text:last-child{color:#526b7c}.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,27rpx);line-height:1.8;margin:24rpx 0}.plans{padding:12rpx 20rpx;background:#f7fafb;border-radius:20rpx}button{background:transparent;color:#225b83;font-size:var(--v2-body-size,28rpx);line-height:1.7;min-height:44px;margin:24rpx 0;text-align:left}button::after{border:0}button[disabled]{opacity:.55}</style>
