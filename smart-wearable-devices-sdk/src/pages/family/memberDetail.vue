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
import {validFamilyRows} from './familyContract';
import { onLoad, onPullDownRefresh,onUnload } from '@dcloudio/uni-app';
import {
  getFamilyDashboard,
  getFamilyRelationDashboard,
  removeFamilyMember,
  type FamilyDashboard
} from '@/common/api/family';
import { getBoundRingIdentity, hasBoundRingIdentity } from '@/utils/ringBinding';

const user=useUserStore(),owner=()=>JSON.stringify([user.userInfo?.id,user.token]);let revision=0,active=true;
const ready=ref(false),message=ref('');
const memberId = ref(0);
const relationId = ref(0);
const dashboard = ref<FamilyDashboard | null>(null);
const loading = ref(false);
const removing = ref(false);

const member=computed(()=>ready.value?dashboard.value?.member:undefined);
const allowed=(key:string)=>ready.value&&member.value?.status==='active'&&member.value?.permissions?.[key]===true;
const alerts=computed(()=>allowed('alerts')&&Array.isArray(dashboard.value?.alerts)?dashboard.value!.alerts:[]);
const summary=computed(()=>dashboard.value?.summary||{});
const device=computed(()=>allowed('deviceStatus')?dashboard.value?.device||{}:{});
const hasDeviceBinding=computed(()=>allowed('deviceStatus')&&hasBoundRingIdentity(device.value));
const deviceIdentity=computed(()=>allowed('deviceStatus')?getBoundRingIdentity(device.value):'');
const deviceStatusText=computed(()=>!ready.value?t('设备状态尚未读取'):!allowed('deviceStatus')?t('未共享设备状态'):hasDeviceBinding.value?t('{name} · 连接与完整同步另行核对', { name: device.value.deviceName || deviceIdentity.value }):t('本次资料未提供明确绑定设备'));
const overallStatus=computed(()=>!ready.value?t('共享资料尚未核对'):member.value?.status!=='active'?t('共享关系尚未生效或已暂停'):alerts.value.length?t('有提醒记录可核对'):t('已有授权资料可查看，不代表健康状态已评估'));
const overallClass=computed(()=>'warn');
const metricCards=computed(()=>{
 const metric=(label:string,key:string,permission:string,unit:string)=>{const raw=summary.value[key],value=(typeof raw==='number'||typeof raw==='string'&&raw.trim())?Number(raw):NaN;return {label,value:!allowed(permission)?t('未共享'):Number.isFinite(value)&&value>=0&&(!['sleepScore','motionScore','spo2Avg'].includes(key)||value<=100)?Math.round(value):'--',unit};};
 return [metric(t('心率'),'heartRateAvg','vitalSigns',t('次/分')),metric(t('血氧'),'spo2Avg','vitalSigns','%'),metric(t('睡眠评分'),'sleepScore','sleep',t('分')),metric(t('活动评分'),'motionScore','motion',t('分'))];
});
const fetchDashboard=async()=>{
 const id=++revision,session=owner();ready.value=false;dashboard.value=null;message.value='';loading.value=true;
 try{
  if(!user.token)throw Error(t('请先登录，再从当前账号的亲友档案进入'));
  if(!Number.isSafeInteger(memberId.value)||memberId.value<0||!Number.isSafeInteger(relationId.value)||relationId.value<0||!memberId.value&&!relationId.value)throw Error(t('请从有效的亲友档案重新进入'));
  const result=await (relationId.value?getFamilyRelationDashboard(relationId.value):getFamilyDashboard({memberId:memberId.value}));
  if(!active||id!==revision||session!==owner())return;
  if(!validFamilyRows([result?.member],'members')||memberId.value&&String(result.member.id)!==String(memberId.value)||relationId.value&&Number(result.member.relationId)!==relationId.value)throw Error(t('共享对象尚未核对一致，请重新进入'));
  dashboard.value=result;memberId.value=Number(result.member.id);ready.value=true;
 }catch(error){if(active&&id===revision)message.value=error instanceof Error?error.message:t('共享资料暂未读取，请重试');}
 finally{if(active&&id===revision)loading.value=false;}
};
watch(owner,()=>{revision++;ready.value=false;dashboard.value=null;loading.value=false;removing.value=false;message.value=t('账号已切换，请从当前账号的亲友档案重新进入');},{flush:'sync'});
onUnload(()=>{active=false;revision++;});

