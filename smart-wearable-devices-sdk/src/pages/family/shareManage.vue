<script setup lang="ts">
import '@/pages/family/i18n/pack';
import { useI18n } from '@/i18n';
import {validFamilyRows,guardianSharingState} from './familyContract';
import { useAppearancePage } from '@/appearance/useAppearance';
import V13Header from '@/appearance/V13Header.vue';
const { t } = useI18n();
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { computed, ref, watch } from 'vue';
import { useUserStore } from '@/stores/user';
import { onPullDownRefresh, onShow, onUnload } from '@dcloudio/uni-app';
import { createFamilyInvite, deleteFamilyRelation, getFamilyGuardians, type FamilyGuardian } from '@/common/api/family';
import { getBindInfo } from '@/common/api/device';
import { hasBoundRingIdentity } from '@/utils/ringBinding';

const user=useUserStore();
const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);
let revision=0,guardiansRevision=0,bindingRevision=0;
const loadFailed=ref(false);
const loading = ref(false);
const inviting = ref(false);
const guardians = ref<FamilyGuardian[]>([]);
const inviteCode = ref('');
const expireTime = ref('');
const miniProgramCodeUrl = ref('');
const bindingLoading = ref(true);
const hasBoundDevice = ref(false);

const scopeItems=computed(()=>[{key:'vitalSigns',label:t('生命体征')},{key:'sleep',label:t('睡眠数据')},{key:'motion',label:t('活动数据')},{key:'alerts',label:t('提醒记录')},{key:'aiSummary',label:t('AI 摘要')},{key:'deviceStatus',label:t('设备状态')}]);
const newScope=()=>Object.fromEntries(scopeItems.value.map(item=>[item.key,false]));
const permissionScope=ref<Record<string,boolean>>(newScope());
const issuedScope=ref('');
const targetPhone=ref('');
const scopeLabel=(value:Record<string,boolean>)=>scopeItems.value.filter(item=>value[item.key]).map(item=>item.label).join('、')||t('不共享任何项目');
const changeScope=(key:string,event:any)=>{if(!inviting.value)permissionScope.value[key]=event.detail.value===true;};
const hasGuardians = computed(() => guardians.value.length > 0);

const guardianName = (item: FamilyGuardian) => item.guardianName || item.guardianPhoneMasked || item.name || t('亲友');

function goFamilyHome() {
  uni.redirectTo({
    url: '/pages/family/family',
    fail: () => uni.reLaunch({ url: '/pages/family/family' })
  });
}

function goBack() {
  const pages = getCurrentPages();
  if (pages.length > 1) {
    uni.navigateBack({ delta: 1, fail: goFamilyHome });
    return;
  }
  goFamilyHome();
}

function goBindDevice() {
  uni.navigateTo({ url: '/pagesA/mines/connectDevice' });
}

async function loadGuardians() {
  const id=revision,read=++guardiansRevision,session=owner();
  loading.value = true;loadFailed.value=false;guardians.value=[];
  try {
    const result=await getFamilyGuardians();
    if(id===revision&&read===guardiansRevision&&session===owner()){if(!validFamilyRows(result,'guardians'))throw Error(t('共享关系返回不完整'));guardians.value=result;}
  } catch (error) {
    if(id!==revision||read!==guardiansRevision||session!==owner())return;
    loadFailed.value=true;
    console.warn('[family-share] load guardians failed', error);
    uni.showToast({ title: t('共享关系加载失败'), icon: 'none' });
  } finally {
    if(id===revision&&read===guardiansRevision)loading.value = false;
  }
}

async function loadBinding() {
  const id=revision,read=++bindingRevision,session=owner();
  bindingLoading.value = true;hasBoundDevice.value=false;
  try {
    const result=await getBindInfo({refresh:true});
    if(id===revision&&read===bindingRevision&&session===owner())hasBoundDevice.value=hasBoundRingIdentity(result);
  } catch (error) {
    if(id!==revision||read!==bindingRevision||session!==owner())return;
    console.warn('[family-share] load binding failed', error);
    hasBoundDevice.value = false;
  } finally {
    if(id===revision&&read===bindingRevision)bindingLoading.value = false;
  }
}

