export type L19PpgSample = {
  sequence: number;
  red: number;
  infrared: number;
  accelerationX: number;
  accelerationY: number;
  accelerationZ: number;
};

const readInt16LE = (raw: number[], offset: number) => {
  const value = (raw[offset] || 0) | ((raw[offset + 1] || 0) << 8);
  return value & 0x8000 ? value - 0x10000 : value;
};

const readInt32LE = (raw: number[], offset: number) => {
  const value = (raw[offset] || 0) + ((raw[offset + 1] || 0) << 8) + ((raw[offset + 2] || 0) << 16) + ((raw[offset + 3] || 0) * 0x1000000);
  return value >= 0x80000000 ? value - 0x100000000 : value;
};

export const decodeL19PpgFrame = (raw: number[]): L19PpgSample[] => {
  if (raw[2] !== 0x32 || raw[3] !== 0x01 || raw.length < 6) return [];
  const sequence = raw[4] || 0;
  const count = raw[5] || 0;
  if (!count || raw.length - 6 !== count * 14) return [];
  return Array.from({ length: count }, (_, index) => {
    const offset = 6 + index * 14;
    return { sequence, red: readInt32LE(raw, offset), infrared: readInt32LE(raw, offset + 4), accelerationX: readInt16LE(raw, offset + 8), accelerationY: readInt16LE(raw, offset + 10), accelerationZ: readInt16LE(raw, offset + 12) };
  });
};

export const classifyMotion = (x: number[], y: number[], z: number[]) => {
  if (!x.length || x.length !== y.length || x.length !== z.length) return 'unknown';
  const values = x.map((item, index) => Math.sqrt(item ** 2 + y[index] ** 2 + z[index] ** 2));
  const mean = values.reduce((sum, item) => sum + item, 0) / values.length;
  if (!mean) return 'unknown';
  const variance = values.reduce((sum, item) => sum + (item - mean) ** 2, 0) / values.length;
  return Math.sqrt(variance) / mean <= 0.08 ? 'rest' : 'motion';
};

// An 8-bit sequence alone is not a unique BLE notification identity.
// Only suppress a callback replay of the same payload at the same receive time.
export const isRepeatedL19Notification = (previous: { at: number; raw: number[] } | null, at: number, raw: number[]) =>
  !!previous && previous.at === at && previous.raw.length === raw.length && previous.raw.every((value, index) => value === raw[index]);
