export type PpgArrival = { at: number; total: number; count?: number; breakBefore?: boolean; sequence?: number };

// Transport-rate inference, not an optical/heart-rate estimate. Ambiguous or
// burst-delivered captures are rejected instead of silently selecting 25 Hz.
export function inferL19PpgRate(arrivals: PpgArrival[], count: number, durationSeconds: number, minimumWindows = 5, windowSeconds = 15): 25 | 50 | 100 | null {
  if (arrivals.length < 10 || durationSeconds <= 0) return null;
  const first = arrivals[0], last = arrivals[arrivals.length - 1];
  if (last.at - first.at < (durationSeconds - 5) * 1000) return null;
  const candidates = ([25, 50, 100] as const).filter(hz => Math.abs(count - hz * durationSeconds) <= hz * 2);
  if (candidates.length !== 1) return null;
  const hz = candidates[0];
  let anchor = first, windows = 0;
  for (let i = 1; i < arrivals.length; i += 1) {
    const previous = arrivals[i - 1], current = arrivals[i];
    if (current.at <= previous.at || current.at - previous.at > 1500 || current.total <= previous.total) return null;
    const elapsed = (current.at - anchor.at) / 1000;
    if (elapsed >= windowSeconds) {
      const measured = (current.total - anchor.total) / elapsed;
      if (Math.abs(measured - hz) > hz * 0.08) return null;
      windows += 1; anchor = current;
    }
  }
  return windows >= minimumWindows ? hz : null;
}

// Partial captures are allowed only when a contiguous stable segment still
// meets the transport minimum. Upstream remains responsible for model QC.
export function inferL19PartialCapture(arrivals: PpgArrival[], count: number): { rate: 25 | 50 | 100; duration: number; sampleCount: number } | null {
  if (!arrivals.length) return null;
  const first = arrivals[0], last = arrivals[arrivals.length - 1];
  const span = (last.at - first.at) / 1000;
  for (const rate of [25, 50, 100] as const) {
    const duration = count / rate;
    const observedSpan = (count - first.total) / rate;
    if (duration < 15 || duration > 122 || Math.abs(span - observedSpan) > Math.max(2, span * .03)) continue;
    if (inferL19PpgRate(arrivals, count, duration, 3, 4) === rate) {
      const sampleCount = Math.min(count, rate * 120);
      return { rate, duration: sampleCount / rate, sampleCount };
    }
  }
  return null;
}

// BLE callbacks may deliver several distinct packets in the same millisecond.
// Coalesce only arrival metadata; waveform samples and order are unchanged.
export function coalesceL19Arrivals(arrivals: PpgArrival[]): PpgArrival[] {
  const grouped: PpgArrival[] = [];
  let previousTotal = 0;
  for (const packet of arrivals) {
    const count = packet.count ?? packet.total - previousTotal;
    previousTotal = packet.total;
    const last = grouped[grouped.length - 1];
    if (last && last.at === packet.at && !packet.breakBefore && packet.total > last.total) {
      last.total = packet.total;
      last.count = (last.count ?? 0) + count;
      last.sequence = packet.sequence;
    } else grouped.push({ ...packet, count });
  }
  return grouped;
}

export function selectL19Capture(arrivals: PpgArrival[]) {
  arrivals = coalesceL19Arrivals(arrivals);
  type Selected = { rate: 25 | 50 | 100; duration: number; sampleCount: number; offset: number; endAt: number };
  let best: Selected | null = null;
  const examine = (start: number, end: number) => {
    const first = arrivals[start], last = arrivals[end];
    const offset = first.total - (first.count ?? first.total);
    const count = last.total - offset;
    const local = arrivals.slice(start, end + 1).map(p => ({ ...p, total: p.total - offset }));
    const capture = inferL19PartialCapture(local, count);
    if (capture && (!best || capture.duration > best.duration)) {
      best = { ...capture, offset, endAt: last.at - (count - capture.sampleCount) / capture.rate * 1000 };
    }
  };
  let start = 0;
  const segment = (a: number, b: number) => {
    if (b < a) return;
    examine(a,b);
    // If the whole run is irregular, look for a real stable15–30s sub-window.
    let nextStartAt = -Infinity;
    for(let i=a; i<=b; i++) {
      if(arrivals[i].at < nextStartAt) continue;
      nextStartAt = arrivals[i].at + 4000;
      let end=i;
      while(end+1<=b && arrivals[end+1].at-arrivals[i].at<=30000) end++;
      examine(i,end);
    }
  };
  for(let i=1; i<arrivals.length; i++) {
    const delta=arrivals[i].at-arrivals[i-1].at;
    if(arrivals[i].breakBefore || delta<=0 || delta>1500) {segment(start,i-1);start=i;}
  }
  segment(start,arrivals.length-1);
  return best as Selected | null;
}

export function summarizeL19Transport(arrivals: PpgArrival[]) {
  const sequenceSteps: Record<string, number> = {};
  let sequenceCuts=0, sameTimestamp=0, longGaps=0, maximumGapMs=0, longestSegmentMs=0;
  let segmentStart=arrivals[0]?.at ?? 0;
  for(let i=1;i<arrivals.length;i++) {
    const previous=arrivals[i-1], current=arrivals[i], gap=current.at-previous.at;
    maximumGapMs=Math.max(maximumGapMs,gap);
    if(gap===0) sameTimestamp++;
    if(gap>1500) longGaps++;
    if(current.breakBefore) sequenceCuts++;
    if(previous.sequence!==undefined && current.sequence!==undefined) {
      const step=(current.sequence-previous.sequence+256)%256;
      sequenceSteps[step]=(sequenceSteps[step]??0)+1;
    }
    if(current.breakBefore || gap<0 || gap>1500) {
      longestSegmentMs=Math.max(longestSegmentMs,previous.at-segmentStart);segmentStart=current.at;
    }
  }
  longestSegmentMs=Math.max(longestSegmentMs,(arrivals[arrivals.length-1]?.at??segmentStart)-segmentStart);
  return { sequenceCuts,sameTimestamp,longGaps,maximumGapMs,longestSegmentSeconds:longestSegmentMs/1000,sequenceSteps };
}

// Arrival gaps describe delivery delay, not device sampling continuity.
export function l19TailReady(elapsedSeconds: number, idleMs: number, maximumGapMs: number, durationSeconds = 120, graceSeconds = 15): boolean {
  if (elapsedSeconds < durationSeconds) return false;
  if (elapsedSeconds >= durationSeconds + graceSeconds) return true;
  const settleMs = Math.max(2000, Math.min(10000, maximumGapMs + 1000));
  return idleMs >= settleMs;
}
