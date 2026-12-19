<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { useI18n, usePageTitle } from '@/i18n';
import { useAppearancePage } from '@/appearance/useAppearance';
const { t } = useI18n();
usePageTitle(() => t('使用指南'));
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { computed, ref } from 'vue';
import { onLoad } from '@dcloudio/uni-app';
import { getfqaGuidList } from '@/common/api/userGuide';
import type { FqaGuidItem } from '@/types/api/userGuides';
import { getMiniProgramVersionText } from '@/utils/miniProgramVersion';

type LocalGuideItem = {
  id: string;
  title: string;
  local: true;
};

const guideList = ref<FqaGuidItem[]>([]);
const questionList = ref<FqaGuidItem[]>([]);
const loading = ref(false);
const miniProgramVersionText = computed(getMiniProgramVersionText);

const localGuideItems: LocalGuideItem[] = [
  {
    id: 'charging-case-indicator',
    title: '充电仓状态指示灯说明',
    local: true
  }
];

const localQuestionItems: LocalGuideItem[] = [
  {
    id: 'ring-connect-failed',
    title: '连接不上戒指',
    local: true
  }
];

const fallbackGuideItems = [
  '请保持戒指有电，并确保戒指贴合佩戴。',
  '在“我的”页面点击去配对或重新连接设备。',
  '连接成功后进入首页下拉刷新，同步历史数据后查看活动记录。'
];

const displayedGuideItems = computed(() => {
  const localTitles = new Set(localGuideItems.map((item) => item.title));
  return [...localGuideItems, ...guideList.value.filter((item) => !localTitles.has(item.title || ''))];
});

const displayedQuestionItems = computed(() => {
  const localTitles = new Set(localQuestionItems.map((item) => item.title));
  return [...localQuestionItems, ...questionList.value.filter((item) => !localTitles.has(item.title || ''))];
});

const openDetail = (item: FqaGuidItem | LocalGuideItem) => {
  const title = encodeURIComponent(t(item.title || '使用指南'));
  if ('local' in item && item.local) {
    (uni as any).$uv.route(`/pagesA/mines/detail?local=${item.id}&title=${title}`);
    return;
  }
  if (!item?.id) return;
  (uni as any).$uv.route(`/pagesA/mines/detail?id=${item.id}&title=${title}`);
};

onLoad(async () => {
  loading.value = true;
  try {
    const [guides, questions] = await Promise.allSettled([
      getfqaGuidList({ type: 2 }),
      getfqaGuidList({ type: 1 })
    ]);
    guideList.value = guides.status === 'fulfilled' && Array.isArray(guides.value) ? guides.value : [];
    questionList.value = questions.status === 'fulfilled' && Array.isArray(questions.value) ? questions.value : [];
  } catch {
    guideList.value = [];
    questionList.value = [];
  } finally {
    loading.value = false;
  }
});
</script>
<template>
  <view class="mine-list-page p-30" :class="[{ 'v13-page v13-subpage v13-mine-detail': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <view class="page-title">{{ t('使用指南') }}</view>
    <view
      v-for="item in displayedGuideItems"
      :key="item.id"
      @click="openDetail(item)"
      class="bg-white p-40 r-50 flex jc-between ai-center mb-30"
    >
      <view class="fs-36">{{ t(item.title) }}</view>
      <uv-icon name="arrow-right" color="#010101" size="14"></uv-icon>
    </view>
    <view v-if="!loading && guideList.length === 0" class="fallback-card">
      <view v-for="(item, index) in fallbackGuideItems" :key="item" class="fallback-item">
        {{ index + 1 }}. {{ t(item) }}
      </view>
    </view>

    <view
      v-for="item in displayedQuestionItems"
      :key="`question-${item.id}`"
      @click="openDetail(item)"
      class="bg-white p-40 r-50 flex jc-between ai-center mb-30"
    >
      <view class="fs-36">{{ t(item.title) }}</view>
      <uv-icon name="arrow-right" color="#010101" size="14"></uv-icon>
    </view>

    <view class="debug-version">{{ miniProgramVersionText }}</view>
  </view>
</template>

<style lang="scss" scoped>
.mine-list-page {
  min-height: 100vh;
  background: #f1f3f6;
  box-sizing: border-box;
}

.page-title {
  margin-bottom: 24rpx;
  color: #111827;
  font-size: 44rpx;
  font-weight: 700;
}

.fallback-card {
  padding: 32rpx;
  border-radius: 24rpx;
  background: #fff;
}

.fallback-item {
  margin-bottom: 24rpx;
  color: #374151;
  font-size: 32rpx;
  line-height: 1.6;
}

.fallback-item:last-child {
  margin-bottom: 0;
}


.debug-title {
  color: #1f5fd6;
  font-size: 30rpx;
  font-weight: 700;
}

.debug-desc {
  margin-top: 8rpx;
  color: #6b7280;
  font-size: 24rpx;
  line-height: 1.35;
}

.debug-version {
  margin-top: 56rpx;
  padding: 20rpx 0 40rpx;
  color: #a7abb3;
  font-size: 22rpx;
  text-align: center;
}
</style>
