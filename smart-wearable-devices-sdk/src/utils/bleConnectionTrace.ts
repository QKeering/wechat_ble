// Bounded diagnostic context only. Never include account credentials or payloads.
export function bleConnectionTraceContext(caller: string) {
  let envVersion = 'unknown';
  let platform = '', system = '', sdkVersion = '';
  try { envVersion = (uni as any).getAccountInfoSync?.()?.miniProgram?.envVersion || 'unknown'; } catch (_) {}
  try { const info = uni.getSystemInfoSync(); platform = info.platform || ''; system = info.system || ''; sdkVersion = info.SDKVersion || ''; } catch (_) {}
  let callerStack = '';
  try { callerStack = String(new Error('ble-connect-trace-v1').stack || '').replace(/\?[^\s)]+/g, '?').slice(0, 1400); } catch (_) {}
  return { diagnosticVersion: 'ble-connect-trace-v1', observedAt: Date.now(), caller, envVersion, platform, system, sdkVersion, callerStack };
}
