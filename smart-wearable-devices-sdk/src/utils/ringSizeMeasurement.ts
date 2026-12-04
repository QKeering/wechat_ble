export type RingMeasurementPoint = {
  x: number;
  y: number;
};

export type RingMeasurementInput = {
  referenceStart: RingMeasurementPoint;
  referenceEnd: RingMeasurementPoint;
  referenceLengthMm: number;
  fingerLeft: RingMeasurementPoint;
  fingerRight: RingMeasurementPoint;
};

export type RingMeasurementResult = {
  ringSize: number;
  innerDiameterMm: number;
  innerCircumferenceMm: number;
  measuredFingerDiameterMm: number;
  millimetersPerPixel: number;
  qualityScore: number;
  qualityLabel: '高' | '中' | '低';
  warnings: string[];
};

// 中国大陆常用戒号尺寸表（内径毫米）。结果使用最近的内径档位，不写死推荐号数。
const RING_SIZE_TABLE = [
  [6, 14.0],
  [7, 14.3],
  [8, 14.7],
  [9, 15.0],
  [10, 15.3],
  [11, 15.6],
  [12, 16.0],
  [13, 16.3],
  [14, 16.7],
  [15, 17.0],
  [16, 17.3],
  [17, 17.6],
  [18, 18.0],
  [19, 18.3],
  [20, 18.7],
  [21, 19.0],
  [22, 19.3],
  [23, 19.7],
  [24, 20.0],
  [25, 20.3],
  [26, 20.7],
  [27, 21.0],
  [28, 21.3],
  [29, 21.7],
  [30, 22.0]
] as const;

const distance = (left: RingMeasurementPoint, right: RingMeasurementPoint) =>
  Math.hypot(right.x - left.x, right.y - left.y);

const vector = (from: RingMeasurementPoint, to: RingMeasurementPoint) => ({
  x: to.x - from.x,
  y: to.y - from.y
});

const angleDifference = (first: RingMeasurementPoint, second: RingMeasurementPoint) => {
  const firstAngle = (Math.atan2(first.y, first.x) * 180) / Math.PI;
  const secondAngle = (Math.atan2(second.y, second.x) * 180) / Math.PI;
  const raw = Math.abs(firstAngle - secondAngle) % 180;
  return raw > 90 ? 180 - raw : raw;
};

const round = (value: number, digits = 1) => {
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
};

export const calculateRingSizeFromCalibratedPhoto = (input: RingMeasurementInput): RingMeasurementResult | null => {
  const referencePixels = distance(input.referenceStart, input.referenceEnd);
  const fingerPixels = distance(input.fingerLeft, input.fingerRight);
  const referenceLengthMm = Number(input.referenceLengthMm);

  if (!Number.isFinite(referenceLengthMm) || referenceLengthMm < 10 || referenceLengthMm > 300 || referencePixels < 10 || fingerPixels < 4) {
    return null;
  }

  const referenceVector = vector(input.referenceStart, input.referenceEnd);
  const fingerVector = vector(input.fingerLeft, input.fingerRight);
  const lineAngleError = angleDifference(referenceVector, fingerVector);
  const millimetersPerPixel = referenceLengthMm / referencePixels;
  const measuredFingerDiameterMm = fingerPixels * millimetersPerPixel;

  if (measuredFingerDiameterMm < 12 || measuredFingerDiameterMm > 24) return null;

  const nearest = RING_SIZE_TABLE.reduce((current, candidate) =>
    Math.abs(candidate[1] - measuredFingerDiameterMm) < Math.abs(current[1] - measuredFingerDiameterMm) ? candidate : current
  );
  const referenceResolutionPenalty = referencePixels < 100 ? Math.min(25, (100 - referencePixels) / 2) : 0;
  const qualityScore = Math.max(
    35,
    Math.min(98, Math.round(98 - referenceResolutionPenalty - Math.max(0, lineAngleError - 4) * 1.4))
  );
  const warnings: string[] = [];

  if (referencePixels < 100) warnings.push('标定物在照片中太小，建议靠近一些重新拍摄以提高精度。');
  if (lineAngleError > 20) warnings.push('手指宽度线与标定物的测量边不够平行，建议重新拍摄或标记。');
  if (qualityScore < 70) warnings.push('本次标定质量偏低，结果仅供试戴前参考。');

  return {
    ringSize: nearest[0],
    innerDiameterMm: nearest[1],
    innerCircumferenceMm: round(nearest[1] * Math.PI),
    measuredFingerDiameterMm: round(measuredFingerDiameterMm),
    millimetersPerPixel: round(millimetersPerPixel, 3),
    qualityScore,
    qualityLabel: qualityScore >= 85 ? '高' : qualityScore >= 70 ? '中' : '低',
    warnings
  };
};
