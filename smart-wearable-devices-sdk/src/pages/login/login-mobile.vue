<script setup>
import { computed, ref } from 'vue';
import { useAppearancePage } from '@/appearance/useAppearance';
import { useDisplayPreferences } from '@/appearance/displayPreferences';
import V13Header from '@/appearance/V13Header.vue';
const {isV13}=useAppearancePage();
const {displayStyle}=useDisplayPreferences();
const loginError=ref('');
let live=true;
onUnload(()=>{live=false;if(isLoggingIn.value||sendingCode.value)uni.hideLoading();});
import { onPageScroll, onUnload } from '@dcloudio/uni-app';
import { phoneLogin, getPhoneCode } from '@/common/api/login';
import { useUserStore } from '@/stores/user';
import { formatBleErrorMessage } from '@/utils/bleError';
import { getPhoneLoginWechatContext } from '@/utils/wechatLogin';
import { useI18n } from '@/i18n';
import { returnAfterLogin } from './returnAfterLogin';

const { t } = useI18n();
const userStore = useUserStore();

const scrollTop = ref(0);
onPageScroll((e) => {
  scrollTop.value = e.scrollTop;
});

// 协议是否已勾选
const agreementChecked = ref(false);
const changeAgreement=(event)=>{if(!isLoggingIn.value)agreementChecked.value=Array.isArray(event.detail?.value)&&event.detail.value.includes('accepted');};

const tips = ref('');
const seconds = ref(60);
const codeRef = ref(null);
const isLoggingIn = ref(false);
const sendingCode=ref(false);
const codeChange = (e) => {
  tips.value = typeof e === 'string' ? e : '';
};
const start = () => {};
const showToast = (title) => {
  if(!live)return;
  loginError.value=title;
  uni.showToast({
    title,
    icon: 'none',
    duration: 2500
  });
};
const getErrorMessage = (error, fallback) => formatBleErrorMessage(error, fallback);

// Supported registration regions for the three-store release: mainland China,
// Hong Kong and the United States. Both getPhoneCode and phoneLogin must send
// the exact same normalized number for a given region.
const PHONE_REGIONS = [
  { code: '86', label: '+86', localLength: 11, pattern: /^1[3-9]\d{9}$/ },
  { code: '852', label: '+852', localLength: 8, pattern: /^[4-9]\d{7}$/ },
  { code: '1', label: '+1', localLength: 10, pattern: /^[2-9]\d{2}[2-9]\d{6}$/ }
];
const countryRegionIndex = ref(0);
const phoneRegions = PHONE_REGIONS;
const countryRegionLabels = PHONE_REGIONS.map((region) => region.label);
const currentPhoneRegion = computed(() => PHONE_REGIONS[countryRegionIndex.value] || PHONE_REGIONS[0]);
const currentCountryLabel = computed(() => currentPhoneRegion.value.label);
const phoneMaxLength = computed(() => currentPhoneRegion.value.localLength);
const onCountryRegionChange = (event) => {
  const index = Number(event?.detail?.value);
  if (Number.isInteger(index) && index >= 0 && index < PHONE_REGIONS.length) {
    countryRegionIndex.value = index;
    loginError.value = '';
  }
};

/** Parse user input into the region's local digits (accepts a pasted country prefix). */
const getLocalPhoneDigits = (region, value) => {
  let digits = String(value || '').replace(/\D/g, '');
  if (digits.startsWith(region.code) && digits.length === region.code.length + region.localLength) {
    digits = digits.slice(region.code.length);
  }
  return digits;
};

const validatePhoneForRegion = (region, value) => {
  const localDigits = getLocalPhoneDigits(region, value);
  return region.pattern.test(localDigits);
};

/** API format: keep plain 11 digits for +86 to stay compatible with existing mainland accounts. */
const normalizePhoneForApi = (region, value) => {
  const localDigits = getLocalPhoneDigits(region, value);
  return region.code === '86' ? localDigits : `${region.code}${localDigits}`;
};
const getCode = async () => {
  if(sendingCode.value||isLoggingIn.value)return;
  // 校验手机号
  if (!phone.value) {
    showToast(t('请输入手机号'));
    return;
  }
  if (!validatePhoneNumber(phone.value)) {
    showToast(t('请输入正确的手机号'));
    return;
  }
  if (codeRef.value?.canGetCode) {
    sendingCode.value=true;
    uni.showLoading({
      title: t('正在获取验证码')
    });
    try {
      await getPhoneCode(
        {
          phone: normalizePhoneForApi(currentPhoneRegion.value, phone.value)
        },
        {
          custom: {
            auth: false
          }
        }
      );
      if(!live)return;
      showToast(t('验证码已发送'));
      codeRef.value?.start();
    } catch (error) {
      showToast(t(getErrorMessage(error, '验证码发送失败')));
    } finally {
      sendingCode.value=false;
      if(live)uni.hideLoading();
    }
  } else {
    showToast(t('倒计时结束后再发送'));
  }
};

