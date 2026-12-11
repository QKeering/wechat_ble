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
import {useUserStore} from '@/stores/user';
import {validFamilyRows,guardianSharingState} from './familyContract';
import {elderMetricRows,elderBatteryText,elderSyncText} from './elderSummary';
import { onPullDownRefresh, onShow,onUnload } from '@dcloudio/uni-app';
import { getVitalSign, getSleepOverview, getMotionOverview } from '@/common/api/homeDetail';
import { getBindInfo } from '@/common/api/device';
import { getFamilyGuardians, getFamilyInvites, type FamilyGuardian, type FamilyInvite } from '@/common/api/family';
import { hasBoundRingIdentity } from '@/utils/ringBinding';

const user=useUserStore(),owner=()=>JSON.stringify([user.userInfo?.id,user.token]);let readRevision=0,active=true;
const deviceReady=ref(false),guardiansReady=ref(false);
const loading = ref(false);
const vital = ref<any>(null);
const sleep = ref<any>(null);
const motion = ref<any>(null);
const device = ref<any>(null);
const guardians = ref<FamilyGuardian[]>([]);
const invites = ref<FamilyInvite[]>([]);
const hasDeviceBinding = computed(() => hasBoundRingIdentity(device.value));
const pendingInviteCount = computed(() => invites.value.filter((item) => Number(item.status) === 0 && (item.direction === 'received' || item.isReceived === true)).length);
const sharingText=computed(()=>!guardiansReady.value?t('共享状态尚未核对'):guardians.value.length?t('已关联{count}位家人，共享项目请到管理页核对', { count: guardians.value.length }):t('当前没有已确认的共享关系'));
const lastSyncText=computed(()=>elderSyncText(device.value));
const batteryText=computed(()=>elderBatteryText(device.value));
const metrics=computed(()=>elderMetricRows(vital.value,sleep.value,motion.value,deviceReady.value,hasDeviceBinding.value,batteryText.value));
const todayStatus=computed(()=>!user.token?t('登录后查看记录'):metrics.value.some(item=>item.recorded)?t('已有记录可查看'):t('健康记录待核对'));
const statusClass=computed(()=>metrics.value.some(item=>item.recorded)?'good':'warn');
const fetchData=async()=>{
 const id=++readRevision,session=owner();loading.value=true;deviceReady.value=false;guardiansReady.value=false;
 if(!user.token){vital.value=null;sleep.value=null;motion.value=null;device.value=null;guardians.value=[];invites.value=[];loading.value=false;return;}
 try{
  const results=await Promise.allSettled([getVitalSign({}),getSleepOverview({}),getMotionOverview({}),getBindInfo(),getFamilyGuardians(),getFamilyInvites()]);
  if(!active||id!==readRevision||session!==owner())return;
  const value=(index:number)=>results[index].status==='fulfilled'?(results[index] as PromiseFulfilledResult<any>).value:null;
  vital.value=value(0);sleep.value=value(1);motion.value=value(2);device.value=value(3);deviceReady.value=results[3].status==='fulfilled'&&device.value!==null&&typeof device.value==='object'&&!Array.isArray(device.value);
  const shared=value(4),pending=value(5);guardiansReady.value=results[4].status==='fulfilled'&&validFamilyRows(shared,'guardians');guardians.value=guardiansReady.value?shared:[];invites.value=validFamilyRows(pending,'invites')?pending:[];
 }finally{if(active&&id===readRevision)loading.value=false;}
};
watch(owner,()=>{readRevision++;vital.value=null;sleep.value=null;motion.value=null;device.value=null;guardians.value=[];invites.value=[];deviceReady.value=false;guardiansReady.value=false;void fetchData();},{flush:'sync'});
onUnload(()=>{active=false;readRevision++;});

const openMeasure = () => {
  if(!user.token){uni.navigateTo({url:'/pages/login/login'});return;}
  if(!deviceReady.value){void fetchData();return;}
  if (!hasDeviceBinding.value) {
    uni.showModal({
      title: t('还没有绑定设备'),
        content: t('请让子女先在亲友共享中为您绑定设备。设备绑定后，您只需要佩戴设备并点这里同步。'),
      confirmText: t('查看邀请'),
      cancelText: t('知道了'),
      success: (res) => {
        if (res.confirm) {
          callChild();
        }
      }
    });
    return;
  }
  uni.navigateTo({ url: '/pagesA/healths/deviceData' });
};

