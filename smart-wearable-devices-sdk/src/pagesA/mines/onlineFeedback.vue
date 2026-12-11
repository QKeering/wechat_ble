<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { useAppearancePage } from '@/appearance/useAppearance';
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { computed, getCurrentInstance, ref, watch } from 'vue';
import { onLoad, onUnload } from '@dcloudio/uni-app';
import { getBoundRingDevice } from '@/api/ringDevice';
import {
  getCustomerServiceConfig,
  submitFeedback,
  submitFeedbackSnapshot,
  getFeedbackSubmissionCapability,
  uploadFeedbackImage,
  type FeedbackPayload,
  type FeedbackCategory,
  type FeedbackSubmitResult
} from '@/common/api/feedback';
import { useUserStore } from '@/stores/user';
import { useI18n, usePageTitle } from '@/i18n';
import { formatBleErrorMessage } from '@/utils/bleError';
import { openPermissionSettings } from '@/utils/permissionSettings';

type FeedbackCategoryOption = {
  value: FeedbackCategory;
  // label 保持简体中文原文：既作为展示 key，也原样提交给后台。
  label: string;
};

const { t, tt } = useI18n();
usePageTitle(() => t('在线反馈'));

const feedbackInstance=getCurrentInstance()?.proxy as any;
const MAX_IMAGE_COUNT = 3;
const MAX_IMAGE_SIZE = 5 * 1024 * 1024;

const categoryOptions: FeedbackCategoryOption[] = [
  { value: 'connect_failed', label: '连接不上' },
  { value: 'sync_failed', label: '数据同步失败' },
  { value: 'data_abnormal', label: '数据异常' },
  { value: 'charge_failed', label: '设备充不上电' },
  { value: 'bind_failed', label: '无法绑定' },
  { value: 'wear_measure', label: '佩戴/测量问题' },
  { value: 'account_family', label: '账号/亲友共享' },
  { value: 'other', label: '其他问题' }
];

const category = ref<FeedbackCategory | ''>('');
const description = ref('');
const descriptionFocused = ref(false);
const keyboardHeight = ref(0);
const contact = ref('');
const imagePaths = ref<string[]>([]);
const sourcePage = ref('');
const usesPreviewFlow=computed(()=>isV13.value||sourcePage.value==='v2_help');
const sourceFaqId = ref('');
const sourceFaqTitle = ref('');
const previewSubmitReady=ref(false);
const includeDevice=ref(false),previewing=ref(false),previewError=ref(''),submitUncertain=ref(false);
type FeedbackPreview={payload:FeedbackPayload;paths:string[];uploaded:string[];owner:string;token:string};
const feedbackPreview=ref<FeedbackPreview|null>(null);
const account=useUserStore();
const feedbackSourceLabel=computed(()=>feedbackPreview.value?.payload.sourcePage==='v2_help'?t('帮助与反馈'):feedbackPreview.value?.payload.sourcePage==='mine_menu'?t('我的 · 在线反馈'):t('应用内反馈入口'));
watch(()=>JSON.stringify([account.userInfo?.id,account.token]),()=>{feedbackPreview.value=null;submitted.value=false;submitResult.value={};category.value='';devicePreview.value={name:'-',mac:'-',version:'-'};description.value='';contact.value='';imagePaths.value=[];includeDevice.value=false;previewError.value=t('账号已切换，请重新填写并核对');submitUncertain.value=false;previewSubmitReady.value=false;previewing.value=false;submitting.value=false;},{flush:'sync'});
const changeIncludeDevice=(e:any)=>{includeDevice.value=e.detail.value===true;};
const submitting = ref(false);
const submitted = ref(false);
const submitResult = ref<FeedbackSubmitResult>({});
const devicePreview = ref({
  name: '-',
  mac: '-',
  version: '-'
});