const phone = ref('');
const code = ref('');
const handlePhoneLogin = async () => {
  if (isLoggingIn.value||sendingCode.value) return;
  if(userStore.isUploading){showToast(t('请等待当前设备同步结束后再登录'));return;}
  // 校验手机号
  if (!phone.value) {
    showToast(t('请输入手机号'));
    return;
  }
  if (!validatePhoneNumber(phone.value)) {
    showToast(t('请输入正确的手机号'));
    return;
  }
  // 校验验证码
  if (!code.value) {
    showToast(t('请输入验证码'));
    return;
  }
  if (!/^\d{6}$/.test(code.value)) {
    showToast(t('请输入正确的验证码'));
    return;
  }
  if (!agreementChecked.value) {
    showToast(t('请先同意用户协议'));
    return;
  }
  const loginPhone=normalizePhoneForApi(currentPhoneRegion.value, phone.value),loginCode=String(code.value);
  let loginApplied=false;
  isLoggingIn.value = true;
  try {
    const { openIdCode, wxProfile } = await getPhoneLoginWechatContext();
    if(!live)return;
    const res2 = await phoneLogin(
      {
        phone: loginPhone,
        code: loginCode,
        openIdCode
      },
      {
        custom: {
          auth: false
        }
      }
    );
    if(!live)return;
    await userStore.applyLoginResponse(res2, { wxProfile, resetAccountContext: true });
    loginApplied=true;
    if(!live)return;
    uni.showToast({
      title: t('登录成功'),
      icon: 'success'
    });
    if(isV13.value){await returnAfterLogin();return;}
    uni.switchTab({
      url: '/pages/awareness/awareness'
    });
  } catch (error) {
    showToast(t(loginApplied ? '账号已登录，但原页面未能打开，请返回后重试' : getErrorMessage(error, '登录失败，请稍后再试')));
  } finally {
    isLoggingIn.value = false;
  }
};

/**
 * 校验中国大陆手机号格式是否合法
 * @param {string | number} phone - 待校验的手机号（支持字符串或数字）
 * @returns {boolean} 合法返回 true，否则 false
 */
const validatePhoneNumber = (phone) => {
  if (!phone || typeof phone === 'boolean') return false;
  return validatePhoneForRegion(currentPhoneRegion.value, phone);
};

const leftClick = () => {
  const fallback=()=>uni.switchTab({url:'/pages/mine/mine'});
  try{if(getCurrentPages().length<=1){fallback();return;}uni.navigateBack({fail:fallback});}catch{fallback();}
};
</script>

