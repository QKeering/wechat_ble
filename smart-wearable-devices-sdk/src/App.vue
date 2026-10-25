<script setup lang="ts">
import { onLaunch, onShow, onHide } from '@dcloudio/uni-app';
import { getBindInfo } from '@/common/api/device';
import { useRingBusinessController } from '@/composables/useRingBusinessController';
import { useRingStore } from '@/stores/ring';
import { useUserStore } from '@/stores/user';
import { refreshAppForegroundSessionId } from '@/utils/appForegroundSession';
import { appendRingDiagnosticLog } from '@/utils/ringDiagnosticLog';
import { hasBoundRingIdentity } from '@/utils/ringBinding';
import { QKEER_BUILD_INFO } from '@/utils/buildInfo';

let foregroundRestoreSessionId = '';
let foregroundRestoreTask: Promise<void> | null = null;

onLaunch(() => {
  appendRingDiagnosticLog('APP', 'build-version', QKEER_BUILD_INFO);
  // 使用 showErrorToast() 显式控制错误提示，不再需要全局 monkey-patch
});

onShow(() => {
  const foregroundSessionId = refreshAppForegroundSessionId();
  const userStore = useUserStore();
  // Restore only a confirmed bound device and only once per app foreground
  // session. The Pinia store is empty after a cold start, so load the binding
  // before asking the BLE SDK to reconnect; otherwise it exits as if no device
  // had ever been bound. A declined privacy request is fused by the SDK, so
  // this cannot create a page-show authorization loop.
  if (!userStore.token || foregroundRestoreSessionId === foregroundSessionId || foregroundRestoreTask) return;

  foregroundRestoreSessionId = foregroundSessionId;
  foregroundRestoreTask = getBindInfo()
    .then(async (boundDevice) => {
      if (!hasBoundRingIdentity(boundDevice)) {
        appendRingDiagnosticLog('APP', 'foreground-ring-restore-skip', {
          reason: 'no-confirmed-bound-device'
        });
        return false;
      }
      useRingStore().setBoundDevice(boundDevice);
      const { restoreLastBusinessDevice } = useRingBusinessController();
      return restoreLastBusinessDevice({ refreshAfterRestore: false });
    })
    .then((restored) => {
      appendRingDiagnosticLog('APP', 'foreground-ring-restore', { restored });
    })
    .catch((error) => {
      appendRingDiagnosticLog('APP', 'foreground-ring-restore-failed', {
        message: error instanceof Error ? error.message : String(error)
      });
    })
    .finally(() => {
      foregroundRestoreTask = null;
    });
});

onHide(() => {
  try {
    const { pauseBusinessAutoRefresh } = useRingBusinessController();
    pauseBusinessAutoRefresh();
    const userStore = useUserStore();
    userStore.updateIsBluetoothReady(false);
  } catch (error) {
    void error;
  }
});
</script>

<style lang="scss">
@import '@/uni_modules/uv-ui-tools/index.scss';
@import '@/styles/utils.scss';
@import '@/styles/agent.scss';
@import '@/styles/appearance-v13.scss';

page {
  color: #010101;
  background-color: #f1f3f6;
  min-height: 100vh;
  font-size: 28rpx;
  font-weight: 400;
  font-family: 'PingFang SC', -apple-system, BlinkMacSystemFont, 'Microsoft YaHei', sans-serif;
}

:deep(.uv-navbar) {
  z-index: 999 !important;

  .uv-navbar__content {
    pointer-events: auto !important;
  }

  .uv-navbar__left {
    pointer-events: auto !important;
    position: relative !important;
    z-index: 1000 !important;

    .uv-navbar__left__content {
      pointer-events: auto !important;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      min-width: 44px;
      min-height: 44px;

      .uv-icon {
        pointer-events: auto !important;
      }
    }
  }

  .uv-navbar__center {
    pointer-events: none !important;
  }

  .uv-navbar__right {
    pointer-events: auto !important;
  }
}

@media (harmonyos) {
  :deep(.uv-navbar__left__content) {
    -webkit-tap-highlight-color: transparent;
    user-select: none;
  }
}
</style>
