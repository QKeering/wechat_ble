<script setup lang="ts">
import '@/pages/family/i18n/pack';
import { useI18n } from '@/i18n';
import { useAppearancePage } from '@/appearance/useAppearance';
import V13Header from '@/appearance/V13Header.vue';
const { t } = useI18n();
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { computed, ref, watch } from 'vue'
import {useUserStore} from '@/stores/user'
import { onLoad,onUnload } from '@dcloudio/uni-app'
import { acceptFamilyInvite, getFamilyInvitePreview, type FamilyInvitePreview } from '@/common/api/family'
import { formatBleErrorMessage } from '@/utils/bleError'

const user=useUserStore();const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);let revision=0,active=true;
const inviteCode = ref('')
const preview = ref<FamilyInvitePreview | null>(null)
const loading = ref(false)
const submitting = ref(false)
const accepted = ref(false)
const errorText = ref('')

const normalizedCode = computed(() => inviteCode.value.trim().toUpperCase())
const acceptDisabled = computed(() => (
  !user.token || accepted.value || loading.value || submitting.value || !preview.value || preview.value.canAccept !== true || preview.value.inviteCode !== normalizedCode.value
))
function goBack(){const fallback=()=>uni.redirectTo({url:'/pages/family/family',fail:()=>uni.switchTab({url:'/pages/mine/mine'})});try{if(getCurrentPages().length<=1){fallback();return;}uni.navigateBack({fail:fallback});}catch{fallback();}}

function returnToFamily(){uni.redirectTo({url:'/pages/family/family',fail:()=>uni.showToast({title:t('返回暂未完成，请重试'),icon:'none'})});}
async function loadPreview(){
 if(submitting.value||accepted.value)return;
 const code=normalizedCode.value,id=++revision,session=owner();preview.value=null;errorText.value='';
 if(!user.token){loading.value=false;errorText.value=t('请先登录，再核对邀请对象与共享范围');return;}
 if(!code){loading.value=false;return;}
 loading.value=true;const current=()=>active&&id===revision&&session===owner()&&normalizedCode.value===code;
 try{const result=await getFamilyInvitePreview(code);if(!current())return;
 if(!result||result.inviteCode!==code||typeof result.canAccept!=='boolean'||['inviterName','permissionSummary','expireTime'].some(key=>typeof (result as any)[key]!=='string'))throw Error(t('邀请范围尚未完整返回，请重新核对'));
 preview.value=result;
 }catch(error){if(current())errorText.value=error instanceof Error?error.message:t('邀请状态暂未读取，请重试');}
 finally{if(current())loading.value=false;}
}
async function confirmAccept(){
 if(acceptDisabled.value||!user.token||preview.value?.canAccept!==true||preview.value.inviteCode!==normalizedCode.value)return;
 const code=normalizedCode.value,id=revision,session=owner();const current=()=>active&&id===revision&&session===owner()&&normalizedCode.value===code;
 submitting.value=true;
 try{await acceptFamilyInvite(code);if(!current())return;accepted.value=true;uni.showToast({title:t('已接受邀请'),icon:'success'});setTimeout(()=>{if(current())returnToFamily();},800);}
 catch(error){if(current())uni.showToast({title:formatBleErrorMessage(error,t('接受失败，请稍后重试')),icon:'none'});}
 finally{if(current())submitting.value=false;}
}
watch(normalizedCode,()=>{revision++;accepted.value=false;preview.value=null;loading.value=false;errorText.value='';},{flush:'sync'});
watch(owner,()=>{revision++;accepted.value=false;preview.value=null;loading.value=false;submitting.value=false;if(normalizedCode.value)void loadPreview();},{flush:'sync'});
onUnload(()=>{active=false;revision++;});

onLoad((options) => {
  inviteCode.value = String(options?.code || options?.i || '').trim().toUpperCase()
  if (inviteCode.value) loadPreview()
})
</script>

<template>
  <view class="page" :class="[{ 'v13-page v13-subpage v13-family': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <V13Header v-if="isV13" :title="t('确认邀请')" back :back-action="goBack" />
    <view v-else class="nav"><text class="back" @tap="goBack">‹</text><text class="title">{{ t('确认邀请') }}</text><view class="space" /></view>
    <view class="card">
      <text class="label">{{ t('邀请码') }}</text>
      <view class="code-row">
        <input v-model="inviteCode" :disabled="submitting || accepted" class="code-input" maxlength="16" :placeholder="t('请输入邀请码')" @blur="loadPreview" />
        <button class="lookup" :disabled="loading || submitting || accepted || !normalizedCode" @tap="loadPreview">{{ loading ? t('查询中') : t('查询') }}</button>
      </view>
      <text v-if="errorText" class="error">{{ errorText }}</text>
    </view>

    <view v-if="preview" class="card detail-card">
      <text class="inviter">{{ t('{name} 邀请你共享健康数据', { name: preview.inviterName }) }}</text>
      <text class="summary">{{ preview.permissionSummary }}</text>
      <text class="expire">{{ t('有效期至 {time}', { time: preview.expireTime }) }}</text>
      <view v-if="!preview.canAccept" class="disabled-tip">{{ preview.disabledReason || t('当前邀请不可接受') }}</view>
      <button class="accept" :disabled="acceptDisabled" :loading="submitting" @tap="confirmAccept">{{accepted?t('已接受邀请'):t('接受邀请')}}</button>
      <button v-if="accepted" class="accept" @tap="returnToFamily">{{ t('返回亲友档案') }}</button>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.page{min-height:100vh;box-sizing:border-box;padding:0 28rpx 80rpx;background:linear-gradient(180deg,#eaf2ff 0,#f5f7fa 430rpx)}.nav{min-height:176rpx;padding-top:calc(70rpx + var(--status-bar-height, 0px));box-sizing:border-box;display:flex;align-items:center;justify-content:space-between}.back,.space{width:72rpx}.back{font-size:66rpx;line-height:1;color:#202938}.title{font-size:36rpx;font-weight:800;color:#172033}.card{margin-top:24rpx;padding:34rpx;border-radius:30rpx;background:#fff;box-shadow:0 14rpx 40rpx rgba(35,72,132,.07)}.label{display:block;margin-bottom:18rpx;font-size:27rpx;font-weight:700;color:#303a4a}.code-row{display:flex;gap:18rpx}.code-input{flex:1;height:82rpx;box-sizing:border-box;padding:0 24rpx;border:2rpx solid #e1e6ee;border-radius:18rpx;font-size:30rpx;text-transform:uppercase}.lookup{width:150rpx;height:82rpx;margin:0;border:0;border-radius:18rpx;background:#edf3ff;color:#2468ef;font-size:27rpx;line-height:82rpx}.lookup::after,.accept::after{border:0}.error{display:block;margin-top:18rpx;color:#e25757;font-size:25rpx}.inviter{display:block;font-size:34rpx;font-weight:800;color:#172033}.summary{display:block;margin-top:22rpx;font-size:27rpx;line-height:1.7;color:#667182}.expire{display:block;margin-top:20rpx;font-size:24rpx;color:#99a1ad}.disabled-tip{margin-top:28rpx;padding:22rpx;border-radius:18rpx;background:#fff2f1;color:#d84c4c;font-size:26rpx;text-align:center}.accept{height:92rpx;margin-top:32rpx;border:0;border-radius:46rpx;background:#2e70fc;color:#fff;font-size:30rpx;font-weight:700;line-height:92rpx}.accept[disabled]{background:#c8cfda;color:#fff}
</style>
