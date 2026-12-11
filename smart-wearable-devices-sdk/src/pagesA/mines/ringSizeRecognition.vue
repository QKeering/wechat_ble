<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { useAppearancePage } from '@/appearance/useAppearance';
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { computed, nextTick, ref } from 'vue';
import { recognizeRingSizePhoto, submitRingSizeCorrection, type RingSizeRecognitionResult } from '@/api/ringSizeRecognition';
import { appendRingDiagnosticLog } from '@/utils/ringDiagnosticLog';
import { useI18n } from '@/i18n';

const MAX_IMAGE_SIZE = 10 * 1024 * 1024;
const { t } = useI18n();
type HandSide = 'left' | 'right';
type FingerName = 'thumb' | 'index' | 'middle' | 'ring' | 'little';

const HAND_OPTIONS = computed<Array<{ value: HandSide; label: string }>>(() => [
  { value: 'left', label: t('左手') },
  { value: 'right', label: t('右手') }
]);
const FINGER_OPTIONS = computed<Array<{ value: FingerName; label: string }>>(() => [
  { value: 'thumb', label: t('拇指') },
  { value: 'index', label: t('食指') },
  { value: 'middle', label: t('中指') },
  { value: 'ring', label: t('无名指') },
  { value: 'little', label: t('小指') }
]);
const RING_SIZE_OPTIONS = [6, 7, 8, 9, 10, 11, 12, 13];

const imagePath = ref('');
const isRecognizing = ref(false);
const isChoosingPhoto = ref(false);
const result = ref<RingSizeRecognitionResult | null>(null);
const lastRecognitionDetails = ref<RingSizeRecognitionResult | null>(null);
const recognitionMessage = ref(t('拍摄后将自动识别，无需点击照片标点。'));
const showExample = ref(false);
const selectedHand = ref<HandSide | ''>('');
const selectedFinger = ref<FingerName | ''>('');
const correctionRingSize = ref<number | null>(null);
const correctionNote = ref('');
const isSubmittingCorrection = ref(false);
const correctionSubmitted = ref(false);
const targetFinger = computed(() => selectedHand.value && selectedFinger.value ? `${selectedHand.value}_${selectedFinger.value}` : '');
const targetFingerLabel = computed(() => {
  const hand = HAND_OPTIONS.value.find(item => item.value === selectedHand.value)?.label || '';
  const finger = FINGER_OPTIONS.value.find(item => item.value === selectedFinger.value)?.label || '';
  return hand && finger ? `${hand}${finger}` : '';
});
const photoStatusMessage = computed(() => {
  if (imagePath.value && !isRecognizing.value && !result.value) {
    return t('本次照片未完成识别，请查看下方提示后重试。');
  }
  return recognitionMessage.value;
});
const correctionPickerIndex = computed(() => {
  const index = RING_SIZE_OPTIONS.indexOf(correctionRingSize.value || RING_SIZE_OPTIONS[0]);
  return Math.max(0, index);
});
const correctionPickerText = computed(() => correctionRingSize.value ? t('实际合适：{size} 号', { size: correctionRingSize.value }) : t('请选择实际合适的戒号'));

const hasSingleJointMeasurement = (recognized: RingSizeRecognitionResult) =>
  recognized.calculationVersion === 'local-card-v2' || recognized.calculationVersion === 'local-card-v3';
const hasKnuckleBasedResult = (recognized: RingSizeRecognitionResult) =>
  (hasSingleJointMeasurement(recognized)
    && typeof recognized.knuckleDiameterMm === 'number'
    && typeof recognized.ringSize === 'number')
  || ((recognized.calculationVersion === 'knuckle-v2' || recognized.calculationVersion === 'local-card-v1')
  && typeof recognized.wearingPositionDiameterMm === 'number'
  && typeof recognized.knuckleDiameterMm === 'number');

const toPublicRecognitionMessage = (message: string | undefined, fallback: string) => {
  const text = String(message || '').trim();
  // Older server deployments can return the vision model's raw field names and
  // speculative explanations. They do not help a user take a better picture.
  if (/(fingerWidthPx|knuckleWidthPx|referenceLengthPx|usable|模型内部|同一平面|一个平面|皮肤横向宽度)/i.test(text)) {
    return t('暂时未能稳定定位待测手指和标准卡片的测量点，请调整拍摄位置后再试。');
  }
  return text || fallback;
};

