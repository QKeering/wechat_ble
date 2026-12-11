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
import {onUnload} from '@dcloudio/uni-app';
import {useUserStore} from '@/stores/user';
const user=useUserStore(),owner=()=>JSON.stringify([user.userInfo?.id,user.token]);let active=true;
const inviteTargetPhone=ref('');
import { createFamilyElderProfile, createFamilyInvite, searchFamilyUser, type FamilyUserSearchResult } from '@/common/api/family';

const name = ref('');
const phone = ref('');
const relation = ref('father');
const sex = ref('');
const birthday = ref('');
const height = ref('');
const weight = ref('');
const mode = ref<'profile' | 'phone' | 'invite'>('profile');
const inviteCode = ref('');
const searchResult = ref<FamilyUserSearchResult | null>(null);
const generatedInvite = ref('');
const inviteExpireTime = ref('');
const submitting = ref(false);
const createdMemberId=ref(0),searchedPhone=ref('');
const openCreatedMember=()=>{if(createdMemberId.value)uni.redirectTo({url:`/pages/family/memberDetail?memberId=${createdMemberId.value}`,fail:()=>uni.showToast({title:t('返回未完成，可再次打开档案'),icon:'none'})});};

const relationOptions = computed(() => [
  { label: t('父亲'), value: 'father' },
  { label: t('母亲'), value: 'mother' },
  { label: t('爷爷'), value: 'grandpa' },
  { label: t('奶奶'), value: 'grandma' },
  { label: t('其他家人'), value: 'other' }
]);

const modeOptions = computed(() => [
  { label: t('先建档案'), value: 'profile' as const, desc: t('适合子女先准备设备，老人后续佩戴') },
  { label: t('手机号添加'), value: 'phone' as const, desc: t('搜索已注册老人账号并建立守护关系') },
  { label: t('邀请码'), value: 'invite' as const, desc: t('老人或子女通过邀请码确认共享') }
]);

const activeModeDesc = computed(() => modeOptions.value.find((item) => item.value === mode.value)?.desc || '');
const inviteShareText = computed(() => {
  if (!generatedInvite.value) return '';
  const target = inviteTargetPhone.value
    ? t('，此邀请码仅限手机号 {phone} 使用', { phone: inviteTargetPhone.value })
    : '';
  return t('我在智能穿戴小程序中邀请你确认家人健康数据共享。邀请码：{code}{target}，有效期至 {expire}。请打开小程序，进入“家人邀请/邀请码”后输入邀请码处理。', {
    code: generatedInvite.value,
    target,
    expire: inviteExpireTime.value
  });
});

const submit = async () => {
  if(submitting.value||createdMemberId.value)return;
  if(mode.value==='phone'&&(!searchResult.value||searchedPhone.value!==phone.value.trim())){uni.showToast({title:t('请先查询并核对手机号对应的家人'),icon:'none'});return;}
  if(!user.token){uni.showToast({title:t('请先登录'),icon:'none'});return;}
  const session=owner(),current=()=>active&&session===owner();
  if (!name.value.trim()) {
    uni.showToast({ title: t('请输入家人姓名'), icon: 'none' });
    return;
  }
  submitting.value = true;
  try {
    const result = await createFamilyElderProfile({
      name: name.value.trim(),
      phone: phone.value.trim(),
      relation: relation.value,
      sex: sex.value === '' ? undefined : Number(sex.value),
      birthday: birthday.value.trim(),
      height: height.value.trim(),
      weight: weight.value.trim()
    });
    if(!current())return;
    if(!Number.isSafeInteger(result?.memberId)||result.memberId<=0)throw Error(t('建档回执未确认，请返回亲友档案核对'));
    createdMemberId.value=result.memberId;
    uni.showToast({ title: t('添加成功'), icon: 'success' });
    setTimeout(() => {
      if(!current())return;
      openCreatedMember();
    }, 500);
  } catch(error) {
    if(current())uni.showToast({title:error instanceof Error?error.message:t('添加结果尚未确认，请返回核对档案'),icon:'none'});
  } finally {
    if(current())submitting.value = false;
  }
};

