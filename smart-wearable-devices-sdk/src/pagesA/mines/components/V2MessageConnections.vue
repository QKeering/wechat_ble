<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref} from 'vue';
import { useI18n } from '@/i18n';
import V2ReminderList from './V2ReminderList.vue';
const { t } = useI18n();
const toolsOpen=ref(false);
const go=(url:string)=>uni.navigateTo({url});
</script>
<template>
 <view>
  <text class="heading">{{ t('提醒与继续聊，') }}<br/>{{ t('由你分别选择。') }}</text>
  <V2ReminderList/>
  <button class="row" @tap="go('/pagesA/mines/v2Center?section=wechat')"><text>{{ t('在微信里继续聊') }}</text><text>{{ t('查看连接状态 ›') }}</text></button>
  <button class="row" @tap="go('/pagesA/mines/v2Center?section=association')"><text>{{ t('账号关联与范围') }}</text><text>{{ t('核对本次范围 ›') }}</text></button>
  <text class="copy">{{ t('没有默认订阅，也不承诺无限主动推送。提醒选择、微信许可、发送与送达分别核对。') }}</text>
  <button class="tools" :aria-expanded="toolsOpen" @tap="toolsOpen=!toolsOpen">{{ t('相关设置与记录') }} {{toolsOpen?'⌃':'⌄'}}</button>
  <view v-if="toolsOpen">
   <button @tap="go('/pagesA/mines/v2Center?section=plans')">{{ t('查看计划与回顾 ›') }}</button>
   <button @tap="go('/pagesA/mines/v2Center?section=privacy')">{{ t('管理权限与隐私 ›') }}</button>
   <button @tap="go('/pagesA/mines/device')">{{ t('查看设备连接 ›') }}</button>
   <text class="copy">{{ t('保存计划不等于订阅或收到通知。打开微信客服不等于账号关联，也不会自动发送健康记录。') }}</text>
  </view>
 </view>
</template>
<style scoped>
.heading{display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;font-weight:400;margin:32rpx 0 64rpx;color:#163348}
.row{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:18rpx;border-bottom:1rpx solid #dce5eb;padding:26rpx 0;min-height:100rpx;box-sizing:border-box;overflow-wrap:anywhere}.row text:last-child{color:#526b7c}
.copy{display:block;font-size:var(--v2-caption-size,26rpx);line-height:1.8;color:#526b7c;margin:24rpx 0}
button{background:transparent;color:#225b83;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;text-align:left;margin:0;padding:24rpx 0}button::after{border:0}.tools{margin-top:28rpx}
</style>
