<script setup>
import '@/pagesA/mines/i18n/pack';
import { useI18n, usePageTitle } from '@/i18n';
import { useAppearancePage } from '@/appearance/useAppearance';
const { t } = useI18n();
usePageTitle(() => t('修改昵称'));
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { ref } from 'vue';
import { onLoad } from '@dcloudio/uni-app';
import { useUserStore } from '@/stores/user';

const userStore = useUserStore();
const nickName = ref('');
const saving = ref(false);

const decodeRouteParam = (value = '') => {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
};

const updateUserNickName = async () => {
  const nextNickName = nickName.value.trim();
  if (!nextNickName) {
    return uni.showToast({
      title: t('请输入昵称'),
      icon: 'error'
    });
  }
  if (saving.value) return;
  saving.value = true;
  try {
    await userStore.refreshUserInfo({
      nickName: nextNickName
    });
    nickName.value = nextNickName;
    uni.showToast({
      title: t('修改成功'),
      icon: 'success'
    });
    uni.navigateBack();
  } catch {
    uni.showToast({
      title: t('保存失败，请稍后再试'),
      icon: 'none'
    });
  } finally {
    saving.value = false;
  }
};

onLoad((e) => {
  nickName.value = decodeRouteParam(e.nickName || '');
});
</script>

<template>
  <view class="p-30" :class="[{ 'v13-page v13-subpage v13-mine-detail': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <view class="bg-white p-40 r-50">
      <uv-input maxlength="20" border="none" :placeholder="t('请输入内容')" v-model="nickName" :customStyle="{ fontSize: '36rpx' }"></uv-input>
    </view>
    <view class="footer p-30">
      <uv-button
        :text="t('保存')"
        :color="isV13 ? '#2459B8' : '#2E70FC'"
        :customTextStyle="{ 'font-size': '36rpx' }"
        :customStyle="{
          'border-radius': '50rpx',
          padding: '64rpx 0',
          'box-shadow': '0 8rpx 20rpx 0 #2e70fc80'
        }"
        :disabled="saving"
        @click="updateUserNickName"
      ></uv-button>
      <uv-safe-bottom></uv-safe-bottom>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.footer {
  position: fixed;
  bottom: 0;
  left: 0;
  width: 100%;
  box-sizing: border-box;
}
</style>
