import type { RingParsedData } from '../types';

export type RwDiagnosticPacket = {
  deviceId: string;
  serviceId?: string;
  characteristicId?: string;
  value: ArrayBuffer;
};
export type RwDiagnosticEvent =
  | { type: 'tx'; packet: RwDiagnosticPacket }
  | { type: 'rx'; packet: RwDiagnosticPacket }
  | { type: 'parsed'; record: RingParsedData }
  | { type: 'unavailable'; deviceId: string; reason: string }
  | { type: 'error'; deviceId: string; stage: string; message: string };
export type RwDiagnosticListener = (event: RwDiagnosticEvent) => void;
export interface RwDiagnosticAdapter {
  prepareRwDiagnostics: (active: () => boolean, timeoutMs: number) => Promise<{ restored: boolean }>;
  finishRwHeartHistoryDiagnostic: (active: () => boolean, timeoutMs: number) => Promise<unknown>;
  subscribeRwDiagnostics: (listener: RwDiagnosticListener) => () => void;
  sendRwDiagnosticRead: (key: number, active: () => boolean, timeoutMs: number) => Promise<unknown>;
  sendRwDiagnosticClock: (key: number, active: () => boolean, timeoutMs: number) => Promise<unknown>;
}

// Only nondestructive READs are exposed to the history diagnostic. In
// particular, no configuration UPDATE, history DELETE or measurement control.
export const RW_DIAGNOSTIC_READ_KEYS = [0x0201, 0x0202, 0x0216, 0x0225, 0x026a, 0x026b,
  0x0505, 0x0503, 0x0509, 0x050a, 0x051a, 0x0502] as const;

// Adapter-local observers. Subscribing/unsubscribing must never register or
// remove a native BLE listener, replace the SDK parser, or disconnect a ring.
export const createRwDiagnosticChannel = (onObserverError: (error: unknown) => void) => {
  const listeners = new Set<RwDiagnosticListener>();
  return {
    subscribe(listener: RwDiagnosticListener) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    publish(event: RwDiagnosticEvent) {
      for (const listener of [...listeners]) {
        if (!listeners.has(listener)) continue;
        try { listener(event); } catch (error) {
          try { onObserverError(error); } catch { /* Diagnostics must not interrupt BLE. */ }
        }
      }
    },
    clear() { listeners.clear(); }
  };
};

export const subscribeRwDiagnostics = (adapter: unknown, listener: RwDiagnosticListener) => {
  const source = adapter as Partial<RwDiagnosticAdapter> & { protocol?: string };
  if (source?.protocol !== 'rw' || typeof source.subscribeRwDiagnostics !== 'function') {
    throw new Error('当前适配器不支持 RW SDK 报文订阅，未开始测试');
  }
  return source.subscribeRwDiagnostics(listener);
};
