<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { useI18n } from '@/i18n';
import { ref,computed,onUnmounted } from 'vue';
import { watch } from 'vue';
import { useDisplayPreferences } from '@/appearance/displayPreferences';
import V2BodyDiary from './components/V2BodyDiary.vue';
import V2PersonalReference from './components/V2PersonalReference.vue';
import V2WomenSelfReport from './components/V2WomenSelfReport.vue';
import V2WomenHealth from './components/V2WomenHealth.vue';
import V2XiaoqingManage from './components/V2XiaoqingManage.vue';
import V2WechatConnection from './components/V2WechatConnection.vue';
import V2MessageConnections from './components/V2MessageConnections.vue';
import V2SyncStatus from './components/V2SyncStatus.vue';
import V2ReportRecords from './components/V2ReportRecords.vue';
import V2AgeCapability from './components/V2AgeCapability.vue';
import V2HelpFeedback from './components/V2HelpFeedback.vue';
import V2NoRecords from './components/V2NoRecords.vue';
import V2AccessRecovery from './components/V2AccessRecovery.vue';
import V2PermissionAlternatives from './components/V2PermissionAlternatives.vue';
import V2DetectionGuide from './components/V2DetectionGuide.vue';
import { localDate } from '@/appearance/useBodyRecords';
import { diaryEntryDate } from '@/appearance/diaryDate';
import { onLoad,onShow,onBackPress } from '@dcloudio/uni-app';
import V13Header from '@/appearance/V13Header.vue';
import V2SmallPlan from '@/appearance/V2SmallPlan.vue';
import { METABOLIC_OBSERVATION_ENABLED } from '@/features/health';
import type { SmallPlan } from '@/api/smallPlans';
const { t } = useI18n();
const editingReviewPlan=ref<SmallPlan|null>(null);
import { getBindInfo } from '@/common/api/device';
import { useUserStore } from '@/stores/user';
const diaryDate=ref('');
const section=ref('help'),review=ref(false),permission=ref<Record<string,any>|null>(null),bound=ref<Record<string,any>|null>(null),error=ref(''),loading=ref(false);
const {displayStyle,motionClass}=useDisplayPreferences();
const user=useUserStore();
const privacyExpanded=ref(false),devicePermissionsOpen=ref(false),mediaPermissionsOpen=ref(false),settingsBusy=ref(false);
let wechatPermissionsSupported=false;
// #ifdef MP-WEIXIN
wechatPermissionsSupported=true;
// #endif

