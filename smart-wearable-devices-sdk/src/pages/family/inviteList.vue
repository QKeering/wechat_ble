<script setup lang="ts">
import '@/pages/family/i18n/pack';
import { useI18n } from '@/i18n';
import { useAppearancePage } from '@/appearance/useAppearance';
import V13Header from '@/appearance/V13Header.vue';
const { t } = useI18n();
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { computed, ref, watch } from 'vue';
import {useUserStore} from '@/stores/user';
import {validFamilyRows} from './familyContract';
import { onPullDownRefresh, onShow, onUnload } from '@dcloudio/uni-app';
import { getFamilyInvites, rejectFamilyInvite, type FamilyInvite } from '@/common/api/family';

const user=useUserStore(),owner=()=>JSON.stringify([user.userInfo?.id,user.token]);let revision=0,active=true;
const loading=ref(false),ready=ref(false),message=ref('');
const processingId=ref<number|string|null>(null),invites=ref<FamilyInvite[]>([]);
const pendingInvites=computed(()=>invites.value.filter(item=>item.status===0&&(item.isReceived===true||item.direction==='received')));
const inviterName=(item:FamilyInvite)=>item.inviterName||item.relationName||'亲友';
const goBack=()=>{const fallback=()=>uni.redirectTo({url:'/pages/family/family'});try{if(getCurrentPages().length>1)uni.navigateBack({fail:fallback});else fallback();}catch{fallback();}};
async function loadInvites(){
 if(processingId.value!==null)return;
 const id=++revision,session=owner(),current=()=>active&&id===revision&&session===owner();
 loading.value=true;ready.value=false;invites.value=[];message.value='';
 try{
  if(!user.token)throw Error(t('请先登录，再查看当前账号的邀请'));
  const result=await getFamilyInvites();if(!current())return;
  if(!validFamilyRows(result,'invites')||result.some(item=>typeof item.inviteCode!=='string'||!item.inviteCode.trim()))throw Error(t('邀请资料尚未完整返回，请重新读取'));
  invites.value=result;ready.value=true;
 }catch(error){if(current())message.value=error instanceof Error?error.message:t('邀请暂未读取，请重试');}
 finally{if(current())loading.value=false;}
}
async function handleInvite(item:FamilyInvite,accept:boolean){
 if(!ready.value||!user.token||processingId.value!==null||!pendingInvites.value.includes(item)||item.canHandle!==true)return;
 const code=item.inviteCode,id=revision,session=owner(),current=()=>active&&id===revision&&session===owner();
 if(accept){uni.navigateTo({url:`/pages/family/acceptInvite?code=${encodeURIComponent(code)}`});return;}
 processingId.value=item.id;
 try{await rejectFamilyInvite(code);if(!current())return;uni.showToast({title:t('已拒绝邀请'),icon:'success'});processingId.value=null;await loadInvites();}
 catch(error){if(current())uni.showToast({title:t('处理结果尚未确认，请重新读取邀请'),icon:'none'});}
 finally{if(active&&session===owner())processingId.value=null;}
}
watch(owner,()=>{revision++;invites.value=[];ready.value=false;loading.value=false;processingId.value=null;message.value=t('账号已切换，请重新读取邀请');},{flush:'sync'});
onUnload(()=>{active=false;revision++;});

onShow(loadInvites);
onPullDownRefresh(async () => {
  await loadInvites();
  uni.stopPullDownRefresh();
});
</script>

<template>
  <view class="page" :class="[{ 'v13-page v13-subpage v13-family': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <V13Header v-if="isV13" :title="t('亲友邀请')" back :backAction="goBack" />
    <uv-navbar v-else placeholder :title="t('亲友邀请')" bgColor="transparent" :autoBack="false" @leftClick="goBack" />
    <view v-if="loading" class="state-card">{{ t('正在加载邀请...') }}</view>
    <view v-else-if="!ready" class="state-card"><text>{{message}}</text><button @tap="loadInvites">{{ t('重新读取') }}</button></view>
    <view v-else-if="pendingInvites.length === 0" class="state-card">
      <view class="empty-icon">✓</view>
      <view class="empty-title">{{ t('暂无待处理邀请') }}</view>
      <view class="empty-desc">{{ t('收到亲友的健康共享邀请后，会显示在这里。') }}</view>
    </view>
    <view v-else>
      <view v-for="item in pendingInvites" :key="item.id" class="invite-card">
        <view class="inviter">
          <view class="avatar">{{ inviterName(item).slice(0, 1) }}</view>
          <view>
            <view class="inviter-name">{{ inviterName(item) }}</view>
            <view class="invite-tip">{{ t('邀请你查看其健康数据') }}</view>
          </view>
        </view>
        <view class="scope-title">{{ t('共享内容') }}</view>
        <view class="scope-list">
          <text>{{ t('请进入邀请详情，核对本次实际共享范围后再决定。') }}</text>
        </view>
        
        <view class="expire">{{ t('邀请有效期至 {time}', { time: item.expireTime || t('尚未提供有效期') }) }}</view>
        <button class="accept-button" :loading="processingId === item.id" :disabled="processingId !== null || item.canHandle !== true" @click="handleInvite(item, true)">{{ t('查看邀请并确认') }}</button>
        <button class="reject-button" :disabled="processingId !== null || item.canHandle !== true" @click="handleInvite(item, false)">{{ t('暂不接受') }}</button>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.page{min-height:100vh;box-sizing:border-box;padding:0 28rpx 64rpx;background:linear-gradient(180deg,#eef4ff 0,#f3f5f8 360rpx)}
.state-card,.invite-card{margin-top:28rpx;padding:36rpx;border-radius:30rpx;background:#fff;box-shadow:0 12rpx 36rpx rgba(42,73,128,.07)}.state-card{text-align:center;color:#8b94a3;font-size:28rpx}.empty-icon{display:flex;align-items:center;justify-content:center;width:96rpx;height:96rpx;margin:12rpx auto 24rpx;border-radius:50%;background:#eaf7ef;color:#3ab873;font-size:42rpx}.empty-title{font-size:34rpx;font-weight:800;color:#172033}.empty-desc{margin-top:12rpx;line-height:1.6}
.inviter{display:flex;align-items:center}.avatar{display:flex;align-items:center;justify-content:center;width:94rpx;height:94rpx;margin-right:22rpx;border-radius:30rpx;background:linear-gradient(135deg,#4e87ff,#2767f2);color:#fff;font-size:38rpx;font-weight:800}.inviter-name{font-size:36rpx;font-weight:800;color:#172033}.invite-tip{margin-top:7rpx;font-size:27rpx;color:#828b9a}.scope-title{margin-top:34rpx;font-size:28rpx;font-weight:700;color:#3f4857}.scope-list{display:flex;flex-wrap:wrap;gap:14rpx;margin-top:16rpx}.scope-chip{padding:13rpx 22rpx;border-radius:999rpx;background:#edf3ff;color:#2e70fc;font-size:26rpx}.remark{box-sizing:border-box;width:100%;height:88rpx;margin-top:26rpx;padding:22rpx;border-radius:18rpx;background:#f6f8fb;font-size:28rpx}.expire{margin-top:18rpx;font-size:25rpx;text-align:center;color:#9aa2af}.accept-button,.reject-button{height:92rpx;border:0;border-radius:24rpx;font-size:31rpx;font-weight:700;line-height:92rpx}.accept-button{margin-top:26rpx;background:#2e70fc;color:#fff}.reject-button{margin-top:16rpx;background:#f2f4f7;color:#6f7886}.accept-button::after,.reject-button::after{border:0}
</style>
