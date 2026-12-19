/** Stage weights: preparation 20%, device read 20%, upload 50%, refresh 10%.
 * No timer-based progress: unknown packet/byte totals stay at the stage boundary.
 * `historyReadProgress` (0..1) is real chunk/file progress reported by the BLE
 * history readers, letting the read stage move 20→39 instead of freezing.
 */
export function weightedSyncProgress(
  previous: number,
  state: {
    historyReading: boolean;
    historyReadObserved: boolean;
    refreshing: boolean;
    batteryRefreshing: boolean;
    historyReadProgress?: number;
  }
): number {
  let progress = 0;
  if (state.historyReading) {
    const readProgress = Number(state.historyReadProgress);
    const readFraction = Number.isFinite(readProgress) ? Math.min(1, Math.max(0, readProgress)) : 0;
    progress = 20 + Math.min(19, Math.floor(readFraction * 20));
  } else if (state.refreshing) progress = state.batteryRefreshing ? 96 : 90;
  else if (state.historyReadObserved) progress = 40;
  return Math.max(previous, progress);
}
