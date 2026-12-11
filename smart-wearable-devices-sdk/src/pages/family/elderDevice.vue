<script setup lang="ts">
import '@/pages/family/i18n/pack';
import { useI18n } from '@/i18n';
import { useAppearancePage } from '@/appearance/useAppearance';
import V13Header from '@/appearance/V13Header.vue';
const { t } = useI18n();
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { computed, ref,watch } from 'vue';
import {validFamilyRows} from './familyContract';
import {elderBoundSnapshot,elderBatteryText,elderSyncText} from './elderSummary';
import { onPullDownRefresh, onShow,onUnload } from '@dcloudio/uni-app';
import { getBindInfo } from '@/common/api/device';
import { getFamilyGuardians, type FamilyGuardian } from '@/common/api/family';
import { getBoundRingIdentity, hasBoundRingIdentity } from '@/utils/ringBinding';
import { useRingBusinessData } from '@/composables/useRingBusinessData';
import { useUserStore } from '@/stores/user';

const loading = ref(false);
const boundDevice = ref<any>(null);
const guardians = ref<FamilyGuardian[]>([]);
const ring = useRingBusinessData();
const userStore = useUserStore();

const bindingReady=ref(false),guardiansReady=ref(false);let readRevision=0,active=true;
const owner=()=>JSON.stringify([userStore.userInfo?.id,userStore.token]);
const device=computed(()=>elderBoundSnapshot(bindingReady.value?boundDevice.value:null,ring.deviceInfo.value,ring.metrics.value,ring.isConnected.value&&ring.businessDataAgeMs.value!==null&&!ring.isBusinessDataStale.value));
const deviceIdentity=computed(()=>getBoundRingIdentity(device.value)||'');
const hasDevice=computed(()=>bindingReady.value&&hasBoundRingIdentity(device.value));
const deviceName=computed(()=>typeof device.value?.deviceName==='string'&&device.value.deviceName||typeof device.value?.name==='string'&&device.value.name||t('智能穿戴设备'));
const lastSyncText=computed(()=>elderSyncText(device.value));
const batteryValue=computed(()=>{const value=device.value?.battery??device.value?.electricity??device.value?.power;if(typeof value!=='number'&&(typeof value!=='string'||!value.trim()))return null;const parsed=Number(value);return Number.isFinite(parsed)&&parsed>=0&&parsed<=100?parsed:null;});
const batteryText=computed(()=>elderBatteryText(device.value));
const statusText=computed(()=>!userStore.token?t('登录后查看设备'):!bindingReady.value?t('设备绑定状态待核对'):!hasDevice.value?t('当前未读取到绑定设备'):batteryValue.value!==null&&batteryValue.value<=20?t('记录电量较低，请核对设备'):t('已读取绑定记录，连接与同步另行核对'));
const statusClass=computed(()=>batteryValue.value!==null&&batteryValue.value<=20?'danger':'warn');
const helperText=computed(()=>!guardiansReady.value?t('共享关系尚未核对，请到共享管理页查看。'):guardians.value.length?t('已关联{count}位家人，可查看项目以当前共享授权为准。', { count: guardians.value.length }):t('当前没有已确认的共享关系。'));
const fetchData=async()=>{
 const id=++readRevision,session=owner();loading.value=true;bindingReady.value=false;guardiansReady.value=false;
 if(!userStore.token){boundDevice.value=null;guardians.value=[];loading.value=false;return;}
 try{const [binding,shared]=await Promise.allSettled([getBindInfo(),getFamilyGuardians()]);if(!active||id!==readRevision||session!==owner())return;
 boundDevice.value=binding.status==='fulfilled'?binding.value:null;bindingReady.value=binding.status==='fulfilled'&&!!boundDevice.value&&typeof boundDevice.value==='object'&&!Array.isArray(boundDevice.value);
 guardiansReady.value=shared.status==='fulfilled'&&validFamilyRows(shared.value,'guardians');guardians.value=guardiansReady.value&&shared.status==='fulfilled'?shared.value:[];
 }finally{if(active&&id===readRevision)loading.value=false;}
};
watch(owner,()=>{readRevision++;boundDevice.value=null;guardians.value=[];bindingReady.value=false;guardiansReady.value=false;void fetchData();},{flush:'sync'});
onUnload(()=>{active=false;readRevision++;});

const syncDevice = () => {
  if(!userStore.token){uni.navigateTo({url:'/pages/login/login'});return;}
  if(!bindingReady.value){void fetchData();return;}
  if (!hasDevice.value) {
    uni.showModal({
      title: t('还没有绑定设备'),
        content: t('请让子女先在亲友共享里帮您绑定设备。绑定后，您只需要佩戴设备并打开小程序同步。'),
      confirmText: t('联系家人'),
      cancelText: t('知道了'),
      success: (res) => {
        if (res.confirm) {
          uni.navigateTo({ url: '/pages/family/inviteList' });
        }
      }
    });
    return;
  }
  uni.navigateTo({ url: '/pagesA/healths/deviceData' });
};