async function createInvite() {
  if (inviting.value) return;
  if (!hasBoundDevice.value) {
    uni.showToast({ title: t('请先绑定设备后再邀请亲友'), icon: 'none' });
    return;
  }
  const id=revision,session=owner(),scope={...permissionScope.value},phone=targetPhone.value.trim();
  if(phone&&!/^1[0-9]{10}$/.test(phone)){uni.showToast({title:t('请填写11位接收人手机号或留空'),icon:'none'});return;}
  inviting.value = true;
  try{
    const cap:any=await (uni as any).$uv.http.get('/app/family/invite/capabilities',{}, {custom:{toast:false,catch:true}});
    if(id!==revision||session!==owner())return;
    if(cap?.scopeProtocol!=='family-scope-v1')throw Error('unsupported');
  }catch{if(id===revision){inviting.value=false;uni.showToast({title:t('后台暂不支持自选范围，请更新后重试'),icon:'none'});}return;}
  const confirmed=await new Promise<boolean>(resolve=>uni.showModal({title:t('确认邀请范围'),content:t('接收人：{recipient}。允许查看：{scope}。共享持续至撤回，不按日期自动到期。生成邀请不等于对方已接受。', { recipient: phone?t('指定手机号（尾号{tail}）', { tail: phone.slice(-4) }):t('持邀请码且接受邀请的亲友'), scope: scopeLabel(scope) }),confirmText:t('生成邀请'),success:r=>resolve(r.confirm===true),fail:()=>resolve(false)}));
  if(!confirmed||id!==revision||session!==owner()){if(id===revision)inviting.value=false;return;}
  try {
    const result = await createFamilyInvite({ inviteType: 1,scopeProtocol:'family-scope-v1',permissionScope:scope,...(phone?{targetPhone:phone}:{}) });
    if(id!==revision||session!==owner())return;
    if(result.scopeProtocol!=='family-scope-v1'||scopeItems.value.some(item=>result.permissionScope?.[item.key]!==scope[item.key]))throw Error(t('未获得一致的邀请范围回执'));
    issuedScope.value=scopeLabel(scope);
    inviteCode.value = result.inviteCode;
    expireTime.value = result.expireTime;
    miniProgramCodeUrl.value = result.miniProgramCodeUrl;
  } catch (error) {
    if(id!==revision||session!==owner())return;
    console.warn('[family-share] create invite failed', error);
    uni.showToast({ title: t('邀请生成失败，请稍后重试'), icon: 'none' });
  } finally {
    if(id===revision)inviting.value = false;
  }
}

function copyInvite() {
  if (!inviteCode.value) return;
  uni.setClipboardData({
    data: inviteCode.value,
    success: () => uni.showToast({ title: t('邀请码已复制'), icon: 'success' })
  });
}

function cancelShare(item: FamilyGuardian) {
  const relationId = Number(item.relationId);
  if (!relationId) {
    uni.showToast({ title: t('共享关系信息缺失'), icon: 'none' });
    return;
  }
  const id=revision,session=owner();
  uni.showModal({
    title: t('取消共享'),
    content: t('取消后，{name} 将不能继续查看你的健康数据；如需再次共享，需要重新申请。', { name: guardianName(item) }),
    confirmText: t('确认取消'),
    confirmColor: '#ef4444',
    success: async ({ confirm }) => {
      if (!confirm||id!==revision||session!==owner()) return;
      try {
        await deleteFamilyRelation(relationId);
        if(id!==revision||session!==owner())return;
        uni.showToast({ title: t('已取消共享'), icon: 'success' });
        await loadGuardians();
      } catch (error) {
        if(id!==revision||session!==owner())return;
        console.warn('[family-share] cancel relation failed', error);
        uni.showToast({ title: t('取消失败，请稍后重试'), icon: 'none' });
      }
    }
  });
}

