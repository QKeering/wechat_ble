/**
 * Activity-only data minimization policy for the simplified app release.
 *
 * The release offers activity tracking only (steps, active minutes, estimated
 * active calories and goals). Sensor fields outside that scope must not be
 * persisted, cached, retried, logged or uploaded. This module is the shared
 * choke point used by sync builders, upload APIs, pending queues and logs so
 * every path applies the same allowlist / stripping rules.
 */

/** Fields that may leave the phone in `/app/data/sync` `dataList` rows. */
export const ACTIVITY_SUBMIT_RECORD_KEYS = [
  'recordTime',
  'stepCount',
  'rawStepCount',
  'cumulativeStepCount',
  'stepCountSource',
  'rawDataType',
  'motionIntensity'
] as const;

const ACTIVITY_SUBMIT_KEY_SET = new Set<string>(ACTIVITY_SUBMIT_RECORD_KEYS);

const sanitizeValue = (value: unknown): unknown => {
  if (Array.isArray(value)) return value.map(sanitizeValue);
  if (value && typeof value === 'object') {
    const prototype = Object.getPrototypeOf(value);
    if (prototype !== Object.prototype && prototype !== null) return value;
    const next: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
      next[key] = sanitizeValue(item);
    }
    return next;
  }
  return value;
};

/** Keep only activity fields for `/app/data/sync` DTO rows. */
export const sanitizeActivitySubmitRecord = <T extends Record<string, any>>(record: T): T => {
  const next: Record<string, any> = {};
  for (const key of ACTIVITY_SUBMIT_RECORD_KEYS) {
    const value = (record as Record<string, any>)?.[key];
    if (value === undefined || value === null || value === '') continue;
    next[key] = value;
  }
  return next as T;
};

const hasPositiveActivityValue = (record: Record<string, any>) =>
  Number(record.stepCount) > 0 ||
  Number(record.rawStepCount) > 0 ||
  Number(record.cumulativeStepCount) > 0 ||
  Number(record.motionIntensity) > 0;

export const sanitizeActivitySubmitRecords = <T extends Record<string, any>>(records: T[]): T[] =>
  (Array.isArray(records) ? records : [])
    .map((record) => sanitizeActivitySubmitRecord(record))
    // Do not construct an upload row when there is no valid activity payload.
    .filter((record) => Boolean(record.recordTime) && hasPositiveActivityValue(record));

const VITAL_FIELD_PATTERNS: RegExp[] = [
  /^heart[_-]?rate/i,
  /^heartratevariability/i,
  /^hrv/i,
  /^rmssd/i,
  /^spo2/i,
  /^blood[_-]?oxygen/i,
  /^blood[_-]?oxy/i,
  /^oxygen/i,
  /^stress/i,
  /^pressure(?:value|index)?$/i,
  /^temperature/i,
  /^body[_-]?temp/i,
  /^skin[_-]?temp/i,
  /^temp(?:value)?$/i,
  /^blood[_-]?sugar/i,
  /^glucose/i,
  /^systolic/i,
  /^diastolic/i,
  /^blood[_-]?pressure/i,
  /^perfusion/i,
  /^sleep(?:state|type|duration|time|status|model|stage|start|end)/i,
  /^rr(?:intervals?|count)?$/i,
  /^ppg$/i,
  /^raw(?:data|bytes|hex|chunks?|frames?|record|value|nextdata|segmentdata|jl)/i,
  /^(?:green|red|ir|accx|accy|accz)$/i,
  /^heartbeatstatus$/i,
  /^stressindex$/i
];

const isSensitiveRecordField = (key: string) => VITAL_FIELD_PATTERNS.some((pattern) => pattern.test(key));

/**
 * Remove sensor/vital/raw payload fields from a local history record while
 * keeping activity, time and identity fields.
 */
export const stripVitalFieldsFromRecord = <T extends Record<string, any>>(record: T): T => {
  if (!record || typeof record !== 'object') return record;
  const next: Record<string, any> = {};
  for (const [key, value] of Object.entries(record)) {
    if (isSensitiveRecordField(key)) continue;
    next[key] = sanitizeValue(value);
  }
  return next as T;
};

const hasActivityPayload = (record: Record<string, any>) => {
  if (record.stepCount != null || record.steps != null || record.step != null) return true;
  if (record.rawStepCount != null || record.cumulativeStepCount != null) return true;
  if (record.motionIntensity != null || record.activityLevel != null || record.activity_level != null) return true;
  const typeText = `${record.dataType || ''}_${record.rawDataType || ''}_${record.sourceType || ''}_${record.type || ''}`.toLowerCase();
  return /activity|step|motion|sport|calorie/.test(typeText);
};