const scrollToRecognitionResult = async () => {
  await nextTick();
  const firstNode = (value: UniApp.NodeInfo | UniApp.NodeInfo[]) => Array.isArray(value) ? value[0] : value;
  let resultRect: UniApp.NodeInfo | undefined;
  let viewport: UniApp.NodeInfo | undefined;
  const query = uni.createSelectorQuery();
  query.select('.result-card').boundingClientRect((value) => {
    resultRect = firstNode(value);
  });
  query.selectViewport().scrollOffset((value) => {
    viewport = firstNode(value);
  });
  query.exec(() => {
      if (!resultRect || !viewport || typeof resultRect.top !== 'number') return;
      uni.pageScrollTo({
        scrollTop: Math.max(0, resultRect.top + (viewport.scrollTop || 0) - 18),
        duration: 360,
      });
    });
};

const toggleExample = () => {
  showExample.value = !showExample.value;
};

const rerunForSelectedFinger = () => {
  result.value = null;
  lastRecognitionDetails.value = null;
  correctionRingSize.value = null;
  correctionNote.value = '';
  correctionSubmitted.value = false;
  if (!imagePath.value || isRecognizing.value || !targetFinger.value) return;
  void recognizePhoto(imagePath.value);
};

const selectHand = (hand: HandSide) => {
  if (selectedHand.value === hand) return;
  selectedHand.value = hand;
  rerunForSelectedFinger();
};

const selectFinger = (finger: FingerName) => {
  if (selectedFinger.value === finger) return;
  selectedFinger.value = finger;
  rerunForSelectedFinger();
};

const recognizePhoto = async (path: string) => {
  if (!targetFinger.value) {
    recognitionMessage.value = t('请先选择待测手指，再拍照识别。');
    return;
  }
  isRecognizing.value = true;
  result.value = null;
  lastRecognitionDetails.value = null;
  correctionRingSize.value = null;
  correctionNote.value = '';
  correctionSubmitted.value = false;
  recognitionMessage.value = t('正在自动识别{finger}和参照物，请稍候…', { finger: targetFingerLabel.value });
  uni.showLoading({ title: t('正在自动识别'), mask: true });
  try {
    const recognized = await recognizeRingSizePhoto(path, targetFinger.value);
    lastRecognitionDetails.value = recognized;
    if (recognized.status === 'ok') {
      if (recognized.calculationVersion === 'local-card-v3'
        && (recognized.recognitionRelease !== 'ring-size-20261028.3'
          || recognized.measurementRelease !== 'ring-outline-20261028.3')) {
        recognitionMessage.value = t('识别服务正在更新，本次结果暂不可用，请稍后重试。');
        return;
      }
      if (!hasKnuckleBasedResult(recognized)) {
        recognitionMessage.value = t('识别服务正在更新，请稍后重新识别。');
        return;
      }
      result.value = recognized;
      recognitionMessage.value = toPublicRecognitionMessage(recognized.message, t('已完成自动识别。'));
      showExample.value = false;
      void scrollToRecognitionResult();
      return;
    }
    recognitionMessage.value = toPublicRecognitionMessage(recognized.message, t('无法可靠识别本次照片，请重新拍摄。'));
  } catch (error) {
    recognitionMessage.value = toPublicRecognitionMessage(
      error instanceof Error ? error.message : '',
      t('自动识别失败，请稍后重试。')
    );
  } finally {
    isRecognizing.value = false;
    uni.hideLoading();
  }
};

const copyRecognitionDetails = () => {
  const value = lastRecognitionDetails.value;
  if (!value) return;
  // Deliberately exclude photo paths, image bytes, account IDs and tokens.
  uni.setClipboardData({ data: JSON.stringify({
    recognitionRelease: value.recognitionRelease,
    recognitionFingerprint: value.recognitionFingerprint,
    measurementRelease: value.measurementRelease,
    measurementFingerprint: value.measurementFingerprint,
    measurementRuntime: value.measurementRuntime,
    inputBytes: value.inputBytes,
    inputFingerprint: value.inputFingerprint,
    calculationVersion: value.calculationVersion,
    status: value.status,
    failureCode: value.failureCode,
    targetFinger: value.targetFinger,
    ringSize: value.ringSize,
    widthMm: value.measuredFingerWidthMm,
    estimatedDiameterMm: value.measuredFingerDiameterMm,
    conversionRatio: value.fittingConversionRatio,
  }, null, 2) });
};