const searchByPhone = async () => {
  if(submitting.value||createdMemberId.value)return;
  if(!user.token){uni.showToast({title:t('请先登录'),icon:'none'});return;}
  const session=owner(),current=()=>active&&session===owner();
  if (!phone.value.trim()) {
    uni.showToast({ title: t('请输入手机号'), icon: 'none' });
    return;
  }
  submitting.value = true;
  try {
    const target=phone.value.trim();
    const found = await searchFamilyUser({ phone: target });
    if(!current()||phone.value.trim()!==target)return;
    searchResult.value=found;
    if (!found) {
      uni.showToast({ title: t('未找到账号，可先创建老人档案'), icon: 'none' });
      mode.value = 'profile';
      return;
    }
    if(!Number.isSafeInteger(found.userId)||found.userId<=0||typeof found.nickName!=='string'||typeof found.phoneMasked!=='string'){searchResult.value=null;throw Error(t('账号资料尚未完整返回，请重新查询'));}
    searchedPhone.value=target;
    name.value=found.nickName||name.value;

  } catch(error) {
    if(current())uni.showToast({title:error instanceof Error?error.message:t('添加结果尚未确认，请返回核对档案'),icon:'none'});
  } finally {
    if(current())submitting.value = false;
  }
};

const createInvite = async () => {
  if(submitting.value)return;
  if(!user.token){uni.showToast({title:t('请先登录'),icon:'none'});return;}
  const session=owner(),target=phone.value.trim(),current=()=>active&&session===owner();
  submitting.value = true;generatedInvite.value='';inviteExpireTime.value='';inviteTargetPhone.value='';
  try {
    const result = await createFamilyInvite({inviteType:2,targetPhone:target||undefined});
    if(!current())return;
    if(typeof result?.inviteCode!=='string'||!result.inviteCode.trim()||typeof result.expireTime!=='string'||!result.expireTime.trim())throw Error(t('邀请回执不完整，请先核对邀请记录'));
    generatedInvite.value=result.inviteCode;inviteExpireTime.value=result.expireTime;inviteTargetPhone.value=target;
    uni.showToast({title:t('邀请码已生成'),icon:'success'});
  }catch(error){if(current())uni.showToast({title:error instanceof Error?error.message:t('生成结果尚未确认，请先核对邀请记录'),icon:'none'});}
  finally{if(current())submitting.value=false;}
};

const copyGeneratedInvite = () => {
  if (!inviteShareText.value) {
    uni.showToast({ title: t('请先生成邀请码'), icon: 'none' });
    return;
  }
  uni.setClipboardData({
    data: inviteShareText.value,
    success: () => {
      uni.showToast({ title: t('邀请信息已复制'), icon: 'success' });
    }
  });
};

const acceptInvite = () => {
  if(submitting.value)return;
  if(!user.token){uni.showToast({title:t('请先登录'),icon:'none'});return;}
  const code=inviteCode.value.trim().toUpperCase();
  if(!code){uni.showToast({title:t('请输入邀请码'),icon:'none'});return;}
  uni.navigateTo({url:`/pages/family/acceptInvite?code=${encodeURIComponent(code)}`});
};
const goBack=()=>{const fallback=()=>uni.redirectTo({url:'/pages/family/family'});try{if(getCurrentPages().length>1)uni.navigateBack({fail:fallback});else fallback();}catch{fallback();}};
watch(phone,()=>{searchResult.value=null;searchedPhone.value='';});
watch(owner,()=>{createdMemberId.value=0;searchedPhone.value='';generatedInvite.value='';inviteExpireTime.value='';inviteTargetPhone.value='';inviteCode.value='';name.value='';phone.value='';birthday.value='';sex.value='';height.value='';weight.value='';searchResult.value=null;submitting.value=false;},{flush:'sync'});
onUnload(()=>{active=false;});

</script>