const descriptionLength = computed(() => Array.from(description.value.trim()).length);
const descriptionPlaceholder = computed(
  () => t('请描述出现问题的页面、操作步骤、设备状态或提示内容，至少10个字')
);
// 提交给后台的分类名保持简体中文原文，不跟随界面语言。
const selectedCategoryLabel = computed(() => categoryOptions.find((item) => item.value === category.value)?.label || '');
const canAddImage = computed(() => imagePaths.value.length < MAX_IMAGE_COUNT);
const feedbackPageStyle = computed(() => ({
  paddingBottom:
    keyboardHeight.value > 0 ? `${keyboardHeight.value + 24}px` : 'calc(56rpx + env(safe-area-inset-bottom))'
}));

const scrollDescriptionIntoView = () => {
  setTimeout(() => {
    (uni.pageScrollTo as any)({
      selector: '#feedback-description-card',
      offsetTop: -12,
      duration: 220
    });
  }, 80);
};

const handleDescriptionFocus = () => {
  descriptionFocused.value = true;
  scrollDescriptionIntoView();
};

const handleDescriptionBlur = () => {
  descriptionFocused.value = false;
};

const handleKeyboardHeightChange = (event: { height?: number }) => {
  keyboardHeight.value = Math.max(0, Number(event?.height) || 0);
  if (keyboardHeight.value > 0 && descriptionFocused.value) scrollDescriptionIntoView();
};

const getFirstText = (source: Record<string, any>, keys: string[]) => {
  for (const key of keys) {
    const value = source?.[key];
    if (typeof value === 'string' && value.trim()) return value.trim();
    if (typeof value === 'number') return String(value);
  }
  return '';
};

// App 端上报真实 App 版本，避免所有客户端都标成 mp-weixin 影响排障。
const resolveAppVersion = () => {
  // #ifdef APP-PLUS
  try {
    const runtimeVersion = String(plus.runtime.version || '').trim();
    if (runtimeVersion) return runtimeVersion;
  } catch {
    // plus.runtime 不可用时回退
  }
  return 'app';
  // #endif

  // #ifndef APP-PLUS
  return 'mp-weixin';
  // #endif
};

const collectFeedbackContext = async () => {
  const identity=JSON.stringify([account.userInfo?.id,account.token]);
  const userStore = useUserStore();
  const userInfo = userStore.userInfo || uni.getStorageSync('userInfo') || {};
  const ring = (await getBoundRingDevice()) || {};
  let systemInfo: Record<string, any> = {};
  try {
    systemInfo = uni.getSystemInfoSync() || {};
  } catch {
    systemInfo = {};
  }

  const context = {
    userId: getFirstText(userInfo, ['id', 'userId', 'user_id']),
    nickname: getFirstText(userInfo, ['nickName', 'nickname', 'name']),
    phone: getFirstText(userInfo, ['phone', 'mobile', 'mobilePhone', 'phoneNumber']),
    deviceMac: getFirstText(ring, ['mac', 'uniMacId']),
    deviceName: getFirstText(ring, ['deviceName', 'name']),
    deviceModel: getFirstText(ring, ['model', 'deviceModel', 'protocol']),
    firmwareVersion: getFirstText(ring, ['firmwareVersion', 'firmware', 'version']),
    appVersion: resolveAppVersion(),
    platform: getFirstText(systemInfo, ['uniPlatform', 'platform', 'system']) || 'mp-weixin',
    systemInfo,
    sourcePage: sourcePage.value,
    sourceFaqId: sourceFaqId.value,
    sourceFaqTitle: sourceFaqTitle.value
  };
  if(identity!==JSON.stringify([account.userInfo?.id,account.token]))return context;
  devicePreview.value = {
    name: context.deviceName || '-',
    mac: context.deviceMac || '-',
    version: context.firmwareVersion || '-'
  };
  return context;
};

