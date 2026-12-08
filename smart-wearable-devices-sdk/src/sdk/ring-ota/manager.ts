import type { RingOtaOptions, RingOtaPartition, RingOtaProgressCallback, RingOtaResponseCodes, RingOtaUuids } from './types';

export const RING_OTA_UUIDS: RingOtaUuids = {
  service: '5833FF01-9B8B-5191-6142-22A4536EF123',
  command: '5833FF02-9B8B-5191-6142-22A4536EF123',
  notify: '5833FF03-9B8B-5191-6142-22A4536EF123',
  data: '5833FF04-9B8B-5191-6142-22A4536EF123'
};

export const RING_OTA_RESPONSE_CODES: RingOtaResponseCodes = {
  partitionCountOk: '0081',
  partitionInfoOk: '0084',
  blockOk: '0087',
  partitionDone: '0085',
  allDone: '0083'
};

const DEFAULT_OPTIONS: Required<RingOtaOptions> = {
  mtu: 247,
  responseTimeoutMs: 8000,
  chunkSize: 237,
  groupSize: 16,
  writeDelayMs: 30
};

// iOS 无法通过 uni.setBLEMTU 协商 MTU（该 API 仅 Android 5.1+ 有效），
// 单次 writeNoResponse 的负载上限由系统决定（常见 182 字节）。237 字节的
// 默认分片在 iPhone 上会因超过最大写长度而失败，这里按平台降到安全值。
const IOS_OTA_MAX_WRITE_PAYLOAD_BYTES = 180;

const isIosOtaPlatform = () => {
  try {
    const info = uni.getSystemInfoSync();
    return /ios/i.test(`${info.platform || ''}`) || /ios/i.test(`${info.system || ''}`);
  } catch {
    return false;
  }
};

const isIosAppPlusOtaPlatform = () => {
  try {
    const info = uni.getSystemInfoSync() as { platform?: string; system?: string; uniPlatform?: string };
    const platform = `${info.uniPlatform || ''}`;
    return (platform === 'app-plus' || platform === 'app') && (/ios/i.test(`${info.platform || ''}`) || /ios/i.test(`${info.system || ''}`));
  } catch {
    return false;
  }
};

const isAppPlusOtaPlatform = () => {
  try {
    const info = uni.getSystemInfoSync() as { uniPlatform?: string };
    const platform = `${info.uniPlatform || ''}`;
    return platform === 'app-plus' || platform === 'app';
  } catch {
    return false;
  }
};

type BleCharacteristicValueCallback = Parameters<typeof uni.onBLECharacteristicValueChange>[0];

// App 端可能没有该 off* API，裸调用会抛错并打断 OTA 的清理流程。
const offBleCharacteristicValueChange = (callback: BleCharacteristicValueCallback) => {
  (uni.offBLECharacteristicValueChange as unknown as ((callback?: BleCharacteristicValueCallback) => void) | undefined)?.(callback);
};

// 平台 BLE 回调可能静默丢失。OTA 每一步都必须有 JS 侧超时，
// 否则整条升级会永久卡住且不给用户任何反馈。
const OTA_MTU_CALL_TIMEOUT_MS = 5000;
const OTA_DISCOVER_TIMEOUT_MS = 5000;
const OTA_NOTIFY_CALL_TIMEOUT_MS = 5000;
const OTA_WRITE_CALL_TIMEOUT_MS = 8000;
// 部分 Android ROM/基座在 MTU 协商后仍按较小值截断；无回复写的安全下限是 ATT 默认 23 - 3。
const OTA_MIN_SAFE_WRITE_PAYLOAD_BYTES = 20;

const withOtaTimeout = <T>(task: Promise<T>, timeoutMs: number, label: string): Promise<T> => {
  return new Promise<T>((resolve, reject) => {
    let settled = false;
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      reject(new Error(`${label} timed out after ${timeoutMs}ms`));
    }, timeoutMs);
    task.then(
      (value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve(value);
      },
      (error) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        reject(error);
      }
    );
  });
};

const CRC16_TABLE = [0x0000, 0xcc01, 0xd801, 0x1400, 0xf001, 0x3c00, 0x2800, 0xe401, 0xa001, 0x6c00, 0x7800, 0xb401, 0x5000, 0x9c01, 0x8801, 0x4400];