<template>
  <view class="page" :class="[{ 'v13-page v13-subpage v13-family': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <V13Header v-if="isV13" :title="t('添加家人')" back :backAction="goBack" />
    <uv-navbar v-else placeholder :title="t('添加家人')" bgColor="#f1f3f6" :autoBack="false" @leftClick="goBack"></uv-navbar>

    <view v-if="createdMemberId" class="section"><text>{{ t('家人档案已添加') }}</text><button @tap="openCreatedMember">{{ t('打开家人档案') }}</button></view>
    <view v-else class="mode-list">
      <view v-for="item in modeOptions" :key="item.value" class="mode-card" :class="{ active: mode === item.value }" @click="mode = item.value">
        <view class="mode-title">{{ item.label }}</view>
        <view class="mode-desc">{{ item.desc }}</view>
      </view>
    </view>

    <view v-if="!createdMemberId" class="section">
      <view class="section-note">{{ activeModeDesc }}</view>
      <view class="label">{{ t('家人姓名') }}</view>
      <input v-model="name" class="input" :placeholder="t('例如：爸爸、妈妈')" />

      <view class="label">{{ t('关系') }}</view>
      <view class="relation-grid">
        <view v-for="item in relationOptions" :key="item.value" class="relation-item" :class="{ active: relation === item.value }" @click="relation = item.value">
          {{ item.label }}
        </view>
      </view>

      <view class="label">{{ t('手机号（选填）') }}</view>
      <input v-model="phone" class="input" type="number" :placeholder="t('用于后续父母本人授权或认领')" />

      <template v-if="mode === 'profile'">
        <view class="profile-grid">
          <view>
            <view class="label">{{ t('性别（选填）') }}</view>
            <picker :range="[t('未知'), t('男'), t('女')]" @change="sex = String($event.detail.value)">
              <view class="input picker-text">{{ [t('未知'), t('男'), t('女')][Number(sex || 0)] }}</view>
            </picker>
          </view>
          <view>
            <view class="label">{{ t('生日（选填）') }}</view>
            <input v-model="birthday" class="input" placeholder="1958-01-01" />
          </view>
          <view>
            <view class="label">{{ t('身高（选填）') }}</view>
            <input v-model="height" class="input" type="number" placeholder="cm" />
          </view>
          <view>
            <view class="label">{{ t('体重（选填）') }}</view>
            <input v-model="weight" class="input" type="number" placeholder="kg" />
          </view>
        </view>
      </template>

      <template v-if="mode === 'invite'">
        <view class="label">{{ t('输入邀请码') }}</view>
        <input v-model="inviteCode" class="input" :placeholder="t('例如：FAM123456')" />
        <view v-if="generatedInvite" class="invite-box">
          <view class="invite-label">{{ t('已生成邀请码') }}</view>
          <view class="invite-code">{{ generatedInvite }}</view>
          <view class="invite-expire">{{ t('有效期至 {time}', { time: inviteExpireTime }) }}</view>
          <view class="invite-desc">{{ t('复制后发送给家人。对方打开小程序，在“邀请码”中输入后即可处理共享授权。') }}</view>
          <uv-button :text="t('复制邀请信息')" :color="isV13 ? '#2459B8' : '#2E70FC'" :customStyle="{ height: '78rpx', marginTop: '18rpx' }" :customTextStyle="{ fontSize: '30rpx' }" @click="copyGeneratedInvite" />
        </view>
      </template>
    </view>

    <view v-if="mode==='phone' && searchResult" class="section"><text>{{searchResult.nickName}} · {{searchResult.phoneMasked}}</text><text>{{ t('请核对对象，添加档案不代表对方已授权共享。') }}</text><button :disabled="submitting" @tap="submit">{{ t('确认添加这位家人') }}</button></view>
    <view class="tips">
      <view class="tips-title">{{ t('推荐流程') }}</view>
      <view class="tips-line">{{ t('1. 先添加父母档案') }}</view>
      <view class="tips-line">{{ t('2. 再为父母绑定设备') }}</view>
      <view class="tips-line">{{ t('3. 按已确认的共享范围查看记录') }}</view>
    </view>

    <view v-if="!createdMemberId" class="bottom-action">
      <uv-button
        v-if="mode === 'profile'"
        :loading="submitting"
        :text="t('保存家人档案')"
        :color="isV13 ? '#2459B8' : '#2E70FC'"
        :customStyle="{ height: '96rpx' }"
        :customTextStyle="{ fontSize: '34rpx' }"
        @click="submit"
      />
      <uv-button
        v-else-if="mode === 'phone'"
        :loading="submitting"
        :text="t('查询家人账号')"
        :color="isV13 ? '#2459B8' : '#2E70FC'"
        :customStyle="{ height: '96rpx' }"
        :customTextStyle="{ fontSize: '34rpx' }"
        @click="searchByPhone"
      />
      <view v-else class="invite-actions">
        <uv-button :loading="submitting" :text="t('查看邀请范围')" :color="isV13 ? '#2459B8' : '#2E70FC'" :customStyle="{ height: '92rpx' }" :customTextStyle="{ fontSize: '32rpx' }" @click="acceptInvite" />
        <view class="button-gap"></view>
        <uv-button :loading="submitting" :text="t('生成邀请')" color="#E8F0FF" :customStyle="{ height: '92rpx' }" :customTextStyle="{ color: '#2E70FC', fontSize: '32rpx' }" @click="createInvite" />
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  background: #f1f3f6;
  padding: 0 30rpx calc(240rpx + env(safe-area-inset-bottom));
  box-sizing: border-box;
}
.section,
.tips {
  background: #ffffff;
  border-radius: 24rpx;
  padding: 34rpx;
  margin-top: 28rpx;
}
.mode-list {
  display: grid;
  grid-template-columns: 1fr;
  gap: 18rpx;
  margin-top: 28rpx;
}
.mode-card {
  padding: 28rpx 30rpx;
  border-radius: 20rpx;
  background: #ffffff;
  border: 2rpx solid transparent;
}
.mode-card.active {
  border-color: #2e70fc;
  background: #f5f8ff;
}
.mode-title {
  font-size: 32rpx;
  font-weight: 800;
  color: #111827;
}
.mode-desc,
.section-note {
  margin-top: 8rpx;
  font-size: 26rpx;
  color: #6b7280;
  line-height: 1.5;
}
.section-note {
  margin-top: 0;
  margin-bottom: 20rpx;
}
.label {
  font-size: 30rpx;
  font-weight: 700;
  color: #111827;
  margin: 26rpx 0 16rpx;
  &:first-child {
    margin-top: 0;
  }
}
.input {
  height: 88rpx;
  background: #f8fafc;
  border-radius: 18rpx;
  padding: 0 24rpx;
  font-size: 32rpx;
  color: #111827;
}
.picker-text {
  display: flex;
  align-items: center;
}
.profile-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 0 18rpx;
}
.invite-box {
  margin-top: 24rpx;
  padding: 24rpx;
  border-radius: 18rpx;
  background: #f8fafc;
}
.invite-label,
.invite-expire,
.invite-desc {
  color: #6b7280;
  font-size: 26rpx;
  line-height: 1.5;
}
.invite-code {
  margin: 10rpx 0;
  color: #111827;
  font-size: 42rpx;
  font-weight: 900;
  letter-spacing: 0;
}
.relation-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 18rpx;
}
.relation-item {
  height: 82rpx;
  border-radius: 18rpx;
  background: #f8fafc;
  color: #374151;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 30rpx;
}
.relation-item.active {
  background: #e8f0ff;
  color: #2e70fc;
  font-weight: 700;
}
.tips-title {
  font-size: 32rpx;
  font-weight: 700;
  color: #111827;
  margin-bottom: 16rpx;
}
.tips-line {
  color: #6b7280;
  font-size: 28rpx;
  line-height: 1.8;
}
.bottom-action {
  position: fixed;
  left: 30rpx;
  right: 30rpx;
  bottom: calc(40rpx + env(safe-area-inset-bottom));
  z-index: 20;
  padding-top: 24rpx;
  background: linear-gradient(180deg, rgba(241, 243, 246, 0), #f1f3f6 38%);
}
.invite-actions {
  display: flex;
  align-items: center;
}
.invite-actions :deep(.uv-button) {
  flex: 1;
}
.button-gap {
  width: 18rpx;
  flex: 0 0 18rpx;
}
</style>
