import { useUserStore } from '@/stores/user';

export interface MetabolicCapabilities {
  schemaVersion?: string;
  featureAccess?: boolean | string;
  consentState?: string;
  dataKind?: string;
  allowedActions?: string[];
  realModelRelease?: unknown;
  consumerRelease?: boolean;
  clinicalValidation?: boolean;
}
export interface MetabolicMeasurement {
  value?: unknown; unit?: string; qualifier?: string; sampledAt?: string;
  qcPass?: boolean; matrix?: string; recordId?: string; method?: string;
}
export interface MetabolicTarget {
  key: string; label?: string; lastMeasurement?: MetabolicMeasurement | null;
  estimate?: { value?: unknown; unit?: string; status?: string; reasonCodes?: string[]; displayable?: boolean };
}
export interface MetabolicReport {
  assessmentId?: string; dataKind?: string; assessmentAt?: string; computedAt?: string;
  reportVersion?: string; inputSnapshotId?: string; modelId?: string; modelVersion?: string;
  provenance?: { dataKind?: string; trainingDataKind?: string };
  targets?: MetabolicTarget[];
}
export interface MetabolicOverview {
  state?: string; report?: MetabolicReport | null; requestId?: string;
}
export class MetabolicApiError extends Error {
  constructor(message: string, public status: number, public requestId = '') { super(message); }
}
const API_BASE = (((import.meta as any).env?.VITE_API_BASE as string | undefined) || '').replace(/\/$/, '');
const get = <T>(path: string): Promise<T> => {
  const token = useUserStore().token;
  if (!token) return Promise.reject(new MetabolicApiError('请先登录', 401));
  return new Promise((resolve, reject) => uni.request({
    url: `${API_BASE}/app/h5/xiaoqing/metabolic/${path}`, method: 'GET', timeout: 30000,
    header: { Authorization: token, token },
    success: res => {
      const payload = res.data as { code?: number; data?: T; requestId?: string; detail?: { requestId?: string } };
      const requestId = payload?.requestId || payload?.detail?.requestId || '';
      if (res.statusCode >= 200 && res.statusCode < 300 && payload?.code === 200 && payload.data != null) {
        resolve(payload.data); return;
      }
      const status = res.statusCode >= 400 ? res.statusCode : Number(payload?.code || 500);
      reject(new MetabolicApiError(status === 401 ? '暂时无法验证访问权限，请稍后重试' : status === 403 ? '暂无查看权限或授权已失效' : '代谢服务暂不可用，请稍后重试', status, requestId));
    },
    fail: () => reject(new MetabolicApiError('网络请求失败，请稍后重试', 0))
  }));
};
export const getMetabolicCapabilities = () => get<MetabolicCapabilities>('capabilities');
export const getMetabolicOverview = () => get<MetabolicOverview>('overview');
