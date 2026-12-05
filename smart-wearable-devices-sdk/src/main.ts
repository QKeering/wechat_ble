import App from './App.vue';
import { createSSRApp } from 'vue';
import * as Pinia from 'pinia';
import uvUI from '@/uni_modules/uv-ui-tools';
import { Request } from '@/utils/request/index.js';
import { initI18n } from '@/i18n';
import share from './common/share.js';

const NAVIGATE_TO_DEDUP_MS = 1500;

let navigateGuardInstalled = false;
let lastNavigateKey = '';
let lastNavigateAt = 0;

const normalizeNavigateKey = (url?: string) => {
  const raw = String(url || '').replace(/^\/+/, '');
  const split = raw.indexOf('?');
  if (split < 0) return raw;
  const decode = (value: string) => {
    try {
      return decodeURIComponent(value.replace(/\+/g, ' '));
    } catch {
      return value;
    }
  };
  const query = raw
    .slice(split + 1)
    .split('&')
    .filter(Boolean)
    .map((pair) => {
      const at = pair.indexOf('=');
      return [decode(at < 0 ? pair : pair.slice(0, at)), decode(at < 0 ? '' : pair.slice(at + 1))];
    })
    .sort((a, b) => a[0].localeCompare(b[0]) || a[1].localeCompare(b[1]))
    .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(value)}`)
    .join('&');
  return raw.slice(0, split) + (query ? '?' + query : '');
};

const getCurrentTopKey = () => {
  try {
    const pages = getCurrentPages?.() || [];
    const top = pages[pages.length - 1] as any;
    if (top?.$page?.fullPath) return normalizeNavigateKey(top.$page.fullPath);
    const query = Object.entries(top?.options || {})
      .filter(([, value]) => value != null)
      .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`)
      .join('&');
    return normalizeNavigateKey(String(top?.route || '') + (query ? '?' + query : ''));
  } catch {
    return '';
  }
};

const callNavigateCallback = (callback: unknown, payload: Record<string, unknown>) => {
  if (typeof callback === 'function') {
    try {
      callback(payload);
    } catch {
      // ignore callback errors
    }
  }
};

const installNavigateToDedupGuard = () => {
  if (navigateGuardInstalled || typeof uni === 'undefined' || typeof (uni as any).navigateTo !== 'function') return;
  navigateGuardInstalled = true;
  const originalNavigateTo = (uni as any).navigateTo.bind(uni);

  (uni as any).navigateTo = (options: any = {}) => {
    const key = normalizeNavigateKey(options?.url);
    const currentTopKey = getCurrentTopKey();
    const now = Date.now();
    const duplicate = (key && currentTopKey && key === currentTopKey) || (key && key === lastNavigateKey && now - lastNavigateAt < NAVIGATE_TO_DEDUP_MS);

    if (duplicate) {
      const payload = { errMsg: 'navigateTo:fail duplicate navigation ignored', url: options?.url };
      callNavigateCallback(options?.complete, payload);
      return undefined;
    }

    lastNavigateKey = key;
    lastNavigateAt = now;

    return originalNavigateTo({
      ...options,
      fail: (result: any) => {
        lastNavigateKey = '';
        lastNavigateAt = 0;
        options?.fail?.(result);
      },
      complete: (result: any) => {
        setTimeout(() => {
          if (lastNavigateKey === key) {
            lastNavigateKey = '';
            lastNavigateAt = 0;
          }
        }, NAVIGATE_TO_DEDUP_MS);
        options?.complete?.(result);
      }
    });
  };
};

export function createApp() {
  const app = createSSRApp(App);
  app.use(Pinia.createPinia());
  // 早于任何页面 setup，保证首屏就是目标语言。
  initI18n();
  app.use(uvUI);
  app.mixin(share);
  installNavigateToDedupGuard();
  Request();

  return {
    app,
    Pinia
  };
}