const openShareManage = () => {
  uni.navigateTo({ url: '/pages/family/shareManage' });
};

onShow(fetchData);

onPullDownRefresh(async () => {
  try {
    await fetchData();
  } finally {
    uni.stopPullDownRefresh();
  }
});
</script>

<template>
  <view class="page" :class="[{ 'v13-page v13-subpage v13-family': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <V13Header v-if="isV13" :title="t('我的设备')" back />
    <uv-navbar v-else placeholder :title="t('我的设备')" bgColor="#f1f3f6"></uv-navbar>

    <view class="status-card" :class="statusClass">
      <view class="eyebrow">{{ t('设备状态') }}</view>
      <view class="status-title">{{ loading ? t('正在读取绑定记录') : statusText }}</view>
      <view class="status-desc">{{ !bindingReady ? t('绑定、连接和完整同步状态需分别核对。') : t('绑定记录不代表已连接，请到设备页核对读取和上传状态。') }}</view>
    </view>

    <view class="device-card">
      <view class="device-name">{{ !bindingReady ? t('设备状态待核对') : hasDevice ? deviceName : t('未读取到绑定设备') }}</view>
          <view class="device-id">{{ !bindingReady ? t('登录并读取绑定信息后再核对设备') : hasDevice ? deviceIdentity : t('可在亲友共享中核对设备绑定') }}</view>
      <view class="info-row">
        <view class="info-label">{{ t('同步记录') }}</view>
        <view class="info-value">{{ lastSyncText }}</view>
      </view>
      <view class="info-row">
        <view class="info-label">{{ t('设备电量') }}</view>
        <view class="info-value" :class="{ danger: batteryValue != null && batteryValue <= 20 }">{{ batteryText }}</view>
      </view>
    </view>

    <view class="guide-card">
      <view class="guide-title">{{ t('怎么使用') }}</view>
      <view class="guide-line">{{ t('1. 每天佩戴设备。') }}</view>
      <view class="guide-line">{{ t('2. 进入设备页，核对连接后再选择同步。') }}</view>
      <view class="guide-line">{{ t('3. 读取、上传和共享状态分别核对。') }}</view>
      <view class="guide-note">{{ t('健康提醒只作日常照护参考，不作为医疗诊断。') }}</view>
    </view>

    <view class="family-card" @click="openShareManage">
      <view class="family-title">{{ t('家人协助') }}</view>
      <view class="family-desc">{{ helperText }}</view>
      <view class="family-action">{{ t('查看共享对象与项目') }}</view>
    </view>

    <view class="bottom-action">
      <uv-button
        :text="!userStore.token ? t('登录后查看设备') : !bindingReady ? t('重新读取设备状态') : hasDevice ? t('核对设备与同步') : t('查看设备绑定说明')"
        :color="hasDevice ? '#2E70FC' : '#16A34A'"
        :customStyle="{ height: '116rpx' }"
        :customTextStyle="{ fontSize: '40rpx', fontWeight: 800 }"
        @click="syncDevice"
      />
    </view>
  </view>
</template>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  background: #f1f3f6;
  padding: 0 30rpx 60rpx;
  box-sizing: border-box;
}
.status-card,
.device-card,
.guide-card,
.family-card {
  margin-top: 28rpx;
  padding: 36rpx;
  border-radius: 24rpx;
  background: #ffffff;
}
.status-card.good {
  background: #eefaf3;
}
.status-card.warn {
  background: #fff8e8;
}
.status-card.danger {
  background: #fff0f0;
}
.eyebrow {
  font-size: 30rpx;
  color: #6b7280;
}
.status-title {
  margin-top: 12rpx;
  font-size: 52rpx;
  font-weight: 900;
  color: #111827;
  line-height: 1.2;
}
.status-desc,
.device-id,
.guide-note,
.family-desc {
  margin-top: 16rpx;
  font-size: 30rpx;
  color: #4b5563;
  line-height: 1.6;
}
.device-name,
.guide-title,
.family-title {
  font-size: 38rpx;
  font-weight: 800;
  color: #111827;
}
.info-row {
  display: flex;
  justify-content: space-between;
  gap: 24rpx;
  padding-top: 26rpx;
  margin-top: 26rpx;
  border-top: 2rpx solid #eef2f7;
}
.info-label {
  flex-shrink: 0;
  font-size: 32rpx;
  color: #6b7280;
}
.info-value {
  min-width: 0;
  font-size: 32rpx;
  font-weight: 700;
  color: #111827;
  text-align: right;
  line-height: 1.5;
}
.info-value.danger {
  color: #dc2626;
}
.guide-line {
  margin-top: 18rpx;
  font-size: 34rpx;
  color: #111827;
  line-height: 1.5;
}
.guide-note {
  padding: 18rpx 22rpx;
  border-radius: 18rpx;
  background: #f9fafb;
}
.family-card {
  border: 2rpx solid #dbeafe;
}
.family-action {
  margin-top: 18rpx;
  font-size: 32rpx;
  font-weight: 800;
  color: #2e70fc;
}
.bottom-action {
  margin-top: 34rpx;
}
</style>