export default class RingOTAManager {
  private deviceId = '';
  private currentFlashAddr = 0;
  private notifyResolver: (() => void) | null = null;
  private notifyRejecter: ((reason?: unknown) => void) | null = null;
  private notifyHandler: BleCharacteristicValueCallback | null = null;
  private expectedResponse = '';
  private responseTimer: ReturnType<typeof setTimeout> | null = null;
  private readonly options: Required<RingOtaOptions>;
  /** 实际可写入的分片大小：MTU 协商结果可能小于默认 237 字节。 */
  private effectiveChunkSize: number;

  constructor(options: RingOtaOptions = {}) {
    const ios = isIosOtaPlatform();
    const defaultChunkSize = ios ? IOS_OTA_MAX_WRITE_PAYLOAD_BYTES : DEFAULT_OPTIONS.chunkSize;
    const requestedChunkSize = options.chunkSize ?? defaultChunkSize;
    const effectiveChunkSize = ios ? Math.min(requestedChunkSize, IOS_OTA_MAX_WRITE_PAYLOAD_BYTES) : requestedChunkSize;
    this.options = { ...DEFAULT_OPTIONS, ...options, chunkSize: effectiveChunkSize };
    this.effectiveChunkSize = effectiveChunkSize;
  }

  public async start(deviceId: string, hexString: string, onProgress: RingOtaProgressCallback = () => {}): Promise<void> {
    try {
      this.deviceId = deviceId;
      onProgress(0, 'parsing firmware');

      const partitions = this.parseHexFile(hexString);
      if (partitions.length === 0) {
        throw new Error('Firmware parse failed: no valid partition');
      }

      await this.negotiateMtu();

      onProgress(12, 'initializing ota channel');
      // 部分 App 基座要求先发现特征值才能 notify/写；失败不阻断（Android 可直接写）。
      await this.discoverCharacteristics();
      await this.enableNotify();

      const countWait = this.waitForResponse(RING_OTA_RESPONSE_CODES.partitionCountOk);
      await this.sendCommand(new Uint8Array([0x01, partitions.length, 0x00]));
      await countWait;

      this.currentFlashAddr = 0;
      const totalBytes = partitions.reduce((total, partition) => total + partition.data.length, 0);
      let sentBytes = 0;

      for (let index = 0; index < partitions.length; index++) {
        const partition = partitions[index];
        const percent = 15 + Math.floor((sentBytes / totalBytes) * 80);
        onProgress(percent, `writing partition ${index + 1}/${partitions.length}`);
        await this.processPartition(index, partition, index === partitions.length - 1);
        sentBytes += partition.data.length;
      }

      onProgress(100, 'ota complete, rebooting');
      try {
        await this.sendCommand(new Uint8Array([0x04]));
      } catch (error) {
        console.warn('[RingOTA] reboot command may be interrupted by device restart.', error);
      }
    } finally {
      this.cleanNotifyPromise();
      this.clearNotifyListener();
    }
  }

  public parseHexFile(hexString: string): RingOtaPartition[] {
    const lines = hexString.split(/\r?\n/);
    const partitions: RingOtaPartition[] = [];
    let currentPartition: RingOtaPartition | null = null;
    let lastExtendedAddrBase = 0;

    for (const line of lines) {
      const cleanLine = line.trim().replace(/^\uFEFF/, '');
      if (!cleanLine.startsWith(':')) continue;

      const byteCount = Number.parseInt(cleanLine.substring(1, 3), 16);
      const addr = Number.parseInt(cleanLine.substring(3, 7), 16);
      const recordType = Number.parseInt(cleanLine.substring(7, 9), 16);
      const dataHex = cleanLine.substring(9, 9 + byteCount * 2);

      if (recordType === 0x02 || recordType === 0x04) {
        if (currentPartition) partitions.push(currentPartition);
        lastExtendedAddrBase = Number.parseInt(dataHex, 16) << 16;
        currentPartition = {
          baseAddr: lastExtendedAddrBase,
          offset: 0,
          data: new Uint8Array(0),
          firstLineAddr: -1,
          rawLines: []
        };
        continue;
      }

      if (recordType === 0x00 && currentPartition) {
        if (currentPartition.firstLineAddr === -1) {
          currentPartition.firstLineAddr = addr;
          currentPartition.offset = addr;
        }
        const newData = new Uint8Array((dataHex.match(/.{1,2}/g) || []).map((byte) => Number.parseInt(byte, 16)));
        currentPartition.rawLines.push(newData);
        currentPartition.data = concatBytes(currentPartition.data, newData);
        continue;
      }

      if (recordType === 0x01 && currentPartition) {
        partitions.push(currentPartition);
        currentPartition = null;
      }
    }

    if (currentPartition) partitions.push(currentPartition);
    return partitions;
  }

