<script setup>
import { useI18n } from '@/i18n';
import { ref } from 'vue';
import { updateUserInfo } from '@/common/api/user';
const { t } = useI18n();
const chosenNickname=ref('');
async function saveChosenNickname(){const nickName=chosenNickname.value.trim();if(!nickName)return;try{await updateUserInfo({nickName});await userStore.fetchUserInfo();}catch{uni.showToast({title:t('昵称未保存，请稍后修改'),icon:'none'});}}
import { useAppearancePage } from '@/appearance/useAppearance';
import { useDisplayPreferences } from '@/appearance/displayPreferences';
import V13Header from '@/appearance/V13Header.vue';
const {isV13}=useAppearancePage();
const {displayStyle}=useDisplayPreferences();
const loginError=ref('');
let live=true;
onUnload(()=>{live=false;if(isLoggingIn.value)uni.hideLoading();});
import { onPageScroll, onUnload } from '@dcloudio/uni-app';
import { wechatLogin } from '@/common/api/login';
import { useUserStore } from '@/stores/user';
import { formatBleErrorMessage } from '@/utils/bleError';
import { confirmWechatAccountSwitch } from './switchConfirmation';
import { returnAfterLogin } from './returnAfterLogin';
import { appendRingDiagnosticLog } from '@/utils/ringDiagnosticLog';
const logLogin = (event, details = {}) => appendRingDiagnosticLog('LOGIN', event, details);

const userStore = useUserStore();

const scrollTop = ref(0);
const agreementChecked = ref(false);
const changeAgreement=(event)=>{if(!isLoggingIn.value)agreementChecked.value=Array.isArray(event.detail?.value)&&event.detail.value.includes('accepted');};
const isLoggingIn = ref(false);

onPageScroll((e) => {
  scrollTop.value = e.scrollTop;
});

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

const withTimeout = (promise, timeout = 15000, message = t('请求超时，请稍后重试')) => {
  let timer;
  const timeoutPromise = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(message)), timeout);
  });

  return Promise.race([promise, timeoutPromise]).finally(() => {
    clearTimeout(timer);
  });
};

const finishLogin = async (response, loginOptions = {}) => {
  if(!live)return;
  logLogin('login-context-apply-start');
  await userStore.applyLoginResponse(response, loginOptions);
  await saveChosenNickname();
  if(!live)return;
  logLogin('login-context-apply-success', { hasToken: Boolean(userStore.token) });
  uni.showToast({
    title: t('登录成功'),
    icon: 'success'
  });
  await new Promise(resolve => setTimeout(resolve, 300));
  if(!live)return;
  const lotteryReturn=uni.getStorageSync('qkeer-lottery-return');if(lotteryReturn&&/^[a-f0-9]{32}$/.test(lotteryReturn.id)&&Date.now()-lotteryReturn.at<1800000){uni.removeStorageSync('qkeer-lottery-return');uni.reLaunch({url:'/pagesA/mines/activity-lottery?id='+lotteryReturn.id});return;}if(isV13.value){await returnAfterLogin();return;}
  await withTimeout(new Promise((resolve, reject) => {
    uni.reLaunch({ url: '/pages/awareness/awareness', success: resolve, fail: reject });
  }), 10000, t('首页打开超时，请重新进入小程序'));
  logLogin('login-home-open-success');
};

const handleWechatLogin = async (event) => {
  if (isLoggingIn.value) return;
  // #ifndef MP-WEIXIN
  // 快捷登录按钮只在微信小程序有微信运行时；H5/支付宝等平台没有 wx，
  // 直接调用会抛 ReferenceError，这里改成引导走手机号登录。
  if (typeof wx === 'undefined') {
    showToast(t('当前平台不支持微信快捷登录，请使用手机号登录'));
    return;
  }
  // #endif
  if (userStore.isUploading) {
    showToast(t('请等待当前设备同步结束后再登录'));
    return;
  }
  if (!agreementChecked.value) {
    showToast(t('请先同意用户协议'));
    return;
  }
  const phoneCode = event?.detail?.code;
  if (!phoneCode) {
    showToast(t('未获得手机号授权，可使用手机验证登录'));
    return;
  }

  isLoggingIn.value = true;
  try {
    uni.showLoading({ title: t('登录中') });
    const wxResult = await withTimeout(wx.login(), 10000, t('登录凭证获取超时'));
    if(!live)return;
    if (!wxResult?.code) {
      throw new Error(t('登录凭证获取失败'));
    }
    let response = await withTimeout(
      wechatLogin(
        {
          openIdCode: wxResult.code,
          phoneCode
        },
        { custom: { auth: false } }
      ),
      15000,
      t('微信登录超时，请稍后重试')
    );
    if(!live)return;
    const confirmation = response?.data?.requiresConfirmation ? response.data : response;
    if (confirmation?.requiresConfirmation) {
      uni.hideLoading();
      const confirmed = await confirmWechatAccountSwitch(confirmation.oldPhone, confirmation.newPhone, logLogin);
      if (!confirmed || !live) return;
      uni.showLoading({ title: t('切换中') });
      logLogin('switch-request-start');
      response = await withTimeout(wechatLogin({ switchTicket: confirmation.switchTicket, confirmSwitch: true }, { custom: { auth: false } }));
      logLogin('switch-request-success');
    }
    await finishLogin(response, { resetAccountContext: true });
  } catch (error) {
    logLogin('login-flow-failed', { message: getErrorMessage(error, t('微信登录失败')) });
    showToast(getErrorMessage(error, t('微信登录失败')));
  } finally {
    isLoggingIn.value = false;
    if(live)uni.hideLoading();
  }
};