watch(()=>JSON.stringify([user.userInfo?.id,user.token]),()=>{serial++;permission.value=null;bound.value=null;error.value='';loading.value=false;settingsBusy.value=false;editingReviewPlan.value=null;privacyExpanded.value=false;devicePermissionsOpen.value=false;mediaPermissionsOpen.value=false;},{flush:'sync'});
const titles:Record<string,string>={reference:'睡眠',accessRecovery:'确认可用范围',alternatives:'权限与替代方式',detectionGuide:'检测说明与适用范围',wechat:'微信续聊',association:'账号关联与范围',womenOverview:'女性健康',women:'我的关注',feelings:'感受记录',plans:'计划与回顾',sync:'同步与记录',privacy:'隐私与权限',messages:'消息与连接',help:'帮助与反馈',noRecords:'从记录开始',reports:'检测记录',age:'生物年龄能力说明'};
const womenTitle=ref('女性健康'),reportTitle=ref('检测记录');
const syncTitle=ref('设备与同步');
const title=computed(()=>section.value==='sync'?syncTitle.value:section.value==='feelings'?(diaryDate.value===localDate()?t('今天的感受'):t('这天的感受')):section.value==='womenOverview'?womenTitle.value:['reports','detectionGuide'].includes(section.value)?reportTitle.value:t(titles[section.value]||titles.help));
watch(title,value=>uni.setNavigationBarTitle({title:value}),{immediate:true});
const womenPanel=ref<{handleBack:()=>boolean}|null>(null),womenSelfPanel=ref<{handleBack:()=>boolean}|null>(null);
const planPanel=ref<{handleBack:()=>boolean}|null>(null);
const reportPanel=ref<{handleBack:()=>boolean}|null>(null),detectionPanel=ref<{handleBack:()=>boolean}|null>(null);
function innerBack(){if(section.value==='womenOverview')return womenPanel.value?.handleBack()===true;if(section.value==='women')return womenSelfPanel.value?.handleBack()===true;if(section.value==='plans'){if(planPanel.value?.handleBack()===true)return true;if(editingReviewPlan.value){editingReviewPlan.value=null;return true;}return false;}return section.value==='reports'?reportPanel.value?.handleBack()===true:section.value==='detectionGuide'?detectionPanel.value?.handleBack()===true:false;}
function back(){if(innerBack())return;const home=()=>uni.switchTab({url:'/pages/mine/mine'});try{if(getCurrentPages().length<=1){home();return;}uni.navigateBack({fail:home});}catch{home();}}
onBackPress(event=>event.from==='navigateBack'?false:innerBack());
function confirmedPermissions(result:any):Record<string,boolean>{const values=result?.authSetting;if(!values||typeof values!=='object'||Array.isArray(values)||Object.values(values).some(value=>typeof value!=='boolean'))throw Error('权限状态未完整返回，请重新读取');return {...values};}
async function managePermissions(){
 if(settingsBusy.value)return;
 if(!wechatPermissionsSupported){error.value=t('请在微信小程序内核对和管理微信权限；已有记录与隐私说明仍可查看');return;}
 const owner=JSON.stringify([user.userInfo?.id,user.token]),id=++serial;settingsBusy.value=true;loading.value=false;permission.value=null;
 try{const result=await uni.openSetting({});if(id!==serial||owner!==JSON.stringify([user.userInfo?.id,user.token]))return;permission.value=confirmedPermissions(result);error.value='';}
 catch{if(id===serial&&owner===JSON.stringify([user.userInfo?.id,user.token]))error.value=t('未能打开微信权限设置，可稍后重试；已有记录仍可查看');}
 finally{if(id===serial)settingsBusy.value=false;}
}
const go=(url:string)=>uni.navigateTo({url});const body=()=>uni.switchTab({url:'/pages/health/health'});
let serial=0;
async function load(){if(settingsBusy.value)return;const id=++serial,owner=JSON.stringify([user.userInfo?.id,user.token]);bound.value=null;permission.value=null;error.value='';loading.value=true;
 try{if(section.value==='sync' && user.token){const result:any=await getBindInfo();if(id!==serial||owner!==JSON.stringify([user.userInfo?.id,user.token]))return;bound.value=result?.data??result?.result??result;}
 if(section.value==='privacy'&&(devicePermissionsOpen.value||mediaPermissionsOpen.value)){if(!wechatPermissionsSupported){error.value=t('当前环境不能读取微信权限，请在微信小程序内核对；已有记录仍可查看');return;}const result:any=await uni.getSetting();if(id===serial&&owner===JSON.stringify([user.userInfo?.id,user.token]))permission.value=confirmedPermissions(result);}}
 catch(_){if(id===serial&&owner===JSON.stringify([user.userInfo?.id,user.token]))error.value=section.value==='privacy'?t('微信权限状态暂未读取，请重新核对；未读取不代表未允许'):t('绑定信息暂未读取，请重新核对；未读取不代表未绑定');}finally{if(id===serial)loading.value=false;}}