const chooseImages = () => {
  if (!canAddImage.value) return;
  const identity=JSON.stringify([account.userInfo?.id,account.token]);
  uni.chooseImage({
    count: MAX_IMAGE_COUNT - imagePaths.value.length,
    sizeType: ['compressed', 'original'],
    sourceType: ['album', 'camera'],
    success: (res) => {
      if(identity!==JSON.stringify([account.userInfo?.id,account.token]))return;
      const files = (res.tempFiles || []) as Array<{ path?: string; size?: number }>;
      const fallbackPaths = (res.tempFilePaths || []) as string[];
      const validPaths: string[] = [];
      for (const file of files) {
        if (file.size && file.size > MAX_IMAGE_SIZE) {
          uni.showToast({ title: t('单张图片不能超过5MB'), icon: 'none' });
          continue;
        }
        if (file.path) validPaths.push(file.path);
      }
      // 部分基础版本只返回 tempFilePaths，避免选完图没有任何反应。
      if (!files.length) {
        validPaths.push(...fallbackPaths.filter(Boolean));
      }
      imagePaths.value = [...imagePaths.value, ...validPaths].slice(0, MAX_IMAGE_COUNT);
    },
    fail: (err: any) => {
      const errMsg = String(err?.errMsg || '');
      // 用户在相册/相机界面直接返回只是取消选择，不是打开失败。
      if (/cancel/i.test(errMsg)) return;
      if (/没有相机模块|未添加.*camera|camera.*模块|Camera&Gallery/i.test(errMsg)) {
        uni.showToast({ title: t('当前版本缺少相机模块，请从相册选择图片'), icon: 'none' });
        return;
      }
      if (errMsg.includes('auth deny') || errMsg.includes('auth denied')) {
        uni.showModal({
          title: t('提示'),
          content: t('请在系统设置中允许访问相册'),
          confirmText: t('去设置'),
          success: (res) => {
            if (res.confirm) openPermissionSettings();
          }
        });
        return;
      }
      uni.showToast({ title: t('打开相册失败，请重试'), icon: 'none' });
    }
  });
};

const removeImage = (index: number) => {
  imagePaths.value = imagePaths.value.filter((_, itemIndex) => itemIndex !== index);
};

const validateForm = () => {
  if (!category.value) {
    uni.showToast({ title: t('请选择问题类型'), icon: 'none' });
    return false;
  }
  if (descriptionLength.value < 10) {
    uni.showToast({ title: t('问题描述至少10个字'), icon: 'none' });
    return false;
  }
  if (descriptionLength.value > 500) {
    uni.showToast({ title: t('问题描述不能超过500个字'), icon: 'none' });
    return false;
  }
  if (contact.value.trim().length > 50) {
    uni.showToast({ title: t('联系方式不能超过50个字'), icon: 'none' });
    return false;
  }
  return true;
};

const uploadImages = async () => {
  const urls: string[] = [];
  for (const imagePath of imagePaths.value) {
    urls.push(await uploadFeedbackImage(imagePath));
  }
  return urls;
};