const handleMobileLoginEntry = () => {
  uni.navigateTo({
    url: '/pages/login/login-mobile'
  });
};

const leftClick = () => {
  const fallback=()=>uni.switchTab({url:'/pages/mine/mine'});
  try{if(getCurrentPages().length<=1){fallback();return;}uni.navigateBack({fail:fallback});}catch{fallback();}
};
</script>

<template>
  <view :style="isV13 ? displayStyle : {}" class="login-auth-page min-h-screen bg-white" :class="{'v2-account':isV13}">
    <V13Header v-if="isV13" :title="t('账户与登录')" back :back-action="leftClick"/>
    <uv-navbar v-else
      placeholder
      @leftClick="leftClick"
      leftIcon="arrow-left"
      :title="t('登录')"
      :bgColor="scrollTop > 0 ? '#f1f3f6' : 'rgba(255, 255, 255, 0)'"
    ></uv-navbar>
    <view v-if="!isV13" class="login-bg">
      <uv-image src="/static/images/bg01.png" width="100%" mode="widthFix"></uv-image>
    </view>
    <view class="login-page">
      <view v-if="!isV13" class="login-product">
        <uv-image src="/static/images/mine/logo3.png" width="330rpx" height="330rpx" mode="aspectFit"></uv-image>
      </view>

      <view class="login-hero">
        <view class="login-title">{{isV13?t('回到自己的记录前，先确认账号。'):t('欢迎登录')}}</view>
        <view class="login-subtitle">{{isV13?t('选择适合你的登录方式'):t('轻刻智能戒指')}}</view>
        <view v-if="!isV13" class="login-divider"></view>
      </view>

      <text v-if="loginError" class="login-status" role="status">{{loginError}}</text>
      <view class="login-actions">
        <!-- #ifdef APP-PLUS -->
        <!-- App 端没有微信小程序登录能力，只提供手机号登录。 -->
        <button class="login-btn login-btn-primary" :disabled="isLoggingIn" hover-class="none" @click="handleMobileLoginEntry">
          {{ isLoggingIn ? t('登录中...') : t('手机号登录') }}
        </button>
        <!-- #endif -->
        <!-- #ifndef APP-PLUS -->
        <button class="login-btn login-btn-primary" :disabled="isLoggingIn" hover-class="none" :open-type="agreementChecked ? 'getPhoneNumber' : ''" @getphonenumber="handleWechatLogin" @click="!agreementChecked && showToast(t('请先同意用户协议'))">
          {{ isLoggingIn ? t('登录中...') : t('快捷登录') }}
        </button>
        <button class="login-mobile-entry" :disabled="isLoggingIn" hover-class="none" @click="handleMobileLoginEntry">{{ t('手机验证登录') }}</button>
        <!-- #endif -->
      </view>

      <view class="login-nickname"><text>{{ t('昵称（选填）') }}</text><input type="nickname" :value="chosenNickname" maxlength="32" :disabled="isLoggingIn" :placeholder="t('请输入昵称')" @input="chosenNickname=$event.detail.value" @blur="chosenNickname=$event.detail.value" @change="chosenNickname=$event.detail.value" /></view>
      <checkbox-group v-if="isV13" @change="changeAgreement"><view class="agreement-row account-agreement"><label><checkbox value="accepted" :checked="agreementChecked" :disabled="isLoggingIn" color="#225b83"/><text>{{ t('我已阅读并同意') }}</text></label><view class="agreement-text"><text class="agreement-link" @click="$uv.route('/pages/login/agreement?type=user')">{{ t('《用户协议》') }}</text>{{ t('和') }}<text class="agreement-link" @click="$uv.route('/pages/login/agreement?type=privacy')">{{ t('《隐私政策》') }}</text></view></view></checkbox-group>
      <button v-if="isV13" class="account-privacy" @tap="$uv.route('/pagesA/mines/v2Center?section=privacy')">{{ t('阅读隐私与权限说明 ›') }}</button>
      <view v-if="!isV13" @click="!isLoggingIn && (agreementChecked = !agreementChecked)" class="agreement-row" role="checkbox" :aria-checked="agreementChecked" :aria-disabled="isLoggingIn">
        <view :class="['agreement-checkbox', { checked: agreementChecked }]">
          <uv-icon v-if="agreementChecked" name="checkmark" color="#ffffff" size="13"></uv-icon>
        </view>
        <view class="agreement-text">
          {{ t('我已阅读并同意') }}
          <text class="agreement-link" @click.stop="$uv.route('/pages/login/agreement?type=user')">{{ t('《用户协议》') }}</text>
          {{ t('和') }}
          <text class="agreement-link" @click.stop="$uv.route('/pages/login/agreement?type=privacy')">{{ t('《隐私政策》') }}</text>
        </view>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.login-auth-page {
  position: relative;
  overflow: hidden;
}

