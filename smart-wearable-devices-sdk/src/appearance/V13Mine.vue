<script setup lang="ts">
import V13Header from './V13Header.vue';
defineProps<{ nickname: string; connectedText: string; battery: string; loggedIn: boolean; version: string }>();
const emit = defineEmits<{ (e: 'navigate', path: string): void; (e: 'reconnect'): void }>();
const menus = [
  { title: '外观设置', caption: '经典外观 / 轻刻 V13', path: '/pagesA/mines/appearance' },
  { title: '功能与目标', caption: '睡眠、活动与采集设置', path: '/pagesA/mines/setting' },
  { title: '亲友关怀', path: '/pages/family/family' },
  { title: '使用指南', path: '/pagesA/mines/guide' },
  { title: '戒号识别', path: '/pagesA/mines/ringSizeRecognition' },
  { title: '在线反馈', path: '/pagesA/mines/onlineFeedback?source=mine_menu' }
];
</script>

<template>
  <view class="v13-page">
    <V13Header title="我的" />
    <view class="v13-content">
      <text class="v13-heading">把日常，调成适合你的样子</text>
      <view class="v13-mine__profile" role="button" @tap="emit('navigate', loggedIn ? '/pagesA/mines/profile' : '/pages/login/login')">
        <view><text class="v13-mine__name">{{ loggedIn ? nickname || '轻刻用户' : '登录 / 注册' }}</text><text class="v13-copy">你的记录，按自己的节奏看</text></view>
        <uv-icon name="account" color="#2459B8" size="32" />
      </view>
      <view class="v13-mine__ring">
        <view class="v13-row" role="button" @tap="emit('navigate', '/pagesA/mines/device')"><view><text>我的戒指</text><text class="v13-row__caption">{{ connectedText }}{{ battery && connectedText.includes('已连接') ? ` · 电量${battery}` : '' }}</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
        <view class="v13-mine__connection-actions"><button @tap="emit('reconnect')">重新连接</button><button @tap="emit('navigate', '/pagesA/mines/connectDevice')">连接新戒指</button></view>
      </view>
      <view v-for="item in menus" :key="item.path" class="v13-row" role="button" @tap="emit('navigate', item.path)"><view><text>{{ item.title }}</text><text v-if="item.caption" class="v13-row__caption">{{ item.caption }}</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
      <text class="v13-mine__version">{{ version }}</text>
    </view>
  </view>
</template>

<style scoped>
.v13-mine__profile { display: flex; align-items: center; justify-content: space-between; gap: 20rpx; padding: 64rpx 0 46rpx; }
.v13-mine__name { font-size: 34rpx; font-weight: 600; }
.v13-mine__ring { margin: 0 0 18rpx; }
.v13-mine__connection-actions { display: flex; gap: 20rpx; padding: 20rpx 0 30rpx; }
.v13-mine__connection-actions button { margin: 0; color: #2459b8; background: #e6eef8; font-size: 24rpx; min-height: 44px; line-height: 44px; padding: 0 26rpx; border-radius: 24rpx; }
.v13-mine__connection-actions button::after { border: 0; }
.v13-mine__version { display: block; margin-top: 50rpx; color: #586a7d; font-size: 23rpx; text-align: center; }
</style>
