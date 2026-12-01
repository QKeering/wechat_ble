/** Page-local radio evidence. Cache polling/lastSeenAt alone never opens the gate. */
export const createDirectScanGate = (now = Date.now, maxAttempts = 3) => {
  const observations = new Map<string, { sequence: number; observedAt: number }>();
  const normalize = (id: unknown) => String(id || '').trim().toLowerCase();
  let round = 0, startedAt = 0, sequence = 0, attempts = 0, lastAttemptSequence = 0;
  let active = false, busy = false, completed = false;
  const beginRound = (resetAttempts = true) => {
    round += 1; startedAt = now(); observations.clear(); active = true; busy = false;
    if (resetAttempts) { attempts = 0; completed = false; }
  };
  const observe = (ids: unknown[], observedAt = now()) => {
    if (!active || completed) return false;
    if (!Number.isFinite(observedAt) || observedAt < startedAt || observedAt > now() || now() - observedAt > 45000) return false;
    let changed = false;
    for (const id of ids) {
      const key = normalize(id);
      if (!key) continue;
      if ((observations.get(key)?.observedAt ?? -1) >= observedAt) continue;
      observations.set(key, { sequence: ++sequence, observedAt }); changed = true;
    }
    return changed;
  };
  const isFresh = (id: unknown, candidateSeenAt?: number) => {
    const observation = observations.get(normalize(id));
    if (candidateSeenAt !== undefined && (!Number.isFinite(candidateSeenAt) || candidateSeenAt < startedAt)) return false;
    return Boolean(active && !completed && observation && now() - observation.observedAt >= 0 && now() - observation.observedAt <= 45000);
  };
  const claim = (id: unknown) => {
    const observation = observations.get(normalize(id));
    if (busy || attempts >= maxAttempts || !isFresh(id) || !observation || observation.sequence <= lastAttemptSequence) return false;
    lastAttemptSequence = observation.sequence; attempts += 1; busy = true;
    return true;
  };
  const finish = (success: boolean) => { busy = false; active = false; completed = success; observations.clear(); };
  return {
    beginRound, observe, isFresh, claim, finish,
    canRetry: () => !completed && attempts < maxAttempts,
    stop: () => { active = false; observations.clear(); },
    snapshot: () => ({ round, startedAt, attempts, maxAttempts, active, busy, completed, observedCount: observations.size })
  };
};

export const isRetryableDirectScanError = (error: unknown) => {
  const value = error as Record<string, unknown> | null;
  const code = value && (value.errCode ?? value.errno ?? value.code);
  if (code !== undefined) return [10002, 10003, 10006, 10008, 10012].includes(Number(code));
  const message = String(value?.message || value?.errMsg || error || '');
  return /设备信号已过期|未扫描到绑定设备|未找到可连接的戒指设备|连接超时|连接失败|connection.*(?:fail|timeout)|not connect/i.test(message);
};