.login-bg {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  z-index: 0;
}

.login-page {
  position: relative;
  z-index: 1;
  min-height: calc(100vh - 88rpx);
  padding: 0 54rpx 140rpx;
  box-sizing: border-box;
}

.login-product {
  display: flex;
  justify-content: center;
  padding-top: 132rpx;
}

.login-hero {
  margin-top: 86rpx;
  text-align: center;
  color: #111827;
}

.login-title {
  font-size: 58rpx;
  line-height: 1.15;
  font-weight: 800;
  letter-spacing: 2rpx;
}

.login-subtitle {
  margin-top: 30rpx;
  color: #6d7580;
  font-size: 36rpx;
  line-height: 1.2;
  font-weight: 600;
}

.login-divider {
  width: 68rpx;
  height: 8rpx;
  margin: 44rpx auto 0;
  border-radius: 999rpx;
  background: #2e70fc;
}

.login-actions {
  margin-top: 116rpx;
}

.login-btn,
.login-mobile-entry {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100% !important;
  min-width: 0 !important;
  padding: 0 !important;
  margin-left: 0 !important;
  margin-right: 0 !important;
  border: 0 !important;
  box-sizing: border-box;
  text-align: center;
  background: transparent;
}

.login-btn::after,
.login-mobile-entry::after {
  border: 0;
}

.login-btn-primary {
  height: 116rpx !important;
  line-height: 116rpx !important;
  border-radius: 58rpx !important;
  color: #ffffff;
  background: #2e70fc;
  font-size: 36rpx !important;
  font-weight: 500;
}

.login-mobile-entry {
  margin-top: 72rpx !important;
  height: 64rpx !important;
  line-height: 64rpx !important;
  color: #2e70fc;
  font-size: 34rpx !important;
  font-weight: 600;
}

.login-btn[disabled],
.login-mobile-entry[disabled] {
  opacity: 0.65;
}

.agreement-row {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 100rpx;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0 32rpx;
  box-sizing: border-box;
}

.agreement-checkbox {
  flex: 0 0 auto;
  width: 34rpx;
  height: 34rpx;
  margin-right: 8rpx;
  border: 3rpx solid #1f2933;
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

.agreement-text {
  color: #222222;
  font-size: 26rpx;
  line-height: 1.4;
}

.agreement-link {
  color: #2e70fc;
}

/*
 * App 端底部没有可用的安全区留白（且昵称输入框在协议上方），固定定位的协议行会
 * 直接压在昵称输入框上。App 端改为正常文档流，跟在昵称之后；小程序端保持原来的
 * 固定底部样式不变。
 */
/* #ifdef APP-PLUS */
.login-auth-page .agreement-row {
  position: static;
  margin: 40rpx auto 0;
  padding: 16rpx 0;
  line-height: 1.6;
  /* 即便个别基座仍按固定定位渲染，不透明背景也不会让昵称文字透出来。 */
  background: #ffffff;
}
.login-page {
  padding-bottom: 60rpx;
}
/* #endif */
</style>

<style scoped>
.v2-account{background:linear-gradient(160deg,#e0edf4 0,#edf5f8 450rpx,#f7fafb 1140rpx)!important;color:#163348;overflow:visible;min-height:100vh}
.v2-account .login-page{padding:0 46rpx 60rpx;min-height:0}
.v2-account .login-hero{text-align:left;margin:56rpx 0 36rpx;color:#163348}
.v2-account .login-title{font-size:var(--v2-heading-size,44rpx);font-weight:400;line-height:1.7;letter-spacing:0}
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
.v2-account .account-agreement{display:flex;flex-wrap:wrap;gap:8rpx 14rpx;min-height:44px;justify-content:flex-start}.v2-account .account-agreement label{display:flex;align-items:center;gap:12rpx;font-size:var(--v2-caption-size,26rpx);line-height:1.8;min-height:44px}.v2-account .account-agreement checkbox{flex-shrink:0}.v2-account .account-agreement .agreement-text,.v2-account .account-agreement .fs-24{min-height:44px;display:flex;align-items:center;flex-wrap:wrap}.v2-account .account-privacy{background:transparent;color:#225b83;text-align:left;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;height:auto;white-space:normal;margin:32rpx 0;padding:20rpx 0}.account-privacy::after{border:0}
</style>

<style scoped>.login-nickname{margin:24rpx 0;color:#163348;font-size:28rpx}.login-nickname input{min-height:88rpx;border-bottom:1rpx solid #dce5eb;margin-top:12rpx;font-size:30rpx}</style>
