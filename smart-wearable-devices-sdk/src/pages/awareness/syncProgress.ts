/** Stage weights: preparation 20%, device read 20%, upload 50%, refresh 10%.
 * No timer-based progress: unknown packet/byte totals stay at the stage boundary.
 */
export function weightedSyncProgress(previous: number, state: {
  historyReading: boolean;
  historyReadObserved: boolean;
  refreshing: boolean;
  batteryRefreshing: boolean;
}): number {
  let progress = 0;
  if (state.historyReading) progress = 20;
  else if (state.refreshing) progress = state.batteryRefreshing ? 96 : 90;
  else if (state.historyReadObserved) progress = 40;
  return Math.max(previous, progress);
}