const openBind = () => {
  if(!ready.value)return;
  if (hasDeviceBinding.value) {
    uni.showToast({ title: t('该家人已绑定设备'), icon: 'none' });
    return;
  }
  const relationQuery = relationId.value ? `&relationId=${relationId.value}` : '';
  uni.navigateTo({ url: `/pages/family/bindDevice?memberId=${memberId.value}${relationQuery}&name=${encodeURIComponent(member.value?.name || '')}` });
};

const openPermission = () => {
  if(!ready.value)return;
  const relationQuery = relationId.value ? `&relationId=${relationId.value}` : '';
  uni.navigateTo({ url: `/pages/family/sharePermission?memberId=${memberId.value}${relationQuery}` });
};

const removeMember = () => {
  if (!ready.value || !memberId.value || removing.value) return;
  const target=memberId.value,session=owner(),epoch=revision;
  const current=()=>active&&session===owner()&&epoch===revision&&target===memberId.value;
  removing.value=true;
  const name = member.value?.name || t('这位家人');
  try { uni.showModal({
    title: t('移除家人'),
    content: t('移除后将取消与{name}的守护关系，不能继续查看健康数据。如需恢复，需要重新添加并申请。', { name }),
    confirmText: t('确认移除'), confirmColor: '#DC2626',
    fail:()=>{if(current())removing.value=false;},
    success: async (result) => {
      if(!current())return;
      if (!result.confirm) {removing.value=false;return;}
      try {
        await removeFamilyMember({ memberId: target });
        if(!current())return;
        ready.value=false;dashboard.value=null;
        message.value=t('已移除家人，正在返回亲友档案');
        uni.showToast({ title: t('已移除家人'), icon: 'success' });
        setTimeout(() => {if(current())uni.redirectTo({ url: '/pages/family/family' });}, 500);
      } catch(error) {
        if(current()){removing.value=false;uni.showToast({title:error instanceof Error?error.message:t('移除结果尚未确认，请重新读取'),icon:'none'});}
      }
    }
  }); } catch {if(current())removing.value=false;}
};
const goBack=()=>{
 const fallback=()=>uni.redirectTo({url:'/pages/family/family'});
 try{if(getCurrentPages().length>1)uni.navigateBack({fail:fallback});else fallback();}catch{fallback();}
};

onLoad((query: any) => {
  memberId.value = Number(query?.memberId || 0);
  relationId.value = Number(query?.relationId || 0);
  fetchDashboard();
});

onPullDownRefresh(async () => {
  try {
    await fetchDashboard();
  } finally {
    uni.stopPullDownRefresh();
  }
});
</script>

