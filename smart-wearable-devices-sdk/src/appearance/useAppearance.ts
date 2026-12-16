import { computed, ref, readonly } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { t } from '@/i18n';
import { APPEARANCE_STORAGE_KEY, appearanceTabs, normalizeAppearance, type AppearanceTemplate } from './preferences';

const read = (fallback: AppearanceTemplate = 'classic'): AppearanceTemplate => {
  try {
    return normalizeAppearance(uni.getStorageSync(APPEARANCE_STORAGE_KEY));
  } catch {
    return fallback;
  }
};
const template = ref<AppearanceTemplate>(read());
const isV13 = computed(() => template.value === 'v13');

const tabAssetPath = (path: string) => {
  let prefix = '';
  // #ifdef H5
  prefix = '/';
  // #endif
  return prefix + path;
};

const updateNativeNavigation = () => {
  appearanceTabs(template.value).forEach((text, index) =>
    uni.setTabBarItem({
      // 外观层每次 onShow 都会写 tabBar，必须跟随当前语言，否则会覆盖 i18n 的翻译。
      index,
      text: t(text),
      ...(index === 0
        ? {
            iconPath: tabAssetPath(isV13.value ? 'static/appearance-v13/today.png' : 'static/tabbar/awareness.png'),
            selectedIconPath: tabAssetPath(isV13.value ? 'static/appearance-v13/today-active.png' : 'static/tabbar/awareness-active.png')
          }
        : {}),
      fail: () => {}
    })
  );
  uni.setTabBarStyle({
    color: isV13.value ? '#586A7D' : '#A0A0A0',
    selectedColor: isV13.value ? '#2459B8' : '#2E70FC',
    backgroundColor: isV13.value ? '#F8FAFB' : '#F1F3F6',
    borderStyle: 'white',
    fail: () => {}
  });
  const pages = getCurrentPages();
  const route = pages[pages.length - 1]?.route;
  // These native headers intentionally differ from the classic global paper.
  // Returning to classic must restore their configured page colors as well.
  const classicBackground = route === 'pagesA/mines/profile' || route === 'pagesA/mines/connectDevice' ? '#ffffff' : route === 'pagesA/mines/ppgCollection' ? '#eef6ff' : '#F1F3F6';
  uni.setNavigationBarColor({
    frontColor: '#000000',
    backgroundColor: isV13.value ? '#E9F2F6' : classicBackground,
    fail: () => {}
  });
};

export const useAppearance = () => ({
  template: readonly(template),
  isV13,
  applyTemplate(value: AppearanceTemplate) {
    // Persist first. A failed write must not look like a successful selection.
    // ios-simple-2：简化版只开放经典外观。
    if (value !== 'classic') throw Error(t('不支持的外观选择'));
    uni.setStorageSync(APPEARANCE_STORAGE_KEY, value);
    if (uni.getStorageSync(APPEARANCE_STORAGE_KEY) !== value) throw Error(t('外观保存结果尚未确认'));
    template.value = value;
    updateNativeNavigation();
  }
});

export const useAppearancePage = () => {
  onShow(() => {
    template.value = read(template.value);
    updateNativeNavigation();
  });
  return useAppearance();
};