const selectCorrectionRingSize = (event: { detail?: { value?: string | number } }) => {
  const index = Number(event.detail?.value);
  correctionRingSize.value = RING_SIZE_OPTIONS[index] || null;
};

const submitCorrection = async () => {
  if (!result.value || isSubmittingCorrection.value || correctionSubmitted.value) return;
  if (!correctionRingSize.value) {
    uni.showToast({ title: t('请选择实际合适的戒号'), icon: 'none' });
    return;
  }
  if (correctionRingSize.value === result.value.ringSize) {
    uni.showToast({ title: t('与自动推荐一致，无需提交修正'), icon: 'none' });
    return;
  }
  isSubmittingCorrection.value = true;
  try {
    if (!result.value.referenceRecordId) {
      throw new Error(t('本次个人测量记录未保存，请重新识别后再提交修正'));
    }
    await submitRingSizeCorrection(result.value.referenceRecordId, correctionRingSize.value, correctionNote.value);
    correctionSubmitted.value = true;
    uni.showToast({ title: t('修正结果已提交'), icon: 'success' });
  } catch (error) {
    uni.showToast({
      title: error instanceof Error ? error.message : t('修正结果提交失败，请稍后重试'),
      icon: 'none',
      duration: 2600,
    });
  } finally {
    isSubmittingCorrection.value = false;
  }
};

const chooseImage = () => {
  if (isRecognizing.value || isChoosingPhoto.value) return;
  if (!targetFinger.value) {
    uni.showToast({ title: t('请先选择待测手指'), icon: 'none' });
    return;
  }
  const fail = (error: unknown) => {
    isChoosingPhoto.value = false;
    const detail = error as { errMsg?: string; message?: string; errno?: number; errCode?: number };
    const message = String(detail?.errMsg || detail?.message || error || '');
    appendRingDiagnosticLog('RING SIZE', 'photo-picker-failed', { message: message.slice(0, 300), errno: detail?.errno, errCode: detail?.errCode });
    if (/cancel/i.test(message) && !/auth|privacy|permission/i.test(message)) return;
    const declaration = /not.*declared|privacy agreement/i.test(message) || detail?.errno === 112;
    const denied = /auth|permission|deny|denied|privacy/i.test(message);
    // 该页面也会在 Android/iOS App 内打开，不能再引导用户去微信设置里找权限。
    let isAppRuntime = false;
    try {
      const platform = `${uni.getSystemInfoSync().uniPlatform || ''}`;
      isAppRuntime = platform === 'app-plus' || platform === 'app';
    } catch {
      // 取不到平台信息时按小程序文案处理
    }
    const deniedGuide = isAppRuntime
      ? t('请在系统设置中允许本应用使用相机和相册，再返回重试。')
      : t('请检查微信中的小程序权限，以及 iPhone「设置 → 微信」中的相机和照片权限，再返回重试。');
    const content = declaration
      ? t('小程序拍照权限配置尚未完善，请反馈客服处理后重试。')
      : denied ? deniedGuide
      : t('未能打开相机或相册，请重新尝试；若仍失败，请更新微信后再试。');
    recognitionMessage.value = content;
    uni.showModal({ title: t('无法选择照片'), content, showCancel: false });
  };
  const acceptPhoto = (path: string, size?: number) => {
    isChoosingPhoto.value = false;
    if (!path) { fail(new Error(t('选择结果没有可用照片'))); return; }
    if (size && size > MAX_IMAGE_SIZE) {
      uni.showToast({ title: t('图片不能超过10MB'), icon: 'none' });
      return;
    }
    imagePath.value = path;
    void recognizePhoto(path);
  };
  isChoosingPhoto.value = true;
  appendRingDiagnosticLog('RING SIZE', 'photo-picker-start', {});
  try {
    // #ifdef MP-WEIXIN
    const mediaApi = (globalThis as typeof globalThis & { wx?: { chooseMedia?: (options: {
      count: number; mediaType: string[]; sourceType: string[]; sizeType: string[];
      success: (res: { tempFiles?: Array<{ tempFilePath?: string; size?: number }> }) => void;
      fail: (error: unknown) => void; complete: () => void;
    }) => void } }).wx;
    if (typeof mediaApi?.chooseMedia === 'function') {
      mediaApi.chooseMedia({
        count: 1, mediaType: ['image'], sourceType: ['camera', 'album'], sizeType: ['original'],
        success: res => acceptPhoto(res.tempFiles?.[0]?.tempFilePath || '', res.tempFiles?.[0]?.size),
        fail,
        complete: () => { isChoosingPhoto.value = false; }
      });
      return;
    }
    // #endif
    uni.chooseImage({
    count: 1,
    sizeType: ['original'],
    sourceType: ['camera', 'album'],
    success: (res) => {
      const path = res.tempFilePaths?.[0] || '';
      const tempFiles = Array.isArray(res.tempFiles) ? res.tempFiles : [];
      const file = tempFiles[0] as { size?: number } | undefined;
      acceptPhoto(path, file?.size);
    },
    fail,
    complete: () => { isChoosingPhoto.value = false; }
    });
  } catch (error) { fail(error); }
};
</script>