const prepareFeedbackPreview=async()=>{
 if(previewing.value||submitting.value||!validateForm())return;
 if(!account.token||account.userInfo?.id==null){uni.showToast({title:t('请先登录后提交反馈'),icon:'none'});return;}
 previewing.value=true;previewSubmitReady.value=false;previewError.value='';
 const owner=String(account.userInfo.id),token=account.token;
 try{
  const context=includeDevice.value?await collectFeedbackContext():null;
  if(owner!==String(account.userInfo?.id)||token!==account.token)return;
  const selectedContext=context?{deviceMac:context.deviceMac,deviceName:context.deviceName,deviceModel:context.deviceModel,firmwareVersion:context.firmwareVersion,appVersion:context.appVersion,platform:context.platform,systemInfo:Object.fromEntries(['brand','model','system','platform','version','SDKVersion'].filter(k=>context.systemInfo[k]!=null).map(k=>[k,context.systemInfo[k]]))}:{};
  feedbackPreview.value={owner,token,paths:[...imagePaths.value],uploaded:[],payload:{category:category.value as FeedbackCategory,categoryLabel:selectedCategoryLabel.value,description:description.value.trim(),contact:contact.value.trim(),sourcePage:sourcePage.value,sourceFaqId:sourceFaqId.value,sourceFaqTitle:sourceFaqTitle.value,operationKey:`fb-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`,...selectedContext}};
  uni.hideKeyboard();uni.pageScrollTo({scrollTop:0,duration:0});
  await getFeedbackSubmissionCapability(token);
  if(owner===String(account.userInfo?.id)&&token===account.token)previewSubmitReady.value=true;
 }catch(e){if(owner===String(account.userInfo?.id)&&token===account.token)previewError.value=formatBleErrorMessage(e,t('预览准备失败，请重试'));}finally{if(owner===String(account.userInfo?.id)&&token===account.token)previewing.value=false;}
};
const retryFeedbackCapability=async()=>{const snapshot=feedbackPreview.value;if(!snapshot||previewing.value)return;previewing.value=true;previewError.value='';try{await getFeedbackSubmissionCapability(snapshot.token);if(snapshot.owner===String(account.userInfo?.id)&&snapshot.token===account.token)previewSubmitReady.value=true;}catch(e){if(snapshot.owner===String(account.userInfo?.id)&&snapshot.token===account.token)previewError.value=formatBleErrorMessage(e,t('提交服务暂未确认'));}finally{if(snapshot.owner===String(account.userInfo?.id)&&snapshot.token===account.token)previewing.value=false;}};
const confirmPreview=async()=>{
 const snapshot=feedbackPreview.value;if(!snapshot||submitting.value||!previewSubmitReady.value)return;
 const sameAccount=()=>snapshot.owner===String(account.userInfo?.id)&&snapshot.token===account.token;
 if(!sameAccount()){feedbackPreview.value=null;previewError.value=t('账号已切换，请重新核对');return;}
 submitting.value=true;previewError.value='';
 try{
  for(let i=snapshot.uploaded.length;i<snapshot.paths.length;i++){if(!sameAccount())throw Error(t('账号已切换'));snapshot.uploaded.push(await uploadFeedbackImage(snapshot.paths[i],snapshot.token));}
  if(!sameAccount())throw Error(t('账号已切换'));
  const result=await submitFeedbackSnapshot({...snapshot.payload,images:[...snapshot.uploaded]},snapshot.token);
  if(!sameAccount())return;
  if(typeof result?.feedbackId!=='string'||!result.feedbackId.trim()||result.feedbackId.length>128)throw Error(t('未取得反馈编号，请重试本次请求核对结果'));
  submitResult.value=result;submitted.value=true;submitUncertain.value=false;
 }catch(e:any){if(sameAccount()){submitUncertain.value=![400,401,403,404,409,422].includes(Number(e?.status||e?.statusCode||e?.code));previewError.value=formatBleErrorMessage(e,t('提交结果未确认，请重试本次反馈'));}}finally{if(sameAccount())submitting.value=false;}
};
const handleSubmit = async () => {
  if(usesPreviewFlow.value){await prepareFeedbackPreview();return;}
  if (submitting.value || !validateForm()) return;
  submitting.value = true;
  try {
    const images = imagePaths.value.length ? await uploadImages() : [];
    const result = await submitFeedback({
      category: category.value as FeedbackCategory,
      categoryLabel: selectedCategoryLabel.value,
      description: description.value.trim(),
      contact: contact.value.trim(),
      images,
      ...(await collectFeedbackContext())
    });
    submitResult.value = result || {};
    submitted.value = true;
  } catch (error: any) {
    uni.showToast({
      title: formatBleErrorMessage(error, t('提交失败，请稍后重试')),
      icon: 'none'
    });
  } finally {
    submitting.value = false;
  }
};

const copyWechat = () => {
  const wechat = submitResult.value.customerServiceWechat;
  if (!wechat) return;
  uni.setClipboardData({ data: wechat });
};

const previewCustomerServiceQr = () => {
  const qr = submitResult.value.customerServiceQr;
  if (!qr) return;
  uni.previewImage({ urls: [qr] });
};

const saveCustomerServiceQr = () => {
  const qr = submitResult.value.customerServiceQr;
  if (!qr) return;
  uni.downloadFile({
    url: qr,
    success: (downloadRes) => {
      if (downloadRes.statusCode !== 200 || !downloadRes.tempFilePath) {
        uni.showToast({ title: t('二维码保存失败'), icon: 'none' });
        return;
      }
      uni.saveImageToPhotosAlbum({
        filePath: downloadRes.tempFilePath,
        success: () => uni.showToast({ title: t('已保存到相册'), icon: 'none' }),
        fail: (err: any) => {
          const errMsg = String(err?.errMsg || '');
          if (errMsg.includes('auth deny') || errMsg.includes('auth denied')) {
            uni.showModal({
              title: t('提示'),
              content: t('请在系统设置中允许访问相册'),
              confirmText: t('去设置'),
              success: (res) => {
                if (res.confirm) openPermissionSettings();
              }
            });
            return;
          }
          uni.showToast({ title: t('请允许保存到相册'), icon: 'none' });
        }
      });
    },
    fail: () => uni.showToast({ title: t('二维码下载失败'), icon: 'none' })
  });
};