<template>
  <view :style="isV13 ? displayStyle : {}" style="position: relative" class="min-h-screen bg-white" :class="{'v2-account':isV13}">
    <V13Header v-if="isV13" :title="t('账户与登录')" back :back-action="leftClick"/>
    <uv-navbar v-else placeholder @leftClick="leftClick" leftIcon="arrow-left" :title="t('登录')" :bgColor="scrollTop > 0 ? '#f1f3f6' : 'rgba(255, 255, 255, 0)'"></uv-navbar>
    <view v-if="!isV13" style="position: absolute; top: 0; left: 0; width: 100%">
      <uv-image src="/static/images/bg01.png" width="100%" mode="widthFix"></uv-image>
    </view>
    <view class="pl-30 pr-30 pt-100 pb-100 relative" style="z-index: 1; box-sizing: border-box">
      <view>
        <view class="pb-90 tc-010101">
          <view class="fs-56 mb-30">{{ isV13 ? t('回到自己的记录前，') : t('手机号') }}</view>
          <view class="fs-48">{{ isV13 ? t('先确认账号。') : t('登录/注册') }}</view>
        </view>
        <view>
          <text v-if="isV13" class="account-label">{{ t('手机号') }}</text>
          <view class="form-row flex ai-center r-50 bg-white p-40">
            <picker mode="selector" :range="countryRegionLabels" :value="countryRegionIndex" @change="onCountryRegionChange">
              <view class="country-code-picker flex ai-center">
                <text class="country-code fs-36">{{ currentCountryLabel }}</text>
                <uv-icon name="arrow-down" size="12" color="#222222"></uv-icon>
              </view>
            </picker>
            <view class="ml-30 mr-30">|</view>
            <input v-model="phone" :disabled="isLoggingIn || sendingCode" type="number" :placeholder="t('请输入手机号')" class="input-phone flex-1 fs-36" :maxlength="phoneMaxLength" />
          </view>
          <text v-if="isV13" class="account-label">{{ t('验证码') }}</text>
          <view class="form-row flex ai-center r-50 bg-white p-40 mt-50">
            <input v-model="code" :disabled="isLoggingIn" type="number" :placeholder="t('请输入验证码')" class="input-code flex-1 fs-36" :maxlength="6" />
            <uv-toast ref="toast"></uv-toast>
            <uv-code
              ref="codeRef"
              :seconds="seconds"
              @start="start"
              @change="codeChange"
              :startText="t('获取验证码')"
              :changeText="t('X秒重新获取')"
              :endText="t('重新获取')"
            ></uv-code>
            <view class="btn-get-code fs-36 t-2e70fc" @click="getCode">{{ sendingCode ? t('正在发送…') : tips || t('获取验证码') }}</view>
          </view>

          <checkbox-group v-if="isV13" @change="changeAgreement"><view class="agreement-row account-agreement">
            <label><checkbox value="accepted" :checked="agreementChecked" :disabled="isLoggingIn" color="#225b83"/><text>{{ t('我已阅读并同意') }}</text></label><view class="fs-24"><text class="t-2e70fc" @click="$uv.route('/pages/login/agreement?type=user')">{{ t('《用户协议》') }}</text>{{ t('和') }}<text class="t-2e70fc" @click="$uv.route('/pages/login/agreement?type=privacy')">{{ t('《隐私政策》') }}</text></view>
          </view></checkbox-group>
          <text v-if="loginError" class="login-status" role="status">{{loginError}}</text>
          <view class="flex jc-center ai-center mt-60">
            <view class="flex-1">
              <uv-button
                :text="isLoggingIn ? t('登录中') : isV13 ? t('确认账号并登录') : t('手机号登录')"
                :color="isV13 ? '#d5e7f3' : '#2E70FC'"
                :customTextStyle="{ 'font-size': isV13 ? 'var(--v2-body-size,32rpx)' : '36rpx', color:isV13?'#225b83':'#fff' }"
                :customStyle="{
                  'border-radius': '50rpx',
                  padding: '64rpx 0'
                }"
                :disabled="isLoggingIn || sendingCode"
                @click="handlePhoneLogin"
              ></uv-button>
            </view>
          </view>
        </view>
        <button v-if="isV13" class="account-privacy" @tap="$uv.route('/pagesA/mines/v2Center?section=privacy')">{{ t('阅读隐私与权限说明 ›') }}</button>
        <view v-if="!isV13" @click="!isLoggingIn && (agreementChecked = !agreementChecked)" role="checkbox" :aria-checked="agreementChecked" class="agreement-row flex ai-center jc-center footer" style="bottom: 100rpx">
          <view :class="['agreement-checkbox', { checked: agreementChecked }]">
            <text v-if="agreementChecked" class="agreement-checkmark">✓</text>
          </view>
          <view class="fs-24" style="color: #222222">
            {{ t('我已阅读并同意') }}
            <text class="t-2e70fc" @click.stop="$uv.route('/pages/login/agreement?type=user')">{{ t('《用户协议》') }}</text>
            {{ t('和') }}
            <text class="t-2e70fc" @click.stop="$uv.route('/pages/login/agreement?type=privacy')">{{ t('《隐私政策》') }}</text>
          </view>
        </view>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.form-row {
  border: 2rpx solid #2e70fc;
}

.country-code-picker {
  min-height: 44px;
  flex-shrink: 0;
}

.agreement-row {
  position: fixed;
  left: 30rpx;
  right: 30rpx;
}

/* App 端没有底部安全区留白，固定协议行会压住登录按钮/表单；改为文档流并给不透明背景。 */
/* #ifdef APP-PLUS */
.agreement-row.footer {
  position: static;
  left: auto;
  right: auto;
  bottom: auto;
  margin-top: 40rpx;
  padding: 16rpx 0;
  background: #ffffff;
}
/* #endif */

