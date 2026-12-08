type WindowGeometry = {
  statusBarHeight?: number;
  windowWidth?: number;
  safeArea?: { top?: number };
  safeAreaInsets?: { top?: number };
};
type CapsuleGeometry = { top?: number; left?: number; height?: number };
type GeometryApi = {
  getWindowInfo?: () => WindowGeometry;
  getSystemInfoSync?: () => WindowGeometry;
  getMenuButtonBoundingClientRect?: () => CapsuleGeometry;
};

const number = (value: unknown): number | undefined => (typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : undefined);
const read = <T>(getter?: () => T): T | undefined => {
  try {
    return getter?.();
  } catch {
    return undefined;
  }
};

/** All coordinates are physical CSS px, never rpx. Read APIs independently:
 * a failed legacy system call must not discard a valid capsule/safe area. */
export function readHeaderGeometry(api: GeometryApi) {
  const window = read(() => api.getWindowInfo?.());
  const system = read(() => api.getSystemInfoSync?.());
  const capsule = read(() => api.getMenuButtonBoundingClientRect?.());
  const top = number(capsule?.top);
  const height = number(capsule?.height);
  const validCapsule = top !== undefined && height !== undefined && height > 0;
  const statusHeight = Math.max(
    24,
    number(window?.statusBarHeight) ?? 0,
    number(window?.safeArea?.top) ?? 0,
    number(window?.safeAreaInsets?.top) ?? 0,
    number(system?.statusBarHeight) ?? 0,
    number(system?.safeArea?.top) ?? 0,
    number(system?.safeAreaInsets?.top) ?? 0,
    // Keep at least 8px above the capsule when reported status height is stale.
    validCapsule ? Math.max(0, top - 8) : 0
  );
  const lineHeight = validCapsule ? Math.max(44, (top + height / 2 - statusHeight) * 2) : 52;
  const width = number(window?.windowWidth) ?? number(system?.windowWidth);
  const left = number(capsule?.left);
  // 微信胶囊按钮只存在于小程序；App 端 getMenuButtonBoundingClientRect 不存在，
  // 若仍按 105px 兜底，会让每个 V13 页头右侧白空一块、长标题提前换行。
  const uniPlatform = `${(system as { uniPlatform?: string } | undefined)?.uniPlatform || ''}`;
  const isAppRuntime = uniPlatform === 'app-plus' || uniPlatform === 'app';
  const capsuleInset = isAppRuntime ? 0 : width && left && left < width ? width - left + 12 : 105;
  return { statusHeight, lineHeight, capsuleInset };
}
