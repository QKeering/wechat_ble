<script setup lang="ts">
import { ref } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import V13Header from '@/appearance/V13Header.vue';
import { useAppearance } from '@/appearance/useAppearance';
import type { AppearanceTemplate } from '@/appearance/preferences';

const { template, applyTemplate } = useAppearance();
const selected = ref<AppearanceTemplate>(template.value);
const saving = ref(false);
onShow(() => { selected.value = template.value; });
const save = () => {
  if (saving.value) return;
  saving.value = true;
  try {
    applyTemplate(selected.value);
    uni.showToast({ title: '外观已切换', icon: 'success' });
    uni.navigateBack();
  } catch {
    uni.showToast({ title: '外观保存失败，请重试', icon: 'none' });
  } finally { saving.value = false; }
};
</script>

<template>
  <view class="v13-page appearance-page">
    <V13Header title="外观设置" back />
    <view class="v13-content">
      <text class="v13-heading">选一个喜欢的日常</text>
      <text class="v13-copy">两套外观，同一份健康记录。随时可以切换回来。</text>
      <view class="appearance-options">
        <view id="appearance-classic" class="appearance-option" :class="{ 'appearance-option--selected': selected === 'classic' }" role="radio" :aria-checked="selected === 'classic'" aria-label="经典外观" @tap="selected = 'classic'">
          <view class="appearance-preview appearance-preview--classic"><image class="appearance-preview__background" src="/static/images/bg01.png" mode="aspectFill" /><text class="appearance-preview__title">感知</text><view class="appearance-preview__card"><text>睡眠</text><text class="appearance-preview__placeholder">你的睡眠记录</text></view><view class="appearance-preview__card"><text>活动与生命体征</text></view></view>
          <view class="appearance-option__label"><text>经典外观</text><uv-icon :name="selected === 'classic' ? 'checkmark-circle-fill' : 'checkmark-circle'" :color="selected === 'classic' ? '#2459B8' : '#586A7D'" size="22" /></view>
          <text class="appearance-option__caption">熟悉的卡片与布局</text><text v-if="template === 'classic'" class="appearance-option__current">当前使用</text>
        </view>
        <view id="appearance-v13" class="appearance-option" :class="{ 'appearance-option--selected': selected === 'v13' }" role="radio" :aria-checked="selected === 'v13'" aria-label="轻刻 V13 外观" @tap="selected = 'v13'">
          <view class="appearance-preview appearance-preview--v13"><view class="appearance-preview__lake"><image class="appearance-preview__background" src="/static/appearance-v13/morning-lake.jpg" mode="aspectFill" /><text class="appearance-preview__title">轻刻</text><text class="appearance-preview__lake-copy">从昨晚，到今天</text></view><text class="appearance-preview__question">今天感觉怎么样？</text><text class="appearance-preview__small">给身体，多一点关注</text></view>
          <view class="appearance-option__label"><text>轻刻 V13</text><uv-icon :name="selected === 'v13' ? 'checkmark-circle-fill' : 'checkmark-circle'" :color="selected === 'v13' ? '#2459B8' : '#586A7D'" size="22" /></view>
          <text class="appearance-option__caption">晨间湖面 · 留白与轻阅读</text><text v-if="template === 'v13'" class="appearance-option__current">当前使用</text>
        </view>
      </view>
      <text class="v13-copy appearance-note">预览仅展示外观。切换后保留账号、戒指连接与健康数据；本机记住你的选择。</text>
      <button class="appearance-save" :disabled="saving" @tap="save">{{ selected === template ? '使用当前外观' : '使用此外观' }}</button>
    </view>
  </view>
</template>

<style scoped>
.appearance-options { display: grid; grid-template-columns: minmax(0,1fr) minmax(0,1fr); gap: 22rpx; margin-top: 48rpx; }
.appearance-option { position: relative; padding: 12rpx 12rpx 24rpx; border: 3rpx solid #dce3ea; border-radius: 28rpx; background: #fff; }
.appearance-option--selected { border-color: #2459b8; }
.appearance-preview { height: 410rpx; overflow: hidden; border-radius: 16rpx; pointer-events: none; }
.appearance-preview--classic { position: relative; padding: 24rpx 14rpx; box-sizing: border-box; background: #f1f3f6; }
.appearance-preview__background { position: absolute; width: 100%; height: 100%; top: 0; left: 0; }
.appearance-preview__title { position: relative; display: block; font-size: 27rpx; font-weight: 600; }
.appearance-preview__card { position: relative; background: #fff; border-radius: 24rpx; padding: 22rpx 14rpx; margin-top: 24rpx; font-size: 22rpx; }
.appearance-preview__placeholder { display: block; font-size: 21rpx; margin-top: 30rpx; color: #586a7d; }
.appearance-preview--v13 { background: #fbf9f5; }
.appearance-preview__lake { position: relative; overflow: hidden; min-height: 260rpx; padding: 24rpx 20rpx; box-sizing: border-box; border-radius: 0 0 12rpx 35rpx; background: #2459b8; color: #fff; }
.appearance-preview__lake-copy { position: relative; display: block; margin-top: 70rpx; font-size: 24rpx; font-family: 'Songti SC', serif; }
.appearance-preview__question { display: block; padding: 24rpx 16rpx 0; font-size: 23rpx; font-weight: 600; }
.appearance-preview__small { display: block; padding: 14rpx 16rpx; font-size: 20rpx; color: #586a7d; }
.appearance-option__label { display: flex; align-items: center; justify-content: space-between; gap: 8rpx; margin: 24rpx 4rpx 12rpx; font-size: 28rpx; font-weight: 600; }
.appearance-option__caption { font-size: 22rpx; color: #586a7d; line-height: 1.7; display: block; min-height: 72rpx; margin: 0 4rpx; }
.appearance-option__current { display: block; color: #2459b8; font-size: 22rpx; margin: 10rpx 4rpx 0; }
.appearance-note { margin-top: 32rpx !important; }
.appearance-save { width: 100%; min-height: 44px; line-height: 96rpx; margin: 48rpx 0 0; border-radius: 30rpx; background: #2459b8; color: #fff; font-size: 30rpx; }
.appearance-save::after { border: 0; }
</style>
