import type { RingParsedData } from '../types';
import { RwKey, RwKeyFlag, buildRwReadHealthMonitoringCommand, buildRwSetHealthMonitoringCommand } from './protocol';

export const RW_CONNECTION_MONITORING = [
  { name: 'heart_rate', key: RwKey.HrMonitoring },
  { name: 'blood_oxygen', key: RwKey.Spo2Monitoring },
  { name: 'hrv', key: RwKey.HrvMonitoring },
  { name: 'stress', key: RwKey.StressMonitoring }
] as const;

const expected = { enabled: true, startHour: 0, startMinute: 0, endHour: 23, endMinute: 59, interval: 60 };

export const withRwSetupTimeout = <T>(operation: Promise<T>, timeoutMs: number): Promise<T> => new Promise((resolve, reject) => {
  const timer = setTimeout(() => reject(new Error('RW initialization timed out')), Math.max(1, timeoutMs));
  operation.then(value => { clearTimeout(timer); resolve(value); }, error => { clearTimeout(timer); reject(error); });
});

interface MonitoringSetupDependencies {
  send: (bytes: Uint8Array, label: string) => Promise<unknown>;
  wait: (predicate: (parsed: RingParsedData) => boolean, timeoutMs: number) => Promise<RingParsedData>;
  active: () => boolean;
  log: (event: string, details: Record<string, unknown>) => void;
}

// Only a configuration READ can verify persistence. A write callback or a short
// update ACK is deliberately not reported as "monitoring verified".
export const setupRwConnectionMonitoring = async (
  deps: MonitoringSetupDependencies,
  options: { responseMs?: number; totalMs?: number } = {}
) => {
  const startedAt = Date.now();
  const deadline = startedAt + (options.totalMs ?? 10000);
  const responseMs = options.responseMs ?? 1200;
  const results: Array<Record<string, any>> = [];
  const active = () => Date.now() < deadline && deps.active();
  const budget = () => Math.max(1, Math.min(responseMs, deadline - Date.now()));
  deps.log('monitoring-setup-start', { expected, keys: RW_CONNECTION_MONITORING.map(item => item.key) });
  for (const metric of RW_CONNECTION_MONITORING) {
    const result: Record<string, any> = { ...metric, writeOk: false, acknowledged: false, verified: false };
    results.push(result);
    if (!active()) { result.error = 'connection-changed-or-timeout'; continue; }
    try {
      const pendingAck = deps.wait(parsed => parsed.type === 'rw_health_monitoring_ack' &&
        parsed.key === metric.key && parsed.flag === RwKeyFlag.Update, budget());
      pendingAck.catch(() => undefined);
      await withRwSetupTimeout(deps.send(buildRwSetHealthMonitoringCommand(metric.key, expected),
        `rw-app/default-monitoring-${metric.key.toString(16)}`), budget());
      result.writeOk = true;
      const ack = await withRwSetupTimeout(pendingAck, budget()).catch(() => null);
      result.acknowledged = ack?.success === true;
      if (!active()) throw new Error('connection-changed-or-timeout');
      const pendingRead = deps.wait(parsed => parsed.type === 'rw_health_monitoring' &&
        parsed.key === metric.key && parsed.flag === RwKeyFlag.Read, budget());
      pendingRead.catch(() => undefined);
      await withRwSetupTimeout(deps.send(buildRwReadHealthMonitoringCommand(metric.key),
        `rw-app/verify-monitoring-${metric.key.toString(16)}`), budget());
      const config = await withRwSetupTimeout(pendingRead, budget());
      if (!active()) throw new Error('connection-changed-or-timeout');
      result.observed = Object.fromEntries(Object.keys(expected).map(key => [key, config[key]]));
      result.verified = Object.entries(expected).every(([key, value]) => config[key] === value);
      if (!result.verified) result.error = 'configuration-mismatch';
    } catch (error) {
      result.error = error instanceof Error ? error.message : String(error);
    }
    deps.log('monitoring-setup-item', result);
  }
  const verified = results.every(item => item.verified);
  const summary = { status: verified ? 'verified' : 'unconfirmed', verified, intervalMinutes: 60,
    elapsedMs: Date.now() - startedAt, results };
  deps.log('monitoring-setup-result', summary);
  return summary;
};
