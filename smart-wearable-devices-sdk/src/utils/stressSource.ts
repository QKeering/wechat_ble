import { hasMeasuredHrv } from '@/homeDetail/vitalSignsHeartDetail/metricFallback';
import type { heartRateDetail } from '@/types/api/homeDetail';

type StressHrvLike = Partial<Pick<heartRateDetail, 'displayMode' | 'hrvSource' | 'proxyMs' | 'algorithmVersion'>>;

export type StressModeSource = {
  pressureDisplayMode?: string;
  pressureSource?: string;
  hrvDisplay?: (StressHrvLike & Record<string, any>) | null;
};

const hasProxyHrv = (hrv?: StressHrvLike | null) =>
  Boolean(hrv) && (hrv?.displayMode === 'proxy' || hrv?.proxyMs != null || /proxy/i.test(hrv?.hrvSource || '') || /proxy/i.test(hrv?.algorithmVersion || ''));

const hasProxyPressure = (source: StressModeSource) => source.pressureDisplayMode === 'proxy' || /proxy/i.test(source.pressureSource || '');

const hasExplicitRealPressure = (source: StressModeSource) => source.pressureDisplayMode === 'real' || source.pressureSource === 'stress';

const hasExplicitEmptyPressure = (source: StressModeSource) => source.pressureDisplayMode === 'empty' || source.pressureSource === 'none';

const hasExplicitPressureSource = (source: StressModeSource) => Boolean(source.pressureDisplayMode || source.pressureSource);

// Stress responses without a trusted source must not be displayed as readings.
export const resolveStressSourceMode = (sources: Array<StressModeSource | null | undefined>, hasValue: boolean): 'real' | 'proxy' | 'empty' => {
  let sawExplicitReal = false;
  let sawExplicitEmpty = false;
  for (const source of sources) {
    if (!source || typeof source !== 'object') continue;
    if (hasProxyPressure(source)) return 'proxy';
    if (hasExplicitRealPressure(source)) sawExplicitReal = true;
    if (hasExplicitEmptyPressure(source)) sawExplicitEmpty = true;
    // HRV metadata is only a fallback when the stress payload has no pressure source field.
    // A real stress record can coexist with an estimated HRV field and must stay visible.
    if (!hasExplicitPressureSource(source)) {
      if (hasProxyHrv(source.hrvDisplay)) return 'proxy';
      if (source.hrvDisplay?.displayMode === 'empty') sawExplicitEmpty = true;
      if (source.hrvDisplay?.displayMode === 'real') sawExplicitReal = true;
    }
  }
  if (!hasValue) return 'empty';
  if (sawExplicitEmpty && !sawExplicitReal) return 'empty';
  return 'real';
};

export const hasTrustedStressHrv = (hrv?: StressHrvLike | null) =>
  Boolean(hrv) &&
  hasMeasuredHrv({
    displayMode: hrv?.displayMode,
    hrvSource: hrv?.hrvSource,
    proxyMs: hrv?.proxyMs,
    algorithmVersion: hrv?.algorithmVersion
  } as heartRateDetail);