/**
 * Sanitize a record entering the local data model. Returns null for records
 * that only carried non-activity data so they are dropped entirely.
 */
export const sanitizeActivityLocalRecord = <T extends Record<string, any>>(record: T): T | null => {
  const stripped = stripVitalFieldsFromRecord(record);
  if (!hasActivityPayload(stripped)) return null;
  return stripped;
};

const SENSITIVE_DIAGNOSTIC_KEY_PATTERNS: RegExp[] = [
  /^(?:raw|submit|futurefiltered)?records?sample$/i,
  /^rawsample$/i,
  /^submitsample$/i,
  /^recordsample$/i,
  /^sample$/i,
  /^samples$/i,
  /^rawframes?$/i,
  /^frames$/i,
  /^raw$/i,
  /^rawhex$/i,
  /^rawbytes$/i,
  /^rawchunks?$/i,
  /^rawdata$/i,
  /^rawrecords?$/i,
  /^submitrecords?$/i,
  /^datalists?$/i,
  /^recordlists?$/i,
  /^datapayload$/i,
  /^parsed$/i,
  /^rrintervals?$/i,
  /^rrintervals$/i,
  /^ppg$/i,
  /^heart[_-]?rate(?:value)?$/i,
  /^hr$/i,
  /^hrv(?:value)?$/i,
  /^spo2$/i,
  /^blood[_-]?oxygen(?:saturation)?$/i,
  /^oxygen(?:saturation)?$/i,
  /^stress(?:value|index)?$/i,
  /^temperature(?:value)?$/i,
  /^body[_-]?temp(?:erature)?(?:value)?$/i,
  /^skin[_-]?temp(?:erature)?(?:value)?$/i,
  /^blood[_-]?sugar(?:value)?$/i,
  /^systolic$/i,
  /^diastolic$/i,
  /^blood[_-]?pressure$/i,
  /^perfusion(?:index)?$/i,
  /^sleep(?:state|type|duration|time|status|model|stage)$/i,
  // Device and user identifiers must not leave the phone in diagnostics.
  /mac/i,
  /deviceid|devicesn|serialnumber|deviceidentity|identity/i,
  /userid|accountid|uuid|guid/i,
  /phone|mobile|nickname|avatar|openid|unionid|token|authorization|email/i,
  /^sn$/i
];

const isSensitiveDiagnosticKey = (key: string) => {
  const normalized = key.replace(/[_\-\s]/g, '').toLowerCase();
  return SENSITIVE_DIAGNOSTIC_KEY_PATTERNS.some((pattern) => pattern.test(key) || pattern.test(normalized));
};

const redactIdentifierText = (text: string): string =>
  text.replace(/\b(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}\b/g, '[redacted-mac]');

const sanitizeDiagnosticValue = (value: unknown, depth: number): unknown => {
  if (depth > 6) return '[truncated]';
  if (Array.isArray(value)) return value.map((item) => sanitizeDiagnosticValue(item, depth + 1));
  if (value && typeof value === 'object') {
    const prototype = Object.getPrototypeOf(value);
    if (prototype !== Object.prototype && prototype !== null) return value;
    const next: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
      if (isSensitiveDiagnosticKey(key)) continue;
      next[key] = sanitizeDiagnosticValue(item, depth + 1);
    }
    return next;
  }
  if (typeof value === 'string') {
    const redacted = redactIdentifierText(value);
    return redacted.length > 256 ? `${redacted.slice(0, 256)}...<truncated>` : redacted;
  }
  return value;
};

const sanitizeDiagnosticString = (text: string): string => {
  const trimmed = text.trim();
  if (!trimmed) return text;
  if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
    try {
      const parsed = JSON.parse(trimmed);
      return JSON.stringify(sanitizeDiagnosticValue(parsed, 0));
    } catch {
      return redactIdentifierText(text);
    }
  }
  return redactIdentifierText(text);
};

/** Remove raw frames, record samples and sensor values before logging. */
export const sanitizeDiagnosticDetails = (details: unknown): unknown => {
  if (details == null) return details;
  if (typeof details === 'string') return sanitizeDiagnosticString(details);
  return sanitizeDiagnosticValue(details, 0);
};
