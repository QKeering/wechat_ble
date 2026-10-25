type DeviceIdentity = Record<string, unknown> | null | undefined;

const DEVICE_NAME_KEYS = [
  'name',
  'deviceName',
  'displayName',
  'bleName',
  'localName',
  'productName',
  'model',
  'modelName'
];

const normalizeDeviceName = (value: unknown) => String(value ?? '').replace(/[\s_-]+/g, '').toUpperCase();

/**
 * L19SE is a distinct hardware variant. Its BLE name is stored under
 * different fields depending on whether the device comes from a scan, a
 * binding record, or the active connection.
 */
export const isQKeerL19SeDevice = (device: DeviceIdentity) => {
  if (!device || typeof device !== 'object') return false;
  return DEVICE_NAME_KEYS.some((key) => normalizeDeviceName(device[key]).startsWith('QKEERL19SE'));
};

export const hasQKeerL19SeDevice = (devices: DeviceIdentity[]) => devices.some(isQKeerL19SeDevice);