  public calculateCRC16ByLines(rawLines: Uint8Array[]): number {
    let crc = 0;
    for (const lineData of rawLines) {
      crc = this.crc16TableLookup(lineData, crc);
    }
    return crc & 0xffff;
  }

  private async processPartition(index: number, partition: RingOtaPartition, isLastPartition: boolean): Promise<void> {
    const runAddr = partition.baseAddr + partition.offset;
    let flashAddr = 0;

    if (runAddr >= 0x11000000 && runAddr <= 0x1107ffff) {
      flashAddr = runAddr;
    } else {
      flashAddr = this.currentFlashAddr;
      this.currentFlashAddr += partition.data.length + 8;
    }

    const headerBuffer = new ArrayBuffer(16);
    const view = new DataView(headerBuffer);
    view.setUint8(0, 0x02);
    view.setUint8(1, index);
    view.setUint32(2, flashAddr, true);
    view.setUint32(6, runAddr, true);
    view.setUint32(10, partition.data.length, true);
    view.setUint16(14, this.calculateCRC16ByLines(partition.rawLines), true);

    const headWait = this.waitForResponse(RING_OTA_RESPONSE_CODES.partitionInfoOk);
    await this.writeCharacteristic(RING_OTA_UUIDS.command, headerBuffer);
    await headWait;

    await this.sendPartitionData(partition.data, isLastPartition);
  }

  private async sendPartitionData(data: Uint8Array, isLastPartition: boolean): Promise<void> {
    let offset = 0;
    let packetCount = 0;

    while (offset < data.length) {
      const end = Math.min(offset + this.effectiveChunkSize, data.length);
      const chunk = data.slice(offset, end);
      const nextOffset = offset + chunk.length;
      const nextPacketCount = packetCount + 1;
      const isPartitionEnd = nextOffset >= data.length;
      const isGroupEnd = nextPacketCount % this.options.groupSize === 0;
      const expected = isPartitionEnd
        ? isLastPartition
          ? RING_OTA_RESPONSE_CODES.allDone
          : RING_OTA_RESPONSE_CODES.partitionDone
        : isGroupEnd
          ? RING_OTA_RESPONSE_CODES.blockOk
          : '';
      // Arm the ACK waiter before the boundary packet is written. The device
      // can reply within a few milliseconds; registering it after write +
      // delay loses the ACK and creates a false 8s timeout.
      const responseWait = expected ? this.waitForResponse(expected) : null;
      responseWait?.catch(() => undefined);
      await this.writeCharacteristic(RING_OTA_UUIDS.data, chunk.buffer as unknown as ArrayBuffer, true);
      await sleep(this.options.writeDelayMs);

      offset = nextOffset;
      packetCount = nextPacketCount;
      if (responseWait) await responseWait;
    }
  }

  private async negotiateMtu(): Promise<void> {
    let setOk = false;
    try {
      await withOtaTimeout(Promise.resolve(uni.setBLEMTU({ deviceId: this.deviceId, mtu: this.options.mtu })), OTA_MTU_CALL_TIMEOUT_MS, 'OTA set MTU');
      setOk = true;
    } catch (error) {
      console.warn('[RingOTA] set MTU failed, trying to read actual MTU.', error);
    }

    let negotiatedMtu = 0;
    try {
      negotiatedMtu = await withOtaTimeout(
        new Promise<number>((resolve, reject) => {
          const getBLEMTU = (uni as unknown as { getBLEMTU?: (options: Record<string, unknown>) => void }).getBLEMTU;
          if (typeof getBLEMTU !== 'function') {
            reject(new Error('getBLEMTU is not supported on this platform'));
            return;
          }
          getBLEMTU({
            deviceId: this.deviceId,
            success: (result: { mtu?: number }) => resolve(Number(result?.mtu)),
            fail: (error: { errMsg?: string }) => reject(new Error(error?.errMsg || 'get MTU failed'))
          });
        }),
        OTA_MTU_CALL_TIMEOUT_MS,
        'OTA get MTU'
      );
    } catch (error) {
      console.warn('[RingOTA] get MTU failed, using platform default chunk size.', error);
    }

    if (Number.isFinite(negotiatedMtu) && negotiatedMtu > 3) {
      this.effectiveChunkSize = Math.min(this.options.chunkSize, Math.max(OTA_MIN_SAFE_WRITE_PAYLOAD_BYTES, negotiatedMtu - 3));
    } else if (!setOk && !isIosOtaPlatform()) {
      // Android 上 setBLEMTU 失败且读不到实际 MTU 时，不能再按 237 字节发：
      // 若链路仍是默认 23 字节 MTU，每个分片都会被截断或本地报错。
      this.effectiveChunkSize = Math.min(this.options.chunkSize, OTA_MIN_SAFE_WRITE_PAYLOAD_BYTES);
    }
    console.info('[RingOTA] effective chunk size', {
      chunkSize: this.effectiveChunkSize,
      negotiatedMtu,
      setOk
    });
  }