function backToPrevious(){const fallback=()=>uni.switchTab({url:'/pages/mine/mine'});try{if(getCurrentPages().length<=1){fallback();return;}uni.navigateBack({fail:fallback});}catch{fallback();}}

const goHome = () => {
  uni.switchTab({ url: '/pages/awareness/awareness' });
};

const feedbackQueryText=(value:unknown,limit:number,decode=false)=>{
  if(typeof value!=='string')return '';
  let text=value;
  if(decode){try{text=decodeURIComponent(text);}catch{/* Already-decoded percent text remains readable. */}}
  return Array.from(text).slice(0,limit).join('');
};
let feedbackPageActive=true;

onLoad(async (query = {}) => {
  (uni as any).onKeyboardHeightChange?.(handleKeyboardHeightChange);
  sourcePage.value = feedbackQueryText((query as any).source,64);
  sourceFaqId.value = feedbackQueryText((query as any).faqId,64);
  sourceFaqTitle.value = feedbackQueryText((query as any).faqTitle,160,true);
  feedbackInstance?.getOpenerEventChannel?.().on('prefillFeedback',(draft:any)=>{
    if(!feedbackPageActive||typeof draft?.description!=='string'||!usesPreviewFlow.value)return;
    description.value=draft.description.slice(0,500);category.value='other';
    void prepareFeedbackPreview();
  });
  const configIdentity=JSON.stringify([account.userInfo?.id,account.token]);
  try {
    const config = await getCustomerServiceConfig();
    if(!feedbackPageActive||configIdentity!==JSON.stringify([account.userInfo?.id,account.token]))return;
    submitResult.value = { ...submitResult.value, ...(config || {}) };
  } catch {
    // 客服配置获取失败不影响用户提交反馈。
  }
  if(feedbackPageActive)await collectFeedbackContext();
});

onUnload(() => {
  feedbackPageActive=false;
  (uni as any).offKeyboardHeightChange?.(handleKeyboardHeightChange);
});
</script>