function toggleDevicePermissions(){if(settingsBusy.value)return;devicePermissionsOpen.value=!devicePermissionsOpen.value;if(devicePermissionsOpen.value)void load();else if(!mediaPermissionsOpen.value){serial++;loading.value=false;error.value='';}}
function toggleMediaPermissions(){if(settingsBusy.value)return;mediaPermissionsOpen.value=!mediaPermissionsOpen.value;if(mediaPermissionsOpen.value)void load();else if(!devicePermissionsOpen.value){serial++;loading.value=false;error.value='';}}
watch(()=>JSON.stringify([user.userInfo?.id,user.token]),()=>{serial++;settingsBusy.value=false;bound.value=null;permission.value=null;loading.value=false;void load();},{flush:'sync'});
onUnmounted(()=>{serial++;});
onLoad(q=>{diaryDate.value=diaryEntryDate(q?.date||q?.selectedDate,localDate());review.value=q?.review==='1';section.value=Object.keys(titles).includes(String(q?.section))?String(q?.section):'help';});onShow(load);
const permissionText=(key:string)=>permission.value==null?t('尚未读取'):permission.value[key]===true?t('已允许'):permission.value[key]===false?t('未允许'):t('尚未请求');
</script>
<template><view :style="displayStyle" :class="motionClass" class="page"><template v-if="section==='plans'"><V2SmallPlan v-if="editingReviewPlan" ref="planPanel" :key="editingReviewPlan.id" :initial-plan="editingReviewPlan" @close="editingReviewPlan=null"/><V2SmallPlan v-else ref="planPanel" :key="String(review)" :review="review" :history-first="!review" @edit="editingReviewPlan=$event" @close="back" @body="body"/></template><template v-else><V13Header :title="title" back :back-action="back"/><view class="content"><text v-if="loading||error" class="copy">{{ error||t('正在读取状态…') }}</text>
<template v-if="section==='reference'"><V2PersonalReference :initial-date="diaryDate"/></template><template v-else-if="section==='womenOverview'"><V2WomenHealth ref="womenPanel" @title="womenTitle=$event" @self="go('/pagesA/mines/v2Center?section=women')" @diary="go('/pagesA/mines/v2Center?section=feelings')"/></template><template v-else-if="section==='women'"><V2WomenSelfReport ref="womenSelfPanel" @close="back"/></template><template v-else-if="section==='feelings'"><V2BodyDiary :initial-date="diaryDate" @close="back"/></template><template v-else-if="section==='sync'"><V2SyncStatus :bound="bound" :loading="loading" @title="syncTitle=$event"/><text v-if="!user.token" class="copy">{{ t('登录后查看账号的绑定信息。') }}</text></template>
<template v-else-if="section==='privacy'">
<text class="heading">{{ t('权限按需选择，') }}<br/>{{ t('也能随时调整。') }}</text><V2XiaoqingManage compact/>
<button class="privacy-group" :aria-expanded="devicePermissionsOpen" @tap="toggleDevicePermissions"><text>{{ t('蓝牙与设备权限') }}</text><uv-icon :name="devicePermissionsOpen?'arrow-up':'arrow-right'" size="13" color="#225b83"/></button>
<view v-if="devicePermissionsOpen" class="permission-details"><view class="row"><text>{{ t('蓝牙权限') }}</text><text>{{permissionText('scope.bluetooth')}}</text></view><view class="row"><text>{{ t('位置权限') }}</text><text>{{permissionText('scope.userLocation')}}</text></view><text class="copy">{{ t('拒绝权限后仍可查看已有记录；连接戒指时再按需设置。') }}</text><button class="primary" :disabled="settingsBusy||!wechatPermissionsSupported" @tap="managePermissions">{{settingsBusy?t('正在读取权限设置…'):t('管理微信权限 →')}}</button><button @tap="go('/pagesA/mines/device')">{{ t('查看设备连接 ›') }}</button></view>
<button class="privacy-group" :aria-expanded="mediaPermissionsOpen" @tap="toggleMediaPermissions"><text>{{ t('相机与录音权限') }}</text><uv-icon :name="mediaPermissionsOpen?'arrow-up':'arrow-right'" size="13" color="#225b83"/></button>
<view v-if="mediaPermissionsOpen" class="permission-details"><view class="row"><text>{{ t('相机权限') }}</text><text>{{permissionText('scope.camera')}}</text></view><view class="row"><text>{{ t('录音权限') }}</text><text>{{permissionText('scope.record')}}</text></view><text class="copy">{{ t('相机关闭仍可查看已有记录；录音关闭不影响已开放小轻的文字输入。') }}</text><button class="primary" :disabled="settingsBusy||!wechatPermissionsSupported" @tap="managePermissions">{{settingsBusy?t('正在读取权限设置…'):t('管理微信权限 →')}}</button></view>
<button :aria-expanded="privacyExpanded" @tap="privacyExpanded=!privacyExpanded">{{privacyExpanded?t('收起撤回说明'):t('撤回后会怎样？')}} {{privacyExpanded?'⌃':'⌄'}}</button>
<view v-if="privacyExpanded"><text class="copy">{{ t('系统权限、服务用途授权分别管理。撤回资料使用、删除记录和注销账号分别处理。范围变更后，后续解释须重新核对；历史回答仍保留生成时的依据。') }}</text><button v-if="METABOLIC_OBSERVATION_ENABLED" @tap="go('/pagesA/healths/metabolic/consent')">{{ t('查看代谢用途与撤回 ›') }}</button><button @tap="go('/pagesA/mines/profile')">{{ t('核对个人资料 ›') }}</button><text class="copy">{{ t('查看权限不会自动申请或开启录音，也不代表同意模型训练。') }}</text></view>
<button @tap="go('/pagesA/mines/v2Center?section=alternatives')">{{ t('权限关闭时的替代方式 ›') }}</button><button class="primary" @tap="go('/pagesA/mines/v2Center?section=messages')">{{ t('查看消息与服务连接 →') }}</button></template>
<template v-else-if="section==='wechat'||section==='association'"><V2WechatConnection :association="section==='association'"/></template><template v-else-if="section==='messages'"><V2MessageConnections/></template>
<template v-else-if="section==='reports'"><V2ReportRecords ref="reportPanel" @title="reportTitle=$event"/><button @tap="body">{{ t('先看已有身体记录 ›') }}</button></template>
<template v-else-if="section==='age'"><V2AgeCapability/></template>
<template v-else-if="section==='accessRecovery'"><V2AccessRecovery/></template><template v-else-if="section==='alternatives'"><V2PermissionAlternatives/></template><template v-else-if="section==='detectionGuide'"><V2DetectionGuide ref="detectionPanel" @title="reportTitle=$event" @back="back" @records="body"/></template><template v-else-if="section==='noRecords'"><V2NoRecords :date="diaryDate"/></template><template v-else><V2HelpFeedback/></template><button v-if="error" @tap="load">{{ t('重新读取') }}</button></view></template><view v-if="section==='plans'" class="plan-tabs"><button @tap="review=false">{{ t('小计划') }}</button><button @tap="go('/pagesA/mines/weekReview')">{{ t('周回顾') }}</button></view></view></template>
<style scoped>.page{min-height:100vh;background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}.content{padding:36rpx 46rpx}.heading{display:block;font-size:var(--v2-heading-size,40rpx);line-height:1.6;margin:32rpx 0}.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,27rpx);line-height:1.8;margin:24rpx 0}.row{display:flex;align-items:center;justify-content:space-between;gap:24rpx;min-height:52px;border-bottom:1rpx solid #dce5eb;font-size:var(--v2-body-size,28rpx)}.row text:last-child{color:#526b7c;text-align:right}button{background:transparent;color:#225b83;font-size:var(--v2-body-size,28rpx);line-height:1.6;min-height:44px;margin:24rpx 0;text-align:left}button::after{border:0}.primary{background:#d5e7f3;border-radius:26rpx;padding:26rpx;text-align:center}.plan-tabs{display:flex;justify-content:center;gap:40rpx;padding-bottom:40rpx}.feeling-options{display:flex;flex-wrap:wrap;gap:16rpx}.feeling-options button{padding:20rpx;background:#d5e7f3;border-radius:24rpx}.row{flex-wrap:wrap}.women-note{box-sizing:border-box;width:100%;min-height:220rpx;padding:24rpx;background:#f7fafb;border-radius:20rpx;font-size:var(--v2-body-size,30rpx);line-height:1.8;color:#163348}.feeling-options button.chosen{background:#225b83;color:#fff}.diary-record{overflow-wrap:anywhere}button[disabled]{opacity:.55}.privacy-group{display:flex;justify-content:space-between;align-items:center;gap:20rpx;min-height:100rpx;margin:0;padding:26rpx 0;border-bottom:1rpx solid #dce5eb;color:#163348;font-size:var(--v2-body-size,32rpx);box-sizing:border-box;flex-wrap:wrap}.permission-details{padding:0 20rpx;background:rgba(255,255,255,.5);border-radius:20rpx}.heading{font-weight:400}
</style>