  private discoverCharacteristics(): Promise<void> {
    return withOtaTimeout(
      new Promise<void>((resolve, reject) => {
        uni.getBLEDeviceCharacteristics({
          deviceId: this.deviceId,
          serviceId: RING_OTA_UUIDS.service,
          success: () => resolve(),
          fail: (err) => reject(new Error(`OTA discover characteristics failed: ${err?.errMsg || 'unknown'}`))
        });
      }),
      OTA_DISCOVER_TIMEOUT_MS,
      'OTA discover characteristics'
    ).catch((error) => {
      // 特征发现失败不应阻断 OTA：Android 基座通常允许直接按 UUID 写/订阅。
      console.warn('[RingOTA] discover characteristics failed, continue.', error);
    });
  }

  private enableNotify(): Promise<void> {
    return withOtaTimeout(
      new Promise<void>((resolve, reject) => {
        uni.notifyBLECharacteristicValueChange({
          state: true,
          deviceId: this.deviceId,
          serviceId: RING_OTA_UUIDS.service,
          characteristicId: RING_OTA_UUIDS.notify,
          success: () => {
            this.clearNotifyListener();
            this.notifyHandler = (res) => {
              if (res.deviceId !== this.deviceId) return;

              const cleanHex = coerceNotificationHex(res.value).toUpperCase();
              if (!cleanHex) {
                console.warn('[RingOTA] unsupported notify value type.', {
                  valueType: typeof res.value,
                  isArrayBuffer: res.value instanceof ArrayBuffer
                });
                return;
              }
              if (cleanHex.length >= 2 && !cleanHex.startsWith('00')) {
                const descriptions: Record<string, string> = {
                  '66': 'CRC check failed',
                  '67': 'invalid data length',
                  '68': 'flash write failed',
                  '6887': 'data write too fast'
                };
                const message = `OTA device error ${cleanHex}: ${descriptions[cleanHex] || 'unknown error'}`;
                this.notifyRejecter?.(new Error(message));
                this.cleanNotifyPromise();
                return;
              }

              if (this.notifyResolver && this.expectedResponse && cleanHex.includes(this.expectedResponse)) {
                this.notifyResolver();
                this.cleanNotifyPromise();
              }
            };
            uni.onBLECharacteristicValueChange(this.notifyHandler);
            resolve();
          },
          fail: (err) => reject(new Error(`Enable OTA notify failed: ${err.errMsg}`))
        });
      }),
      OTA_NOTIFY_CALL_TIMEOUT_MS,
      'Enable OTA notify'
    );
  }

  private clearNotifyListener(): void {
    if (!this.notifyHandler) return;
    offBleCharacteristicValueChange(this.notifyHandler);
    this.notifyHandler = null;
  }

  private waitForResponse(hexCode: string): Promise<void> {
    this.cleanNotifyPromise();
    return new Promise((resolve, reject) => {
      this.expectedResponse = hexCode;
      this.notifyResolver = resolve;
      this.notifyRejecter = reject;
      this.responseTimer = setTimeout(() => {
        this.cleanNotifyPromise();
        reject(new Error(`OTA response timeout: expected ${hexCode}`));
      }, this.options.responseTimeoutMs);
    });
  }

