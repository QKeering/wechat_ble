<script setup lang="ts">
import { computed, ref } from 'vue';
import V13Header from './V13Header.vue';
import { optionalNumber } from './preferences';

const props = defineProps<{ sleepMinutes: number; goalMinutes?: number | null; date: string; status: string; suspicious?: boolean; showCycle?: boolean }>();
const emit = defineEmits<{ (e: 'sleep'): void; (e: 'body'): void; (e: 'connect'): void; (e: 'cycle'): void }>();
const feeling = ref('');
const hasSleep = computed(() => props.sleepMinutes > 0 && !props.suspicious);
const dateLabel = computed(() => {
  const match = props.date.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return match ? `${Number(match[2])}月${Number(match[3])}日` : props.date;
});
const difference = computed(() => {
  const goal = optionalNumber(props.goalMinutes);
  if (!hasSleep.value || !goal) return '记录来自戒指同步';
  const delta = Math.round(props.sleepMinutes - goal);
  return delta === 0 ? '与设置的睡眠目标一致' : `比睡眠目标${delta < 0 ? '少' : '多'}${Math.abs(delta)}分钟`;
});
const title = computed(() => props.suspicious ? '这次记录，还需要确认' : hasSleep.value ? '昨晚的睡眠，留在这里' : '新的一天，从了解自己开始');
</script>

<template>
  <view class="v13-page v13-today">
    <view class="v13-today__hero">
      <image class="v13-today__lake" src="/static/appearance-v13/morning-lake.jpg" mode="aspectFill" />
      <view class="v13-today__shade" />
      <view class="v13-today__foreground">
        <V13Header title="轻刻" inverse />
        <view class="v13-today__intro">
          <text class="v13-today__date">{{ dateLabel }}</text>
          <view class="v13-today__status" role="button" @tap="emit('connect')"><text>{{ status }}</text><uv-icon name="arrow-right" color="#ffffff" size="11" /></view>
        </view>
        <view class="v13-today__record">
          <text class="v13-today__eyebrow">今日重点</text>
          <text class="v13-today__title">{{ title }}</text>
          <view v-if="hasSleep" class="v13-today__duration"><text>{{ Math.floor(sleepMinutes / 60) }}</text><text class="v13-today__unit">小时</text><text>{{ Math.round(sleepMinutes) % 60 }}</text><text class="v13-today__unit">分</text></view>
          <view v-else class="v13-today__duration v13-today__duration--empty">{{ suspicious ? '数据待确认' : '等待同步' }}</view>
          <text class="v13-today__reference">{{ hasSleep ? difference : '连接戒指后，查看你的真实记录' }}</text>
          <button class="v13-today__button" @tap="hasSleep ? emit('sleep') : emit('connect')">{{ hasSleep ? '查看这次记录' : '查看戒指连接' }} <uv-icon name="arrow-right" color="#102640" size="15" /></button>
        </view>
      </view>
    </view>
    <view class="v13-today__content">
      <text class="v13-heading">今天感觉怎么样？</text>
      <text class="v13-copy">先给自己一点时间，听听身体的感受。</text>
      <view class="v13-today__feelings">
        <button v-for="item in ['还好', '有些累', '想休息一下']" :key="item" :class="{ selected: feeling === item }" @tap="feeling = feeling === item ? '' : item">{{ item }}</button>
      </view>
      <text v-if="feeling" class="v13-copy v13-today__response">{{ feeling === '还好' ? '按自己的节奏，开始今天。' : '今天可以慢一点，给自己留些余地。' }}</text>
      <view class="v13-today__body" role="button" @tap="emit('body')"><view><text class="v13-today__body-title">从昨晚，到今天</text><text class="v13-copy">查看睡眠、生命体征与活动记录</text></view><uv-icon name="arrow-right" color="#2459B8" size="18" /></view>
      <view v-if="showCycle" class="v13-row" role="button" @tap="emit('cycle')"><view><text>生理周期</text><text class="v13-row__caption">查看或记录自己的周期</text></view><uv-icon name="arrow-right" color="#2459B8" size="16" /></view>
    </view>
  </view>
</template>

<style scoped>
.v13-today__hero { position: relative; overflow: hidden; min-height: 890rpx; border-radius: 0 0 100rpx 28rpx; color: #fff; background: #24486d; }
.v13-today__lake,.v13-today__shade { position: absolute; width: 100%; height: 100%; top: 0; left: 0; }
.v13-today__shade { background: linear-gradient(180deg,rgba(10,32,61,.12),rgba(8,26,49,.08) 35%,rgba(8,26,49,.75)); }
.v13-today__foreground { position: relative; z-index: 1; }
.v13-today__intro { padding: 12rpx 46rpx; display: flex; align-items: center; justify-content: space-between; gap: 20rpx; }
.v13-today__date,.v13-today__status { font-size: 25rpx; line-height: 1.6; }
.v13-today__status { display: flex; align-items: center; gap: 10rpx; min-height: 44px; }
.v13-today__record { padding: 104rpx 46rpx 52rpx; }
.v13-today__eyebrow { font-size: 24rpx; letter-spacing: 4rpx; display: block; }
.v13-today__title { font-size: 46rpx; font-family: 'Songti SC', 'SimSun', serif; font-weight: 600; display: block; margin-top: 26rpx; line-height: 1.5; }
.v13-today__duration { font-family: Georgia, 'Times New Roman', serif; font-size: 82rpx; line-height: 1.3; margin-top: 38rpx; font-variant-numeric: tabular-nums; }
.v13-today__unit { font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif; font-size: 30rpx; margin: 0 6rpx; }
.v13-today__duration--empty { font-family: inherit; font-size: 64rpx; }
.v13-today__reference { display: block; font-size: 25rpx; margin-top: 12rpx; }
.v13-today__button { display: flex; width: fit-content; align-items: center; gap: 16rpx; margin: 42rpx 0 0; padding: 0 34rpx; min-height: 44px; background: #edf2f5; color: #102640; border-radius: 48rpx; font-size: 27rpx; font-weight: 600; }
.v13-today__button::after { border: 0; }
.v13-today__content { padding: 58rpx 46rpx 48rpx; }
.v13-today__feelings { display: flex; gap: 16rpx; margin: 24rpx 0; flex-wrap: wrap; }
.v13-today__feelings button { margin: 0; padding: 0 26rpx; min-height: 44px; line-height: 44px; border-radius: 26rpx; color: #102640; background: #edf0ef; font-size: 26rpx; }
.v13-today__feelings button::after { border: 0; }
.v13-today__feelings button.selected { background: #dfe8f5; color: #2459b8; box-shadow: inset 0 0 0 2rpx #2459b8; }
.v13-today__response { padding-bottom: 24rpx; }
.v13-today__body { display: flex; align-items: center; justify-content: space-between; gap: 18rpx; padding: 26rpx 30rpx; margin-top: 22rpx; border-radius: 24rpx; background: #eaf0f3; }
.v13-today__body-title { font-size: 30rpx; font-weight: 600; display: block; }
</style>
