<script setup lang="ts">
import TiansuiActivityEntry from '@/components/TiansuiActivityEntry.vue';
const ringImage = '/static/images/mine/logo3.png';
import { useDisplayPreferences } from './displayPreferences';
const { displayStyle,motionClass}=useDisplayPreferences();
import V13Header from './V13Header.vue';
import { useI18n } from '@/i18n';
import { ref,computed,watch,onMounted,onUnmounted } from 'vue';
import {onShow} from '@dcloudio/uni-app';
import {useUserStore} from '@/stores/user';
const { t } = useI18n();
const showTools=ref(false),serviceCaption=ref(t('状态待核对'));
const user=useUserStore();let serviceRevision=0,serviceFlight='';
async function loadServiceStatus(){
 const token=user.token,owner=user.userInfo?.id,key=JSON.stringify([owner,token]);
 if(serviceFlight===key)return;const revision=++serviceRevision;
 if(!token||owner==null){serviceFlight='';serviceCaption.value=t('登录后查看');return;}
 serviceFlight=key;serviceCaption.value=t('正在读取…');
 const current=()=>revision===serviceRevision&&user.token===token&&user.userInfo?.id===owner;
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 try{uni.request({url:base+'/app/aiLab/status',method:'GET',timeout:15000,header:{Authorization:token,token},success:r=>{
  if(!current())return;const payload=r.data as any,status=payload?.data?.status;
  serviceCaption.value=r.statusCode===200&&payload?.code===200&&[-1,0,1,2].includes(status)?({'-1':t('未申请'),'0':t('审核中'),'1':t('已开放'),'2':t('未通过')} as Record<string,string>)[String(status)]:t('状态待核对');
 },fail:()=>{if(current())serviceCaption.value=t('状态待核对');},complete:()=>{if(revision===serviceRevision)serviceFlight='';}});}catch{if(current()){serviceCaption.value=t('状态待核对');serviceFlight='';}}
}
watch(()=>JSON.stringify([user.userInfo?.id,user.token]),loadServiceStatus,{flush:'sync'});
onMounted(loadServiceStatus);onShow(loadServiceStatus);onUnmounted(()=>{serviceRevision++;});
defineProps<{ nickname: string; connectedText: string; connected?: boolean; battery: string; loggedIn: boolean; version: string }>();
const emit = defineEmits<{ (e: 'navigate', path: string): void; (e: 'reconnect'): void }>();
type V13MineMenuItem = { title: string; icon: string; path: string; caption?: string; service?: boolean };
const menus = computed<V13MineMenuItem[]>(() => [
  { title: t('小轻服务'), icon: 'chat', caption: t('开放状态与服务入口'), path: '/pagesA/mines/aiService', service: true },
  { title: t('目标设置'), icon: 'setting', caption: t('睡眠、步数与活动目标'), path: '/pagesA/mines/setting' },
  { title: t('计划与提醒'), icon: 'calendar', path: '/pagesA/mines/v2Center?section=plans' },
  { title: t('亲友关怀'), icon: 'heart', caption: t('按授权共享'), path: '/pages/family/family' },
  { title: t('形象与显示'), icon: 'grid', caption: t('外观与阅读'), path: '/pagesA/mines/appearance' },
  { title: t('帮助与反馈'), icon: 'question-circle', path: '/pagesA/mines/v2Center?section=help' },
  { title: t('资料、隐私与权限'), icon: 'lock', path: '/pagesA/mines/v2Center?section=privacy' },
  { title: t('消息与微信连接'), icon: 'bell', path: '/pagesA/mines/v2Center?section=messages' },
]);
const tools = computed<V13MineMenuItem[]>(() => [
  { title: t('戒号识别'), icon: 'scan', path: '/pagesA/mines/ringSizeRecognition' },
  { title: t('在线反馈'), icon: 'edit-pen', path: '/pagesA/mines/onlineFeedback?source=mine_menu' }
]);
</script>