  private cleanNotifyPromise(): void {
    if (this.responseTimer) {
      clearTimeout(this.responseTimer);
      this.responseTimer = null;
    }
    this.notifyResolver = null;
    this.notifyRejecter = null;
    this.expectedResponse = '';
  }

  private async sendCommand(data: Uint8Array): Promise<void> {
    await this.writeCharacteristic(RING_OTA_UUIDS.command, data.buffer as ArrayBuffer);
  }

  private writeCharacteristic(characteristicId: string, buffer: ArrayBuffer, noResponse = false): Promise<void> {
    const ios = isIosAppPlusOtaPlatform();
    const appPlus = isAppPlusOtaPlatform();
    return withOtaTimeout(
      new Promise<void>((resolve, reject) => {
        let settled = false;
        const finish = (error?: Error) => {
          if (settled) return;
          settled = true;
          if (error) reject(error);
          else resolve();
        };
        try {
          uni.writeBLECharacteristicValue({
            deviceId: this.deviceId,
            serviceId: RING_OTA_UUIDS.service,
            characteristicId,
            value: buffer as unknown as any[],
            writeType: noResponse ? 'writeNoResponse' : 'write',
            success: () => finish(),
            fail: (err) => finish(new Error(`OTA write failed: ${err.errMsg}`))
          });
        } catch (error) {
          finish(error instanceof Error ? error : new Error(String(error)));
          return;
        }
        if (ios || (appPlus && noResponse)) {
          // App 端（含部分 Android 基座）的 writeNoResponse 可能不派发写回调，设备实际
          // 已收到。数据分片的正确性由分组 ACK（0x87/0x85/0x83）兜底校验，这里先放行，
          // 避免每片空等 8 秒；有回复的命令写仍等待系统回调。
          finish();
        }
      }),
      OTA_WRITE_CALL_TIMEOUT_MS,
      'OTA characteristic write'
    );
  }

  private crc16TableLookup(data: Uint8Array, seed: number): number {
    let crc = seed;
    for (let index = 0; index < data.length; index++) {
      crc = this.crc16Byte(crc, data[index]);
    }
    return crc;
  }

  private crc16Byte(crc: number, byte: number): number {
    let temp = CRC16_TABLE[crc & 0xf];
    crc = (crc >>> 4) & 0x0fff;
    crc = crc ^ temp ^ CRC16_TABLE[byte & 0xf];

    temp = CRC16_TABLE[crc & 0xf];
    crc = (crc >>> 4) & 0x0fff;
    crc = crc ^ temp ^ CRC16_TABLE[(byte >>> 4) & 0xf];

    return crc & 0xffff;
  }
}

function concatBytes(left: Uint8Array, right: Uint8Array): Uint8Array {
  const merged = new Uint8Array(left.length + right.length);
  merged.set(left);
  merged.set(right, left.length);
  return merged;
}

function arrayBufferToHex(buffer: ArrayBuffer): string {
  return Array.prototype.map.call(new Uint8Array(buffer), (byte: number) => byte.toString(16).padStart(2, '0')).join('');
}

/**
 * 不同 App 基座/平台会把 notify value 传成 ArrayBuffer、TypedArray、number[]
 * 或 base64/hex 字符串；统一转成小写十六进制，避免 OTA 把真实 ACK 当设备错误。
 */
function coerceNotificationHex(value: unknown): string {
  if (value instanceof ArrayBuffer) return arrayBufferToHex(value);
  if (ArrayBuffer.isView(value)) {
    const view = value as ArrayBufferView;
    const bytes = new Uint8Array(view.buffer, view.byteOffset, view.byteLength);
    return Array.prototype.map.call(bytes, (byte: number) => byte.toString(16).padStart(2, '0')).join('');
  }
  if (Array.isArray(value)) {
    return value
      .map((item) => Number(item))
      .filter((item) => Number.isFinite(item))
      .map((item) => item.toString(16).padStart(2, '0'))
      .join('');
  }
  if (typeof value === 'string') {
    const text = value.trim();
    if (!text) return '';
    if (/^[0-9a-fA-F]+$/.test(text) && text.length % 2 === 0) return text.toLowerCase();
    if (typeof atob === 'function') {
      try {
        const binary = atob(text);
        let hex = '';
        for (let index = 0; index < binary.length; index += 1) {
          hex += binary.charCodeAt(index).toString(16).padStart(2, '0');
        }
        return hex;
      } catch {
        return '';
      }
    }
  }
  return '';
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
