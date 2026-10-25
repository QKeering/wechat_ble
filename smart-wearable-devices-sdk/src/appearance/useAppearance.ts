import { computed, ref, readonly } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { APPEARANCE_STORAGE_KEY, appearanceTabs, normalizeAppearance, type AppearanceTemplate } from './preferences';

const read = (): AppearanceTemplate => {
  try { return normalizeAppearance(uni.getStorageSync(APPEARANCE_STORAGE_KEY)); }
  catch { return 'classic'; }
};
const template = ref<AppearanceTemplate>(read());
const isV13 = computed(() => template.value === 'v13');

const updateNativeNavigation = () => {
  appearanceTabs(template.value).forEach((text, index) => uni.setTabBarItem({
    index, text,
    ...(index === 0 ? {
      iconPath: isV13.value ? 'static/appearance-v13/today.png' : 'static/tabbar/awareness.png',
      selectedIconPath: isV13.value ? 'static/appearance-v13/today-active.png' : 'static/tabbar/awareness-active.png'
    } : {}),
    fail: () => {}
  }));
  uni.setTabBarStyle({
    color: isV13.value ? '#586A7D' : '#A0A0A0',
    selectedColor: isV13.value ? '#2459B8' : '#2E70FC',
    backgroundColor: isV13.value ? '#FBF9F5' : '#F1F3F6',
    borderStyle: 'white', fail: () => {}
  });
  const pages = getCurrentPages();
  const route = pages[pages.length - 1]?.route;
  const today = route === 'pages/awareness/awareness';
  // These native headers intentionally differ from the classic global paper.
  // Returning to classic must restore their configured page colors as well.
  const classicBackground = route === 'pagesA/mines/profile' || route === 'pagesA/mines/connectDevice'
    ? '#ffffff' : route === 'pagesA/mines/ppgCollection' ? '#eef6ff' : '#F1F3F6';
  uni.setNavigationBarColor({
    frontColor: isV13.value && today ? '#ffffff' : '#000000',
    backgroundColor: isV13.value ? (today ? '#24486D' : '#FBF9F5') : classicBackground,
    fail: () => {}
  });
};

export const useAppearance = () => ({
  template: readonly(template), isV13,
  applyTemplate(value: AppearanceTemplate) {
    // Persist first. A failed write must not look like a successful selection.
    uni.setStorageSync(APPEARANCE_STORAGE_KEY, value);
    template.value = value;
    updateNativeNavigation();
  }
});

export const useAppearancePage = () => {
  onShow(() => {
    template.value = read();
    updateNativeNavigation();
  });
  return useAppearance();
};