<template>
  <view :style="displayStyle" :class="motionClass" class="v13-page">
    <V13Header :title="t('我的')" />
    <view class="v13-content">

      <view class="v13-mine__profile" role="button" @tap="emit('navigate', loggedIn ? '/pagesA/mines/profile' : '/pages/login/login')">
        <uv-icon name="account" color="#526b7c" size="20"/><text class="v13-mine__name">{{ t('账户与登录') }}</text><text class="v13-mine__meta">{{ loggedIn ? nickname || t('已登录') : t('登录 / 注册') }}</text>
        <uv-icon name="arrow-right" color="#163348" size="15" />
      </view>
      <view class="v13-mine__ring" role="button" @tap="emit('navigate', '/pagesA/mines/device')">
        <image class="v13-mine__ring-image" :src="ringImage" mode="aspectFit"/>
        <view class="v13-mine__ring-info"><text class="v13-mine__label">{{ t('我的戒指') }}</text><text class="v13-mine__status">{{connectedText}}</text><text class="v13-mine__status">{{battery && connected ? t('电量 {battery}', { battery }) : t('电量尚未确认')}}</text></view>
        <uv-icon name="arrow-right" color="#526b7c" size="15"/>
      </view>
      <TiansuiActivityEntry />
      <view v-for="item in menus" :key="item.path" class="v13-row" role="button" @tap="emit('navigate', item.path)"><uv-icon :name="item.icon" color="#526b7c" size="20"/><text class="v13-mine__label">{{ item.title }}</text><text v-if="item.caption" class="v13-mine__meta">{{ item.service ? serviceCaption : item.caption }}</text><uv-icon name="arrow-right" color="#102640" size="15" /></view>
      <button class="v13-mine__tools-toggle" :aria-expanded="showTools" @tap="showTools=!showTools"><text>{{ t('更多工具与设置') }}</text><uv-icon :name="showTools?'arrow-up':'arrow-down'" color="#163348" size="15"/></button>
      <view v-if="showTools" class="v13-mine__tools">
        <view v-for="item in tools" :key="item.path" class="v13-row" role="button" @tap="emit('navigate',item.path)"><uv-icon :name="item.icon" color="#526b7c" size="20"/><view class="v13-mine__tool-label"><text>{{item.title}}</text><text v-if="item.caption" class="v13-row__caption">{{item.caption}}</text></view><uv-icon name="arrow-right" color="#163348" size="15"/></view>
        <view class="v13-mine__connection-actions"><button @tap="emit('reconnect')">{{ t('重新连接当前戒指') }}</button><button @tap="emit('navigate','/pagesA/mines/connectDevice')">{{ t('连接新戒指') }}</button></view>
      </view>
      <text class="v13-mine__version">{{ version }}</text>
    </view>
  </view>
</template>

<style scoped>
.v13-page{background:linear-gradient(160deg,#e0edf4,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}
.v13-mine__profile{display:flex;align-items:center;justify-content:space-between;gap:20rpx;border-bottom:1rpx solid #dce5eb}.v13-mine__name{font-size:var(--v2-body-size,32rpx);font-weight:400}.v13-mine__ring{margin:0}
.v13-mine__tools-toggle{display:flex;align-items:center;justify-content:space-between;width:100%;gap:20rpx;min-height:48px;line-height:1.7;font-size:var(--v2-body-size,32rpx);color:#225b83;background:transparent;border-radius:0;margin:28rpx 0 0;padding:18rpx 0;text-align:left}.v13-mine__tools-toggle::after{border:0}
.v13-mine__connection-actions{display:flex;flex-wrap:wrap;gap:18rpx;padding:24rpx 0}.v13-mine__connection-actions button{margin:0;background:#d5e7f3;color:#225b83;border-radius:24rpx;font-size:var(--v2-caption-size,26rpx);min-height:44px;line-height:1.7;padding:20rpx 24rpx;white-space:normal;max-width:100%;box-sizing:border-box}
.v13-mine__version{display:block;margin-top:32rpx;color:#526b7c;text-align:center;font-size:var(--v2-caption-size,26rpx);line-height:1.8;overflow-wrap:anywhere}

.v13-content>.v13-heading{font-weight:400;margin:56rpx 0 64rpx;line-height:1.6}
.v13-mine__profile,.v13-mine__ring>.v13-row,.v13-content>.v13-row{column-gap:20rpx;row-gap:8rpx;flex-wrap:nowrap;padding:26rpx 0;min-height:100rpx;box-sizing:border-box}
.v13-mine__name,.v13-mine__label{flex:1 1 0;min-width:0;overflow-wrap:anywhere;line-height:1.7}
.v13-mine__meta{flex:0 1 auto;max-width:38%;min-width:0;text-align:right;font-size:var(--v2-caption-size,26rpx);color:#526b7c;line-height:1.7;overflow-wrap:anywhere}
</style>

<style scoped>.v13-mine__ring{display:flex;align-items:center;gap:24rpx;padding:28rpx 0;margin:20rpx 0;border-radius:0;background:transparent}.v13-mine__ring-image{width:160rpx;height:160rpx;flex-shrink:0}.v13-mine__ring-info{flex:1;min-width:0}.v13-mine__ring-info text{display:block;overflow-wrap:anywhere}.v13-mine__status{font-size:var(--v2-caption-size,26rpx);line-height:1.8;color:#526b7c;margin-top:8rpx}.v13-mine__tool-label{flex:1;min-width:0}.v13-mine__tools .v13-row{gap:20rpx}</style>