<template>
  <view class="ring-size-page" :class="[{ 'v13-page v13-subpage v13-mine-detail': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <view class="section-card finger-card">
      <view class="section-title">{{ t('选择待测手指') }}</view>
      <view class="section-subtitle">{{ t('仅测量你选择的手指，避免多根手指同时入镜时识别错误。') }}</view>
      <view class="option-label">{{ t('手') }}</view>
      <view class="option-row">
        <view
          v-for="hand in HAND_OPTIONS"
          :key="hand.value"
          class="option-chip"
          :class="{ selected: selectedHand === hand.value }"
          @tap="selectHand(hand.value)"
        >{{ hand.label }}</view>
      </view>
      <view class="option-label">{{ t('手指') }}</view>
      <view class="option-row finger-options">
        <view
          v-for="finger in FINGER_OPTIONS"
          :key="finger.value"
          class="option-chip"
          :class="{ selected: selectedFinger === finger.value }"
          @tap="selectFinger(finger.value)"
        >{{ finger.label }}</view>
      </view>
      <view class="selected-finger-note" :class="{ pending: !targetFingerLabel }">
        {{ targetFingerLabel ? t('本次将测量：{finger}', { finger: targetFingerLabel }) : t('请先选择左右手和待测手指') }}
      </view>
    </view>

    <view class="section-card guide-card">
      <view class="section-title">{{ t('拍摄要求') }}</view>
      <view class="composition-rule"><text>{{ t('拍摄范围：画面只能保留待测手和一张完整标准卡片。') }}</text> {{ t('请移开键盘、纸张格线、其他卡片和杂物。') }}</view>
      <view class="guide-row"><text class="guide-number">1</text><text>{{ t('选择{finger}后，把手背和标准信用卡的完整长边一起拍入镜头。', { finger: targetFingerLabel || t('待测手指') }) }}</text></view>
      <view class="guide-row"><text class="guide-number">2</text><text>{{ t('取下戒指，五指自然分开；手和卡片平放桌面，卡片靠近待测手指，四个角完整可见。') }}</text></view>
      <view class="guide-row"><text class="guide-number">3</text><text>{{ t('从正上方拍摄，光线均匀。请拍卡片背面或遮挡卡号，避免个人信息入镜。') }}</text></view>
      <view class="reference-note">{{ t('只需拍照，无需手动描线。系统会自动检查卡片和手指边缘，不合格时提示具体重拍原因。') }}</view>
      <view class="privacy-tip">{{ t('照片仅用于本次服务端本地识别；后端不保存原图，也不会上传给第三方识别平台。') }}</view>
      <view class="example-heading" @tap="toggleExample">
        <view class="example-title">{{ t('拍摄示范') }}</view>
        <view v-if="showExample" class="example-toggle">{{ t('收起') }} <text class="example-arrow">⌃</text></view>
        <view v-else class="example-toggle">{{ t('查看示范') }} <text class="example-arrow">›</text></view>
      </view>
      <view v-if="showExample" class="example-content">
        <view class="example-case">
          <image class="example-image" src="./ring-size-photo-card-example.jpg" mode="widthFix" />
          <view class="example-caption">{{ t('只拍手背和一张完整标准卡片；卡片背面朝上或遮挡卡号，避免个人信息入镜。') }}</view>
        </view>
      </view>
    </view>

    <view class="section-card">
      <view class="photo-heading">
        <view>
          <view class="section-title">{{ t('测量照片') }}</view>
          <view class="section-subtitle">{{ photoStatusMessage }}</view>
        </view>
        <view v-if="isRecognizing" class="status-badge processing">{{ t('识别中') }}</view>
        <view v-else-if="result" class="status-badge success">{{ t('已识别') }}</view>
      </view>

      <view v-if="!imagePath" class="empty-photo" @tap="chooseImage">
        <view class="camera-icon">＋</view>
        <view class="empty-photo-title">{{ t('拍摄并自动识别') }}</view>
        <view class="empty-photo-desc">{{ t('仅保留手背和完整标准卡片，移开其他物品') }}</view>
      </view>

      <view v-else class="photo-preview">
        <image class="measurement-image" :src="imagePath" mode="widthFix" />
        <view v-if="isRecognizing" class="recognition-mask">
          <view class="recognition-spinner"></view>
          <view>{{ t('正在自动定位手指和参照物') }}</view>
        </view>
      </view>

      <view v-if="imagePath" class="photo-actions">
        <view class="text-action" :class="{ disabled: isRecognizing }" @tap="chooseImage">{{ t('重新拍摄') }}</view>
        <view v-if="!isRecognizing && !result" class="text-action" @tap="recognizePhoto(imagePath)">{{ t('重新识别') }}</view>
      </view>
    </view>

    <view v-if="imagePath && !isRecognizing && !result" class="error-card">{{ recognitionMessage }}</view>
    <view v-if="lastRecognitionDetails && !isRecognizing" class="reference-note">
      <text>{{ t('识别版本：{version}', { version: lastRecognitionDetails.recognitionRelease || t('未提供') }) }}</text>
      <view class="text-action" @tap="copyRecognitionDetails">{{ t('复制识别详情') }}</view>
    </view>

      <view v-if="result" class="result-card">
        <view class="result-heading">
          <view>
            <view class="result-overline">{{ t('自动识别结果') }}</view>
            <view class="result-title">{{ t('估算戒号 {size} 号', { size: result.ringSize }) }}</view>
            <view class="result-target">{{ t('测量手指：{finger}', { finger: result.targetFingerLabel || targetFingerLabel }) }}</view>
            <view class="result-rule">{{ t('照片估算仅供参考，请以实际试戴为准') }}</view>
        </view>
        <view class="quality-badge" :class="{ medium: result.qualityLabel === '中' }">
          {{ result.provider === 'local' ? t('待试戴确认') : t('自动测量参考') }}
        </view>
      </view>
      <view class="result-data" :class="{ compact: hasSingleJointMeasurement(result) }">
        <view v-if="!hasSingleJointMeasurement(result)"><text>{{ t('佩戴处宽度') }}</text><strong>{{ result.wearingPositionDiameterMm || result.measuredFingerWidthMm || result.measuredFingerDiameterMm }} mm</strong></view>
        <view><text>{{ t('指关节通行宽度') }}</text><strong>{{ result.knuckleDiameterMm || result.measuredFingerWidthMm || result.measuredFingerDiameterMm }} mm</strong></view>
        <view><text>{{ t('对应尺码内径') }}</text><strong>{{ result.innerDiameterMm }} mm</strong></view>
      </view>
      <view v-if="result.referenceKind === 'ruler'" class="reference-note">{{ t('已自动按直尺 0–5cm 刻度（50mm）换算。') }}</view>
      <view v-else class="reference-note">{{ t('已自动按标准卡片长边（85.6mm）换算。') }}</view>
      <view v-for="warning in result.warnings || []" :key="warning" class="result-warning">{{ warning }}</view>
      <view class="result-note">{{ t('单张照片无法测得完整手指周长，请勿仅凭估算结果购买。建议用试戴套件确认舒适且能顺利经过关节的尺码。') }}</view>
      <view class="correction-card">
        <view class="correction-title">{{ t('结果不准确？提交试戴后的实际戒号') }}</view>
        <view class="correction-desc">{{ t('仅当自动推荐不合适时提交。该数据会作为后续校准的参考，不保存本次照片。') }}</view>
        <picker :range="RING_SIZE_OPTIONS" :value="correctionPickerIndex" @change="selectCorrectionRingSize">
          <view class="correction-picker" :class="{ selected: correctionRingSize }">
            <text>{{ correctionPickerText }}</text><text class="correction-arrow">›</text>
          </view>
        </picker>
        <textarea v-model="correctionNote" class="correction-note-input" maxlength="120" :placeholder="t('可填写试戴感受，例如 9 号偏紧')" />
        <view class="correction-submit" :class="{ disabled: !correctionRingSize || isSubmittingCorrection || correctionSubmitted }" @tap="submitCorrection">
          {{ correctionSubmitted ? t('已提交修正结果') : (isSubmittingCorrection ? t('正在提交…') : t('提交修正结果')) }}
        </view>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.ring-size-page { min-height: 100vh; padding: 28rpx 30rpx 56rpx; background: #f1f3f6; box-sizing: border-box; }
.section-card, .result-card, .error-card { border-radius: 30rpx; background: #fff; }
.section-title { color: #111827; font-size: 32rpx; font-weight: 700; }
.section-subtitle { margin-top: 8rpx; color: #7b8494; font-size: 24rpx; line-height: 1.45; }
.section-card, .result-card { margin-top: 24rpx; padding: 30rpx; }
.option-label { margin-top: 24rpx; color: #526078; font-size: 23rpx; font-weight: 700; }
.option-row { display: flex; flex-wrap: wrap; gap: 14rpx; margin-top: 14rpx; }
.option-chip { min-width: 116rpx; padding: 15rpx 18rpx; border: 2rpx solid #dce4f1; border-radius: 16rpx; color: #586174; font-size: 25rpx; line-height: 1; text-align: center; box-sizing: border-box; }
.option-chip.selected { border-color: #3176ff; background: #edf4ff; color: #2466d9; font-weight: 700; }
.finger-options .option-chip { min-width: 0; flex: 1 1 116rpx; }
.selected-finger-note { margin-top: 22rpx; padding: 16rpx 18rpx; border-radius: 16rpx; background: #edf4ff; color: #2466d9; font-size: 24rpx; font-weight: 700; }
.selected-finger-note.pending { background: #f5f7fa; color: #8993a5; font-weight: 400; }
.guide-row { display: flex; align-items: flex-start; gap: 14rpx; margin-top: 20rpx; color: #586174; font-size: 25rpx; line-height: 1.55; }
.composition-rule { margin-top: 18rpx; padding: 18rpx 20rpx; border-radius: 16rpx; background: #fff4dc; color: #8b5d11; font-size: 24rpx; line-height: 1.55; }
.composition-rule text { color: #6f4600; font-weight: 700; }
.guide-number { display: flex; flex: 0 0 auto; align-items: center; justify-content: center; width: 32rpx; height: 32rpx; margin-top: 2rpx; border-radius: 50%; background: rgba(49, 118, 255, 0.12); color: #3176ff; font-size: 20rpx; font-weight: 700; }
.privacy-tip { margin-top: 22rpx; padding: 16rpx 18rpx; border-radius: 16rpx; background: #f4f8ff; color: #5c6d85; font-size: 23rpx; line-height: 1.45; }
.example-heading { display: flex; align-items: center; justify-content: space-between; gap: 16rpx; margin-top: 28rpx; }
.example-title { color: #1d2939; font-size: 27rpx; font-weight: 700; }
.example-toggle { padding: 8rpx 14rpx; border-radius: 999rpx; background: #eaf2ff; color: #3176ff; font-size: 22rpx; }
.example-arrow { margin-left: 4rpx; font-size: 26rpx; line-height: 1; }
.example-case + .example-case { margin-top: 22rpx; }
.example-image { display: block; width: 100%; margin-top: 16rpx; border-radius: 22rpx; }
.example-caption { margin-top: 12rpx; color: #7b8494; font-size: 23rpx; line-height: 1.45; }
.photo-heading, .result-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16rpx; }
.status-badge, .quality-badge { flex: 0 0 auto; padding: 8rpx 14rpx; border-radius: 999rpx; font-size: 22rpx; font-weight: 700; }
.status-badge.processing { background: #fff5dd; color: #c37a08; }
.status-badge.success, .quality-badge { background: rgba(49, 118, 255, 0.1); color: #3176ff; }
.empty-photo { display: flex; min-height: 390rpx; flex-direction: column; align-items: center; justify-content: center; margin-top: 26rpx; border: 2rpx dashed #cbd6e8; border-radius: 26rpx; background: #f8faff; }
.camera-icon { display: flex; align-items: center; justify-content: center; width: 84rpx; height: 84rpx; border-radius: 50%; background: #e4edff; color: #3176ff; font-size: 56rpx; line-height: 1; }
.empty-photo-title { margin-top: 18rpx; color: #1f2937; font-size: 29rpx; font-weight: 700; }
.empty-photo-desc { margin-top: 8rpx; color: #8b93a3; font-size: 24rpx; }
.photo-preview { position: relative; min-height: 360rpx; margin-top: 26rpx; overflow: hidden; border-radius: 26rpx; background: #131722; }
.measurement-image { display: block; width: 100%; min-height: 360rpx; }
.recognition-mask { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 18rpx; background: rgba(17, 24, 39, 0.74); color: #fff; font-size: 26rpx; }
.recognition-spinner { width: 56rpx; height: 56rpx; border: 7rpx solid rgba(255, 255, 255, 0.28); border-top-color: #fff; border-radius: 50%; animation: ring-size-spin 0.9s linear infinite; }
@keyframes ring-size-spin { to { transform: rotate(360deg); } }
.photo-actions { display: flex; justify-content: space-between; margin-top: 20rpx; }
.text-action { color: #3176ff; font-size: 25rpx; }
.text-action.disabled { color: #bac1cd; }
.error-card { margin-top: 24rpx; padding: 24rpx 28rpx; background: #fff2f3; color: #e34c60; font-size: 25rpx; line-height: 1.5; }
.result-card { background: linear-gradient(145deg, #eff5ff 0%, #ffffff 76%); }
.result-overline { color: #6382ba; font-size: 23rpx; font-weight: 700; }
.result-title { margin-top: 10rpx; color: #162033; font-size: 34rpx; font-weight: 700; }
.result-title text { color: #2d6fed; font-size: 52rpx; }
.result-target { margin-top: 8rpx; color: #5275af; font-size: 23rpx; }
.result-rule { margin-top: 6rpx; color: #718096; font-size: 22rpx; }
.quality-badge.medium { background: #fff5dd; color: #c37a08; }
.result-data { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14rpx; margin-top: 30rpx; }
.result-data.compact { grid-template-columns: repeat(2, 1fr); }
.result-data view { padding: 18rpx 12rpx; border-radius: 18rpx; background: rgba(255, 255, 255, 0.78); }
.result-data text, .result-data strong { display: block; }
.result-data text { color: #7f899a; font-size: 21rpx; }
.result-data strong { margin-top: 10rpx; color: #1d2939; font-size: 24rpx; }
.reference-note { margin-top: 20rpx; color: #5372a7; font-size: 23rpx; }
.result-warning { margin-top: 16rpx; padding: 16rpx 18rpx; border-radius: 16rpx; background: #fff7e7; color: #a76b11; font-size: 24rpx; line-height: 1.45; }
.result-note { margin-top: 22rpx; color: #718096; font-size: 23rpx; line-height: 1.55; }
.correction-card { margin-top: 24rpx; padding: 22rpx; border-radius: 20rpx; background: #f7faff; border: 2rpx solid #dbe8ff; }
.correction-title { color: #244d95; font-size: 26rpx; font-weight: 700; }
.correction-desc { margin-top: 8rpx; color: #718096; font-size: 22rpx; line-height: 1.5; }
.correction-picker { display: flex; align-items: center; justify-content: space-between; margin-top: 18rpx; padding: 19rpx 18rpx; border: 2rpx solid #d5deed; border-radius: 14rpx; color: #8792a4; font-size: 25rpx; background: #fff; }
.correction-picker.selected { border-color: #7da8f6; color: #245fcb; }
.correction-arrow { color: #6994df; font-size: 34rpx; line-height: 1; }
.correction-note-input { width: 100%; height: 112rpx; margin-top: 14rpx; padding: 16rpx 18rpx; box-sizing: border-box; border: 2rpx solid #dfe6f1; border-radius: 14rpx; background: #fff; color: #27364e; font-size: 23rpx; line-height: 1.45; }
.correction-submit { margin-top: 18rpx; padding: 19rpx; border-radius: 14rpx; background: #3176ff; color: #fff; font-size: 26rpx; font-weight: 700; text-align: center; }
.correction-submit.disabled { background: #b9c8e4; }
</style>