watch(owner,()=>{revision++;guardians.value=[];inviteCode.value='';expireTime.value='';miniProgramCodeUrl.value='';permissionScope.value=newScope();issuedScope.value='';targetPhone.value='';hasBoundDevice.value=false;inviting.value=false;void Promise.all([loadGuardians(),loadBinding()]);},{flush:'sync'});
onUnload(()=>{revision++;});
onShow(async () => {
  await Promise.all([loadGuardians(), loadBinding()]);
});
onPullDownRefresh(async () => {
  await Promise.all([loadGuardians(), loadBinding()]);
  uni.stopPullDownRefresh();
});
</script>

<template>
  <view class="page" :class="[{ 'v13-page v13-subpage v13-family': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <V13Header v-if="isV13" :title="t('分享我的数据')" back :back-action="goBack" />
    <uv-navbar v-else placeholder :title="t('分享我的数据')" bgColor="transparent" @leftClick="goBack" />

    <view class="section-card">
      <view class="section-title">{{ t('我的共享') }}</view>
      <view class="section-desc">{{ t('在此核对亲友关系与共享状态。取消后需要重新申请才能恢复。') }}</view>
      <view v-if="loading" class="state-text">{{ t('正在加载...') }}</view>
      <view v-else-if="loadFailed" class="state-text">{{ t('共享关系读取失败，不能确认当前范围。') }}<button @tap="loadGuardians">{{ t('重新读取') }}</button></view>
      <view v-else-if="!hasGuardians" class="empty-row">{{ t('暂未分享给任何亲友') }}</view>
      <view v-else class="guardian-list">
        <view v-for="item in guardians" :key="item.relationId || item.memberId" class="guardian-row">
          <view class="avatar">{{ guardianName(item).slice(0, 1) }}</view>
          <view class="guardian-info">
            <view class="guardian-name">{{ guardianName(item) }}</view>
            <view class="guardian-status">{{ guardianSharingState(item) }}</view>
          </view>
          <view class="cancel-action" @click="cancelShare(item)">{{ t('取消') }}</view>
        </view>
      </view>
    </view>

    <view class="invite-card">
      <view class="invite-icon">{{ t('邀') }}</view>
      <view class="invite-title">{{ t('邀请亲友关注你') }}</view>
      <view class="invite-desc">{{ t('先核对共享项目，再生成邀请。对方接受后建立共享关系，可随时在此撤回。') }}</view>
      <view class="scope-options">
        <view v-for="item in scopeItems" :key="item.key" class="scope-option"><text>{{ item.label }}</text><switch :disabled="inviting" :checked="permissionScope[item.key]" color="#225b83" @change="changeScope(item.key,$event)"/></view>
        <input v-model="targetPhone" :disabled="inviting" type="number" maxlength="11" :placeholder="t('限定接收人手机号（可选）')"/>
        <text class="scope-note">{{ t('默认不选择任何项目。邀请范围以生成时为准；调整开关只影响下一份邀请。现有邀请仍以原范围生效。') }}</text>
      </view>
      <button
        v-if="!inviteCode"
        class="primary-button"
        :class="{ 'primary-button--disabled': !hasBoundDevice }"
        :disabled="bindingLoading || !hasBoundDevice"
        :loading="inviting || bindingLoading"
        @click="createInvite"
      >{{ hasBoundDevice ? t('生成邀请') : t('请先绑定设备') }}</button>
      <view
        v-if="!bindingLoading && !hasBoundDevice"
        class="bind-guide"
        @click="goBindDevice"
      >{{ t('去绑定设备') }}</view>
      <view v-if="inviteCode" class="result-panel">
        <view class="result-label">{{ t('本份邀请允许查看：{scope}', { scope: issuedScope }) }}</view>
        <view class="result-label">{{ t('方式一：微信扫码进入小程序') }}</view>
        <view class="qr-box">
          <image v-if="miniProgramCodeUrl" class="mini-code" :src="miniProgramCodeUrl" mode="aspectFit" />
          <view v-else class="code-loading">{{ t('小程序码生成中...') }}</view>
        </view>
        <view class="result-expire">{{ t('小程序码有效期至 {time}', { time: expireTime || t('7 天后') }) }}</view>
        <view class="result-label manual-label">{{ t('方式二：输入邀请码') }}</view>
        <view class="result-code">{{ inviteCode }}</view>
        <button class="primary-button" @click="copyInvite">{{ t('复制邀请码') }}</button>
        <view class="new-invite" @click="createInvite">{{ t('重新生成') }}</view>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.page{min-height:100vh;box-sizing:border-box;padding:0 28rpx 64rpx;background:linear-gradient(180deg,#eef4ff 0,#f3f5f8 360rpx)}
.section-card,.invite-card{margin-top:26rpx;padding:34rpx;border-radius:30rpx;background:#fff;box-shadow:0 12rpx 36rpx rgba(42,73,128,.07)}
.section-title,.invite-title{font-size:38rpx;font-weight:800;color:#172033}.section-desc,.invite-desc{margin-top:12rpx;font-size:28rpx;line-height:1.6;color:#7b8495}
.state-text,.empty-row{padding:48rpx 0 18rpx;text-align:center;font-size:28rpx;color:#9aa2af}.guardian-list{margin-top:20rpx}.guardian-row{display:flex;align-items:center;padding:24rpx 0;border-top:1rpx solid #edf0f4}.avatar{display:flex;align-items:center;justify-content:center;width:84rpx;height:84rpx;border-radius:50%;background:#e8f0ff;color:#2e70fc;font-size:34rpx;font-weight:800}.guardian-info{flex:1;margin-left:20rpx}.guardian-name{font-size:31rpx;font-weight:700;color:#1c2434}.guardian-status{margin-top:7rpx;font-size:25rpx;color:#929aa7}.cancel-action{padding:14rpx 22rpx;border-radius:999rpx;background:#fff0f1;color:#e44952;font-size:27rpx}
.invite-card{text-align:center}.invite-icon{display:flex;align-items:center;justify-content:center;width:98rpx;height:98rpx;margin:4rpx auto 22rpx;border-radius:30rpx;background:linear-gradient(135deg,#4e87ff,#2767f2);color:#fff;font-size:38rpx;font-weight:800}.primary-button{height:92rpx;margin-top:30rpx;border:0;border-radius:24rpx;background:#2e70fc;color:#fff;font-size:32rpx;font-weight:700;line-height:92rpx}.primary-button::after{border:0}.result-panel{margin-top:28rpx;padding:26rpx;border-radius:24rpx;background:#f6f8fc}.result-label{font-size:25rpx;color:#9098a6}.result-code{margin-top:8rpx;font-size:52rpx;font-weight:800;letter-spacing:6rpx;color:#172033}.result-expire{margin-top:8rpx;font-size:25rpx;color:#929aa7}.link-box{margin-top:22rpx;padding:20rpx;border-radius:16rpx;background:#fff;color:#6d7686;font-size:24rpx;line-height:1.5;word-break:break-all}.new-invite{padding-top:24rpx;color:#2e70fc;font-size:27rpx}
.primary-button--disabled{background:#aebbd2;color:#f7f9fc}.bind-guide{padding-top:20rpx;color:#2e70fc;font-size:27rpx}
.manual-label{margin-top:28rpx}.qr-box{display:flex;align-items:center;justify-content:center;width:420rpx;min-height:420rpx;margin:18rpx auto 10rpx;border-radius:22rpx;background:#fff}.mini-code{width:390rpx;height:390rpx}.code-loading{font-size:25rpx;color:#929aa7}
</style>

<style scoped>.scope-options{margin:24rpx 0}.scope-option{display:flex;align-items:center;justify-content:space-between;min-height:48px;gap:24rpx;font-size:var(--v2-body-size,28rpx)}.scope-options input{padding:24rpx 0;min-height:44px;font-size:var(--v2-body-size,28rpx)}.scope-note{display:block;color:#526b7c;line-height:1.8;font-size:var(--v2-caption-size,25rpx);margin-top:20rpx}</style>