<template>
  <view class="feedback-page" :style="[feedbackPageStyle,usesPreviewFlow?displayStyle:undefined]" :class="[{ 'v13-page v13-subpage v13-mine-detail': usesPreviewFlow },usesPreviewFlow?motionClass:'']">
    <view v-if="submitted" class="success-card">
      <view class="success-icon">✓</view>
      <view class="success-title">{{ t('反馈已提交') }}</view>
      <view class="success-desc">{{ t('我们会根据你提交的信息排查问题。') }}</view>
      <view v-if="submitResult.feedbackId" class="feedback-id">{{ t('反馈编号：{id}', { id: submitResult.feedbackId }) }}</view>

      <image
        v-if="submitResult.customerServiceQr"
        class="service-qr"
        :src="submitResult.customerServiceQr"
        mode="aspectFit"
        @tap="previewCustomerServiceQr"
      />
      <view v-if="submitResult.customerServiceQr" class="qr-tip">{{ t('长按或点击查看二维码，添加客服继续沟通') }}</view>
      <view v-if="submitResult.customerServiceWechat" class="wechat-row">
        <text>{{ t('客服微信：{wechat}', { wechat: submitResult.customerServiceWechat }) }}</text>
        <button class="copy-button" @tap="copyWechat">{{ t('复制') }}</button>
      </view>
      <button v-if="submitResult.customerServiceQr" class="secondary-button" @tap="saveCustomerServiceQr">{{ t('保存客服二维码') }}</button>

      <button class="primary-button" @tap="backToPrevious">{{ t('返回上一页') }}</button>
      <button class="secondary-button" @tap="goHome">{{ t('返回首页') }}</button>
    </view>

    <view v-else-if="usesPreviewFlow&&feedbackPreview" class="feedback-preview">
      <view class="section-card"><view class="section-title">{{ t('先核对，再发送。') }}</view><text class="preview-copy">{{ t('以下仅为本次反馈，不自动附带健康记录或开启AI使用。') }}</text><view class="preview-row"><text>{{ t('问题类型') }}</text><text>{{ tt(feedbackPreview.payload.categoryLabel) }}</text></view><text class="preview-copy">{{feedbackPreview.payload.description}}</text><view class="preview-row"><text>{{ t('联系方式') }}</text><text>{{ feedbackPreview.payload.contact || t('未填写') }}</text></view><view class="preview-row"><text>{{ t('账号关联') }}</text><text>{{ t('当前登录账号') }}</text></view><view class="preview-row"><text>{{ t('来源页面') }}</text><text>{{feedbackSourceLabel}}</text></view><text v-if="feedbackPreview.payload.sourceFaqTitle" class="preview-copy">{{ t('问题来源：{title}', { title: feedbackPreview.payload.sourceFaqTitle }) }}</text><view class="image-list"><image v-for="path in feedbackPreview.paths" :key="path" :src="path" mode="aspectFit" class="preview-image"/></view><text v-if="!feedbackPreview.paths.length" class="preview-copy">{{ t('未附图片') }}</text></view>
      <view class="section-card"><view class="section-title">{{ t('本次附带资料') }}</view><template v-if="feedbackPreview.payload.deviceMac||feedbackPreview.payload.systemInfo"><text class="preview-copy">{{ t('设备：{name} · {model}', { name: feedbackPreview.payload.deviceName || t('未提供'), model: feedbackPreview.payload.deviceModel || t('未提供') }) }}</text><text class="preview-copy">{{ t('MAC：{mac}', { mac: feedbackPreview.payload.deviceMac || t('未提供') }) }}</text><text class="preview-copy">{{ t('固件：{version}', { version: feedbackPreview.payload.firmwareVersion || t('未提供') }) }}</text><text class="preview-copy">{{ t('系统：{system}', { system: [feedbackPreview.payload.systemInfo?.brand, feedbackPreview.payload.systemInfo?.model, feedbackPreview.payload.systemInfo?.system].filter(Boolean).join(' ') }) }}</text><text class="preview-copy">{{ t('微信：{version} · SDK {sdk}', { version: feedbackPreview.payload.systemInfo?.version || t('未提供'), sdk: feedbackPreview.payload.systemInfo?.SDKVersion || t('未提供') }) }}</text></template><text v-else class="preview-copy">{{ t('未附带设备或系统信息') }}</text></view>
      <text v-if="previewError" class="preview-copy" role="status">{{previewError}}</text><button class="submit-button" :loading="submitting" :disabled="submitting||!previewSubmitReady" @tap="confirmPreview">{{ submitting ? t('正在提交…') : submitUncertain ? t('重试本次反馈') : t('确认发送这份反馈') }}</button><button v-if="!previewSubmitReady" class="secondary-button" :disabled="previewing" @tap="retryFeedbackCapability">{{ t('重新核对提交服务') }}</button><button class="secondary-button" :disabled="submitting||submitUncertain" @tap="feedbackPreview=null">{{ t('返回修改') }}</button>
    </view>
    <view v-else>
      <view class="section-card">
        <view class="section-title">{{ t('问题类型') }} <text class="required">*</text></view>
        <view class="category-grid">
          <view
            v-for="item in categoryOptions"
            :key="item.value"
            class="category-item"
            :class="{ active: category === item.value }"
            @tap="category = item.value"
          >
            {{ t(item.label) }}
          </view>
        </view>
      </view>

      <view id="feedback-description-card" class="section-card">
        <view class="section-title">{{ t('问题描述') }} <text class="required">*</text></view>
        <textarea
          v-model="description"
          class="description-input"
          maxlength="500"
          :placeholder="descriptionFocused ? '' : descriptionPlaceholder"
          placeholder-class="placeholder"
          :adjust-position="true"
          :cursor-spacing="48"
          confirm-type="done"
          @focus="handleDescriptionFocus"
          @blur="handleDescriptionBlur"
        />
        <view class="counter" :class="{ invalid: descriptionLength > 500 }">{{ descriptionLength }}/500</view>
      </view>

      <view class="section-card">
        <view class="section-title">{{ t('上传图片') }} <text class="optional">{{ t('最多3张，单张不超过5MB') }}</text></view>
        <view class="image-list">
          <view v-for="(path, index) in imagePaths" :key="path" class="image-item">
            <image :src="path" mode="aspectFill" />
            <view class="remove-image" @tap.stop="removeImage(index)">×</view>
          </view>
          <view v-if="canAddImage" class="add-image" @tap="chooseImages">
            <view class="add-plus">＋</view>
            <view>{{ t('添加图片') }}</view>
          </view>
        </view>
      </view>

      <view class="section-card">
        <view class="section-title">{{ t('联系方式') }} <text class="optional">{{ t('选填') }}</text></view>
        <input
          v-model="contact"
          class="contact-input"
          maxlength="50"
          :placeholder="t('手机号、微信号或其他联系方式')"
          placeholder-class="placeholder"
        />
      </view>

      <view class="section-card">
        <view class="section-title">{{ t('设备信息') }}</view>
        <view class="device-info-row">
          <text>{{ t('设备名称') }}</text>
          <text>{{ devicePreview.name }}</text>
        </view>
        <view class="device-info-row">
          <text>{{ t('设备 MAC') }}</text>
          <text>{{ devicePreview.mac }}</text>
        </view>
        <view class="device-info-row">
          <text>{{ t('当前版本') }}</text>
          <text>{{ devicePreview.version }}</text>
        </view>
      </view>

      <view v-if="usesPreviewFlow" class="privacy-note"><view class="preview-row"><text>{{ t('附带设备与系统信息（可选）') }}</text><switch :checked="includeDevice" color="#225b83" @change="changeIncludeDevice"/></view><text>{{ t('当前账号用于关联本次反馈。图片由你选择，不自动附带健康记录。下一步先预览，不会立即上传或发送。') }}</text></view><view v-else class="privacy-note">{{ t('提交后会自动附带账号、设备、系统和来源页面信息，仅用于定位和处理本次问题。') }}</view><text v-if="usesPreviewFlow&&previewError" class="preview-copy" role="status">{{previewError}}</text>

      <button class="submit-button" :loading="submitting" :disabled="submitting||previewing" @tap="handleSubmit">
        {{ submitting ? t('提交中...') : previewing ? t('正在准备预览…') : usesPreviewFlow ? t('预览反馈内容') : t('提交反馈') }}
      </button>
    </view>
  </view>