<template>
  <view class="page" :class="[{ 'v13-page v13-subpage v13-family': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <V13Header v-if="isV13" :title="t('家人详情')" back :backAction="goBack" />
    <uv-navbar v-else placeholder :title="t('家人详情')" bgColor="#f1f3f6" :autoBack="false" @leftClick="goBack"></uv-navbar>

    <view v-if="loading && !dashboard" class="loading">{{ t('正在加载健康状态...') }}</view>

    <view v-else-if="!ready" class="loading"><text>{{message||t('共享资料尚未确认')}}</text><button @tap="fetchDashboard">{{ t('重新读取') }}</button></view>
    <template v-else>
      <view class="status-card" :class="overallClass">
        <view class="member-line">
          <view class="avatar">{{ member?.name?.slice(0, 1) || t('家') }}</view>
          <view>
            <view class="name">{{ member?.name || t('家人') }}</view>
            <view class="sub">{{ t('设备') }} {{ !allowed('deviceStatus') ? t('未共享状态') : hasDeviceBinding ? t('已读取绑定') : t('待核对') }}</view>
          </view>
        </view>
        <view class="status-text">{{ overallStatus }}</view>
      </view>

      <view class="device-card">
        <view>
          <view class="card-title">{{ t('设备状态') }}</view>
          <view class="card-desc">
            {{ deviceStatusText }}
          </view>
        </view>
        <view class="device-actions">
          <uv-button :text="t('共享权限')" color="#E8F0FF" :customStyle="{ width: '172rpx', height: '72rpx' }" :customTextStyle="{ color: '#2E70FC', fontSize: '28rpx' }" @click="openPermission" />
          <view class="action-gap"></view>
          <uv-button
            :text="hasDeviceBinding ? t('已绑定设备') : t('绑定设备')"
            :disabled="hasDeviceBinding"
            :color="hasDeviceBinding ? '#E5E7EB' : '#2E70FC'"
            :customStyle="{ width: '172rpx', height: '72rpx' }"
            :customTextStyle="{ color: hasDeviceBinding ? '#9CA3AF' : '#FFFFFF', fontSize: '28rpx' }"
            @click="openBind"
          />
        </view>
      </view>

      <view class="metrics">
        <view v-for="item in metricCards" :key="item.label" class="metric-card">
          <view class="metric-label">{{ item.label }}</view>
          <view class="metric-value">{{ item.value }}<text class="metric-unit">{{ item.unit }}</text></view>
        </view>
      </view>

      <view class="section">
        <view class="section-title">{{ t('提醒记录') }}</view>
        <view v-if="alerts.length === 0" class="soft-text">{{allowed('alerts')?t('当前没有返回提醒记录，不代表健康状态已评估。'):t('未共享提醒项目。')}}</view>
        <view v-for="alert in alerts" :key="alert.alertType" class="alert-item" :class="alert.level">
          <view class="alert-title">{{ alert.title }}</view>
          <view class="alert-content">{{ alert.content }}</view>
        </view>
      </view>

      <view class="remove-action">
        <uv-button
          :loading="removing"
          :text="t('移除家人')"
          color="#FFF0F0"
          :customStyle="{ width: '100%', height: '92rpx' }"
          :customTextStyle="{ color: '#DC2626', fontSize: '32rpx', fontWeight: 700 }"
          @click="removeMember"
        />
      </view>

    </template>
  </view>
</template>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  background: #f1f3f6;
  padding: 0 30rpx 60rpx;
  box-sizing: border-box;
}
.loading {
  margin-top: 40rpx;
  color: #6b7280;
  text-align: center;
  font-size: 30rpx;
}
.status-card,
.device-card,
.section {
  margin-top: 28rpx;
  padding: 34rpx;
  background: #ffffff;
  border-radius: 24rpx;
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
.member-line,
.device-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18rpx;
}
.device-card > view:first-child {
  flex: 1;
  min-width: 0;
}
.device-actions {
  display: flex;
  align-items: center;
  flex-shrink: 0;
}
.action-gap {
  width: 14rpx;
}
.member-line {
  justify-content: flex-start;
}
.avatar {
  width: 92rpx;
  height: 92rpx;
  border-radius: 50%;
  background: #ffffff;
  color: #2e70fc;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 40rpx;
  font-weight: 700;
  margin-right: 24rpx;
}
.name {
  font-size: 38rpx;
  font-weight: 700;
  color: #111827;
}
.sub,
.card-desc,
.soft-text,
.alert-content,
.disclaimer {
  color: #6b7280;
  font-size: 28rpx;
  line-height: 1.6;
}
.status-text {
  margin-top: 30rpx;
  font-size: 48rpx;
  font-weight: 800;
  color: #111827;
}
.card-title,
.section-title {
  font-size: 34rpx;
  font-weight: 700;
  color: #111827;
}
.card-desc {
  margin-top: 10rpx;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 20rpx;
  margin-top: 24rpx;
}
.metric-card {
  background: #ffffff;
  border-radius: 24rpx;
  padding: 30rpx;
}
.metric-label {
  color: #6b7280;
  font-size: 28rpx;
}
.metric-value {
  margin-top: 16rpx;
  font-size: 46rpx;
  font-weight: 800;
  color: #111827;
}
.metric-unit {
  margin-left: 6rpx;
  font-size: 24rpx;
  color: #6b7280;
  font-weight: 400;
}
.alert-item {
  margin-top: 20rpx;
  padding: 24rpx;
  border-radius: 18rpx;
  background: #f8fafc;
}
.alert-item.warning {
  background: #fff8e8;
}
.alert-item.danger {
  background: #fff0f0;
}
.alert-title {
  font-size: 30rpx;
  font-weight: 700;
  color: #111827;
}
.remove-action {
  margin-top: 28rpx;
}
</style>
