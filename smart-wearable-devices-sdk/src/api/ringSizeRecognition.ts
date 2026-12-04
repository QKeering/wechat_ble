import { useUserStore } from '@/stores/user';

const API_BASE = (((import.meta as any).env?.VITE_API_BASE as string | undefined) || '').replace(/\/$/, '');

export type RingSizeRecognitionResult = {
  status: 'ok' | 'needs_retry' | 'pending_key' | 'error';
  message: string;
  calculationVersion?: 'knuckle-v2' | 'local-card-v1' | 'local-card-v2' | 'local-card-v3';
  requiresTryOn?: boolean;
  recognitionRelease?: string;
  recognitionFingerprint?: string;
  measurementRelease?: string;
  measurementFingerprint?: string;
  measurementRuntime?: Record<string, string>;
  inputBytes?: number;
  inputFingerprint?: string;
  provider?: string;
  model?: string;
  referenceKind?: 'ruler' | 'card';
  ringSize?: number;
  innerDiameterMm?: number;
  innerCircumferenceMm?: number;
  measuredFingerDiameterMm?: number;
  measuredFingerWidthMm?: number;
  wearingPositionDiameterMm?: number;
  knuckleDiameterMm?: number;
  fittingConversionRatio?: number;
  millimetersPerPixel?: number;
  qualityScore?: number;
  qualityLabel?: '高' | '中';
  targetFinger?: string;
  targetFingerLabel?: string;
  failureCode?: string;
  failureDetails?: Record<string, unknown>;
  warnings?: string[];
  referenceRecordId?: number;
};

export type RingSizeCorrectionReference = {
  id: number;
  ringSize: number;
  correctedRingSize: number;
  correctionNote?: string;
  correctedAt?: string;
};

type ApiResponse<T> = {
  code: number;
  msg?: string;
  data?: T;
};

export const recognizeRingSizePhoto = (filePath: string, targetFinger: string): Promise<RingSizeRecognitionResult> => {
  const userStore = useUserStore();
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: `${API_BASE}/app/ring-size/recognize`,
      filePath,
      name: 'file',
      formData: {
        finger: targetFinger
      },
      timeout: 120000,
      header: {
        Authorization: userStore.token || '',
        token: userStore.token || ''
      },
      success: (res) => {
        try {
          const payload = (typeof res.data === 'string' ? JSON.parse(res.data) : res.data) as ApiResponse<RingSizeRecognitionResult>;
          if (payload?.code !== 200 || !payload.data) {
            reject(new Error(payload?.msg || '自动识别失败，请稍后重试。'));
            return;
          }
          resolve(payload.data);
        } catch {
          reject(new Error('自动识别服务返回异常，请稍后重试。'));
        }
      },
      fail: (error) => reject(new Error(error.errMsg || '上传照片失败，请检查网络后重试。'))
    });
  });
};

export const submitRingSizeCorrection = (
  recordId: number,
  correctedRingSize: number,
  correctionNote: string,
): Promise<RingSizeCorrectionReference> => {
  const userStore = useUserStore();
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${API_BASE}/app/ring-size/records/${recordId}/correction`,
      method: 'POST',
      timeout: 30000,
      data: { correctedRingSize, correctionNote },
      header: {
        'content-type': 'application/json',
        Authorization: userStore.token || '',
        token: userStore.token || ''
      },
      success: (res) => {
        const payload = res.data as ApiResponse<RingSizeCorrectionReference>;
        if (payload?.code === 200 && payload.data) {
          resolve(payload.data);
          return;
        }
        reject(new Error(payload?.msg || '修正结果提交失败，请稍后重试。'));
      },
      fail: (error) => reject(new Error(error.errMsg || '修正结果提交失败，请检查网络后重试。'))
    });
  });
};