</template>

<style scoped lang="scss">
.feedback-page {
  min-height: 100vh;
  padding: 28rpx 30rpx 56rpx;
  background: #f1f3f6;
  box-sizing: border-box;
}

.section-card,
.success-card {
  margin-bottom: 24rpx;
  padding: 32rpx;
  border-radius: 30rpx;
  background: #fff;
}

.section-title {
  color: #111827;
  font-size: 32rpx;
  font-weight: 700;
}

.required {
  color: #ff4d6d;
}

.optional {
  margin-left: 12rpx;
  color: #9aa1ae;
  font-size: 24rpx;
  font-weight: 400;
}

.category-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 20rpx;
  margin-top: 26rpx;
}

.category-item {
  padding: 22rpx 14rpx;
  border: 1rpx solid #e6eaf0;
  border-radius: 22rpx;
  color: #4b5563;
  font-size: 28rpx;
  text-align: center;
}

.category-item.active {
  border-color: #3176ff;
  background: rgba(49, 118, 255, 0.1);
  color: #3176ff;
  font-weight: 700;
}

.description-input {
  width: 100%;
  min-height: 260rpx;
  margin-top: 22rpx;
  padding: 24rpx;
  border-radius: 22rpx;
  background: #f7f8fb;
  box-sizing: border-box;
  color: #111827;
  font-size: 28rpx;
  line-height: 1.55;
}

.placeholder {
  color: #a7abb3;
}