.agreement-checkbox {
  width: 28rpx;
  height: 28rpx;
  margin-right: 8rpx;
  border: 2rpx solid #a7abb3;
  border-radius: 50%;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #ffffff;
}

.agreement-checkbox.checked {
  border-color: #20c66a;
  background: #20c66a;
}

.agreement-checkmark {
  color: #ffffff;
  font-size: 20rpx;
  line-height: 1;
  font-weight: 700;
}
</style>

<style scoped>
.v2-account{background:linear-gradient(160deg,#e0edf4 0,#edf5f8 450rpx,#f7fafb 1140rpx)!important;color:#163348;overflow:visible;min-height:100vh}
.v2-account .login-page{padding:0 46rpx 60rpx;min-height:0}
.v2-account .login-hero{text-align:left;margin:56rpx 0 36rpx;color:#163348}
.v2-account .login-title{font-size:var(--v2-heading-size,44rpx);font-weight:500;line-height:1.7;letter-spacing:0}
.v2-account .login-subtitle{font-size:var(--v2-body-size,30rpx);line-height:1.8;margin-top:24rpx;color:#526b7c;font-weight:400}
.v2-account .login-btn-primary{background:#d5e7f3;color:#225b83;border-radius:24rpx;font-size:var(--v2-body-size,32rpx)}
.v2-account .login-mobile-entry{color:#225b83;font-size:var(--v2-body-size,32rpx)}
.v2-account .agreement-row{position:static!important;margin-top:40rpx;align-items:flex-start;justify-content:flex-start;line-height:1.8}
.v2-account .agreement-text,.v2-account .agreement-row .fs-24{font-size:var(--v2-caption-size,25rpx);color:#526b7c!important;line-height:1.8}
.v2-account .agreement-link,.v2-account .t-2e70fc{color:#225b83}
.v2-account .form-row{border:0;border-bottom:1rpx solid #cadce6;border-radius:0;background:transparent;padding:24rpx 0;flex-wrap:wrap;gap:12rpx}
.v2-account .form-row input{font-size:var(--v2-body-size,30rpx);min-height:44px;min-width:0}
.v2-account .country-code,.v2-account .btn-get-code{font-size:var(--v2-body-size,28rpx);line-height:1.8}
.v2-account .pt-100{padding-top:40rpx}.v2-account .pb-90{padding-bottom:24rpx}.v2-account .fs-56,.v2-account .fs-48{font-size:var(--v2-heading-size,44rpx);font-weight:400;line-height:1.7}
.login-status{display:block;color:#526b7c;font-size:var(--v2-caption-size,27rpx);line-height:1.8;margin:24rpx 0;overflow-wrap:anywhere}
</style>

<style scoped>
.v2-account .account-label{display:block;font-size:var(--v2-caption-size,26rpx);line-height:1.8;color:#526b7c;margin:32rpx 0 14rpx}
.v2-account .form-row{background:rgba(255,255,255,.8);border:0;border-radius:20rpx;padding:22rpx 28rpx;margin-top:0;gap:16rpx}
.v2-account .account-agreement{display:flex;gap:16rpx;margin-top:32rpx;min-height:44px}
.v2-account .agreement-checkbox{border-radius:4rpx;flex:0 0 32rpx;width:32rpx;height:32rpx;margin-top:8rpx;border-color:#526b7c}
.v2-account .agreement-checkbox.checked{background:#225b83;border-color:#225b83}
.v2-account .pl-30{padding-left:46rpx}.v2-account .pr-30{padding-right:46rpx}
.v2-account .btn-get-code{min-height:44px;display:flex;align-items:center}
</style>

<style scoped>
.v2-account .account-agreement{display:flex;flex-wrap:wrap;gap:8rpx 14rpx;min-height:44px;justify-content:flex-start}.v2-account .account-agreement label{display:flex;align-items:center;gap:12rpx;font-size:var(--v2-caption-size,26rpx);line-height:1.8;min-height:44px}.v2-account .account-agreement checkbox{flex-shrink:0}.v2-account .account-agreement .agreement-text,.v2-account .account-agreement .fs-24{min-height:44px;display:flex;align-items:center;flex-wrap:wrap}.v2-account .account-privacy{background:transparent;color:#225b83;text-align:left;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;height:auto;white-space:normal;margin:32rpx 0;padding:20rpx 0}.account-privacy::after{border:0}
</style>
