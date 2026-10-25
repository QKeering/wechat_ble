// Whitelist error fields: never upload request bodies, tokens or account profiles.
export const getBleScanAuthorizationSnapshot = () => {
  const result: Record<string, unknown> = {};
  try {
    const info = uni.getSystemInfoSync();
    for (const key of ['platform', 'system', 'model', 'version', 'SDKVersion']) {
      const value = (info as any)[key];
      if (typeof value === 'string') result[key] = value;
    }
  } catch { /* diagnostic only */ }
  try {
    const api = (globalThis as any).wx || uni;
    const auth = api.getAppAuthorizeSetting?.();
    for (const key of ['bluetoothAuthorized', 'locationAuthorized', 'locationReducedAccuracy']) {
      if (auth?.[key] !== undefined) result[key] = auth[key];
    }
  } catch { /* older WeChat versions may not support this API */ }
  return result;
};

export const describeBleConnectionError = (error: unknown) => {
  const result: Record<string, string | number> = {};
  if (typeof error === 'string') return { message: error.slice(0, 1200) };
  if (!error || typeof error !== 'object') return { message: String(error) };
  for (const key of ['name', 'message', 'errMsg', 'errCode', 'errno', 'code', 'stack']) {
    const value = (error as Record<string, unknown>)[key];
    if (typeof value === 'string') result[key] = value.slice(0, key === 'stack' ? 1800 : 1200);
    else if (typeof value === 'number') result[key] = value;
  }
  return result;
};

/** Read-only probe; deliberately does not delay or gate the actual connection. */
export const probeBleConnectionState = (report: (details: Record<string, unknown>) => void) => {
  const startedAt = Date.now();
  let settled = false;
  const finish = (details: Record<string, unknown>) => {
    if (settled) return;
    settled = true;
    clearTimeout(timer);
    try { report({ ...details, elapsedMs: Date.now() - startedAt }); } catch { /* diagnostic only */ }
  };
  const timer = setTimeout(() => finish({ status: 'timeout' }), 2000);
  try {
    uni.getBluetoothAdapterState({
      success: result => finish({ status: 'success', available: result.available, discovering: result.discovering }),
      fail: error => finish({ status: 'failed', error: describeBleConnectionError(error) })
    });
  } catch (error) { finish({ status: 'threw', error: describeBleConnectionError(error) }); }
};