.counter {
  margin-top: 12rpx;
  color: #9aa1ae;
  font-size: 24rpx;
  text-align: right;
}

.counter.invalid {
  color: #ff4d6d;
}

.image-list {
  display: flex;
  flex-wrap: wrap;
  gap: 18rpx;
  margin-top: 24rpx;
}

.image-item,
.add-image {
  position: relative;
  width: 164rpx;
  height: 164rpx;
  border-radius: 22rpx;
  overflow: hidden;
}

.image-item image {
  width: 100%;
  height: 100%;
}

.remove-image {
  position: absolute;
  top: 8rpx;
  right: 8rpx;
  width: 36rpx;
  height: 36rpx;
  border-radius: 50%;
  background: rgba(17, 24, 39, 0.72);
  color: #fff;
  font-size: 28rpx;
  line-height: 36rpx;
  text-align: center;
}

.add-image {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border: 1rpx dashed #c8d0dc;
  color: #7b8494;
  font-size: 24rpx;
}

.add-plus {
  margin-bottom: 8rpx;
  color: #3176ff;
  font-size: 42rpx;
}

.contact-input {
  height: 88rpx;
  margin-top: 22rpx;
  padding: 0 24rpx;
  border-radius: 22rpx;
  background: #f7f8fb;
  color: #111827;
  font-size: 28rpx;
}

.privacy-note {
  margin: 18rpx 8rpx 28rpx;
  color: #8b93a3;
  font-size: 24rpx;
  line-height: 1.5;
}

.device-info-row {
  display: flex;
  justify-content: space-between;
  gap: 20rpx;
  margin-top: 22rpx;
  color: #6b7280;
  font-size: 26rpx;
  line-height: 1.35;
}

.device-info-row text:last-child {
  max-width: 430rpx;
  color: #111827;
  text-align: right;
  word-break: break-all;
}

.submit-button,
.primary-button,
.secondary-button {
  height: 96rpx;
  border-radius: 28rpx;
  font-size: 32rpx;
  font-weight: 700;
  line-height: 96rpx;
}

.submit-button,
.primary-button {
  background: #3176ff;
  color: #fff;
}

.submit-button::after,
.primary-button::after,
.secondary-button::after,
.copy-button::after {
  border: none;
}

.secondary-button {
  margin-top: 20rpx;
  background: #eef2f7;
  color: #3176ff;
}

.success-card {
  padding-top: 52rpx;
  text-align: center;
}

.success-icon {
  width: 96rpx;
  height: 96rpx;
  margin: 0 auto 24rpx;
  border-radius: 50%;
  background: #18c58f;
  color: #fff;
  font-size: 54rpx;
  line-height: 96rpx;
}

.success-title {
  color: #111827;
  font-size: 40rpx;
  font-weight: 800;
}

.success-desc,
.feedback-id {
  margin-top: 16rpx;
  color: #6b7280;
  font-size: 28rpx;
}

.service-qr {
  width: 260rpx;
  height: 260rpx;
  margin: 34rpx auto 8rpx;
}

.qr-tip {
  margin-top: 8rpx;
  color: #8b93a3;
  font-size: 24rpx;
}

.wechat-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 16rpx;
  margin: 22rpx 0 34rpx;
  color: #4b5563;
  font-size: 26rpx;
}

.copy-button {
  margin: 0;
  padding: 0 24rpx;
  height: 56rpx;
  border-radius: 999rpx;
  background: rgba(49, 118, 255, 0.1);
  color: #3176ff;
  font-size: 24rpx;
  line-height: 56rpx;
}
</style>

<style scoped>.preview-copy{display:block;font-size:var(--v2-caption-size,26rpx);line-height:1.85;color:#526b7c;margin:24rpx 0;white-space:pre-wrap;overflow-wrap:anywhere}.preview-row{display:flex;flex-wrap:wrap;justify-content:space-between;gap:20rpx;min-height:44px;align-items:center;font-size:var(--v2-body-size,30rpx);color:#163348}.preview-image{width:180rpx;height:180rpx}.feedback-preview .section-title{font-size:var(--v2-heading-size,40rpx);line-height:1.7}.feedback-preview button[disabled]{opacity:.5}</style>
