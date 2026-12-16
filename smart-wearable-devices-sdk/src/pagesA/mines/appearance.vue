<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { ref } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { useDisplayPreferences } from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import V13Header from '@/appearance/V13Header.vue';
import V2XiaoqingManage from './components/V2XiaoqingManage.vue';
import { useAppearance } from '@/appearance/useAppearance';
import { useI18n } from '@/i18n';
import type { AppearanceTemplate } from '@/appearance/preferences';

const { template, applyTemplate } = useAppearance();
const { t } = useI18n();
const selected = ref<AppearanceTemplate>(template.value);
const saving = ref(false);
const dirty=ref(false);
function restoreSelection(){if(!dirty.value&&!saving.value)selected.value=template.value;}
function chooseTemplate(value:AppearanceTemplate){if(saving.value)return;selected.value=value;dirty.value=true;}
onShow(restoreSelection);
const openDisplay=()=>uni.navigateTo({url:'/pagesA/mines/display'});
function back(){const fallback=()=>uni.switchTab({url:'/pages/mine/mine'});try{if(getCurrentPages().length<=1){fallback();return;}uni.navigateBack({fail:fallback});}catch{fallback();}}
const save = () => {
  if (saving.value) return;
  saving.value = true;
  try {
    applyTemplate(selected.value);
    dirty.value=false;
    uni.showToast({ title: t('外观已切换'), icon: 'success' });
    back();
  } catch {
    uni.showToast({ title: t('外观保存失败，请重试'), icon: 'none' });
  } finally { saving.value = false; }
};
</script>

<template>
  <view :style="displayStyle" :class="motionClass" class="v13-page appearance-page">
    <V13Header :title="t('形象与显示')" back :back-action="back" />
    <view class="v13-content">
      <text class="v13-heading">{{ t('选一个喜欢的日常') }}</text>
      <text class="v13-copy">{{ t('两套外观，同一份健康记录。随时可以切换回来。') }}</text>
      <view class="appearance-options" role="radiogroup" :aria-label="t('小程序外观模板')">
        <view id="appearance-classic" class="appearance-option" :class="{ 'appearance-option--selected': selected === 'classic' }" role="radio" :aria-checked="selected === 'classic'" :aria-label="t('经典外观')" @tap="chooseTemplate('classic')">
          <view class="appearance-preview appearance-preview--classic"><image class="appearance-preview__background" src="/static/images/bg01.png" mode="aspectFill" /><text class="appearance-preview__title">{{ t('感知') }}</text><view class="appearance-preview__card"><text>{{ t('睡眠') }}</text><text class="appearance-preview__placeholder">{{ t('你的睡眠记录') }}</text></view><view class="appearance-preview__card"><text>{{ t('活动与生命体征') }}</text></view></view>
          <view class="appearance-option__label"><text>{{ t('经典外观') }}</text><uv-icon :name="selected === 'classic' ? 'checkmark-circle-fill' : 'checkmark-circle'" :color="selected === 'classic' ? '#2459B8' : '#586A7D'" size="22" /></view>
          <text class="appearance-option__caption">{{ t('熟悉的卡片与布局') }}</text><text v-if="template === 'classic'" class="appearance-option__current">{{ t('当前使用') }}</text>
        </view>
        <view v-if="false" id="appearance-v13" class="appearance-option" :class="{ 'appearance-option--selected': selected === 'v13' }" role="radio" :aria-checked="selected === 'v13'" :aria-label="t('轻刻 V.2 外观')" @tap="chooseTemplate('v13')">
          <view class="appearance-preview appearance-preview--v13"><view class="appearance-preview__lake"><image class="appearance-preview__background" src="/static/appearance-v13/morning-lake.jpg" mode="aspectFill" /><text class="appearance-preview__title">{{ t('轻刻') }}</text><text class="appearance-preview__lake-copy">{{ t('从昨晚，到今天') }}</text></view><text class="appearance-preview__question">{{ t('今天感觉怎么样？') }}</text><text class="appearance-preview__small">{{ t('给身体，多一点关注') }}</text></view>
          <view class="appearance-option__label"><text>{{ t('轻刻 V.2') }}</text><uv-icon :name="selected === 'v13' ? 'checkmark-circle-fill' : 'checkmark-circle'" :color="selected === 'v13' ? '#2459B8' : '#586A7D'" size="22" /></view>
          <text class="appearance-option__caption">{{ t('晨间湖面 · 留白与轻阅读') }}</text><text v-if="template === 'v13'" class="appearance-option__current">{{ t('当前使用') }}</text>
        </view>
      </view>
      <text class="v13-copy appearance-note">{{ t('预览仅展示外观。切换后保留账号、戒指连接与健康数据；本机记住你的选择。') }}</text>
      <V2XiaoqingManage appearance/><text class="v13-copy">{{ t('三个形象，同一个小轻。形象选择不改变服务资格、资料范围或长期记忆。') }}</text>
      <button class="display-entry" @tap="openDisplay">{{ t('文字大小与减少动态 ›') }}</button>
      <button class="appearance-save" :disabled="saving" @tap="save">{{ selected === template ? t('使用当前外观') : t('使用此外观') }}</button>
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
.appearance-page .v13-heading{font-weight:400}.v13-page.appearance-page{background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx)}</style>

<style scoped>.appearance-page{background:linear-gradient(180deg,#e9f2f6,#f9fbfc)}.appearance-option{border:0;background:#f6fafb;box-shadow:none}.appearance-option--selected{background:#dfeef4}.appearance-preview__lake{border-radius:24rpx;margin:10rpx;color:#24485c;background:#dcebf2}.appearance-preview__lake-copy{font-family:inherit}.appearance-options{margin-bottom:40rpx}.reading-options{display:flex;flex-wrap:wrap;gap:16rpx;margin:24rpx 0}.reading-options button{font-size:26rpx;background:#f4f8fb;color:#24485c}.reading-options button.chosen{background:#dcebf2}.appearance-save{background:#dcebf2;color:#24485c}.appearance-page .v13-heading{font-size:var(--v2-heading-size,44rpx)}
</style>

<style scoped>.display-entry{background:transparent;color:#225b83;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;text-align:left}.display-entry::after{border:0}</style>

<style scoped>
.appearance-option__label{font-size:var(--v2-body-size,32rpx);line-height:1.7;align-items:flex-start;overflow-wrap:anywhere}
.appearance-option__label>text{min-width:0;flex:1}
.appearance-option__caption,.appearance-option__current{font-size:var(--v2-caption-size,26rpx);line-height:1.8;overflow-wrap:anywhere}
.appearance-save{font-size:var(--v2-body-size,32rpx);line-height:1.7;padding:24rpx;white-space:normal;box-sizing:border-box}
</style>
