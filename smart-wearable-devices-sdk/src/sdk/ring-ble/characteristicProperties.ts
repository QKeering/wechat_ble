/**
 * 蓝牙特征值属性的跨端归一化。
 *
 * 各平台 `getBLEDeviceCharacteristics` 返回的 `properties` 形态不同：
 * - mp-weixin：对象 `{ read, write, writeNoResponse, notify, indicate }`
 * - App（部分基座）：数字位掩码（GATT characteristic properties bits）
 *
 * 统一归一化为对象，避免调用方按某一种形态取值时静默拿到 undefined。
 * 注意：HTML5+ 的 `properties` 类型没有 `writeNoResponse` 字段，App 侧
 * 只声明 `write` 时无法从属性判断是否支持无回复写，需要在运行时做写模式降级。
 */
export interface NormalizedCharacteristicProperties {
  read?: boolean;
  write?: boolean;
  writeNoResponse?: boolean;
  notify?: boolean;
  indicate?: boolean;
}

const BLE_CHAR_PROP_READ = 0x02;
const BLE_CHAR_PROP_WRITE_NO_RESPONSE = 0x04;
const BLE_CHAR_PROP_WRITE = 0x08;
const BLE_CHAR_PROP_NOTIFY = 0x10;
const BLE_CHAR_PROP_INDICATE = 0x20;

export function normalizeCharacteristicProperties(properties: unknown): NormalizedCharacteristicProperties {
  if (!properties) return {};
  if (typeof properties === 'object') {
    const record = properties as Record<string, unknown>;
    return {
      read: Boolean(record.read),
      write: Boolean(record.write),
      // 部分平台把无回复写命名为 writeWithoutResponse。
      writeNoResponse: Boolean(record.writeNoResponse ?? record.writeWithoutResponse),
      notify: Boolean(record.notify),
      indicate: Boolean(record.indicate)
    };
  }
  const bits = Number(properties);
  if (!Number.isFinite(bits)) return {};
  return {
    read: Boolean(bits & BLE_CHAR_PROP_READ),
    writeNoResponse: Boolean(bits & BLE_CHAR_PROP_WRITE_NO_RESPONSE),
    write: Boolean(bits & BLE_CHAR_PROP_WRITE),
    notify: Boolean(bits & BLE_CHAR_PROP_NOTIFY),
    indicate: Boolean(bits & BLE_CHAR_PROP_INDICATE)
  };
}
