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
  consent?: { state?: string; textVersion?: string; text?: string; purposes?: string[]; acceptedAt?: string; historyFrom?: string; revokedAt?: string };
}
export interface MetabolicMeasurement {
  value?: unknown; unit?: string; qualifier?: string; sampledAt?: string;
  qcPass?: boolean; matrix?: string; recordId?: string; method?: string; ldlMethod?: string; fasting?: boolean;
}
export interface MetabolicTarget {
  key: string; label?: string; lastMeasurement?: MetabolicMeasurement | null;
  estimate?: { diagnostics?: { result_available?: boolean; warnings?: {message?: string; code?: string}[]; errors?: {message?: string; code?: string}[]; issues?: {message?: string; code?: string}[] }; measuredAt?: string; ageAdjustment?: unknown; value?: unknown; unit?: string; status?: string; reasonCodes?: string[]; displayable?: boolean; valueKind?: string; displayLabel?: string; statusLabel?: string; displayWarning?: string; releaseStatus?: string; realOutputEnabled?: boolean };
}
export interface MetabolicReport {
  assessmentGroup?: string;
  inputAssumptions?: { field?: string; value?: unknown; unit?: string; is_measured?: boolean; source?: string }[];
  resultKind?: string; calculationMode?: string; isSimulated?: boolean; displayNotice?: string; clinicalValidation?: boolean;
  assessmentId?: string; dataKind?: string; assessmentAt?: string; computedAt?: string;
  reportVersion?: string; inputSnapshotId?: string; modelId?: string; modelVersion?: string;
  provenance?: { dataKind?: string; trainingDataKind?: string };
  canDownloadPdf?: boolean; pdfUnavailableReason?: string;
  targets?: MetabolicTarget[];
}
export interface MetabolicOverview {
  state?: string; report?: MetabolicReport | null; requestId?: string;
}
export interface MetabolicOperation {
  requestId?: string; state?: string; retryable?: boolean; errorCode?: string; upstreamRequestId?: string;
  result?: MetabolicReport | { state?: string } | null;
}
export interface MetabolicPreparation {
  preparationState?: string; canAssess?: boolean; hasAcceptedInput?: boolean; sourceSyncState?: string; message?: string;
}
export class MetabolicApiError extends Error {
  constructor(message: string, public status: number, public requestId = '') { super(message); }
}
const API_BASE = (((import.meta as any).env?.VITE_API_BASE as string | undefined) || '').replace(/\/$/, '');
const request = <T>(path: string, method: 'GET' | 'POST' | 'PUT' = 'GET', data?: unknown): Promise<T> => {
  const token = useUserStore().token;
  if (!token) return Promise.reject(new MetabolicApiError('请先登录', 401));
  return new Promise((resolve, reject) => uni.request({
    url: `${API_BASE}/app/health/metabolic/${path}`, method, data: data as any, timeout: 90000,
    header: { Authorization: token, token },
    success: res => {
      const payload = res.data as { code?: number; data?: T; requestId?: string; detail?: { requestId?: string; code?: string; message?: string } };
      const requestId = payload?.requestId || payload?.detail?.requestId || '';
      if (res.statusCode >= 200 && res.statusCode < 300 && payload?.code === 200 && payload.data != null) {
        resolve(payload.data); return;
      }
      const status = res.statusCode >= 400 ? res.statusCode : Number(payload?.code || 500);
      const messages: Record<string, string> = { metabolic_profile_conflict: '资料变更需核查处理，请联系支持，不会自动撤回授权', metabolic_invalid_profile: '请核对出生日期、时区与授权历史起点', metabolic_explicit_consent_required: '请本人确认资料并同意用途文本', metabolic_pdf_not_released: '真实报告PDF尚未开放' };
      reject(new MetabolicApiError(messages[payload?.detail?.code || ''] || (status === 401 ? '暂时无法验证访问权限，请稍后重试' : status === 403 ? '暂无查看权限或授权已失效' : status === 422 ? (payload?.detail?.message || '请核对填写内容') : '代谢服务暂不可用，请稍后重试'), status, requestId));
    },
    fail: () => reject(new MetabolicApiError('网络请求失败，请稍后重试', 0))
  }));
};
export const getMetabolicCapabilities = () => request<MetabolicCapabilities>('capabilities');
export const getMetabolicOverview = () => request<MetabolicOverview>('overview');
export const getMetabolicReport = (id: string) => request<MetabolicOverview>(`assessments/${encodeURIComponent(id)}`);
export const getMetabolicPreparation = () => request<MetabolicPreparation>('preparation');
export const grantMetabolicConsent = (body: Record<string, unknown>) => request<MetabolicOperation>('consent', 'PUT', body);
export const revokeMetabolicConsent = () => request<MetabolicOperation>('consent/revoke', 'POST', { confirmed: true });
export const resumeMetabolicConsent = () => request<MetabolicOperation>('consent/resume', 'POST', { confirmed: true });
export const createMetabolicAssessment = (operationKey: string) => request<MetabolicOperation>('assessments', 'POST', { operationKey });
export const grantFormulaConsent = () => request<MetabolicOperation>('formula-consent', 'POST', { confirmed: true });
export const createFormulaAssessment = (operationKey: string, ppg: Record<string, unknown>) => request<MetabolicOperation>('formula-assessments', 'POST', { operationKey, ppg });
export const getMetabolicRequest = (id: string) => request<MetabolicOperation>(`requests/${encodeURIComponent(id)}`);
export const getMetabolicHistory = (cursor = 0) => request<{ items: MetabolicReport[]; nextCursor?: number | null; sortOrder?: string }>(`history?cursor=${cursor}&limit=20`);
export const metabolicPdfUrl = (id: string) => `${API_BASE}/app/health/metabolic/assessments/${encodeURIComponent(id)}/pdf`;

export const prepareReferenceAssessment = () => request<{ state: string; snapshotId: string }>('reference-prepare', 'POST', { confirmed: true });
export const createReferenceAssessment = (operationKey: string, snapshotId: string, ppg: Record<string, unknown>) => request<MetabolicOperation>('reference-assessments', 'POST', { operationKey, snapshotId, ppg });

export const prepareMetric = (group: string) => request<{state: string; snapshotId: string}>(`metrics/${group}/prepare`, 'POST', {confirmed: true});
export const assessMetric = (group: string, operationKey: string, snapshotId: string, ppg?: Record<string, unknown>) => request<MetabolicOperation>(`metrics/${group}/assessments`, 'POST', {operationKey, snapshotId, ...(ppg ? {ppg} : {})});