const callChild = () => {
  uni.navigateTo({ url: '/pages/family/inviteList' });
};

const openShareManage = () => {
  uni.navigateTo({ url: '/pages/family/shareManage' });
};

const openDevice = () => {
  uni.navigateTo({ url: '/pages/family/elderDevice' });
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
    <V13Header v-if="isV13" :title="t('长辈模式')" back />
    <uv-navbar v-else placeholder :title="t('长辈模式')" bgColor="#f1f3f6"></uv-navbar>

    <view class="status" :class="statusClass">
      <view class="hello">{{ t('您好') }}</view>
      <view class="status-title">{{ loading ? t('正在读取已有记录') : todayStatus }}</view>
      <view class="status-sub">{{ !deviceReady ? t('绑定状态尚未核对') : hasDeviceBinding ? t('设备已绑定，连接和同步请到设备页核对') : t('当前未读取到绑定设备') }}</view>
      <view class="device-line">
        <view>{{ lastSyncText }}</view>
        <view>{{ batteryText }}</view>
      </view>
      <view class="share-line">{{ sharingText }}</view>
      <view v-if="pendingInviteCount > 0" class="invite-alert" @click="callChild">
        {{ t('有 {count} 个家人邀请待处理，点这里查看', { count: pendingInviteCount }) }}
      </view>
    </view>

    <view class="sync-action">
      <uv-button
        :text="!user.token ? t('登录后查看设备') : !deviceReady ? t('重新读取设备状态') : hasDeviceBinding ? t('核对设备与同步') : t('查看设备绑定说明')"
        :color="hasDeviceBinding ? '#2E70FC' : '#9CA3AF'"
        :customStyle="{ height: '116rpx' }"
        :customTextStyle="{ fontSize: '40rpx', fontWeight: 800 }"
        @click="openMeasure"
      />
      <view class="sync-help">
        {{ hasDeviceBinding ? t('先到设备页核对连接、读取和上传状态。') : t('设备由子女先绑定好后，您只需要佩戴并打开小程序。') }}
      </view>
    </view>

    <view class="metric-list">
      <view v-for="item in metrics" :key="item.label" class="metric-card">
        <view class="metric-info">
          <view class="metric-label">{{ item.label }}</view>
          <view class="metric-status">{{ item.status }}</view>
          <view class="metric-tip">{{ item.tip }}</view>
        </view>
        <view class="metric-value">{{ item.value }}<text>{{ item.unit }}</text></view>
      </view>
    </view>

    <view class="action-grid">
      <uv-button :text="t('家人邀请')" color="#16A34A" :customStyle="{ height: '100rpx' }" :customTextStyle="{ fontSize: '34rpx' }" @click="callChild" />
      <uv-button :text="t('共享管理')" color="#E8F0FF" :customStyle="{ height: '100rpx' }" :customTextStyle="{ color: '#2E70FC', fontSize: '34rpx' }" @click="openShareManage" />
      <view class="action-wide">
        <uv-button :text="t('我的设备')" color="#FFFFFF" :customStyle="{ height: '100rpx', border: '2rpx solid #BFDBFE' }" :customTextStyle="{ color: '#1D4ED8', fontSize: '34rpx', fontWeight: 800 }" @click="openDevice" />
      </view>
    </view>

    <view class="sharing-card" @click="openShareManage">
      <view class="sharing-head">
        <view class="sharing-title">{{ t('家人共享状态') }}</view>
        <uv-icon name="arrow-right" color="#9CA3AF" size="18"></uv-icon>
      </view>
      <view v-if="guardians.length === 0" class="sharing-desc">{{guardiansReady?t('当前没有已确认的共享关系。'):t('共享状态尚未核对，请到共享管理页查看。')}}</view>
      <view v-for="guardian in guardians" :key="guardian.memberId" class="guardian-row">
        <view class="guardian-avatar">{{ (guardian.guardianName || guardian.guardianPhoneMasked || t('家')).slice(0, 1) }}</view>
        <view class="guardian-info">
          <view class="guardian-name">{{ guardian.guardianName || guardian.guardianPhoneMasked || t('家人') }}</view>
          <view class="guardian-desc">{{guardianSharingState(guardian)}}；{{ t('共享项目以管理页当前授权为准') }}</view>
        </view>
      </view>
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
.status {
  margin-top: 30rpx;
  padding: 42rpx 36rpx;
  border-radius: 28rpx;
  background: #eefaf3;
}
.status.warn {
  background: #fff8e8;
}
.status.danger {
  background: #fff0f0;
}
.hello {
  font-size: 34rpx;
  color: #6b7280;
}
.status-title {
  margin-top: 16rpx;
  font-size: 56rpx;
  font-weight: 900;
  color: #111827;
  line-height: 1.2;
}
.status-sub {
  margin-top: 18rpx;
  color: #374151;
  font-size: 32rpx;
  line-height: 1.5;
}
.device-line {
  display: grid;
  grid-template-columns: 1fr;
  gap: 10rpx;
  margin-top: 20rpx;
  color: #374151;
  font-size: 30rpx;
  line-height: 1.5;
}
.share-line {
  margin-top: 24rpx;
  padding: 18rpx 22rpx;
  border-radius: 18rpx;
  background: rgba(255, 255, 255, 0.72);
  color: #111827;
  font-size: 30rpx;
  line-height: 1.5;
}
.invite-alert {
  margin-top: 18rpx;
  padding: 20rpx 22rpx;
  border-radius: 18rpx;
  background: #fff7e6;
  color: #92400e;
  font-size: 32rpx;
  font-weight: 800;
  line-height: 1.5;
}
.sync-action {
  margin-top: 26rpx;
}
.sync-help {
  margin-top: 14rpx;
  color: #6b7280;
  font-size: 30rpx;
  line-height: 1.6;
  text-align: center;
}
.metric-list {
  margin-top: 26rpx;
}
.metric-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 34rpx;
  margin-bottom: 22rpx;
  background: #ffffff;
  border-radius: 24rpx;
  gap: 20rpx;
}
.metric-info {
  flex: 1;
  min-width: 0;
}
.metric-label {
  font-size: 36rpx;
  font-weight: 800;
  color: #111827;
}
.metric-status {
  margin-top: 10rpx;
  font-size: 30rpx;
  color: #6b7280;
}
.metric-tip {
  margin-top: 10rpx;
  color: #374151;
  font-size: 28rpx;
  line-height: 1.5;
}
.metric-value {
  font-size: 54rpx;
  font-weight: 900;
  color: #111827;
  flex-shrink: 0;
  max-width: 260rpx;
  text-align: right;
  word-break: break-all;
}
.metric-value text {
  margin-left: 6rpx;
  font-size: 26rpx;
  color: #6b7280;
  font-weight: 400;
}
.action-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 22rpx;
  margin-top: 34rpx;
}
.action-wide {
  grid-column: 1 / -1;
}
.sharing-card {
  margin-top: 28rpx;
  padding: 34rpx;
  border-radius: 24rpx;
  background: #ffffff;
}
.sharing-title {
  font-size: 36rpx;
  font-weight: 800;
  color: #111827;
}
.sharing-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.sharing-desc {
  margin-top: 14rpx;
  color: #6b7280;
  font-size: 30rpx;
  line-height: 1.6;
}
.guardian-row {
  display: flex;
  align-items: center;
  margin-top: 26rpx;
}
.guardian-avatar {
  width: 78rpx;
  height: 78rpx;
  border-radius: 50%;
  background: #e8f0ff;
  color: #2e70fc;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 34rpx;
  font-weight: 800;
  margin-right: 22rpx;
}
.guardian-info {
  flex: 1;
  min-width: 0;
}
.guardian-name {
  color: #111827;
  font-size: 32rpx;
  font-weight: 700;
}
.guardian-desc {
  margin-top: 8rpx;
  color: #6b7280;
  font-size: 26rpx;
  line-height: 1.5;
}
</style>
